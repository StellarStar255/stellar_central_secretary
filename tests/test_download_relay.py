import asyncio
import json
from pathlib import Path
import subprocess
import secrets
import socket
import threading
import tempfile
import unittest
from unittest.mock import patch

from secretary.server import Service
from secretary import download_relay
from relay.secretary_forward import forward, manage


class RelayTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        service=Service(folder.name)
        self.addCleanup(service.close)
        self.m=service.mobile
        self.nodes=dict(desktop='100.64.0.3',hosts=[dict(ip='100.64.0.4')],phones=[dict(ip='100.64.0.5')])
        self.fields=dict(user='fixture',device='fixture',host='100.64.0.4',phone='100.64.0.5',approved=True)

    def call(self,action,**kwargs):
        return self.m.manage_relay(dict(action=action,policy_id=self.m.policy_id,**kwargs))

    def test_opt_in_and_company(self):
        m=self.m
        with patch.object(download_relay,'discover',return_value=self.nodes) as discover, patch.object(download_relay,'deploy',return_value={"listen":59321}) as deploy:
            for mode in (False,True):
                m.service.archive.set_company_mode(mode)
                self.assertFalse(m.status()['enabled'])
                for action in ('discover','install','repair','remove'):
                    with self.assertRaises(ValueError):self.call(action,**self.fields)
            discover.assert_not_called()
            deploy.assert_not_called()

    def test_install_sync_toggle_repair_revoke(self):
        m=self.m
        m.enable(advertise=False,bind='127.0.0.1')
        m.state['devices']['fixture']=dict(name='Example',created='',hash='abc')
        with patch.object(download_relay,'discover',return_value=self.nodes),patch.object(download_relay,'deploy',return_value={"listen":59321}) as deploy:
            for bad in (dict(phone='100.63.0.1'),dict(host='100.66.0.2'),dict(approved=False),dict(device='other')):
                with self.assertRaises(ValueError):self.call('install',**{**self.fields,**bad})
            deploy.assert_not_called()
            self.call('install',**self.fields)
            self.assertEqual(m.relay_config('fixture'),'100.64.0.4:59321')
            self.assertIsNone(m.relay_config('other'))
            self.call('toggle',enabled=False)
            self.assertIsNone(m.relay_config('fixture'))
            self.call('toggle',enabled=True)
            self.call('repair')
            m.service.archive.set_company_mode(True)
            self.assertIsNone(m.relay_config('fixture'))
            with self.assertRaises(ValueError):self.call('repair')
            m.service.archive.set_company_mode(False)
            self.assertEqual(m.relay_config('fixture'),'100.64.0.4:59321')
            m.revoke('fixture')
            self.assertIsNone(m.relay_config('fixture'))
            self.call('remove',approved=True)
            self.assertNotIn('download_relay',m.state)

    def test_deployment_with_real_pinned_gateway_and_isolated_unit(self):
        m=self.m
        port=m.enable(advertise=False,bind='127.0.0.1')['port']
        settings=dict(id='b'*32,host='127.0.0.1',desktop='127.0.0.1',phone='100.64.7.7',
                      action='install',listen=0,port=port,pin=m.fingerprint)
        root=m.root
        source=Path('relay/secretary_forward.py').read_bytes()
        with patch('pathlib.Path.home',return_value=root),patch('os.umask'),patch('subprocess.run') as system:
            system.return_value.returncode=0
            with self.assertRaisesRegex(ValueError,'identity'):
                manage(dict(settings,pin='0'*64),source)
            system.assert_not_called()
            m.relay_probe=secrets.token_hex(32)
            result=manage(dict(settings,probe=m.relay_probe),source)
            self.assertGreater(result.pop('bytes_per_second'),0)
            self.assertIsNone(m.relay_probe)
            self.assertGreaterEqual(result['listen'],1024)
            unit,=root.glob('.config/systemd/user/stellar-secretary-*.service')
            self.assertIn('Restart=always',unit.read_text())
            script,=root.glob('.local/share/stellar-secretary-*/forward.py')
            other=script.with_name('keep')
            other.write_text('unchanged')
            script.write_text('damaged')
            repaired=manage(dict(settings,action='repair',**result),source)
            self.assertEqual(repaired,result)
            self.assertEqual(script.read_bytes(),source)
            system.reset_mock()
            manage(dict(settings,action='repair',**result),source)
            self.assertEqual([call.args[0][2] for call in system.call_args_list],['is-active','is-enabled'])
            manage(dict(settings,action='remove'),source)
            self.assertFalse(unit.exists())
            self.assertFalse(script.exists())
            self.assertEqual(other.read_text(),'unchanged')
            def fail_enable(args,**kwargs):
                if args[2]=='enable':raise subprocess.CalledProcessError(1,args)
                return subprocess.CompletedProcess(args,0)
            system.side_effect=fail_enable
            with self.assertRaises(subprocess.CalledProcessError):manage(settings.copy(),source)
            self.assertFalse(unit.exists())
            self.assertFalse(script.exists())

    def test_changed_mode_during_discovery_prevents_install(self):
        self.m.enable(advertise=False,bind='127.0.0.1')
        self.m.state['devices']['fixture']=dict(name='Test',created='',hash='abc')
        def change_mode(_):
            self.m.service.archive.set_company_mode(True)
            return self.nodes
        with patch.object(download_relay,'discover',side_effect=change_mode),patch.object(download_relay,'deploy') as deploy:
            with self.assertRaises(ValueError):self.call('install',**self.fields)
            deploy.assert_not_called()
            self.assertIsNone(self.m.status()['relay'])

    def test_discovery_filters_offline_and_only_reads_opted_in_hints(self):
        def node(os,ip,online=True):
            return dict(OS=os,TailscaleIPs=[ip],HostName='test',Online=online)
        data=dict(BackendState='Running',Self=node('linux','100.64.7.1'),Peer={
            'a':node('linux','100.64.7.2'),'b':node('linux','100.64.7.3'),
            'c':node('linux','100.64.7.4',False),'d':node('iOS','100.64.7.5'),
            'e':node('linux','192.0.2.2')})
        with patch.object(download_relay,'terminal_hosts',return_value={'100.64.7.3'}) as saved,patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,json.dumps(data).encode())):
            results=download_relay.discover()
            saved.assert_not_called()
            self.assertEqual(len(results['hosts']),2)
            self.assertEqual(len(results['phones']),1)
            self.assertEqual(download_relay.discover(True)['hosts'][0]['ip'],'100.64.7.3')

    def test_no_discovery_without_paired_device(self):
        self.m.enable(advertise=False,bind='127.0.0.1')
        with patch.object(download_relay,'discover') as discover:
            with self.assertRaises(ValueError):self.call('discover')
            discover.assert_not_called()

    def test_password_never_saved_or_replayed(self):
        m=self.m
        m.enable(advertise=False,bind='127.0.0.1')
        m.state['devices']['fixture']=dict(name='Example',created='',hash='abc')
        secret=secrets.token_hex(12)
        with patch.object(download_relay,'discover',return_value=self.nodes),patch.object(download_relay,'deploy',return_value={'listen':55555,'bytes_per_second':123456}) as deploy:
            result=self.call('install',**self.fields,auth='password',password=secret)
            self.assertEqual(result['relay']['bytes_per_second'],123456)
            self.assertNotIn(secret,json.dumps(result)+m.path.read_text()+str(deploy.call_args.args))
            self.assertIsNone(m.relay_probe)
            m.maintain_relay(m.policy_id)
            deploy.assert_called_once()
            with self.assertRaises(ValueError):self.call('remove',approved=True)
            deploy.assert_called_once()

    def test_open_ssh_alias(self):
        root=self.m.root
        (root/'.ssh').mkdir(parents=True)
        (root/'.ssh/config').write_text('Host sample-node\n User sample\n HostName 100.64.5.4\n Port 2022\n')
        with patch('pathlib.Path.home',return_value=root):
            self.assertEqual(download_relay.profile('100.64.5.4'),dict(alias='sample-node',user='sample',ssh_port=2022))

    def test_password_session_on_loopback(self):
        import paramiko
        password=secrets.token_hex(20)
        key=paramiko.RSAKey.generate(2048)
        executed=threading.Event()
        class Fixture(paramiko.ServerInterface):
            def check_auth_password(self,user,value):
                return paramiko.AUTH_SUCCESSFUL if user=='fixture' and value==password else paramiko.AUTH_FAILED
            def check_channel_request(self,kind,chanid):
                return paramiko.OPEN_SUCCEEDED if kind=='session' else paramiko.OPEN_FAILED_ADMINISTRATIVELY_PROHIBITED
            def check_channel_exec_request(self,channel,command):
                if command!=b'/usr/bin/python3 -I -':return False
                executed.set()
                return True
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            sock.listen()
            sock.settimeout(8)
            port=sock.getsockname()[1]
            def serve():
                with paramiko.Transport(sock.accept()[0]) as transport:
                    transport.add_server_key(key)
                    transport.start_server(server=Fixture())
                    channel=transport.accept(8)
                    if channel and executed.wait(8):
                        channel.settimeout(8)
                        data=channel.makefile('rb').read()
                        if data==b'fixture':channel.sendall(b'ok')
                        channel.send_exit_status(0)
                        channel.close()
            thread=threading.Thread(target=serve,daemon=True)
            thread.start()
            keys=paramiko.HostKeys()
            keys.add(f'[127.0.0.1]:{port}',key.get_name(),key)
            with patch.object(paramiko.SSHClient,'load_system_host_keys',lambda client:client.get_host_keys().update(keys)):
                self.assertEqual(download_relay.password_command('127.0.0.1',port,'fixture',password,b'fixture'),b'ok')
            thread.join(8)
            self.assertFalse(thread.is_alive())

    def test_safe_ssh_diagnostics(self):
        config=dict(self.fields,id='a'*32,desktop=self.nodes['desktop'],port=4567,listen=0,action='install',pin='a'*64)
        for message,label in [(b'Permission denied (publickey,password).','密钥登录失败'),(b'Host key verification failed','尚未验证'),(b'REMOTE HOST IDENTIFICATION HAS CHANGED','指纹已变化'),(b'Connection timed out','超时')]:
            error=subprocess.CalledProcessError(255,'ssh',stderr=message)
            with patch('subprocess.run',side_effect=error),self.assertRaisesRegex(ValueError,label):
                download_relay.deploy(config)

    def test_ssh_inputs_and_command(self):
        config=dict(self.fields,id='a'*32,desktop=self.nodes['desktop'],port=4567,listen=0,action='install',pin='a'*64)
        with patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,b'{"listen":34567}')) as run:
            for invalid in ('-option','a;b','a b',''):
                with self.assertRaises(ValueError):download_relay.deploy(dict(config,user=invalid))
            run.assert_not_called()
            self.assertEqual(download_relay.deploy(config)['listen'],34567)
            self.assertIn('-oStrictHostKeyChecking=yes',run.call_args.args[0])
            compile(run.call_args.kwargs['input'],'remote','exec')


class ForwarderTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_selected_source_reaches_gateway(self):
        async def echo(reader,writer):
            writer.write(await reader.read(512))
            await writer.drain()
            writer.close()
        async with await asyncio.start_server(echo,'127.0.0.1',0) as backend:
            settings=dict(host='127.0.0.1',desktop='127.0.0.1',port=backend.sockets[0].getsockname()[1],phone='127.0.0.1')
            async with await asyncio.start_server(lambda r,w:forward(r,w,settings,asyncio.Semaphore(1)),'127.0.0.1',0) as server:
                for allowed in (True,False):
                    if not allowed:settings['phone']='100.64.5.8'
                    reader,writer=await asyncio.open_connection('127.0.0.1',server.sockets[0].getsockname()[1])
                    if allowed:writer.write(b'example')
                    self.assertEqual(await asyncio.wait_for(reader.read(512),3),b'example' if allowed else b'')
                    writer.close()
                    await writer.wait_closed()
