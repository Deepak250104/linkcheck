# Architecture - linkcheck

| Field | Value |
|---|---|
| Status | Approved by the owner on 2026-11-17 (architecture gate) |
| Design target | **1M users** documented as a plan only (see section 1 and 6). Version 1 is built for one free Render instance. |
| Links | [PRD.md](PRD.md), [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md), [SECURITY.md](SECURITY.md), [TESTING.md](TESTING.md), [../AGENTS.md](../AGENTS.md), [spec-answers.md](spec-answers.md) |

Sources: the Build Plan and Build Spec notes listed in [spec-answers.md](spec-answers.md). Where they disagree, the plan wins on "how" and the spec wins on "what". Owner answers in spec-answers.md override both.

## 0. System overview

linkcheck is a public, anonymous web page. A visitor pastes a link; the service reads the link's name, optionally follows its redirects, looks up domain age and a blocklist, and returns one of three verdicts with reasons. Nothing is stored. There is no database, no model call and no account.

Context (who talks to the system):

```mermaid
flowchart LR
  V["Visitor<br/>browser on phone or desktop"] -- "HTTPS: page and check request" --> L["linkcheck<br/>one web service"]
  L -- "domain age lookup" --> R["rdap.org<br/>then the registry server"]
  L -- "blocklist lookup with Auth-Key" --> U["URLhaus<br/>abuse.ch"]
  L -- "GET, headers plus at most 64 KiB of the final page, ports 80 and 443" --> T["Target sites<br/>strangers' servers"]
```

Containers (inside the one deployed unit):

```mermaid
flowchart LR
  B["Browser<br/>index.html, style.css, app.js"] -- "GET page, POST check" --> P
  subgraph P["FastAPI process: one uvicorn worker on Render free"]
    API["Routes<br/>page, check, healthz"] --> SVC["check_link<br/>runs the steps in order"]
    SVC --> NAME["Name checks<br/>parse, psl, skeleton, lookalike"]
    SVC --> TR["Tracer<br/>address guard and redirect walk"]
    SVC --> AGE["rdap client"]
    SVC --> BL["urlhaus client"]
    SVC --> VD["Verdict rule"]
    API --> RL["Rate limiter<br/>in memory"]
    MEM["In-memory data<br/>confusables, suffix list, Tranco, brands, RDAP cache"]
    NAME --> MEM
    AGE --> MEM
  end
  TR -- "GET headers, final page at most 64 KiB" --> T["Target sites"]
  AGE -- "HTTPS" --> R["rdap.org"]
  BL -- "HTTPS" --> U["URLhaus"]
```

### Tech stack
| Area | Choice | Why |
|---|---|---|
| Language | Python 3.14 (`.python-version` holds `3.14`) | Render's default for new services was 3.14.10 on 2026-11-16 (plan). |
| Backend | FastAPI 0.163.1, uvicorn 0.54.0 (one worker) | In the spec. Pydantic validation comes with FastAPI. |
| HTTP client | httpx 0.28.1 | Can connect to a validated address while verifying the certificate against the real name. |
| Name decoding | idna 3.20 | Needed by httpx; declared explicitly. |
| Logging | structlog 26.1.0 | JSON lines with `request_id` on every line. |
| Suffix list, edit distance, rate limit | Own code, about 40, 15 and 25 lines | Saves packages; see ADR-001 and ADR-002. |
| Standard library | `ipaddress`, `socket`, `ssl`, `unicodedata`, `urllib.parse` | In the spec. |
| Page | One HTML, one CSS, one JS file served by FastAPI. System font stack. | No React, no build step, no third-party requests (spec-answers 2a). |
| Tests, lint | pytest 9.2.0, ruff 0.17.5 (development only) | Plan. |
| Database, auth, payments, email, jobs, analytics | None | Nothing is stored; no accounts; no cookies, no analytics. |
| Deployment | Render free web service from the GitHub repo; GitHub Actions for ruff and pytest | Free (plan, deploy table). |
| Design | Penpot, approved image before any page code | spec-answers 2f. |

All versions come from the plan's tech stack table (pinned with `==` in `requirements.txt`). Not read from code yet because no code exists: confirm while building.

### Project structure
Planned layout, from the plan (files section). Nothing is built yet.
```
linkcheck/
  app/
    main.py config.py logs.py ratelimit.py schemas.py
    check/  parse.py psl.py skeleton.py brands.py lookalike.py
            link_signals.py trace.py rdap.py urlhaus.py verdict.py service.py
    static/ index.html style.css app.js
  data/     brands.json (committed); four downloaded files (git-ignored)
  scripts/  fetch_data.py make_lookalikes.py eval_names.py eval_speed.py
  tests/    one file per module, plus chain_server.py
  docs/     PRD, ARCHITECTURE, DESIGN_SYSTEM, SECURITY, CODE_STYLE, TESTING, TASK
  .github/workflows/ci.yml
  render.yaml requirements.txt requirements-dev.txt .python-version README.md LICENSE
```

### Data flow
1. The page sends `POST /api/check` with `{"link": "...", "follow": true}`. A POST keeps the link out of the address bar and the platform's path log.
2. The rate limiter checks the client address. Over the limit: `429` with `Retry-After`.
3. `parse_link` cleans and validates the link. Not `http` or `https`, over 2,048 characters, or no host: `422`.
4. Name checks 2 to 6 run on the typed host. No network.
5. If follow is on, the tracer walks up to 8 hops with the guards in section 4, and reads the last hop's certificate.
6. Name checks run again on each new registrable domain in the chain.
7. Domain age (RDAP) and the blocklist (URLhaus) run at the same time, for the typed host and the final host only.
8. The verdict rule turns signals into `likely_scam`, `be_careful` or `no_warning_signs`.
9. The response goes back. One log line records host, verdict, signals, duration and request id; never the full link.

A failure in step 5 or 7 never fails the request: the card shows what was found and adds a line to "What was not checked".

### API contract
| Route | Status | When |
|---|---|---|
| `POST /api/check` | 200 | Link understood, even if tracing failed. Body: `request_id`, `verdict`, `hops`, `final_host`, `registrable_domain`, `reasons`, `facts`, `not_checked` (never empty), and from ADR-016 `checks` (exactly sixteen items after ADR-024; was fifteen after ADR-023) and `duration_ms`, and from FR-36 `destination` (`kind`, `host`, `registrable_domain`, `sentence`, `mono`, and from ADR-024 `screen`, null when nothing is known; additive). Each hop also carries `status`, `elapsed_ms` and `flags`; `facts` also holds `domain_age_days` and `cert_age_days` |
| | 422 | Not `http` or `https`, too long, or no host. Body: `message` |
| | 429 | Rate limit. Body: `message`, header `Retry-After` |
| `GET /healthz` | 200 | `{"ok": true}` once the lists are loaded |
| `GET /` | 200 | The page |

### Module ownership
One owner for all modules (the project owner); builder agents implement scoped tasks.

