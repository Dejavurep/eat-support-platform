# Codex development instructions

## Scope and workflow
- Codex is the sole development tool. GitHub is the source of truth.
- Preserve the imported baseline and deployed login recovery behavior.
- Complete agreed Phase 2: website support, human handover with context and ownership, answer-quality reporting, and verified secure remote administration.
- Evaluate EAT + Chatwoot before building a custom support inbox. Compare AnythingLLM against EAT before deciding to adopt it. Adoption is not yet approved.
- Build product profiles and local/cloud provider interfaces as enabling work; personal subscription connections require officially supported eligibility.
- Keep qwen3:1.7b as the baseline. Do not silently change models or route data to paid/external inference.

## Safety and data
- Never deploy, restart, or connect tests to production without explicit user approval for that release.
- Never commit credentials, real .env files, customer conversations, runtime databases, logs or production backups.
- tests/fixtures/knowledge.db is an immutable documentation fixture. Preserve its checksum; use disposable copies for mutations.
- Keep customer/product knowledge, permissions and conversations isolated.
- Do not change benchmark labels or acceptance thresholds to hide regressions.

## Validation and delivery
- Python 3.12, Linux is the validated baseline. Run bash scripts/validate.sh after relevant application changes.
- Full validation uses temporary accounts and loopback HTTP; no live Discord or Ollama is needed.
- Keep secrets out of diagnostics. Use a separate Discord test server and credentials for later integration tests.
- Prefer small branches and reviewable pull requests; include behavior, tests and limitations.
- Deliver consolidated setup/deployment scripts with preflight checks, backup, validation and rollback. Avoid manual patch fragments.
- Every release must record source revision, dependency versions and known gaps. CI must not deploy production.
