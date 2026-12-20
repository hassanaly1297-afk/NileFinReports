# RC16 local candidate evidence

Local Linux regression: 487 tests passed after correcting old raw-ratio
rendering assertions to validate formatted percentage output instead.
The report-to-panel test uses a generated synthetic native PDF, not a real
company statement. It exercises index, identity, extraction, manual review,
ratio display, Excel/CSV, stale-write rejection, port conflict and restart.
An independent synthetic 850-case XLSX batch (85 issuers, five years, two
scopes) exercised ratio calculations and XLSX transport. No private data
entered the test fixtures. A separate scan of 500 distinct generated PDFs
indexed all 500 and reported all 500 unchanged on repeat. The public-source
HTTP workflow was tested with mocked candidate links, not live source retrieval. Coverage was measured on local RC16 source only:
87.49% line / 76.39% branch (83.92% combined). See exact workflow
runs for subsequent commit verification. The previously selected six cells
on three private Arabic reports returned exactly the same candidate evidence
as RC15: one exact candidate, five abstentions. No new representative test
or improvement in OCR accuracy has been established.

Bandit reported nine low-severity process-launch/import notices, zero medium or high; selected Ruff security rules passed. The pinned 17-package runtime dependency audit reported no known vulnerabilities. The new candidate itself is not published on PyPI.

Wheel and source distribution were built and passed Twine; the installed
wheel smoke reported 18/18 passing. Local Chromium is unavailable in the
current environment, and the new Windows launcher was not tested on a
physical Windows desktop. Review the GitHub Actions run for the candidate
commit instead of claiming these tests passed locally. A signed Setup.exe,
automatic OCR model installation, independent accounting verification and
representative real-report extraction remain uncompleted.

---

# RC15 local verification

Linux, Python 3.12: 481 passing tests; 84.94% combined line/branch
coverage (88.61% lines, 77.31% branches). The selected Ruff security
rules passed. Bandit: eight low, zero medium/high findings. The isolated
runtime dependency audit found no known vulnerabilities in 17 indexed
packages; the unpublished package itself is not indexed. See the
[reviewer-guided pilot](BENCHMARK.md) and exact commit's
[Actions](https://github.com/hassanaly1297-afk/NileFinReports/actions).
These local results do not certify financial accuracy or external publication.

# RC14 local verification

Linux, Python 3.12: 455 passing tests, 84.71% branch-aware coverage.
Bandit recorded eight low and zero medium or high findings. See SECURITY.md
for the subprocess review and [the pilot](BENCHMARK.md) for observed limitations.
Use [Actions](https://github.com/hassanaly1297-afk/NileFinReports/actions)
for remote outcomes by commit.

# Verified release candidate — 2.0.0rc13

The published prerelease [v2.0.0rc13](https://github.com/hassanaly1297-afk/NileFinReports/releases/tag/v2.0.0rc13) points to commit `39f2f50ad0d19c66826d5fcc57bc379776cecbb7`. This post-publication documentation records checks for that exact tag without moving it.

| Check | Result |
|---|---|
| Local Linux / Python 3.12 | 438 tests passed; 84.57% branch-aware coverage |
| Clean wheel install/workflow | 18/18 scenarios passed |
| Package metadata | Wheel and sdist passed Twine checks |
| [Cross-platform CI](https://github.com/hassanaly1297-afk/NileFinReports/actions/runs/50559166655) | 6/6 jobs, Ubuntu, Windows, macOS; Python 3.11 and 3.13 |
| [Package CI](https://github.com/hassanaly1297-afk/NileFinReports/actions/runs/50559166609) | 3/3 jobs; wheel, Docker, browser |
| [Security CI](https://github.com/hassanaly1297-afk/NileFinReports/actions/runs/50559166694) | 2/2 jobs; runtime and scanner |
| Local pip-audit | 17 auditable packages, 0 known vulnerabilities; the unpublished NileFinReports package itself was not indexed |
| Local Bandit and Ruff security subset | 0 medium/high Bandit findings, 9 low; selected Ruff rules passed |
| CodeQL (owner-only alert panel; [public workflow runs](https://github.com/hassanaly1297-afk/NileFinReports/actions)) | 3 previous alerts closed after RC13 hardening, 0 open on main at review |
| Public file audit | 166 content files matched their SHA-256 manifest; no selected credential/path patterns or disallowed private types found |

The release assets' SHA-256 digests are on the release page and in its SHA256SUMS.txt. The source manifest is a separate file. These checks are not an independent security audit, proof of financial accuracy, or a stable-production guarantee. Native Windows installers and independent representative OCR validation remain unverified. OCR values require source review.

Run tools/release_gate.py from an extracted source delivery with dev dependencies; the local gate checks payload hashes, exclusion patterns, regression tests, and sample round-trip integrity. Use tools/installed_smoke.py to separately test wheel installation. Confirm the exact commit's GitHub Actions results for any future candidate.
