# AGENTS.md - linkcheck

## 1. Purpose
Instructions for AI coding agents (Claude Code, Cursor, Copilot, Codex, Gemini) working on linkcheck: a public, anonymous web page where anyone pastes a link and gets a plain-word verdict with reasons before they click. It never opens the page in a browser and never says a link is safe (PRD section 0). Follow this file on every task.

## 2. Before you start
**Precedence:** product intent (PRD), then architecture, then rules (this file, SECURITY, CODE_STYLE, TESTING), then design, then the active task. `docs/TASK.md` never silently overrides a permanent rule; on a conflict, stop and report it.

**Session start:**
1. Read `docs/TASK.md`, then only the sections of PRD, ARCHITECTURE and DESIGN_SYSTEM the task touches. Use headings and `graphify query "..."` first. No graph yet? `graphify update .`, then `graphify hook install`.
2. Summarise your understanding in 5-8 bullets.
3. Flag conflicts, gaps and risky assumptions.
4. Update the plan in `docs/TASK.md`, then code.

Also: read `docs/SECURITY.md` before touching the tracer, the rate limiter, logging or secrets, and `docs/CODE_STYLE.md` and `docs/TESTING.md` before writing code or tests. Search for existing code before creating new. The work plan is `docs/plans/iteration-1.md` (tasks, order, models, review levels, what can run in parallel).

**Module protocol (every module task, in this order):**
1. The owner writes a 5-10 line design note for the module. Check it exists first. Never write the note for the owner and never write a module without it.
2. You write the tests, watch them fail, then write the code.
3. The owner answers the day's quiz question(s) without notes (plan, "Module protocol").

Waived for the first build: the owner waived the design notes and quizzes for the tracer and limiter on 2026-11-17 and for the whole build on 2026-11-18 (fast portfolio build), so `docs/design-notes/` does not exist. The protocol applies again only if the owner turns it back on.

Project-scope tooling (`.claude/settings.json`, `.claude/hooks/linkcheck_hooks.py`) backs this protocol: a PreToolUse guard blocks writing a module under `app/` or `scripts/` while its design note (`docs/design-notes/<module>.md`) is missing (`app/config.py` and `__init__.py` are exempt) and reminds about `reviewer-critical` on `app/check/trace.py` and `app/ratelimit.py`; a PostToolUse step runs ruff format and check on edited `.py` files; a permission allowlist covers `.venv/bin/pytest`, `.venv/bin/ruff`, `make_lookalikes.py` and `eval_names.py`.

**Completion:** run the checks for the change size (`docs/TESTING.md`). Update TASK.md progress and notes. Move durable decisions into ARCHITECTURE (as an ADR) or this file in the same task; stale docs are worse than none.

**Don't:**
- write documentation for show, or mix permanent rules with temporary tasks;
- rewrite rules yourself (propose a change; only the owner makes it);
- skip the end-of-task update;
- read every doc "just in case".

## 3. Stack
| Layer | Choice |
|---|---|
| Language | Python 3.14 only (`.python-version`); the page script is about 50 lines of plain JavaScript, no build step |
| Backend | FastAPI 0.163.1, uvicorn 0.54.0 (one worker), httpx 0.28.1, idna 3.20, structlog 26.1.0 |
| Validation | Pydantic (comes with FastAPI); request model uses `extra="forbid"` |
| Own code instead of packages | Public Suffix List loader, edit distance, rate limiter (ARCHITECTURE ADR-001, ADR-002) |
| Page | One HTML, one CSS, one JS file served by FastAPI; system font stack; designed in Penpot first |
| Tests, lint | pytest 9.2.0, ruff 0.17.5 (development only) |
| Hosting | One Render free web service; GitHub Actions for ruff and pytest |
| Data | None stored. Four files downloaded at build and checked by SHA-256; `data/brands.json` committed |

Versions match `requirements.txt` and `requirements-dev.txt` (checked 2026-11-29).

## 4. General rules
- Plan first. Keep the diff small and focused. Branch before anything risky: `git switch -c <feat|fix|spike>/<topic>` (CODE_STYLE section 8).
- Reuse existing code; the simplest correct solution wins. Before adding a package, show publisher, weekly downloads, age, last release and licence, and why the standard tool isn't enough (S3). Rejected packages: `docs/TESTING.md` section 9.
- Follow the layout in `docs/ARCHITECTURE.md` "Project structure". Layout is the contract; do not restructure without a decision.
- Business logic lives in `app/check/`; routes in `app/main.py` stay thin. Read environment variables only through `app/config.py`.
- One parser: the same `ParsedLink` goes to the name checks and to the tracer.
- Do not change `app/check/trace.py` or `app/ratelimit.py` without a written plan, an ADR and `reviewer-critical`.
- Never create unnecessary files, docs or abstractions.

