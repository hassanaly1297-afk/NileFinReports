"""Bounded, opt-in collection from public websites; no authentication or bypass."""
import http.client
import ssl
import ipaddress
import socket
import time
import threading
from urllib.parse import urlsplit, urljoin, urldefrag
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser
from html.parser import HTMLParser
from .core import report_url

from . import __version__

AGENT = f'NileFinReports/{__version__} (research link collector)'

def safe_address(value):
    addr = ipaddress.ip_address(value)
    return addr.is_global and not addr.is_multicast and not addr.is_reserved and not getattr(addr, "ipv4_mapped", None)

def resolve_public(url):
    """Resolve once, reject all non-global addresses, and return vetted endpoints."""
    url = urldefrag(report_url(url))[0]
    p = urlsplit(url)
    if p.port not in (None, 80, 443):
        raise ValueError('Only standard HTTP(S) ports are supported')
    port = p.port or (443 if p.scheme == 'https' else 80)
    addresses = socket.getaddrinfo(p.hostname, port, type=socket.SOCK_STREAM)
    if not addresses or any(not safe_address(x[4][0]) for x in addresses):
        raise ValueError('Non-public network address blocked')
    return url, addresses

def public_url(url):
    return resolve_public(url)[0]

def pinned_socket(addresses, timeout):
    """Connect to a previously vetted numeric sockaddr, never resolve host again."""
    last = None
    for family, kind, proto, _, sockaddr in addresses:
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(timeout)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last = exc
            sock.close()
    raise OSError('Could not connect to vetted endpoints') from last

class PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host, port, addresses, timeout):
        super().__init__(host, port, timeout=timeout)
        self.addresses = addresses
    def connect(self):
        self.sock = pinned_socket(self.addresses, self.timeout)

class PinnedHTTPS(PinnedHTTP):
    def connect(self):
        raw = pinned_socket(self.addresses, self.timeout)
        try:
            context = ssl.create_default_context()
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            self.sock = context.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise

class Collector:
    def __init__(self, timeout=12, delay=1.0, transfer_timeout=60):
        self.timeout = timeout
        if not 0 < transfer_timeout <= 300: raise ValueError('Invalid transfer deadline')
        self.transfer_timeout = transfer_timeout
        self.delay = max(1.0, delay)
        self.robots = {}
        self.last = 0.0

    def _request(self, url, limit, *, extra_headers=None):
        url, addresses = resolve_public(url)
        p = urlsplit(url)
        time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        cls = PinnedHTTPS if p.scheme == 'https' else PinnedHTTP
        connection = cls(p.hostname, p.port or (443 if p.scheme == 'https' else 80), addresses, self.timeout)
        target = (p.path or '/') + ('?' + p.query if p.query else '')
        watchdog = None
        expired = threading.Event()
        try:
            headers={'User-Agent': getattr(self,'agent',AGENT), 'Accept-Encoding': 'identity'}
            if extra_headers:headers.update(extra_headers)
            connection.request('GET', target, headers=headers)
            # Socket inactivity timeouts alone do not stop a server that drips
            # bytes indefinitely. Bound header AND body reads on the pinned socket.
            transport = connection.sock
            def interrupt():
                expired.set()
                try: transport.shutdown(socket.SHUT_RDWR)
                except OSError: pass
            watchdog = threading.Timer(self.transfer_timeout, interrupt)
            watchdog.daemon = True
            watchdog.start()
            with connection.getresponse() as response:
                if expired.is_set(): raise TimeoutError('Public response deadline exceeded')
                if response.status in (301,302,303,307,308):
                    return response.status, response.headers, b''
                if response.status != 200:
                    raise HTTPError(url, response.status, response.reason, response.headers, None)
                if response.headers.get('Content-Encoding','identity').lower() != 'identity':
                    raise ValueError('Unexpected content encoding')
                data = bytearray()
                while True:
                    block = response.read1(min(65536,limit+1-len(data)))
                    if expired.is_set(): raise TimeoutError('Public response deadline exceeded')
                    if not block: break
                    data.extend(block)
                    if len(data)>limit: raise ValueError('Response exceeds size limit')
                if response.length not in (None,0):
                    raise ValueError('Incomplete public response')
                return response.status, response.headers, bytes(data)
        except (OSError,http.client.HTTPException) as exc:
            # Windows aborts a blocked read with WSAECONNABORTED, whereas
            # POSIX often returns EOF. Normalize only when our watchdog fired.
            if expired.is_set():raise TimeoutError('Public response deadline exceeded') from exc
            raise
        finally:
            if watchdog is not None: watchdog.cancel()
            connection.close()

    def allowed(self, url):
        p = urlsplit(public_url(url)); origin = f'{p.scheme}://{p.netloc}'
        if origin not in self.robots:
            parser = RobotFileParser(); parser.set_url(origin+'/robots.txt')
            try:
                status, _, body = self._request(parser.url, 512_000)
                # Conservative: robots redirect or unexpected response means stop.
                if status != 200:
                    return False
                parser.parse(body.decode('utf-8',errors='replace').splitlines())
            except HTTPError as err:
                if err.code in (404,410): parser.parse([])
                else: return False
            self.robots[origin] = parser
        parser = self.robots[origin]
        required_delay = parser.crawl_delay('NileFinReports') or parser.crawl_delay('*') or 1
        self.delay = max(self.delay, required_delay)
        if self.delay > 30: raise ValueError('Site requires a crawl delay above 30 seconds; use manual browsing')
        return parser.can_fetch('NileFinReports',url)

    def fetch(self, url, limit=2_000_000):
        for _ in range(5):
            url = public_url(url)
            if not self.allowed(url): raise ValueError('robots.txt does not permit this request')
            status, headers, data = self._request(url, limit)
            if status in (301,302,303,307,308):
                if not headers.get('Location'): raise ValueError('Redirect has no location')
                next_url = urljoin(url, headers['Location'])
                if urlsplit(url).scheme == 'https' and urlsplit(next_url).scheme != 'https':
                    raise ValueError('HTTPS downgrade blocked')
                url = next_url; continue
            return url, headers, data
        raise ValueError('Too many redirects')

