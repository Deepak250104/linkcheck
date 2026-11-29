# Spec answers - linkcheck (S1. Link check before you click)

The spec interview for this project was done ahead of the kickoff, in two notes. This file records where the answers live and which ones are still waiting on the owner.

## Sources

| Source | Path | Holds |
|---|---|---|
| Build spec | Private planning note (not in this repo) | What the project must do: the checks (ten in the spec, fourteen after scope round 3), the verdict rule, the request-forgery rules, data terms, evaluation, the quiz |
| Build plan | Private planning note (not in this repo) | How: stack, files, module interfaces, tests, data files, deploy, schedule, choices made |

Both notes are dated 2026-11-16. Where they disagree, the plan wins on "how" and the spec wins on "what".

## Answers by interview area

| Area | Answer |
|---|---|
| Problem and users | Anyone who received a link and wants to know where it leads before clicking. No accounts, no roles. |
| Success metric | The six "Done when" boxes in the spec, plus the evaluation table with real numbers. |
| MVP scope | Fourteen checks (ten at first, four added in scope round 3), the verdict rule, one page, `POST /api/check`, rate limiting, structured logs, evaluation, README, free deploy. |
| Non-goals for version one | Running page scripts, screenshots, file scanning, accounts, a database, a model call, Google Safe Browsing, following HTML `meta refresh` redirects, a custom domain. The learned score is a stretch. |
| Roles and tenancy | None. One public route. |
| Data | Nothing is stored. Four data files are downloaded at build time and held in memory. `data/brands.json` is hand-made and committed. |
| Personal data | The full link is never logged or stored. The log line holds host, verdict, signals fired, duration and request id. No cookies, no analytics. |
| Scale | One free Render instance, one worker. Guards: 10 checks a minute per client, 60 a minute for the service, 10 running at once. |
| Latency | A few seconds per check. 10 seconds for the whole redirect chain, 3 seconds per lookup. The first check after sleep takes about a minute. |
| Integrations | URLhaus (Auth-Key), rdap.org. No payments, email, auth provider or model. |
| Security | Request forgery is the main threat: the server fetches addresses that strangers type. Rules are in the spec and the plan's tracer section. |
| Platforms and UX | One responsive web page. Plain HTML, CSS and a small script. WCAG AA. System font stack. |
| Constraints | 15 hours, Nov 17 to Nov 23 2026, no paid services. |
| AI features | None at run time. |

## Interview round 1 (2026-11-17)

The plan's seven questions plus the open areas from `/new-project`. All answered.

| # | Question | Answer |
|---|---|---|
| 1 | Where it is built | On the owner's machine. Public steps (remote, push, deploy) still wait for the owner's go-ahead at the deploy gate. |
| 2a | Page: one plain HTML file with a small script, no React, no build step | Yes |
| 2b | Tick box "Follow the link to see where it goes", ticked by default, with the warning line | Yes |
| 2c | GitHub repo `linkcheck` (local folder keeps its name), public from first push, MIT, Claude attribution on commits | Yes |
| 2d | Limits: 10 checks a minute per client, 60 a minute for the service, 10 running at once | Yes |
| 2e | IPv4 only when fetching, in version one | Yes |
| 2f | A designer agent drafts the page in Penpot; the owner approves the exported image before any page code | Yes |
| 3 | Scale and speed | Build for one free instance. ARCHITECTURE documents capacity and "what breaks first" at 10k, 100k and 1M users as a plan only. Speed targets: p95 at most 5 s with follow on, at most 1 s name-only, cold start excluded. No availability SLO, because the free tier sleeps. Measured by `scripts/eval_speed.py`. |
| 4 | Look and footer contact | Colours follow the visitor's system setting (`prefers-color-scheme`), no toggle. English only. System font stack. Footer contact is the repo's GitHub Issues link; no personal email is published. |

## Interview round 2 (2026-11-17)

Scope change approved by the owner. The budget in the "Constraints" row above (15 hours) is superseded: 18 hours total, all in iteration 1 (Nov 18-23). Day budgets: Tue 2.5 h, Wed 3.25 h, Thu 3.5 h, Fri 1.5 h, Sat 2.5 h, Sun 2.75 h (16 h of build days, plus Day 0). Later superseded by scope round 3 below (21 hours).

