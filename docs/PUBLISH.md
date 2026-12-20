# Release procedure

Review the public source manifest, test installation, run the security and
platform workflows and verify the exact commit before tagging it. Keep
private material out of commits, artifacts, screenshots and issue attachments.
Use a new candidate tag for changed code. Attach the checked wheel, sdist
and SHA256SUMS.txt to GitHub Releases. Verify all three digests.
For archival citation, connect the authorized GitHub account to Zenodo,
enable this repository and check the deposited record before adding its DOI.

## PyPI (manual only)

Check the normalized name and ownership using the PyPI account publishing settings. Do not treat the project as available on PyPI until the public distribution has been verified.
A prior 404 does not reserve a name. Register/secure your account; under
Publishing create a pending Trusted Publisher if the project does not exist
(or add a publisher if it does). Use the exact GitHub owner, repo, workflow
filename `publish-pypi.yml`, environment `pypi`. Configure the GitHub
environment with required reviewers if supported. Only after CI succeeds and
the owner approves, create the tag and dispatch the workflow **on that tag**
with `PUBLISH` and the explicit index target. First use a separately authorized TestPyPI account and pending publisher with environment `testpypi`, select `testpypi`, and verify the exact package using the isolated test index. Production uses environment `pypi` and target `pypi`. Both require account ownership; TestPyPI authorization does not grant production access. Ensure its package hash and logs are reviewed. No PyPI token
is stored in the repository, and nothing publishes on ordinary pushes.
If the name is claimed by another owner, stop and choose a distinct name;
never upload to an unrelated project. See https://docs.pypi.org/trusted-publishers/.

## Local gate

`python tools/release_gate.py . --output ../acceptance-evidence` on an unchanged
extracted ZIP with dev dependencies and all required OCR languages installed.
The manifest checks exact package bytes; the gate is not a signed
attestation, independent audit or permission to publish. `--stable` fails
closed. Remote checks remain required.
