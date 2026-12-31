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
       [[ -e /etc/akilli-tahta-agent/config.json.tmp ]]; then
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
    ethtool \
    efibootmgr \
    mokutil \
    ca-certificates

# Okul CA sertifikası imaj paketinde bulunuyorsa otomatik kur.
# Yalnızca açık sertifika kopyalanır; özel anahtar hiçbir zaman tahtaya taşınmaz.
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

if [[ -n "$BUNDLED_CA" ]]; then
    AGENT_CA_PATH="/etc/akilli-tahta-agent/certs/ca.crt"
    SYSTEM_CA_PATH="/usr/local/share/ca-certificates/akilli-tahta-local-ca.crt"
    install -d -m 755 /etc/akilli-tahta-agent/certs
    install -d -m 755 /usr/local/share/ca-certificates
    if [[ "$BUNDLED_CA" != "$AGENT_CA_PATH" ]]; then
        install -m 644 "$BUNDLED_CA" "$AGENT_CA_PATH"
    fi
    if [[ "$BUNDLED_CA" != "$SYSTEM_CA_PATH" ]]; then
        install -m 644 "$BUNDLED_CA" "$SYSTEM_CA_PATH"
    fi
    update-ca-certificates
    export AKILLI_TAHTA_CA_CERT="$AGENT_CA_PATH"
    echo "Okulun güvenilir CA sertifikası otomatik kuruldu."
else
    echo "HATA: Okulun ca.crt sertifikası kurulum paketinde bulunamadı."
    echo "ca.crt dosyasını proje klasöründe veya certs/ klasöründe bulundurun."
    echo "Özel anahtar (ca.key/server.key) tahtaya kesinlikle kopyalanmamalıdır."
    exit 1
fi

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
    echo "Ajan servisi etkinleştirilmedi."
    echo
    echo "Gerçek tahtada ilk açılıştan sonra şu komutu çalıştırın:"
    echo "sudo bash /opt/akilli-tahta/packaging/install-pardus.sh"
    exit 0
fi

echo "[7/7] Tahtaya özel güvenli kayıt yapılıyor..."

install -d -m 700 /var/lib/akilli-tahta-agent
install -d -m 700 /etc/akilli-tahta-agent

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
