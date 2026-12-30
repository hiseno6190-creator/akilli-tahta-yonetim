"""Yönetim sunucusunu güvenli sınırlarla yerel ağda keşfeder."""

import ipaddress
import json
import socket
import time


DISCOVERY_PORT = 37020
PROTOCOL_NAME = "akilli-tahta-yonetim"
PROTOCOL_VERSION = 1
MAX_PACKET_SIZE = 4096

# İlk sunucu duyurusundan sonra diğer sunucuları da duyabilmek için
# kısa bir ek dinleme süresi.
DISCOVERY_SETTLE_SECONDS = 6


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


def select_server(candidates):
    """Tek sunucu varsa seçer; birden fazla sunucuda güvenli biçimde durur."""

    unique_candidates = sorted({
        candidate
        for candidate in candidates
        if isinstance(candidate, str) and candidate
    })

    if not unique_candidates:
        return None

    if len(unique_candidates) > 1:
        addresses = ", ".join(unique_candidates)
        raise RuntimeError(
            "Yerel ağda birden fazla yönetim sunucusu bulundu: "
            f"{addresses}. Güvenlik nedeniyle otomatik kayıt yapılmadı. "
            "Yalnızca bu okula ait yönetim sunucusu açık olmalıdır."
        )

    return unique_candidates[0]


def discover_server(timeout=15):
    """UDP 37020 üzerinden sunucu arar ve tek sunucu olduğundan emin olur."""

    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise ValueError("Keşif zaman aşımı geçersiz.")

    if not 1 <= timeout <= 120:
        raise ValueError("Keşif süresi 1–120 saniye arasında olmalıdır.")

    deadline = time.monotonic() + timeout
    candidates = set()
    settle_deadline = None

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", DISCOVERY_PORT))

        while True:
            now = time.monotonic()

            active_deadline = deadline

            if settle_deadline is not None:
                active_deadline = min(
                    deadline,
                    settle_deadline,
                )

            remaining = active_deadline - now

            if remaining <= 0:
                return select_server(candidates)

            sock.settimeout(remaining)

            try:
                data, address = sock.recvfrom(MAX_PACKET_SIZE)
            except socket.timeout:
                return select_server(candidates)

            server_url = parse_announcement(data, address[0])

            if not server_url:
                continue

            if server_url not in candidates:
                candidates.add(server_url)

                if len(candidates) > 1:
                    return select_server(candidates)

            if settle_deadline is None:
                settle_deadline = min(
                    deadline,
                    time.monotonic() + DISCOVERY_SETTLE_SECONDS,
                )
