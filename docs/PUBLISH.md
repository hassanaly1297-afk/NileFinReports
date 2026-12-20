# Publish the candidate safely

Start from the reviewed **public** ZIP. Never publish the private bundle, original
reports, external credentials, databases, caches, historical QA, or private logs.
The software has an MIT license; external data and dependencies retain their own
terms. The owner is responsible for reviewing their right to distribute.

For a first repository, create an empty **private** repository on GitHub, extract
the public ZIP, enter its NileFinReports directory, and run:

```sh
git init -b main
git add -A
git status --short
git commit -m "NileFinReports 2.0.0rc12 research preview"
git remote add origin https://github.com/YOUR_USERNAME/NileFinReports.git
git push -u origin main
```

If a repository already exists, clone it, create a branch, copy reviewed public
files into the clone (never overwrite .git), inspect git status/diff and submit a
pull request. Do not force-push, delete history or copy the private tree.

GitHub Actions are pinned to full commit SHAs resolved from their upstream
release refs; this is not an independent source-review or remote CI result. In
Actions, run cross-platform tests, package (wheel, Docker, browser), security,
and the manual Windows build. Download and inspect results. Treat unresolved
high/critical security findings and failed required checks as blockers.

Check the full Git history, all branches/tags, releases, Actions artifacts and
repository settings before making it public. Enable private vulnerability
reporting, protect main, require passing checks, and enable 2FA. After owner
approval, Settings > General > Danger Zone > Change repository visibility.

Tag the accepted commit `v2.0.0rc12`, make a GitHub prerelease, attach the tested
wheel/sdist and SHA-256. Attach a Windows portable artifact only after Windows
runs succeed; no signed installer is claimed. Never label this Stable while
the original acceptance matrix is not satisfied.

## PyPI (manual only)

Check the normalized name and ownership at https://pypi.org/project/nilefinreports/.
A prior 404 does not reserve a name. Register/secure your account; under
Publishing create a pending Trusted Publisher if the project does not exist
(or add a publisher if it does). Use the exact GitHub owner, repo, workflow
filename `publish-pypi.yml`, environment `pypi`. Configure the GitHub
environment with required reviewers if supported. Only after CI succeeds and
the owner approves, create the tag and dispatch the workflow **on that tag**
with `PUBLISH`. Ensure its package hash and logs are reviewed. No PyPI token
is stored in the repository, and nothing publishes on ordinary pushes.
If the name is claimed by another owner, stop and choose a distinct name;
never upload to an unrelated project. See https://docs.pypi.org/trusted-publishers/.

## Local gate

`python tools/release_gate.py . --output ../acceptance-evidence` on an unchanged
extracted ZIP with dev dependencies and all required OCR languages installed.
The manifest checks exact package bytes; the gate is not a signed
attestation, independent audit or permission to publish. `--stable` fails
closed. Remote checks remain required.