## 5. Code guidelines
- Type hints on every function. Early returns. A file over about 250 lines or a function over about 50 is a signal to split (CODE_STYLE).
- Comments explain *why*, only where it isn't obvious. Mark a deliberate shortcut `# ponytail: <limit>, <upgrade path>`.
- Bad input raises `InvalidLink` (route returns 422 with `message`). A failure in tracing, domain age or blocklist adds a line to `not_checked` and the request still returns 200; never 500.
- Never a bare `except:` or a silent `pass`.
- **Design first:** the page is drawn in Penpot and approved by the owner before `index.html`, `style.css` or `app.js` exist. Follow `docs/DESIGN_SYSTEM.md`. Page text is set with `textContent`, never `innerHTML`; links and hosts on the card are plain text.

## 6. Security and best practices (full rules: `docs/SECURITY.md`)
- Request forgery is the main threat: the server fetches addresses strangers type. Resolve the host yourself, IPv4 only; every address must pass `is_global`; connect to the validated address with the name in `Host` and `sni_hostname`; repeat at every hop; ports 80 and 443 only; no cookies, credentials or proxy settings; headers, plus at most 64 KiB of the final page as text (ADR-024).
- The address policy is a `trace()` parameter, strict by default. Only tests pass a relaxed policy, and only for the local chain server.
- Every blocked address gets the same sentence: "This link points to a private or reserved address, so it was not fetched."
- Limits: input 2,048 characters; 10 checks a minute per client; 60 a minute for the service; 10 running at once. Client address from the header confirmed on deploy day (assumed `CF-Connecting-IP`), socket address locally.
- Response headers: `Content-Security-Policy: default-src 'self'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Strict-Transport-Security: max-age=31536000`.
- The only secret is `URLHAUS_AUTH_KEY`: environment variable only, never logged, never in the repo. No key: the lookup is skipped and the app still starts. Run gitleaks before the first push.
- Legal: no accounts, cookies or analytics; footer carries the privacy line, GitHub Issues contact, repo link and "Not directed at children." Not legal advice (SECURITY section 5).

## 7. Database and environments
Not applicable: there is no database, nothing is stored, and there is one environment (local and the Render free service). Data files are rebuilt from pinned, checksummed downloads at each build. Never touch the deployed service from tests or `/prod-test`.

## 8. Background jobs
Not applicable: a check finishes within the request (seconds, capped at 10 s for the chain). No queue, no workers.

## 9. Logging (every feature must be debuggable from logs alone)
- structlog JSON lines through `app/logs.py`, with `request_id` on every line. No bare `print` outside `scripts/`.
- One line per check: host, verdict, signals fired, duration, `request_id`. Log each outcome-changing branch and each external call (RDAP, URLhaus) without the full link.
- **Never log** the full link, its path or query, or `URLHAUS_AUTH_KEY`. Log the host only. uvicorn's access log is off (`--no-access-log`).
- Errors are logged once, at the boundary, then returned as a typed error or a partial card.

## 10. Useful commands
Run from the repo folder. Venv binaries only; never a global `pip` or bare `python`. Commands are from `docs/TESTING.md` section 2; all except the live pinning test and gitleaks were run on 2026-11-29. Run them from the cloned repo folder.
```bash
# first time
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python scripts/fetch_data.py

# one test, then the whole suite
.venv/bin/pytest -q -x --tb=short tests/test_skeleton.py
.venv/bin/pytest -q -m "not network"

# lint and format check
.venv/bin/ruff check .
.venv/bin/ruff format --check .

# the live pinning test: the owner runs it by hand, on a personal network
.venv/bin/pytest -q -m network tests/test_trace_live.py

# run it locally
lsof -i :8000            # no output means the port is free
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log

# before the first push (needs Docker; only with the owner's go-ahead for the push itself)
docker run --rm -v "$PWD:/scan" zricethezav/gitleaks detect --source /scan --no-git
```

