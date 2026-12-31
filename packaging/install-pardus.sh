#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

APP_DIR="/opt/akilli-tahta"
APP_PACKAGING_DIR="$APP_DIR/packaging"

SERVICE_NAME="akilli-tahta-agent.service"
WOL_SERVICE_NAME="akilli-tahta-wol.service"

SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}"
WOL_SERVICE_FILE="/etc/systemd/system/${WOL_SERVICE_NAME}"

MODE="${1:-install}"

if [[ "$#" -gt 1 ]] || [[ "$MODE" != "install" && "$MODE" != "--image-build" ]]; then
    echo "Kullanım:"
    echo "  sudo bash install-pardus.sh"
    echo "  sudo bash install-pardus.sh --image-build"
    exit 2
fi

IMAGE_BUILD=false
if [[ "$MODE" == "--image-build" ]]; then
    IMAGE_BUILD=true
fi

echo "Akıllı Tahta Ajanı Pardus Kurulumu"
echo "-----------------------------------"

if [[ "${EUID}" -ne 0 ]]; then
    echo "HATA: Kurulumu sudo ile çalıştırmalısınız."
    exit 1
fi

if [[ ! -r /etc/os-release ]]; then
    echo "HATA: İşletim sistemi bilgisi okunamadı."
    exit 1
fi

. /etc/os-release

if [[ "${ID,,}" != "pardus" ]]; then
    echo "HATA: Bu ajan yalnızca Pardus için hazırlanmıştır."
    echo "Algılanan işletim sistemi: ${PRETTY_NAME:-Bilinmiyor}"
    exit 1
fi

cd "$PROJECT_ROOT"

for file in \
    agent/__init__.py \
    agent/agent.py \
    agent/discovery.py \
    agent/identity.py \
    agent/secure_bootstrap.py \
    agent/setup_agent.py \
    agent/telemetry.py \
    agent/boot_config.py \
    agent/transport.py \
    agent/config.example.json \
    packaging/install-pardus.sh \
    packaging/akilli-tahta-agent.service \
    packaging/akilli-tahta-wol.service
do
    if [[ ! -f "$file" ]]; then
        echo "HATA: Gerekli dosya bulunamadı: $file"
        exit 1
    fi
done

if [[ "$IMAGE_BUILD" == true ]]; then
    if [[ -e /var/lib/akilli-tahta-agent/identity.json ]] || \
       [[ -e /etc/akilli-tahta-agent/config.json ]] || \
       [[ -e /var/lib/akilli-tahta-agent/identity.json.tmp ]] || \
       [[ -e /etc/akilli-tahta-agent/config.json.tmp ]] || \
       [[ -e /var/lib/akilli-tahta-agent/keys/device.key ]] || \
       [[ -e /var/lib/akilli-tahta-agent/keys/device.pub ]] || \
       [[ -e /var/lib/akilli-tahta-agent/keys/device.crt ]] || \
       [[ -e /var/lib/akilli-tahta-agent/keys/device.pem ]] || \
       [[ -e /var/lib/akilli-tahta-agent/keys/device.p12 ]] || \
       [[ -e /var/lib/akilli-tahta-agent/keys/device.identity ]]; then
        echo "HATA: İmaj hazırlama ortamında eski ajan kimliği veya ayarı bulundu."
        echo "Ortak kimlik ya da ajan token'ı ISO'ya gömülmeyecek."
        echo "Temiz bir Pardus imajında tekrar deneyin."
        exit 1
    fi

    echo "ISO hazırlama modu: Tahta kimliği ve ajan token'ı oluşturulmayacak."
fi

echo "[1/7] Paket listeleri güncelleniyor..."
apt-get update

echo "[2/7] Gerekli sistem paketleri kuruluyor..."
apt-get install -y \
    python3 \
    python3-psutil \
    python3-cryptography \
    ethtool \
    efibootmgr \
    mokutil \
    ca-certificates

# İlk bağlantı güveni aynı ağdan alınan bir sertifikaya dayandırılamaz.
# Okul sunucusundan güvenilir kanalla alınan yalnızca AÇIK ca.crt kurulum paketinde bulunmalıdır.
BUNDLED_CA=""
for candidate in \
    "$PROJECT_ROOT/ca.crt" \
    "$PROJECT_ROOT/certs/ca.crt" \
    "$PROJECT_ROOT/packaging/ca.crt" \
    "/etc/akilli-tahta-agent/certs/ca.crt"
do
    if [[ -f "$candidate" && -s "$candidate" ]]; then
        BUNDLED_CA="$candidate"
        break
    fi
done

if [[ -z "$BUNDLED_CA" ]]; then
    echo "HATA: Güvenilir ca.crt bulunamadı."
    echo "İlk bağlantıda ağ üzerinden CA indirme (TOFU) devre dışıdır."
    echo "Okul sunucusunun açık CA sertifikasını güvenilir biçimde alıp"
    echo "proje köküne veya packaging/ca.crt konumuna yerleştirin."
    exit 1
fi

python3 - "$BUNDLED_CA" <<'PY'
import sys
from datetime import datetime, timezone
from pathlib import Path
from cryptography import x509

