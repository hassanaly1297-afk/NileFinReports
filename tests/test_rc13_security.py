"""Regression coverage for the transport/redirect policy."""
import http.client
import ssl
import threading
from http.server import ThreadingHTTPServer
from urllib.parse import urlencode

import pytest

from nilefinreports import dashboard, network, reviewdb


def test_https_context_minimum_and_certificate_verification(monkeypatch):
    class FakeSocket:
        def close(self):
            pass

    raw = FakeSocket()
    contexts = []
    def wrap_socket(context, sock, server_hostname=None, **kwargs):
        assert sock is raw
        assert server_hostname == "example.org"
        contexts.append(context)
        return raw

    monkeypatch.setattr(network, "pinned_socket", lambda *_: raw)
    monkeypatch.setattr(ssl.SSLContext, "wrap_socket", wrap_socket)
    connection = network.PinnedHTTPS("example.org", 443, [], 2)
    connection.connect()
    assert connection.sock is raw
    assert contexts[0].minimum_version >= ssl.TLSVersion.TLSv1_2
    assert contexts[0].verify_mode == ssl.CERT_REQUIRED
    assert contexts[0].check_hostname


@pytest.mark.parametrize("path", ["/company", "/cells/decide"])
@pytest.mark.parametrize("lang", ["en", "ar", "en\r\nX-Test: invalid"])
def test_redirect_header_allowlist(tmp_path, monkeypatch, path, lang):
    monkeypatch.setattr(reviewdb, "decide", lambda *args, **kwargs: None)
    with ThreadingHTTPServer(("127.0.0.1", 0), dashboard.handler_factory(
        tmp_path / "registry.sqlite", "token", 0,
        review_db=tmp_path / "review.sqlite",
    )) as server:
        port = server.server_port
        server.RequestHandlerClass = dashboard.handler_factory(
            tmp_path / "registry.sqlite", "token", port,
            review_db=tmp_path / "review.sqlite",
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                connection.request("POST", path, urlencode({
                    "csrf": "token", "lang": lang, "ticker": "ABC",
                    "ar": "Company", "en": "Company", "revision": "0",
                }), {"Content-Type": "application/x-www-form-urlencoded"})
                response = connection.getresponse()
                expected = ("/cells" if path == "/cells/decide" else "/") + "?lang=" + lang
                if lang in ("ar", "en"):
                    assert response.status == 303
                    assert response.getheader("Location") == expected
                else:
                    assert response.status == 400
                    assert response.getheader("Location") is None
                assert response.getheader("X-Test") is None
                response.read()
            finally:
                connection.close()
        finally:
            server.shutdown()
            thread.join()