| # | Topic | Answer |
|---|---|---|
| B1 | More data on the result card | Yes, additive change to the `POST /api/check` 200 response: `checks` (ten items then; fourteen after scope round 3), per-hop `status`, `elapsed_ms` and `flags`, `domain_age_days`, `cert_age_days`, `duration_ms`, a key figures row and the registrable domain highlighted on the page. ARCHITECTURE ADR-016, PRD FR-24. Rejected: a Tranco popularity note on the card (can read as "this is safe"). |
| B2 | Measured results on the page | Yes, a static "How well it works" section, copied by hand from the dated `eval_out` files on Sun Nov 23. ARCHITECTURE ADR-017, PRD FR-25. Rejected: an in-memory live counter; README only. |
| B3 | Wider test sets | Yes: about 14 lookalike techniques, case tables of about 70 and about 30 rows with a strict-`xfail` known-misses table, a wider address matrix with a resolver-switch test, and a second offline phishing list if its terms allow (Phishing.Database, chosen at sign-off; data-host terms read before use). ARCHITECTURE ADR-018, PRD FR-26. |
| B4 | Budget | 18 hours, stop at 36 (was 15 and 30). Superseded by scope round 3: 21 hours, stop at 42. |
| A1 | Coding plan and `docs/TASK.md` | Approved |
| A2 | Plan defaults | All accepted: design notes in `docs/design-notes/<module>.md`, committed (the page's note is `docs/design-notes/page.md`); shared types in `app/check/types.py` (owner confirms in the Tuesday parse note); `brands.shorteners() -> set[str]` (confirmed in the Wednesday note); the owner downloads the OpenPhish snapshot on a personal network before Sun Nov 23, outside the repo, and agents never fetch it; tests for `fetch_data.py`, `brands.py`, the certificate read, `logs.py` and the evaluation scripts become rows in TESTING section 3. |
| A3 | Saturday load | Days stay as planned; T17, T18 and T21 may be pulled into any earlier day that ends under budget; at 2x a day's budget, stop and report. |
| A4 | Tooling at project scope | Installed in `.claude/settings.json` and `.claude/hooks/linkcheck_hooks.py`: a PreToolUse guard (no module under `app/` or `scripts/` without its design note; reminder for `reviewer-critical` on `trace.py` and `ratelimit.py`), a PostToolUse ruff format and check on edited `.py` files, and a permission allowlist for `.venv/bin/pytest`, `.venv/bin/ruff`, `make_lookalikes.py` and `eval_names.py`. |
| A5 | Page design | Round 2 was not approved (the owner asked for more visual character). Round 3: two directions were drawn, the owner chose A ("inspection report") and then approved the full set of seven boards in `docs/design/v2/`. Page wording as drawn is approved; reasons keep strength labels and facts show as Note items. |

## Scope round 3 (2026-11-17)

Owner answers after the link-scam research ([research/link-scams.md](research/link-scams.md)). Budget: 21 hours total, stop at 42 (was 18 and 36). The Saturday deploy date (Nov 22) is kept.

| # | Question | Owner's answer |
|---|---|---|
| C1 | Isolation: how to check a link "in an isolated environment" | "Static read, never run". Built in iteration 2, after the first deploy. For version one, FR-16 (headers only, no body read) stays in force unchanged. ARCHITECTURE ADR-020, PRD FR-31. |
| C2 | New checks | Four link-only checks join iteration 1, and fetch nothing: risky action on a real site; free hosting and tunnels; file download links; link hidden inside a link. ADR-019, PRD FR-27 to FR-30, plan T27. |
| C3 | Brand list | Grows by four groups: gaming and chat; banks, India and US; delivery, post and tolls; crypto wallets and exchanges. About 90 brands in all. |
| C4 | Timing | "Checks now, page read later". Budget 18 h to 21 h (stop at 42 h). Deploy date (Sat Nov 22) kept. |

Defaults the owner was told and did not change: Cloudflare 1.1.1.2 security DNS is a "later" candidate (only the host would be sent); Google Safe Browsing stays a non-goal.

## Gates (2026-11-17)

| Gate | Answer |
|---|---|
| PRD | Approved |
| Roadmap | Approved. Iteration 1 is Nov 18 to 23, following the plan's schedule. Nothing beyond MVP is committed. |
| Architecture | Approved, including ADR-011 (rate limiter behaviour at its caps) |
| Additions beyond the plan | Accepted all three: HSTS header; Dependabot alerts and secret scanning in the repo settings, no `pip-audit` or CI gitleaks in v1; no separate privacy or terms page (ARCHITECTURE ADR-015) |
| Coding plan and `docs/TASK.md` | Approved, with the plan defaults of round 2 (A2) |
| Scope change (budget 18 h, ADR-016 to ADR-018, T26) | Approved |
| Page design | Approved: direction A, seven boards (`docs/design/v2/`), DESIGN_SYSTEM.md |
| Second phishing list | Phishing.Database, subject to reading its data-host terms before use |
| Kickoff sign-off | Approved: merge `plan/initial` into local `main`; nothing pushed |

## Facts to look up while building (not owner decisions)

| Fact | When |
|---|---|
| Tranco list id for the day the data script is written | Tue Nov 18 |
| Newest released confusables version | Tue Nov 18 |
| Render client address header, `render.yaml` keys, free-plan log retention | Deploy day |
| Second phishing list: source, and its licence terms | On or before Sun Nov 23 |

Owner tasks from Day 0 that are still open: URLhaus Auth-Key, Render account, GitHub account. They block only the blocklist check and the deploy.

## Changelog

| Date | Change |
|---|---|
| 2026-11-16 | Created at kickoff from the spec and the plan |
| 2026-11-17 | Interview round 2 added (scope change B1 to B4 and gate answers A1 to A5); Gates table extended | Owner answers of 2026-11-17 |
| 2026-11-17 | Design approval, second phishing list and kickoff sign-off recorded |
| 2026-11-17 | Scope round 3 added (C1 to C4): four link-only checks, about 90 brands, static page read in iteration 2, budget 21 h (stop at 42) | Owner answers of 2026-11-17 |
