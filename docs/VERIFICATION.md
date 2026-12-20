# Local verification — 2.0.0rc13

Run tools/release_gate.py from an extracted delivery; it checks payload hashes, public exclusion patterns, regression tests, package installation and private database integrity as applicable. Confirm the exact commit's GitHub Actions results separately. RC10 historical Linux tests/builds are not evidence of RC11. Cross-platform OCR values are candidates requiring source verification; exact digits on the Linux reference fixture are tested, not certified for other real documents or operating systems.

RC13 makes the HTTPS minimum protocol explicit and restricts redirect headers to fixed language-specific literals. Verify the CodeQL outcome separately from Bandit and runtime dependency scans.
