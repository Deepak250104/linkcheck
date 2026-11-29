# linkcheck

Check a link before you click it.

## What it is
A public web page where anyone pastes a link and sees where it really ends up, whether its name imitates a well-known site, how old the domain is, and whether a public blocklist lists it. The answer is one of three verdicts with reasons in plain words: "Likely a scam", "Be careful" or "No warning signs found". It never opens the page in a browser, and it never says a link is safe.

Sixteen checks sit behind it: parse, three lookalike checks, mixed scripts, brand in the wrong place, redirect chain, domain age, certificate, blocklist, four link-only checks (risky action on a real site, free hosting or tunnel, file download, link inside the link), Cloudflare's security DNS and a static read of the final page's text (at most 64 KiB, never run). A brand signal and a context signal about the same domain (a new domain, free hosting, or a page asking for a password) combine into one strong reason. How it all works, every check and every measured number: [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md). Requirements: [docs/PRD.md](docs/PRD.md).

## What it looks like
Screenshots of the running app (local, 2026-11-30).

| Start page (desktop) | A lookalike, name checks only (desktop) |
|---|---|
| ![Start page with the link box, the Follow the link option and the How well it works table](docs/screenshots/1-desktop-empty.png) | ![Likely a scam: the name part paypa1 reads as paypal, with the sixteen checks in two columns](docs/screenshots/2-desktop-likely-scam.png) |

| A followed link (phone, 375 px) | Approved design board (Penpot) |
|---|---|
| ![No warning signs found for example.com, with where it goes, the page title, notes and the sixteen checks](docs/screenshots/3-mobile-followed.png) | ![The approved Penpot board for the result card with the destination line and sixteen checks](docs/design/v4/3-mobile-375-light-result-destination-line-16-checks.png) |

Every layout change was drawn in Penpot and approved before any page code; all boards are in [docs/design/](docs/design/), and the spec is [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md).

## Status
**Code built, not deployed.** The test suite passes: 1,085 passed and 11 strict xfails (the known misses listed under Limits), run on 2026-11-29; CI runs ruff and the same suite on every push. There is no running service and no live link yet. Real-phishing runs, the second sample and the speed runs are still to do (see Evaluation).

## How this was built
- A portfolio project with a fixed budget: 21 hours (raised from 15 to 18 on 2026-11-17 when the owner added more data on the result card, measured results on the page and wider test sets, then to 21 when four link-only checks and a wider brand list were added), Nov 17 to Nov 23 2026, no paid services.
- Docs first: the product requirements, architecture decisions (ADRs), threat model and test list were written and approved before any code.
- Tests first, one test file per module: write the test, watch it fail, then write the code.
- The plan was for the owner to write a short design note per module and answer quiz questions afterwards. That step was waived on 2026-11-17 for the tracer and limiter and for the whole build on 2026-11-18, because this is a fast portfolio build. Claude Code wrote the tests and the code. Commits carry Claude's co-author line.
- The page is drawn in Penpot and approved before any page code.
- The part that fetches strangers' links gets a stricter review, and its pinning recipe is tested live by hand before the tracer is written.
- A second round on 2026-11-29 ("catch more") added wrong-ending squats, a skip list of established sites, signal stacking, the free-hosting check on every hop, Cloudflare's security DNS, the destination line and the static page read. Each detection change was kept only if the held-out evaluation improved; the page read (ADR-024) passed three `reviewer-critical` rounds.

## Limits
What the checker is designed not to do (from the PRD non-goals and architecture), plus the misses the test suite pins down:
- It does not run page scripts, so a redirect made by a script can be missed. A `meta refresh` target gets name checks but is never fetched. It does not take screenshots or scan files. It reads headers and at most 64 KiB of the final page as text, never the rest of it, and only uncompressed HTML.
- The ClickFix check catches the Windows lure only (Run box, paste, clipboard script, shell command); macOS and Linux variants and obfuscated scripts are missed.
- Cloaking (a kit that shows scanners a clean page), adversary-in-the-middle kits and device-code flows are out of reach: in a device-code flow the sign-in page is genuine and a stranger started it, so only the link itself can be warned about, not the page.
- It fetches over IPv4 only. Every IPv6 address is refused, so a site reachable only over IPv6 shows as "could not be reached".
- Following a link visits it once. Do not paste sign-in, password-reset or unsubscribe links; unticking "Follow the link" runs name checks only.
- Known misses in the name checks (strict xfails in `tests/test_lookalike_cases.py`):

| Miss | Example | Why |
|---|---|---|
| Brand under 6 letters, typo checks | `appl.com`, `chasse.com`, `ap-ple.com`, `eay.com`, `paple.com`, `ebbay.com` | Below the typo threshold of 6 letters |
| Name under 4 letters | `ubr.com` | Below the minimum name length of 4 |

