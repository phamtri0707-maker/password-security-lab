"""Hai lớp kỹ thuật nhỏ giữ bản sửa TLS không treo vì kết nối mở sẵn."""

import os
import ssl

from werkzeug.serving import WSGIRequestHandler


class LocalHTTPSContext(ssl.SSLContext):
    def wrap_socket(self, *args, **kwargs):
        # Chờ TLS trong worker của từng kết nối, không chặn việc nhận kết nối khác.
        kwargs["do_handshake_on_connect"] = False
        return super().wrap_socket(*args, **kwargs)


class LocalHTTPSRequestHandler(WSGIRequestHandler):
    timeout = 10


def run_https(app):
    cert_file = os.environ.get("TLS_CERT_FILE")
    key_file = os.environ.get("TLS_KEY_FILE")
    if not cert_file or not key_file:
        raise RuntimeError("Set TLS_CERT_FILE and TLS_KEY_FILE before starting HTTPS.")
    context = LocalHTTPSContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert_file, key_file)
    app.run(
        host="127.0.0.1",
        port=5000,
        ssl_context=context,
        request_handler=LocalHTTPSRequestHandler,
        threaded=True,
    )
