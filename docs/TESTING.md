# TESTING.md - linkcheck

## 1. Strategy
Tests first: write the test, watch it fail, then write the code. One test file per module under `tests/`, named after the module (`tests/test_skeleton.py`, `tests/test_trace_live.py` and so on).

| Level | Tool | What it covers | Where |
|---|---|---|---|
| Unit | pytest 9.2.0 | parse, psl, skeleton, brands, lookalike, verdict, rdap, urlhaus, trace address guard and chain logic (httpx `MockTransport` and a fake resolver) | `tests/test_<module>.py` |
| Real sockets | pytest + `tests/chain_server.py` on `127.0.0.1` | fixed redirect chain, cookies not replayed, huge body never read, hanging hop | `tests/` (relaxed address policy for this case only) |
| API | FastAPI `TestClient` | 200, 422 and 429 shapes, log line, response wording | `tests/` |
| Live | pytest, marker `network` | the pinning recipe against a real site | `tests/test_trace_live.py`, by hand only |
| Production-like | `/prod-test` | one local uvicorn process: flows, security, edge cases | run before release |

- Markers: `network` marks live tests; CI excludes them with `-m "not network"`. Async tests use the `anyio` marker; anyio is already installed with httpx, so no extra plugin.
- No database, so no integration level and no seed data.
- The address policy is a parameter of `trace()` with the strict rule as default. Tests pass a relaxed policy only for the local chain server. It never takes a value from a request.

## 2. Commands
Run from the repo folder. venv binaries only.
```bash
# first time
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python scripts/fetch_data.py

# one test, then the whole suite
.venv/bin/pytest -q -x --tb=short tests/test_skeleton.py
.venv/bin/pytest -q -m "not network"

# the pinning test, by hand, on a personal network
.venv/bin/pytest -q -m network tests/test_trace_live.py

# lint and format check
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```
Commands are from the plan (391-421) except the two ruff lines, which are the standard ruff invocations (unverified: nothing is installed yet).