class Candidates(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True); self.base=base; self.items={}; self.current=None; self.label=[]
    def handle_starttag(self,tag,attrs):
        if tag == 'a':
            self.current=dict(attrs).get('href'); self.label=[]
    def handle_data(self,data):
        if self.current: self.label.append(data)
    def handle_endtag(self,tag):
        if tag!='a' or not self.current: return
        try:
            u=urldefrag(report_url(urljoin(self.base,self.current)))[0]
            label=' '.join(' '.join(self.label).split())
            if urlsplit(u).path.lower().endswith('.pdf') or any(t in label.lower() for t in ('financial statement','financial report','قوائم مالية','القوائم المالية','annual report','التقرير السنوي')):
                self.items[u]={'url':u,'label':label,'direct_pdf_hint':urlsplit(u).path.lower().endswith('.pdf')}
        except ValueError: pass
        self.current=None

def discover(url, collector=None):
    final, headers, data=(collector or Collector()).fetch(url)
    if 'html' not in headers.get('Content-Type','').lower(): raise ValueError('Expected an HTML source page')
    parser=Candidates(final)
    try: text=data.decode(headers.get_content_charset() or 'utf-8',errors='replace')
    except LookupError: text=data.decode('utf-8',errors='replace')
    parser.feed(text)
    return sorted(parser.items.values(),key=lambda x:x['url'])

def download_pdf(url, destination, collector=None):
    from pathlib import Path
    import hashlib
    target=Path(destination)
    if target.exists(): raise ValueError('Destination exists; refusing to overwrite')
    final, _, data=(collector or Collector()).fetch(url, limit=25_000_000)
    if b'%PDF-' not in data[:1024]: raise ValueError('Response is not a PDF by header')
    with target.open('xb') as f: f.write(data)
    return {'url':final,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'status':'candidate; content not verified'}


def discover_many(urls, collector=None):
    """Collect from up to 100 explicit pages; retain per-source failures."""
    urls = list(dict.fromkeys(u.strip() for u in urls if u.strip()))
    if not 1 <= len(urls) <= 100:
        raise ValueError('Provide 1–100 distinct source URLs')
    collector = collector or Collector()
    results = []
    for url in urls:
        try:
            results.append({'source_url': url, 'candidates': discover(url, collector), 'error': None})
        except (ValueError, OSError, http.client.HTTPException) as exc:
            results.append({'source_url': url, 'candidates': [], 'error': str(exc)})
    return results
