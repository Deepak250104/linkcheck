# TASK - Catch more phishing, concrete reasons, where the link lands

<!-- The active task only. Permanent rules live in AGENTS.md, ARCHITECTURE and DESIGN_SYSTEM; a conflict stops the work and is reported. Reset this file per task. -->

| Field | Value |
|---|---|
| Status | Step 0 done. Items 1-7 committed on `feat/catch-more` (`46088fe`, local only); item 8 built and reviewed (three rounds, `reviewer-critical` on `trace.py` twice, every finding verified; 1,081 pass, 11 xfail, ruff clean; checked in the real app on example.com and wikipedia.org at 375 px); review findings fixed. Item 7 done (boards approved 2026-11-29, `docs/design/v4/`): 994 pass, 11 xfail, ruff clean; checked in the real app at 375 px. Also fixed: a lookup that failed on both hosts was listed three times in "What was not checked" (bug from iteration 1). |
| Size | feature; phase 2 changes the tracer (risky: `reviewer-critical`) |
| Estimate | step 0 about 1 h; phase 1 about 8 h; phase 2 about 4 h plus review. Stop and report at 2x. |

## Objective
Catch more phishing and malicious links, give reasons that state their evidence, cut false alarms, and tell the visitor in one line where the link lands and, in phase 2, what kind of screen it opens.

## Context
- Approved plan: kept privately (owner, 2026-11-29). PRD FR-11 amended, FR-32 to FR-37; ARCHITECTURE ADR-022 to ADR-024.
- Measured 2026-11-29 after items 1-6 (same data): made lookalikes 84.8% caught (was 77.2%; wrong_ending 86.4%, was 0%); false alarms on held-out Tranco ranks 10,001-20,000 0.97% (was 1.77% with the old code).
- Baseline on 2026-11-29 before any change: 866 pass, 20 xfail. Made lookalikes 77.2% caught (wrong_ending 0.0%); Tranco false alarms 0.34% on ranks 1-5,000 and 1.96% on 5,001-10,000.

## Scope
| # | Item | Track | State |
|---|---|---|---|
| 1 | Established-domain skip, typo targets narrowed, Tranco at 20k, held-out false-alarm band (FR-32) | A | done, reviewed, findings fixed |
| 2 | Wrong-ending names (FR-33) | A | done, reviewed, findings fixed |
| 3 | Free hosting on every hop (FR-34) | A | done, reviewed, findings fixed |
| 4 | Combined reason (FR-11 amended) | A | done, reviewed, findings fixed |
| 5 | Evidence in reasons (FR-37) | A | done, reviewed, findings fixed |
| 6 | Security DNS lookup, check 15 (FR-35) | B | done, reviewed, findings fixed |
| 7 | Destination line (FR-36): Penpot design approved first | C | done: built and reviewed (wf_6d0fe8e9-93c, 6 confirmed findings fixed); same_site sentence approved by the owner 2026-11-29 |
| 8 | Static page read (FR-31, ADR-024), `reviewer-critical` | D | plan written (below); building |

## Item 8 plan: static page read (FR-31, ADR-024)
Written plan required by AGENTS.md section 4 for the `trace.py` change. Owner decision 2026-11-29: page findings get a 16th row, "Page read" (id `page`).

**Tracer (`app/check/trace.py`, `reviewer-critical`):**
- Every hop request also sends `Accept-Encoding: identity` (which hop is final is only known from the response).
- A hop with status 200 is always the last one. On it, when the media type is `text/html` and `Content-Encoding` is absent or `identity`, read raw bytes with `aiter_raw` until 64 KiB, the end of the body, or min(2 s, the time left in the 10 s chain), whichever comes first; partial bytes are kept. Then close as now. Nothing else changes: same pinned address, `Host`, `sni_hostname`, ports, no cookies, fresh transport per hop.
- `TraceResult` gains `page: bytes | None = None` and `page_skip: str | None = None` (why a final 200 was not read: compressed, not HTML, nothing arrived in time, or reading turned off).
- `PAGE_READ` in `app/config.py` (default on; `PAGE_READ=0` turns it off).
- Logged: byte count only, never the body.

