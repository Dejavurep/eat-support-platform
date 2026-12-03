# Security model

## Permissions

Permissions are enforced on the server for every route and mutation. Hiding a navigation link is not an authorization control.

| Capability | User | Admin | Super Admin |
|---|---:|---:|---:|
| Aggregate usage, guide count, case-status totals and heartbeat | Yes | Yes | Yes |
| Own password change and logout | Yes | Yes | Yes |
| Bot activity details and usage export | No | Yes | Yes |
| Case content and status/resolution updates | No | Yes | Yes |
| Search published knowledge, create/edit/import drafts | No | Yes | Yes |
| Publish reviewed knowledge and restore revisions to drafts | No | Yes | Yes |
| Archive published knowledge | No | No | Yes |
| Create users, change roles, disable accounts, reset passwords | No | No | Yes |
| Read audit log | No | No | Yes |
| Restart the bot, change Ollama model or run shell commands from the portal | No | No | No |

All staff with Admin permission can inspect all support cases, including DM cases. Give that role only to trusted support administrators. Ordinary User accounts get aggregate reporting, not other members' transcripts. There is no public self-registration or default password. Usernames are normalized and constrained; passwords must have 14–256 characters and use scrypt hashing with an individual salt.

## Authentication and sessions

Session identifiers are 256-bit random tokens. Only their SHA-256 hashes are stored server-side. Sessions expire after 30 minutes idle or 8 hours absolute. Logout, password changes, resets, account disabling and role changes revoke sessions. A transaction protects the last active Super Admin from removal. CLI recovery is local to the VM and audited.

The cookie is HttpOnly and SameSite=Strict. Secure cookies are the default for standalone operation; deployment disables Secure only on the loopback HTTP server reached through an encrypted SSH tunnel. Every POST, including login, requires a CSRF token; login uses a short-lived random cookie token and authenticated actions use a session-specific token. Successful login creates a fresh session. Login failures are limited by both username and direct connection IP over a 15-minute window. Untrusted forwarding headers are not used to choose client identity.

All SQL values use bound parameters. Jinja escapes rendered text, including uploaded HTML content and case messages. Uploaded HTML is converted to plain text and never served as executable content. CSP forbids JavaScript, external content, frames and object embedding; responses use no-store caching, no-referrer, frame denial and MIME-sniffing protection. HSTS is emitted when secure-cookie mode is enabled.

## Knowledge ingestion and publishing

The default URL allowlist contains only `emulatorautomation.com` and `www.emulatorautomation.com`, over HTTPS on port 443 under `/Documentation/`. Credentials, other hosts, non-HTTPS schemes, suspicious path traversal and control characters are rejected. Redirects are refused. Every resolved destination address must be public; the connection uses the exact checked address with TLS hostname verification, preventing a second DNS resolution from redirecting the connection to an internal target. The response must be HTML and is bounded to 2 MiB with a connection timeout.

Uploads support TXT, Markdown, HTML, text-bearing PDF and DOCX. One request chooses one source type. Originals are not persisted or exposed for download; extracted text is stored in a reviewable draft. File names are never used as filesystem paths. Uploads are limited to 2 MiB and 500,000 extracted characters. Parsing runs in a disposable subprocess with CPU, address-space and time limits; DOCX expansion and PDF page bounds add checks against compressed payloads. Scanned PDFs without extractable text require conversion by the operator; this release does not add OCR.

A draft must be saved before publishing. Publishing updates the existing guide by source URL or adds a new guide, records the previous version, rebuilds the FTS index and audits the mutation. Source fingerprints prevent a stale draft from overwriting a newly published edit. Draft edits also use optimistic concurrency checks. Archived records retain content and metadata in revisions and can be restored through review. New guide IDs avoid reusing archived IDs. Imported uploads have internal source identities and are not labeled official documentation by the bot.

Knowledge mutation, case updates and their audit records use attached SQLite transactions. Rollback-journal mode is required for multi-database crash atomicity; both the portal and deployment check this rather than silently changing a live database to another mode. Administrators can create trusted content; source review remains essential because uploaded or remotely retrieved instructions can be misleading.

## Bot reliability and privacy

Conversation buffers are scoped by channel and member. Persistent context is loaded for explicitly linked cases belonging to that requester in that channel. Proactive generation uses the questioner's messages, and unrelated members' questions are not appended to that case. Only the opener's resolution message can automatically resolve a public case. Negated phrases such as 'not fixed' do not resolve it.

Durable claims cover direct and proactive responses. A bounded queue serializes local model requests; overload and timeouts do not create parallel model calls. Model errors, truncation, empty answers and unsupported numeric values use a documentation extract instead. Related evidence receives diagnostic language, not a claimed confirmed fix. MEmu port instructions are returned from documented values, including the verification command. Discord mentions are globally suppressed. Obvious credential fields and Discord token patterns are redacted from persisted messages. This is not a comprehensive DLP engine; avoid sending secrets to the bot.

Heartbeat and metrics do not store raw prompts. Case transcripts remain in the existing support database and are visible only to authorized administrators. Production backups contain sensitive data and `.env`; the installer restricts their access. Deployment also restricts the data directory, database files and `.env` to their owner without changing their content.

## Validation limits

Automated tests cover route permissions, CSRF, session expiry/revocation, throttling, password changes, account guards, XSS escaping, SQL-bound filters, URL validation, DNS/private-address rejection, response limits, document extraction, publishing and conflicts, data preservation and rollback behavior. Static checks cover syntax, dynamic execution patterns, shell execution, embedded token patterns and baseline integrity.

These are scoped checks, not a penetration-test certificate. No live vulnerability-advisory database was queried, and no CVE-clean dependency claim is made. Password/session protection does not replace MFA or a central identity provider. SQLite audit entries are application append-only, not tamper-proof against an operator with filesystem access. Model output checks reduce common failures but cannot prove every natural-language statement is grounded; the live acceptance checklist remains required.
