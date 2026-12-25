
import ipaddress
import platform
import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor

import psutil

MAX_SCAN_HOSTS = 1024


def get_local_networks():
    networks = {}

    for name, addresses in psutil.net_if_addrs().items():
        stats = psutil.net_if_stats().get(name)

        if not stats or not stats.isup:
            continue

        for address in addresses:
            if address.family != socket.AF_INET:
                continue
            if not address.address or not address.netmask:
                continue

            try:
                ip = ipaddress.ip_address(address.address)
                network = ipaddress.ip_network(
                    f"{address.address}/{address.netmask}",
                    strict=False,
                )
            except ValueError:
                continue

            if (
                ip.is_loopback
                or ip.is_link_local
                or not ip.is_private
                or network.num_addresses - 2 > MAX_SCAN_HOSTS
            ):
                continue

            networks[str(network)] = {
                "interface": name,
                "ip_address": str(ip),
                "network": str(network),
                "netmask": str(network.netmask),
            }

    return list(networks.values())


def ping_host(ip):
    if platform.system().lower() == "windows":
        command = ["ping", "-n", "1", "-w", "500", ip]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        command = ["ping", "-c", "1", "-W", "1", ip]
        flags = 0

    try:
        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2,
            creationflags=flags,
        )
        return ip, result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return ip, False


def read_arp_table():
    try:
        result = subprocess.run(
            ["arp", "-a"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=(
                getattr(subprocess, "CREATE_NO_WINDOW", 0)
                if platform.system().lower() == "windows"
                else 0
            ),
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}

    entries = {}
    ip_pattern = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
    mac_pattern = re.compile(
        r"(?i)(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}"
    )

    for line in result.stdout.splitlines():
        ip_match = ip_pattern.search(line)
        mac_match = mac_pattern.search(line)

        if ip_match and mac_match:
            try:
                ip = str(ipaddress.ip_address(ip_match.group()))
                mac = mac_match.group().replace("-", ":").upper()
                entries[ip] = mac
            except ValueError:
                pass

    return entries


def scan_local_network(network_cidr):
    try:
        network = ipaddress.ip_network(network_cidr, strict=False)
    except ValueError:
        raise ValueError("Geçersiz ağ adresi.")

    if network.version != 4:
        raise ValueError("Yalnızca IPv4 ağları taranabilir.")

    allowed = {
        item["network"] for item in get_local_networks()
    }

    if str(network) not in allowed:
        raise ValueError(
            "Yalnızca bu bilgisayarın bağlı olduğu yerel ağ taranabilir."
        )

    host_count = network.num_addresses - 2

    if host_count < 1 or host_count > MAX_SCAN_HOSTS:
        raise ValueError("Ağ tarama boyutu sınırı aşıldı.")

    ips = [str(ip) for ip in network.hosts()]

    with ThreadPoolExecutor(max_workers=64) as executor:
        ping_results = dict(executor.map(ping_host, ips))

    arp = read_arp_table()
    devices = []

    for ip in ips:
        mac = arp.get(ip)
        responds = ping_results.get(ip, False)

        if responds or mac:
            devices.append({
                "ip_address": ip,
                "mac_address": mac,
                "responds_to_ping": responds,
            })

    return {
        "network": str(network),
        "scanned_hosts": len(ips),
        "found_count": len(devices),
        "devices": devices,
    }