**Parser (`app/check/page.py`, new, pure):** stdlib `html.parser`, never raises, decodes UTF-8 with replacement, drops NUL and every Unicode category C character from text. Returns `PageFacts(title, password, form_hosts, refresh, clickfix)`: title at most 120 characters with whitespace collapsed; any `<input type=password>`; hosts of absolute http(s) form actions; absolute http(s) meta-refresh target; ClickFix lure (after review: visible text with "verify you are human" wording, Win+R / Win+X or shell words and a paste step, plus a script holding both a clipboard write and a shell command; style text ignored; script text is not visible text). Form and refresh hosts with spaces or category C characters are ignored; refresh content is stripped and capped at 2,048 characters before matching.

**Findings (row `page`), only on a final host that is not a brand's official domain and not in the established top 10k:**
| Finding | Strength | Why |
|---|---|---|
| ClickFix wording | strong | Real sites never ask for this |
| Title names a brand the site does not own | medium, brand family (stacks) | Classic imitation |
| Password field | note, context family (stacks with a brand signal into the combined reason) | Every login page has one; medium on its own would flag most of the web (deviation from the original plan's "medium") |
| Form sending to another registrable domain | medium with a password field, else note | Payment and sign-in providers post elsewhere legitimately |
| Meta refresh target | name checks run on its host like the inner link; never fetched | |
Row status: flagged on medium or strong, nothing_found when read, not_run with the reason otherwise.

**Destination:** `Destination.screen: str | None` (board 4, "Phase 2: screen"): 'The page is titled “X” and asks for a password.', 'The page is titled “X”.', 'The page asks for a password.', or 'The page tells you to paste a command into Windows.' (ClickFix wins).

**Page:** the 16th row comes from the API; `screen` is a second line under the destination sentence. Penpot board approved by the owner on 2026-11-29 (`docs/design/v4/3-mobile-375-light-result-destination-line-16-checks.png`: "Page read" row, password note, new footer).

**Tests:** tracer against the local chain server (cap, compressed skipped, non-HTML skipped, time cap, identity header sent, old "body never read" test becomes "never more than 64 KiB"); hostile HTML fixtures for the parser; service tests per finding and per row status; API 16 items.

## Out of scope
- Phishing words in host labels; short-brand typos (`appl.com`).
- An offline phishing feed in the live service; Google Safe Browsing; a headless browser; third-party scanners.
- Push and deploy (owner go-ahead only).

## Rule-doc changes (owner decisions of 2026-11-29)
- Done: TESTING.md counts and held-out band; SECURITY.md check 15 rule and the three services in L1 and L5; footer privacy line names rdap.org, URLhaus and Cloudflare; AGENTS.md section 11 eval rule; same_site sentence approved.
- Written when item 8 started: SECURITY.md phase 2 body-read rules (ADR-024) and AGENTS.md section 6 "headers, plus at most 64 KiB of the final page as text (ADR-024)".

## Acceptance criteria
- [ ] KNOWN_FALSE_ALARMS empty; the five wrong-ending misses moved to the must-flag table.
- [x] Made-lookalike catch rate and held-out false-alarm rate measured before and after, both in the README.
- [ ] Check 15, combined reason and destination line covered by tests; full link and page title never in logs.
- [ ] Destination line matches the owner-approved Penpot board.
- [x] Phase 2 diff reviewed by `reviewer-critical` with findings answered (2026-11-29; padded-page wire cap added on the owner's choice A).
- [x] Full suite and ruff clean (1,081 pass, 11 xfail, 2026-11-29).

## Test plan
Feature size: unit tests on each rule, service tests with fake trace and lookups, API schema test, page static test; phase 2 adds tracer tests against the local chain server. Full suite `.venv/bin/pytest -q -m "not network"` once at the end; `scripts/eval_names.py` before and after.

## Still open from iteration 1 (owner-run and launch)
| # | Item | Who | Blocks |
|---|---|---|---|
| 1 | URLhaus Auth-Key into the Render environment and a git-ignored local env file (never in chat or commands) | owner | blocklist check live, deploy |
| 2 | Run `tests/test_trace_live.py` (`-m network`) on a personal network | owner | deploy |
| 3 | Run `scripts/eval_speed.py --live` on a personal network; copy the median into the page row marked `data-pending="T26"` and the README speed rows | owner, then agent | page and README numbers |
| 4 | Download the OpenPhish snapshot and the Phishing.Database list on a personal network, outside the repo; run `scripts/eval_names.py <files>`; agent fills the README rows | owner, then agent | README evaluation rows |
| 5 | Read the Phishing.Database data-host terms on or before Sun Nov 23 | agent | second sample |
| 6 | GitHub repo done 2026-11-30: public at github.com/Deepak250104/linkcheck, one squashed commit on `main`, first CI run green. Render service and deploy go-ahead still open | owner | deploy |
| 7 | Deploy-day test that a forged client-address header is overwritten by Render, then set `TRUSTED_CLIENT_HEADER` | owner | per-visitor rate limiting on Render |
| 8 | Done 2026-11-29: footer links point to `github.com/Deepak250104/linkcheck`; LICENSE holder kept as written | owner | launch |
| 9 | Decide on proposed doc changes: SECURITY.md wording (section 2 rows, Flow B), ARCHITECTURE line about the cookie jar. AGENTS.md section 2 and the Never list: done 2026-11-29 (waiver noted, owner's go-ahead) | owner | none |
| 10 | Confirm ADR-021; review the four new check texts and add them to the DESIGN_SYSTEM copy table | owner | none |
| 11 | Phone and VoiceOver check of the page | owner | launch |
| 12 | `/prod-test --quick` against the local stack: 0 Critical and 0 High | owner runs | release |

## Known gaps (from reviews; accepted or open)
| Gap | State |
|---|---|
| Held-out false alarms 0.97% (Tranco ranks 10,001-20,000), mostly a brand's own unlisted domains (`salesforce-dns.com`, `images-amazon.com`) | Measured 2026-11-29 and reported on the page and README; the top 10,000 are a skip list (ADR-022) |
| `microsoft.github.io` flags medium (FR-28 read literally) | Left as specified |
| `.js` and `.img` paths count as "program, script or installer" (FR-29) | Left as specified |
| Browser guesses "No scheme was typed" with its own regex; a quoted paste shows the line wrongly | Open, low; fix by returning `assumed_scheme` |
| `parse_link` accepts `]` inside a host name | Open, low |
| Slow-drip server (one header at a time) ends only at the 10 s backstop and its socket may linger until garbage collection | Accepted for v1 |
| Chunked request bodies bypass the 8 KB Content-Length cap; the 4,096-character field limit still applies | Accepted for v1 |
| Page read: chunk-extension padding was not counted toward the 64 KiB cap (a hostile server could keep a check parsing for 2 s) | Fixed 2026-11-29, owner chose A: 256 KiB wire cap through httpcore's `network_stream`, httpcore pinned at 1.0.9 (ADR-024 amendment) |
| ClickFix: only Windows lures with the command written plainly in the page's script are caught; macOS/Linux Terminal lures, base64 or split commands, and commands in external scripts are missed | Accepted: a strong reason needs the whole lure; extend the word lists if real samples show it |
| Form and refresh hosts containing ZWNJ or ZWJ (some Persian and Indic names) are ignored, as are any with hidden characters | Accepted: missed signal only, never a false one |

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-18 | Reset from the Tuesday task to the owner-run and launch list | Build finished; only owner-gated items remain |
| 2026-11-29 | Reset to the catch-more round; launch list kept below | Owner approved the plan |
