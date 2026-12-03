# Phase 1 implementation review

**Status: implemented and locally validated; production activation awaits explicit approval.**

The package contains the complete agreed Phase 1 implementation: improved retrieval and confidence handling, conversation and response reliability changes, a working administration portal, source ingestion and publishing, and consolidated validation/deployment/backup/verification/rollback tooling. The live Oracle VM has not been accessed or changed. The currently configured model has not been switched or invoked during validation.

## Actual reproducible results

The review and runtime archives contain identical `bot_v3.py` and `knowledge.py` sources, verified by SHA-256. The runtime database contains 102 guides and passes SQLite integrity checks. Both that database snapshot and the original 60-question file remain byte-for-byte unchanged in this package.

| Check | Supplied implementation, rerun locally | Phase 1 implementation |
|---|---:|---:|
| Supported questions: expected title and interface ranked first | 43/56, 76.8% | 56/56, 100% |
| Supported questions: expected title and interface in top three | 51/56, 91.1% | 56/56, 100% |
| Supported questions accepted by confidence gate | 56/56 | 56/56 |
| Unsupported questions rejected by bot confidence policy | 0/4 | 4/4 |
| Original targeted regressions ranked first | 9/14 | 14/14 |
| Current targeted regressions accepted by confidence gate | Not used as baseline comparison | 14/14 |
| Automated behavior/security/operations tests | Not supplied | 56 passed |
| Real Waitress HTTP smoke | Not supplied | 8 authenticated pages passed |
| Offline source/security checks | Not supplied | Passed, no flagged findings |

The benchmark uses **exact expected title AND expected interface** for every supported question, including questions that do not explicitly name the interface. The original labels and scoring rules were not relaxed. A supplied, unapplied patch proposed relaxing those version rules; it was inspected but not applied. The independent wrapper checks the original question-file hash and reports rank and confidence separately. A separate assertion also verifies that general subscription payment retrieves guide ID 35, rather than the similarly named dashboard-plugin payment guide.

The 14 regression cases also use strict title/interface matching. Troubleshooting cases without an exact documented remedy can pass retrieval while retaining `related` confidence; the bot then asks focused diagnostics rather than claiming a confirmed solution.

Evidence is in `reports/benchmark.json`, `reports/benchmark.txt`, `reports/validation.txt`, `reports/security.json` and `reports/http-smoke.json`. The full benchmark report includes each question, ranked results, confidence and source identifiers. Input hashes are in `docs/input-hashes.json`. `docs/baseline/` preserves the original source so the baseline can be rerun.

Reproduce everything with `./scripts/validate.sh`. It uses isolated fixtures, controlled model/Discord substitutes, a real local WSGI server and disposable deployment targets; it does not connect to production, Discord or Ollama.

## Functional changes

- Retrieval recognizes LD Player spelling variants, respects requested interfaces, distinguishes connection-IP, proxy, update, CLI and dashboard tasks, and prefers evidence that covers the actual topic. Unsupported platform/topic requests cannot become strong matches merely because they include 'ESB'.
- MEmu startup symptoms with only related evidence remain diagnostic. ADB answers preserve the supplied guide's actual sequence, **21503, 21513, 21523, 21533**, and its complete PowerShell verification command. They do not use an invented 5030-based sequence.
- Member/channel conversation isolation and requester-owned case links prevent unrelated questions from contaminating answers. Explicitly linked history survives restarts through existing case/event tables. Only the questioner's resolution closes a public case, and negated resolution phrases are handled.
- Durable claims cover direct and proactive replies. Model work is serialized, bounded and timed out. Model failures and rejected output produce a source extract instead of a guessed answer. Unsupported and related cases do not spend a model call inventing a fix.
- The portal implements Super Admin, Admin and User roles, password/session administration, CSRF protection, throttling, audit records, aggregate reporting, activity monitoring, case management and CSV export.
- Knowledge can be imported from approved documentation URLs, TXT/MD/HTML/PDF/DOCX files or text. Every import becomes a reviewable draft. Publishing updates the shared corpus and FTS index without a bot restart, with audit, source-conflict detection and revision preservation. Archive and restore workflows retain guide metadata and identity.
- Deployment prepares an isolated release and dependency environment, checks drift and prerequisites, validates before handover, creates online SQLite backups, preserves production configuration/data, supervises the pair through a user service, verifies readiness and rolls back automatically if activation fails.

## Remaining risks and unverified boundaries

1. **Live acceptance is pending.** The archives do not contain the actual model configuration value, Discord credentials, or live case database. No live model quality, response latency, gateway behavior or ARM64 process/service activation is claimed. Compatible case fixtures and a real disposable legacy-process restart were tested; the full deployment controller was exercised with substituted systemd/install steps, including activation failure and rollback. Host user-service behavior remains a VM check.
2. **The retrieval score is specific to the supplied corpus and questions.** These questions informed the implementation; 100% is not a blind generalization score. Additional paraphrase, unsupported-topic and factual-value checks pass, but wider support traffic still needs observation.
3. **External URL fetching was tested with controlled responses and address validation, not a live fetch from the documentation site.** Changes in the remote page structure may require extraction adjustments. URL imports are restricted to the official documentation hosts. PDF uploads require extractable text; image-only PDF OCR is not included.
4. **Browser rendering is unverified.** Chromium could not launch because this execution environment blocks a required socket. Actual HTTP login and eight authenticated pages pass, and templates/CSS are implemented, but no browser screenshot or mobile visual pass is claimed.
5. **Security checks are scoped.** Authorization, session, CSRF, extraction, SSRF and data-preservation tests pass. This was not a live penetration test or dependency advisory scan, and no CVE-clean claim is made. Rule-based answer checks cannot prove all natural-language statements are grounded. Durable delivery claims reduce duplicates but cannot guarantee exactly-once delivery across ambiguous Discord transport failures.
6. **Operational prerequisites are explicit.** The installer requires persistent user services and rollback-journal SQLite mode for atomic cross-database audit writes. It refuses source drift, an occupied portal port, multiple legacy processes or an independently managed legacy service. It does not silently change those conditions. Activity, revisions and audit records need normal disk/retention management; new telemetry begins at deployment.

## Deployment review procedure

Read OPERATIONS.md and SECURITY.md, inspect the source and reports, then give explicit approval before any VM action. The consolidated deployment entry point after approval is:

```bash
./scripts/deploy.sh --approved --project "$HOME/eat-discord-agent"
```

The script asks for the initial Super Admin password and handles the remaining preparation, checks, backup, handover and verification. The portal is reached through an SSH tunnel; no public port or paid service is created. Runtime rollback is one command and preserves new production records.

## Short live acceptance checklist after approved activation

- Confirm exactly one Discord bot process is connected, the original model value is unchanged, and existing support cases and all expected guides are visible.
- Send one documented setup question, the MEmu ADB-port question, a 59% symptom and an unsupported-topic question. Verify correct source/interface, exact port values and honest diagnostic/unsupported behavior.
- Test a linked follow-up and two members asking different questions. Confirm no duplicate reply and no cross-member context mixing.
- Confirm Super Admin/Admin/User access boundaries, sign-out/session revocation and audit records through a real browser, including a narrow mobile viewport.
- Import one official URL and one harmless document, review/publish, verify retrieval, then restore the prior revision if an existing guide was edited.
- Inspect actual latency, CPU/RAM, activity/heartbeat and logs; confirm a valid backup and the printed rollback command. Run rollback if acceptance fails.

Completion of these checks is production acceptance, separate from the completed local implementation and review package.