## 3. What must have tests
| Module | Required cases |
|---|---|
| parse | `ftp://` and `javascript:` rejected. Credentials flagged for `https://microsoft.com@evil.example`. Address hosts flagged: `127.0.0.1`, `[::1]`, `2130706433`, `0x7f.1`. No scheme gets `https`. Upper-case host, trailing dot, surrounding angle brackets, a zero-width space. A bad `xn--` label. 2,049 characters rejected. |
| fetch_data (`tests/test_fetch_data.py`) | A changed checksum makes the script exit non-zero, using a local stand-in file and no network. The four target files and their pinned addresses are the ones in the build plan. (Row added 2026-11-17.) |
| psl | Every line of the official `test_psl.txt`, as a parametrised test. |
| skeleton | The five rows from the spec. `rnicrosoft`, Cyrillic `micrоsoft` and `paypa1` match. `g00gle` matches once case is folded last. `vvikipedia` does not match on skeleton alone. |
| brands (`tests/test_brands.py`) | The file loads. Each brand has at least one official domain. `shorteners()` returns a set holding `bit.ly`, `t.co`, `tinyurl.com`. `official_domains` returns a set. `well_known_names` is built from the top 5,000 of the Tranco file. (Row added 2026-11-17.) |
| lookalike | `vvikipedia` caught by the pair list. One typo and one neighbour swap caught for a name of 6 letters, not for one of 5. A label mixing Latin and Cyrillic. `microsoft.com.verify-account.xyz` and `microsoft-support.example` caught. `accounts.google.com`, `google.co.uk` and `microsoftonline.com` give no signal. |
| link_signals (`tests/test_link_signals.py`) | Tests first, from FR-27 to FR-30, with must-flag and must-not-flag rows. `risky_action`: a Discord app-authorization link, a Discord QR or remote-login link and a device-code sign-in link give a medium signal naming what approving does; a plain `discord.com/channels/...` link gives none; no request is made. `shared_hosting`: a host under `pages.dev` gives a Note, a brand name inside such a host gives a medium signal, a plain `github.io` project page gives no medium signal, a suffix from `shared_hosts` behaves the same. `download`: `.exe` and `.pdf.exe` paths and a hop with `Content-Disposition: attachment` or `application/octet-stream` give a medium signal, `.pdf` gives none, no body is read. `nested_link`: an inner http(s) link after one round of percent-decoding is shown, name checks run once on the inner host and the finding is about the inner destination, an inner link to an official domain gives no signal, the inner link is never fetched, the log line holds the inner host only. (ADR-019.) |
| lookalike, case tables (`tests/test_lookalike_cases.py`) | About 70 lookalike rows that must be flagged and about 30 legitimate near-brand names that must give no signal (keeping `accounts.google.com`, `google.co.uk`, `microsoftonline.com`). A separate "known misses" table of rows the fourteen checks cannot catch by design, each marked `xfail(strict=True)` with the reason; the rows are listed in the README limits. The five spec rows are inside the tables. Rows live in the test module, not in `.csv` files. Claude drafts the rows; the owner reviews them. (ADR-018, FR-26.) |
| trace, address guard | Rejected: `127.0.0.1`, `10.0.0.5`, `169.254.169.254`, `::1`, `::ffff:127.0.0.1`, `2130706433`. A name resolving to one public and one private address is rejected. Wider matrix of about 30 address forms in `tests/test_trace.py`: octal `0177.0.0.1`, hex, short forms such as `127.1`, `0.0.0.0`, carrier NAT `100.64.0.0/10`, link-local, multicast, broadcast, IPv4-mapped and NAT64 `64:ff9b::` IPv6. Lands with T10 and T12 under `reviewer-critical`. |
| trace, chain logic | Public host redirecting to a private one stops there. A loop stops. The ninth hop stops. A relative `Location` is followed. `Location: javascript:...` stops with a note. A `3xx` with no `Location` stops. Port 8080 refused. The `Host` header carries the name while the request goes to the address. A fake resolver that answers public first and private second: the connection goes to the address that was validated. Each hop returns `status`, `elapsed_ms` and `flags` (`https_to_http`, `new_site`); a blocked or unfetched hop has null `status` and `elapsed_ms`; no response header or body is on the result (ADR-016). |
| trace, real sockets | A fixed three-hop chain is reported in order. A `Set-Cookie` on hop 1 is not sent back on hop 2. A 50 MB body is never read. A hop that hangs ends at the time limit. |
| trace, live (`network`) | A real site reached by its address with the right `sni_hostname` verifies; the same address with a wrong `sni_hostname` fails. Run by hand first on Thu Nov 20, before anything is built on the recipe. |
| trace, certificate (`tests/test_trace.py`) | Issuer and start date present when the certificate verifies, and `cert_age_days` computed from the start date. No second connection is opened. A certificate that does not verify ends the chain with "the certificate did not verify". The verdict is unchanged. The method (live, local TLS server or stored fixture) is the owner's call in the `trace.py` note. (Row added 2026-11-17.) |
| rdap | A stored registry answer gives the date. `404`, `429` and a timeout give "age unknown". The second call for the same domain makes no request. `domain_age_days` is a number, or `None` when unknown. |
| urlhaus | `ok`, `no_results` and `invalid_host` answers. No key: skipped, with the sentence for the card. The key never appears in a log line. |
| verdict | One strong signal. One medium. None. Strong and medium together. |
| ratelimit | One test per cap: the eleventh check from one client in a minute, the sixty-first check for the service, the eleventh running at once. Each answers `429` with `Retry-After`. A client over its own limit does not use up service slots. The table never holds more than 60 clients and is dropped when the window rolls over. A missing client-address header falls back to the socket address. (Added by the design review, ARCHITECTURE ADR-011.) |
| logs (`tests/test_logs.py`) | A log line holds host, verdict, signals fired, duration and `request_id`. It holds no path or query for a link that has both. The key never appears. The access log is off (checked with the API tests). (Row added 2026-11-17.) |
| evaluation scripts | `make_lookalikes.py`: each of the about 14 techniques is counted, and two runs on the same input give the same lookalikes. `eval_names.py`: ranks 10,001-20,000 (held out, outside the established-domain skip list) give the false-alarm figure, ranks 1-5,000 and 5,001-10,000 are shown for reference, and catch rate is reported per technique. `eval_speed.py`: the median and 95th-percentile calculation on a fixture. Run on the real files for the dated outputs. (Rows added 2026-11-17.) |
| API | See section 7. |
| page | One check by hand on a phone, and one automated check that a hop address containing `<script>` shows as text. The key figures row, hop details and sixteen-check list render from a stored response, and the highlighted registrable domain is plain text (ADR-016). The "How well it works" numbers equal the dated `eval_out` files, the section holds no script, and the page makes no third-party request (ADR-017, T26). |
| Any bug fix | A regression test that fails before the fix. |

