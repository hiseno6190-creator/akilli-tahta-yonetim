# Akıllı Tahta Yönetim Sistemi

Okullardaki akıllı tahtaların merkezi olarak yönetilmesi için geliştirilen yerel yönetim sistemi.

## Sistem Gereksinimleri

Yönetim bilgisayarında:

- Windows 10 veya Windows 11
- Python 3
- Node.js LTS
- İnternet bağlantısı (ilk paket kurulumları için)

## İlk Kurulum

1. GitHub deposunu ZIP olarak indirin.
2. ZIP dosyasını bilgisayarınıza çıkarın.
3. Python 3 ve Node.js LTS kurulumlarını tamamlayın.
4. Sistem klasöründeki `backend` klasörünü açın.
5. `start.bat` dosyasını çalıştırın.
6. İlk çalıştırmada `.env` dosyası oluşturulacaktır.
7. Açılan dosyaya okulun yönetici parolasını yazın ve kaydedin.
8. Backend penceresini açık bırakın.
9. Ana klasöre dönün.
10. `start-panel.bat` dosyasını çalıştırın.

## Tek Tuşla Başlatma

Sonraki çalıştırmalarda ana klasördeki:

`start-system.bat`

dosyasını çalıştırabilirsiniz.

## Yönetim Paneli

Panel adresi:

http://127.0.0.1:5173

API adresi:

http://127.0.0.1:8000

## Güvenlik

- Yönetici parolası `backend/.env` dosyasında saklanır.
- `.env` dosyası GitHub deposuna yüklenmemelidir.
- Yönetim API'si varsayılan olarak yalnızca yerel bilgisayardan erişilebilir durumdadır.
- Okul ağına açılmadan önce kimlik doğrulama ve ağ güvenliği kontrolleri tamamlanmalıdır.

## Geliştirme Durumu

- [x] FastAPI backend
- [x] React yönetim paneli
- [x] Yönetici anahtarı doğrulaması
- [x] Tahta kayıt ve düzenleme API'si
- [x] Yedekleme ve geri yükleme API'si
- [x] Windows başlatma dosyaları
- [ ] Gerçek akıllı tahta ajanı
- [ ] Gerçek tahtaların otomatik tanınması
- [ ] İmaj gönderme ve geri yükleme sistemi