| Module | Owns | Owner |
|---|---|---|
| `app/check/parse.py`, `psl.py`, `skeleton.py`, `brands.py`, `lookalike.py` | Name checks 2 to 6, one parser shared with the tracer | Owner |
| `app/check/trace.py` | Address guard, redirect tracer, certificate read | Owner |
| `app/check/link_signals.py` | Link-only checks 11 to 14 (`risky_action`, `shared_hosting`, `download`, `nested_link`); fetches nothing (ADR-019) | Owner |
| `app/check/rdap.py`, `urlhaus.py` | External lookups, RDAP cache | Owner |
| `app/check/verdict.py`, `service.py` | Verdict rule, step order | Owner |
| `app/ratelimit.py`, `logs.py`, `config.py` | Limits, logging, settings | Owner |
| `app/static/*` | The page | Owner |

### Do not change without review
The tracer (`trace.py`) and the rate limiter (`ratelimit.py`). Changes here need a written plan, an ADR in section 10 and `reviewer-critical`.

## 1. Capacity (back-of-envelope)

No LLM and no database, so tokens and storage are zero.

Assumptions: 10% of monthly users are daily users, one check each per day; peak = 10x average. Log line about 300 bytes. Outbound traffic about 8 KB per check (estimate; confirm while building); the page read adds at most 64 KiB inbound per check (ADR-024).

| Users (monthly) | Checks/day | Avg rps | Peak rps | Logs/year (300 B/line) | Outbound traffic/month (about 8 KB/check) |
|---|---|---|---|---|---|
| 10k | 1,000 | 0.01 | 0.1 | 0.1 GB | 0.24 GB |
| 100k | 10,000 | 0.12 | 1.2 | 1.1 GB | 2.4 GB |
| 1M | 100,000 | 1.2 | 12 | 11 GB | 24 GB |

| Resource | Figure | Source |
|---|---|---|
| DB size, object storage, LLM tokens | 0 | No database, no object storage, no model |
| Memory | Estimate under 150 MB RSS. Lists are small: confusables file 745 KB, suffix list about 10k rules, Tranco 10k rows. RDAP cache up to 10,000 entries. | Plan (data files, domain age) and owner estimate. Confirm while building. |
| Render free instance | 512 MB RAM, 0.1 CPU - confirm while building | Not read from Render in this task |

Limits in code: 10 checks per minute per client, 60 per minute for the service, 10 running at once.

## 2. Components

| Component | Responsibility | Tech | Scales by | Stateless? |
|---|---|---|---|---|
| Web service | Page, API, name checks, tracer, verdict | One FastAPI process, one uvicorn worker, Render free | Vertical only in v1 (bigger instance); more instances need a shared limiter (section 6) | No: holds lists, RDAP cache and rate-limiter state in memory |
| In-memory data | Confusables, suffix list, Tranco, brands, RDAP cache (24 h, 10,000 entries), rate limiter | Python dicts and sets, loaded at start from files fetched at build | Per instance | No (lost on restart; rebuilt from build-time files) |
| rdap.org | Domain registration date | External, free, 10 requests per 10 s per client | Not ours | - |
| URLhaus | Blocklist lookup | External, free under fair use, Auth-Key | Not ours | - |
| Target sites | Redirect chain, certificate | Strangers' servers, headers plus at most 64 KiB of the final page (ADR-024) | Not ours | - |
| Database | Not used | - | - | Nothing is stored, so nothing needs a system of record |
| Cache server | Not used | - | - | One instance and a 24 h dictionary are enough |
| Queue / workers | Not used | - | - | A check finishes in seconds, within the request |
| Object storage | Not used | - | - | No files are saved; response bodies are never read |
| Search | Not used | - | - | Lists are looked up by key in memory |

Diagram: see the container diagram in section 0.

## 3. Data model

