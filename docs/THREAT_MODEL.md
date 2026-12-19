# Threat model and trust boundaries

Assets: local research databases, imported reports, source provenance, point-in-time dates, API credentials, and release evidence. The threat model assumes a trusted installed runtime and operator, and treats incoming files, URLs, report contents and AI responses as untrusted. The local dashboard is not a multi-user authenticated service and must not be exposed to the internet.

| Boundary | Risk | Current controls and limitations |
|---|---|---|
| HTTP local dashboard | Cross-origin requests, injection, unexpected host | Loopback binding, Host checks, CSRF tokens, escaping, parameterized SQL; regression tests. No cloud deployment assurance. |
| Remote retrieval | SSRF, rebinding, redirects | Public-address resolution, pinned connections, TLS hostname checks, redirect and size limits. No live penetration test. |
| File path / archive | Symlinks, traversal, archive bombs, resource exhaustion | Descriptor-relative no-follow PDF open, regular file and size checks, bounded archives. Explicit trust required for non-isolated parsers. |
| Restricted PDF worker | Malicious document, file/network access | Linux worker preloads trusted runtime, receives bytes after seccomp activation, closes extra descriptors and limits resources. Default-deny syscall policy; not a complete OS sandbox against kernel vulnerabilities. Other OSs lack this isolated mode. |
| Numeric extraction | Wrong label, wrong period, wrong OCR values | Candidates retain provenance and need manual review; guided numeric cells use reviewer-selected coordinates, require manual period/sign/unit verification and may abstain; ambiguous subtotal matches rejected; no automatic approval. |
| AI | Prompt injection, disclosure, fabricated facts | Optional explicit API use, env credentials, candidate-only outputs with validation. Live model not tested; never treat document instructions as trusted. |
| Financial storage | Temporal leakage, data poisoning | Validated fields, disclosure dates, transaction rollback, source records, conservative completeness checks. Data validation is not external accounting assurance. |
| Release supply chain | Modified ZIP, forged evidence | Manifest verification, optional external expected digest, source and evidence bindings, private data exclusions; hashes are integrity checks, not signatures. No independent auditor or signed provenance. |

Residual risks: dependencies and kernel vulnerabilities, OCR errors, unsupported cross-platform isolation, incomplete real-world corpus and independent security verification. Release Stable must remain blocked until required independent and cross-platform evidence exists. Report vulnerabilities through the responsible disclosure instructions in SECURITY.md; never send credentials or private reports in a public issue.
