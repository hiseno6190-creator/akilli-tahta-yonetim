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

## v0.2.0 – İlk geliştirme sürümü

- Son bağlantı 180 saniyeden eskiyse cihaz listesinde çevrim dışı gösterilir.
- Yönetim paneli 15 saniyede bir cihaz listesini yeniler.
- Ajan bağlantı aralığı 30–120 saniye; uzak bağlantılarda HTTPS zorunludur.
- Derlenmiş panel varsayılan olarak kendi sunucu adresini kullanır.
- Mevcut sunucu yalnızca localhost üzerinde başlar. Fiziksel tahtalar için güvenilir TLS sertifikası ve yetkili yerel ağ erişimi ayrıca yapılandırılmalıdır.
- Pardus ajanı kaynak kodu mevcut; otomatik systemd kurulumu, Windows ajan kimliği, ekran izleme, uzaktan işlemler ve ATimage entegrasyonu henüz tamamlanmadı.
- Python testleri: 37 başarılı. React derlemesi ve fiziksel tahta testi yapılmadı.

## v0.3.0 Beta
- Açık/koyu tema, yerel sistem fontu, dokunmatik hedefler ve klavye odak göstergesi.
- Kat/sınıf alanları, filtreleri ve mevcut SQLite veritabanı için eklemeli geçiş.
- Mevcut 37 Python testi başarılı. React derlemesi ve fiziksel cihaz testi yapılmadı.
- Kat/sınıf bilgileri eski ad yedekleme biçimine dahil değildir.
- Uzaktan komut, ekran izleme, paketleme ve ATimage entegrasyonu henüz uygulanmadı.

## v0.4.0 Beta
- İstemci CPU, RAM, disk, işletim sistemi ve Ahenk servis durumunu bildirir.
- Yönetim paneli son bildirilen donanım bilgilerini gösterir.
- Pardus kurulumu: `sudo bash packaging/install-pardus.sh` (cihaza özel anahtar ve güvenilir HTTPS sunucusu gerekir).
- Fiziksel cihaz ve React derleme testleri yapılmamıştır. Uzaktan komut, dosya dağıtımı, ekran izleme ve ATimage entegrasyonu bu sürümde yoktur.
- DEB kurulumu: `sudo apt install ./akilli-tahta-agent_0.4.0_all.deb`; ilk kurulumdan sonra `cd /opt/akilli-tahta && sudo python3 -m agent.setup_agent` ve `sudo systemctl enable --now akilli-tahta-agent.service`.

## v0.5.0 Beta — GitHub derlemesi

GitHub deposuna bu arşivin içeriğini (gizli `.github` klasörü dahil) yükleyin. Actions > Windows EXE Build > Run workflow; başarılı koşumun Artifacts bölümünden EXE arşivini indirin.

Yeni: seçili cihazlar için Wake-on-LAN, kapatma, yeniden başlatma ve kalıcı işlem kayıtları. API üzerinden saat dilimi içeren `due` ile kapatma/yeniden başlatma zamanlanabilir; panelde zamanlama formu henüz yoktur. Wake-on-LAN için BIOS/NIC desteği ve aynı yayın alanı gerekir. `sent` paketin gönderildiğini, `accepted` ajanın komutu aldığını belirtir; fiziksel başarı garantisi değildir. Güç komutları istemcide varsayılan kapalıdır. Yetkili yönetici systemd servis override dosyasında `[Service]` altında `Environment=AKILLI_TAHTA_POWER_ENABLED=1` tanımlayıp servisi yeniden başlatabilir. Önce tek test cihazında deneyin. Bekleyen komutlar cihaz yeniden bağlandığında çalışabilir; üretim kullanımı öncesi iptal ve süre aşımı mekanizması gereklidir.

LAN için Windows EXE başlatılmadan önce `AKILLI_TAHTA_TLS_CERT` ve `AKILLI_TAHTA_TLS_KEY` ortam değişkenlerini güvenilir PEM sertifika ve anahtar yollarına ayarlayın. `AKILLI_TAHTA_LOCAL_URL` sertifikaya uyan HTTPS adresi olmalıdır. İstemciler sertifika otoritesine güvenmelidir. Sertifikasız varsayılan çalışma yalnızca loopback üzerindedir. Güvenlik duvarında yalnızca yetkili okul ağını açın.

Henüz tamamlanmayanlar: canlı ekran, uzaktan destek, duyuru, dosya/yazılım dağıtımı, ajan güncellemesi, zamanlanmış açma, ATimage entegrasyonu, ayrıntılı rol yönetimi, otomatik yedekleme. Windows ve fiziksel Pardus testleri yapılmadı. Bu sürüm kararlı v1.0 değildir.


## Ajan kimlik doğrulaması ve mTLS

- İlk bağlantıda tahta, okul sunucusunun CA sertifikasını yalnızca güvenilir kurulum/imaj paketinden alır. CA sertifikası ağ üzerinden indirilerek ilk güven oluşturulmaz; eski herkese açık `/security/bootstrap/ca-certificate` uç noktası kaldırılmıştır.
- Her fiziksel tahta ilk açılışında kendi Ed25519 özel/açık anahtar çiftini üretir. Özel anahtar tahtadan çıkmaz ve ortak Pardus imajına gömülmez.
- Tahta, sunucunun CA ile doğrulanan HTTPS bağlantısı üzerinden tek kullanımlık kayıt meydan okumasını imzalar. Sunucu imzayı doğruladıktan sonra tahtanın açık anahtarına bağlı, cihaz kimliği SAN alanında bulunan 90 günlük istemci sertifikası verir.
- Yönetim paneli HTTPS için TCP 8000'i kullanır. Ajan API'si yalnızca istemci sertifikasının zorunlu olduğu mTLS TCP 8001 üzerinden çalışır. Ajan keşif duyurusundan 8000 numaralı kayıt adresini bulur ve mTLS API için 8001 numaralı porta geçer.
- İstemci sertifikaları 14 gün kala otomatik yenilenir. Yenilemede eski sertifika iptal listesine eklenir; yönetici iptal işlemi ajan token'ını da geçersiz kılar. İptal listesi sunucu başlatılırken TLS doğrulamasına yüklenir.
- Pardus kurulum paketi hazırlanırken okul sunucusunun yalnızca açık `ca.crt` dosyası güvenilir kanaldan alınarak imaj/kurulum paketine eklenmelidir. `ca.key` ve `server.key` hiçbir koşulda tahtalara kopyalanmaz.

**Kurulum notu:** Windows sunucuda 8001/TCP için Özel ağ profiline güvenlik duvarı kuralı eklenir. Okulun Pardus imajında `ca.crt` bulunmuyorsa ajan güvenlik nedeniyle ilk kaydı başlatmaz.
