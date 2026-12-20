## 2.0.0rc16 — Local report-to-panel research workflow (candidate)

- Add explicit report-folder selection and a local GUI launcher with workspace
  locking, port contention recovery and orderly stop/restart.
- Link catalog PDF fingerprints to identity review, bounded native/OCR candidate
  extraction, explicit per-field transcriptions, source pages, review history,
  ratio tables and panel/evidence exports.
- Preserve candidate/review boundaries; no automatic approval of OCR values.
  Add Excel batch ratio templates, reviewed TSV/CSV input and trusted XLSX CLI
  import. Display missing inputs and formatted rates without raw JSON.
- Add a consent-based public source-page link discovery UI, OCR language
  diagnostics, POST/Redirect/GET for scans and ratios, and catalog filter
  preservation. Previous RC15 DOI is unchanged.
- Windows desktop installer, language packaging, real representative OCR
  validation and independent accounting/security review remain acceptance gaps.

## 2.0.0rc15 — Financial-cell OCR and documentation links

Correct the published project logo and source-code links. Harden the unsigned
Arabic/Persian cell candidate against lost signs, punctuation, ambiguous
words and contradictory readings. Add a separate, strict grouped-integer
raw-line candidate for reviewer-selected cells; retain every result as
unapproved evidence. The small development pilot recovered one of six selected
cells and withheld five; it is not evidence of production OCR accuracy.
Prepare a separate manual TestPyPI OIDC target. This remains a research
prerelease; see the benchmark and publishing instructions.

## 2.0.0rc14 — Accounting and document review

Preserve small reconciliation differences at large magnitudes. Recognize
Arabic year folders and interim labels, abstain on conflicting titles and
reject ambiguous HTTP form submissions. Cache financial labels, filter the
OCR process environment and add the Egyptian report pilot. See the benchmark
before using extracted figures. This is a research prerelease.

# 2.0.0rc13 — explicit transport and redirect hardening

Set an explicit TLS 1.2 minimum for pinned HTTPS connections while preserving certificate and hostname verification. Construct local redirect Location headers only from fixed literals, retaining the strict language allowlist. Add regression coverage for TLS policy, allowed redirects, and rejected invalid language. RC12 remains a historical prerelease; use RC13 after checks.

# 2.0.0rc12 — macOS OCR compatibility candidate

Darwin may refuse certain limits. For explicitly trusted OCR only, report applied and unavailable caps in the response; keep Linux fail-closed behavior and bounded time, input, page, pixel and output size. Restricted Linux untrusted document workflows are unchanged. Windows does not provide POSIX resource limits. Actual CI outcomes must be checked separately.

# 2.0.0rc11 — cross-platform and security review candidate

Continues RC10. The OCR child process respects inherited resource limits. All OCR numerical results retain primary and alternate evidence and require human review. Linux reference fixture accuracy remains enforced; Windows/macOS may recognize digits differently. A cross-platform test passing does not certify Arabic OCR accuracy. Runtime dependency auditing is isolated from static-analysis tooling. See CI logs for actual outcomes.

# 2.0.0rc10 — publication review candidate

This release candidate builds on 2.0.0rc9, preserves its research features, makes
the case-snapshot SQL statement explicitly static, strengthens private-file
exclusions, and documents authentication and credential handling. Review the
actual test and security evidence before publishing; not a stable release.

# 2.0.0rc9 — Egyptian research workflow (Research Preview)

Adds a local PDF catalog, immutable historical case register, source/link search, Arabic and English filters, authorized local file download with SHA-256 recheck, reviewed evidence panel export, and regression tests. Original registry and previous research evidence are retained. Private reconciliation is historical, not verification of all report slots. No claim of complete Egyptian or global dataset, automatic extraction accuracy, live AI verification, Windows executable or hosted release. See external audit/test reports for measured release gates.
