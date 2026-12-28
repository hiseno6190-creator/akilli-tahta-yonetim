
import ipaddress
import platform
import re
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import psutil


MAX_SCAN_HOSTS = 4094
MAX_WORKERS = 96
PING_TIMEOUT_SECONDS = 1.5

IP_PATTERN = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
MAC_PATTERN = re.compile(
    r"(?i)(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}"
)


def normalize_mac(value):
    if not value:
        return None

    mac = value.replace("-", ":").upper()

    if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", mac):
        return None

    first_byte = int(mac[:2], 16)

    # Broadcast, multicast ve sıfır MAC adreslerini kabul etme.
    if first_byte & 1:
        return None

    if mac == "00:00:00:00:00:00":
        return None

    return mac


def get_local_networks():
    networks = {}
    interface_addresses = psutil.net_if_addrs()
    interface_stats = psutil.net_if_stats()

    for name, addresses in interface_addresses.items():
        stats = interface_stats.get(name)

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

            host_count = network.num_addresses - 2

            if (
                ip.is_loopback
                or ip.is_link_local
                or not ip.is_private
                or host_count < 1
                or host_count > MAX_SCAN_HOSTS
            ):
                continue

            key = (name, str(network))

            networks[key] = {
                "interface": name,
                "ip_address": str(ip),
                "network": str(network),
                "netmask": str(network.netmask),
            }

    return list(networks.values())


def ping_host(ip):
    system = platform.system().lower()

    if system == "windows":
        command = [
            "ping",
            "-n",
            "1",
            "-w",
            "350",
            ip,
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        command = [
            "ping",
            "-c",
            "1",
            "-W",
            "1",
            ip,
        ]
        flags = 0

    try:
        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=PING_TIMEOUT_SECONDS,
            creationflags=flags,
            check=False,
        )

        return ip, result.returncode == 0

    except (OSError, subprocess.TimeoutExpired):
        return ip, False


def parse_neighbor_output(output):
    entries = {}

    for line in output.splitlines():
        ip_match = IP_PATTERN.search(line)
        mac_match = MAC_PATTERN.search(line)

        if not ip_match or not mac_match:
            continue

        try:
            ip = str(ipaddress.ip_address(ip_match.group()))
        except ValueError:
            continue

        mac = normalize_mac(mac_match.group())

        if mac:
            entries[ip] = mac

    return entries


def read_arp_table():
    system = platform.system().lower()

    if system == "windows":
        commands = [
            ["arp", "-a"],
        ]
    else:
        commands = [
            ["ip", "neigh", "show"],
            ["arp", "-a"],
        ]

    entries = {}

    for command in commands:
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=(
                    getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    if system == "windows"
                    else 0
                ),
                check=False,
            )

            if result.returncode != 0:
                continue

            entries.update(
                parse_neighbor_output(result.stdout)
            )

        except (OSError, subprocess.TimeoutExpired):
            continue

    return entries


def scan_local_network(network_cidr):
    started_at = time.monotonic()

    try:
        network = ipaddress.ip_network(
            network_cidr,
            strict=False,
        )
    except ValueError:
        raise ValueError("Geçersiz ağ adresi.")

    if network.version != 4:
        raise ValueError("Yalnızca IPv4 ağları taranabilir.")

    allowed_networks = {
        item["network"]
        for item in get_local_networks()
    }

    if str(network) not in allowed_networks:
        raise ValueError(
            "Yalnızca sunucu bilgisayarın bağlı olduğu "
            "yerel ağ taranabilir."
        )

    host_count = network.num_addresses - 2

    if host_count < 1 or host_count > MAX_SCAN_HOSTS:
        raise ValueError(
            f"Ağ tarama sınırı aşıldı. "
            f"En fazla {MAX_SCAN_HOSTS} cihaz adresi taranabilir."
        )

    # Önce mevcut komşu tablosunu al.
    arp_before = read_arp_table()

    ips = [
        str(ip)
        for ip in network.hosts()
    ]

    # Ping işlemleri paralel yürütülür.
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        ping_results = dict(
            executor.map(ping_host, ips)
        )

    # Ping denemelerinden sonra güncellenen ARP tablosunu al.
    arp_after = read_arp_table()

    arp = dict(arp_before)
    arp.update(arp_after)

    devices = []

    for ip in ips:
        responds = ping_results.get(ip, False)
        mac = arp.get(ip)

        if not responds and not mac:
            continue

        methods = []

        if responds:
            methods.append("ping")

        if mac:
            methods.append("arp")

        devices.append({
            "ip_address": ip,
            "mac_address": mac,
            "responds_to_ping": responds,
            "discovery_method": methods,
        })

    elapsed_ms = int(
        (time.monotonic() - started_at) * 1000
    )

    return {
        "network": str(network),
        "scanned_hosts": len(ips),
        "found_count": len(devices),
        "elapsed_ms": elapsed_ms,
        "devices": devices,
    }
