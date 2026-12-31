"""Güvenli PXE ağ arayüzü keşfi ve hazırlık denetimleri.

Bu modül DHCP hizmeti başlatmaz, DHCP paketlerini yanıtlamaz ve ağ
yapılandırmasını değiştirmez. PXE hizmetleri için yalnızca doğru NIC/IP
bilgisini üretir.
"""
import ipaddress
import os
import socket

import psutil


def _ipv4_network(address, netmask):
    try:
        return ipaddress.ip_interface(f"{address}/{netmask}").network
    except (ValueError, TypeError):
        return None


def get_pxe_network_status():
    """PXE için seçilmiş fiziksel arayüzün kullanılabilirliğini raporla."""
    preferred_interface = os.getenv("PXE_INTERFACE", "Ethernet").strip()
    configured_ip = os.getenv("PXE_SERVER_IP", "").strip() or None

    addresses = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    candidates = []

    for interface_name, interface_addresses in addresses.items():
        if interface_name.casefold() != preferred_interface.casefold():
            continue

        interface_stats = stats.get(interface_name)
        is_up = bool(interface_stats and interface_stats.isup)

        for item in interface_addresses:
            if item.family != socket.AF_INET or not item.address or not item.netmask:
                continue

            try:
                ip = ipaddress.ip_address(item.address)
            except ValueError:
                continue

            network = _ipv4_network(item.address, item.netmask)
            if not network or ip.is_loopback or ip.is_link_local:
                continue

            candidates.append({
                "interface": interface_name,
                "ip_address": str(ip),
                "netmask": item.netmask,
                "prefix_length": network.prefixlen,
                "network": str(network),
                "is_up": is_up,
            })

    if not candidates:
        return {
            "ready": False,
            "interface": preferred_interface,
            "server_ip": configured_ip,
            "network": None,
            "reason": "selected_interface_or_ipv4_not_found",
            "dhcp_mode": "existing_school_dhcp_untouched",
            "services_started": False,
        }

    selected = next(
        (item for item in candidates if configured_ip and item["ip_address"] == configured_ip),
        candidates[0],
    )

    reasons = []
    if not selected["is_up"]:
        reasons.append("interface_down")
    if configured_ip and selected["ip_address"] != configured_ip:
        reasons.append("configured_server_ip_not_assigned_to_interface")

    return {
        "ready": not reasons,
        "interface": selected["interface"],
        "server_ip": selected["ip_address"],
        "configured_server_ip": configured_ip,
        "netmask": selected["netmask"],
        "prefix_length": selected["prefix_length"],
        "network": selected["network"],
        "interface_up": selected["is_up"],
        "reason": ",".join(reasons) if reasons else "network_interface_ready",
        "dhcp_mode": "existing_school_dhcp_untouched",
        "services_started": False,
        "next_phase": "proxy_dhcp_and_tftp_require_explicit_network_and_firmware_validation",
    }
