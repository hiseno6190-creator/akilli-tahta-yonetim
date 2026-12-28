
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, simpledialog

# Windows EXE modunda eksik çıktı kanallarını oluştur
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")

if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

# Yerel ayar klasörü
if os.name == "nt":
    CONFIG_DIR = Path(os.getenv("APPDATA", Path.home()))
    CONFIG_DIR = CONFIG_DIR / "AkilliTahtaYonetim"
else:
    CONFIG_DIR = Path.home() / ".akilli-tahta-yonetim"

CONFIG_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = CONFIG_DIR / ".env"


# İlk çalıştırmada yönetici parolasını belirle
if not CONFIG_FILE.exists():
    root = tk.Tk()
    root.withdraw()

    password = simpledialog.askstring(
        "İlk Kurulum",
        "Okulun yönetici parolasını belirleyin:",
        show="*",
    )

    if not password:
        root.destroy()
        sys.exit(0)

    CONFIG_FILE.write_text(
        f"ADMIN_API_TOKEN={password}\n",
        encoding="utf-8",
    )

    messagebox.showinfo(
        "Kurulum",
        "Yönetici parolası kaydedildi.",
        parent=root,
    )

    root.destroy()


# Sunucuyu başlat
import uvicorn
import main

from server_discovery import ServerDiscoveryBroadcaster


# LAN erişimi yalnızca TLS sertifikası varsa açılır.
cert = os.getenv("AKILLI_TAHTA_TLS_CERT")
key = os.getenv("AKILLI_TAHTA_TLS_KEY")

lan = bool(cert and key)

server = uvicorn.Server(
    uvicorn.Config(
        main.app,
        host="0.0.0.0" if lan else "127.0.0.1",
        ssl_certfile=cert if lan else None,
        ssl_keyfile=key if lan else None,
        port=8000,
        log_level="warning",
        log_config=None,
    )
)

server_thread = threading.Thread(
    target=server.run,
    daemon=True,
)

server_thread.start()


# Sunucunun hazır olmasını bekle
local_url = os.getenv(
    "AKILLI_TAHTA_LOCAL_URL",
    "https://localhost:8000" if lan else "http://127.0.0.1:8000",
)

server_ready = False

for _ in range(60):
    try:
        urllib.request.urlopen(
            local_url + "/health",
            timeout=1,
        )

        server_ready = True
        break

    except Exception:
        time.sleep(0.5)


# Sunucu hazırsa yerel ağda keşif sinyali yayınla.
# api_ready=False olduğunda duyuru yalnızca IP bilgisidir.
# Ajan bu durumda henüz API bağlantısı kurmamalıdır.
discovery_service = None

if server_ready:
    discovery_service = ServerDiscoveryBroadcaster(
        port=8000,
        interval=5,
        api_ready=lan,
    )

    discovery_service.start()


# Masaüstü kontrol penceresi
root = tk.Tk()

root.title("Akıllı Tahta Yönetim Sistemi")
root.geometry("390x210")
root.resizable(False, False)

if server_ready:
    webbrowser.open(local_url)

    tk.Label(
        root,
        text="Akıllı Tahta Yönetim Sistemi",
        font=("Arial", 14, "bold"),
    ).pack(pady=15)

    if lan:
        status_text = (
            "Yönetim paneli tarayıcıda açıldı.\n"
            "Güvenli yerel ağ erişimi etkin."
        )
    else:
        status_text = (
            "Yönetim paneli tarayıcıda açıldı.\n"
            "Sunucu IP keşif sinyali yayınlanıyor.\n"
            "Tahta API bağlantısı TLS ayarı bekliyor."
        )

    tk.Label(
        root,
        text=status_text + "\nUygulamayı kapatmak sunucuyu durdurur.",
        font=("Arial", 10),
    ).pack(pady=5)

else:
    tk.Label(
        root,
        text="Sunucu başlatılamadı.",
        font=("Arial", 12, "bold"),
    ).pack(pady=20)

    messagebox.showerror(
        "Başlatma hatası",
        "Yerel sunucu başlatılamadı. Uygulamayı yeniden deneyin.",
    )


def close_app():
    if discovery_service is not None:
        discovery_service.stop()

    server.should_exit = True
    root.destroy()


tk.Button(
    root,
    text="Uygulamayı Kapat",
    command=close_app,
    width=20,
).pack(pady=15)

root.protocol("WM_DELETE_WINDOW", close_app)
root.mainloop()