There is no database. These are the in-memory types the modules pass between each other (from the plan's interfaces section). Nothing persists.

```mermaid
classDiagram
  class ParsedLink {
    +string scheme
    +string host_ascii
    +string host_unicode
    +int port
    +string path_and_query
    +bool has_credentials
    +bool is_ip_literal
    +bool assumed_scheme
  }
  class Signal {
    +string check
    +string strength
    +string text
  }
  class Hop {
    +string url
    +int status
    +int elapsed_ms
    +string[] flags
    +string note
  }
  class Check {
    +string id
    +string label
    +string status
    +string detail
  }
  class Cert {
    +string issuer
    +string not_before
  }
  class TraceResult {
    +Hop[] hops
    +string stopped_because
    +Cert cert
  }
  class DomainAge {
    +string registered_on
    +string reason
  }
  class CheckResult {
    +string request_id
    +string verdict
    +Hop[] hops
    +string final_host
    +string registrable_domain
    +Signal[] reasons
    +Check[] checks
    +int duration_ms
    +string[] not_checked
  }
  ParsedLink --> TraceResult : traced into
  TraceResult *-- Hop
  TraceResult o-- Cert
  CheckResult *-- Signal
  CheckResult *-- Hop
  CheckResult *-- Check
  CheckResult ..> DomainAge : facts
  CheckResult ..> TraceResult : facts
```

| Type | Fields and rules | Source |
|---|---|---|
| ParsedLink | Returned by `parse_link`; raises `InvalidLink` on bad input. The same object feeds name checks and the tracer. | Plan, interfaces |
| Signal | `strength` is `strong`, `medium` or `info`; `text` is the sentence the visitor reads | Plan, interfaces |
| Hop | From ADR-016: `status` is the HTTP status code or `None`; `elapsed_ms` is `None` when the hop was blocked or not fetched; `flags` is a subset of `https_to_http` and `new_site` (`new_site`: the registrable domain changed from the previous hop). Headers only: no response header or body is stored on it. | ADR-016 |
| Check | From ADR-016: `id` is one of `parse`, `skeleton`, `pairs`, `typo`, `mixed_scripts`, `brand_position`, `redirects`, `domain_age`, `certificate`, `blocklist`, `risky_action`, `shared_hosting`, `download`, `nested_link` (the last four from ADR-019), `security_dns` (ADR-023), `page` (label "Page read", ADR-024); `status` is `flagged`, `nothing_found`, `not_run`, or `info` (certificate only, shown not scored). A `not_run` item holds its reason in `detail`, and the same reason is in `not_checked`. | ADR-016 |
| TraceResult | `cert` is `None` when no certificate was read. `trace.py` also returns per-hop status, elapsed time and flags (ADR-016). | Plan, interfaces |
| DomainAge | `registered_on` or `None`, with a `reason` when unknown | Plan, interfaces |
| CheckResult | Everything the card needs. `facts` in the API body holds `registered_on`, `age_days`, `domain_age_days`, `cert_issuer`, `cert_not_before`, `cert_age_days`, `blocklist` (the two `_age_days` fields are from ADR-016). `checks` always has sixteen items (ADR-024; was fifteen after ADR-023) and `duration_ms` is the whole check time. `destination` (FR-36, `app/check/destination.py`) gains `screen` (ADR-024, from `screen_sentence` in `app/check/page_signals.py`): a second sentence about what the final page shows, or `None`. `destination` is one sentence about where the link ends, picked by priority: not followed, stopped, download, risky page, free hosting, official site, different site, same site. The exact Python class shape is not in the plan: confirm while building. | Plan, API table |

| Store | Tenant key | Key indexes | Partitioning / archival plan |
|---|---|---|---|
| None | None (no tenancy) | None | None. Data files are rebuilt from pinned, checksummed downloads at each build (ADR-008). |

## 4. Critical request flows

### Flow A: `POST /api/check` with follow on
```mermaid
sequenceDiagram
  participant B as Browser
  participant S as Service
  participant TR as Tracer
  participant RD as rdap.org
  participant UH as URLhaus
  participant TG as Target sites
  B->>S: check request with link and follow on
  S->>S: rate limit, parse, name checks on typed host
  S->>TR: trace the parsed link
  loop each hop, up to 8
    TR->>TG: guarded GET, headers (final 200 HTML page: at most 64 KiB, ADR-024)
    TG-->>TR: status and Location
  end
  TR-->>S: hops, stopped_because, certificate
  S->>S: name checks on new domains in the chain
  par domain age
    S->>RD: lookup registrable domain
    RD-->>S: registration date or error
  and blocklist
    S->>UH: lookup host
    UH-->>S: listed, not listed or unknown
  end
  S->>S: verdict rule and reasons
  S-->>B: 200 with verdict, hops, facts, not_checked
```

| Step | Latency budget | Source |
|---|---|---|
| Rate limit + parse + name checks | under 20 ms | Design decision 2026-11-17 |
| Trace, per hop | DNS cap 3 s, connect cap 3 s, read headers cap 3 s; typical 2 hops at about 600 ms each | Plan (tracer) and owner numbers |
| Trace, whole chain | cap 10 s | Plan, spec-answers |
| RDAP and URLhaus, in parallel | cap 3 s each; typical 0.3 to 0.8 s; cached RDAP about 0 | Plan, owner numbers |
| Name checks on chain hosts | under 20 ms | Owner numbers |
| Typical total | about 2 s | Estimate; confirm while building with `scripts/eval_speed.py` |
| Worst case | bounded near 13 s (10 s chain + 3 s lookups) | Derived from the caps |

| Flow | Hops | Total p95 target |
|---|---|---|
| Check, follow on | rate limit, parse, trace, parallel lookups, verdict | 5 s, cold start excluded |
| Check, name-only (follow off) | rate limit, parse, name checks, parallel lookups | 1 s, cold start excluded |
| First check after sleep | Render wakes the instance | About one minute (spec-answers); excluded from targets |

### Flow B: one tracer hop with the guards
```mermaid
sequenceDiagram
  participant TR as Tracer
  participant DNS as Resolver
  participant TG as Target host
  TR->>TR: port is 80 or 443, else stop
  TR->>DNS: resolve host, IPv4 only, 3 s cap
  DNS-->>TR: addresses
  TR->>TR: every address must be global, else stop
  TR->>TG: connect to the validated address, Host header and sni_hostname set to the name
  TR->>TG: GET with no cookies, no credentials, no proxy
  TG-->>TR: status line and headers
  TR->>TR: stop reading, body is never read
  TR->>TR: parse Location with parse_link
  TR->>TR: repeat for the next hop, stop on loop, non http scheme or hop 9
```

Details: `follow_redirects` stays off and the loop is ours; `trust_env=False`; cookie jar cleared after every hop; `GET`, not `HEAD`; honest `User-Agent` naming the project; certificate read from the last hop's own connection. An IPv6 literal typed as the host is unwrapped if IPv4-mapped, then tested. A blocked address always gives the same message: "This link points to a private or reserved address, so it was not fetched."

## 5. Security architecture

| Layer | Control |
|---|---|
| AuthN | None. The service is public and anonymous: it stores no user data, so there is nothing an identity would protect. Abuse is handled by rate limits instead. |
| AuthZ | None. One public route, no roles, no tenants. |
| RLS | Not applicable: there is no database. |
| Secrets | One secret: `URLHAUS_AUTH_KEY`, an environment variable set by hand in the Render dashboard. Never logged, never in the repo. gitleaks runs before the first push; GitHub push protection after. Without the key the blocklist step is skipped and the card says so. |
| Input | Pydantic request model; link capped at 2,048 characters; one parser (`parse_link`) shared by name checks and tracer. |
| Fetching | Guards in Flow B: IPv4 only, `is_global` on every address, validated-address connect, ports 80 and 443, 8 hops, 10 s chain cap, headers plus at most 64 KiB of the final 200 HTML page (ADR-024), no cookies. |
| Transport / headers | HTTPS on `onrender.com`. `Content-Security-Policy: default-src 'self'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Strict-Transport-Security: max-age=31536000` (ADR-015). No CORS configuration planned (page is same-origin): confirm while building. |
| Abuse | 10 checks per minute per client, 60 per minute for the service, 10 running at once. Client address from the `CF-Connecting-IP` header on Render, socket address locally. |
| Audit | No audit log (no admin, no accounts). One summary log line per check. |
| Privacy | The full link is never logged or stored. No cookies, no analytics. |

### Threat model (top risks)
| Threat | How it works | Mitigation | Test that proves it |
|---|---|---|---|
| Request forgery to internal addresses | Visitor types `127.0.0.1`, `10.0.0.5` or `169.254.169.254` so the server fetches an internal service | Resolve ourselves; every address must pass `is_global`; one private answer rejects the host | `tests/test_trace*.py` address guard cases: `127.0.0.1`, `10.0.0.5`, `169.254.169.254`, `::1`, `::ffff:127.0.0.1`, `2130706433`; a name with one public and one private answer is rejected |
| DNS rebinding between check and connect | A second DNS answer swaps in an internal address after validation | Connect to the validated address, with `Host` and `sni_hostname` carrying the name | Chain logic test: `Host` header carries the name while the request goes to the address. Live pinning test (marked `network`, run by hand) proves a wrong `sni_hostname` fails verification. Unverified until Thursday: confirm while building. |
| Redirect from public to private host | A public site answers `Location:` pointing at an internal address | Redirects are never followed by the client; every `Location` goes through `parse_link` and the guard again | Chain logic test: public host redirecting to a private one stops there |
| Decimal or hex IP hosts | `2130706433` or `0x7f.1` is `127.0.0.1` to the system resolver | Parser flags a host made only of digits or `0x` parts as an address, and the guard tests it | parse tests: `2130706433`, `0x7f.1`; guard test for `2130706433` |
| IPv4-mapped IPv6 | `::ffff:127.0.0.1` slips past a naive check | Unwrap IPv4-mapped addresses before testing; IPv4 only when fetching (ADR-005) | Guard test: `::ffff:127.0.0.1`. Whether Python 3.14 `is_global` already handles it: confirm while building; the unwrap stays either way |
| Abuse as an open proxy or scanner | Someone uses the service to hit third-party sites or ports | Ports 80 and 443 only; headers, plus at most 64 KiB of the final page that is parsed and never returned (ADR-024); nothing but status, `Location` and the parsed page facts leaves the tracer; 10 per minute per client, 60 per minute service-wide. Several addresses can still use up the service cap for a minute: accepted in v1 (ADR-011) | Chain logic test: port 8080 refused. API test: `429` on the eleventh check in a minute |
| XSS from hop URLs shown on the page | A hop URL from a stranger's server contains markup | All text set with `textContent`, never `innerHTML`; links shown as plain text; CSP `default-src 'self'` | Page test: a hop address containing `script` markup shows as text (one automated check) |
| Tokens leaking through logged links | Query strings can hold one-time tokens | POST body, not query string; log line holds host, verdict, signals, duration, request id only; uvicorn access log off | API test: a log line holds the host and no path or query |
| URLhaus key leak | Key printed in a log, error or commit | Env var only; never logged; gitleaks before first push | urlhaus test: the key never appears in a log line. gitleaks run is a manual step |
| Resource exhaustion | Slow hosts, huge bodies, redirect loops | 3 s connect and read caps, 10 s chain cap, 8 hops, redirect bodies never read and at most 64 KiB of the final page within 2 s and 256 KiB off the socket, never decompressed (ADR-024), loop detection, 10 running at once. The rate limiter's own table is bounded (ADR-011) | Real-socket tests: never more than 64 KiB of a 50 MB body is read, and a redirect body is never read; a hanging hop ends at the limit; a loop stops; the ninth hop stops. Limiter tests: one per cap |
| Client-IP spoofing via X-Forwarded-For | Forged header gives each request a fresh identity and defeats the limit | Use `CF-Connecting-IP` on Render, not the first `X-Forwarded-For` entry | Not testable locally. Header name on Render: confirm while building on deploy day |
| Wider request-forgery forms | Octal `0177.0.0.1`, hex, short forms such as `127.1`, `0.0.0.0`, carrier NAT `100.64.0.0/10`, link-local, multicast, broadcast, IPv4-mapped and NAT64 `64:ff9b::` addresses, or a resolver that answers public first and private second | Same guard as the first row: every address must pass `is_global`, and the connection goes to the validated address (ADR-018) | `tests/test_trace.py` matrix of about 30 address forms, plus a fake resolver that answers public then private and proves the connection goes to the validated address |
| More data returned per hop (ADR-016) | The response now carries status code and timing for each fetched hop, which tells a visitor a little about a host the server reached | Only the status code and elapsed time are added; a blocked hop has null status and elapsed time; no response header or body is returned; the blocked-address sentence is unchanged | API test: blocked hop has null `status` and `elapsed_ms`; no response key holds a header or body of the fetched site |
| False assurance | A "safe" verdict makes people click | Verdict is never "safe"; `not_checked` is always present and holds the script line | API test: `not_checked` never empty; the word "safe" appears nowhere in a response |
| Visiting one-time links | Following a sign-in, reset or unsubscribe link can use it up | "Follow the link" tick box (ticked by default) with the warning "Do not paste sign-in, password-reset or unsubscribe links. Checking a link visits it once, which can use it up." | Page check by hand: warning text present under the tick box |

## 6. Scaling plan: what breaks first

Every response below is **plan only, not built in v1**.

| Stage | Likely bottleneck | Signal to watch | Planned response (plan only, not built in v1) |
|---|---|---|---|
| 10k users | Cold starts after 15 minutes idle; the 750 free instance hours are shared with other free services in the workspace | First-check latency | Page warning about the first check (in v1); no keep-alive pinger (ADR-010) |
| 100k users | rdap.org limit of 10 requests per 10 s; service cap of 60 per minute; URLhaus fair use; 0.1 CPU | Share of `429` responses and "age unknown" results; p95 | Paid instance; RDAP direct to registries via the IANA bootstrap (RFC 9224); URLhaus downloadable list held in memory instead of per-check API calls |
| 1M users | More than one instance makes the in-memory rate limiter wrong; outbound volume risks Render suspension; scanner abuse | `429` spread across instances; Render notices | Shared rate-limit store; per-host short-TTL result cache; more instances; re-check hosting terms |

Performance rules for this project:
- Headers, plus at most 64 KiB of the final HTML page as text (ADR-024); nothing is executed.
- Network lookups only for the typed host and the final host (ADR-007).
- RDAP answers cached 24 hours, 10,000 entries.
- Everything stays inside one request; no background work.

## 7. Observability and SLOs

| SLO | Target | Alert when |
|---|---|---|
| Check p95, follow on | 5 s, cold start excluded | No alerting in v1: measured by `scripts/eval_speed.py` |
| Check p95, name-only | 1 s, cold start excluded | Same |
| 5xx responses | Zero: any 5xx is a bug, partial failures return 200 | Any 5xx seen in the logs |
| Availability | No SLO: the free tier sleeps (spec-answers) | - |

Logs: structlog JSON lines to standard output with `request_id` on every line. One summary line per check: host, verdict, signals fired, duration, request_id. Never the full link. uvicorn's access log is off (`--no-access-log`). `GET /healthz` returns `{"ok": true}` once lists are loaded and is Render's health check path. Render's log view is searchable by `request_id`; retention on the free plan not checked: confirm while building. No metrics server, no traces, no analytics.

## 8. Failure modes

Rule from the plan: a failure in step 5 (trace) or 7 (lookups) never fails the request. The card shows what was found and adds a line to "What was not checked".

| Dependency down | User-visible behaviour | Recovery |
|---|---|---|
| DNS (3 s cap exceeded or no answer) | 200; chain stops at that hop; line added to "What was not checked" | None needed; visitor can retry |
| Target site down, slow or on an odd port | 200 with a partial card; never 500. Hanging hop ends at the time limit | None needed |
| Address is private or reserved | 200; chain stops with "This link points to a private or reserved address, so it was not fetched." | None; by design |
| Site reachable only over IPv6 | Shows as "could not be reached" (ADR-005) | Accepted cost in v1 |
| Certificate invalid | Chain ends with the note "the certificate did not verify"; shown, not scored | None; by design |
| RDAP 404, 429, no server for the suffix, or timeout | "Age unknown" with the reason; other checks continue | Retry later; the 24 h cache covers repeat domains |
| URLhaus no key | Lookup skipped; the card says so; the app still starts | Set `URLHAUS_AUTH_KEY` in Render |
| URLhaus timeout or error | Blocklist result "unknown"; line in "What was not checked" | None needed |
| Data file checksum mismatch at build | Build stops; the old deploy keeps running (Render behaviour: confirm while building) | Review the change, then update the checksum in `scripts/fetch_data.py` on purpose |
| Instance asleep or restarted by Render | First check takes about a minute; in-memory cache and limiter reset | Page warning; lists reload at start |
| Rate limit reached | `429` with `Retry-After` | Wait and retry |

## 9. Cost at scale

| Item | Launch / month | 12 months / month | 1M users / month | Lever to reduce |
|---|---|---|---|---|
| Hosting, build, CI, secret scanning, design tool, RDAP, URLhaus | $0 | $0 | Priced when a trigger fires; prices not read | Service cap, headers-only fetching, RDAP cache |
| LLM tokens | $0 (none used) | $0 | $0 | Not applicable |

Triggers are the signals in section 6. S9 (AI provider budget alert): not applicable, no AI provider is used.

## 10. Decisions (ADRs)

Status is Accepted 2026-11-17 unless an entry says otherwise. The first ten are the rows of the plan's "Choices made" table; 012 to 014 come from the owner interview in [spec-answers.md](spec-answers.md); 011 and 015 come from the design review and were approved at the gates.

### ADR-001: Own Public Suffix List loader
- Context: Registrable domains are needed for name checks and the lookups. The maintainers publish test vectors.
- Decision: Write a loader of about 40 lines and test it with the official `test_psl.txt`. Not taken: `publicsuffixlist`, `tldextract`.
- Consequences: One fewer package to vet and update. The vectors prove correctness. `tldextract` was also rejected because it pulls in requests, requests-file and filelock and downloads the list at run time. `publicsuffixlist` stays as a fallback if the loader fails the vectors.

### ADR-002: Own in-memory rate limiter
- Context: The free plan runs one instance.
- Decision: About 25 lines in memory. Not taken: `slowapi` (brings the `limits` package).
- Consequences: Simple, no dependency. It is wrong as soon as there are two instances; move to a shared store then (section 6).

### ADR-003: structlog for logging
- Context: The owner's standing rule for Python projects names structlog.
- Decision: structlog with JSON lines and `request_id` on every line. Not taken: standard `logging` with a hand-written JSON formatter.
- Consequences: One more dependency (32 million downloads a week, MIT or Apache-2.0 per the plan).

### ADR-004: Pin the connection with httpx `sni_hostname` and a Host header
- Context: The tracer must connect to the address it validated while verifying the certificate against the real name.
- Decision: Request `https://<address>/path` with `Host: <name>` and the httpx `sni_hostname` extension. Not taken: a custom transport that overrides the connect step.
- Consequences: Documented recipe, no private API. The claim that a wrong `sni_hostname` fails verification is not yet proven: the live test settles it before the tracer is written (confirm while building).

### ADR-005: IPv4 only when fetching
- Context: IPv6 adds address ranges that embed an IPv4 address, widening the request-forgery surface.
- Decision: Resolve IPv4 only. Not taken: IPv4 and IPv6.
- Consequences: A whole class of bypass is removed. A site reachable only over IPv6 shows as "could not be reached". Revisit after v1. The owner confirmed this in interview round 1 (question 2e).

### ADR-006: GET with headers only per hop
- Context: Shorteners and scam kits answer `HEAD` differently from `GET`.
- Decision: Send `GET`, open the response as a stream, read headers only. Not taken: `HEAD`.
- Consequences: Same cost as `HEAD` because no body is read. Body cap is zero bytes. Amended by ADR-024 (2026-11-29): redirect bodies stay unread; the final 200 HTML page is read up to 64 KiB.

### ADR-007: Network lookups for the typed host and the final host only
- Context: Domain age and the blocklist are external calls with limits.
- Decision: Look up the typed host and the final host. Not taken: every hop. Name checks, which cost nothing, still run on every hop.
- Consequences: Two lookups bound time and load on rdap.org and URLhaus. An intermediate hop on a bad domain is not looked up.

### ADR-008: Data files downloaded at build and pinned by checksum
- Context: Redistribution licences for the Unicode and Tranco files are not yet read.
- Decision: `scripts/fetch_data.py` downloads four files at build and checks each SHA-256; a mismatch stops the build. Not taken: committed copies.
- Consequences: Puts off the licence question and keeps the repo small. A wake-up never needs the network. The Public Suffix List address is not versioned, so the checksum is the only pin.

### ADR-009: POST with a JSON body
- Context: Query strings land in platform logs and browser history, and can hold tokens.
- Decision: `POST /api/check` with the link in the JSON body. Not taken: `GET` with the link in the query.
- Consequences: The link stays out of the address bar and the path log. Results are not shareable by URL.

### ADR-010: No keep-alive pinger
- Context: The 750 free instance hours are shared by every free service in the workspace (S2 and project 0 will live there too).
- Decision: No pinger. The page warns that the first check after a quiet spell can take about a minute. Not taken: a pinger.
- Consequences: A pinger on S1 alone would use 720 to 744 of the hours. Cold starts are accepted and excluded from the speed targets.

### ADR-011: Rate limiter behaviour at its caps
- Status: Accepted 2026-11-17. Proposed by the design review, approved by the owner at the architecture gate.
- Context: Three caps guard the public route (per client, service-wide, running at once). The plan fixes the numbers but not what happens at each cap, the order they are checked in, or how the limiter's own memory is bounded.
- Decision: Every cap answers `429` with `Retry-After`; nothing queues. Order per request: the client's own count first (over 10: reject, and do not count it against the service), then the service count (at 60: reject, and do not create a client entry), then count both. The table is dropped when the one-minute window rolls over. If the trusted client-address header is missing, the socket address is used.
- Consequences: The table never holds more than 60 clients, so a flood of new addresses cannot grow it. One client can use at most 10 of the 60 service slots, but six or more addresses can still use up the service cap and lock everyone out until the window rolls over. Accepted in v1: the alternative is unbounded outbound traffic and a suspended free service. A missing header fails closed (all visitors share one bucket). Each of the three caps gets its own test.

### ADR-012: Build for the free tier and document 1M as a plan
- Context: Interview question 3. Constraints: 15 hours, no paid services.
- Decision: Build for one free Render instance. This file documents capacity and "what breaks first" at 10k, 100k and 1M users as a plan only. Speed targets: p95 at most 5 s with follow on, at most 1 s name-only, cold start excluded. No availability SLO because the free tier sleeps.
- Consequences: Nothing in section 6 is built. Scaling work starts only when a trigger fires.

### ADR-013: Light and dark by system setting
- Context: Interview question 4.
- Decision: Colours follow `prefers-color-scheme`; no toggle. English only. System font stack. Not taken: a manual theme toggle.
- Consequences: No stored preference, no cookies, no font files. WCAG AA contrast must hold in both schemes (confirm while building).

### ADR-014: Footer contact via GitHub Issues
- Context: Interview question 4. The privacy line promises no personal data collection.
- Decision: The footer contact is the repo's GitHub Issues link; no personal email is published.
- Consequences: Contact depends on the public GitHub repo; no email address to protect.

### ADR-015: Three additions beyond the plan
- Context: The drafts surfaced three items the plan does not cover: an HSTS header, dependency and secret scanning, and whether a separate privacy or terms page is needed.
- Decision: (a) Send `Strict-Transport-Security: max-age=31536000` next to the plan's three headers. (b) Turn on GitHub Dependabot alerts and secret scanning in the repo settings; no `pip-audit` and no gitleaks step in CI for v1. (c) No separate privacy or terms page: the one-line privacy statement in the footer plus the README "Limits" section.
- Consequences: One more header to test. Scanning costs nothing and needs no code, but only starts once the repo is on GitHub. If the service ever stores data or adds accounts, (c) must be revisited.

### ADR-016: More data on the result card
- Status: Accepted by the owner on 2026-11-17 (budget raised from 15 h to 18 h).
- Context: The card showed a verdict, hops, reasons and `not_checked`, but not which checks ran, what each found, or how fast each hop was. FR-13 fixes the 200 body. (Amended by ADR-019: `checks` holds fourteen items.)
- Decision: An additive change to the `POST /api/check` 200 response (FR-24). `checks`: fourteen items after ADR-019 (ten when this ADR was accepted), one per check, each `{id, label, status, detail}`, ids `parse`, `skeleton`, `pairs`, `typo`, `mixed_scripts`, `brand_position`, `redirects`, `domain_age`, `certificate`, `blocklist`; `status` is `flagged`, `nothing_found`, `not_run`, and `info` for the certificate only. `not_run` carries the reason in `detail` and the same reason stays in `not_checked`. Each hop gains `status` (code or null), `elapsed_ms` and `flags` (`https_to_http`, `new_site`); a blocked or unfetched hop has null `status` and `elapsed_ms`. `facts` gains `domain_age_days` and `cert_age_days`; the top level gains `duration_ms`. The page shows a key figures row (domain age, certificate age, hops, check time) and highlights the registrable domain inside the final host, built with `textContent` only.
- Alternatives: A Tranco popularity note on the card, rejected because it can read as "this is safe".
- Consequences: The `Hop` and `CheckResult` types change (section 3). `trace.py` returns status, elapsed time and flags, so `reviewer-critical` already applies. The SECURITY threat model notes the response now exposes the status code and timing per fetched hop and nothing else. Logging rules do not change: the full link is never logged. Tests: T19 in `docs/plans/iteration-1.md`.

### ADR-017: Measured results shown on the page
- Status: Accepted by the owner on 2026-11-17.
- Context: The measured numbers would otherwise live only in the README, which a visitor to the page does not see.
- Decision: A static "How well it works" section in `app/static/index.html` (FR-25): a plain HTML table, no script, no endpoint, no counters, nothing stored. It shows lookalikes caught by technique, false-alarm rate, and median and 95th-percentile check time, each with its data date, and the line that the checker does not run page scripts. The numbers are copied from the dated `eval_out` files on Sun Nov 23 (T26).
- Alternatives: An in-memory live counter, rejected because it adds state and an endpoint and counts links people typed. README only, rejected because the page reader never sees it.
- Consequences: A page change needs a redeploy, with the owner's go-ahead. The numbers go stale until the next hand copy, which is why each carries its data date. A test compares the section with the `eval_out` files and checks that the page still makes no third-party request.

### ADR-018: Wider test sets
- Status: Accepted by the owner on 2026-11-17.
- Context: The deploy gate asked for five lookalike rows and a short request-forgery list, which is thin evidence for either claim.
- Decision (FR-26): (a) `scripts/make_lookalikes.py` covers about 14 techniques across about 90 brands (ADR-019 widened the list from about 50), deterministic with no randomness: homoglyphs, `rn`/`m` and `vv`/`w` pairs, digit swaps, missing letter, extra letter, swapped neighbours, repeated letter, keyboard neighbours, hyphenation, brand as subdomain, brand plus keyword, wrong ending (TLD), punycode. `eval_names.py` reports catch rate per technique, as measured, no pass mark. (b) Fixed case tables in CI in the new file `tests/test_lookalike_cases.py`: about 70 lookalike rows that must be flagged and about 30 legitimate near-brand names that must give no signal (keeping `accounts.google.com`, `google.co.uk`, `microsoftonline.com`). Rows the fourteen checks cannot catch by design go in a separate "known misses" table marked `xfail(strict=True)` with the reason, and are listed in the README limits. Claude drafts the rows; the owner reviews them. These tables replace the five-row minimum as the lookalike half of the deploy gate; the five spec rows stay inside them and in `tests/test_skeleton.py`. Rows live in the test module, not in `.csv` files (git-ignored). (c) A wider request-forgery matrix in `tests/test_trace.py`: about 30 address forms (octal `0177.0.0.1`, hex, short forms such as `127.1`, `0.0.0.0`, carrier NAT `100.64.0.0/10`, link-local, multicast, broadcast, IPv4-mapped and NAT64 `64:ff9b::`) plus a fake resolver answering public first and private second, proving the connection goes to the validated address. It lands with T10 and T12 under `reviewer-critical`. (d) A second offline phishing list beside the OpenPhish snapshot, used only after its licence terms are read and recorded. The owner chose Phishing.Database on 2026-11-17 (MIT licence, attribution); any terms on its data host are read on or before Sun Nov 23, before use. The owner downloads it on a personal network, outside the repo. Name checks only, offline; no phishing page is ever fetched. If the terms do not allow it, it is skipped and the README says so. Reported separately from OpenPhish, with its date.
- Alternatives: Keep the five rows, rejected as thin. Random lookalike generation, rejected because results would change between runs. A `.csv` case file, rejected because csv files are git-ignored.
- Consequences: More test code, paid for by the raised budget. Known misses are visible in the README rather than hidden. Strict `xfail` makes a row fail the suite when a later change starts to catch it, so the row must be moved on purpose.

### ADR-019: Four link-only checks and a wider brand list
- Status: Accepted by the owner on 2026-11-17 (scope round 3; budget raised from 18 h to 21 h, stop at 42 h).
- Context: Research in [research/link-scams.md](research/link-scams.md) found scams that the name checks cannot see: a genuine site whose link asks the visitor to approve access, free hosting where anyone can publish, links to program downloads, and a destination hidden inside a link's query. All four can be judged from the link and, for `download`, the headers the tracer already reads.
- Decision: (a) Four new checks, fetching nothing: 11 `risky_action` (FR-27), 12 `shared_hosting` (FR-28), 13 `download` (FR-29), 14 `nested_link` (FR-30). (b) They live in one module, `app/check/link_signals.py`, the same pattern as checks 2 to 6 sharing `lookalike.py`. (c) `psl.py` keeps whether a suffix came from the ICANN or the private section of the Public Suffix List, which `shared_hosting` uses. (d) `data/brands.json` grows to about 90 brands: the original set plus gaming and chat; banks, India and US; delivery, post and tolls; crypto wallets and exchanges. Official domains are taken from each brand's own site on the build day. An optional `shared_hosts` list holds abused suffixes missing from the private section. (e) The inner link of `nested_link` gets the name checks once (depth 1) and is never fetched on its own.
- Amends: ADR-016 (`checks` holds fourteen items, with the new ids `risky_action`, `shared_hosting`, `download`, `nested_link`) and ADR-018 (the lookalike generator runs across about 90 brands).
- Alternatives: One module per check, rejected: four owner design notes for about 150 lines of code. A hand-kept hosting list only, rejected: the Public Suffix List already maintains one.
- Consequences: The result board needs fourteen rows, so the owner must approve a redrawn board before page code (DESIGN_SYSTEM open questions). Each risky-action URL pattern needs a provider documentation source recorded on Fri Nov 21. More brand rows mean more near-brand cases in the false-alarm tables. Check 13 reads headers only, so FR-16 and SECURITY do not change.

### ADR-020: Static page read, never run, in iteration 2
- Status: Accepted by the owner on 2026-11-17 for iteration 2; not in version one.
- Context: The owner asked for checking a link "in an isolated environment". Facts read on 2026-11-17: urlscan.io sends the full link to a third party, its free plan allows 50 private scans a day, public and unlisted scans can be viewed by others, and the licence is personal and non-commercial. Cloudflare URL Scanner is public by default and its price and quota were not confirmed. An own headless browser is not realistic on Render free and would load hostile pages inside the service. Safe Browsing Lookup and VirusTotal send the full link and are non-commercial only.
- Decision: Nothing from a page is ever executed, which is the isolation. Version one keeps FR-16 unchanged (headers only, no body read). Iteration 2 adds a capped static read (FR-31): a slice of the final hop's HTML read as text, parsed, never executed. The cap and rules are set in an ADR at the start of iteration 2, with `reviewer-critical` on the tracer change.
- Alternatives: urlscan.io, Cloudflare URL Scanner, an own headless browser, Safe Browsing Lookup and VirusTotal, each rejected for the reasons in the context.
- Consequences: Kits that build the page in the browser, or show scanners a clean page, stay invisible. The "never says safe" rule stays and the README limits say so. Changing `trace.py` for the page read needs a written plan, an ADR and `reviewer-critical` (see "Do not change without review").

### ADR-021: Tracer implementation after critical review, and limiter amendments to ADR-011
- Status: Accepted 2026-11-17 (build day; written by the agent from the `reviewer-critical` reviews of `app/check/trace.py` and `app/ratelimit.py`, to be confirmed by the owner). The owner waived the per-module design notes the same day.
- Context: Both modules were reviewed by `reviewer-critical` before commit. The tracer review found that the 10 s chain cap was only checked between hops and that DNS had no cap; the limiter review found that the client-address header was trusted wherever it parsed.
- Decision, tracer (`trace.py`):
  - `trace()` is `async`. One `anyio.fail_after(10 s)` covers DNS, connect, TLS and header reads for the whole chain, so the 10 s cap is a hard wall-clock limit. Each lookup also has a 3 s cap and runs in a worker thread that is abandoned on timeout. A thread-pool wrapper around a sync tracer was rejected because the thread and socket would live on.
  - Each hop uses a fresh `httpx.AsyncHTTPTransport(trust_env=False, retries=0)` called directly, not an `httpx.Client` (the client parses `Location` itself, owns cookies, auth and proxies, and raised on `javascript:`). GET only, per ADR-006.
  - The guard blocks, besides `is_global` failures, multicast 224.0.0.0/4, 192.88.99.0/24 and 192.0.0.0/24 (Python 3.14 `is_global` lets multicast and some anycast through). Every IPv6 address, typed or from DNS, is refused without unwrapping (ADR-005), which supersedes the "unwrap stays" wording in section 5 and the open question below.
  - A host with an IDNA error or a non-ASCII host name stops as unreachable; `UnicodeError` is caught. A `Location` over 2,048 characters is a bad redirect, never truncated and followed.
  - `Hop.headers` (location, content-type, content-disposition) stays inside the process for the download check (FR-29). `check_link()` calls `trace(parsed)` with no policy, resolver or transport argument, and the API never serializes those headers.
  - Each hop logs host, status or stop reason and elapsed time only.
- Decision, limiter (amends ADR-011): the client-address header is used only when `TRUSTED_CLIENT_HEADER` is set and the socket peer is not a global address; otherwise the socket address counts. IPv6 clients are keyed on their /56. At most 2 checks per client run at once (`client_concurrent`). Check order: client window, client running, service window, service running. The fixed one-minute window can admit up to twice the cap across a boundary (10 checks at the end of one window and 10 at the start of the next); accepted for v1.
- Consequences: On Render the header stays off until a deploy-day test shows a forged value is overwritten; until then all visitors share the proxy's bucket (10 checks a minute in total), which fails closed. uvicorn's `FORWARDED_ALLOW_IPS` stays at its default. An abandoned lookup thread keeps running until the OS resolver gives up, but anyio frees its limiter slot on cancel, so the 40-thread limit does not bound it; the per-client and service rate limits do (about one stuck thread per check at worst), which is accepted for v1.

### ADR-022: Combined reasons, wrong-ending names and established domains
- Status: Accepted by the owner on 2026-11-29 (catch-more round, plan approved in session).
- Context: The verdict took the strongest single finding, so a brand name on a domain registered days ago was only "Be careful". Wrong-ending squats (`paypal.xyz`) were a known miss with 0% caught on the made lookalikes. Four legitimate service names in the Tranco top 400 (`google-analytics.com` and others) and about 2% of Tranco ranks 5,001-10,000 (`carmax.com`) were false alarms.
- Decision: (a) FR-11 amended: a brand finding plus a context finding from another check, about the same registrable domain, adds one strong `combined` reason naming both. `Finding` gains an optional `about` (registrable domain). `combine()` is unchanged; a pure `stack()` runs before it. (b) `wrong_ending` (medium): the registrable name equals a curated brand name and the domain is neither official nor established. (c) Established domains: a registrable domain in the Tranco top 10,000 gives no name-check finding. Free-hosting hosts are unaffected because their registrable domain sits under a private suffix. (d) Typo targets: curated brands plus the Tranco top 1,000 (was 5,000); same-look checks keep 5,000. (e) Tranco is downloaded at 20,000 rows; false alarms are measured on ranks 10,001-20,000, which the established list does not cover, so the measurement is not circular.
- Alternatives: A weighted score, rejected: FR-11 stays a rule a reader can follow. Per-name allow entries for the four false alarms, rejected: it fixes four names, not the class.
- Consequences: A lookalike that reaches the Tranco top 10,000 is no longer flagged by name; the blocklist and security DNS still see it. A brand's real site on an ending not in `brands.json` and outside the top 10,000 gets "Be careful".

### ADR-023: Security DNS lookup (check 15)
- Status: Accepted by the owner on 2026-11-29.
- Context: URLhaus lists malware URLs, so the live service had no phishing list. Cloudflare's 1.1.1.1 for Families (security resolver, `security.cloudflare-dns.com`) blocks domains linked to malware and phishing. Checked on 2026-11-29: its JSON DNS-over-HTTPS endpoint answers `phishing.testcategory.com` with `0.0.0.0` and the comment `EDE(16): Censored`, while the unfiltered resolver answers real addresses; a missing name answers status 3.
- Decision: New module `app/check/secdns.py`. One GET to the fixed URL `https://security.cloudflare-dns.com/dns-query?name=<host>&type=A` with `Accept: application/dns-json`, `trust_env=False`, no cookies, 2 s limit, run in the same `gather` as RDAP and URLhaus for the typed and final host. Blocked means an `A` answer of `0.0.0.0` together with an `EDE(` comment; `0.0.0.0` alone (some parked names use it) is not a block. Only the host name leaves the service. Logged: host and outcome.
- Alternatives: Quad9, rejected: its block signal is a plain NXDOMAIN, which cannot be told apart from a missing name without a second lookup. Google Safe Browsing, rejected (ADR-020).
- Consequences: The footer privacy line names Cloudflare as receiving the host name. The URL is a constant, never taken from the request, so it adds no request-forgery surface. Cloudflare does not say which category blocked a name, so the reason says "malware or phishing".

### ADR-024: Static page read (FR-31), phase 2
- Status: Accepted by the owner on 2026-11-29 as phase 2 of the catch-more round; `reviewer-critical` on the `trace.py` diff before merge. Supersedes the "version one keeps FR-16 unchanged" part of ADR-020.
- Decision: On the final hop only, when the status is 200 and the content type is `text/html`: the request carries `Accept-Encoding: identity`; a response that is still compressed is not read (no decompression); at most 64 KiB of raw bytes are read within the remaining 10 s chain budget and at most 2 s. Every FR-16 guard stays. A pure module `app/check/page.py` parses the bytes with the standard library `html.parser`, never executing anything, and returns the title (at most 120 characters), whether a password field exists, form action hosts, a meta-refresh target and pasted-command ("ClickFix") wording. The title and body are never logged; logs carry the byte count and booleans. `PAGE_READ` in `app/config.py` turns it off.
- Consequences: Pages built by script stay invisible. The meta-refresh target gets the name checks like the inner link and is never fetched.
- Amended 2026-11-29 (owner decision): the findings get a 16th `checks` item, `page` ("Page read"), so a page that was not read shows as `not_run` with its reason. Strengths: ClickFix strong; a brand in the title medium (brand family, stacks); a password field a note that stacks with a brand signal; a form posting to another site medium only with a password field. Every hop sends `Accept-Encoding: identity`. `Destination.screen` describes the page. Plan: `docs/TASK.md` item 8.
- Amended 2026-11-29 (owner decision, option A): the read also stops after 256 KiB off the socket (`PAGE_MAX_WIRE_BYTES`), counting chunk sizes and chunk-extension padding that the HTTP parser drops and the 64 KiB page cap never sees. It wraps httpcore 1.0's `network_stream.read` on that one response, so httpcore is pinned in `requirements.txt`; `test_chunk_padding_counts_toward_a_wire_cap` fails if an upgrade breaks it. Measured: a padding attack went from about 2 GB in 2 s to about 1 MB in 0.03 s.

## Open questions
Confirm while building (from the plan's "Confirm while building" list and this document):
- Risky-action URL patterns (FR-27): verified against provider documentation on Fri Nov 21 and recorded with sources.
- Closed 2026-11-29: the owner approved the sixteen-row result board (Security DNS, Page read) with the destination line and its screen line (`docs/design/v4/`).
- Render free instance size: "512 MB RAM, 0.1 CPU" is not read from Render.
- Memory under 150 MB RSS and the 8 KB per check outbound figure are estimates.
- That a wrong `sni_hostname` makes certificate verification fail (live test, Thursday).
- Reading the certificate through the response's `network_stream` extension.
- Resolved in ADR-021: every IPv6 address is refused without unwrapping, so `::ffff:127.0.0.1` never reaches an `is_global` test.
- The client address header on Render (plan says `CF-Connecting-IP`; Render's docs do not name one). Check header names only, after deploy.
- Exact keys of `render.yaml`; Render log retention on the free plan; whether a failed build keeps the old deploy running.
- Outbound bandwidth allowance and build minutes on Render free are not stated on the page the plan read.
- Confusables version: resolved on build day. The newest release is 18.0.0 and `scripts/fetch_data.py` pins it by SHA-256 (the plan said 17.0.0).
- Tranco list id for the day the data script is written.
- Whether the same-origin page needs any CORS setting.
- Hosting candidates if Render refuses the workload (Koyeb, Hugging Face Docker Space, Google Cloud Run): limits not read.

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-17 | First full draft of sections 0 to 10 from the plan, spec and owner answers | Design decided at kickoff; needed before any code |
| 2026-11-17 | Design review: ADR-011 (limiter behaviour at its caps) and ADR-015 (HSTS, repo scanning, no terms page) added; owner approved the architecture | Architecture gate |
| 2026-11-17 | Owner approved a scope change: ADR-016 (more data on the card), ADR-017 (measured results on the page), ADR-018 (wider test sets); `Hop` and `CheckResult` types, API table and threat model updated | Budget raised to 18 h |
| 2026-11-17 | Owner approved scope round 3: ADR-019 (four link-only checks, about 90 brands) and ADR-020 (static page read in iteration 2); `checks` now fourteen items (was ten), `link_signals.py` added to the structure and module table | Budget raised to 21 h, stop at 42 (was 18 h, stop at 36) |
| 2026-11-17 | ADR-021 added (async tracer with a hard wall-clock cap, guard ranges, IPv6 refused, limiter amendments to ADR-011); confusables 18.0.0 and the IPv6 unwrap open questions resolved | `reviewer-critical` findings on `trace.py` and `ratelimit.py` |
| 2026-11-29 | ADR-022 (combined reasons, wrong-ending names, established domains), ADR-023 (security DNS lookup), ADR-024 (static page read, phase 2) | Owner-approved catch-more round |
| 2026-11-29 | FR-36 destination line: `Destination` model, `CheckResult.destination`, `app/check/destination.py`; API table and CheckResult row updated | Owner-approved board v4 |
| 2026-11-29 | ADR-024 amended: 16th check `page`, finding strengths, `Accept-Encoding: identity` on every hop, `Destination.screen` | Owner decision on the page-read row |
| 2026-11-29 | ADR-024 built: API table and CheckResult row now sixteen `checks` and `destination.screen`; Check row lists all sixteen ids; sixteen-row board open question closed; FR-16 "headers only" line in the fetching summary updated | Item 8 done; owner approved the board |
