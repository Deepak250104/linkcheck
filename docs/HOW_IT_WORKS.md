# How linkcheck works

This page explains what linkcheck does, how one check runs from start to finish, every check behind the verdict, how it differs from other link checkers, the numbers it has been measured on, and how it was built. The requirements are in [PRD.md](PRD.md). The design decisions (ADRs) are in [ARCHITECTURE.md](ARCHITECTURE.md), and the threat model is in [SECURITY.md](SECURITY.md). Facts here were checked against the code on branch `feat/catch-more` on 2026-11-29.

## 1. What it does

You paste a link and get one of three verdicts, each with reasons in plain words:

| Verdict | When |
|---|---|
| **Likely a scam** | At least one strong signal |
| **Be careful** | At least one medium signal, and no strong one |
| **No warning signs found** | Only notes, or nothing at all |

The verdict is a fixed rule, not a score (FR-11). Under the verdict, the card shows:

- the reasons, strongest first;
- one line saying where the link ends up;
- the hops of the redirect chain, with their status codes and timings;
- key facts: registration date, certificate issuer, blocklist answer;
- the sixteen checks, each marked as flagged, nothing found, not run (with why) or info.

It never says a link is safe. The best verdict is "No warning signs found", because a check can only find signs; it cannot prove their absence.

Nothing is saved to disk and there is no database. The only memory is an in-process cache of domain registration dates (24 hours, up to 10,000 domains), lost on restart. There are no accounts, cookies or analytics. The full link never reaches a log. The log holds the host name, the verdict, the signals that fired, the duration and a request id.

## 2. How one check runs

```mermaid
flowchart TD
    A[Paste a link] --> B[1. Parse once into a ParsedLink]
    B --> C[2-6. Name checks on the typed host]
    B --> D{Follow the link?}
    D -- no --> G
    D -- yes --> E[7. Trace: own redirect loop, guarded at every hop]
    E --> F[16. Read up to 64 KiB of the final page as text]
    E --> G[11-14. Link-only checks, with hop headers]
    F --> H[Name checks on new domains in the chain, the inner link and the refresh target]
    G --> H
    H --> I[8, 10, 15. Lookups for the typed and final host, in parallel]
    I --> J[Stacking: a brand sign plus a context sign about the same domain]
    J --> K[Verdict rule, reasons, destination line, card]
```

Step by step (`check_link()` in `app/check/service.py`):

1. **Parse.** `parse_link()` checks the input, at most 2,048 characters. It finds the host, decodes punycode, and works out the registrable domain from the Public Suffix List (our own loader). Bad input raises `InvalidLink`, and the route answers 422 with a message. The same `ParsedLink` goes to every later step, so the name checks and the tracer can never disagree about the host.
2. **Name checks** (checks 2 to 6) run on the typed host and its path. They are pure functions: no network, no logging. Two kinds of domain return nothing at once:
   - an official domain of a listed brand (accounts.google.com);
   - a domain in the Tranco top 10,000 (FR-32), since an established site is not a lookalike of anything.
3. **Trace** (check 7, only when "Follow the link" is ticked). `trace()` in `app/check/trace.py` runs its own redirect loop. The HTTP client never follows redirects by itself. At every hop it:
   - resolves the name itself (IPv4 only) and requires every address to pass `is_global`;
   - connects to the validated address, with the name in `Host` and in the TLS `sni_hostname`;
   - allows ports 80 and 443 only;
   - sends no cookies, credentials or proxy settings, and uses a fresh connection per hop.

   It stops after 8 hops or 10 seconds. Connect and read timeouts are 3 seconds each. Any blocked address gets the same sentence: "This link points to a private or reserved address, so it was not fetched."
4. **Page read** (check 16). The final hop must answer 200 with `text/html` and no compression; every hop asks for `Accept-Encoding: identity`. If so, the tracer reads at most 64 KiB of the page as raw bytes:
   - within min(2 s, chain time left);
   - with a 256 KiB cap on raw socket bytes, so padded chunked responses cannot keep it busy;
   - never decompressed, never run, never rendered.

   `app/check/page.py` parses the text with the standard library's HTML parser. It takes the title (cleaned and cut to 120 characters), whether there is a password field, where forms send their data, any meta refresh target, and the visible and script text needed for the ClickFix rule.
5. **Link-only checks** (checks 11 to 14) look at the link itself and the hop headers: risky actions on real sites, free hosting, file downloads, links inside links.
6. **Follow-on name checks.** Name checks also run on three other kinds of host:
   - every new registrable domain in the redirect chain (plus the free-hosting check);
   - the link inside the link;
   - the page's meta refresh target.

   The refresh target is checked by name only, never fetched.
