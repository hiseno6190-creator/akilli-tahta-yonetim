import platform
import shutil
import subprocess
from pathlib import Path


def collect():
    import psutil
    disk = psutil.disk_usage(str(Path.home().anchor))
    ram = psutil.virtual_memory()
    result = dict(cpu_percent=psutil.cpu_percent(), ram_percent=ram.percent,
                  disk_percent=disk.percent, ram_gib=round(ram.total/2**30, 2),
                  disk_gib=round(disk.total/2**30, 2), os_release=platform.release())
    if platform.system() == 'Linux':
        try:
            result['os_release'] = platform.freedesktop_os_release().get('PRETTY_NAME', platform.release())
        except OSError:
            pass
        if shutil.which('systemctl'):
            try:
                p = subprocess.run(['systemctl','is-active','ahenk.service'], capture_output=True, text=True, timeout=3)
                result['ahenk'] = p.stdout.strip()[:40] or 'unknown'
            except (OSError, subprocess.TimeoutExpired):
                result['ahenk'] = 'unknown'
    return result