## 11. Definition of done (details: `docs/TESTING.md`)
- Ruff clean; the full suite `.venv/bin/pytest -q -m "not network"` passes once before declaring done.
- Every new code path logs per section 9; the full link never appears.
- A change to a detection rule (signals, endings, word lists, strengths) is kept only if `scripts/eval_names.py`, run before and after on the same data, shows a higher catch rate or a lower false-alarm rate on the held-out band (ranks 10,001-20,000) without making the other worse; otherwise revert it and keep a test that holds the old behaviour.
- Before deploy: all request-forgery tests (including the wider address matrix), the lookalike case tables (`tests/test_lookalike_cases.py`, which hold the five spec rows that also stay in `tests/test_skeleton.py`) and the live pinning test run once by hand.
- Review before merge: routine `reviewer`; `reviewer-critical` for the tracer and the rate limiter.
- `/prod-test --quick` reports 0 Critical and 0 High before release.
- A bug fix comes with a regression test that fails before the fix.

## 12. Local production-like stack (read by /prod-test)
There is no database, so the isolated stack is one uvicorn process on `127.0.0.1:8000` with the data files loaded (TESTING section 10).

| Item | Value |
|---|---|
| Services and ports | `app.main:app` on `127.0.0.1:8000`; check `lsof -i :8000` first |
| Start | `.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log` |
| Health endpoint | `GET /healthz` returns `{"ok": true}` once lists are loaded |
| Local test accounts | None: no accounts, one public route |
| Critical flows | `POST /api/check` with follow on and off; 422 for a bad link; 429 on the eleventh check; the page: paste, check, read the four-part card |
| External services locally | rdap.org and URLhaus are reached from a personal network; with no `URLHAUS_AUTH_KEY` the blocklist step is skipped. Request-forgery probes use the local chain server, never real internal addresses. Never point `/prod-test` at the Render service. |

## 13. Think first, and need help?
- Before acting, work out what the change affects: the request-forgery guards, the logged data, the API contract (FR-13, FR-24), costs and external limits (rdap.org, URLhaus, Render). Warn before anything risky, and wait for a yes if it can't be undone.
- If unsure, check `docs/`, then existing code, then ask before big changes. Never guess on security.
- At 2x a task's estimate, stop and report blockers and options. Total budget 21 hours; at 42, stop and list blockers.

## 14. Never
- Never log the full link, its path or its query.
- Never follow redirects with the HTTP client (`follow_redirects` stays off; the loop is ours).
- Never take the address policy from a request.
- Never say a link is safe: not in a verdict, a reason, a response or the page. The third verdict is "No warning signs found".
- Never push, add a remote or deploy without the owner's go-ahead.
- Never write a module before the owner's design note exists, and never write that note for the owner (waived for the first build; see section 2).
- Never start page files before the owner approves the Penpot design.
- Never touch the deployed service from tests or probes, and never commit secrets, `.env` files, downloaded data files or phishing-feed snapshots.
- Never `git push --force`; stop and ask.
- Never skip or delete failing tests, loosen a lint rule, or lower a threshold to get to green.
- Never read `.env` files or print secrets.

## Open questions
- Second phishing list for the evaluation: Phishing.Database, chosen by the owner; its data-host terms are read before use (not run yet).
- Client address header on Render: assumed `CF-Connecting-IP`, confirm on deploy day.

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-17 | Filled from the approved PRD, ARCHITECTURE, SECURITY, CODE_STYLE and TESTING; database, jobs and non-Python sections marked not applicable | Replace the SaaS template with the linkcheck rules |
| 2026-11-17 | Budget line now 18 hours (stop at 36); project-scope tooling paragraph in section 2; deploy-gate bullet uses the lookalike case tables and the wider address matrix; design-notes location moved out of open questions (decided: `docs/design-notes/<module>.md`); two open questions added. Written at the owner's direction (scope change and gate answers of 2026-11-17). | Owner-approved scope change |
| 2026-11-17 | Budget sentence in section 13 now 21 hours, stop at 42 (was 18 and 36). Written at the owner's direction (scope round 3, 2026-11-17). | Owner-approved scope round 3 |
| 2026-11-17 | Open questions: design approved, second phishing list chosen | Owner's decisions at the design gate and kickoff sign-off |
| 2026-11-29 | Section 11: detection-rule changes are kept only when the held-out eval improves without a trade-off. Written at the owner's direction (decisions of 2026-11-29). | A `.co`/`.io` ending change added 6 false alarms and no catches; the eval caught it |
| 2026-11-29 | Section 6: headers plus at most 64 KiB of the final page as text (ADR-024). Written at the owner's direction (decisions of 2026-11-29). | Item 8 started |
| 2026-11-29 | Section 2 notes the waived module protocol; versions and commands marked as checked; absolute local paths removed from section 10; stale open questions dropped. Written at the owner's direction (pre-publication check, 2026-11-29). | Repo going public; the file said nothing had been run |
