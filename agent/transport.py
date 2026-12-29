
import ssl
from pathlib import Path
from urllib.parse import urlparse

import urllib.request


def create_ssl_context(server_url, ca_certificate_path=None):
    parsed = urlparse(server_url)

    if parsed.scheme != "https":
        return None

    if not ca_certificate_path:
        raise ValueError(
            "HTTPS bağlantısı için CA sertifikası gereklidir."
        )

    certificate_path = Path(
        ca_certificate_path
    ).expanduser()

    if not certificate_path.is_file():
        raise FileNotFoundError(
            f"CA sertifikası bulunamadı: {certificate_path}"
        )

    return ssl.create_default_context(
        purpose=ssl.Purpose.SERVER_AUTH,
        cafile=str(certificate_path),
    )


def open_url(request, timeout=15, ssl_context=None):
    url = request.full_url
    parsed = urlparse(url)

    if parsed.scheme == "https":
        if ssl_context is None:
            raise ValueError(
                "Güvenli HTTPS bağlantısı için SSL doğrulaması gerekli."
            )

        return urllib.request.urlopen(
            request,
            timeout=timeout,
            context=ssl_context,
        )

    if parsed.scheme != "http":
        raise ValueError(
            "Desteklenmeyen bağlantı protokolü."
        )

    return urllib.request.urlopen(
        request,
        timeout=timeout,
    )
