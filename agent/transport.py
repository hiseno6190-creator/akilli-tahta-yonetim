import ssl
from pathlib import Path
from urllib.parse import urlparse

import urllib.request


def create_ssl_context(
    server_url,
    ca_certificate_path=None,
    client_certificate_path=None,
    client_private_key_path=None,
):
    parsed = urlparse(server_url)
    if parsed.scheme != "https":
        if client_certificate_path or client_private_key_path:
            raise ValueError("İstemci sertifikası yalnızca HTTPS bağlantısında kullanılabilir.")
        return None

    if not ca_certificate_path:
        raise ValueError("HTTPS bağlantısı için önceden güvenilir CA sertifikası gereklidir.")
    ca_path = Path(ca_certificate_path).expanduser()
    if not ca_path.is_file():
        raise FileNotFoundError(f"CA sertifikası bulunamadı: {ca_path}")

    if bool(client_certificate_path) != bool(client_private_key_path):
        raise ValueError("mTLS için istemci sertifikası ve özel anahtar birlikte gereklidir.")

    context = ssl.create_default_context(
        purpose=ssl.Purpose.SERVER_AUTH,
        cafile=str(ca_path),
    )
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if client_certificate_path:
        cert_path = Path(client_certificate_path).expanduser()
        key_path = Path(client_private_key_path).expanduser()
        if not cert_path.is_file() or not key_path.is_file():
            raise FileNotFoundError("Tahtaya ait istemci sertifikası veya özel anahtarı bulunamadı.")
        context.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    return context


def open_url(request, timeout=15, ssl_context=None):
    parsed = urlparse(request.full_url)
    if parsed.scheme == "https":
        if ssl_context is None:
            raise ValueError("Güvenli HTTPS bağlantısı için CA doğrulaması zorunludur.")
        return urllib.request.urlopen(request, timeout=timeout, context=ssl_context)
    if parsed.scheme != "http":
        raise ValueError("Desteklenmeyen bağlantı protokolü.")
    return urllib.request.urlopen(request, timeout=timeout)
