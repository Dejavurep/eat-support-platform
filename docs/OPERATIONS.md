# Operations and production handover

## Review boundary

No VM connection, file modification, production process restart or model call was performed during development. All application tests used supplied snapshots or disposable fixtures. Production activation remains subject to Mustafa's explicit approval.

## After approval: consolidated deployment

Transfer and extract `EAT-Support-Agent-Phase1.tar.gz` into a separate directory on the VM, outside `~/eat-discord-agent`. From the extracted `eat-phase1` directory, run:

```bash
./scripts/deploy.sh --approved --project "$HOME/eat-discord-agent"
```

The script checks production prerequisites and source hashes, prepares an isolated release and Python environment, installs constrained dependencies, runs tests and the benchmark, tests the real portal HTTP server, creates integrity-checked backups, and prompts twice for the initial `mustafa` Super Admin password. Password entry is hidden. It then stops the existing bot gracefully, starts the integrated bot and portal through a user systemd service, and checks the portal, a fresh connected-bot heartbeat and SQLite integrity. If activation fails, it automatically restores the previous runtime. Download, test and password failures before handover leave the running bot alone.

The command is deliberately approval gated. Passing a flag is an operator action after explicit review approval; this package has not used that flag against the VM.

### Prerequisites checked before handover

- Ubuntu, Python 3.12, venv, systemd user services, an existing project `.venv`, `.env` and production knowledge database.
- Package-index access during installation. No paid infrastructure is created. Existing Ollama remains a separate, untouched service.
- Current `app/bot_v3.py` and `app/knowledge.py` match the supplied source hashes. If production code has changed since the archives, deployment refuses until those changes are reviewed.
- Persistent user services: `loginctl show-user ubuntu -p Linger` must show `yes`. If the installer reports this prerequisite, run `sudo loginctl enable-linger ubuntu` once, then repeat the same deployment command. This is needed for the service to survive logout and boot.
- Databases use rollback-journal mode (`delete`, `truncate` or `persist`). The installer refuses WAL/memory/off modes rather than changing a live database configuration. This allows attached-database writes and audit records to commit atomically. The supplied snapshot uses `delete` mode.
- Port 8080 must be free. The portal binds only `127.0.0.1`; no OCI ingress rule is needed.
- The legacy bot must be the supplied manually launched process. The installer refuses an independently managed legacy service rather than fighting its supervisor. Multiple bot processes also stop handover.

### What changes on the VM

The installer creates `~/eat-discord-agent/.phase1/releases/<UTC timestamp>/`, its isolated `.venv`, a protected backup directory and `~/.config/systemd/user/eat-phase1.service`. The release uses symlinks to the existing `.env` and `data` directory. It does not overwrite the original `app` files or original `.venv` and does not copy the bundled database over production.

The portal adds `data/portal.db` for users, sessions, audit, drafts, request activity and heartbeat. Knowledge publishing adds `guide_revisions` to the existing knowledge database. Existing guide metadata is preserved on edit and retained in archived revisions. Existing support tables in `dedupe.db` retain their schema and records.

The original `.env`, `OLLAMA_MODEL`, `OLLAMA_BASE_URL`, Discord token, monitored channels and Ollama service remain unchanged. The supervisor reads the original environment and sets only shared database paths and local portal cookie policy. No model is installed, removed or switched.

### Access from the Mac

Use the same SSH key that currently accesses the VM:

```bash
ssh -i /path/to/your-existing-key -N -L 8080:127.0.0.1:8080 ubuntu@141.148.181.176
```

Then open `http://127.0.0.1:8080` on the Mac and sign in as `mustafa` with the password entered during installation. Keep the tunnel open. The local HTTP hop uses an HttpOnly, SameSite=Strict cookie; SSH encrypts transit. Do not expose port 8080 publicly. A future HTTPS reverse proxy must set `EAT_COOKIE_SECURE=1` and retain proxy/header trust restrictions; public hosting is outside this deployment procedure.

## Verification and production acceptance

```bash
./scripts/verify.sh --project "$HOME/eat-discord-agent"
```

This checks actual HTTP health, bot readiness heartbeat and quick integrity checks. Inspect service status and logs with `systemctl --user status eat-phase1` and `journalctl --user -u eat-phase1 -n 100`. A connected heartbeat proves the Discord client became ready, not answer correctness or an Ollama success. Activity reporting distinguishes sent, unsupported, resolved, failed and model fallback events. Proactive response duration is not recorded; direct response latency is end-to-end and includes queue wait.

After approval and activation, perform the short acceptance checklist in REVIEW.md. These live checks cannot be replaced by local mocks. If any fails, use runtime rollback.

## Backup

Deployment uses SQLite's online backup API for every `data/*.db`, verifies every backup and records SHA-256 hashes. It also copies original source directories and `.env` into a directory restricted to the owner; secret files and database snapshots use mode 0600. No raw SQLite file copying is used while a database may be live, so committed WAL content is included in standalone backups.

For an additional manual backup after approval:

```bash
./scripts/backup.sh --approved --project "$HOME/eat-discord-agent" --out "$HOME/eat-backup-$(date +%Y%m%d-%H%M%S)"
```

Each database snapshot is consistent independently. Multi-database backup is not one global point-in-time snapshot; runtime rollback does not depend on restoring these snapshots. Keep backups private and copy them off the VM through the existing secure channel. This package does not schedule recurring backup deletion or consume external storage services.

## Runtime rollback

```bash
./scripts/rollback.sh --approved --project "$HOME/eat-discord-agent"
```

The script stops the integrated service and restores the previous Phase 1 release, or restarts the original bot through its untouched original `.venv` when rolling back the first activation. It preserves current production databases, new support messages and knowledge publications. Rolling back the first activation returns to the original manually launched process behavior, including its original reboot limitations. The backup location is printed.

This is a **code/runtime rollback**, not a destructive database rewind. If a published guide needs undoing, restore a revision as a draft and publish it through the portal. Full database recovery from backup requires stopping all writers, saving current files including sidecars, restoring verified snapshots together and explicitly accepting loss of newer records; it is intentionally not hidden inside automatic rollback.

## Account recovery and maintenance

From the active release, use its isolated Python environment for a local password reset:

```bash
.venv/bin/python -m portal.cli reset-password mustafa --data "$HOME/eat-discord-agent/data"
```

The command prompts for a password, reactivates the account, revokes its sessions and audits the recovery. The Super Admin can add, disable and change roles through the UI, with a guard against removing the last active Super Admin. A fresh production portal has no default password.

Activity, case, audit and revision records are retained. List pages are bounded; databases need normal disk monitoring. Backup/log retention and any eventual removal policy need an operator decision. systemd logs use the host's existing journal policy. No automatic deletion of production support data is introduced.
