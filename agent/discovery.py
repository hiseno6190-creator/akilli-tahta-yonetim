
"""Yönetim sunucusunu güvenli sınırlarla yerel ağda keşfeder."""

import ipaddress
import json
import socket
import time


DISCOVERY_PORT = 37020
PROTOCOL_NAME = "akilli-tahta-yonetim"
PROTOCOL_VERSION = 1
MAX_PACKET_SIZE = 4096


def parse_announcement(data, source_ip):
    """Duyuruyu doğrular; geçersiz veya güvenilmeyen duyuruyu reddeder."""

    try:
        payload = json.loads(data.decode("utf-8"))
        source = ipaddress.IPv4Address(source_ip)

        if not isinstance(payload, dict):
            return None

        if payload.get("protocol") != PROTOCOL_NAME:
            return None

        if payload.get("protocol_version") != PROTOCOL_VERSION:
            return None

        if payload.get("message") != "server_announcement":
            return None

        if payload.get("api_ready") is not True:
            return None

        if payload.get("scheme") != "https":
            return None

        announced_ip = ipaddress.IPv4Address(
            payload.get("server_ip", "")
        )

        network = ipaddress.IPv4Network(
            payload.get("network", ""),
            strict=False,
        )

        port = payload.get("port")

        if isinstance(port, bool) or not isinstance(port, int):
            return None

        if not 1 <= port <= 65535:
            return None

        if (
            not source.is_private
            or source.is_loopback
            or source.is_link_local
            or not announced_ip.is_private
            or announced_ip != source
            or source not in network
            or not network.is_private
        ):
            return None

        return f"https://{announced_ip}:{port}"

    except (
        UnicodeDecodeError,
        json.JSONDecodeError,
        ValueError,
        TypeError,
        AttributeError,
    ):
        return None


def discover_server(timeout=15):
    """UDP 37020 üzerinden geçerli yönetim sunucusunu arar."""

    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ValueError("Keşif zaman aşımı geçersiz.")

    if not 1 <= timeout <= 120:
        raise ValueError("Keşif süresi 1–120 saniye arasında olmalıdır.")

    deadline = time.monotonic() + timeout

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", DISCOVERY_PORT))

        while True:
            remaining = deadline - time.monotonic()

            if remaining <= 0:
                return None

            sock.settimeout(remaining)

            try:
                data, address = sock.recvfrom(MAX_PACKET_SIZE)
            except socket.timeout:
                return None

            server_url = parse_announcement(data, address[0])

            if server_url:
                return server_url
