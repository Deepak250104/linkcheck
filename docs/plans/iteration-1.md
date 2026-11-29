# linkcheck - Iteration 1 coding plan (Nov 18-23 2026)

> For agentic workers: implement task by task, in the order below. Tick a task only after its verify step ran and its review level is met. Never start a module task before the owner's design note exists (section "Module protocol").

| Field | Value |
|---|---|
| Status | Approved by the owner on 2026-11-17 (coding-plan gate), with the scope change of the same day: budget 18 h, ADR-016 to ADR-018, T26; then scope round 3 of the same day: budget 21 h, ADR-019, ADR-020, T27. The page design was approved the same day (direction A, `docs/design/v2/`). |
| Goal | The thinnest end-to-end slice: a public page and `POST /api/check` that give a plain-word verdict, deployed free, with measured evaluation and a README. |
| Window | Tue Nov 18 to Sun Nov 23 2026. The plan's day-by-day schedule is unchanged; day budgets were raised on 2026-11-17. 19 hours of build after Day 0 (Day 0, Mon Nov 17, 2 h, is outside this iteration; total budget 21 h, stop at 42 h). |
| Spec | [PRD.md](../PRD.md) section 4 (FR-01..FR-26) and section 7 (US-00..US-27); [ARCHITECTURE.md](../ARCHITECTURE.md); [SECURITY.md](../SECURITY.md); [TESTING.md](../TESTING.md); [CODE_STYLE.md](../CODE_STYLE.md); [spec-answers.md](../spec-answers.md) |
| Build plan | The owner's private build plan and build spec (not in this repo); summarised in [spec-answers.md](../spec-answers.md) |

## Global constraints
- Python 3.14 only; pinned with `==`; versions from ARCHITECTURE "Tech stack" (fastapi 0.163.1, uvicorn 0.54.0, httpx 0.28.1, idna 3.20, structlog 26.1.0; dev: pytest 9.2.0, ruff 0.17.5). Not read from code yet: confirm while building.
- No new package without the S3 vetting (CODE_STYLE section 4). Rejected: tldextract, publicsuffixlist (fallback only), slowapi, diskcache (TESTING section 9).
- Venv binaries only (`.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/ruff`, `.venv/bin/uvicorn`). Ruff config per CODE_STYLE section 1.
- Tests first: write the test, watch it fail, then write the code. One test file per module.
- The word "safe" is never a verdict (FR-22). The full link is never logged (FR-19). Redirects are never followed by the client (FR-16). The address policy is never taken from a request (CODE_STYLE section 5).
- No push, no remote, no deploy without the owner's go-ahead (spec-answers, question 1).
- Do not change `app/check/trace.py` or `app/ratelimit.py` without a written plan, an ADR and `reviewer-critical` (ARCHITECTURE "Do not change without review").

## Module protocol (every module task)
A module task is one that creates or changes a source file listed in ARCHITECTURE "Project structure" (including the scripts and the page). Three steps, in this order. Agents never skip step 1 and never write the note for the owner.

| Step | Who | What | Gate |
|---|---|---|---|
| 1. Design note | Owner | 5-10 lines in the owner's words: what the module does, its inputs and outputs, the main decision and why. Notes live in `docs/design-notes/<module>.md`, committed (decided 2026-11-17, open question 1); the page's note is `docs/design-notes/page.md`. One note per module file; a later task on the same file adds a short section. | The agent checks the note exists and stops if it does not. |
| 2. Tests, then code | Claude Code (model per task) | Write the listed tests, run them and watch them fail, write the code, run the targeted test, then ruff. | Targeted test green, ruff clean. |
| 3. Quiz | Owner, without notes | Answers the spec's quiz question(s) mapped to the day (table below). Wrong answers go to the owner's AI Practice Log (build plan, schedule). | Owner self-report (PRD section 2). |

| Day | Quiz (Build Spec lines 160-167) | Attached to |
|---|---|---|
| Tue Nov 18 | Q3: why `microsoft` and `rnicrosoft` share a skeleton | T05 |
| Wed Nov 19 | Q4: a legitimate site flagged by the typo check | T07 |
| Thu Nov 20 | Q1: why resolve the host yourself; Q2: what attack connecting to the validated address prevents | T12 |
| Fri Nov 21 | none | |
| Sat Nov 22 | Q5: why the full link is never logged | T17 |
| Sun Nov 23 | Q6: what this checker cannot see | T25 |

Other module tasks on a quiz day say "quiz: on Tn".

Tooling at project scope (installed 2026-11-17 in `.claude/settings.json` and `.claude/hooks/linkcheck_hooks.py`): a PreToolUse guard that blocks writing a module under `app/` or `scripts/` while its design note is missing (`app/config.py` and `__init__.py` are exempt) and reminds about `reviewer-critical` on `app/check/trace.py` and `app/ratelimit.py`; a PostToolUse ruff format and check on edited `.py` files; a permission allowlist for `.venv/bin/pytest`, `.venv/bin/ruff` and the two offline scripts `make_lookalikes.py` and `eval_names.py`. The guard backs step 1; it does not replace the owner's note.