7. **Lookups** (checks 8, 10 and 15) run at the same time with `asyncio.gather`, for the typed host and the final host:
   - domain age from rdap.org;
   - the URLhaus blocklist;
   - Cloudflare's security DNS.

   Each takes the host name only. A failure becomes a "not checked" line on the card, never an error page.
8. **Stacking.** `stack()` in `app/check/verdict.py` looks for one specific pair about the same domain, from two different checks:
   - a **brand** finding: a typo, a brand in the wrong place, a wrong ending, a page title naming a brand, or free hosting with a brand name;
   - a **context** finding: a domain under 30 days old, free hosting, or a page asking for a password.

   The pair becomes one strong "combined" reason, for example: "Two signs point at paypal-login.top: it uses a brand name it does not own, and it is a newly registered domain." It looks for that pair only; it does not add up points.
9. **Verdict and card.** `combine()` applies the rule from section 1 and sorts the reasons. The destination line takes the first of these that applies:
   1. not followed;
   2. stopped (with the reason);
   3. starts a file download;
   4. a risky action on a real site;
   5. ends on free hosting;
   6. the official site of a listed brand;
   7. a different site from the one typed;
   8. the same site.

   When the page was read, a second sentence describes the screen, for example: The page is titled “Sign in” and asks for a password.

## 3. The sixteen checks

Strength decides the verdict. A **note** is context only and never raises the verdict.

| # | Check | What it looks at | Signal and strength |
|---|---|---|---|
| 1 | Link format | A name and password before the `@`, a number address instead of a name, a host name that is not valid | medium |
| 2 | Same-look letters | Whether the name reads as a well-known name once look-alike characters are swapped (Unicode confusables, for example a Cyrillic а for a Latin a) | strong |
| 3 | Letter pairs (rn, vv) | `rn` read as `m`, `vv` as `w`, `cl` as `d`, digits read as letters (`paypa1`) | strong |
| 4 | Typos | One edit (missing, extra, swapped or changed letter) from a well-known name of 6 letters or more. The reason names the exact difference | medium |
| 5 | Mixed alphabets | Latin, Cyrillic and Greek letters mixed in one label. The reason names the odd letter | medium; strong when the name also reads as a brand by same-look letters (check 2) |
| 6 | Brand in the wrong place | A brand name in a subdomain, a hyphenated name or the path (`paypal.com.verify-account.top`). A brand name under the wrong ending (`paypal.xyz`) | medium. A wrong ending is a note on a two-letter country ending or an everyday word |
| 7 | Redirects | Every hop with status, host and time. Short-link services are marked. New domains in the chain go through checks 2 to 6 and 12 | Shows the chain; findings about hops appear under their own checks |
| 8 | Domain age | Registration date from RDAP (rdap.org) | medium when under 30 days |
| 9 | Certificate | Issuer and start date of the final site's certificate | info only, not scored (most phishing sites have valid free certificates) |
| 10 | Blocklist | URLhaus host lookup (malware links). Needs `URLHAUS_AUTH_KEY`, otherwise skipped and said so | strong when listed |
| 11 | Risky action on a real site | Real provider links that hand over account access: OAuth consent links, Discord app authorisation, Microsoft, Google and GitHub device sign-in pages | medium |
| 12 | Free hosting or tunnel | Hosts on free hosting or tunnel services, from the Public Suffix List private section plus a hand-made list (`abc.pages.dev`) | note; medium when the host also carries a brand name |
| 13 | File download | Program, script or installer endings (`.exe`, `.js`, `.msi`), double endings (`invoice.pdf.exe`), a download header in the response | medium |
| 14 | Link inside the link | A second address carried in the query (`?url=https://...`). That inner link also goes through checks 2 to 6 and 12 | note |
| 15 | Security DNS (Cloudflare) | A DNS-over-HTTPS query to Cloudflare's security resolver, which blocks known malware and phishing (answer `0.0.0.0` with an extended error) | strong when blocked |
| 16 | Page read | The final page's text, at most 64 KiB, never run | See below |

Page read findings (none on official or Tranco top-10,000 domains):

| Finding | Strength |
|---|---|
| ClickFix lure: the visible text has human-check wording, a Run-box instruction (Win+R) and a paste instruction, and the page script has clipboard code and a shell command (`powershell`, `mshta`, `cmd.exe`) | strong |
| The page title names a brand the domain does not belong to | medium (brand family, so it stacks) |
| A form sends what you type to another site | medium with a password field, note without |
| A password field | note (context family, so it stacks with a brand sign) |
| A meta refresh target | name checks on the target, never fetched |

**Combined** (not a row on the card): a brand finding plus a context finding about the same domain gives one strong reason.

## 4. How it differs from other link checkers

"Link checker" usually means one of two things. Neither works like this.

