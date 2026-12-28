
import socket
from types import SimpleNamespace

import pytest

import network_scanner


def test_normalize_mac():
    assert (
        network_scanner.normalize_mac(
            "aa-bb-cc-dd-ee-ff"
        )
        is None
    )

    assert (
        network_scanner.normalize_mac(
            "AA:BB:CC:DD:EE:10"
        )
        == "AA:BB:CC:DD:EE:10"
    )


def test_normalize_mac_rejects_invalid_values():
    assert network_scanner.normalize_mac(None) is None
    assert network_scanner.normalize_mac("INVALID") is None
    assert (
        network_scanner.normalize_mac(
            "00:00:00:00:00:00"
        )
        is None
    )


def test_parse_windows_arp_output():
    output = """
Interface: 192.168.1.10 --- 0x8
  Internet Address      Physical Address      Type
  192.168.1.1           aa-bb-cc-dd-ee-01     dynamic
  192.168.1.20          aa-bb-cc-dd-ee-20     dynamic
"""

    result = network_scanner.parse_neighbor_output(
        output
    )

    assert result["192.168.1.1"] == "AA:BB:CC:DD:EE:01"
    assert result["192.168.1.20"] == "AA:BB:CC:DD:EE:20"


def test_parse_linux_neighbor_output():
    output = """
192.168.1.1 dev eth0 lladdr aa:bb:cc:dd:ee:01 REACHABLE
192.168.1.20 dev eth0 lladdr aa:bb:cc:dd:ee:20 STALE
"""

    result = network_scanner.parse_neighbor_output(
        output
    )

    assert result["192.168.1.1"] == "AA:BB:CC:DD:EE:01"
    assert result["192.168.1.20"] == "AA:BB:CC:DD:EE:20"


def test_get_local_networks(monkeypatch):
    address = SimpleNamespace(
        family=socket.AF_INET,
        address="192.168.1.10",
        netmask="255.255.255.0",
    )

    monkeypatch.setattr(
        network_scanner.psutil,
        "net_if_addrs",
        lambda: {"Ethernet": [address]},
    )

    monkeypatch.setattr(
        network_scanner.psutil,
        "net_if_stats",
        lambda: {
            "Ethernet": SimpleNamespace(isup=True)
        },
    )

    result = network_scanner.get_local_networks()

    assert len(result) == 1
    assert result[0]["interface"] == "Ethernet"
    assert result[0]["network"] == "192.168.1.0/24"


def test_get_local_networks_includes_larger_private_subnet(
    monkeypatch,
):
    address = SimpleNamespace(
        family=socket.AF_INET,
        address="10.10.1.10",
        netmask="255.255.254.0",
    )

    monkeypatch.setattr(
        network_scanner.psutil,
        "net_if_addrs",
        lambda: {"Ethernet": [address]},
    )

    monkeypatch.setattr(
        network_scanner.psutil,
        "net_if_stats",
        lambda: {
            "Ethernet": SimpleNamespace(isup=True)
        },
    )

    result = network_scanner.get_local_networks()

    assert len(result) == 1
    assert result[0]["network"] == "10.10.0.0/23"


def test_scan_finds_ping_and_arp_devices(monkeypatch):
    monkeypatch.setattr(
        network_scanner,
        "get_local_networks",
        lambda: [
            {"network": "192.168.1.0/24"}
        ],
    )

    monkeypatch.setattr(
        network_scanner,
        "read_arp_table",
        lambda: {
            "192.168.1.20": "AA:BB:CC:DD:EE:20",
            "192.168.1.30": "AA:BB:CC:DD:EE:30",
        },
    )

    def fake_ping(ip):
        return ip, ip == "192.168.1.20"

    monkeypatch.setattr(
        network_scanner,
        "ping_host",
        fake_ping,
    )

    result = network_scanner.scan_local_network(
        "192.168.1.0/24"
    )

    assert result["scanned_hosts"] == 254
    assert result["found_count"] == 2

    devices = {
        item["ip_address"]: item
        for item in result["devices"]
    }

    assert devices["192.168.1.20"]["responds_to_ping"] is True
    assert devices["192.168.1.30"]["responds_to_ping"] is False

    assert (
        devices["192.168.1.30"]["mac_address"]
        == "AA:BB:CC:DD:EE:30"
    )

    assert "arp" in devices["192.168.1.30"]["discovery_method"]


def test_scan_rejects_network_not_connected_to_server(
    monkeypatch,
):
    monkeypatch.setattr(
        network_scanner,
        "get_local_networks",
        lambda: [
            {"network": "192.168.1.0/24"}
        ],
    )

    with pytest.raises(ValueError):
        network_scanner.scan_local_network(
            "10.0.0.0/24"
        )


def test_scan_rejects_large_network(monkeypatch):
    monkeypatch.setattr(
        network_scanner,
        "get_local_networks",
        lambda: [
            {"network": "10.0.0.0/16"}
        ],
    )

    with pytest.raises(ValueError):
        network_scanner.scan_local_network(
            "10.0.0.0/16"
        )


def test_scan_rejects_invalid_network():
    with pytest.raises(ValueError):
        network_scanner.scan_local_network(
            "invalid-network"
        )


def test_ping_host_handles_missing_ping_command(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("ping command not found")

    monkeypatch.setattr(
        network_scanner.subprocess,
        "run",
        fail,
    )

    ip, responds = network_scanner.ping_host(
        "192.168.1.20"
    )

    assert ip == "192.168.1.20"
    assert responds is False
