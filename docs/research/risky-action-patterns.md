# Risky-action link patterns, verified against provider documentation

Research for check 11, `risky_action` (T27 in `docs/plans/iteration-1.md`, FR-27 in `docs/PRD.md`, ADR-019 in `docs/ARCHITECTURE.md`). Pages read on 2026-11-17. Rule from FR-27: a pattern with no recorded official source is not shipped. No provider URL, phishing page or scanner was opened or submitted; only documentation pages were fetched.

These are genuine provider hosts. The domain is real, so name checks say nothing; the signal comes from recognising the action in the URL alone. Strength stays "medium, never strong" (plan, signal strengths for checks 11 to 14).

## 1. Result table

"Verified" means the documentation page shows the host, the path and the parameter. "Do not ship" means the pattern is not in an official provider document, or the documentation does not show that exact shape.

| Provider | Pattern | URL shape | Risky parameters | Official source | Status |
|---|---|---|---|---|---|
| Discord | App authorization, user flow (access token for the app) | `https://discord.com/oauth2/authorize?client_id=<id>&response_type=code&scope=<scopes>&redirect_uri=<url>&state=<x>` | `scope` (space-separated, `%20` in the URL) containing any account-level scope in section 2; `response_type=code` or `token`; `redirect_uri` (an address the app owner controls) | Discord OAuth2 docs | Verified |
| Discord | App authorization, bot install | `https://discord.com/oauth2/authorize?client_id=<id>&scope=bot&permissions=<int>` (no `response_type`, no `redirect_uri`) | `scope` contains `bot`; `permissions` integer; Administrator is bit `1 << 3`, value 8 (so `permissions` has bit 8 set, for example `permissions=8`) | Discord OAuth2 docs; Discord permissions docs | Verified |
| Discord | App authorization with only `client_id` | `https://discord.com/oauth2/authorize?client_id=<id>` | No `scope`: the app's default install settings from its developer portal apply, so the URL alone does not show the scopes | Discord OAuth2 docs ("only `client_id` is provided") | Verified, but scopes are not visible from the link; say so in the reason |
| Discord | `/api/oauth2/authorize` | `https://discord.com/api/oauth2/authorize?...` | Same parameters presumed | Not on the OAuth2 docs page read; the docs show only `/oauth2/authorize` | Unverified, do not ship (see section 5) |
| Discord | QR-code / remote login | `https://discord.com/ra/<fingerprint>` | The path `/ra/<fingerprint>` | Not in Discord's developer docs or support pages. Only community write-ups (Userdoccers, discord.neko.wtf) show it | Unverified, do not ship |
| Microsoft | Device-code sign-in page | `https://microsoft.com/devicelogin` | None in the URL. The user types a code; the code is not in the URL (`verification_uri_complete` "is not included or supported") | Microsoft Learn: device authorization grant; MSAL Java device code flow | Verified (host and path from the MSAL Java page; "code typed by user" from the device-grant page) |
| Microsoft | `login.microsoftonline.com/common/oauth2/deviceauth` | Page where a device code is entered | None known | Not on any Microsoft Learn page I could read; the device-grant page names only `/devicecode` (the API endpoint the app calls) and the user-facing `verification_uri` without a value | Unverified, do not ship |
| Microsoft | `aka.ms/devicelogin` | Short alias | None | Mentioned only in a search snippet for an Azure Sphere page; the page itself was not read | Unverified, do not ship |
| Google | Device-code sign-in page | `https://www.google.com/device` | None in the URL; the user types the code | Google OAuth 2.0 for TV and limited-input devices: example response `"verification_url": "https://www.google.com/device"` | Verified (host is `www.google.com`, path `/device`) |
| GitHub | Device-code sign-in page | `https://github.com/login/device` | None in the URL; the app shows the code and the user enters it there | GitHub Docs: authorizing OAuth apps, device flow | Verified |
| Microsoft | OAuth consent link | `https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize?client_id=<id>&response_type=code&redirect_uri=<url>&scope=<scopes>` | `scope` with data permissions such as `https://graph.microsoft.com/mail.read`; `offline_access` (issues a refresh token, long-lived access); `prompt=consent`; `{tenant}` is `common`, `organizations`, `consumers` or a tenant id | Microsoft Learn: auth code flow (example requests `openid`, `offline_access` and `mail.read`); Microsoft Defender docs on illicit consent grants | Verified |
| Google | OAuth consent link | `https://accounts.google.com/o/oauth2/v2/auth?client_id=<id>&redirect_uri=<url>&response_type=code&scope=<scopes>` | `scope` with Gmail or Drive scopes (section 3); `access_type=offline` (refresh token, access while the user is away); `prompt=consent` | Google OAuth 2.0 for web server applications; Google OAuth 2.0 scopes list | Verified |
| GitHub | OAuth consent link | `https://github.com/login/oauth/authorize?client_id=<id>&scope=<scopes>&redirect_uri=<url>` | `scope` (space-separated, `%20`) containing `repo`, `admin:org`, `delete_repo`, `workflow`, `admin:public_key`, `admin:repo_hook`, `write:packages`, `codespace`, `user`, `user:email`, `gist` and similar | GitHub Docs: authorizing OAuth apps; scopes for OAuth apps | Verified |

