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
