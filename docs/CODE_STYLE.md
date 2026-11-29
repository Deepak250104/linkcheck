# CODE_STYLE.md - linkcheck

Python 3.14 only (the page script is about 50 lines of plain JavaScript and has no build step). Ruff enforces everything it can. This file covers what tools can't check.

## 1. Tooling (enforced, don't argue with it)
| Tool | Config | Runs |
|---|---|---|
| Ruff (lint + format), ruff 0.17.5 | `ruff.toml`: target Python 3.14, line length 100, rule sets `E`, `F`, `I`, `B`, `UP` | CI (GitHub Actions: ruff, then pytest); before each merge |
| Python 3.14 | `.python-version` | local and Render |
| Pinned dependencies | `requirements.txt`, `requirements-dev.txt`, versions with `==` | install |

Fix the code, never loosen lint or formatter settings to get to green. Use the venv binaries directly: `.venv/bin/python`, `.venv/bin/pytest`, `.venv/bin/ruff`, `.venv/bin/uvicorn`. Never a global `pip` or bare `python`.

## 2. Naming
| Thing | Convention | Example |
|---|---|---|
| Modules, functions, variables | snake_case, verb-first for functions | `parse_link`, `resolve_public` |
| Classes (including exceptions, Pydantic models) | PascalCase | `ParsedLink`, `TraceResult`, `InvalidLink` |
| Constants | SCREAMING_SNAKE | `MAX_HOPS` |
| Signal check ids | short snake_case strings | `lookalike_skeleton` |
| Tests | one file per module, `test_<module>.py` | `tests/test_skeleton.py` |

## 3. Structure
Follows the plan's file list (the layout is the contract; do not restructure without a decision):
- `app/`: `main.py` (routes, loads lists at start), `config.py` (reads environment variables once; limits and timeouts live here), `logs.py`, `ratelimit.py`, `schemas.py`.
- `app/check/`: `parse`, `psl`, `skeleton`, `brands`, `lookalike`, `trace`, `rdap`, `urlhaus`, `verdict`, `service`.
- `app/static/`: `index.html`, `style.css`, `app.js`.
- `data/`: `brands.json` committed; four downloaded files ignored by git.
- `scripts/`, `tests/` (one test file per module, plus `tests/chain_server.py`), `docs/`.
- Module function names and returns are the contract between modules (plan, "Interfaces between modules"). Tests are written against them.
- Read environment variables only through `app/config.py`, not inline `os.environ`.
- One parser: the same `ParsedLink` goes to the name checks and to the tracer.
- A file over about 250 lines, or a function over about 50, is a signal to split.
- Imports: standard library, third party, then local.

## 4. Types
- Type hints on every function signature and return, including tests' helpers.
- Pydantic models in `schemas.py` for the request and response; request model uses `extra="forbid"`.
- Prefer early returns over nesting.
- Standard library first (`ipaddress`, `unicodedata`); a new dependency needs the package vetting from SECURITY.md (S3).

## 5. Errors
- Bad input raises `InvalidLink` with a plain-word message; the route turns it into `422` with `message`.
- Network failures never become `500`. A failure in tracing or in the domain-age or blocklist step adds a sentence to `not_checked` and the request still returns `200`.
- Blocked addresses all give the same sentence: "This link points to a private or reserved address, so it was not fetched." Nothing about what was found there.
- Never swallow errors with a bare `except:` or a silent `pass`. Catch the specific exception, and log or report it once at the boundary that handles it.
- Never loosen the address policy from request data. The policy is a `trace()` parameter, strict by default.

## 6. Logging
- structlog, set up in `app/logs.py`, with a `request_id` on every line (request-id middleware).
- One log line per check: host, verdict, signals fired, duration, `request_id`. Log every outcome-changing branch and every external call (RDAP, URLhaus) without the full link.
- Never log the full link, its path or its query (tokens), the `URLHAUS_AUTH_KEY`, or other secrets. Log the host only.
- Use the structured logger, not `print`, outside one-off scripts in `scripts/`. uvicorn's access log is off.

## 7. Comments and docs
- Comment *why*, not *what*. Mark a deliberate shortcut with `# ponytail: <limit>, <upgrade path>`.
- Public functions in `app/check/` get a one-line docstring.
- Page text is set with `textContent`, never `innerHTML` (in `app.js`).

## 8. Git
| Rule | Example |
|---|---|
| Branch per change | `feat/tracer`, `fix/psl-wildcard`, `spike/rdap-bootstrap` |
| Commit messages | Conventional style: `feat(trace): pin connection to validated address` |
| Claude co-author line on commits | The `Co-Authored-By:` trailer that the Claude Code session supplies, unchanged (owner decision: Claude attribution on commits) |
| Small PRs | under about 400 lines changed where possible |
| Never commit | `.env*` (except `.env.example`), keys, downloaded data files, phishing-feed snapshots, build output |
| Before the first push | run gitleaks (see SECURITY.md); push waits for the owner's go-ahead at the deploy gate |

## Open questions
- Ruff config was not in the plan. Chosen at kickoff: `ruff.toml` with `E`, `F`, `I`, `B`, `UP`. Change it by editing section 1, not by loosening it to get to green.
- The template said Ruff for Python 3.12; the project is Python 3.14, so the target is 3.14.
- Whether commit messages follow Conventional Commits is taken from the template; the sources only fix the branch prefix and the attribution.

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-17 | Python-only; front-end framework sections removed; layout, errors and logging from the plan | Replace the template with the linkcheck decisions |
