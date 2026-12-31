"""Desktop-only deployment. SSH uses existing host trust and key authentication."""
import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from .background_process import hidden_console

TAIL = ipaddress.ip_network('100.64.0.0/10')


def address(node):
    for value in node.get('TailscaleIPs',[]):
        if ipaddress.ip_address(value) in TAIL:
            return value


def terminal_hosts():
    base = Path.home()
    if sys.platform=='darwin':
        base = base/'Library/Application Support'
    elif sys.platform=='win32':
        base = Path(os.environ.get('APPDATA',base/'AppData/Roaming'))
    else:
        base = base/'.local/share'
    hosts = set()
    for path in (base/'StellarSmartTerminal/mobile_private').glob('phone*.json'):
        try:
            for item in json.loads(path.read_text()).get('relayRoutes',[]):
                hosts.add(item['host'])
        except (OSError, AttributeError, ValueError, KeyError, TypeError):
            continue
    return hosts


def discover(recommend=False):
    cli = shutil.which('tailscale')
    if not cli:
        cli = ('/Applications/Tailscale.app/Contents/MacOS/Tailscale' if sys.platform=='darwin'
               else str(Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Tailscale/tailscale.exe'))
    try:
        raw = subprocess.run([cli,'status','--json'], capture_output=True,timeout=6,check=True,**hidden_console())
        data = json.loads(raw.stdout)
        desktop = address(data['Self'])
        if not desktop or data.get('BackendState')!='Running':
            raise ValueError()
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        raise ValueError('请先连接 Tailscale') from None
    known = terminal_hosts() if recommend else set()
    hosts, phones = [], []
    for node in data['Peer'].values():
        ip = address(node)
        if not ip or not node.get('Online'):
            continue
        entry = dict(ip=ip,name=str(node.get('HostName') or ip)[:100])
        if node.get('OS')=='linux':
            hosts.append(dict(entry,recommended=ip in known))
        if node.get('OS') in ('iOS','android'):
            phones.append(entry)
    return dict(desktop=desktop,hosts=sorted(hosts,key=lambda h:not h['recommended']),phones=phones)


def deploy(config):
    if not re.fullmatch('[a-f0-9]{32}',config['id']) or not re.fullmatch('[A-Za-z_][A-Za-z0-9_.-]{0,62}',config['user']):
        raise ValueError('请检查 SSH 用户名')
    if any(ipaddress.ip_address(config[k]) not in TAIL for k in ('host','phone','desktop')):
        raise ValueError('请先连接 Tailscale')
    root = Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))
    source = (root/'relay/secretary_forward.py').read_bytes()
    payload = {k:v for k,v in config.items() if k!='user'}
    program = ("import base64,json\nsrc=base64.b64decode("+repr(base64.b64encode(source))+")\n"
               "ns={'__name__':'relay'}\nexec(compile(src,'forward.py','exec'),ns)\n"
               "print(json.dumps(ns['manage']("+repr(payload)+",src)))\n")
    command = ['ssh','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oConnectTimeout=6',
               '-oClearAllForwardings=yes','-oForwardAgent=no','-l',config['user'],config['host'],
               '/usr/bin/python3 -I -']
    try:
        result = subprocess.run(command,input=program.encode(),timeout=50,capture_output=True,check=True,**hidden_console())
        reply = json.loads(result.stdout.splitlines()[-1])
        if config['action']=='remove' and reply.get('removed') is True:
            return None
        if type(reply.get('listen')) is int and 1024<=reply['listen']<=65535:
            return reply['listen']
    except subprocess.CalledProcessError as exc:
        if exc.returncode==255:
            raise ValueError('请先在系统终端确认 SSH 主机并配置密钥登录') from None
    except (OSError, subprocess.SubprocessError, IndexError, ValueError, AttributeError):
        pass
    raise ValueError('中继操作失败，请检查 SSH、Python 3、systemd 和网络权限')
