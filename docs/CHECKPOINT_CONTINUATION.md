# POST11 continuation checkpoint (not a Stable release)

This working snapshot retains the POST11 runtime version. The engineering tools and private corroboration evidence have changed; it is not the original byte-identical POST11 package or a newly certified release.

On Windows, extract the private archive into a dedicated project directory on a drive with adequate free space. Preserve the original archive. Use the existing project virtual environment (Python 3.11+ with dev dependencies); no administrator privileges are required for the following commands. The program only searches directories you explicitly pass. Do not pass the root of an entire drive. Output must be outside input folders and the extracted package. Quote the actual paths selected on your computer.

```powershell
python tools/close_sec.py --search "D:\SEC_Data" --search ([Environment]::GetFolderPath('Desktop')) --search "$HOME\Downloads" --workspace "D:\NileFinReports_Workspace\SEC_Continuation"
```

Omit search folders that do not exist. The tool recognizes canonical filenames and browser duplicates, verifies archive structure, CRC, quarter, and SHA-256, and refuses differing valid archives for one quarter. It processes each remaining quarter, preserves completed evidence, checks the candidate database, and generates merged output without changing the candidate DB. It returns a nonzero exit code while missing or failed quarters remain. Review `batch/batch_report.json`, `inventory.json`, and merged reports. If an incomplete match directory exists, retain it and use a separate fresh workspace after diagnosing the failure. Output is evidence, not original-filing approval.

Optional: if the required files are not already saved, add `--download --user-agent "Your organization your-contact-email@example.org"` only after verifying SEC's access policy and replacing the example contact locally. The tool uses the fixed official SEC URL, serial requests, a size limit, and validates archives before accepting them. An interrupted `.partial` is not reused; manually inspect/remove only that project-owned partial before retrying. The script does not automatically authenticate publisher identity and does not bypass SEC limits. The publication scope is conservative by default; verify the official listing before changing it.

Run checkpointed local package acceptance in a separate evidence directory:

```powershell
python tools/release_gate.py . --private --output "D:\NileFinReports_Workspace\LocalGate"
python tools/release_gate.py . --private --output "D:\NileFinReports_Workspace\LocalGate" --resume
```

Only successful test batches with matching package manifest, runtime package fingerprint, test source and evidence digests are reused. If OS dependencies or external executables change, use a new evidence directory. Failure and timeouts are never counted as passes. Version, documentation, sample import/export, database integrity and post-run manifest checks are repeated. Stable is always false in this internal gate; external tests remain separate.

Nothing here installs new dependencies, accesses the computer remotely, publishes to GitHub, or certifies original filings. The Windows executable, independent audit, held-out OCR, live AI and other external requirements still require real evidence.