**Broken-link checkers** (site crawlers, SEO tools) ask whether a link still answers 200 or 404. linkcheck does not care whether the link works. It asks who is behind it and what it wants from you.

**URL reputation scanners** (multi-engine scanners, browser filters, sandbox services) mostly work by sending the full link to many engines or opening it in a real browser. The answer is often a score or "clean". linkcheck differs in these ways:

| | Typical scanner | linkcheck |
|---|---|---|
| Who sees your link | The full link goes to the service and often to dozens of engines, and may be stored or shown to other users | Third parties get the **host name only** (rdap.org, URLhaus, Cloudflare). The full link is never sent on, logged or stored |
| Does it open the page | Often runs the page in a headless browser, which loads hostile scripts | **Never runs a page.** Headers along the chain, then at most 64 KiB of the final page as text |
| Unknown new sites | A blocklist or reputation miss looks clean, so a phishing site from an hour ago passes | Name checks catch lookalikes **with no list at all**: same-look letters, letter pairs, typos, brand in the wrong place, wrong endings |
| The answer | A score, a colour, or "safe/clean" | One of three verdicts from a fixed rule, **each reason naming its evidence** ("paypa1 has 1 where paypal has l"). Never "safe" |
| Weak signs | Each counted alone, or hidden inside a score | Two specific weak signs about the same domain (brand plus new domain, free hosting or a password page) combine into one strong, readable reason |
| Real-site abuse | A real Microsoft or Discord page counts as clean | A risky action on a real site (device sign-in, app consent) is flagged, because the page is genuine and the danger is what it asks you to do |
| Where it ends up | Often only the first address is judged | The whole redirect chain is walked and every new domain is checked, then one sentence says where you land and what that screen asks for |
| Server safety | Not visible to the user | The service fetches addresses strangers type, so it guards against request forgery: own DNS, public IPv4 only, pinned connection, ports 80 and 443, checked again at every hop |
| What it skipped | Rarely said | Every check that did not run says why on the card ("The blocklist check needs a key, so it was not run") |

## 5. Numbers

### Detection, measured

`scripts/eval_names.py` runs the name checks offline on two sets. Last run: 2026-11-29 (Tranco list `K97GW`, Unicode confusables 18.0.0). "Caught" and "flagged" mean a medium or strong signal.

**Made lookalikes.** `scripts/make_lookalikes.py` generates 2,342 fake names from the brand list, by technique. They are made by this project, not real phishing.

| Technique | Example | 2026-11-18 | 2026-11-29 |
|---|---|---|---|
| homoglyph | Cyrillic letters | 102/102 (100%) | 102/102 (100%) |
| rn_for_m | `rnicrosoft` | 20/20 (100%) | 20/20 (100%) |
| vv_for_w | `vvalmart` | 7/7 (100%) | 7/7 (100%) |
| digit_swap | `paypa1` | 97/99 (98.0%) | 97/99 (98.0%) |
| missing_letter | `amazn` | 235/299 (78.6%) | 235/299 (78.6%) |
| extra_letter | `netfliix` | 237/304 (78.0%) | 237/304 (78.0%) |
| swapped_neighbours | `googel` | 229/291 (78.7%) | 229/291 (78.7%) |
| repeated_letter | `paypall` | 155/201 (77.1%) | 154/201 (76.6%) |
| keyboard_neighbour | `amazom` | 237/304 (78.0%) | 237/304 (78.0%) |
| hyphenation | `pay-pal` | 79/98 (80.6%) | 78/98 (79.6%) |
| brand_subdomain | `paypal.example.top` | 103/103 (100%) | 103/103 (100%) |
| brand_keyword | `paypal-login.top` | 206/206 (100%) | 206/206 (100%) |
| wrong_ending | `paypal.xyz` | 0/206 (0%) | 178/206 (86.4%) |
| punycode | `xn--` names | 102/102 (100%) | 102/102 (100%) |
| **all** | | **1,809/2,342 (77.2%)** | **1,985/2,342 (84.8%)** |

Typo-style techniques sit near 78% by design. Brands under 6 letters are not typo-checked (`appl.com`, `eay.com`), because short names give too many false alarms.

**False alarms on real sites (Tranco).** Ranks 1-10,000 are now on the skip list, so measuring there would be circular. The honest figure is the held-out band, ranks 10,001-20,000:

| Set | Before (2026-11-18 rules) | 2026-11-29 |
|---|---|---|
| Held-out ranks 10,001-20,000 | 1.77% | **97 of 10,000 (0.97%)** |
| Ranks 1-5,000 (reference) | 17 of 5,000 (0.34%) | 0% (skip list) |
| Ranks 5,001-10,000 (reference) | 98 of 5,000 (1.96%) | 0% (skip list) |

