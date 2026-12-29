
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, simpledialog

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")

if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

if os.name == "nt":
    CONFIG_DIR = Path(os.getenv("APPDATA", Path.home()))
    CONFIG_DIR = CONFIG_DIR / "AkilliTahtaYonetim"
else:
    CONFIG_DIR = Path.home() / ".akilli-tahta-yonetim"

CONFIG_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = CONFIG_DIR / ".env"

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

import uvicorn
import main

from server_discovery import ServerDiscoveryBroadcaster
from tls_certificate import ensure_tls_certificate

tls_files = ensure_tls_certificate(CONFIG_DIR)

server = uvicorn.Server(
    uvicorn.Config(
        main.app,
        host="0.0.0.0",
        port=8000,
        ssl_certfile=tls_files["certificate"],
        ssl_keyfile=tls_files["private_key"],
        log_level="warning",
        log_config=None,
    )
)

server_thread = threading.Thread(
    target=server.run,
    daemon=True,
)
server_thread.start()

local_url = "https://localhost:8000"

server_ready = False

for _ in range(60):
    try:
        context = __import__("ssl").create_default_context(
            cafile=tls_files["ca_certificate"]
        )

        urllib.request.urlopen(
            local_url + "/health",
            timeout=2,
            context=context,
        )

        server_ready = True
        break

    except Exception:
        time.sleep(0.5)

discovery_service = None

if server_ready:
    discovery_service = ServerDiscoveryBroadcaster(
        port=8000,
        interval=5,
        api_ready=True,
    )
    discovery_service.start()

root = tk.Tk()
root.title("Akıllı Tahta Yönetim Sistemi")
root.geometry("410x230")
root.resizable(False, False)

if server_ready:
    webbrowser.open(local_url)

    tk.Label(
        root,
        text="Akıllı Tahta Yönetim Sistemi",
        font=("Arial", 14, "bold"),
    ).pack(pady=15)

    tk.Label(
        root,
        text=(
            "Güvenli HTTPS sunucusu çalışıyor.\n"
            "Yerel ağ keşif sinyali yayınlanıyor.\n"
            "Sertifika dosyası:\n"
            f"{tls_files['ca_certificate']}\n"
            "Uygulamayı kapatmak sunucuyu durdurur."
        ),
        font=("Arial", 9),
        wraplength=380,
        justify="center",
    ).pack(pady=5)

else:
    tk.Label(
        root,
        text="Güvenli sunucu başlatılamadı.",
        font=("Arial", 12, "bold"),
    ).pack(pady=20)

    messagebox.showerror(
        "Başlatma hatası",
        "HTTPS sunucusu başlatılamadı.",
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
