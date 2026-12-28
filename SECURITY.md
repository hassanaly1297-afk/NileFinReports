# Security

This is a local single-user application. Do not expose the dashboard to external networks. Use trusted local files and trusted publisher URLs. The dashboard binds to loopback, checks Host headers and uses a random CSRF token for POST requests. It is not authenticated multi-user software.

The opt-in collector rejects non-public addresses, nonstandard ports and unapproved robots requests, disables proxies and checks redirects. The collector connects directly to an address from the validated DNS response and preserves hostname verification for TLS, reducing DNS rebinding exposure. It has not undergone independent penetration testing; do not expose it as a server API or treat it as an isolation boundary. Size and timeout limits are best-effort, not a sandbox. PDF parsing can consume resources; avoid untrusted or unusually complex documents, keep dependencies updated and use an isolated environment when appropriate.

Report security issues privately to the eventual repository maintainer using GitHub private vulnerability reporting (enabled in the public repository). Do not post sensitive research records or exploit details in public issues. No independent security audit has been performed.

## 1.2 controls

- Explicit IP multicast/reserved/mapped-address rejection; HTTPS downgrades blocked. HTTP sources remain unencrypted.
- Dashboard rejects cross-origin POSTs, nonmatching tokens and oversized forms. It remains single-user and loopback-only.
- OCR runs in a child process with page, file, pixel and time limits; this is **not** a sandbox, antivirus or proof against malicious PDFs. Native PDF parsing remains in-process. Use isolated execution for untrusted files.
- Cloud AI is disabled unless explicitly allowed, uses a fixed TLS endpoint and sends minimized candidate data. `store: false` does not imply zero retention. Keys are environment-only; no provider response or key is printed by the API error handler.
- GitHub security workflow runs Bandit, pip-audit and Ruff. Check the latest workflow and CodeQL results for the exact candidate commit. Independent audit, penetration testing, current dependency review and production hardening remain required.

## RC4
Untrusted PDF parsing is disabled by default. Explicit trusted-document opt-in is required. Linux OCR attempts socket denial via libseccomp with resource limits; not filesystem isolation or an independent audit. Report suspected vulnerabilities privately; do not send sensitive financial documents or API secrets.

## RC6 completion patch
Linux restricted intake uses descriptor-relative directory traversal without following symlinks, rejects parent traversal, and validates the bounded response before use. This is in addition to the seccomp worker's existing syscall policy. It does not prove safety against kernel/native library flaws, and legacy trusted-document functions are not a sandbox. Use the restricted function for untrusted input on supported Linux; no automatic fallback. The global HTTP view opens its selected database read-only and is loopback-only. SEC XBRL issuer matching rejects incorrect CIK labels. No independent review was completed for RC6; do not claim certification.

## RC13
Explicit TLS 1.2 minimum, hostname and certificate validation, and fixed-literal redirect locations for English and Arabic. CodeQL is enabled alongside the existing security workflow. Check the exact release commit for the latest scan results. Neither static checks nor dependency audits constitute a penetration test.

## Bandit review for RC14

The four B404 import notices and four B603 process-launch notices remain
visible. In cell_pdf.py and secure_pdf.py the fixed worker module runs with
the current interpreter. ocr.py invokes the trusted worker with a validated
language, resolution and page limit. recognition.py passes an argument list
to the locally installed OCR executable with a filtered environment and
timeout. None of these calls runs a shell. This design assumes a trustworthy
interpreter, PATH, packages and Tesseract installation. Never give a remote
user control of binary paths. Review again if any call site changes.

The XML reader imports ParseError from defusedxml directly and rejects DTDs,
external entities and malformed instances. No new Bandit exclusions were added.

## RC16 workflow review

The new report workflow uses the existing authorized-root/fingerprint checks,
snapshots the unchanged input for explicit trusted parsing, and keeps
candidate rows separate from manual attestations and dated global facts.
Preview hands the selected PDF to the browser's built-in PDF reader in a new
tab, not to an application HTML embed. Do not preview unknown documents
unless appropriately isolated. The GUI launcher binds only loopback and does
not scan automatically. The folder choice is saved locally, not uploaded.
The added Tesseract language diagnostic executes only the discovered
installed binary with a fixed --list-langs argument, filtered environment,
a timeout and bounded result validation. Its B603 notice is expected; no
suppression is applied. A trusted local binary is required. The new HTTP
forms retain existing Host/origin/CSRF/framing checks and use 303 redirects
with bounded in-memory result identifiers. The online discovery form
requires consent and reuses the public-address and robots policy controls.
This is not authenticated multi-user software, nor an independently audited
desktop application.

## Pillow dependency removal (RC17 closure)

The GitHub advisory [CVE-2026-137940 / GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
affects Pillow through 13.0.0. At the December 28, 2026 review the advisory had
no released patched version. Earlier frozen-only exclusions were not enough;
they left source installs exposed to the advisory.

The closure implementation removes Pillow and its two transitive dependency
paths (`pdfplumber`, `reportlab`) from **all** declared installation extras.
PDFium renders PDF pages into bounded NumPy uint8 rasters. The OCR child
writes its own P5/P6 PNM bytes rather than decoding arbitrary external images
with Pillow. The restricted cell recognizer generates local font templates
using PDFium. The ruled-table inspector uses PDFium's native coordinates; it
abstains from fabricating cells in an unruled grid. Registry coverage exports
and synthetic PDF fixtures use a small write-only PDF generator. Historical
independent scanned fixtures remain unchanged.

Security CI installs fresh runtime and all-extras development/build environments,
requires `pip check` and absence of the `PIL` module, records pip-audit output,
runs an independent OSV-backed audit, and generates SBOM artifacts. Frozen
Windows builds also test absence of the entire Pillow package. There is no
CVE ignore rule or fabricated patched version. Existing installations or
external packages may still install Pillow independently; use an isolated
clean environment and audit the actual deployed dependency closure.

The nine low-level Bandit subprocess findings (B404/B603) are retained:
trusted Tesseract executable selection or the current interpreter is passed as
the executable, arguments are separate list items without a shell, OCR paths
are bounded and the worker is time-limited; restricted workers consume PDF
bytes via stdin. These measures do not prove safety of a compromised external
Tesseract installation or arbitrary native code. The scanner's findings do
not amount to a comprehensive native-binary or unknown-vulnerability guarantee.
