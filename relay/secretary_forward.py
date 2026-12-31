"""Per-user Linux TCP forwarder. Only the selected phone can reach the pinned gateway."""
import asyncio
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import tempfile
import time


async def forward(reader, writer, settings, slots):
    upstream = None
    try:
        if writer.get_extra_info('peername')[0] != settings['phone'] or slots.locked():
            return
        async with slots:
            other, upstream = await asyncio.wait_for(asyncio.open_connection(
                settings['desktop'], settings['port'], local_addr=(settings['host'], 0)), 8)

            async def copy(source, target):
                while True:
                    data = await asyncio.wait_for(source.read(65536), 150)
                    if not data:
                        return
                    target.write(data)
                    await asyncio.wait_for(target.drain(), 150)

            tasks = [asyncio.create_task(copy(reader, upstream)), asyncio.create_task(copy(other, writer))]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
    except (OSError, asyncio.TimeoutError):
        pass
    finally:
        writer.close()
        if upstream:
            upstream.close()


async def serve(config):
    slots = asyncio.Semaphore(16)
    listener = await asyncio.start_server(lambda r,w: forward(r,w,config,slots),
                                          config['host'], config['listen'])
    async with listener:
        await listener.serve_forever()


def manage(config, source):
    os.umask(0o077)
    root = Path.home()
    name = 'stellar-secretary-' + config.pop('id')
    folder = root/'.local/share'/name
    unit = root/'.config/systemd/user'/(name+'.service')
    script, data = folder/'forward.py', folder/'config.json'
    action = config.pop('action')
    probe = config.pop('probe',None)
    metrics = {}
    marker = '# Stellar Secretary relay v1\n'
    if unit.is_symlink() or folder.is_symlink() or data.is_symlink() or script.is_symlink():
        raise ValueError('ownership')
    if unit.exists() and not unit.read_text().startswith(marker):
        raise ValueError('ownership')

    def ctl(*args, check=True):
        return subprocess.run(['systemctl','--user',*args], check=check,
                              stdout=subprocess.DEVNULL, timeout=12).returncode

    if action == 'remove':
        if unit.exists():
            ctl('disable','--now',unit.name)
            unit.unlink()
        for file in (data,script):
            file.unlink(missing_ok=True)
        ctl('daemon-reload')
        return {'removed': True}

    # Confirm the remote route reaches this exact desktop before changing anything.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with socket.create_connection((config['desktop'],config['port']),5,source_address=(config['host'],0)) as sock:
        with context.wrap_socket(sock) as tls:
            if hashlib.sha256(tls.getpeercert(True)).hexdigest() != config['pin']:
                raise ValueError('identity')
            if probe:
                start=time.monotonic()
                tls.sendall(('GET /transfer/setup HTTP/1.1\r\nHost: '+config['desktop']+
                             '\r\nAuthorization: Bearer '+probe+'\r\nConnection: close\r\n\r\n').encode())
                response=http.client.HTTPResponse(tls)
                response.begin()
                length=256*1024
                if response.status!=200 or len(response.read(length))!=length:
                    raise ValueError('probe failed')
                metrics['bytes_per_second']=int(length/max(0.001,time.monotonic()-start))
    if unit.exists() and data.exists() and script.exists() and script.read_bytes()==source:
        try:
            saved = json.loads(data.read_text())
        except ValueError:
            saved = None
        if (saved==config and ctl('is-active',unit.name,check=False)==0
                and ctl('is-enabled',unit.name,check=False)==0):
            return {'listen':config['listen'],**metrics}
    if not config.get('listen'):
        with socket.socket() as sock:
            sock.bind((config['host'],0))
            config['listen'] = sock.getsockname()[1]
    folder.mkdir(parents=True, exist_ok=True)
    unit.parent.mkdir(parents=True, exist_ok=True)

    def write(path, content):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
            out.write(content)
        os.replace(out.name,path)

    previous = {path:path.read_bytes() if path.exists() else None for path in (script,data,unit)}
    try:
        write(script,source)
        write(data,json.dumps(config).encode())
        write(unit,(marker+'[Unit]\nDescription=Stellar Secretary relay\n[Service]\n'
            f'ExecStart=/usr/bin/python3 -I "%h/.local/share/{name}/forward.py"\n'
            'NoNewPrivileges=true\nRestart=always\nRestartSec=5\n[Install]\nWantedBy=default.target\n').encode())
        ctl('daemon-reload')
        ctl('enable',unit.name)
        ctl('restart',unit.name)
        time.sleep(.6)
        ctl('is-active',unit.name)
    except Exception:
        # Never leave a new listener running when initial setup fails.
        if previous[unit] is None and unit.exists():
            ctl('disable','--now',unit.name,check=False)
        for path,content in previous.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                write(path,content)
        ctl('daemon-reload',check=False)
        if previous[unit] is not None:
            ctl('restart',unit.name,check=False)
        raise
    return {'listen':config['listen'],**metrics}


if __name__=='__main__':
    asyncio.run(serve(json.loads(Path(__file__).with_name('config.json').read_text())))