## Review levels and models
- Routine: `reviewer` before merge (one review per task or per day's batch; the owner decides the batching).
- Critical: `reviewer-critical` for the tracer and the rate limiter (TESTING section 6).
- Model: Sonnet for edits, tests and docs. Opus for `app/check/trace.py` (T10, T12, T15) and `app/ratelimit.py` (T18).
- Before each merge: `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`, then `.venv/bin/pytest -q -m "not network"` once, then the review (TESTING sections 2 and 6).

## Blockers from the owner
| Blocker | Blocks | Source |
|---|---|---|
| Owner approves the Penpot design. Done on 2026-11-17: direction A, seven boards in `docs/design/v2/`, spec in DESIGN_SYSTEM.md. | nothing now (T20 still needs the owner's `docs/design-notes/page.md`) | PRD US-00, DESIGN_SYSTEM header |
| Owner's design note for each module | that module's task | Module protocol |
| Owner runs the live pinning test by hand and records the result | T10, T12, T15 (all tracer code) | PRD US-11 |
| URLhaus Auth-Key | the live blocklist lookup in T22 only (T14 runs on stored answers) | PRD section 6 |
| Render account | T22 | PRD section 6 |
| GitHub account | T22 (remote, push, Dependabot, secret scanning) | PRD section 6 |
| Owner's go-ahead for anything public (remote, push, deploy) | T22 | spec-answers question 1; US-23(6) |
| OpenPhish community feed snapshot: the owner downloads it on a personal network before Sun Nov 23, outside the repo; agents never fetch it | the phishing set in T23 | PRD US-24(5); open question 6 |
| Second phishing list: Phishing.Database, chosen by the owner; its data-host terms are read on or before Sun Nov 23; the owner downloads it on a personal network, outside the repo, only if the terms allow | the second sample in T23 (skipped with a README note if not allowed) | PRD FR-26, ARCHITECTURE ADR-018 |

## Tasks
Time budget per day (raised by the owner on 2026-11-17 from 2.5, 2.5, 3, 1.5, 1.5, 2 = 13 h, then from 2.5, 3.25, 3.5, 1.5, 2.5, 2.75 = 16 h in scope round 3): Tue 2.5 h, Wed 4.25 h, Thu 3.5 h, Fri 3.0 h, Sat 2.5 h, Sun 3.25 h = 19 h. Total budget 21 h including Day 0 (2 h); at 42 h, stop and list blockers. Per-task hours are not in the sources and are not set here. Days stay as planned; T17, T18 and T21 may be pulled into any earlier day that ends under budget. At 2x a day's budget, stop and report (AGENTS.md).

### Tuesday Nov 18 (2.5 h): repo, data, parse, suffix list, skeleton

**T01 Repo files**
- Day: Tue. Module task: no (scaffold, no logic).
- Create: `.python-version` (`3.14`), `requirements.txt`, `requirements-dev.txt`, `ruff.toml`, `LICENSE` (MIT), `.env.example` (names only: `URLHAUS_AUTH_KEY`), `app/config.py` (limits and timeouts as constants from FR-16 and FR-18; the environment read for the key lands in T14), `pytest.ini` (registers the `network` marker; open question 3). `.gitignore` already carries `!.env.example` (added at kickoff, open question 2).
- Tests first: none (no logic). Check: `.venv/bin/ruff check .` and `.venv/bin/ruff format --check .` clean; `uv venv` and `uv pip install` commands from TESTING section 2 run (checked 2026-11-17: uv is installed and Python 3.14.6 is at `/usr/local/bin/python3.14`; the commands themselves have not been run).
- Acceptance: US-04(2) downloaded files are git-ignored (already in `.gitignore`: `data/*` except `brands.json`); US-00(2) the doc set exists before app code; FR-23. `.env.example` holds names only (SECURITY section 1).
- Depends on: none. Model: Sonnet. Review: routine.

**T02 `scripts/fetch_data.py`**
- Day: Tue. Module task: yes.
- Create: `scripts/fetch_data.py`, `tests/test_fetch_data.py` (row added to TESTING section 3; open question 4).
- Tests first: a changed checksum makes the script exit non-zero (use a local stand-in file, no network); the four target files and their pinned addresses are the ones in the build plan (lines 315-320).
- Acceptance: US-04(1) SHA-256 mismatch fails the build; US-04(3) the Tranco list id and the newest released confusables version are recorded (look both up on Tue Nov 18); FR-23. Downloads: confusables, Public Suffix List, `test_psl.txt`, Tranco top 10,000.
- Depends on: T01. Model: Sonnet. Review: routine. Quiz: on T05.

**T03 `app/check/parse.py`**
- Day: Tue. Module task: yes.
- Create: `app/check/parse.py`, `tests/test_parse.py`. Also defines `ParsedLink` and `InvalidLink`. The shared types live in `app/check/types.py` (decided 2026-11-17, open question 5); the owner confirms this in the Tuesday parse note.
- Tests first (TESTING section 3, parse): `ftp://` and `javascript:` rejected; credentials flagged for `https://microsoft.com@evil.example`; address hosts flagged: `127.0.0.1`, `[::1]`, `2130706433`, `0x7f.1`; no scheme gets `https` with `assumed_scheme` set; upper-case host, trailing dot, angle brackets, zero-width space; a bad `xn--` label flagged, not a crash; 2,049 characters rejected.
- Acceptance: US-01(1)-(7); FR-01, FR-14.
- Depends on: T01. Model: Sonnet. Review: routine. Quiz: on T05.

**T04 `app/check/psl.py`**
- Day: Tue. Module task: yes.
- Create: `app/check/psl.py`, `tests/test_psl.py`.
- Tests first: every line of the official `test_psl.txt` as a parametrised test (needs the file from T02); `login.example.co.uk` gives `example.co.uk`; an address or a bare suffix gives `None`; the loader also keeps whether the matched suffix came from the ICANN or the private section (a flag for `shared_hosting`, ADR-019; for example `pages.dev` is private, `co.uk` is ICANN).
- Acceptance: US-02(1)-(3); FR-01. If the loader fails the vectors, `publicsuffixlist` is the fallback (ADR-001) and needs S3 vetting first.
- Depends on: T01, T02. Model: Sonnet. Review: routine. Quiz: on T05.

**T05 `app/check/skeleton.py`**
- Day: Tue. Module task: yes.
- Create: `app/check/skeleton.py`, `tests/test_skeleton.py`.
- Tests first: the five spec rows: `rnicrosoft`, Cyrillic `micrоsoft` and `paypa1` match their brands by skeleton; `g00gle` matches once case is folded last; `vvikipedia` does not match on skeleton alone.
- Acceptance: US-03(1)-(3); FR-02 (the strong-signal wrapper, US-03(4), lands in T07); US-04 confusables file in use.
- Depends on: T01, T02. Model: Sonnet. Review: routine. Quiz: Q3 (owner, without notes).

### Wednesday Nov 19 (4.25 h): brands, checks 2 to 6, verdict

**T06 `data/brands.json` and `app/check/brands.py`**
- Day: Wed. Module task: yes (design note covers the file and the loader).
- Create: `data/brands.json` (about 90 brands: the original set plus four groups, gaming and chat; banks, India and US; delivery, post and tolls; crypto wallets and exchanges, with official domains taken from each brand's own site on the build day, a shortener list and an optional `shared_hosts` list; hand-made, committed; ADR-019), `app/check/brands.py` (`well_known_names()`, `official_domains(brand)`), `tests/test_brands.py` (row added to TESTING section 3; open question 4), and the accessor `brands.shorteners() -> set[str]` (decided 2026-11-17, open question 7; the owner confirms it in the Wednesday note).
- Tests first: the file loads; each brand has at least one official domain; the shortener list holds `bit.ly`, `t.co`, `tinyurl.com`; `official_domains` returns a set; `well_known_names` is built from the top 5,000 of the Tranco file.
- Acceptance: US-10(1)-(2) (the README statement, US-10(3), lands in T25). `shorteners()` returns a set and holds `bit.ly`, `t.co`, `tinyurl.com`.
- Depends on: T01, T02. Model: Sonnet. Review: routine. Quiz: on T07.

**T07 `app/check/lookalike.py`**
- Day: Wed. Module task: yes.
- Create: `app/check/lookalike.py` (`name_signals(host_unicode, host_ascii) -> list[Signal]`, checks 2 to 6), `tests/test_lookalike.py`, and `tests/test_lookalike_cases.py` (ADR-018, FR-26): about 70 lookalike rows that must be flagged and about 30 legitimate near-brand names that must give no signal (keeping `accounts.google.com`, `google.co.uk`, `microsoftonline.com`), plus a separate "known misses" table marked `xfail(strict=True)` with the reason for each row, to be listed in the README limits (T25). Rows live in the test module, not in `.csv` files. Claude drafts the rows; the owner reviews them.
- Tests first (TESTING section 3, lookalike, plus the five lookalike rows): `vvikipedia` caught by the pair list as strong; one typo and one neighbour swap caught for a 6-letter name, not a 5-letter one (medium); a label mixing Latin and Cyrillic (medium); `microsoft.com.verify-account.xyz` and `microsoft-support.example` flagged; `accounts.google.com`, `google.co.uk`, `microsoftonline.com` give no signal; `rnicrosoft`, Cyrillic `micrоsoft`, `paypa1`, `g00gle` give a strong signal.
- Acceptance: US-03(4), US-05, US-06, US-07, US-08; FR-02..FR-06. The five lookalike rows (including the two that failed on Nov 16) stay in `tests/test_skeleton.py` and `tests/test_lookalike.py` and inside the case tables; the case tables are the lookalike half of the deploy gate (TESTING section 3, US-27). Owner review of the drafted rows is part of done.
- Depends on: T03, T04, T05, T06. Model: Sonnet. Review: routine. Quiz: Q4 (owner, without notes).

**T08 `app/check/verdict.py`**
- Day: Wed. Module task: yes.
- Create: `app/check/verdict.py` (`decide(signals) -> Verdict`), `tests/test_verdict.py`.
- Signal strengths for checks 11 to 14 (ADR-019): `risky_action` medium, never strong; `shared_hosting` a Note on its own and medium when a well-known brand name is in the host; `download` medium; `nested_link` informational on its own. The inner-host findings keep the strength of the name check that fired.
- Tests first: one strong gives `likely_scam`; one medium gives `be_careful`; none gives `no_warning_signs`; strong plus medium gives `likely_scam`; each reason is a plain sentence; no verdict text contains the word "safe".
- Acceptance: US-09(1)-(5); FR-11, FR-22 (verdict part). Display texts: "Likely a scam", "Be careful", "No warning signs found".
- Depends on: T01 and `Signal` in `app/check/types.py` (open question 5, decided). Model: Sonnet. Review: routine. Quiz: on T07.

### Thursday Nov 20 (3.5 h): live pinning test first, then the tracer

**T09 Live pinning test (owner runs it by hand)**
- Day: Thu, first thing. Module task: no (test only; the result is the gate).
- Create: `tests/test_trace_live.py`, marker `network` (written by Claude Code, Sonnet; no tracer code).
- Tests first: a real site reached by its address with the right `sni_hostname` verifies; the same address with a wrong `sni_hostname` fails. The test uses httpx directly, so it needs no `trace.py`.
- Run by the owner on a personal network: `cd` to the repo, then `.venv/bin/pytest -q -m network tests/test_trace_live.py`. Owner records the result (pass or fail) in `docs/TASK.md` notes.
- Acceptance: US-11(1)-(3); ADR-004. If it fails, stop: no tracer code; escalate to `architect` for the alternative (custom transport, ADR-004) before anything else (process step, not in the sources).
- Depends on: T01. Model: Sonnet. Review: routine. Blocks: T10, T12, T15.

**T10 `app/check/trace.py`, part 1: address guard**
- Day: Thu. Module task: yes (one note for `trace.py`, written by the owner after the T09 result; T12 and T15 add sections).
- Create: `app/check/trace.py` (`is_public(address)`, `resolve_public(host, port)`), `tests/test_trace.py` (guard cases).
- Tests first: rejected `127.0.0.1`, `10.0.0.5`, `169.254.169.254`, `::1`, `::ffff:127.0.0.1`, `2130706433`; a name resolving to one public and one private address is rejected; the blocked-address sentence is the fixed one; the policy is a parameter with the strict default. Wider matrix (ADR-018, FR-26): about 30 address forms in `tests/test_trace.py`, adding octal `0177.0.0.1`, hex, short forms such as `127.1`, `0.0.0.0`, carrier NAT `100.64.0.0/10`, link-local, multicast, broadcast, IPv4-mapped and NAT64 `64:ff9b::` IPv6; plus a fake resolver that answers public first and private second, proving the connection goes to the address that was validated (the resolver-switch test; it needs the connect step from T12, so it lands with T12).
- Acceptance: US-12, US-27(3); FR-16 (resolve, `is_global`, IPv4 only), FR-17, FR-26.
- Depends on: T03, T09 (passed). Model: Opus. Review: `reviewer-critical`. Quiz: on T12.

**T11 `tests/chain_server.py`**
- Day: Thu. Module task: no (test fixture; the design note for `trace.py` covers how it is used).
- Create: `tests/chain_server.py`: a local server on `127.0.0.1` with a fixed three-hop chain, a `Set-Cookie` on hop 1, a 50 MB body, and a hop that hangs. Relaxed address policy applies to this fixture only (TESTING section 1).
- Tests first: none of its own; it is exercised by the real-socket tests in T12. Check: starts and answers the chain by hand (unverified until built).
- Acceptance: supports US-13(1), US-14(2)-(4).
- Depends on: T01. Model: Sonnet. Review: routine (reviewed with T12).

**T12 `app/check/trace.py`, part 2: the redirect tracer**
- Day: Thu. Module task: yes (same note as T10).
- Modify: `app/check/trace.py` (`trace(link, policy=strict) -> TraceResult`); create `tests/test_trace_sockets.py` and extend `tests/test_trace.py` (file names other than `test_trace_live.py` follow the `tests/test_trace*.py` pattern; open question 3).
- Tests first, chain logic (httpx `MockTransport`, fake resolver): a public host redirecting to a private one stops there; a loop stops; the ninth hop stops; a relative `Location` is followed; `Location: javascript:...` stops with a note; a `3xx` with no `Location` stops; port 8080 refused; the `Host` header carries the name while the request goes to the address; a shortener in the chain adds an informational note; the resolver-switch test from T10 (public answer first, private second, the connection goes to the validated address). Each hop returns `status` (code, or `None` if blocked or not fetched), `elapsed_ms` (`None` likewise) and `flags` (`https_to_http`, `new_site` when the registrable domain changed from the previous hop), with headers only (ADR-016): test a blocked hop has null status and elapsed time, an `https` to `http` hop is flagged, and no response header or body appears on the result. Real sockets (T11): a fixed three-hop chain is reported in order; a `Set-Cookie` on hop 1 is not sent on hop 2; a 50 MB body is never read; a hanging hop ends at the time limit.
- Acceptance: US-13(1)-(8), US-14(1)-(7), US-27(3); FR-07, FR-24 (hop fields), FR-26, FR-15 (no fetch when follow is off is checked in T16), FR-16, FR-17. `GET`, headers only, `follow_redirects` off, `trust_env=False`, 8 hops, 10 s chain, 3 s connect, 3 s read.
- Depends on: T06 (shorteners), T10, T11. Model: Opus. Review: `reviewer-critical` (US-14(7)). Quiz: Q1 and Q2 (owner, without notes).

### Friday Nov 21 (3.0 h): domain age, certificate, blocklist, link-only checks

**T13 `app/check/rdap.py`**
- Day: Fri. Module task: yes. Quiz: none.
- Create: `app/check/rdap.py` (`domain_age(domain) -> DomainAge`), `tests/test_rdap.py`.
- Tests first: a stored registry answer gives the date; `404`, `429` and a timeout give "age unknown" with a reason; the second call for the same domain makes no request; under 30 days is a medium signal stating the days (boundary at 30); cache holds at most 10,000 entries for 24 hours; `domain_age_days` is exposed as a number (or `None` when unknown) for T16.
- Acceptance: US-15(1)-(3); FR-08, FR-24 (`domain_age_days`). The `registered_on`, `age_days` and `domain_age_days` facts feed T16.
- Depends on: T04 (registrable domain), T08 or the shared `Signal` type. Model: Sonnet. Review: routine.

**T14 `app/check/urlhaus.py`**
- Day: Fri. Module task: yes. Quiz: none.
- Create: `app/check/urlhaus.py` (`host_listed(host) -> "listed" | "not_listed" | "unknown"`), `tests/test_urlhaus.py`; add the one environment read of `URLHAUS_AUTH_KEY` to `app/config.py`.
- Tests first: stored `ok` with a URL count above zero is listed; `no_results` and `invalid_host` are not listed; no key: skipped with the card sentence and the app still starts; the key never appears in captured log output; 3 s limit. Tests use stored answers; no key is needed (TESTING section 5).
- Acceptance: US-17(1)-(5); FR-10, FR-19 (key part). Not blocked by the owner's key: only the live lookup in T22 is.
- Depends on: T01, shared `Signal` type. Model: Sonnet. Review: routine.

**T15 `app/check/trace.py`, part 3: certificate read**
- Day: Fri. Module task: yes (the owner adds a short certificate section to the `trace.py` note first).
- Modify: `app/check/trace.py` (read issuer and start date from the last hop's own connection through the response `network_stream` extension); extend `tests/test_trace.py`.
- Tests first: TESTING section 3 now has a certificate row (open question 4, decided 2026-11-17), from US-16: issuer and start date present when the certificate verifies, and `cert_age_days` computed from the start date (ADR-016); no second connection is opened; a certificate that does not verify ends the chain with "the certificate did not verify"; the verdict is unchanged. Test method (live, local TLS server or stored fixture) is the owner's call in the note.
- Acceptance: US-16(1)-(4); FR-09, FR-24 (`cert_age_days`).
- Depends on: T12. Model: Opus. Review: `reviewer-critical`.

**T27 `app/check/link_signals.py`**
- Day: Fri. Module task: yes (owner note `docs/design-notes/link_signals.md`). Added in scope round 3 (ADR-019).
- First step: verify the risky-action URL patterns (FR-27) against each provider's own documentation (Discord app authorization and QR or remote login; Microsoft, Google and GitHub device-code pages) and record the source beside each pattern. A pattern that cannot be verified is not shipped. No request is sent to a provider.
- Create: `app/check/link_signals.py` (checks 11 to 14: `risky_action`, `shared_hosting`, `download`, `nested_link`), `tests/test_link_signals.py`.
- Tests first, from FR-27 to FR-30 (TESTING section 3, link_signals), with must-flag and must-not-flag rows: a plain `discord.com/channels/...` link and a plain `github.io` project page give no medium signal; an inner link to an official domain gives no signal; `.pdf.exe` and a `Content-Disposition: attachment` hop give a medium signal; the inner link is never fetched; logs carry the inner host only.
- Acceptance: US-39 to US-42; FR-27 to FR-30.
- Depends on: T03, T04, T06, T12 (hop headers for `download`). Model: Sonnet. Review: routine. Quiz: none.

### Saturday Nov 22 (2.5 h): service, logs, rate limit, API, page, CI, deploy

**T16 `app/check/service.py` and `app/schemas.py`**
- Day: Sat. Module task: yes. Quiz: on T17.
- Create: `app/check/service.py` (`check_link(raw, follow) -> CheckResult`), `app/schemas.py` (request model with `extra="forbid"`, response models), `tests/test_service.py`. It builds `checks` (always exactly fourteen items, ids in the ADR-016 order then `risky_action`, `shared_hosting`, `download`, `nested_link` (ADR-019), statuses `flagged`, `nothing_found`, `not_run`, and `info` for the certificate only) and `duration_ms`, and passes `domain_age_days` and `cert_age_days` into `facts`.
- Tests first: `checks` always has fourteen items with allowed statuses only; a skipped step gives `not_run` with its reason in `detail` and the same reason in `not_checked`; follow off makes the `redirects` and `certificate` items `not_run`; `duration_ms` is present; follow off makes no fetch and adds redirect tracing to `not_checked`; `not_checked` is never empty and holds the script line; a failed or skipped step adds a line and the result is still a 200-shaped result; a down, slow or odd-port site gives a partial result; name checks re-run on new registrable domains in the chain; age and blocklist run for the typed and final host only, at the same time; "safe" appears nowhere in the result.
- Acceptance: US-18(4)-(6) and (8) at service level; FR-12, FR-15, FR-22, FR-24; ADR-007, ADR-016.
- Depends on: T07, T08, T12, T13, T14, T15, T27. Model: Sonnet. Review: routine.

**T17 `app/logs.py`**
- Day: Sat. Module task: yes.
- Create: `app/logs.py` (structlog JSON lines, `request_id` middleware), `tests/test_logs.py` (row added to TESTING section 3; the log-line case is also in TESTING section 7 as an API test).
- Tests first: a log line holds host, verdict, signals fired, duration and `request_id`; it holds no path or query for a link that has both; the key never appears; the access log is off (checked in T19).
- Acceptance: US-20(1)-(3); FR-19.
- Depends on: T01. Model: Sonnet. Review: routine. Quiz: Q5 (owner, without notes).

**T18 `app/ratelimit.py`**
- Day: Sat. Module task: yes (design note must cover ADR-011's check order and table bound).
- Create: `app/ratelimit.py`, `tests/test_ratelimit.py`.
- Tests first (TESTING section 3, ratelimit): one test per cap (eleventh check from one client in a minute; sixty-first for the service; eleventh running at once), each `429` with `Retry-After`; a client over its own limit does not use service slots; the table never holds more than 60 clients and is dropped when the window rolls over; a missing client-address header falls back to the socket address.
- Acceptance: US-19(1)-(3), (4) at test level; FR-18; ADR-011.
- Depends on: T01. Model: Opus. Review: `reviewer-critical` (US-19(6)). Quiz: on T17.

**T19 `app/main.py`**
- Day: Sat. Module task: yes. Quiz: on T17.
- Create: `app/main.py` (routes `GET /`, `POST /api/check`, `GET /healthz`; loads lists at start; response headers; wires limiter and logs; uvicorn access log off in the start command), `tests/test_api.py`.
- Tests first (TESTING section 7): `200` shape; `422` for non-http(s), too long (2,049) and no host, with `message`; `429` on the eleventh check with `Retry-After`; `not_checked` never empty; "safe" absent from every response; log line holds host and no path or query; network failures return `200`, never `500`; `GET /healthz` returns `{"ok": true}` once lists are loaded; the four security headers present; the app starts with no `URLHAUS_AUTH_KEY`; new fields (ADR-016): `checks` is always present with exactly fourteen items and allowed statuses only, each hop has `status`, `elapsed_ms` and `flags`, a blocked hop has null `status` and `elapsed_ms`, `facts` holds `domain_age_days` and `cert_age_days`, and `duration_ms` is present.
- Acceptance: US-18(1)-(8), US-19(5), US-20(3); FR-13, FR-18, FR-22, FR-24.
- Depends on: T16, T17, T18. Model: Sonnet. Review: routine.

**T20 Page: `app/static/index.html`, `style.css`, `app.js`**
- Day: Sat. Module task: yes (design note on the script's behaviour; the Penpot approval is separate).
- Design approved by the owner on 2026-11-17 (direction A, `docs/design/v2/`, DESIGN_SYSTEM.md). Build to those boards and tokens: the tick-box row is 44 px high, long hosts wrap at 375 px, and the dark loading button uses the doc's `--off-fg` (DESIGN_SYSTEM open questions 3, 4 and 6). Page wording is the copy table in DESIGN_SYSTEM section 4.
- Page content added by ADR-016: a key figures row (domain age, certificate age, hops, check time), per-hop details (status code, time, flags), the fourteen-check list (ADR-019; labels "Risky action on a real site", "Free hosting or tunnel", "File download", "Link inside the link"), and the registrable domain highlighted inside the final host, all set with `textContent` only. The page's design note is `docs/design-notes/page.md`. The approved boards show ten rows: the owner must approve a redrawn result board with fourteen rows and the new reason texts before T20 starts.
- Create: `app/static/index.html`, `app/static/style.css`, `app/static/app.js`; page test file (name not set).
- Tests first: one automated check that a hop address containing script markup shows as text and nothing runs (open question 8: a pytest check that `app.js` never uses `innerHTML`, `insertAdjacentHTML` or `document.write`, plus one browser run through the Playwright MCP against the local server; no new package); one hand check on a phone; static copy present: the wake-up line, the one-time-link warning, the privacy line, the GitHub Issues contact, the repo link, "Not directed at children."; no cookies and no third-party requests; the key figures row, hop details and fourteen-check list render from a stored response, and the highlighted domain is plain text.
- Acceptance: US-21(1)-(7), US-22(1)-(6); FR-20, FR-21, FR-24 (page parts). All text set with `textContent`; links and hosts on the card are plain text.
- Depends on: T19 (to serve and to run the automated check), owner's Penpot approval, and the owner's approval of the redrawn fourteen-row result board. Model: Sonnet. Review: routine.

**T21 CI and `render.yaml`**
- Day: Sat. Module task: no (config files).
- Create: `.github/workflows/ci.yml` (ruff, then pytest with `-m "not network"`), `render.yaml` (runtime python, plan free, build `pip install -r requirements.txt && python scripts/fetch_data.py`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT --no-access-log`, health check `/healthz`, `URLHAUS_AUTH_KEY` set by hand). Exact `render.yaml` keys are unchecked (open question 9).
- Tests first: none (config). Check: the same ruff and pytest commands run locally; the workflow itself cannot be checked until the first push (blocked in T22).
- Acceptance: US-23(1), US-23(3); FR-23 (build step runs `fetch_data.py`).
- Depends on: T01, T02. Model: Sonnet. Review: routine.

**T22 Deploy and phone test**
- Day: Sat. Module task: no.
- BLOCKED on: GitHub account, Render account, URLhaus Auth-Key, and the owner's go-ahead for each public step (remote, push, deploy).
- Steps (each waits for the go-ahead): run gitleaks from the repo folder (TESTING/SECURITY command) before the first push; add the remote and push; turn on Dependabot alerts and secret scanning (ADR-015); create the Render service; set `URLHAUS_AUTH_KEY` in the dashboard; confirm the client-address header on Render (names only) and the `render.yaml` keys; owner runs `/prod-test --quick` locally (one uvicorn on `127.0.0.1:8000`, TESTING section 10); owner tests the live link from a phone, including the first check after sleep.
- Deploy gate before any of this: all request-forgery tests (including the wider matrix), the lookalike case tables (which hold the five spec rows) and the live pinning run (TESTING section 3).
- Tests: the gate above, `/prod-test --quick` (0 Critical, 0 High), and the manual phone test. If the confirmed header differs from `CF-Connecting-IP`, the limiter's header choice changes on a branch with a test (T18 stays under critical review).
- Acceptance: US-23(2), (4), (5), (6); US-19(4).
- Depends on: T19, T20, T21, owner blockers. Model: Sonnet. Review: routine; `reviewer-critical` if the limiter changes.

### Sunday Nov 23 (3.25 h): evaluation, page metrics, README, last quiz

**T23 `scripts/make_lookalikes.py` and `scripts/eval_names.py`**
- Day: Sun. Module task: yes.
- Create: `scripts/make_lookalikes.py`, `scripts/eval_names.py`; outputs go to `eval_out/` (git-ignored), dated.
- `make_lookalikes.py` covers about 14 techniques across about 90 brands (ADR-019), deterministic (no randomness): homoglyphs, `rn`/`m` and `vv`/`w` pairs, digit swaps, missing letter, extra letter, swapped neighbours, repeated letter, keyboard neighbours, hyphenation, brand as subdomain, brand plus keyword, wrong ending (TLD), punycode. `eval_names.py` reports catch rate per technique.
- Second phishing sample (ADR-018): one more offline list beside the OpenPhish snapshot, used only after its licence terms are read and recorded. Source: Phishing.Database (MIT licence, attribution), with its data-host terms read first; the lookup is on or before Sun Nov 23. The owner downloads it on a personal network, outside the repo. Name checks only, offline; no phishing page is ever fetched. If the terms do not allow it, skip it and say so in the README. Reported separately from OpenPhish, with its date.
- Tests first: rows added to TESTING section 3 for the evaluation scripts (open question 4): a small fixture check that each technique is counted, that the same input gives the same lookalikes on two runs, and that ranks 1-5,000 and 5,001-10,000 are reported separately. Verify by running on the real files; outputs are dated files.
- Acceptance: US-24(1), (2), (3), (5), (6), (7); FR-26; PRD section 2 (catch rate, false alarms). The phishing sets are processed offline from snapshots kept outside the repo (blockers above). Numbers are reported as measured; no pass mark.
- Depends on: T07, T06, T02, owner's snapshot, and for the second sample the licence lookup and the owner's download. Model: Sonnet. Review: routine. Quiz: on T25.

**T24 `scripts/eval_speed.py`**
- Day: Sun. Module task: yes.
- Create: `scripts/eval_speed.py`.
- Tests first: rows added to TESTING section 3 (open question 4): a fixture check of the median and 95th-percentile calculation. Verify: 200 legitimate sites, one a second, median and 95th percentile, follow on and name-only, cold start excluded, on a personal network. It calls `check_link()` in-process (open question 10): the API allows 10 checks a minute per client, so 200 checks through `POST /api/check` would take 20 minutes and measure the limiter. The deployed service is never used for this.
- Acceptance: US-24(4); PRD section 2 (speed).
- Depends on: T16. Model: Sonnet. Review: routine. Quiz: on T25.

**T26 Page section "How well it works"**
- Day: Sun, after T23 and T24, before T25. Module task: yes (a short section in `docs/design-notes/page.md`, owner's words).
- Modify: `app/static/index.html` (ADR-017, FR-25): a static section with a plain HTML table, no script, no endpoint, no counters, nothing stored. It shows lookalikes caught by technique, false-alarm rate, and median and 95th-percentile check time, each with its data date, plus the line that the checker does not run page scripts. Numbers are copied by hand from the dated `eval_out` files.
- Tests first: the section's numbers equal the numbers in the dated `eval_out` files; the page still makes no third-party request; the section holds no `<script>` and no new route exists.
- Acceptance: US-26(1)-(5); FR-25. Needs a redeploy, which waits for the owner's go-ahead (T22 rules apply). Needs `index.html` from T20.
- Depends on: T20, T23, T24. Model: Sonnet. Review: routine. Quiz: on T25.

**T25 README completion and last quiz**
- Day: Sun. Module task: no (docs); the quiz still applies.
- Modify: `README.md`: fill the evaluation table with the dated numbers from T23 and T24 and the snapshot date (and the second sample's date, or the note that it was skipped and why); list the known-misses rows from T07 in the limits, and add the limits from ADR-020: cloaking (kits that show scanners a clean page), adversary-in-the-middle kits, and device-code flows (a genuine sign-in page that a stranger started); record the Tranco list id and confusables version from T02; live link from T22; state `brands.json` is hand-made and incomplete.
- Tests: none. Check: `grep` for the three headings and for "not measured yet" (none left), and the quiz.
- Acceptance: US-25(1)-(4); US-10(3); US-24 reporting; PRD section 2 (README complete; owner understands it). Numbers come only from the dated output files.
- Depends on: T22, T23, T24, T26. Model: Sonnet. Review: routine. Quiz: Q6 (owner, without notes).

## Can run in parallel (at most 4 at once)
Tasks in a row share no files and no interface dependency, and every dependency is already done. Anything not listed runs alone.

| Day | Wave | Tasks together | Why they do not clash | Must wait for |
|---|---|---|---|---|
| Tue | 1 | T01 | Creates files the others read | none |
| Tue | 2 | T02, T03 | `fetch_data.py` and `parse.py` touch different files; parse needs no data file | T01 |
| Tue | 3 | T03 (if still open), T04, T05 | psl and skeleton read different data files and share no code | T02 |
| Wed | 1 | T06, T08 | brands and verdict share no file or interface | T02 (T06); Signal type decision (T08) |
| Wed | 2 | T07, T08 (if still open) | lookalike needs T05 and T06 only | T03, T04, T05, T06 |
| Thu | 1 | T09 | Owner-run gate | T01 |
| Thu | 2 | T10, T11 | guard code and the local fixture share no file | T09 passed, T03 |
| Thu | 3 | T12 | Same file as T10; needs the fixture | T10, T11 |
| Fri | 1 | T13, T14, T15, T27 | rdap, urlhaus, the certificate part of `trace.py` and `link_signals.py` share no file and no interface | T12 (T15, T27), T04 (T13, T27), T06 (T27) |
| Sat | 1 | T16, T17, T18, T21 | service, logs, limiter and CI/render files are separate | T15 (T16) |
| Sat | 2 | T19, T20 | `main.py` and the page files are separate; T20 uses the FR-13 contract | T16-T18 (T19); T19 and the Penpot approval (T20) |
| Sat | 3 | T22 | Public steps in order | T19, T20, T21, owner blockers |
| Sun | 1 | T23, T24 | Two separate scripts | T07 (T23), T16 (T24), snapshot (T23) |
| Sun | 2 | T26 | Edits only `app/static/index.html`; needs both result sets and the page | T20, T23, T24 |
| Sun | 3 | T25 | Needs both result sets and the page section | T22, T23, T24, T26 |

Day pulls: T17, T18 and T21 may move into any earlier day that ends under budget (open question 12).

Never parallel: two tasks on `app/check/trace.py` (T10, T12, T15); anything while a module's design note is missing.

## Review focus (inputs the tests above must not miss)
| Input or condition | Expected behaviour | Owned by |
|---|---|---|
| Legitimate names close to a brand or on the reference list (`google.co.uk`, `microsoftonline.com`) | No lookalike signal (about 30 rows in the case tables) | T07 |
| A blocked or unfetched hop | Null `status` and `elapsed_ms`; no response header or body returned | T12, T16, T19 |
| A link pasted with chat punctuation, no scheme or a zero-width space | Parsed; card says `https://` was assumed | T03 |
| A site that is down, slow or on an odd port | 200 with a partial card, never 500 | T12, T16, T19 |
| A redirect to something that is not a web address | Chain ends with a note | T12 |
| A sign-in, reset or unsubscribe link | Tick box and warning present; follow off does no fetch | T16, T20 |

## Open questions
Status after the plan review on 2026-11-17. "Settled" items are facts or reversible defaults; "Decided by the owner" items were answered at the coding-plan gate on 2026-11-17; "Open" items still wait.

| # | Question | Status | Answer or proposal |
|---|---|---|---|
| 1 | Where the owner's design notes live | Decided by the owner 2026-11-17 | `docs/design-notes/<module>.md`, committed; the page's note is `docs/design-notes/page.md` |
| 2 | `.env.*` also ignored `.env.example` | Settled | `!.env.example` added to `.gitignore` at kickoff |
| 3 | File for the `network` marker; trace test file names | Settled | `pytest.ini` in T01; `tests/test_trace.py`, `tests/test_trace_sockets.py`, `tests/test_trace_live.py` |
| 4 | TESTING section 3 has no rows for `fetch_data.py`, `brands.py`, the certificate read, `logs.py` or the evaluation scripts | Decided by the owner 2026-11-17 | The tests listed in T02, T06, T15, T17, T23 and T24 become rows in TESTING section 3 (done in the same round) |
| 5 | Where the shared types (`ParsedLink`, `Signal`, `Hop`, `TraceResult`, `DomainAge`, `CheckResult`, `InvalidLink`) live | Decided by the owner 2026-11-17; the owner confirms in the `parse.py` note on Tue | `app/check/types.py` (plain dataclasses; `app/schemas.py` stays Pydantic for the API only). `Hop` and `CheckResult` gain the ADR-016 fields; a `Check` type is added. |
| 6 | Who downloads the OpenPhish snapshot, and when | Decided by the owner 2026-11-17 | The owner, on a personal network, before Sun Nov 23, into a folder outside the repo; agents never fetch it. The same rule applies to the second phishing list (Phishing.Database). |
| 7 | No accessor for the shortener list in the plan's interface table | Decided by the owner 2026-11-17; the owner confirms in the `brands.py` note on Wed | `brands.shorteners() -> set[str]` |
| 8 | Tool for the automated page check | Settled | A pytest check on `app.js` plus one Playwright MCP run against the local server; no new package |
| 9 | `render.yaml` keys, client-address header on Render, log retention | Deploy day | Looked up on Sat Nov 22 (T22) |
| 10 | What `eval_speed.py` runs against | Settled | `check_link()` in-process; see T24 |
| 11 | `config.py` dated Sat in SECURITY but needed from Tue | Settled | Created in T01, extended in T14 |
| 12 | Saturday carries seven tasks (1.5 h, now 2.5 h) | Decided by the owner 2026-11-17 | Days stay as planned; T17, T18 and T21 depend only on T01 (T21 also on T02), so they may be pulled into any earlier day that ends under budget. At 2x of a day's budget, stop and report. |
| 13 | Penpot design approval | Decided by the owner 2026-11-17 | Direction A ("inspection report") approved, seven boards in `docs/design/v2/`. T20 and T26 are no longer blocked on the design. |
| 14 | Second phishing list: which source, and its licence terms | Decided by the owner 2026-11-17 | Phishing.Database (MIT licence, attribution). Its data-host terms are read on or before Sun Nov 23; if they forbid the use, it is skipped and the README says so (T23). |
| 15 | Redrawn result board (fourteen rows) needs owner approval before T20 | Closed 2026-11-17: approved (`docs/design/v3/`) | The approved boards in `docs/design/v2/` show ten check rows; the owner approves a fourteen-row board with the new reason texts before page code (DESIGN_SYSTEM open questions). |
| 16 | Risky-action URL patterns: verified against provider docs on Fri Nov 21 | Open | First step of T27; each pattern is recorded with its source, and a pattern without one is not shipped. |

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-17 | First draft of the iteration 1 coding plan from the approved PRD, ARCHITECTURE, TESTING and the build plan schedule | Plan gate before any code |
| 2026-11-17 | Plan review: seven design images, `pytest.ini`, in-process speed run, page check tool; open questions turned into a status table | Close what can be closed before the gate |
| 2026-11-17 | Owner approved the plan and the scope change: budget 18 h (days 2.5, 3.25, 3.5, 1.5, 2.5, 2.75 = 16 h), T26 added, T07, T10, T12, T13, T15, T16, T19, T20 and T23 extended, open questions 1, 4, 5, 6, 7 and 12 decided, question 14 added, tooling paragraph added to the module protocol | Gate answers and ADR-016 to ADR-018 |
| 2026-11-17 | Design approved (direction A); second phishing list chosen; T20 and T26 no longer blocked on the design | Design gate and kickoff sign-off |
| 2026-11-17 | Scope round 3: T27 added (`link_signals.py`); T04, T06, T08, T16, T19, T20, T23 and T25 amended; day budgets Tue 2.5, Wed 4.25, Thu 3.5, Fri 3.0, Sat 2.5, Sun 3.25 = 19 h; total budget 21 h, stop at 42 (was 18 h, stop at 36); open questions 15 and 16 added | Owner-approved scope round 3 (ADR-019, ADR-020) |
| 2026-11-17 | Open question 15 closed: fourteen-row boards approved | Design check after scope round 3 |
