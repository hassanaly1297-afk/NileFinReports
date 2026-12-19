# SEC quarter continuation — Research Preview

The original SEC, EGX and four-issuer global databases remain byte-identical. All SEC values retain `structured_candidate / unknown`. Q1 evidence in the private `qa/sec-data-20261216` directory is retained verbatim. The additional candidate planning is not original-filing validation and does not establish consolidated scope or first availability.

## Resume without repeating completed work

On the private extracted package, use Python 3.11+ with the project source. Paths below are examples; use a new external work directory for each run. Existing evidence and delta outputs must not be overwritten. Do not use an old wheel for these tools; they are supplied in the source distribution.

1. Download official quarterly ZIPs only from https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets (2021–2025 Q2 first; 2026 Q2 and additional quarters according to the private priority table). Keep raw ZIPs outside the public repository. Cached 2022–2026 Q1 ZIPs are needed only for previously unchecked rows, not for repeating previous evidence. Q4 2026 was not listed at the time of this checkpoint.
2. The private `qa/post9_delta/combined/unchecked_plan.csv` contains only previously unchecked filing-period keys. For each supplied quarter, run, using a distinct new output folder per quarter:

```sh
python tools/match_primary_statements.py data/SEC_CompanyFacts_2021_2025.sqlite qa/post9_delta/combined/unchecked_plan.csv /path/to/2024q2.zip /path/to/new_evidence/expanded-2024q2 --quarter 2024q2
```

The matcher verifies ZIP CRC, member schema and filing-quarter identity before running, records hashes, and rejects an existing output. It deliberately fails closed if the submission dates span unexpected quarters; investigate official filing cutoff differences before relaxing that check. It checks the actual filed date, currency, taxonomy, accession and period. FSDS dates may be rounded; exact/current is separately reported. It does not approve original filings. Do not use a Q1 file renamed as Q2.

3. Combine with the unchanged old Q1 evidence, the new all-quarter plan and the exact pending plan used for the new matching:

```sh
python tools/combine_expanded.py --plan qa/sec-data-20261216/expanded_plan.csv --plan qa/post9_delta/expanded_all_quarters.csv --plan qa/post9_delta/combined/unchecked_plan.csv --evidence-root qa/sec-data-20261216 --evidence-root /path/to/new_evidence --output /path/to/new_combined
```

Each additional evidence root must be supplied explicitly. Matching only the remaining unchecked keys prevents duplicate evidence. A repeated archive hash across different quarters, an ambiguous legacy join, mixed database snapshots, changed evidence hash, duplicate key, or conflicting plan is rejected. The earliest matched representative of identical content is only a locator, not the first publication date. Multiple content paths are left unresolved. Unique paths are unique **among checked evidence**, not against all future/unreviewed filings. The `conflict_ledger.csv` preserves candidates; a reviewer must resolve conflicts using originals, not automatically choose by date.

4. Use `tools/audit_candidate_data.py` on the new combined directory to generate a new field-level and period-level original-filing queue. Review the original filing HTML/iXBRL (not just the index), confirm each of six facts, consolidated scope, currency, fiscal period, unit, context, accession, actual availability and revisions. Save document SHA-256 and per-field locators. No automated status changes are made. No source URL is evidence of an original review by itself.

5. Run the source tests and release gate after changes, from new extracted packages. The local gate is not a stable certification. No data, private evidence or user archive should be published without approval.

## POST10 continuation checkpoint

2021–2025 Q2 are now checked. Do not repeat them. Use `qa/post10_delta/combined/unchecked_plan.csv` for the next archive; first priority is 2026q2, followed by the previously cached Q1 files for the newly pending periods. Include all three prior plan CSVs, the new pending plan, all prior evidence roots (including `qa/post10_delta/matches`), and the new evidence root in the next merge. `tools/continuation_audit.py` validates the field evidence against the candidate database and ranks remaining quarters from the merged actual results; see `--help`. The private `qa/post10_delta/validation` contains the results. The updated audit queue includes flags for broader numeric conflicts and remaining unchecked periods, even when the exact/current checked path is unique. Review those before approval. CSV source labels are untrusted text; import as text rather than executing spreadsheet formulas. No original document review or Stable certification is implied.

## POST11 checkpoint

The four user-supplied quarters 2022q3, 2023q3, 2025q3 and 2026q2 have been matched. Use the current private `qa/post11_delta/combined/unchecked_plan.csv` only. Place all remaining original ZIPs in a separate directory. For example, from the private project root:

```sh
python tools/batch_quarter_match.py data/SEC_CompanyFacts_2021_2025.sqlite qa/post11_delta/combined/unchecked_plan.csv ../SEC_INPUTS ../POST12_BATCH
```

This offline tool reports missing quarters and verifies completed evidence; incomplete input is a nonzero exit. It does not download, resolve conflicts, or promote data. Preserve logs and retry in a new directory if a failed matcher left partial evidence. For merging use all four historical plan files listed in the POST11 checkpoint plus the POST11 pending plan, all three prior evidence roots plus POST11 matches and the new batch matches. The exact commands are in the private delivery instructions. Review original filing documents and provenance separately.
