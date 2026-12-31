import http.client
import ipaddress
import json
import socket
import ssl
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from secretary import company_network
from secretary.mobile import digest
from secretary.server import Service


class CompanyNetworkTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.service = Service(directory.name)
        self.addCleanup(lambda: self.service and self.service.close())
        self.mobile = self.service.mobile
        self.mode = self.service.archive.set_company_mode

    def grant(self, *routes):
        return self.mobile.set_company_routes(list(routes), self.mobile.status()['policy_id'])

    def test_switch_disconnects_existing_tls_and_preserves_normal_pairing(self):
        m = self.mobile
        port = m.enable(bind='127.0.0.1', advertise=False)['port']
        with patch('secretary.mobile.addresses', return_value=['127.0.0.1']):
            m.invitation()
        m.state['devices']['fixture'] = dict(name='Test', created='', hash=digest('fixture-token'))
        context = ssl.create_default_context(cafile=str(m.root/'certificate.pem'))
        context.check_hostname = False
        client = http.client.HTTPSConnection('127.0.0.1', port, timeout=3, context=context)
        self.addCleanup(client.close)
        client.request('GET', '/status', headers={'Authorization':'Bearer fixture-token'})
        self.assertTrue(json.load(client.getresponse())['connected'])
        self.assertTrue(m.connections)
        self.mode(True)
        self.assertIsNone(m.invite)
        self.assertFalse(m.status()['enabled'])
        self.assertEqual(client.sock.recv(1), b'')
        with self.assertRaises(OSError):
            socket.create_connection(('127.0.0.1',port), timeout=1).close()
        with self.assertRaises(ValueError):
            m.enable()
        with patch('secretary.federation.remote') as remote:
            with self.assertRaises(ValueError):
                m.federation.request({'urls':['https://100.64.0.5:443']}, '/status')
            remote.assert_not_called()
        self.mode(False)
        self.assertEqual(m.status()['port'], port)
        self.assertEqual(m.device('fixture-token'), 'fixture')

    def test_grants_do_not_survive_restart(self):
        m = self.mobile
        m.enable(bind='127.0.0.1', advertise=False)
        self.mode(True)
        with patch('secretary.company_network.local_interfaces', side_effect=lambda:iter([ipaddress.ip_interface('127.0.0.1/8')])):
            self.grant('lan')
            self.assertTrue(m.status()['enabled'])
        root = self.service.archive.root
        self.service.close()
        self.service = None
        with patch('secretary.mobile.Mobile.enable') as enable:
            other = Service(root)
            try:
                enable.assert_not_called()
                self.assertTrue(other.mobile.company)
                self.assertFalse(other.mobile.status()['enabled'])
                self.assertTrue(other.mobile.state['enabled'])
                self.assertEqual(other.mobile.status()['company_routes'], [])
            finally:
                other.close()

    def test_nearby_grants_are_independent_and_stale_updates_fail(self):
        m = self.mobile
        self.mode(True)
        stale = m.status()['policy_id']
        with patch('secretary.mobile.sys.platform','darwin'), patch('secretary.peer_bridge.start') as start, patch('secretary.peer_bridge.stop') as stop:
            start.return_value.poll.return_value = None
            for route in ('wifi','bluetooth'):
                status = self.grant(route)
                self.assertEqual(status['addresses'], [])
                self.assertEqual(m.server.server_address[0], '127.0.0.1')
                self.assertEqual(start.call_args.args[-1], {route})
                with self.assertRaises(ValueError):
                    m.set_company_routes(['wifi','bluetooth'], stale)
                self.assertEqual(m.routes, {route})
            stop.assert_called_once()
            with patch('secretary.company_network.local_interfaces', return_value=iter([])):
                with self.assertRaises(ValueError):
                    self.grant('lan')
            self.assertFalse(m.status()['enabled'])
            self.assertFalse(m.routes)
            self.mode(False)
            self.assertFalse(m.status()['enabled'])

    def test_switch_stops_zeroconf_advertising(self):
        m = self.mobile
        discovery = MagicMock(spec=['unregister_service','close'])
        m.discovery = discovery
        m.info = object()
        self.mode(True)
        discovery.unregister_service.assert_called_once()
        discovery.close.assert_called_once()
        self.assertIsNone(m.discovery)

    def test_windows_adapter_names_and_virtual_exclusion(self):
        import ifaddr
        address = ifaddr.IP('192.168.33.4',24,'Ethernet 2')
        adapter = ifaddr.Adapter('adapter-id','Example network controller',[address])
        with patch('ifaddr.get_adapters',return_value=[adapter]), patch('secretary.company_network.sys.platform','win32'):
            self.assertEqual(list(company_network.local_interfaces()),[ipaddress.ip_interface('192.168.33.4/24')])
            adapter.nice_name = 'Virtual Ethernet'
            self.assertEqual(list(company_network.local_interfaces()),[])

    def test_federation_only_uses_granted_subnet(self):
        self.mode(True)
        m = self.mobile
        interface = ipaddress.ip_interface('192.168.22.10/24')
        lan = 'https://192.168.22.13:8443'
        peer = {'urls':['https://100.64.0.10:8443',lan,'https://10.10.10.10:8443']}
        with patch('secretary.company_network.local_interfaces', return_value=[interface]), patch('secretary.federation.remote') as remote:
            with self.assertRaises(ValueError):
                m.federation.request(peer, '/status')
            remote.assert_not_called()
            m.lan = interface
            m.routes = frozenset({'lan'})
            m.federation.request(peer, '/status')
            self.assertEqual(remote.call_args.args[0]['urls'], [lan])
            self.assertEqual(len(peer['urls']), 3)
            remote.side_effect = lambda *args: m.stop()
            with self.assertRaisesRegex(ValueError, '连接授权已变化'):
                m.federation.request(peer, '/status')

    def test_only_current_subnet_is_allowed(self):
        interface = ipaddress.ip_interface('192.168.22.10/24')
        with patch('secretary.company_network.local_interfaces', return_value=[interface]):
            self.assertTrue(company_network.allows(interface,'192.168.22.12'))
            for address in ('192.168.23.10','192.168.22.255','100.64.1.3','fd7a:115c:a1e0::1','203.0.113.25'):
                self.assertFalse(company_network.allows(interface,address))
        with patch('secretary.company_network.local_interfaces',return_value=[]):
            self.assertFalse(company_network.allows(interface,'192.168.22.12'))
        self.mode(True)
        for route in ('tailscale','relay','unknown'):
            with self.assertRaises(ValueError):
                self.grant(route)
