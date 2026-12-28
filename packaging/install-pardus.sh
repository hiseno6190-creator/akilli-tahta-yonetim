#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"

APP_DIR="/opt/akilli-tahta"
SERVICE_NAME="akilli-tahta-agent.service"
WOL_SERVICE_NAME="akilli-tahta-wol.service"

SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}"
WOL_SERVICE_FILE="/etc/systemd/system/${WOL_SERVICE_NAME}"

echo "Akıllı Tahta Ajanı Güvenli Pardus Kurulumu"
echo "-------------------------------------------"

if [[ "${EUID}" -ne 0 ]]; then
    echo "HATA: Kurulumu sudo ile çalıştırmalısınız."
    exit 1
fi

cd "$PROJECT_ROOT"

for file in \
    agent/__init__.py \
    agent/agent.py \
    agent/identity.py \
    agent/setup_agent.py \
    agent/telemetry.py \
    agent/boot_config.py \
    packaging/akilli-tahta-agent.service \
    packaging/akilli-tahta-wol.service
do
    if [[ ! -f "$file" ]]; then
        echo "HATA: Gerekli dosya bulunamadı: $file"
        exit 1
    fi
done

echo "[1/8] Paket listeleri güncelleniyor..."
apt-get update

echo "[2/8] Gerekli sistem paketleri kuruluyor..."
apt-get install -y \
    python3 \
    python3-psutil \
    ethtool \
    efibootmgr \
    mokutil

echo "[3/8] Eski ajan durduruluyor..."
systemctl stop "$SERVICE_NAME" 2>/dev/null || true

echo "[4/8] Ajan dosyaları kuruluyor..."
install -d -m 755 "$APP_DIR"
install -d -m 755 "$APP_DIR/agent"
install -d -m 700 /var/lib/akilli-tahta-agent
install -d -m 700 /etc/akilli-tahta-agent

install -m 644 agent/*.py "$APP_DIR/agent/"

echo "[5/8] Sistem servisleri kuruluyor..."
install -m 644 \
    packaging/akilli-tahta-agent.service \
    "$SERVICE_FILE"

install -m 644 \
    packaging/akilli-tahta-wol.service \
    "$WOL_SERVICE_FILE"

echo "[6/8] Klon imaj ve ajan kimliği kontrol ediliyor..."
cd "$APP_DIR"

set +e
python3 -m agent.setup_agent --prepare-install
CHECK_STATUS=$?
set -e

case "$CHECK_STATUS" in
    0)
        echo "Mevcut kayıt bu tahtaya ait. Korunuyor."
        ;;

    1)
        echo
        echo "Yeni tahta veya farklı MAC adresi algılandı."
        echo "Bu tahta için yeni kayıt yapılacak."
        echo
        python3 -m agent.setup_agent
        ;;

    *)
        echo "HATA: Ajan kimliği kontrol edilemedi."
        echo "Güvenlik nedeniyle kurulum durduruldu."
        exit 1
        ;;
esac

echo "[7/8] Python dosyaları kontrol ediliyor..."
python3 -m compileall -q agent

echo "[8/8] Servisler etkinleştiriliyor..."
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