- Domain age depends on rdap.org, which limits requests; when it cannot answer, the card says "age unknown".
- The blocklist check needs a URLhaus Auth-Key; without one it is skipped and the card says so.
- The list of well-known brands is hand-made and incomplete.
- The free host sleeps after 15 minutes without traffic, so the first check after a quiet spell can take about a minute.
- No availability promise. No accounts, no cookies, no analytics. The full link is never logged or stored; the log holds the site name, the verdict, the signals fired, the duration and a request id.
- Not directed at children.

## Data and licences
Downloaded at build time and checked by SHA-256; not committed to the repo.

| Data | Use here | Terms (from the project's notes, not legal advice) |
|---|---|---|
| Tranco top sites list (list id K97GW, top 20,000) | Well-known names, the skip list (ranks 1-10,000) and the held-out false-alarm set (ranks 10,001-20,000) | Non-commercial use only, so this project is free and non-commercial; cite Tranco with the list id (citation below) |
| Unicode confusables 18.0.0 | Same-look character mapping | Unicode License V3; downloaded from unicode.org at build time, not redistributed |
| Public Suffix List and its test vectors (publicsuffix/list, pinned commit `09c1b150`) | Finding the registrable domain | Mozilla Public License 2.0 (publicsuffix.org); downloaded at build time, not modified, not redistributed |
| URLhaus (abuse.ch) | Blocklist lookup | Free under fair use; needs an Auth-Key |
| rdap.org | Domain registration date | Limit of 10 requests in 10 seconds; answers cached 24 hours |
| Cloudflare security DNS (`security.cloudflare-dns.com`) | Malware and phishing block lookup; host name only | Public resolver; only the host name is sent; terms not reviewed |
| OpenPhish community feed | Evaluation test data only; kept outside the repo and out of the live service | Personal use only |
| Second phishing list (optional) | Evaluation test data only, beside OpenPhish; name checks only, offline | Phishing.Database (MIT licence, attribution); not run yet. Its data-host terms are read before it is used; if they do not allow it, it is skipped and this row says so |
| `data/brands.json` | 103 brands with official domains, link shorteners and free hosts | Hand-made and incomplete; committed |

Pinned versions: Tranco list id `K97GW`, Unicode confusables 18.0.0 and Public Suffix List commit `09c1b150f33c6145a73afcf7db0fb872fc54b4d1`, all set in `scripts/fetch_data.py`.

Tranco citation: Victor Le Pochat, Tom Van Goethem, Samaneh Tajalizadehkhoob, Maciej Korczyński and Wouter Joosen, "Tranco: A Research-Oriented Top Sites Ranking Hardened Against Manipulation," Proceedings of the 26th Annual Network and Distributed System Security Symposium (NDSS 2019). List used: K97GW, available at https://tranco-list.eu/list/K97GW.

## Evaluation
Four test sets, defined in [docs/PRD.md](docs/PRD.md) section 2. The made-lookalike and Tranco rows come from `scripts/eval_names.py` (output in the git-ignored `eval_out/`), run on 2026-11-18 (before the catch-more round) and on 2026-11-29 (after it), on the same data: Tranco list `K97GW`, confusables 18.0.0. The rest are not run yet.

| Set | Measure | Before (2026-11-18) | After (2026-11-29) |
|---|---|---|---|
| Made lookalikes: `homoglyph` | Share caught | 102 of 102 (100.0%) | 102 of 102 (100.0%) |
| Made lookalikes: `rn_for_m` | Share caught | 20 of 20 (100.0%) | 20 of 20 (100.0%) |
| Made lookalikes: `vv_for_w` | Share caught | 7 of 7 (100.0%) | 7 of 7 (100.0%) |
| Made lookalikes: `digit_swap` | Share caught | 97 of 99 (98.0%) | 97 of 99 (98.0%) |
| Made lookalikes: `missing_letter` | Share caught | 235 of 299 (78.6%) | 235 of 299 (78.6%) |
| Made lookalikes: `extra_letter` | Share caught | 237 of 304 (78.0%) | 237 of 304 (78.0%) |
| Made lookalikes: `swapped_neighbours` | Share caught | 229 of 291 (78.7%) | 229 of 291 (78.7%) |
| Made lookalikes: `repeated_letter` | Share caught | 155 of 201 (77.1%) | 154 of 201 (76.6%) |
| Made lookalikes: `keyboard_neighbour` | Share caught | 237 of 304 (78.0%) | 237 of 304 (78.0%) |
| Made lookalikes: `hyphenation` | Share caught | 79 of 98 (80.6%) | 78 of 98 (79.6%) |
| Made lookalikes: `brand_subdomain` | Share caught | 103 of 103 (100.0%) | 103 of 103 (100.0%) |
| Made lookalikes: `brand_keyword` | Share caught | 206 of 206 (100.0%) | 206 of 206 (100.0%) |
| Made lookalikes: `wrong_ending` | Share caught | 0 of 206 (0.0%) | 178 of 206 (86.4%) |
| Made lookalikes: `punycode` | Share caught | 102 of 102 (100.0%) | 102 of 102 (100.0%) |
| Made lookalikes: all techniques | Share caught | 1,809 of 2,342 (77.2%) | **1,985 of 2,342 (84.8%)** |
| Legitimate sites, held-out Tranco ranks 10,001-20,000 | False alarm rate | 1.77% | **97 of 10,000 (0.97%)** |
| Legitimate sites, Tranco ranks 1-5,000 (reference) | False alarm rate | 17 of 5,000 (0.34%) | 0 (skip list) |
| Legitimate sites, Tranco ranks 5,001-10,000 (reference) | False alarm rate | 98 of 5,000 (1.96%) | 0 (skip list) |
| Real phishing (OpenPhish snapshot, name checks only) | Share flagged, overall | not measured yet (owner downloads the snapshot) | not measured yet |
| Real phishing, links with a brand in the host | Share flagged | not measured yet | not measured yet |
| Second phishing sample (Phishing.Database, if its data-host terms allow) | Share flagged | not measured yet | not measured yet |
| Speed, 200 legitimate sites, follow on | Median and 95th percentile | not measured yet (owner runs it on a personal network) | not measured yet |
| Speed, 200 legitimate sites, name-only | Median and 95th percentile | not measured yet | not measured yet |

"Caught" and "flagged" mean a medium or strong signal. The made lookalikes are generated by this project (`scripts/make_lookalikes.py`), so they are not real phishing and the rate says little about real attacks.

Since 2026-11-29 the Tranco top 10,000 is a skip list (an established site is not a lookalike of anything), so measuring false alarms there would be circular: those rows are 0 by construction and kept for reference only. The honest false-alarm figure is the held-out band, ranks 10,001-20,000. Most of its 97 flags are a brand's own unlisted domains (`salesforce-dns.com`, `images-amazon.com`). Speed excludes the cold start.

Numbers are reported as measured, with no pass mark. A detection-rule change is kept only if this evaluation improves the catch rate or the held-out false-alarm rate without making the other worse (AGENTS.md section 11). The test suite also holds fixed case tables of must-flag lookalikes and must-not-flag legitimate near-brand names; the known misses are in Limits. The measured numbers are copied into the static "How well it works" section on the page, each with its data date; its speed row stays pending until the speed run.

## Run it
These commands were run during the build and the test suite covers the code they start (Python 3.14 and uv assumed). `requirements-dev.txt` and `scripts/` exist; there is no Makefile.

```bash
cd linkcheck             # the cloned repo folder
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python -r requirements-dev.txt
.venv/bin/python scripts/fetch_data.py
.venv/bin/pytest -q -m "not network"
lsof -i :8000            # no output means the port is free
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

## Docs
| File | What is in it |
|---|---|
| [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) | What it does, how a check runs, all sixteen checks, how it differs, every number |
| [docs/PRD.md](docs/PRD.md) | Requirements, stories, roadmap |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Design, flows, decisions (ADRs) |
| [docs/SECURITY.md](docs/SECURITY.md) | Threat model, guards, secrets |
| [docs/TESTING.md](docs/TESTING.md) | Test strategy and required cases |
| [docs/CODE_STYLE.md](docs/CODE_STYLE.md) | Conventions |
| [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) | Page design, approved 2026-11-17; images in `docs/design/v2/` |
| [docs/plans/iteration-1.md](docs/plans/iteration-1.md) | The coding plan |
| [docs/TASK.md](docs/TASK.md) | The active task |
| [AGENTS.md](AGENTS.md) | Rules for AI coding agents |

## Deployment
The code is public on GitHub, and CI runs ruff and the test suite on every push. Planned hosting: one Render free web service from this repo. Not deployed yet, so there is no live link.

## Licence
MIT licence, copyright (c) 2026 Deepak. See [LICENSE](LICENSE). The downloaded data files keep their own terms (see [Data and licences](#data-and-licences)).

## Changelog
- **2026-11-30**: Screenshots and the approved design board added; desktop check list fixed to two columns of eight.
- **2026-11-29**: Pre-publication pass: Tranco citation, data licence rows, clone-relative run command; CI fetches the pinned data.
- **2026-11-29**: Catch-more round measured: status, limits, data and evaluation updated with before and after numbers and the held-out false-alarm band; new [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).
- **2026-11-18**: Evaluation filled for made lookalikes and Tranco; limits list the known misses, cloaking, adversary-in-the-middle, device-code flows, IPv6 and page scripts.
- **2026-11-18**: Code built (841 passed, 20 strict xfails); module design notes and quizzes waived for a fast portfolio build.
- **2026-11-17**: Fourteen checks (was ten), about 90 brands (was about 50), budget 21 hours (was 18): scope round 3.
- **2026-11-17**: Design approved; second phishing list named.
- **2026-11-17**: Budget 18 hours; second phishing sample, per-technique catch rate, known misses and the page section added.
- **2026-11-17**: Pre-build skeleton from the approved docs.
