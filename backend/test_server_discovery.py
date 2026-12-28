
import json

import server_discovery


def test_get_broadcast_targets_uses_each_private_network():
    networks = [
        {
            "ip_address": "192.168.10.5",
            "network": "192.168.10.0/24",
        },
        {
            "ip_address": "10.20.30.4",
            "network": "10.20.30.0/24",
        },
        {
            "ip_address": "127.0.0.1",
            "network": "127.0.0.0/8",
        },
        {
            "ip_address": "169.254.1.2",
            "network": "169.254.0.0/16",
        },
    ]

    targets = server_discovery.get_broadcast_targets(networks)

    assert targets == [
        ("192.168.10.255", "192.168.10.5", "192.168.10.0/24"),
        ("10.20.30.255", "10.20.30.4", "10.20.30.0/24"),
    ]


def test_get_broadcast_targets_ignores_invalid_and_duplicate_networks():
    networks = [
        {
            "ip_address": "192.168.1.10",
            "network": "192.168.1.0/24",
        },
        {
            "ip_address": "192.168.1.10",
            "network": "192.168.1.0/24",
        },
        {
            "ip_address": "not-an-ip",
            "network": "192.168.1.0/24",
        },
    ]

    assert server_discovery.get_broadcast_targets(networks) == [
        ("192.168.1.255", "192.168.1.10", "192.168.1.0/24")
    ]


def test_build_announcement_contains_discovery_fields():
    announcement = server_discovery.build_announcement(
        "192.168.1.10",
        "192.168.1.0/24",
        8443,
        api_ready=True,
    )

    assert announcement["protocol"] == "akilli-tahta-yonetim"
    assert announcement["protocol_version"] == 1
    assert announcement["message"] == "server_announcement"
    assert announcement["server_ip"] == "192.168.1.10"
    assert announcement["network"] == "192.168.1.0/24"
    assert announcement["scheme"] == "https"
    assert announcement["port"] == 8443
    assert announcement["api_ready"] is True

    json.dumps(announcement)


def test_broadcast_once_sends_to_each_network(monkeypatch):
    sent = []

    class FakeSocket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def setsockopt(self, *args):
            pass

        def bind(self, address):
            pass

        def sendto(self, payload, destination):
            sent.append(
                (
                    json.loads(payload.decode("utf-8")),
                    destination,
                )
            )

    monkeypatch.setattr(
        server_discovery,
        "get_broadcast_targets",
        lambda: [
            (
                "192.168.1.255",
                "192.168.1.10",
                "192.168.1.0/24",
            ),
        ],
    )

    monkeypatch.setattr(
        server_discovery.socket,
        "socket",
        lambda *args: FakeSocket(),
    )

    service = server_discovery.ServerDiscoveryBroadcaster(
        port=8000
    )

    assert service.broadcast_once() == 1
    assert sent[0][0]["server_ip"] == "192.168.1.10"

    assert sent[0][1] == (
        "192.168.1.255",
        server_discovery.DISCOVERY_PORT,
    )
