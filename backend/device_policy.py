
from datetime import datetime, timezone


DEVICE_ONLINE_WINDOW_SECONDS = 180


def is_verified_pardus_device(device, now=None):
    """
    Cihazın işlem yapılabilecek doğrulanmış bir Pardus tahtası
    olup olmadığını kontrol et.

    Şartlar:
    - Tahtaya özel ajan anahtarı bulunmalı.
    - Cihaza özel UUID bulunmalı.
    - Ajanın bildirdiği işletim sistemi Pardus olmalı.
    - Son ajan bağlantısı son 180 saniye içinde gerçekleşmeli.
    """

    if device is None:
        return False

    if not device.agent_token_hash or not device.device_id:
        return False

    operating_system = (
        device.operating_system or ""
    ).strip().casefold()

    if operating_system != "pardus":
        return False

    last_seen = device.last_seen

    if last_seen is None:
        return False

    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)

    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)

    elapsed = (now - last_seen).total_seconds()

    return 0 <= elapsed <= DEVICE_ONLINE_WINDOW_SECONDS