## 2. Discord app authorization in detail

Host and path: `discord.com/oauth2/authorize`. The docs moved from `discord.com/developers/docs/...` to `docs.discord.com/developers/topics/oauth2` (301 on 2026-11-17).

Parameters as documented:

| Parameter | Meaning (from the docs) |
|---|---|
| `client_id` | The application's id |
| `response_type` | `code` (authorization code grant, also used for webhooks) or `token` (implicit grant). Required for user flows; omitted for plain bot install |
| `scope` | Space-separated scopes, `%20` in the URL. Must include `bot` for a bot |
| `redirect_uri` | A redirect URI registered for the app, URL-encoded |
| `state` | CSRF value |
| `prompt` | `consent` re-shows the screen; `none` skips it. Passthrough scopes `bot` and `webhook.incoming` always need authorization |
| `integration_type` | `0` guild install, `1` user install; only relevant with `applications.commands` |
| `permissions` | Integer permission bitfield for the bot |
| `guild_id`, `disable_guild_select` | Preselect (and lock) the server in the bot flow |

Examples printed on the docs page (the docs' own sample ids, not real apps):

- `https://discord.com/oauth2/authorize?response_type=code&client_id=157730590492196864&scope=identify%20guilds.join&state=15773059ghq9183habn&redirect_uri=https%3A%2F%2Fnicememe.website&prompt=consent&integration_type=0`
- `https://discord.com/oauth2/authorize?client_id=157730590492196864&scope=bot&permissions=1`
- `https://discord.com/oauth2/authorize?response_type=code&client_id=157730590492196864&scope=webhook.incoming&state=15773059ghq9183habn&redirect_uri=https%3A%2F%2Fnicememe.website`

Scope descriptions, quoted from the docs, for the scopes you asked about:

| Scope | Documented meaning | Reading for the reason text |
|---|---|---|
| `identify` | `/users/@me` returns user info without `email` | Sees your profile |
| `email` | `/users/@me` returns the user's `email` | Sees your email address |
| `guilds` | `/users/@me/guilds` returns basic info about the user's guilds | Sees your server list |
| `guilds.join` | Lets the app add users to a guild via the add-guild-member endpoint | Can add you to servers |
| `guilds.members.read` | Returns the user's member info in a guild | Sees your member info in a server |
| `connections` | `/users/@me/connections` returns linked third-party accounts | Sees your linked accounts |
| `bot` | Places the bot in the user's selected guild | Adds a bot to a server you pick |
| `applications.commands` | Adds commands to a guild; included by default with `bot` | Adds slash commands |
| `webhook.incoming` | Generates a webhook returned in the token response | Gets a webhook that can post in a channel |
| `messages.read` | For the local RPC server, reads messages from all client channels; otherwise limited to channels and guilds the app creates | Reads messages (RPC form) |
| `rpc` | Local RPC access, controls the user's local client; approved partners only | Controls your Discord app |
| `gdm.join` | Lets the app add users to a group DM | Can add you to group chats |
| `relationships.read` | Friends list, pending requests, blocked users | Sees your friends list |
| `dm_channels.read` | Info about DMs and group DMs; approved partners only | Sees your DM list |

Also in the docs: `identify.premium`, `role_connections.write`, `voice`, `activities.read`, `activities.write`, the `rpc.*` family and the `applications.*` family. The docs say several are approved partners only.

Permissions: Discord's permissions page gives `ADMINISTRATOR` as `0x0000000000000008 (1 << 3)`, description "Allows all permissions and bypasses channel permission overwrites". So `permissions=8` is Administrator alone, and any integer with bit 8 set includes it (test with `permissions & 8`). The bot flow in the docs also notes that a bot marked public can be added by anyone with the URL.

Suggested tiers for the signal (a proposal for the owner's design note, not from the docs). Reason text names the scopes found in the link; unknown scopes are listed as is. Medium for: any of `guilds.join`, `gdm.join`, `webhook.incoming`, `messages.read`, `rpc*`, `relationships.read`, `dm_channels.read`, `email`, `connections`, `bot` with the Administrator bit, `response_type=token`. A bare `identify` or `identify guilds` is a lower-risk case; whether it gives a signal at all is the owner's call.

## 3. Consent scopes (Microsoft, Google, GitHub)

Microsoft: the auth-code-flow page uses `openid`, `offline_access` and `https://graph.microsoft.com/mail.read` as its example, says `refresh_token` is only issued when `offline_access` was requested, and says `prompt=consent` "triggers the OAuth consent dialog". The Defender page describes the attack: an attacker registers an app that "requests access to contact information, email, or documents", tricks a user into consenting, and the app then "has account-level access to data without the need for an account in the organization"; password resets and MFA do not remove it. It names no scope list, so the risky-scope list for Microsoft is limited to what the examples show: `mail.read` (and, by the same pattern, other `graph.microsoft.com/*` data scopes) and `offline_access`. The docs also warn that some permissions are admin-restricted, for example `Directory.ReadWrite.All`.

Google: Gmail scope descriptions as listed on the scopes page:

| Scope | Documented description |
|---|---|
| `https://mail.google.com/` | Read, compose, send, and permanently delete all your email from Gmail |
| `.../auth/gmail.readonly` | View your email messages and settings |
| `.../auth/gmail.modify` | Read, compose, and send emails from your Gmail account |
| `.../auth/gmail.send` | Send email on your behalf |
| `.../auth/gmail.compose` | Manage drafts and send emails |
| `.../auth/gmail.settings.sharing` | Manage your sensitive mail settings, including who can manage your mail |
| `.../auth/gmail.settings.basic` | See, edit, create, or change your email settings and filters in Gmail |
| `.../auth/drive` | See, edit, create, and delete all of your Google Drive files |

`access_type=offline` is documented as returning a refresh token so the app can act "even when the user isn't present at the browser". The scopes page, as far as it was read, does not mark scopes sensitive or restricted (see section 5).

GitHub: from the scopes page, `repo` is "full access to public and private repositories including read and write access to code, commit statuses...", `delete_repo` "Grants access to delete adminable repositories", `admin:org` "Fully manage the organization and its teams, projects, and memberships", `workflow` "add and update GitHub Actions workflow files", `admin:public_key` "Fully manage public keys", `admin:repo_hook` repository hook access, `write:packages` upload or publish packages, `codespace` create and manage codespaces. Scopes are space-separated, `%20` in the URL.

Whether consent links belong in iteration 1 is a scope question: FR-27 lists only Discord app authorization, Discord QR login and device-code pages. The three consent patterns are verified here if the owner wants to extend FR-27; the plan does not include them today.

## 4. Device-code pages

| Provider | Page | Code in the URL? | Source wording |
|---|---|---|---|
| Microsoft | `https://microsoft.com/devicelogin` | No. The user types it. The device-grant page says the `verification_uri_complete` field "is not included or supported at this time" | MSAL Java: "go to a URL, for instance, `https://microsoft.com/devicelogin`, and enter the code" |
| Google | `https://www.google.com/device` | No. Typed by the user; `verification_url_complete` is not mentioned | Example response `"verification_url": "https://www.google.com/device"` |
| GitHub | `https://github.com/login/device` | No. The device shows the code; the user enters it at the page | `verification_uri` is `https://github.com/login/device` |

Consequence for matching: the URL alone shows only that the link points at a device-code page, and a link on one of these paths is never a normal thing to be sent. The reason text can say: approving signs the device that showed you the code in to your account. Microsoft's own security blog (search result only, page not fetched in full) describes the abuse: the attacker starts the flow, sends the victim the code and the page `microsoft.com/devicelogin`, and the victim's entry gives the attacker tokens. That blog is background, not a source for the URL shape.

## 5. Not confirmed

- Discord QR / remote login: Discord's developer docs do not document it (the search for them returned only community projects). Discord's support article "QR Code Login FAQ" describes the user steps and warns "Never approve a QR code login that you didn't generate yourself", but it was not fetchable (HTTP 403) and the search summary does not show a URL format. The `discord.com/ra/<fingerprint>` shape comes from community write-ups only. Not shipped, and the T27 plan text that lists Discord QR login must be amended by the owner.
- `/api/oauth2/authorize` on Discord: the docs page read shows only `/oauth2/authorize`; not shipped until a Discord document shows the other path.
- `login.microsoftonline.com/common/oauth2/deviceauth`: appears in no Microsoft Learn page I read. `aka.ms/devicelogin` appeared only in a search snippet. Neither is shipped.
- Whether `microsoft.com/devicelogin` redirects to a `login.microsoftonline.com` page: not checked (it would need a request to the provider, which the plan forbids for the product and I avoided here).
- Google marking of "sensitive" and "restricted" scopes: the scopes page read did not show the labels; the last 36,000 characters of that page and the last 13,000 of the web-server page were not read.
- Discord approved-partner status of each scope can change; the table is as read on 2026-11-17.
- The Microsoft Defender page gives no list of risky scopes, so Microsoft's risky-scope list is only what the examples show.
- Behaviour of a request with both `scope` and no `client_id`, malformed encodings (`+` instead of `%20` for the space), or scope names in different case: not documented on the pages read. Matching should decode both `%20` and `+` and compare case-sensitively as the docs spell the names; this is a design suggestion, untested.

## 6. Matching notes for the design note

- Hosts: `discord.com` (and the `www` form, if the owner's design allows it); `microsoft.com`; `www.google.com`; `github.com`; `login.microsoftonline.com`; `accounts.google.com`. Compare the registrable domain and exact host, not a substring.
- Paths: exactly `/oauth2/authorize`, `/devicelogin`, `/device`, `/login/device`, `/{tenant}/oauth2/v2.0/authorize`, `/o/oauth2/v2/auth`, `/login/oauth/authorize`.
- A plain `discord.com/channels/...` link, and a bare `github.com/login/oauth/authorize` with no scope, give no medium signal per FR-27 and the plan's must-not-flag rows.
- Nothing is sent to the provider (FR-27). All patterns above are read from the URL string.

## Sources

Read on 2026-11-17, official only:

- Discord, OAuth2 and permissions: https://docs.discord.com/developers/topics/oauth2 (the old address `https://discord.com/developers/docs/topics/oauth2` answers 301 to it); https://docs.discord.com/developers/topics/permissions
- Discord support, QR Code Login FAQ (listed in search; page not fetched, HTTP 403): https://support.discord.com/hc/en-us/articles/360039213771-QR-Code-Login-FAQ
- Microsoft, device authorization grant: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-device-code
- Microsoft, MSAL Java device code flow (the `microsoft.com/devicelogin` text): https://learn.microsoft.com/en-us/entra/msal/java/getting-started/device-code-flow
- Microsoft, authorization code flow: https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-auth-code-flow
- Microsoft, illicit consent grants: https://learn.microsoft.com/en-us/defender-office-365/detect-and-remediate-illicit-consent-grants
- Microsoft Security blog, Storm-2372 (background, from search results only): https://www.microsoft.com/en-us/security/blog/2025/02/13/storm-2372-conducts-device-code-phishing-campaign/
- Google, OAuth 2.0 for TV and limited-input devices: https://developers.google.com/identity/protocols/oauth2/limited-input-device
- Google, OAuth 2.0 for web server applications: https://developers.google.com/identity/protocols/oauth2/web-server
- Google, OAuth 2.0 scopes: https://developers.google.com/identity/protocols/oauth2/scopes
- GitHub, authorizing OAuth apps: https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps
- GitHub, scopes for OAuth apps: https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/scopes-for-oauth-apps

Community material seen but not accepted as a source (not official): docs.discord.food (Userdoccers) and discord.neko.wtf for the `discord.com/ra/<fingerprint>` shape.

## Changelog

| Date | Change | Why |
|---|---|---|
| 2026-11-17 | Written | Verify the FR-27 link patterns against provider documentation before check 11 (T27) |