The five extra input kinds the spec does not mention, and where they are covered:
1. Links that do something when visited once: the tick box and the warning line (static copy, manual check).
2. Links pasted without a scheme, or wrapped in chat punctuation: the parse cases.
3. Legitimate names close to a brand, or belonging to it: the "no signal" cases in lookalike.
4. Sites that are down, slow or on an odd port: every such case returns `200` with a partial card, never `500`.
5. Redirects to something that is not a web address: the chain-logic cases.

**Deploy gate:** all request-forgery tests (address guard with the wider matrix, chain logic with the resolver-switch test, real sockets, plus the live pinning test run once by hand) and the lookalike case tables (`tests/test_lookalike_cases.py`) must be green before deploy. The case tables replace the five-row minimum as the lookalike half of the gate; the five spec rows (including the two that failed on Nov 16) stay inside them and in `tests/test_skeleton.py`. Known-miss rows stay `xfail(strict=True)`; a known miss that starts to be caught fails the suite and is moved to the flagged table on purpose.

## 4. Edge-case categories (same as `/prod-test`)
Every feature considers these. P0 cases get automated tests. Auth, tenancy, concurrency of edits, lifecycle and AI categories from the template do not apply (no accounts, no storage, no LLM).

| Category | Examples for linkcheck |
|---|---|
| Input and validation | empty, 2,048 and 2,049 characters, unicode and emoji, zero-width characters, no scheme, chat punctuation, `xn--` labels that fail to decode, `ftp:`/`javascript:`, wrong JSON types, extra fields |
| Boundaries and volume | 0 / 1 / 8 / 9 hops, redirect loop, 10th request in a minute, 11th, 11 running at once |
| Concurrency | simultaneous checks against the 10-at-once cap, two checks for the same domain hitting the RDAP cache |
| Time | 3 s lookups, 10 s chain limit, cache expiry at 24 h, registered under 30 days boundary |
| External failures | RDAP `404`/`429`/timeout, URLhaus down or no key, site down, slow or on an odd port, certificate that does not verify. Result is `200` with a line in `not_checked`, never `500`. |
| Request forgery | every address form in section 3 and the SECURITY.md threat model |
| UI states | loading, error, first check after sleep (about a minute), mobile, keyboard only, dark and light colour scheme |

## 5. Test data
- No database and no seed file. Lists load from `data/` (downloaded by `scripts/fetch_data.py`; `data/brands.json` is committed).
- Tests create their own state and never depend on order. Network-free by default.
- Never use production data or real keys in tests. `URLHAUS_AUTH_KEY` is not needed for the suite; tests use stored answers.
- Phishing-feed snapshots (OpenPhish, and a second list if its terms allow) stay outside the repo. OpenPhish is personal use only. The owner downloads them on a personal network before Sun Nov 23; agents never fetch them. The second list is Phishing.Database; its data-host terms are read before use. Name checks only, offline; no phishing page is ever fetched.
- Lookalike and near-brand case rows live in `tests/test_lookalike_cases.py`, not in `.csv` files (git-ignored). `make_lookalikes.py` is deterministic: no randomness, so two runs give the same set.

## 6. Quality bar
| Gate | Threshold |
|---|---|
| `ruff check` and `ruff format --check` | clean |
| `.venv/bin/pytest -q -m "not network"` | full suite, all pass, run once before declaring done |
| Request-forgery tests (wider matrix, resolver switch) and the lookalike case tables | all green before deploy; known-miss rows stay `xfail(strict=True)` |
| Review before merge | routine review; `reviewer-critical` for the tracer and the rate limiter |
| `/prod-test --quick` before release | 0 Critical, 0 High |
| Flaky tests | fixed or quarantined, never silently skipped |

Never lower a threshold, skip a test, or add `.only`/`.skip` to get to green. A coverage threshold is not set in the sources (see open questions).

