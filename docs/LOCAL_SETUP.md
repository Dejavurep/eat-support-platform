# Isolated local setup

First run `bash scripts/validate.sh` on Linux/Python 3.12. This exercises the portal without manual account setup.

For an interactive local portal after validation, run these commands from the repository root:

```bash
mkdir -p data
# Copy only if the local database does not already exist:
test -e data/knowledge.db || cp tests/fixtures/knowledge.db data/knowledge.db
.venv-review/bin/python -m portal.cli create-superadmin developer
EAT_COOKIE_SECURE=0 EAT_PORTAL_PORT=8080 .venv-review/bin/python -m portal.serve
```

The CLI prompts privately for a password. Open http://127.0.0.1:8080/login. Cookie Secure is disabled only for this local HTTP test command. Do not expose this service publicly or use production credentials. The server binds loopback.

The portal does not automatically load .env; pass configuration through environment variables. The bot does load .env, but do not launch it with production tokens. Keep Discord integration testing separate with a dedicated test bot/server.

Never run deploy/rollback scripts merely to set up development. Production procedures require explicit approval and review.
