# Roadmap to v2.0.0 Stable

Public research previews and mandatory Stable gates are separate. A release may contain only independently eligible assets; never weaken acceptance criteria or mark a build passing solely because an archive exists.

| Priority | Workstream | Acceptance evidence |
|---|---|---|
| P0 | CodeQL, dependency, secret and native security | Exact-release alerts reviewed; PyPI/OSV and static gates pass; native CVE inventory mapped to versions and advisories, no unacceptable unresolved risk |
| P1 | Independent financial OCR | Preregistered ground truth, at least 30 legally accessible varied reports; document holdout; field, value, unit, period and scope metrics plus abstention/false positives |
| P1 | General search/download | Real independent company/year searches through UI, lawful source validation and verified downloads; bounded batch operations and source provenance |
| P1 | Localization & research workflows | Complete EN/AR route, error, state and workbook audit; independent review; only verified entries enter research panel |
| P1 | Financial models & Excel | Independent test vectors for each advertised model and real reviewed multi-company/year workbook round-trip; missing and incompatible inputs remain unavailable |
| P1 | Durability and scale | Restart/resume for long OCR/import tasks; representative distinct reports; verified migration from RC16 and RC17, rollback and recovery |
| P1 | Deployment | Exact Windows/Linux/macOS preflight and native scan, desktop acceptance, installer and architecture verification; checksums of published downloads |
| P2 | Accessibility and usability | Complete button/link audit, keyboard and responsive interaction, non-technical user acceptance |
| P3 | Further integrations | Optional provider integrations and enhanced datasets, separately scoped |

The previous 78/100 assessment applies to RC17, not automatically to RC18. See GitHub Issues for trackable work, PR #7 for integration and the release acceptance evidence for decisions.
