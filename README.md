# EAT Support Platform

Private Codex development repository for EAT/ESB support and the planned reusable support platform.

## Baseline

Imported from the deployed release `20261112T190348Z`, collected 2026-12-03, including the deployed login recovery changes. Application source is preserved. This import does not deploy anything.

Python 3.12 on Linux is the validated development environment. macOS and Windows distribution packages are planned, not yet validated. Keep Ollama `qwen3:1.7b` as the baseline model.

## Validate from a clean checkout

```bash
bash scripts/validate.sh
```

Creates `.venv-review`, installs constrained dependencies, runs unit tests, retrieval benchmarks, static checks and a real loopback portal smoke test with disposable data. It does not connect to Discord or Ollama. Package downloads require network access; the HTTP test requires loopback binding.

Observed on 2026-12-03: 56 tests passed; one upstream audioop deprecation warning; 56/56 supported retrieval questions correct at rank one; 4/4 unsupported questions rejected; 14/14 regressions passed; eight authenticated portal pages passed. These are retrieval and application checks, not a model-answer accuracy or penetration-test certification.

## Development

Read [AGENTS.md](AGENTS.md), [development plan](docs/DEVELOPMENT.md), [baseline provenance](docs/BASELINE.md) and [local setup](docs/LOCAL_SETUP.md).

The immutable `tests/fixtures/knowledge.db` contains 102 documentation guides. Never use it as a mutable production database. Runtime databases, credentials, conversations and logs are excluded from version control. `.env.example` contains placeholders only.

The first milestone is a build-versus-adopt evaluation: EAT plus Chatwoot, followed by an AnythingLLM comparison. Neither platform has been adopted or installed in production.

## Production

Production deployment remains explicitly approval-gated. Historical deployment procedures are in `docs/OPERATIONS.md`; review their applicability before use. Publishing Git commits never deploys production. Cloudflare proxy trust, secure-cookie policy, external security testing and platform portability remain open work.
