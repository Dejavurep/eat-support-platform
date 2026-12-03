# Imported baseline provenance

Captured active release: 20261112T190348Z. Capture date: 2026-12-03.

Source archive SHA-256: 791734a2341f700fec7aed19ad6ce152b68c07f47ef3a9550b77b39fc393bda9

Test-input archive SHA-256: e5f811a4915c1bce706e30173752f8bad05a12d056a1cc021ea71914618f777a

Fixture SHA-256: 5a015887966259e4bde5971db0357aafef3b5861db83f907f814030657bf43ee

All 80 exported source hashes and both supplemental input hashes were verified. The repository uses active_release as its source. project_root contains different bot/retrieval code and historical backups and is deliberately not merged. docs/baseline preserves the original comparison sources required by existing checks.

The fixture contains 102 guides (53 new-ui, 49 original), all source URLs hosted at www.emulatorautomation.com; SQLite integrity check passed. No account/conversation tables were present. Basic credential-pattern checks found no likely credentials. This is not an exhaustive data-loss or security audit.

Local validation: 56 tests passed with one audioop deprecation warning; supported retrieval top-1/top-3 56/56, unsupported rejected 4/4, regressions 14/14; bundled static checks passed; real Waitress loopback login and eight authenticated pages passed. No production services, Discord or Ollama were contacted.

Remaining gaps: independent held-out answer evaluation, dependency-advisory scan, penetration testing, Cloudflare/proxy and cookie policy, ARM64 rerun of this exact imported baseline, macOS/Windows support, dedicated login-patch regression coverage, and deployment-script review for an already-upgraded installation.

Historical REVIEW/OPERATIONS/SECURITY/IMPLEMENTATION documents describe earlier release conditions. They are retained as provenance and are not fresh certification of the current deployment. In particular, supervise.py currently forces EAT_COOKIE_SECURE=0 and must be reviewed before any deployment change.