Most remaining held-out flags are a brand's own unlisted domains (`salesforce-dns.com`, `images-amazon.com`, `slack-imgs.com`). That is expected: the brand list cannot hold every domain a company owns.

A detection-rule change is kept only if this evaluation, run before and after on the same data, raises the catch rate or lowers the held-out false-alarm rate without making the other worse (AGENTS.md section 11). A `.co`/`.io` ending change was rejected this way on 2026-11-29: it added 6 false alarms and no catches.

### Not measured yet

| Measure | Why |
|---|---|
| Share of real phishing links flagged (OpenPhish, Phishing.Database) | The owner downloads the snapshots on a personal network; no phishing data is fetched by agents |
| Speed (median and 95th percentile, 200 sites, follow on and off) | Needs a run on a personal network |
| Page-read findings on real phishing pages | Page checks are tested on fixtures and a local server only; no live phishing page is fetched |

### Tests

- 1,085 tests pass, plus 11 strict expected failures (`.venv/bin/pytest -q -m "not network"`, 2026-11-29). The expected failures are the known misses: brands under 6 letters and names under 4. If one starts passing, the suite fails until it moves to the must-flag table.
- Fixed case tables of must-flag lookalikes and must-not-flag real near-brand names (`tests/test_lookalike_cases.py`).
- Request-forgery tests against a local chain server: a public name redirecting to a private address, the same name checked again at every hop, a redirect to port 8080, cookies never carried between hops, nine hops, slow resolvers and silent servers, padded pages. A wider address matrix covers private, loopback, link-local and reserved ranges.
- One live pinning test, run by hand on a personal network (`-m network`).

### Limits and caps

| Limit | Value |
|---|---|
| Link length | 2,048 characters |
| Checks per client | 10 a minute, 2 at once |
| Checks for the whole service | 60 a minute, 10 at once; every cap answers 429 with `Retry-After` |
| Redirect chain | 8 hops, 10 seconds in total, 3 s connect, 3 s read |
| Ports | 80 and 443 |
| Page read | 64 KiB of text, at most 2 s, 256 KiB of raw socket bytes, uncompressed HTML only |
| Lookups | 3 s each (RDAP, URLhaus), 2 s for the security DNS |
| Domain age threshold | under 30 days |
| Typo check | names of 6 letters or more, one edit |
| Shape and pair checks | names of 4 letters or more |
| Brand list | 103 brands with official domains (`data/brands.json`), plus Tranco names for the shape checks |
| Skip list | the Tranco top 10,000 registrable domains |

### What it cannot see

- Script-made redirects and cloaking: a kit that shows scanners a clean page and victims a phishing page.
- Adversary-in-the-middle kits, and device-code flows where the sign-in page is genuine.
- ClickFix lures written for macOS or Linux, or hidden by obfuscated script.
- Sites reachable only over IPv6 (every IPv6 address is refused).
- Following a link visits it once, so do not paste sign-in, password-reset or unsubscribe links. Untick "Follow the link" to run the name checks only.

## 6. How it was built

- **A portfolio project with a budget.** A budget of 21 hours (stop at 42) across Nov 17-23 2026 for the first build, then a "catch more" round on Nov 29. Python 3.14, FastAPI, httpx, structlog. One plain HTML, CSS and JavaScript page with no build step. No paid services, no database.
- **Docs first.** The product requirements, the architecture with its ADRs, the threat model, the test plan and the code style were written and approved by the owner before any code.
- **Tests first.** Every module started as a failing test. The suite grew from 0 to 1,085 tests.
- **Own code instead of packages** where the job was small: the Public Suffix List loader, edit distance (Damerau-Levenshtein) and the rate limiter. Each new package had to show who publishes it, its downloads, age, last release and licence first.
- **Design gate.** Every card change was drawn in Penpot and approved by the owner before any page code. That includes the destination line and the sixteen-check list.
- **Stricter review where strangers' input meets the network.** The tracer and the rate limiter cannot change without a written plan, an ADR and a `reviewer-critical` pass. The page read (ADR-024) went through three review rounds. They found and fixed a regular-expression slowdown in the meta refresh parser, unsanitised hosts from forms and refresh tags, TLS errors escaping unmapped, and a padded-response attack. The fix for that attack (a raw-byte cap) took a test case from about 2 GB read in 2 s to about 1 MB in 0.03 s.
- **Measured before kept.** Detection changes in the catch-more round (wrong endings, the skip list, stacking, the hop free-hosting check, the security DNS lookup, the page read) were judged against the held-out evaluation, not by feel.
- **Who did what.** The owner made the product and scope decisions and approved every design and doc change. Claude Code wrote the tests and code. Commits carry its co-author line.
