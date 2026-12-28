
"""Windows yönetim sunucusunun yerel ağda keşfedilmesini sağlar.

UDP duyurusu yalnızca sunucu adresini bulmak içindir.
Kimlik doğrulaması ve güvenli TLS bağlantısı yerine geçmez.
"""

import ipaddress
import json
import logging
import socket
import threading
from datetime import datetime, timezone

from network_scanner import get_local_networks


DISCOVERY_PORT = 37020
DISCOVERY_INTERVAL_SECONDS = 5
PROTOCOL_NAME = "akilli-tahta-yonetim"
PROTOCOL_VERSION = 1

logger = logging.getLogger(__name__)


def get_broadcast_targets(networks=None):
    """Aktif yerel ağlar için yayın hedeflerini döndürür."""

    if networks is None:
        networks = get_local_networks()

    targets = []
    seen = set()

    for item in networks:
        try:
            interface_ip = ipaddress.IPv4Address(
                item["ip_address"]
            )

            network = ipaddress.IPv4Network(
                item["network"],
                strict=False,
            )

        except (KeyError, ValueError, TypeError):
            continue

        if (
            interface_ip.is_loopback
            or interface_ip.is_link_local
            or not interface_ip.is_private
            or not network.is_private
            or interface_ip not in network
            or network.num_addresses < 4
        ):
            continue

        target = (
            str(network.broadcast_address),
            str(interface_ip),
            str(network),
        )

        if target not in seen:
            seen.add(target)
            targets.append(target)

    return targets


def build_announcement(
    server_ip,
    network,
    port=8000,
    api_ready=False,
):
    """Ajanların sunucu adayını tanıması için duyuru üretir."""

    return {
        "protocol": PROTOCOL_NAME,
        "protocol_version": PROTOCOL_VERSION,
        "message": "server_announcement",
        "server_ip": str(server_ip),
        "network": str(network),
        "api_ready": bool(api_ready),
        "scheme": "https" if api_ready else None,
        "port": int(port),
        "announced_at": datetime.now(
            timezone.utc
        ).isoformat(),
    }


class ServerDiscoveryBroadcaster:
    """Sunucu adresini aktif yerel ağlarda periyodik duyurur."""

    def __init__(
        self,
        port=8000,
        interval=DISCOVERY_INTERVAL_SECONDS,
        api_ready=False,
    ):
        self.port = int(port)
        self.interval = max(1, float(interval))
        self.api_ready = bool(api_ready)

        self._stop_event = threading.Event()
        self._thread = None

    @property
    def is_running(self):
        return (
            self._thread is not None
            and self._thread.is_alive()
        )

    def start(self):
        if self.is_running:
            return

        self._stop_event.clear()

        self._thread = threading.Thread(
            target=self._run,
            name="akilli-tahta-server-discovery",
            daemon=True,
        )

        self._thread.start()

    def stop(self, timeout=2):
        self._stop_event.set()

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)

    def broadcast_once(self):
        """Güncel ağları okuyup her ağa ayrı duyuru gönderir."""

        targets = get_broadcast_targets()

        if not targets:
            logger.info(
                "Sunucu keşif duyurusu için uygun yerel ağ bulunamadı."
            )
            return 0

        sent = 0

        for broadcast_ip, server_ip, network in targets:
            payload = build_announcement(
                server_ip=server_ip,
                network=network,
                port=self.port,
                api_ready=self.api_ready,
            )

            try:
                with socket.socket(
                    socket.AF_INET,
                    socket.SOCK_DGRAM,
                ) as sock:

                    sock.setsockopt(
                        socket.SOL_SOCKET,
                        socket.SO_BROADCAST,
                        1,
                    )

                    sock.bind((server_ip, 0))

                    sock.sendto(
                        json.dumps(
                            payload,
                            separators=(",", ":"),
                        ).encode("utf-8"),
                        (
                            broadcast_ip,
                            DISCOVERY_PORT,
                        ),
                    )

                    sent += 1

            except OSError:
                logger.exception(
                    "Sunucu keşif duyurusu gönderilemedi: %s",
                    broadcast_ip,
                )

        return sent

    def _run(self):
        while not self._stop_event.is_set():

            try:
                self.broadcast_once()

            except Exception:
                logger.exception(
                    "Sunucu keşif hizmetinde beklenmeyen hata."
                )

            self._stop_event.wait(self.interval)
