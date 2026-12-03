# Development backlog and acceptance gates

## 1. Reproducible baseline
Preserve deployed code and login fix; record source/fixture integrity and run bundled validation. Add dedicated tests for two-tab login, authenticated visits to /login, failed credentials, CSRF rejection and no-secret diagnostics. Review stale operations documentation before any deployment.

## 2. Chatwoot evaluation
Use a separate staging instance and test data. Verify website question -> EAT response -> handover with transcript, requester and attempted troubleshooting -> assigned human response. Bot must pause during human ownership; explicit resumption must work. Test duplicate/out-of-order webhook events, retries, authentication and conversation mapping. Record Community Edition feature boundaries and resource consumption. Do not replace production.

## 3. AnythingLLM comparison
Use the same immutable knowledge, questions and local model as EAT. Measure answer grounding, interface-version correctness, unsupported queries, multi-turn handling, latency and memory. Add held-out examples rather than tuning only to the existing benchmark. Verify ARM64 and edition-specific feature limitations. Decide adopt/retain based on evidence and maintenance cost.

## 4. Reusable foundations
Product profiles: branding, supported versions, approved source domains, roles, knowledge, channels and escalation policies. Provider interface: local-only, cloud-only, explicitly permitted fallback, timeouts, retry/cost limits, secret storage and audit. No unsupported personal-account proxies. Missing knowledge should trigger clarification/escalation, not an automatic stronger-model guess.

## 5. Complete Phase 2
Website chatbot; secure remote portal; human case ownership/handover; answer-quality and unresolved-topic reporting. Acceptance includes complete customer journeys, server-side permissions and product separation. Adopted integrations must have documented ownership and upgrade paths.

## 6. Security and release readiness
Dependency inventory/advisory scanning, external penetration test, reverse-proxy/cookie/CSRF validation, restore drill, upgrade/rollback, resource/load tests and release documentation. Distinguish retrieval correctness from generated-answer quality. Keep production approval separate.

## 7. Product packaging
Linux ARM64/AMD64 first; optional local model installation; cloud-only setup without model downloads. Then validate macOS and Windows installers, lifecycle management and backup/restore. Pilot a second non-EAT product without core-code edits. Shared multi-tenant hosting and billing remain deferred pending isolation validation.

All implementation through Codex, with one repository/backlog. No automatic production deployment.
