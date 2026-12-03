# Implementation and requirement coverage

| Requirement | Implementation | Verification |
|---|---|---|
| Retrieval and source relevance | `app/knowledge.py`: product normalization, explicit interface preference, feature/topic evidence, current-guide preference and complete MEmu evidence sections | Original 60 questions; 14 original regressions; additional held-out behavior checks |
| Confidence and unsupported detection | Evidence coverage excludes generic ESB vocabulary. Distinguishing platform/topic terms must be documented. Related MEmu symptoms remain related, not exact fixes | Confidence acceptance measured separately from rank; unsupported paraphrases and generic-overlap tests |
| Conversation handling | `app/bot_v3.py`, `app/reliability.py`: member/channel history, requester-owned explicit case links, topic changes, resolution recognition, bounded buffers | Multi-member isolation, persistent linked replies, topic change, resolution and negation tests |
| Response reliability | Direct/proactive durable claims, one model slot, queue cap and timeout, deterministic related/unsupported replies, model fallback, numeric publication checks and exact MEmu port extract | Mocked model timeout, duplicate claims/recovery, queue release, fallback and complete-port-command checks |
| Three roles | `portal/web.py` route guards and least-privilege navigation | GET and POST permission matrix; privilege-escalation attempts |
| Authentication and sessions | `portal/store.py`: scrypt, hashed server-side sessions, idle/absolute expiry, revocation, CSRF, throttling | Login, CSRF, expiry, logout, password changes, role changes, disabling and last-Super-Admin guard |
| Audit | Auth events, account actions, source/draft/revision/publication/archive actions, case changes and exports | Auth/action assertions and attached-transaction paths |
| Usage reporting | Dashboard with 30-day outcome/daily totals, latency and case-state totals; bounded activity list; 90-day aggregate CSV export | Dashboard, telemetry writes/failure isolation and authenticated export tests |
| Bot monitoring | Connected-only heartbeat, lifecycle events, outcomes and direct-response latency | Real portal HTTP health; telemetry and adapter tests; deployment readiness checks |
| Support cases | Existing `dedupe.db` tables, filters/detail, bounded conversation view, editable state and resolution | Fixture case updates, persistent bot case/event writes and resolution tests |
| Knowledge management | Search, edit-as-draft, content review, optimistic locking, publication, FTS synchronization, revision history, restore-as-draft and archive | End-to-end publish/retrieve, stale edits, stale publication, archive/restore and metadata preservation tests |
| URL ingestion | Bounded HTTPS fetch, public DNS pinning, TLS validation, host/path allowlist, no redirects, plain-text extraction | Controlled response fixtures, allowlist/traversal checks, private-address rejection; live external site fetch remains untested |
| Document uploads | TXT/MD/HTML/PDF/DOCX extraction in a resource-limited subprocess | Positive text/HTML/PDF/DOCX, invalid input, empty documents, expanded ZIP and size limits |
| SQLite integration | Shared production data paths; additive portal database and knowledge revisions; preserved guide metadata and existing support schema | Snapshot hashes, table/FTS integrity and data-preserving operations tests |
| Backup and deployment | `scripts/manage.py`, shell entry points: isolated release/venv, drift checks, online backup, hidden initial password entry, graceful handover, fresh readiness gate | Disposable activation success/failure tests; online WAL backup test; original-process handover rehearsal |
| Verification and rollback | Real HTTP health + connected heartbeat + DB integrity; prior release or untouched legacy runtime restart | Actual loopback WSGI test; real disposable legacy process stop/restart; activation failure restoration; preserved database hashes |

## Architecture

The Discord bot and portal share SQLite files, not in-memory state. The bot reads the current guide corpus for each retrieval, so a committed publication is available to the next request without restarting the bot. The portal reads existing cases directly. A separate small portal database holds administration state and telemetry. No Redis, vector database, container platform, external AI API or paid service is introduced.

Flask and Waitress provide the web layer; the existing asyncio/discord.py/Ollama flow remains. The bot can continue answering if telemetry writes fail. A single user systemd service supervises the bot and portal together; an unexpected child exit restarts the pair. Ollama stays independently managed as it is today.

The configured model expressions and endpoint defaults are tested against the supplied bot source using AST comparison. The runtime is not benchmarked by pretending another model answered it. Local answer-path tests use controlled substitutes; actual model quality and latency on the 2-vCPU ARM VM require the approved live acceptance run.

## Data preservation

The supplied guide snapshot is unchanged and checked by SHA-256. Unit tests always use disposable copies of the dedicated fixture database. Deployment never imports the snapshot into production, never overwrites the original code/venv and never changes `.env` contents. Backups use the SQLite backup API. Runtime rollback keeps all current production records. Knowledge edits intentionally change only published content fields, while previous content and ancillary guide metadata are retained in revisions.

The archive lacks live `dedupe.db`, real runtime credentials and the actual configured model value. Existing case behavior is therefore exercised using schema-compatible fixtures. No claim is made that historic production metrics can be reconstructed: new telemetry starts at deployment, while pre-existing cases remain visible immediately.
