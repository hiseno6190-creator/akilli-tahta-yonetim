# Güvenli ilk bağlantı ve CA dağıtımı

Ajan artık ilk bağlantıda yönetim sunucusundan CA sertifikası indirmez. UDP keşfi yalnızca sunucu adresini bulur; sunucunun kimliğini doğrulamaz. TLS bağlantısı ancak imajda önceden bulunan güvenilir CA sertifikasıyla kurulur.

## Okul imajını hazırlama

1. Windows okul sunucusunu ilk kez başlatın. Sunucu kendi CA anahtar çiftini ve HTTPS sunucu sertifikasını üretir.
2. Yönetici yetkisiyle sunucunun korumalı `GET /security/ca-certificate` uç noktasından yalnızca açık `ca.crt` sertifikasını indirin. Bu dosyayı güvenilir yönetici kanalıyla Pardus ajan paketinin `packaging/ca.crt` konumuna aktarın.
3. `packaging/install-pardus.sh --image-build` komutuyla ajanı hazırlayın ve ardından ATimaj ile okul tahtalarının kullanacağı imajı oluşturun.
4. Bu okulun tahtaları aynı açık CA sertifikasını ve aynı ajan yazılımını kullanabilir. Her fiziksel tahta ilk açılışında kendi Ed25519 özel anahtarını ve kimliğini üretir.

## Kesinlikle imaja eklenmeyecek dosyalar

- `ca.key`: okul CA'sının özel anahtarı; yalnızca Windows yönetim sunucusunda kalır.
- `server.key`: HTTPS sunucusunun özel anahtarı; yalnızca Windows yönetim sunucusunda kalır.
- `device.key`, `device.pub`, `config.json` veya ajan token'ı: hiçbir tahta kimliği veya kayıt bilgisi ortak imaja gömülmez.

Açık `ca.crt` gizli değildir; ancak hangi CA'ya güvenileceğini belirlediği için imaja güvenilir ve değiştirilmemiş bir kanaldan aktarılmalıdır. Yerel ağdan doğrulamasız indirmek güvenli değildir.

## Kapsam ve kalan işler

Sunucunun IP adresi değiştiğinde sunucu sertifikası aynı CA tarafından yeni IP SAN değerleriyle yenilenebilir; tahtaların güvendiği CA değişmez. CA'nın kendisini değiştirme, eski CA'yı iptal etme ve tahtalara kontrollü CA geçişi henüz bu değişikliğin kapsamında değildir. Bu işlem tamamlanana kadar CA dosyasını otomatik değiştirmeyin.


## Okul sunucusu ve tahta ajanı kimlik doğrulaması

- İlk güven kökü, Pardus kurulum/imaj paketine güvenilir kanaldan yerleştirilen okul CA sertifikasıdır. Ajan, ağdan indirilen CA sertifikasına güvenmez.
- CA özel anahtarı yalnızca okulun Windows yönetim sunucusunda kalır. Tahta başına ayrı Ed25519 özel anahtarı üretilir; sunucuya yalnızca açık anahtar gönderilir.
- İlk kayıt meydan okuması tek kullanımlık ve kısa ömürlüdür. İstemci sertifikası yalnızca imza kanıtı doğrulandıktan sonra verilir.
- Ajan trafiği 8001/TCP mTLS portunda istemci sertifikası olmadan kabul edilmez. 8000/TCP yalnızca ilk kayıt/sertifika yenileme ve yönetim paneli için kullanılır; diğer ajan API çağrıları burada reddedilir.
- Sertifika iptaliyle beraber ajan token'ı da iptal edilir. İptal listesi mTLS TLS bağlamına sunucu açılışında yüklenir.
- Bir okul CA sertifikası değişirse tahtalara yeni CA güven kökü güvenilir kurulum kanalıyla dağıtılmalıdır. Otomatik, doğrulanmamış CA değiştirme yapılmaz.
