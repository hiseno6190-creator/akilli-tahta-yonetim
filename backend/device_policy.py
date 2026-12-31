from datetime import datetime, timezone


DEVICE_ONLINE_WINDOW_SECONDS = 180


def is_agentless_registered_device(device):
    """True only for a registered device with no current or stale agent identity."""
    if device is None:
        return False
    return (
        not getattr(device, "agent_token_hash", None)
        and not getattr(device, "device_id", None)
        and getattr(device, "last_seen", None) is None
        and not getattr(device, "agent_version", None)
        and not getattr(device, "public_key", None)
    )


def is_verified_pardus_device(device, now=None):
    """Check that an agent-backed device is a recently connected Pardus board."""
    if device is None or not device.agent_token_hash or not device.device_id:
        return False
    operating_system = (device.operating_system or "").strip().casefold()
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


def is_imaging_eligible_device(device, now=None):
    """Allow first imaging without an agent, or normal imaging of a verified agent."""
    return is_agentless_registered_device(device) or is_verified_pardus_device(device, now=now)
