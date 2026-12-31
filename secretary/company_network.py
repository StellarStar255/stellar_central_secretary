"""Local interface selection for explicitly permitted company LAN connections."""
import ipaddress
import re
import sys

PRIVATE = tuple(map(ipaddress.ip_network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))


def local_interfaces():
    import ifaddr
    for adapter in ifaddr.get_adapters():
        # Ignore tunnels, overlay adapters and virtual bridges. Unknown adapters
        # are unavailable until we can identify them as a LAN interface.
        if sys.platform == 'win32' and re.search(
                r'virtual|tunnel|vpn|tailscale|wireguard|hyper-v|vmware|tap-|zerotier', adapter.nice_name, re.I):
            continue
        for address in adapter.ips:
            # ifaddr stores the Windows friendly name on the address.
            name = address.nice_name if sys.platform == 'win32' else adapter.name
            if not re.fullmatch(r'(?:en\w+|eth\d+|wl\w+|wi-fi|ethernet|以太网|wlan)(?: \d+)?', name, re.I):
                continue
            if not isinstance(address.ip, str) or not 1 <= address.network_prefix <= 30:
                continue
            interface = ipaddress.ip_interface(f'{address.ip}/{address.network_prefix}')
            if any(interface.network.subnet_of(net) for net in PRIVATE):
                yield interface


def allows(interface, address):
    if interface is None:
        return False
    try:
        peer = ipaddress.ip_address(address)
        return (peer in interface.network and peer not in
                (interface.network.network_address, interface.network.broadcast_address)
                and interface in local_interfaces())
    except (ValueError, OSError):
        return False