## 7. API schema tests
FastAPI `TestClient` (no external schema fuzzer is used):
- `200` shape: `request_id`, `verdict`, `hops`, `final_host`, `registrable_domain`, `reasons`, `facts`, `not_checked`, and (ADR-016) `checks` and `duration_ms`.
- `checks` always holds exactly sixteen items with the ids `parse`, `skeleton`, `pairs`, `typo`, `mixed_scripts`, `brand_position`, `redirects`, `domain_age`, `certificate`, `blocklist`, `risky_action`, `shared_hosting`, `download`, `nested_link`, `security_dns`, `page`, and only the allowed statuses (`flagged`, `nothing_found`, `not_run`; `info` for `certificate` only). A `not_run` item has its reason in `detail` and the same reason is in `not_checked`.
- Each hop has `status`, `elapsed_ms` and `flags`; a blocked hop has null `status` and `elapsed_ms`. `facts` holds `domain_age_days` and `cert_age_days`.
- No response key carries a header or body of a fetched site.
- `422` for a bad link (not `http`/`https`, too long, no host), with `message` in plain words.
- `429` on the eleventh check in a minute, with `Retry-After`.
- `not_checked` is never empty.
- The word "safe" appears nowhere in a response.
- The log line holds the host and no path or query.
- Network failures return `200` with a partial card, never `500`.
- `GET /healthz` returns `{"ok": true}` once the lists are loaded.

## 8. Property-based tests
Not in v1. They would add the `hypothesis` package, which has not been vetted under the package rule (S3) for this project. Revisit if a parser bug slips past the hand-picked cases; vet the package first.

## 9. Rejected libraries
| Library | Reason | Use instead |
|---|---|---|
| `tldextract` | Pulls in requests, requests-file and filelock, and by default downloads the suffix list at run time. | Own loader in `app/check/psl.py` |
| `publicsuffixlist` | Sound (no dependencies, MPL-2.0) but not needed. Kept as the fallback if the own loader fails the official `test_psl.txt` vectors. | Own loader |
| `slowapi` | Brings the `limits` package for what about 25 lines do on a single instance. | `app/ratelimit.py` (in-memory) |
| `diskcache` | Unmaintained since 2023; pickle-deserialization advisory GHSA-w8v5-vhqr-4h9v. | `functools.cache` or a dict with expiry (the RDAP cache) |

## 10. `/prod-test`
Run before every release. There is no database, so the isolated stack is one uvicorn process on a free local port with the data files loaded:
```bash
lsof -i :8000            # no output means the port is free
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```
Never point `/prod-test` at the deployed Render service. Network-reaching checks use a personal network, and the request-forgery probes use the local chain server, not real internal addresses.

## Open questions
- No coverage threshold is stated in the plan. Set one or leave to the per-module case lists.
- Tests for the service-wide cap (60 a minute) and the 10-at-once cap were not in the plan's table. Added to section 3 by the design review; they land with `ratelimit.py` (Sat Nov 22) once ADR-011 is approved.
- A test of the client-address header choice (`CF-Connecting-IP`) depends on the deploy-day check.
- Ruff config: settled in CODE_STYLE.md section 1 (`ruff.toml`).
- Second phishing list: Phishing.Database, chosen by the owner on 2026-11-17; its data-host terms are not read yet. Until they are, no test or script depends on it.
- The owner has not yet reviewed the drafted rows of the case tables (they are drafted on Wed Nov 19, T07).

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-17 | Filled from the build plan test section and spec-answers; removed Supabase, Playwright and schemathesis sections | Replace the SaaS template with the linkcheck decisions |
| 2026-11-17 | Rows added to section 3 for `fetch_data.py`, `brands.py`, the certificate read, `logs.py` and the evaluation scripts; case tables, wider address matrix, resolver-switch test and ten-check API cases added; deploy gate now uses the case tables; second phishing list noted | Owner gate answers and ADR-016 to ADR-018 |
| 2026-11-17 | Row added to section 3 for `link_signals.py`; check count in the case tables, page row and API schema test changed from ten to fourteen. Nothing else loosened. | Owner-approved scope round 3 (ADR-019) |
| 2026-11-29 | Section 3: `eval_names.py` reports the held-out band 10,001-20,000 as the false-alarm figure; page row and section 7 now fifteen checks with `security_dns`. Nothing loosened. Written at the owner's direction (decisions of 2026-11-29). | Catch-more task (ADR-022, ADR-023) |
| 2026-11-29 | Page row and section 7 now sixteen checks with `page` added after `security_dns`. Nothing loosened. Written at the owner's direction (sixteenth row chosen and board approved 2026-11-29). | Item 8, static page read (ADR-024) |
