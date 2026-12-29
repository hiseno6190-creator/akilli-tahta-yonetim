
import ssl
from pathlib import Path
from urllib.parse import urlparse

from urllib.request import urlopen


def create_ssl_context(server_url, ca_certificate_path=None):
    parsed = urlparse(server_url)

    if parsed.scheme != "https":
        return None

    if not ca_certificate_path:
        raise ValueError(
            "HTTPS bağlantısı için sunucunun CA sertifika dosyası gerekli."
        )

    certificate_path = Path(ca_certificate_path).expanduser()

    if not certificate_path.is_file():
        raise FileNotFoundError(
            f"CA sertifikası bulunamadı: {certificate_path}"
        )

    try:
        return ssl.create_default_context(
            purpose=ssl.Purpose.SERVER_AUTH,
            cafile=str(certificate_path.resolve()),
        )
    except (OSError, ssl.SSLError) as error:
        raise ValueError(
            f"CA sertifikası geçerli değil: {error}"
        ) from error


def open_url(request, timeout=15, ssl_context=None):
    if request.full_url.lower().startswith("https://"):
        if ssl_context is None:
            raise ValueError(
                "HTTPS bağlantısı için doğrulanmış CA sertifikası gerekli."
            )

        return urlopen(
            request,
            timeout=timeout,
            context=ssl_context,
        )

    return urlopen(request, timeout=timeout)
