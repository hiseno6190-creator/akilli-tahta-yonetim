#!/usr/bin/env bash
set -Eeuo pipefail

SERVICE_NAME="akilli-tahta-agent.service"
CONFIG_DIR="/etc/akilli-tahta-agent"
CONFIG_FILE="${CONFIG_DIR}/config.json"
IDENTITY_DIR="/var/lib/akilli-tahta-agent"
IDENTITY_FILE="${IDENTITY_DIR}/identity.json"

echo "Akıllı Tahta İmajı Hazırlama"
echo "----------------------------"

if [[ "${EUID}" -ne 0 ]]; then
    echo "HATA: Bu işlem sudo ile çalıştırılmalıdır."
    exit 1
fi

echo "[1/5] Ajan servisi durduruluyor..."

if command -v systemctl >/dev/null 2>&1; then
    systemctl stop "$SERVICE_NAME" 2>/dev/null || true
    systemctl disable "$SERVICE_NAME" 2>/dev/null || true
else
    echo "UYARI: systemctl bulunamadı."
fi

echo "[2/5] Tahtaya özel ajan anahtarı temizleniyor..."

if [[ -f "$CONFIG_FILE" ]]; then
    rm -f "$CONFIG_FILE"
    echo "Ajan yapılandırması silindi."
else
    echo "Ajan yapılandırması zaten bulunmuyor."
fi

echo "[3/5] Cihaza özel kimlik temizleniyor..."

if [[ -f "$IDENTITY_FILE" ]]; then
    rm -f "$IDENTITY_FILE"
    echo "Eski cihaz kimliği silindi."
else
    echo "Cihaz kimliği zaten bulunmuyor."
fi

echo "[4/5] Kimlik klasörü güvenli hale getiriliyor..."

install -d -m 700 "$IDENTITY_DIR"
install -d -m 700 "$CONFIG_DIR"

echo "[5/5] Son kontroller yapılıyor..."

if [[ -e "$CONFIG_FILE" || -e "$IDENTITY_FILE" ]]; then
    echo "HATA: Tahtaya özel bilgiler temizlenemedi."
    exit 1
fi

echo
echo "IMAJ HAZIRLAMA BAŞARILI"
echo
echo "Bu imajda:"
echo "- Tahtaya özel ajan anahtarı bulunmuyor."
echo "- Eski cihaz UUID kimliği bulunmuyor."
echo "- Ajan servisi otomatik başlatılmayacak."
echo
echo "İmaj başka bir tahtaya kurulduğunda:"
echo "- Her tahta kendi fiziksel MAC adresini kullanacak."
echo "- Yeni ve benzersiz cihaz kimliği oluşturulacak."
echo "- Tahtaya özel ajan anahtarıyla kurulum yapılabilecek."
echo
echo "Sistem machine-id ve diğer Pardus kimliklerine dokunulmadı."
echo "İmaj artık çoğaltılmaya hazır."
