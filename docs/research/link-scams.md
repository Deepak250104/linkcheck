# How people are scammed through links, and what linkcheck can see

Research for scope round 3 (ADR-019, ADR-020). Pages read on 2026-11-17. No suspicious link was opened or submitted to any scanner.

## 1. Scam types and what is visible without running the page

| Scam | What the link looks like | Visible from the link, the redirect chain or headers? | Covered by |
|---|---|---|---|
| Fake bank, delivery or toll page | A newly registered lookalike domain, or the brand name in the wrong place | Yes | Checks 2 to 6, domain age; brand groups added in round 3 |
| Fake Discord or Steam login, fake Nitro gift | Lookalike names such as `dlscord.com` or `diiscord.com` (Kaspersky) | Yes, once the brands are in the list | Checks 2 to 6 with the gaming and chat group |
| Account access granted by the victim: Discord app authorization, QR login, device-code sign-in | A genuine site. In the Tycoon 2FA device-code chain the sign-in happens on the real Microsoft page (eSentire) | Only by recognising the action; the domain is real | Check 11 `risky_action` |
| Free hosting and tunnels | Hosts under `workers.dev`, `pages.dev`, `trycloudflare.com`, `r2.dev`, `vercel.app`. The parent domain is trusted, so its subdomains inherit that trust (Interisle, Fortra, Security Boulevard) | Yes | Check 12 `shared_hosting` |
| Redirect chains through trusted services | A tracking link that answers 307 to a disposable `workers.dev` host (eSentire) | Yes for real redirects; a link carried in the query needs its own check | Check 7 and check 14 `nested_link` |
| Malware downloads, including token stealers | A file link, sometimes on a trusted host such as Discord's own file servers (Kaspersky) | Yes: extension and download headers | Check 13 `download` |
| "Paste this command to verify" (ClickFix) | An ordinary-looking page | Only by reading the page text | Planned: static page read (FR-31, iteration 2) |
| Adversary-in-the-middle kits | The page is built in the browser from an encrypted blob; visitors from security vendors or cloud networks are sent to a real Microsoft page (eSentire) | Mostly no, even with a browser | Not covered; stated in the README limits |

Scale: about 74% of phishing domains are registered by the attacker and 26% are compromised sites (Interisle, Phishing Landscape 2026). That is why domain age and lookalike checks carry weight.

## 2. Ways to inspect a link in isolation

| Option | Free quota | Full link sent to a third party? | Results visible to others? | Limit that matters |
|---|---|---|---|---|
| urlscan.io | Per day: 5,000 public, 1,000 unlisted, 50 private | Yes | Public and unlisted: yes. Private: no | Personal, non-commercial licence |
| Cloudflare URL Scanner | Not confirmed | Yes | Public by default; unlisted is open to anyone with the scan id | Needs a Cloudflare account and token |
| Google Safe Browsing, Lookup API v4 | No cost; quota number not confirmed | Yes | Not applicable | Non-commercial use only |
| Google Safe Browsing, Update API v4 | Same | No: hash prefixes only | Not applicable | Non-commercial; needs a local database |
| VirusTotal public API | 4 requests a minute, 500 a day | Yes | Not confirmed | Not for commercial products or services |
| Cloudflare 1.1.1.2 security DNS | Free; no limit listed | Host name only | Not applicable | Blocked names answer `0.0.0.0` |
| Own headless browser | Not applicable | No | No | Not realistic on Render's free tier; loads hostile pages inside the service |
| Static read, never run (chosen for iteration 2) | Not applicable | No | No | Cannot see pages that are built by script |

## 3. What this means for linkcheck
- Running nothing is the isolation. A sandbox protects a checker from code it runs; linkcheck runs none, so the remaining risks are oversized or compressed responses, which a byte cap handles.
- No option makes "safe" a claim the service can make: kits detect scanners and show them a clean page. The third verdict stays "No warning signs found".
- Sending the full link to a third-party scanner would break the promise that the link is not stored or shared.

## 4. Not confirmed
- The exact link formats for Discord app authorization and QR login were not in the sources read; they are verified against Discord's own documentation before check 11 is written.
- Free-hosting abuse counts: the only hard numbers found are Fortra's from 2024 (Workers 2,447 to nearly 5,000 incidents; Pages 460 to 1,370). Later articles repeat them.
- Render's free-tier memory and Chromium's memory per page were not found on official pages.

## Sources
- Interisle, Phishing Landscape 2026, malicious domains: https://interisle.substack.com/p/phishing-landscape-2026-malicious
- Interisle, Phishing Landscape 2026, free web hosting: https://interisle.substack.com/p/phishing-landscape-2026-how-phishers
- eSentire, Tycoon 2FA operators adopt OAuth device code phishing: https://www.esentire.com/blog/tycoon-2fa-operators-adopt-oauth-device-code-phishing
- Kaspersky, Discord scams: https://www.kaspersky.com/resource-center/threats/discord-scams
- Fortra, pages.dev and workers.dev abuse: https://emailsecurity.fortra.com/blog/cloudflares-pagesdev-and-workersdev-domains-increasingly-abused-phishing
- Security Boulevard, Cloudflare services abused (March 2026): https://securityboulevard.com/2026/03/the-unintentional-enabler-how-cloudflare-services-are-abused-for-credential-theft-and-malware-distribution/
- APWG, Phishing Activity Trends Report, 2nd Quarter 2026: https://docs.apwg.org/reports/apwg_trends_report_q2_2026.pdf
- urlscan.io pricing and terms: https://urlscan.io/pricing/ and https://urlscan.io/terms/
- Cloudflare URL Scanner: https://developers.cloudflare.com/radar/investigate/url-scanner/
- Google Safe Browsing v4 Lookup and Update APIs: https://developers.google.com/safe-browsing/v4/lookup-api and https://developers.google.com/safe-browsing/v4/update-api
- VirusTotal public API: https://docs.virustotal.com/reference/public-vs-premium-api
- Cloudflare 1.1.1.2: https://developers.cloudflare.com/1.1.1.1/setup/
- Render free tier: https://render.com/docs/free

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-17 | Written | Owner asked for research on link scams and isolated checking |
