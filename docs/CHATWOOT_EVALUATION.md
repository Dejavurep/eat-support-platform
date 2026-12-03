# EAT + Chatwoot evaluation

Date: 2026-12-03. Decision: proceed to a separate live staging trial;
adoption remains unapproved. This change is an offline design and policy
experiment, not a working connector or deployment.

## Product fit

Use Chatwoot for the website widget, agent inbox and conversation ownership.
Keep EAT responsible for knowledge retrieval, evidence checks, model selection
and answer-quality measurements. Avoid replacing the proven Discord runtime
while evaluating a second channel. Extract its response orchestration behind
a channel-neutral interface only after the baseline is protected by tests.

| Requirement | Proposed owner | Evidence / remaining work |
| --- | --- | --- |
| Website conversation and transcript | Chatwoot | Documented widget and AgentBot workflow; live browser test pending |
| Human handover | Chatwoot + EAT adapter | Documented pending-to-open transition; ownership and failure handling need live verification |
| Supported answers and citations | EAT | Existing retrieval benchmark; no model or answer engine replaced |
| Human/bot collision prevention | Adapter | Offline pause policy tested; distributed race conditions unresolved |
| Answer-quality reports | EAT | Chatwoot operational metrics do not establish factual answer quality |
| Discord support | Existing EAT | No native Discord integration assumed; future bridge requires separate testing |
| Multi-product deployment | EAT profiles + separate scopes | Map installation/account/inbox to a product, never trust customer-supplied product IDs |
| Linux/Mac/Windows packaging | Separate packaging milestone | Chatwoot is Linux-oriented; do not promise native installs on all three OSes |
| Remote portal security | EAT | Existing login recovery retained; external security acceptance still required |

## Architecture and ownership

Website widget -> Chatwoot -> authenticated webhook ingress -> durable event
queue -> EAT channel adapter -> existing retrieval and answer policy.
The adapter sends replies back through Chatwoot. A separate worker serializes
each conversation. No network ingress, worker, database queue or API client is
implemented by this experiment.

Use an installation identifier plus account, inbox and conversation IDs as the
conversation key. Use the message ID within that scope for event deduplication;
delivery IDs alone may differ across retries. Never equate a widget display
name with an authenticated customer or a portal administrator. Keep EAT and
Chatwoot administrator identities separate until an explicit SSO design exists.

## Handover contract

1. Authenticate the raw request before parsing. Validate the configured account
   and inbox, size limits, event type and schema. Only incoming public customer
   messages are answer candidates; ignore bot echoes, private notes and edits.
2. Persist accepted events before acknowledging them. Read current conversation
   status and assignment from Chatwoot rather than trusting delayed event data.
3. Generate an answer only when the bot owns a pending conversation. Recheck
   ownership immediately before sending. An agent taking over must cancel queued
   generation; a simple pre-send check alone cannot eliminate the final race.
4. When the customer requests a human, evidence is inadequate, or the model
   fails, durably pause the bot first. Write a private handover note containing
   the request, troubleshooting already tried, cited guide IDs, uncertainty and
   reason. Existing Chatwoot transcript stays in the same conversation; do not
   copy passwords, API keys or unnecessary personal details into the note.
5. Assign a configured support team/agent and explicitly set status to `open`.
   Treat assignment and status writes as separate operations. Verify both. If
   either fails, remain paused, retry safely and alert the operator; do not tell
   the customer an agent is assigned until it is confirmed.
6. Human, resolved, snoozed and unknown states suppress automatic replies.
   A later pending event does not automatically resume EAT. An authorized agent
   must explicitly resume after ownership and pending status are confirmed.

The API uses POST `/api/v1/accounts/{account_id}/conversations/{conversation_id}/toggle_status`.
Always specify the target status; an implicit toggle is unsafe on retries.
Verify message and assignment endpoints, permission scope and response schemas
against the pinned release before implementing the API client.

## What the offline tests establish

`experiments/chatwoot/policy.py` tests proposed decisions using normalized internal
events, not recorded vendor payloads. Tests cover cross-scope rejection, duplicate
messages, bot/private-message filtering, sticky pause, explicit resume, stale
status handling and documented account-webhook HMAC verification.

This in-memory experiment deliberately has no durable delivery guarantees. Its
seen-message set marks decisions, not successful remote actions. It must not be
used as a production event processor: restart loses state and a failed send
needs an outbox/reconciliation strategy. It does not prove API idempotency,
retry behavior, concurrent ownership safety, transcript delivery or real webhook
compatibility. Out-of-order customer messages also need sequencing/context
reconstruction before generation.

Account-webhook documentation describes HMAC-SHA256 over timestamp + dot + raw
body, with signature and timestamp headers. Do not assume AgentBot callbacks
in a selected release carry the same signatures. Capture synthetic staging
callbacks and verify this first. Never expose an unsigned callback publicly;
use a verified supported mechanism or an authenticated private gateway.

## Live staging gate

This workspace has no Docker executable. No Chatwoot instance was launched and
no resource measurements were taken. Do not co-locate this trial with the current
2-vCPU production EAT/Ollama server. Chatwoot recommends at least four CPU cores;
this is guidance, not a measurement of our workload.

Use a separate disposable Linux/container host, synthetic users and a private
test website. Pin a release and image digests after reviewing its license,
security advisories and ARM64 image availability. Use the release's official
Compose configuration and required database/cache versions. Generate secrets
outside Git; restrict ingress and disable unnecessary external integrations.
Do not use floating `latest` tags or production account exports.

| Acceptance test | Required evidence | Current status |
| --- | --- | --- |
| Widget question -> EAT answer | Browser transcript, citations, latency, exact revisions | Pending |
| Human request and inadequate evidence | One conversation, private context note, confirmed owner | Pending |
| Agent takes over during generation | No subsequent bot reply; controlled race test | Pending |
| Explicit bot resume | Authorized action, audit trail, no replayed old answers | Pending |
| Duplicate delivery, timeout and restart | Durable reconciliation; no lost handover or duplicate reply | Pending |
| Delayed/out-of-order webhooks | Fresh state and ordered conversation context | Pending |
| Two products and two customers | No cross-inbox knowledge/transcript/identity leakage | Pending |
| Authentication failures | Reject forged/expired callbacks; API-token rotation verified | Pending |
| Resource consumption | Idle and concurrent load CPU/RAM, queue depth, p95 latency | Pending |
| Community Edition coverage | Widget, assignment, notes, permissions and reports verified without paid features | Pending |
| Recovery and removal | Restore disposable backup; remove staging without touching EAT | Pending |

Choose acceptance limits for concurrency, latency and retention before running
the load trial. Record costs and maintenance burden alongside feature coverage.
If Chatwoot meets this gate, adopt it as an optional support-channel component.
Do not make every lightweight EAT installation depend on the full Chatwoot stack.

## Reproduce the offline checks

From the repository root with Python 3.12, run `bash scripts/validate.sh`.
This includes these policy tests and the existing baseline checks. It neither
starts Chatwoot nor contacts production. No additional dependencies were added.

## Official references reviewed

- [AgentBot workflow](https://app.chatwoot.com/hc/user-guide/articles/1677497472-how-to-use-agent-bots)
- [Webhook events and signing](https://app.chatwoot.com/hc/user-guide/articles/1677693021-how-to-use-webhooks)
- [Explicit conversation status](https://developers.chatwoot.com/api-reference/conversations/toggle-status)
- [Self-hosting requirements](https://developers.chatwoot.com/self-hosted/deployment/requirements)

These are living documents. Verify behavior against the exact staged release;
documentation review is not release-specific integration evidence.
