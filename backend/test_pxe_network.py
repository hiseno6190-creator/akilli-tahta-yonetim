import socket
from types import SimpleNamespace

import pxe_network


def test_reports_selected_ethernet_interface(monkeypatch):
    monkeypatch.setenv("PXE_INTERFACE", "Ethernet")
    monkeypatch.delenv("PXE_SERVER_IP", raising=False)
    monkeypatch.setattr(
        pxe_network.psutil,
        "net_if_addrs",
        lambda: {
            "Ethernet": [
                SimpleNamespace(
                    family=socket.AF_INET,
                    address="192.168.7.253",
                    netmask="255.255.248.0",
                )
            ],
            "Wi-Fi": [
                SimpleNamespace(
                    family=socket.AF_INET,
                    address="169.254.74.170",
                    netmask="255.255.0.0",
                )
            ],
        },
    )
    monkeypatch.setattr(
        pxe_network.psutil,
        "net_if_stats",
        lambda: {"Ethernet": SimpleNamespace(isup=True)},
    )

    result = pxe_network.get_pxe_network_status()

    assert result["ready"] is True
    assert result["server_ip"] == "192.168.7.253"
    assert result["network"] == "192.168.0.0/21"
    assert result["interface"] == "Ethernet"
    assert result["services_started"] is False
    assert result["dhcp_mode"] == "existing_school_dhcp_untouched"


def test_rejects_configured_ip_not_assigned_to_interface(monkeypatch):
    monkeypatch.setenv("PXE_INTERFACE", "Ethernet")
    monkeypatch.setenv("PXE_SERVER_IP", "192.168.7.250")
    monkeypatch.setattr(
        pxe_network.psutil,
        "net_if_addrs",
        lambda: {
            "Ethernet": [
                SimpleNamespace(
                    family=socket.AF_INET,
                    address="192.168.7.253",
                    netmask="255.255.248.0",
                )
            ]
        },
    )
    monkeypatch.setattr(
        pxe_network.psutil,
        "net_if_stats",
        lambda: {"Ethernet": SimpleNamespace(isup=True)},
    )

    result = pxe_network.get_pxe_network_status()

    assert result["ready"] is False
    assert "configured_server_ip_not_assigned_to_interface" in result["reason"]


def test_reports_missing_interface_as_not_ready(monkeypatch):
    monkeypatch.setenv("PXE_INTERFACE", "Ethernet")
    monkeypatch.delenv("PXE_SERVER_IP", raising=False)
    monkeypatch.setattr(pxe_network.psutil, "net_if_addrs", lambda: {})
    monkeypatch.setattr(pxe_network.psutil, "net_if_stats", lambda: {})

    result = pxe_network.get_pxe_network_status()

    assert result["ready"] is False
    assert result["reason"] == "selected_interface_or_ipv4_not_found"
    assert result["services_started"] is False
