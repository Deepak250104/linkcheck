# SECURITY.md - linkcheck

Security rules for a public, stateless web service: one page, `POST /api/check`, `GET /healthz`. No accounts, no database, no tenancy, no LLM. The server fetches addresses that strangers type, so request forgery is the main threat. Every agent and every human follows this file. `/prod-test` checks against it.

| Field | Value |
|---|---|
| Target | Spec's request-forgery rules (OWASP SSRF Prevention Cheat Sheet) plus the S1-S9 checklist below. ASVS level: not chosen (see open questions) |
| Security contact | GitHub Issues link of the `linkcheck` repo (no personal email is published) |
| Last reviewed | 2026-11-17 |

Status key: **done-by-design** (the architecture removes the risk), **to-do** (module or day it lands, from the plan's schedule), **n/a** (reason).

## 1. Checklist
### Authentication and authorization
| Item | Status | Note |
|---|---|---|
| Hosted auth provider only (S6) | n/a | No accounts, no login. One public route. |
| `getUser()` not `getSession()` | n/a | No Supabase, no sessions. |
| Every action starts with `requireUser()` | n/a | No users. Public endpoints are guarded by the limits in section 3 instead. |
| Identity from verified session, mass-assignment (S5) | n/a | No identity. The body is `{link, follow}` only; `schemas.py` models it (to-do, Sat Nov 22). |
| Middleware is not an authorization layer | n/a | No authorization. |

### Tenancy and RLS
| Item | Status | Note |
|---|---|---|
| `org_id` on every table, RLS in the same migration (S7), `security definer` helpers, `security_invoker` views, private buckets, isolation tests | n/a | No database, no tenancy, no RLS. Nothing is stored. |

### Secrets and keys
| Item | Status | Note |
|---|---|---|
| Service-role key only in server code | n/a | No Supabase. |
| API keys in server env vars only (S4) | done-by-design | Only secret is `URLHAUS_AUTH_KEY`, read once in `app/config.py` (to-do, Sat Nov 22; urlhaus lookup Fri Nov 21). See section 4. |
| `.env*` gitignored, `.env.example` names only | to-do | `.gitignore` already covers `.env` and `.env.*` (kickoff, 2026-11-17). `.env.example` with names only lands Tue Nov 18. |
| gitleaks in pre-commit and CI, and once over history (S4) | to-do | gitleaks before the first push (command in section 4). After that, GitHub secret scanning and push protection in the repo settings. No gitleaks step in pre-commit or CI for v1 (ARCHITECTURE ADR-015). |
| Leaked key rotated first, then purged | done-by-design | Runbook in section 6. |

### Input, output and data
| Item | Status | Note |
|---|---|---|
| Strict boundary validation | to-do | `parse_link` and Pydantic models; 2,048-character cap, `http`/`https` only, 422 otherwise (parse Tue Nov 18, schemas Sat Nov 22). Use `extra="forbid"` on the request model. |
| Parameterized queries, allowlisted sort columns (S1) | n/a | No database. |
| Multi-step writes in one transaction | n/a | Nothing is written. |
| Explicit schemas, constraints | n/a | No database. |
| Clients get a generic message plus a request id | to-do | 200 body carries `request_id`. Blocked-address text is one fixed sentence and says nothing about what was found (trace, Thu Nov 20). Network failures never become 500. |
| Structured logs, no secrets or unnecessary PII | to-do | `app/logs.py` (Sat Nov 22). Log line: host, verdict, signals fired, duration, `request_id`. Never the full link, path or query. uvicorn access log off (`--no-access-log`). |
| `audit_log` table | n/a | No admin actions, no database. The structured log line is the record. |

### Web and API hardening
| Item | Status | Note |
|---|---|---|
| Security headers | to-do | Table in section 3 (main.py, Sat Nov 22), including HSTS. |
| CORS allowlist | done-by-design | Page and API share one origin, served by FastAPI. No CORS middleware is added. |
| Rate-limit auth, uploads, AI endpoints (S2) | to-do | No auth, uploads or AI. The one public route is limited: 10 a minute per client, 60 a minute for the service, 10 running at once (`ratelimit.py`, Sat Nov 22). |
| `Origin` check on cookie-based mutations | n/a | No cookies. |
| Paid features checked on the server (S8) | n/a | No billing. |
| Webhooks | n/a | None. |
| Uploads | n/a | None. |
| SSRF: block private and link-local ranges | to-do | The core of the project: `trace.py`, Thu Nov 20. Public-address check, pinned connection, per-hop repeat. Threat model in section 2. A host allowlist is not possible (visitors choose the host); the public-address check replaces it. |

### AI / LLM features
| Item | Status | Note |
|---|---|---|
| Prompt injection, LLM output validation, prompt secrets, budget alert (S9), fast decision models | n/a | No LLM at run time. No model provider, so no budget alert to record. |
| Check numeric and factual claims against the data | done-by-design | Verdicts come from a fixed rule over signals (`verdict.py`). Each signal carries its own sentence. |

### Dependencies
| Item | Status | Note |
|---|---|---|
| Lockfile committed, audit in CI, Renovate or Dependabot | to-do | Versions pinned with `==` in `requirements.txt` and `requirements-dev.txt`. `npm` n/a. CI runs ruff and pytest. GitHub Dependabot alerts are turned on in the repo settings; no `pip-audit` in v1 (ARCHITECTURE ADR-015). |
| Vet each package (S3) | done-by-design | Done in the plan on 2026-11-16 (publisher, downloads, first and last release, licence). Seven packages: fastapi, uvicorn, httpx, idna, structlog; dev: pytest, ruff. Rejected packages are in `docs/TESTING.md` section 9. |
| Data files verified | to-do | `scripts/fetch_data.py` checks each download against a SHA-256 written in the script and stops the build on a mismatch (Tue Nov 18). |

## 2. Threat model
| Threat | Mitigation | Proving test |
|---|---|---|
| request forgery to internal addresses | Resolve the host in `trace.py`; every answer must satisfy `ipaddress.ip_address(a).is_global`; one private answer rejects the host. Same fixed error text for all blocked addresses. | `tests/test_trace*.py` address guard: `127.0.0.1`, `10.0.0.5`, `169.254.169.254`, `::1`, `::ffff:127.0.0.1`, `2130706433`; mixed public and private answer rejected |
| DNS rebinding between check and connect | Connect to the validated address (`https://<address>/path`) with `Host: <name>` and httpx `sni_hostname` extension. No second DNS lookup. | Chain-logic test that the `Host` header carries the name while the request goes to the address; live pinning test (`network`, by hand): right `sni_hostname` verifies, wrong one fails |
| redirect public to private | `follow_redirects` stays off. Each `Location` is joined, parsed with `parse_link`, resolved and checked again. Ports 80 and 443 only, checked before resolving. | Chain-logic tests (httpx `MockTransport`, fake resolver): public host redirecting to private stops; port 8080 refused; relative `Location` followed |
| decimal/hex IP hosts (2130706433, 0x7f.1) | `parse_link` treats an all-digit host or a host of `0x` parts as an address (`is_ip_literal`), so the tracer applies the address guard. | parse tests: `2130706433`, `0x7f.1`, `127.0.0.1`, `[::1]` flagged; address guard test rejects `2130706433` |
| IPv4-mapped IPv6 | Unwrap an IPv4-mapped address before the `is_global` test. IPv4 only when fetching in v1. | Address guard test: `::ffff:127.0.0.1` rejected |
| abuse as an open proxy or scanner | Headers, plus at most 64 KiB of the final page as text (ADR-024): only facts parsed from it (title, password field, form hosts, refresh target, ClickFix wording) leave the service, never the body. Never render, run or save a body. Ports 80/443 only. Limits: 10 a minute per client, 60 a minute for the service, 10 running at once. | API test: `429` with `Retry-After` on the eleventh check in a minute; real-socket test: no more than 64 KiB of a 50 MB body is read, and none of a redirect's body. Service-wide and concurrency cap tests: one per cap, written with `ratelimit.py` (Sat Nov 22). Several addresses can still use up the service cap for a minute: accepted in v1 (ARCHITECTURE ADR-011) |
| tracer response data exposed to the visitor (ARCHITECTURE ADR-016) | The response now exposes the status code and the elapsed time of each fetched hop, and nothing else from the fetched site: no response header and no body. A blocked or unfetched hop has null `status` and `elapsed_ms`. `trace.py` stays under `reviewer-critical`. Logging rules are unchanged: the full link is never logged. | API test: a blocked hop has null `status` and `elapsed_ms`; no response key holds a header or body of the fetched site |
| wider request-forgery address forms (ARCHITECTURE ADR-018) | Same guard as the first row. About 30 address forms are tested, and a resolver that answers public first and private second must not change where the connection goes. | `tests/test_trace.py` matrix: octal, hex, short forms such as `127.1`, `0.0.0.0`, `100.64.0.0/10`, link-local, multicast, broadcast, IPv4-mapped, NAT64 `64:ff9b::`; resolver-switch test |
| XSS from hop URLs on the page | Page text set with `textContent`, never `innerHTML`. Every link and host on the card is plain text. CSP `default-src 'self'`. | Automated page check: a hop address containing `<script>` shows as text; one manual phone check |
| tokens leaking through logged links | `POST` with the link in the body (not in the path, so not in Render's request log). uvicorn access log off. Log line holds host only. | API test: log line holds the host and no path or query |
| URLhaus key leak | `URLHAUS_AUTH_KEY` in env only; `.env` gitignored; never logged; gitleaks before first push; GitHub push protection after. | urlhaus test: the key never appears in a log line; gitleaks run before first push (manual) |
| resource exhaustion (slow hosts, huge bodies, loops) | 10 s for the whole chain, 3 s connect, 3 s read, 3 s per lookup. Stream open, headers only (body cap zero bytes), except the final page: 64 KiB within 2 s, uncompressed only, and at most 256 KiB off the socket including chunk framing (owner decision 2026-11-29). 8 hops. Redirect to a link already seen ends the chain. 2,048-character input cap. The rate limiter's own table is bounded at 60 clients per window (ARCHITECTURE ADR-011). | Real-socket tests: a hanging hop ends at the time limit; at most 64 KiB of a 50 MB body read. Chain-logic tests: loop stops; ninth hop stops. parse test: 2,049 characters rejected |
| client-IP spoofing via X-Forwarded-For | Client address is `CF-Connecting-IP` on Render, socket address locally. The first `X-Forwarded-For` entry is not trusted. Header name to be confirmed on deploy day. | API test of the limiter keyed on the chosen header (to be written Sat Nov 22); confirmation on the live service is manual (unverified) |
| false assurance | The word "safe" never appears. Verdicts are `likely_scam`, `be_careful`, `no_warning_signs`. `not_checked` is never empty and always holds the script line. | API test: "safe" absent from every response; `not_checked` never empty |
| visiting one-time links | Tick box "Follow the link to see where it goes", ticked by default, with the warning line: do not paste sign-in, password-reset or unsubscribe links. Name-only mode when unticked. | Manual page review (the warning text is static copy); name-only path tested in service tests (to-do) |

## 3. Guards on the public route
| Guard | Value |
|---|---|
| Input length | 2,048 characters |
| Per client | 10 checks a minute |
| Whole service | 60 checks a minute, and 10 running at once |
| Client address | `CF-Connecting-IP` header on Render, socket address locally. Community tests show the first `X-Forwarded-For` entry can be forged there. Render's docs do not name a header, so confirm on deploy day (unverified). |
| Access log | uvicorn's is off (`--no-access-log`). The structured log line replaces it. |

Response headers:

| Header | Value |
|---|---|
| `Content-Security-Policy` | `default-src 'self'` |
| `X-Content-Type-Options` | `nosniff` |
| `Referrer-Policy` | `no-referrer` |
| `Strict-Transport-Security` | `max-age=31536000` (added at the architecture gate, ARCHITECTURE ADR-015) |

Link-only checks (ARCHITECTURE ADR-019):
- The inner link found by `nested_link` (FR-30) is never fetched on its own, and only its host is logged, never its path or query. The tracer follows real redirects only.
- `download` (FR-29) reads headers only; the body is never downloaded.
- `risky_action` (FR-27) sends no request to the provider.
- The page read (FR-31, ADR-024, check 16): only the final hop, only status 200 with `text/html` and no content encoding (every hop asks for `identity`; a compressed answer is not read, so nothing is ever decompressed); at most 64 KiB of raw bytes within min(2 s, the time left in the 10 s chain); parsed as text with the standard library `html.parser`, never rendered, run or saved; the title and body are never logged (logs carry the byte count and booleans). `PAGE_READ=0` turns it off. Every request-forgery guard is unchanged.
- `security_dns` (check 15, FR-35, ADR-023) sends only the host name to Cloudflare's security resolver, at the fixed URL `https://security.cloudflare-dns.com/dns-query`, with a 2 s limit, no cookies and `trust_env=False`; never the path or query. The URL is a constant, never taken from the request. Logged: host and outcome only.
- FR-31 (static page read) changes FR-16 only in iteration 2, under its own ADR and `reviewer-critical`. In version one FR-16 stays as written.

The service cap also protects URLhaus (fair use) and keeps Render from suspending the free service for "uncommonly high volume" traffic that the service itself starts.

## 4. Secrets
- `URLHAUS_AUTH_KEY` lives in env only. On Render it is set by hand in the dashboard (`render.yaml` marks it as set by hand). Locally it goes in a gitignored `.env`.
- Read once in `app/config.py`. Never logged, never in a response, never in the repo.
- No key in the environment: the blocklist lookup is skipped, the card says so, the app still starts.
- gitleaks before the first push (run from the repo folder):
  ```bash
  docker run --rm -v "$PWD:/scan" zricethezav/gitleaks detect --source /scan --no-git
  ```
- GitHub push protection stays on after the repo is public.
- Owner tasks still open from Day 0: URLhaus Auth-Key, Render account, GitHub account.

## 5. Legal and compliance checklist
It's a risk checklist, not legal advice; confirm with a lawyer for your markets (EU, California, children). Items L1-L13.

| # | Requirement | Status for linkcheck |
|---|---|---|
| L1 | Privacy policy + terms, linked in footer | to-do (Sat Nov 22, page). The footer holds a privacy line: "We log the site name and the verdict. We never log or store the full link. No cookies, no analytics. To check it, the site name (never the full link) is sent to rdap.org, URLhaus and Cloudflare." There is no signup. Owner decision: no separate privacy or terms page; the privacy line plus the README "Limits" section (ARCHITECTURE ADR-015). Revisit if the service ever stores data. |
| L2 | Refund and cookie policy | n/a: no billing, no cookies |
| L3 | Consent banner, no tracking | done-by-design: no cookies, no analytics, no session replay, no form consents |
| L4 | Data minimization | done-by-design: no PII fields; the full link is never logged or stored; log holds host, verdict, signals, duration, request id |
| L5 | Third-party audit; fonts self-hosted | done-by-design: system font stack, no font files, no third-party requests from the page. Server-side calls: URLhaus, rdap.org and Cloudflare's security DNS, each sent the host name only (named in the README, to-do Sun Nov 23). |
| L6 | No dark patterns or hidden fees | n/a: free, no billing |
| L7 | No fake reviews or unsupported claims | to-do (Sun Nov 23): README evaluation table reports real numbers, with feed snapshot date. "Safe" is never claimed. |
| L8 | Alt text, colour contrast | to-do (Sat Nov 22): WCAG AA, colours follow `prefers-color-scheme` |
| L9 | Keyboard navigation; footer contact | to-do (Sat Nov 22): labelled input, Enter submits, `aria-live="polite"`. Footer contact is the repo's GitHub Issues link (owner decision, interview round 1); no legal name or address is published. |
| L10 | "Not directed at children" | to-do (Sat Nov 22): footer line "Not directed at children." |
| L11 | Marketing email | n/a: no email |
| L12 | Licensed fonts and images; DMCA | done-by-design for fonts and images (none). Data licences below. No uploads, so no DMCA agent. |
| L13 | Data export and delete-account | n/a: no accounts, nothing stored |

Data and terms:

| Source | Obligation |
|---|---|
| Tranco | CC BY-NC 4.0 on one source list: non-commercial use only. Cite Tranco in the README with the list id (`K97GW`, top 20,000; cited in the README and on the page). Not committed to the repo: downloaded at build time. |
| Unicode confusables | Unicode License V3. Downloaded at build time (Unicode 18.0.0 path), never committed or redistributed. |
| URLhaus | Free "under the fair use principles"; Auth-Key required. The 60 a minute service cap keeps use modest. |
| rdap.org | 10 requests in 10 seconds; cached 24 h, "age unknown" on 429. |
| OpenPhish community feed | "Solely for your personal use". Test data only. Kept out of the repo and out of the live service; the snapshot stays outside the repo, on a personal network. The owner downloads it on a personal network before Sun Nov 23; agents never fetch it (decided 2026-11-17). |
| Second phishing list (evaluation only, optional) | Phishing.Database (GitHub `Phishing-Database/Phishing.Database`), chosen by the owner on 2026-11-17. MIT licence in its LICENSE file, attribution required; any terms on its data host are read on or before Sun Nov 23, before use. Used only after the terms are read and recorded here. The owner downloads it on a personal network, outside the repo; agents never fetch it. Name checks only, offline; no phishing page is ever fetched. If the terms do not allow it, it is skipped and the README says so. |
| `data/brands.json` | Hand-made, committed, incomplete. The README says so. |
| Google Safe Browsing | Left out of v1 (non-commercial terms and credit requirement). |

## 6. Incident response
| Situation | Steps |
|---|---|
| Leaked URLhaus key | 1. Revoke or regenerate the Auth-Key at abuse.ch (rotate first). 2. Set the new value in the Render dashboard environment and redeploy. 3. Run gitleaks over the repo to find where it leaked; purge from history only after rotation. 4. Add the gap to this file. |
| Abuse traffic (scanner or proxy use, or load) | 1. Lower the caps in `app/config.py` (per client 10, service 60, concurrent 10) and redeploy. 2. If it continues, suspend the Render service. 3. Check logs by `request_id` and host; the full link is not logged, so only hosts are visible. 4. Fix root cause on a branch with a regression test. |
| Reported false verdict (a scam link got "No warning signs found", or a legitimate site was flagged) | 1. Reproduce with the host in the report (the full link is not stored; ask the reporter for it). 2. Add a failing test (lookalike or verdict). 3. Fix on a branch; list the case in the README evaluation if it is a false alarm. 4. Reply on the GitHub issue. |

No personal data is stored, so a breach notification window is unlikely to apply; confirm with a lawyer (not legal advice).

## Open questions
- ASVS level: none chosen. The bar for v1 is the spec's request-forgery rules and this checklist.
- `CF-Connecting-IP` on Render: confirm on deploy day; fall back to the socket address if absent.
- Spec says "a cap on bytes read per hop"; the plan read headers only (zero bytes) until ADR-024, which sets 64 KiB on the final page only.
- Render free-plan log retention: not checked.

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-17 | Filled from spec, plan and spec-answers: checklist, threat model, guards, secrets, legal, incident response | Replace the SaaS template with the linkcheck decisions |
| 2026-11-17 | HSTS header, repo scanning settings and the no-terms-page decision recorded; limiter bound added to the threat model | Owner decisions at the architecture gate |
| 2026-11-17 | Threat model rows for the tracer response data (ADR-016) and the wider address forms (ADR-018); data terms rows for the second phishing list and who downloads OpenPhish | Owner-approved scope change |
| 2026-11-17 | Section 3: three rules for the link-only checks (inner link never fetched and only its host logged, `download` headers only, `risky_action` sends no request) and a note that FR-31 changes FR-16 only in iteration 2 | Owner-approved scope round 3 (ADR-019, ADR-020) |
| 2026-11-29 | Section 3: rule for check 15 (host name only to Cloudflare's security resolver, fixed URL, 2 s); L1 and L5 name the three services that receive the host name. Phase 2 page-read rules wait for item 8. Written at the owner's direction (decisions of 2026-11-29). | Catch-more task (ADR-023) |
| 2026-11-29 | Section 3: page-read rules for check 16 (ADR-024). Written at the owner's direction (decisions of 2026-11-29). | Item 8 started |