certificate = x509.load_pem_x509_certificate(Path(sys.argv[1]).read_bytes())
constraints = certificate.extensions.get_extension_for_class(x509.BasicConstraints).value
usage = certificate.extensions.get_extension_for_class(x509.KeyUsage).value
if not constraints.ca or not usage.key_cert_sign:
    raise SystemExit("HATA: ca.crt CA imzalama sertifikası değil.")
now = datetime.now(timezone.utc)
if certificate.not_valid_before.replace(tzinfo=timezone.utc) > now or certificate.not_valid_after.replace(tzinfo=timezone.utc) <= now:
    raise SystemExit("HATA: ca.crt geçerli değil veya süresi dolmuş.")
PY

AGENT_CA_PATH="/etc/akilli-tahta-agent/certs/ca.crt"
SYSTEM_CA_PATH="/usr/local/share/ca-certificates/akilli-tahta-local-ca.crt"
install -d -m 700 /etc/akilli-tahta-agent/certs
install -d -m 755 /usr/local/share/ca-certificates
if [[ "$BUNDLED_CA" != "$AGENT_CA_PATH" ]]; then
    install -m 644 "$BUNDLED_CA" "$AGENT_CA_PATH"
fi
if [[ "$BUNDLED_CA" != "$SYSTEM_CA_PATH" ]]; then
    install -m 644 "$BUNDLED_CA" "$SYSTEM_CA_PATH"
fi
update-ca-certificates
export AKILLI_TAHTA_CA_CERT="$AGENT_CA_PATH"

if [[ "$IMAGE_BUILD" != true ]]; then
    echo "[3/7] Eski ajan durduruluyor..."
    systemctl stop "$SERVICE_NAME" 2>/dev/null || true
else
    echo "[3/7] ISO hazırlama modunda servis başlatılmayacak."
fi

echo "[4/7] Ajan dosyaları ve kurulum betikleri yerleştiriliyor..."

install -d -m 755 "$APP_DIR"
install -d -m 755 "$APP_DIR/agent"
install -d -m 755 "$APP_PACKAGING_DIR"

install -m 644 \
    agent/__init__.py \
    agent/agent.py \
    agent/discovery.py \
    agent/identity.py \
    agent/secure_bootstrap.py \
    agent/setup_agent.py \
    agent/telemetry.py \
    agent/boot_config.py \
    agent/transport.py \
    "$APP_DIR/agent/"

install -m 644 \
    agent/config.example.json \
    "$APP_DIR/agent/config.example.json"

install -m 755 \
    packaging/install-pardus.sh \
    "$APP_PACKAGING_DIR/install-pardus.sh"

install -m 644 \
    packaging/akilli-tahta-agent.service \
    packaging/akilli-tahta-wol.service \
    "$APP_PACKAGING_DIR/"

echo "[5/7] Sistem servis tanımları kuruluyor..."

install -m 644 \
    packaging/akilli-tahta-agent.service \
    "$SERVICE_FILE"

install -m 644 \
    packaging/akilli-tahta-wol.service \
    "$WOL_SERVICE_FILE"

echo "[6/7] Python dosyaları kontrol ediliyor..."

cd "$APP_DIR"
python3 -m compileall -q agent

python3 -c \
    "from agent.identity import is_valid_mac; assert is_valid_mac('aa:bb:cc:dd:ee:01')" \
    || {
        echo "HATA: Ajan kimlik modülü çalışmıyor."
        exit 1
    }

if [[ "$IMAGE_BUILD" == true ]]; then
    echo
    echo "ISO HAZIRLIĞI TAMAMLANDI"
    echo "Ajan dosyaları yerleştirildi."
    echo "Sunucu keşif modülü yerleştirildi."
    echo "Tahtaya özel kimlik oluşturulmadı."
    echo "Ajan token'ı oluşturulmadı."
    # Servis ortak imajda etkinleştirilir ancak çalıştırılmaz.
    # Her fiziksel tahta kendi ilk açılışında ayrı anahtar üretip kaydolur.
    systemctl daemon-reload
    systemctl enable "$SERVICE_NAME"
    echo "Ajan servisi ilk gerçek tahta açılışında otomatik başlayacak."
    echo "Cihaza özel anahtar ve token imaj hazırlığında oluşturulmadı."
    exit 0
fi

echo "[7/7] Ajan servisi etkinleştiriliyor; kayıt ilk açılışta otomatik yapılacak..."

install -d -m 700 /var/lib/akilli-tahta-agent
install -d -m 700 /etc/akilli-tahta-agent

echo "Servisler etkinleştiriliyor..."
systemctl daemon-reload
systemctl enable --now "$SERVICE_NAME"

if systemctl is-active --quiet "$SERVICE_NAME"; then
    echo
    echo "KURULUM BAŞARILI"
    echo "Ajan servisi çalışıyor."
    echo "WoL kalıcı servisi yönetim komutuyla etkinleştirilecek."
else
    echo
    echo "HATA: Ajan servisi başlatılamadı."
    journalctl -u "$SERVICE_NAME" -n 30 --no-pager || true
    exit 1
fi
