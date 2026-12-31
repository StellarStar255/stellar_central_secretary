"""Desktop-only deployment. SSH uses existing host trust with keys or a one-time password."""
import base64
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import socket
import shlex
import getpass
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
            hosts.append(dict(entry,recommended=ip in known,**profile(ip)))
        if node.get('OS') in ('iOS','android'):
            phones.append(entry)
    return dict(desktop=desktop,hosts=sorted(hosts,key=lambda h:not h['recommended']),phones=phones)


def profile(host):
    """Read literal OpenSSH Host blocks only. Never execute Match directives."""
    default = dict(alias=host,user=getpass.getuser(),ssh_port=22)
    try:
        lines = (Path.home()/'.ssh/config').read_text(encoding='utf-8').splitlines()
    except (OSError, UnicodeError):
        return default
    blocks=[]
    block=None
    for line in lines:
        try:
            words=shlex.split(line.replace('=', ' ', 1),comments=True)
        except ValueError:
            continue
        if len(words)<2:
            continue
        key=words[0].lower()
        if key=='match':
            block=None
        elif key=='host':
            block={'names':words[1:]}
            blocks.append(block)
        elif block is not None and key in ('hostname','user','port'):
            block.setdefault(key,words[1])
    for block in blocks:
        if block.get('hostname')!=host and host not in block['names']:
            continue
        alias=next((a for a in block['names'] if re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*',a)),host)
        port=block.get('port','22')
        return dict(alias=alias,user=block.get('user',default['user']),
                    ssh_port=int(port) if re.fullmatch('[0-9]{1,5}',port) and 0<int(port)<=65535 else 22)
    return default


def password_command(host, port, user, password, program):
    import paramiko
    class RequireKnownHost(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self, client, hostname, key):
            raise ValueError('SSH 主机尚未验证，请先在系统终端核对主机指纹')
    if not isinstance(password,str) or not password or len(password)>4096:
        raise ValueError('请输入 SSH 密码')
    try:
        with paramiko.SSHClient() as client:
            client.load_system_host_keys()
            client.set_missing_host_key_policy(RequireKnownHost())
            client.connect(host,port=port,username=user,password=password,look_for_keys=False,
                           allow_agent=False,timeout=6,auth_timeout=10,banner_timeout=8)
            stdin,stdout,stderr=client.exec_command('/usr/bin/python3 -I -',timeout=50)
            stdin.write(program)
            stdin.channel.shutdown_write()
            result=stdout.read(65536)
            errors=stderr.read(8192)
            status=stdout.channel.recv_exit_status()
            if status:
                raise subprocess.CalledProcessError(status,'ssh',stderr=errors)
            return result
    except paramiko.BadHostKeyException:
        raise ValueError('SSH 主机指纹已变化，已停止连接') from None
    except paramiko.BadAuthenticationType:
        raise ValueError('服务器不支持密码登录，请使用 SSH 密钥') from None
    except paramiko.AuthenticationException:
        raise ValueError('密码登录失败，请检查用户名和密码') from None
    except (socket.timeout,TimeoutError):
        raise ValueError('SSH 连接超时，请检查网络和端口') from None
    except (paramiko.SSHException,OSError):
        raise ValueError('无法连接 SSH，请检查主机和端口') from None


def deploy(config, *, password=None):
    if not re.fullmatch('[a-f0-9]{32}',config['id']) or not re.fullmatch('[A-Za-z_][A-Za-z0-9_.-]{0,62}',config['user']):
        raise ValueError('请检查 SSH 用户名')
    if any(ipaddress.ip_address(config[k]) not in TAIL for k in ('host','phone','desktop')):
        raise ValueError('请先连接 Tailscale')
    root = Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))
    source = (root/'relay/secretary_forward.py').read_bytes()
    port=config.get('ssh_port',22)
    if type(port) is not int or not 1<=port<=65535:
        raise ValueError('无法连接 SSH，请检查主机和端口')
    payload = {k:config[k] for k in ('host','phone','desktop','port','listen','id','pin','action')}
    if config.get('probe'):payload['probe']=config['probe']
    program = ("import base64,json\nsrc=base64.b64decode("+repr(base64.b64encode(source))+")\n"
               "ns={'__name__':'relay'}\nexec(compile(src,'forward.py','exec'),ns)\n"
               "print(json.dumps(ns['manage']("+repr(payload)+",src)))\n")
    try:
        if password is not None:
            output=password_command(config['host'],port,config['user'],password,program.encode())
        else:
            alias=profile(config['host'])['alias']
            command = ['ssh','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes','-oConnectTimeout=6',
                       '-oClearAllForwardings=yes','-oForwardAgent=no','-oHostName='+config['host'],
                       '-p',str(port),'-l',config['user'],alias,'/usr/bin/python3 -I -']
            output=subprocess.run(command,input=program.encode(),timeout=50,capture_output=True,
                                  check=True,**hidden_console()).stdout
        reply = json.loads(output.splitlines()[-1])
        if config['action']=='remove' and reply.get('removed') is True:
            return None
        if type(reply.get('listen')) is int and 1024<=reply['listen']<=65535:
            return reply
    except subprocess.CalledProcessError as exc:
        msg=(exc.stderr or b'').lower()
        if b'host identification has changed' in msg:
            raise ValueError('SSH 主机指纹已变化，已停止连接') from None
        if b'host key verification failed' in msg:
            raise ValueError('SSH 主机尚未验证，请先在系统终端核对主机指纹') from None
        if b'permission denied' in msg and exc.returncode==255:
            raise ValueError('SSH 密钥登录失败，请检查用户名或改用密码') from None
        if b'timed out' in msg:
            raise ValueError('SSH 连接超时，请检查网络和端口') from None
        if exc.returncode==255:
            raise ValueError('无法连接 SSH，请检查主机和端口') from None
        if b'identity' in msg or b'connectionrefusederror' in msg or b'probe failed' in msg:
            raise ValueError('中继无法验证电脑，请检查手机连接端口和网络权限') from None
        if b'systemctl' in msg or b'bus:' in msg:
            raise ValueError('请检查 Linux 用户级 systemd 服务') from None
    except subprocess.TimeoutExpired:
        raise ValueError('SSH 连接超时，请检查网络和端口') from None
    except (OSError, IndexError, ValueError, AttributeError) as exc:
        if isinstance(exc,ValueError) and not isinstance(exc,json.JSONDecodeError):
            raise
    raise ValueError('中继操作失败，请检查 SSH、Python 3、systemd 和网络权限')
