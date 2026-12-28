import threading
import time
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from nilefinreports import network, launcher

def test_public_response_deadline_even_when_bytes_arrive(monkeypatch):
    class H(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            self.send_response(200);self.send_header('Content-Length','100');self.end_headers()
            try:
                for _ in range(100):
                    self.wfile.write(b'x');self.wfile.flush();time.sleep(.04)
            except OSError: pass
    server=ThreadingHTTPServer(('127.0.0.1',0),H)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    port=server.server_port
    endpoints=socket.getaddrinfo('127.0.0.1',port,type=socket.SOCK_STREAM)
    monkeypatch.setattr(network,'resolve_public',lambda url:(url,endpoints))
    try:
        start=time.monotonic()
        c=network.Collector(timeout=2,transfer_timeout=.25);c.delay=0
        with pytest.raises((TimeoutError,OSError),match='deadline|timed out'):
            c._request(f'http://127.0.0.1:{port}/',1000)
        assert time.monotonic()-start<2
    finally: server.shutdown();server.server_close();thread.join()


@pytest.mark.parametrize('address',['http://example.org:8765','http://127.0.0.1.example.org:8765','http://user@127.0.0.1:8765','https://127.0.0.1:8765'])
def test_launcher_rejects_nonlocal_readiness(address):
    class Service:
        def start(self):return address
    with pytest.raises(ValueError,match='local workspace'): launcher.open_workspace(Service())


def test_locale_cookie_and_redirect_headers_are_not_injectable(tmp_path):
    import re
    from urllib.error import HTTPError
    from urllib.parse import urlencode
    from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
    from nilefinreports.launcher import WorkspaceServer

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    service = WorkspaceServer(tmp_path / 'ws', port=0)
    base = service.start()
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(base + '/home?lang=ar') as response:
            assert response.headers['Set-Cookie'] == 'nfr_locale=ar; Path=/; Max-Age=31536000; SameSite=Strict; HttpOnly'
            csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', response.read().decode()).group(1)
        # Reject a forged language cookie and encoded CRLF language input.
        with opener.open(Request(base + '/home', headers={'Cookie': 'nfr_locale=malicious'})) as response:
            assert 'dir="ltr"' in response.read().decode()
        with pytest.raises(HTTPError) as bad:
            opener.open(base + '/home?' + urlencode({'lang': 'ar\r\nX-Injected: 1'}))
        assert bad.value.code == 400
        assert bad.value.headers.get('X-Injected') is None
        assert bad.value.headers.get('Set-Cookie') is None
        with pytest.raises(HTTPError) as result:
            opener.open(Request(base + '/company', data=urlencode({
                'csrf': csrf, 'lang': 'en', 'ticker': 'TEST',
                'ar': 'شركة', 'en': 'Test company',
            }).encode()))
        assert result.value.code == 303
        assert result.value.headers['Location'] == '/?lang=en'
        assert result.value.headers['Set-Cookie'].startswith('nfr_locale=en;')
        assert result.value.headers.get('X-Injected') is None
    finally:
        service.stop()


def test_catalog_post_redirect_retains_filters_without_reflecting_request(tmp_path):
    import re
    from urllib.error import HTTPError
    from urllib.parse import urlencode
    from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    root=tmp_path/'reports';root.mkdir()
    service=launcher.WorkspaceServer(tmp_path/'workspace',root=root,port=0)
    base=service.start()
    opener=build_opener(ProxyHandler({}),NoRedirect())
    try:
        with opener.open(base+'/catalog?lang=en') as response:
            csrf=re.search(r'name="csrf" value="([0-9a-f]+)"',response.read().decode()).group(1)
        filters=urlencode({'q':'DEMO\r\nX-Injected: test','year':'2025','page':'1'})
        with pytest.raises(HTTPError) as result:
            opener.open(Request(base+'/catalog/scan',data=urlencode({
                'csrf':csrf,'lang':'en','return_query':filters
            }).encode()))
        assert result.value.code==303
        location=result.value.headers['Location']
        assert re.fullmatch(r'/catalog\?lang=en&result=[0-9a-f]{32}',location)
        assert result.value.headers.get('X-Injected') is None
        with opener.open(base+location) as response:
            page=response.read().decode()
        assert '2025' in page and 'DEMO' in page
    finally:
        service.stop()
