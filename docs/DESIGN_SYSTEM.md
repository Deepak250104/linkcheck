# Design system - linkcheck

| Field | Value |
|---|---|
| Status | Approved by the owner on 2026-11-17: direction A ("inspection report"), all seven boards |
| Stack | Plain HTML, one CSS file, a small script. Tokens are CSS custom properties on `:root`. No build step, no framework, no third-party assets |
| Accessibility target | WCAG 2.2 AA |
| Themes | light and dark, chosen by `prefers-color-scheme`. No toggle |
| Language | English only |
| Penpot | page "linkcheck - page v2" (7 boards, section 6). Superseded: page "linkcheck - page v1". Options shown to the owner: page "linkcheck - page v2 options" |

## 0. Identity
| Item | Value |
|---|---|
| Name | linkcheck, set in the serif stack, weight 700, 23 px, next to the seal mark in the top bar. The H1 is the heading below it |
| Heading (H1) | "Check a link before you click" |
| Personality | an inspection report: warm paper, ink and one rust accent, ruled lists, a rubber-stamp verdict. Plain, calm, never alarming |
| Images and icons | none except inline SVG written into the HTML: the seal mark, the verdict shapes (octagon with cross, triangle, circle with dash), the four status shapes, the check mark and the magnifier. No icon font, no CDN, no web font, no raster image |

## 1. Principles
| Principle | Means in practice |
|---|---|
| One job on the page | One input, one tick box, one button, one result card. Nothing else competes with them |
| The verdict is read, not just seen | Every verdict has words and a shape. Colour only adds to it |
| Honest about limits | "What was not checked" is always on the card, same weight as the other parts |
| Never the word "safe" | The third verdict is "No warning signs found", in neutral ink, never green, never a tick |
| Strangers' text stays text | Links and hosts on the card are plain text, never anchors. Set with `textContent` |
| Quiet by default | No images, no web fonts, no motion that carries meaning. The page works before any script loads |
| The card is the only box | Inside it, parts are separated by 1 px rules and spacing, never by nested boxes |

## 2. Tokens
### Color
Components use the token, never the hex. Dark values replace light ones under `prefers-color-scheme: dark`.

```css
:root {
  --bg: #F5EFE3;          /* page paper */
  --surface: #FFFCF5;     /* input, result card */
  --ink: #1C1A16;         /* text, card edge, rules between card parts, button, neutral verdict */
  --muted: #5B5447;       /* help text, captions, labels, footer */
  --rule: #D3C8B2;        /* hairlines between rows (decoration only) */
  --accent: #A4400F;      /* rust: links, focus ring, hop numbers, "New site", loading bar */
  --on-accent: #FFFFFF;   /* text on an accent fill */
  --scam: #8E1B22;        /* oxblood: "Likely a scam", errors, "Flagged", "Strong signal" */
  --careful: #7A4A00;     /* "Be careful", "Medium signal" */
  --btn-hover: #3B352B;   /* button hover fill */
  --off-bg: #E3DAC6;      /* button while loading */
  --off-fg: #5F5848;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #1B1712;
    --surface: #25201A;
    --ink: #F3ECDD;
    --muted: #B9AF9C;
    --rule: #453D31;
    --accent: #E58A5B;
    --on-accent: #1B1712;
    --scam: #F28B8F;
    --careful: #E2B866;
    --btn-hover: #D8CFBD;
    --off-bg: #352E25;
    --off-fg: #B0A692;    /* not drawn on a board; the library's #9C927F gave 4.35, this gives 5.56 */
  }
}
```

The button is `--ink` fill with `--bg` text in both schemes. The seal mark and the stamp use `--ink` and `--scam`. Ratios are WCAG contrast; text needs 4.5:1, shapes and rings 3:1.

| Pair | Light | Dark |
|---|---|---|
| `--ink` on `--bg` | 15.17 | 15.16 |
| `--ink` on `--surface` | 16.96 | 13.73 |
| `--muted` on `--bg` | 6.54 | 8.21 |
| `--muted` on `--surface` | 7.31 | 7.44 |
| `--accent` on `--bg` (links, focus ring) | 5.53 | 6.89 |
| `--accent` on `--surface` | 6.18 | 6.24 |
| `--on-accent` on `--accent` ("New site") | 6.33 | 6.89 |
| `--scam` on `--surface` (stamp, errors, "Flagged") | 8.80 | 6.82 |
| `--scam` on `--bg` (messages under the input) | 7.87 | 7.53 |
| `--careful` on `--surface` ("Be careful", "Medium signal") | 7.30 | 8.68 |
| `--careful` on `--bg` | 6.53 | 9.58 |
| `--bg` on `--ink` (button text) | 15.17 | 15.16 |
| `--bg` on `--btn-hover` (button hover) | 10.60 | 11.53 |
| `--off-fg` on `--off-bg` (loading button) | 5.08 | 5.56 |
| `--muted` on `--off-bg` | 5.39 | 6.17 |
| `--ink` against `--surface` (input edge, tick box, card edge) | 16.96 | 13.73 |
| `--rule` against `--surface` / `--bg` | 1.62 / 1.45 | 1.51 / 1.67 |

`--rule` is below 3:1 on purpose and is used only for hairlines between rows. Every edge the visitor must find (input, tick box, button, card, verdict stamp, focus ring) uses `--ink`, `--accent` or `--scam`.

### Typography
System fonts only. No `@font-face`, no font files.

| Role | CSS value |
|---|---|
| Serif (wordmark, H1, section headings, key figures, hop numbers, stamp) | `ui-serif, Georgia, "Times New Roman", serif` |
| Body | `system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif` |
| Mono (hosts and links, status codes and times, input text, names inside a reason) | `ui-monospace, SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace` |

Penpot cannot draw with the visitor's system fonts, so the boards use stand-ins: Source Serif 4 for the serif, Inter Tight for the body, Roboto Mono for the mono. Widths in the real page will differ a little. Dates, ages and figures are always set in the body or serif font, never mono.

| Style | Font | Desktop | 375 px | Weight |
|---|---|---|---|---|
| H1 | serif | 50 / 56 | 36 / 42 | 700 |
| Verdict stamp words | serif | 40 / 46 | 30 / 36 | 800 |
| Key figure value | serif | 36 / 40 | 28 / 32 | 700 |
| "How well it works" heading | serif | 26 / 32 | 26 / 32 | 700 |
| Hop number | serif | 26 / 30 | 26 / 30 | 700 |
| Section heading (Where it goes, Reasons, Checks run, What was not checked) | serif | 22 / 28 | 22 / 28 | 700 |
| Wordmark | serif | 23 / 28 | 23 / 28 | 700 |
| Field label | body | 15 / 20 | 15 / 20 | 600 |
| Body (sentences, tick-box label) | body | 16 / 24 | 16 / 24 | 400 |
| Button | body | 16 / 24 | 16 / 24 | 600 |
| Help, warning, notes, footer, hop count | body | 14 / 20 | 14 / 20 | 400 |
| Strength label ("Strong signal") | body | 14 / 24 | 14 / 24 | 600 |
| Check row name | body | 15 / 22 | 15 / 22 | 400 (700 when flagged) |
| Check status words | body | 14 / 20 | 14 / 20 | 400 (700 for "Flagged") |
| Figure label | body | 13 / 18 | 13 / 18 | 400 |
| Marker and chip text | body / mono | 13 / 18 | 13 / 18 | 600 |
| Host and path in a hop | mono | 16 / 24 | 15 / 24 | 400 (registrable domain 700, path muted) |
| Status code | mono | 13 / 18 | 13 / 18 | 600 |
| Time ("120 ms") | mono | 13 / 18 | 13 / 18 | 400 |
| Input text | mono | 16 / 24 | 16 / 24 | 400 |

Sizes in `rem` (16 px = 1 rem) so browser text zoom works. The page must work at 200% zoom and 320 px width. A name inside a reason (`rnicrosoft`) is `<code>` in the mono stack.

### Spacing, edges, motion
| Scale | Values |
|---|---|
| Spacing | 4, 8, 10, 12, 16, 20, 22, 24, 30, 36, 56 px |
| Page padding | desktop: column 760 px wide, centred; 375 px: 20 px each side (335 px content) |
| Top bar | 68 px high on desktop, 56 px at 375; content aligned to the column. Below it the letterhead rule: 3 px `--ink`, 2 px gap, 1 px `--ink`, full width |
| Card part padding | desktop 30 px top and bottom, 36 px sides; 375 px: 22 px top and bottom, 20 px sides. Key figures: 14 px top and bottom on desktop, 8 px at 375 |
| Edges | 1.5 px `--ink` for the card, input and empty card (dashed); 1 px `--ink` rules between card parts; 1 px `--rule` between rows; focus ring 2 px `--accent` with a 2 px gap |
| Radius | 2 px on card, input, button and tick box. Stamp outer 6 px, inner 4 px |
| Elevation | none. No shadows, no gradients |
| Motion | none that carries meaning (section 7) |

### Layout
| Item | Value |
|---|---|
| Content column | one column, 760 px on desktop, full width minus 40 px at 375. Same order at every width |
| Order, top to bottom | top bar, letterhead rule, H1, form, result region, "How well it works", footer |
| Breakpoint | one: 640 px. Below it the button is full width, key figures go 2 x 2, checks are one column, the Reasons labels stack above their sentences, and the "How well it works" table stacks |

## 3. Components
Shared rule: a visible label or text for everything; at least 44 x 44 px touch area for input, tick box row and button. Plain HTML elements, styled with the tokens above.

| Component | HTML | States |
|---|---|---|
| Top bar | `header` | default |
| Input | `label` + `input type="text"` | default, hover, focus, error 422 |
| Tick box | `input type="checkbox"` in a `label` row | unchecked, checked, hover, focus |
| Button | `button type="submit"` | default, hover, focus, loading |
| Result card | `section` inside `div aria-live="polite"` | success, loading, empty, error |
| Verdict stamp | `h2` | strong, medium, none |
| Key figures | `dl` | value, "Not run" |
| Hop list | `ol` | normal, `xn--`, name only |
| Reason list | `ul` | signal, Note |
| Checks run | `ul` | four statuses |
| What was not checked | `h3` + `p` | always shown |
| How well it works | `table` | default |
| Notices | `p` or `div` | 422, 429, server error |
| Footer | `footer` | default |

### Top bar
`header` with an inline SVG seal mark (30 x 30: a ring in `--ink` with a rust inner ring and a bar, `aria-hidden="true"`) and the wordmark "linkcheck" in the serif stack, 10 px apart. The wordmark is text, not an image. Not a link (one page). The letterhead rule sits directly under it, full width.

### Form
| Part | Spec |
|---|---|
| Label | "Link to check", 15 / 20 weight 600, 10 px above the input |
| Input | one `input type="text"` with `inputmode="url"`, `autocomplete="off"`, `autocapitalize="off"`, `spellcheck="false"`, `maxlength="2048"`. Not `type="url"`: the browser would reject `bit.ly/x` before the server sees it. 52 px high, full column width, 16 px side padding, 1.5 px `--ink` edge on `--surface`, mono 16 / 24 |
| Help | under the input, 14 / 20 `--muted`, linked with `aria-describedby`: "The first check after a quiet spell can take about a minute while the server wakes." |
| Input hover | none needed; the edge is already `--ink` |
| Input focus | 2 px `--accent` ring with a 2 px gap. Never `outline: none` without a replacement |
| Input error 422 | 1.5 px `--scam` edge, `aria-invalid="true"`, message under the input (see Notices) added to `aria-describedby` |
| Tick box | native checkbox with `appearance: none`, 24 x 24, `--surface` fill, 1.5 px `--ink` edge, radius 2. Checked: `--ink` fill with a `--bg` check mark (inline SVG). The label row (box and text, "Follow the link to see where it goes") is at least 44 px high and ticked by default |
| Tick box warning | 14 / 20 `--muted`, indented 36 px to line up with the label text, `aria-describedby`: "Do not paste sign-in, password-reset or unsubscribe links. Checking a link visits it once, which can use it up." |
| Tick box focus | 2 px `--accent` ring, 2 px gap, outside the box |
| Button default | `--ink` fill, `--bg` text, 52 px high, 24 px side padding, radius 2. Full width at 375 px; on desktop it is as wide as its text (about 190 px) and left aligned. Text "Check link" |
| Button hover | `--btn-hover` fill |
| Button focus | 2 px `--accent` ring, 2 px gap (drawn on board 5 as a 3 px wrapper) |
| Button loading | text "Checking...", `--off-bg` fill, `--off-fg` text, `aria-disabled="true"`, a second submit is ignored, the button keeps focus |
| 429 | the button stays enabled; the server is the guard |
| Enter | submits the form |

### Result card
| Part | Spec |
|---|---|
| Region | one wrapper, `aria-live="polite"`, in the page from the start. The script fills it. While waiting: `aria-busy="true"` |
| Surface | `--surface` fill, 1.5 px `--ink` edge, radius 2. No shadow |
| Parts in order | verdict stamp, key figures, Where it goes, Reasons, Checks run, What was not checked. Same order for every verdict. A 1 px `--ink` rule sits between parts. Nothing inside has its own box |
| Success | all six parts filled |
| Loading | see Loading below |
| Empty | see Empty below |
| Error | a notice in place of the card |

### Verdict stamp
The first part of the card, in a padded band (22 / 20 px at 375, 30 / 36 px on desktop) with no fill. The stamp is the card's `h2`: shape plus words inside a double rule (outer 1.5 px, inner 3 px, 4 px apart), rotated 2 degrees anticlockwise (`transform: rotate(-2deg)`). It is static, so nothing changes under `prefers-reduced-motion`, and the words stay level for reading because the angle is small. The rotation is decoration only; do not animate it.

| Verdict | Words | Shape (32 px, `aria-hidden="true"`) | Colour |
|---|---|---|---|
| strong signal found | Likely a scam | octagon with a cross | `--scam` for rules, shape and words |
| medium signal found | Be careful | triangle with an exclamation mark | `--careful` |
| nothing found | No warning signs found | circle with a dash | `--ink` (neutral, not green) |

The words carry the meaning. "Safe", "OK", a green tint and a tick are never used.

### Key figures
`dl` in a grid, four cells, each a serif value (`dd`) over a 13 px `--muted` label (`dt`). Order: Domain age, Certificate age, Hops, Check time. 375 px: 2 x 2, with a 1 px `--rule` between cells. Desktop: four across with 1 px `--rule` verticals. Values are written as the card reads them: "4 days", "29 years", "2", "1.8 s". When a check did not run, the value is the words "Not run" (same size; never "0", never a dash). Name-only example: 7 years, Not run, Not run, 0.3 s.

### Hop list
| Part | Spec |
|---|---|
| Markup | heading "Where it goes" with the count at the right ("2 hops", "1 hop"; the name-only card shows no count), then `ol`, one `li` per hop. Rows are separated by a 1 px `--rule` |
| Number | serif 26, `--accent`, in a column on the left |
| Host and path | mono. The registrable domain is bold `--ink`; the rest of the host and the path are `--muted`: `bit.ly` bold, `/x` muted. Long values wrap with `overflow-wrap: anywhere` |
| Note | 14 / 20 `--muted` under the host: "Short link service" or "Final address" |
| Real site name | when the host holds look-alike characters: caption "Real site name:" in body 13 `--muted`, followed by the plain name in mono 13 |
| Status chip | mono 13 weight 600, 1.5 px `--ink` edge, radius 2, 6 px side padding: `301`, `200`. Then the time in mono 13 `--muted`: "120 ms" |
| Markers | "New site": `--accent` fill, `--on-accent` text, 13 / 600. "https to http": 1.5 px `--accent` edge, `--accent` text, no fill. They follow the time on the same line |
| `xn--` host | a second line under the host: "Reads as: bücher.example" (label in body, name in mono, `--muted`). Both forms are always shown |
| Scheme line | when no scheme was typed, one `--muted` 14 / 20 line between the heading and the first hop: "No scheme was typed, so https:// was assumed." |
| Not followed | box unticked: one row with the typed name (no scheme) and the note "The link was not followed." No chip, no time |
| Plain text rule | every host and link on the card is plain text: not an anchor, no `href`, not focusable, set with `textContent` |

### Destination line
| Part | Spec |
|---|---|
| Place | inside Where it goes, under the heading row and the optional scheme line, above the hop list. Shown only when the API sends `destination` |
| Label | "Ends at": body 13 / 18, weight 600, `--muted` |
| Sentence | one paragraph, body 16 / 24 `--ink`, 14 px below it before the hop list. The `mono` part of the sentence (host, registrable domain or file name) is a `code` element in bold mono; if it is missing or not found, the sentence is plain text. Set with `textContent` / text nodes only |
| Screen line | from ADR-024. A second paragraph with the same `.dest-line` style, directly under the destination sentence, plain text (no `code` part). Shown only when the API sends `screen` (the page was read and showed a title, a password field or a pasted-command lure). A title is set in curly quotes (“…”), as on board 4. Copy in section 4. Board: `docs/design/v4/3-mobile-375-light-result-destination-line-16-checks.png` |
| Kinds | not followed, stopped, download, risky action, free hosting, official site, different site, same site. Copy in section 4. Boards: `docs/design/v4/3-mobile-375-light-result-destination-line-15-checks.png`, `docs/design/v4/4-destination-line-sentence-kinds.png` |

### Reason list
| Part | Spec |
|---|---|
| Markup | heading "Reasons", then `ul`. Desktop: a row of two columns, the label in a 144 px column on the left, the sentence beside it. 375 px: the label above the sentence. Rows are separated by a 1 px `--rule` |
| Strength label | 14 / 24 weight 600: "Strong signal" in `--scam`, "Medium signal" in `--careful`, "Note" in `--muted`. Words, so colour is not the only signal |
| Sentence | 16 / 24 `--ink`. Names such as `rnicrosoft` and `microsoft.com` are `<code>` in the mono stack |
| Order | signals strongest first, as the API returns them, then the Notes |
| Facts are Notes | each fact is one plain sentence under the label "Note", never scored: "Registered on 15 September 1997." (`registered_on`), "Certificate issued by Let's Encrypt on 3 November 2026." (`cert_issuer`, `cert_not_before`), "Not listed on the URLhaus blocklist." or "Listed on the URLhaus blocklist." (`blocklist`). `age_days` is not a Note: under 30 days it is already a Medium signal. A fact that could not be found is left out, and its step goes into "What was not checked" |
| No signals | an unlabelled line first: "No warning signs were found by these checks." then the Notes |
| Name only (FR-15) | with the box unticked the name checks and the host lookups still run, so typed-host Notes (registration date, blocklist) and name signals still show. The certificate and redirects were not fetched, so they have no Note, and their rows in Checks run say "Not run" |

### Checks run
`ul` of ten rows: Link format, Same-look letters, Letter pairs (rn, vv), Typos, Mixed alphabets, Brand in the wrong place, Redirects, Domain age, Certificate, Blocklist. Approved by the owner on 2026-11-17 (scope round 3, ARCHITECTURE ADR-019; boards in `docs/design/v3/`): four more rows after Blocklist, labelled "Risky action on a real site", "Free hosting or tunnel", "File download" and "Link inside the link", making fourteen. A fifteenth row, "Security DNS (Cloudflare)", follows Link inside the link (ADR-023). A sixteenth and last row, "Page read" (id `page`, ADR-024), follows it, making sixteen; the owner approved the sixteen-row board on 2026-11-29 (`docs/design/v4/3-mobile-375-light-result-destination-line-16-checks.png`; open questions). The v2 boards show the ten rows above; the fourteen-row layout (two columns of seven on desktop, one column of fourteen at 375 px) is drawn in `docs/design/v3/`. Each row is the name on the left and a status (shape plus words) on the right, with a 1 px `--rule` between rows, 15 px text, rows at least 44 px high. 375 px: one column. Desktop: two columns of five, filled down the first column then the second.

| Status | Shape (16 px, `aria-hidden="true"`) | Words | Row style |
|---|---|---|---|
| Flagged | filled triangle, `--scam` | "Flagged" bold `--scam` | name bold `--scam` |
| Nothing found | open ring, `--ink` | "Nothing found" `--muted` | normal |
| Not run | dotted ring, `--muted` | "Not run" `--muted` | normal |
| Shown, not scored | open diamond, `--ink` | "Shown, not scored" `--muted` | normal; used for Certificate |

Never green, never a tick, never the word "passed", "OK" or "safe". A row is flagged only when its signal fired; the verdict does not depend on rows that are not flagged.

### What was not checked
Same weight as the other parts: heading (22 serif), then one 16 / 24 sentence per item from `not_checked`, 10 px apart. No box, no collapse. The API never returns an empty list, so the part is always present. First sentence always: "This checker does not run page scripts, so a redirect made by a script can be missed." With the box unticked, a second one: "The link was not followed, so its redirects and certificate were not checked."

### How well it works
Below the card, on desktop and at 375 px, outside the card. Heading "How well it works" (serif 26), then a `table` with a 2 px `--ink` rule above and below, header row (Measure, Result, Data from; body 14 / 600 `--muted`) and three rows separated by 1 px `--rule`: "Lookalikes caught", "False alarms on well-known sites", "Median check time". The Result cell is mono 14 and the Data from cell is a date in the body font ("23 November 2026"). The boards show the placeholder "measured Nov 23" until the numbers are measured. Under the table: "It does not run page scripts, so it can miss redirects made by scripts." At 375 px the table stacks: each row becomes a block with the measure (16 / 24 `--ink`) first, then the result and the date on one muted line below it; the header row is hidden visually but kept for screen readers.

### Notices
Each starts with words, not only a colour.

| Case | Where | Look | Text |
|---|---|---|---|
| Empty input (browser) | under the input | same as 422 | "Enter a link to check." (not drawn; same style as 422) |
| 422 | under the input | 1.5 px `--scam` edge on the input; 14 / 20 bold `--scam` message starting "Error: " | the server `message`, for example "Error: This does not look like a web link. Links must start with http or https." |
| 429 | in place of the card | 2 px `--ink` rule on top, title "Too many checks" (serif 18 / 700), then the sentence, then a 1 px `--rule` and a muted note | "You are checking links too fast. Try again in N seconds." N comes from `Retry-After`, fixed text, not a live countdown |
| Server or network error | in place of the card | 2 px `--scam` rule on top, 15 / 600 `--scam` text starting "Error: " | "Error: Something went wrong on our side. Please try again." |

The message is set with `textContent`. Focus stays on the input. A 422 after a result clears the old card. The notice region is the same live region as the card.

### Loading
The card region shows a framed card (1.5 px `--ink`) with the serif heading "Checking the link..." and a 6 px track (`--rule`) with a `--accent` fill, then, after 8 seconds, the line "The server may have been asleep. The first check can take about a minute." The region is `aria-busy="true"` while this shows. The bar moves only if motion is allowed; with `prefers-reduced-motion: reduce` it is a static bar at 40%.

### Empty
Dashed 1.5 px `--ink` edge, no fill, radius 2, centred: a 44 px magnifier (inline SVG, `--muted`), the serif heading "Your result will appear here", and the sentence "You will see a verdict, where the link goes, the reasons, and what was not checked. Paste a link above and press Check link." It is the only empty state and carries the next action.

### Footer
A 1 px `--ink` rule, then four lines, 14 / 20 `--muted`. At 375 px each is its own line; on desktop the two link lines share a row.

1. "We log the site name and the verdict. We never log or store the full link. No cookies, no analytics. To check it, the site name (never the full link) is sent to rdap.org, URLhaus and Cloudflare."
2. "Contact: GitHub Issues" (link to the repo's Issues page)
3. "Source code: linkcheck on GitHub" (link to the repo)
4. "Not directed at children."

Footer links are real links in `--accent`, underlined, weight 600, with the default focus and hover (underline stays). Each has at least 24 px of height.

## 4. Page copy (approved by the owner on 2026-11-17)
| Where | Text |
|---|---|
| Wordmark | linkcheck |
| H1 | Check a link before you click |
| Label | Link to check |
| Help | The first check after a quiet spell can take about a minute while the server wakes. |
| Tick box | Follow the link to see where it goes |
| Tick box warning | Do not paste sign-in, password-reset or unsubscribe links. Checking a link visits it once, which can use it up. |
| Button | Check link |
| Button, loading | Checking... |
| Verdicts | Likely a scam; Be careful; No warning signs found |
| Figure labels | Domain age; Certificate age; Hops; Check time |
| Figure value when not run | Not run |
| Section headings | Where it goes; Reasons; Checks run; What was not checked; How well it works |
| Hop count | 2 hops; 1 hop |
| Hop notes | Short link service; Final address; Real site name:; Reads as:; The link was not followed. |
| Scheme line | No scheme was typed, so https:// was assumed. |
| Hop markers | New site; https to http |
| Strength labels | Strong signal; Medium signal; Note |
| No signals line | No warning signs were found by these checks. |
| Fact Notes | Registered on 15 September 1997.; Certificate issued by Let's Encrypt on 3 November 2026.; Not listed on the URLhaus blocklist.; Listed on the URLhaus blocklist. |
| Medium signal, age | This domain was registered 4 days ago, on 25 November 2026. |
| Medium signal, typo (evidence) | The name microsogt is one letter away from microsoft (microsogt has g where microsoft has f), but the official site is microsoft.com. |
| Medium signal, mixed alphabets (evidence) | The name pаypal mixes letters from different alphabets (Cyrillic and Latin: the а is Cyrillic), which is a common way to imitate another name. |
| Medium signal, wrong ending | The name paypal belongs to PayPal, but this domain ends in .xyz. PayPal's official site is paypal.com. (A note, not a signal, for a two-letter country ending or an everyday-word brand.) |
| Strong signal, combined | Two signs point at paypal-login.xyz: it uses a brand name it does not own, and it is a newly registered domain. Together these are typical of a scam page. (Or: "and it sits on a free hosting service.") |
| Strong signal, security DNS | Cloudflare's security DNS blocks this site as dangerous (malware or phishing). |
| Not checked, security DNS | The security DNS lookup failed, so it was not checked. |
| Strong signal, look-alike | The name rnicrosoft reads as microsoft, but the official site is microsoft.com. |
| Medium signal, brand | The brand name microsoft appears in microsoft-support.example, but the official site is microsoft.com. |
| Destination label | Ends at |
| Destination, not followed | Not followed, so where it ends is unknown. |
| Destination, stopped | The trace's own stop message, e.g. This link points to a private or reserved address, so it was not fetched.; or The link could not be followed, so where it ends is unknown. |
| Destination, download | Starts a file download: invoice.exe; or Starts a file download instead of showing a page. |
| Destination, risky action | Opens a Microsoft device sign-in page, where a code you type signs someone else in.; Opens a Google page that asks you to give an app access to your account. (provider: Microsoft, Google, GitHub or Discord) |
| Destination, free hosting | Ends on abc.pages.dev, a free hosting site where anyone can publish. |
| Destination, official site | Ends at paypal.com, listed as PayPal's official site. |
| Destination, different site | Sends you on to login-rnicrosoft.com, a different site from the link you were given. |
| Destination, same site (approved by the owner 2026-11-29) | Ends at example.com, the same site as the link you were given. |
| Screen line (`screen`) | The page is titled “Sign in” and asks for a password.; The page is titled “Sign in”.; The page asks for a password.; The page tells you to paste a command into Windows. (a pasted-command lure wins over the others) |
| Page reasons | Strong, pasted command: This page tells you to open the Windows Run box and paste a command. Real sites never ask for this; it is a common way to install malware.; Medium, title names a brand: The page title “Sign in to PayPal” names PayPal, but example.com is not PayPal's official site (paypal.com).; Note, password: This page asks for a password.; Medium (with a password field) or Note: A form on this page sends what you type to other.example, a different site. |
| Page row, not run | The page was sent compressed, so it was not read.; The final address is not a web page (HTML), so it was not read.; The page did not arrive in time, so it was not read.; Reading pages is turned off on this server, so the page was not read.; The final address did not send a page to read. |
| Check names | Link format; Same-look letters; Letter pairs (rn, vv); Typos; Mixed alphabets; Brand in the wrong place; Redirects; Domain age; Certificate; Blocklist; Risky action on a real site; Free hosting or tunnel; File download; Link inside the link; Security DNS (Cloudflare); Page read |
| Check statuses | Flagged; Nothing found; Not run; Shown, not scored |
| Not checked | This checker does not run page scripts, so a redirect made by a script can be missed.; The link was not followed, so its redirects and certificate were not checked. |
| Works table | Measure; Result; Data from; Lookalikes caught; False alarms on well-known sites; Median check time; It does not run page scripts, so it can miss redirects made by scripts. |
| 422 | Error: This does not look like a web link. Links must start with http or https. |
| Empty input | Enter a link to check. |
| 429 | Too many checks; You are checking links too fast. Try again in N seconds. |
| Server error | Error: Something went wrong on our side. Please try again. |
| Loading | Checking the link...; The server may have been asleep. The first check can take about a minute. |
| Empty card | Your result will appear here; You will see a verdict, where the link goes, the reasons, and what was not checked. Paste a link above and press Check link. |
| Footer | We log the site name and the verdict. We never log or store the full link. No cookies, no analytics. To check it, the site name (never the full link) is sent to rdap.org, URLhaus and Cloudflare.; Contact: GitHub Issues; Source code: linkcheck on GitHub; Not directed at children. |

## 5. Rules that stay
- Text from outside (the typed link, hosts, API sentences) goes in with `textContent` only. No `innerHTML`, no `href` built from a result.
- Links and hosts on the card are plain text.
- Colour is never the only signal: every verdict has a shape and words, every status has a shape and words, every error starts with "Error: ".
- Touch targets at least 44 px for input, tick box row and button; footer links at least 24 px high.
- WCAG 2.2 AA in both schemes: the pairs in section 2 are the record. Recheck if a token changes.
- No images (inline SVG only), no web fonts, no icon font, no CSS framework.
- No inline styles and no inline scripts: the CSP is `default-src 'self'`. Inline SVG markup is allowed. Style through the one CSS file and classes.
- The page works without motion: nothing moves except the loading bar, and it is static under `prefers-reduced-motion: reduce`.
- Keyboard: Tab order is input, tick box, button, footer links. Enter submits. Focus rings (2 px `--accent`, 2 px gap) are never removed. The result card has nothing to tab to.
- Structure: one `h1`, the stamp as `h2`, the other card parts as `h3`, `ol` for hops, `ul` for reasons and checks, `header`, `main` and `footer` landmarks, `lang="en"`.
- Reflow: usable at 200% zoom and 320 px width, no horizontal scroll (long hosts wrap).
- Test before launch: keyboard-only pass, a VoiceOver pass, both schemes, 375 and 1440 px, 200% zoom.

## 6. Responsive rules and frames
| Width | Rule |
|---|---|
| 375 px | 20 px page padding. H1 36 / 42. Button full width. Key figures 2 x 2. Checks one column. Reason labels above their sentences. "How well it works" stacks. Footer lines stacked |
| 640 px and up | column 760 px, centred. H1 50 / 56. Button as wide as its text. Key figures four across. Checks two columns of five. Reasons in two columns |
| 1440 px | same 760 px column centred on `--bg`; the top bar and letterhead rule run full width |

Penpot page "linkcheck - page v2". Exports are in `docs/design/v2/`. `docs/design/options/` holds the two directions shown to the owner (A and B, mobile and desktop); the v1 boards (kept locally in `docs/design/v1/`, git-ignored) are superseded by this set.

| # | Board | Export | Shows |
|---|---|---|---|
| 1 | Desktop 1440 light - result | `docs/design/v2/1-desktop-1440-light-result.png` | bit.ly/x "Likely a scam" with key figures, two hops, signals and Notes, ten checks in two columns, "How well it works" |
| 2 | Mobile 375 light - result | `docs/design/v2/2-mobile-375-light-result.png` | same result, one column |
| 3 | Mobile 375 dark - result | `docs/design/v2/3-mobile-375-dark-result.png` | same result with the dark tokens; the five-swatch strip with hex and ratios sits under this board only |
| 4 | Mobile 375 light - empty | `docs/design/v2/4-mobile-375-light-empty.png` | form and the empty card "Your result will appear here" |
| 5 | Small states - light | `docs/design/v2/5-small-states-light.png` | button default, hover, focus, loading; input focus and 422; 429; server error; loading card; three stamps; `xn--` hop; both markers; the four statuses |
| 6 | Mobile 375 light - no warning signs | `docs/design/v2/6-mobile-375-light-no-warning.png` | example.org/docs, one hop, scheme line, figures 29 years / 14 days / 1 / 0.9 s, three Notes, nine "Nothing found" and Certificate "Shown, not scored" |
| 7 | Mobile 375 light - name only | `docs/design/v2/7-mobile-375-light-name-only.png` | box unticked with its label, `microsoft-support.example`, "Be careful", "The link was not followed.", figures 7 years / Not run / Not run / 0.3 s, one Medium signal and two Notes, Brand "Flagged", Redirects and Certificate "Not run", two not-checked sentences |

Dark versions of boards 5 to 7 use the same structure with the dark tokens and are not drawn separately.

## 7. Motion
Nothing moves except these, and all are off under `prefers-reduced-motion: reduce`.

| Item | Spec |
|---|---|
| Colour changes (button hover, focus) | 120 ms ease-out, or none |
| Result card appearing | none; it is placed in the region |
| Loading bar | slow left-to-right sweep, 1.2 s, repeating. With reduced motion: a static bar at 40%; the words "Checking the link..." carry the state |
| Verdict stamp | static, never animated |
| Scrolling | the page does not scroll itself to the result |

## Open questions
| # | Question | Proposal |
|---|---|---|
| 1 | The repo's GitHub URL is not known yet, so footer links read "GitHub Issues" and "linkcheck on GitHub" | Fill the two links on the first push |
| 2 | The boards use Source Serif 4, Inter Tight and Roboto Mono as stand-ins for the system stacks | Accept the small width differences; check both schemes on real devices |
| 3 | The tick box row is drawn 40 px high on boards 1, 2, 4, 6 and 7, below the 44 px target | Build the row at 44 px (add 2 px of padding above and below); redraw on approval of the set |
| 4 | The dark loading button is not drawn; the library's dark `--off-fg` (#9C927F) gives 4.35:1 | The doc uses #B0A692 (5.56:1); draw it if the owner wants to see it |
| 5 | "How well it works" shows "measured Nov 23" until the numbers exist | Replace with the measured values on 2026-11-23 and keep the "Data from" date |
| 6 | Host text is drawn 16 px on desktop and 15 px at 375, and 14 px on the longest mobile host to avoid wrapping in the drawing | Use 15 px at 375 and let long hosts wrap in the page |
| 7 | The v2 boards show ten rows in Checks run; the checker now has fourteen checks (ADR-019) | Closed 2026-11-17: the owner approved the fourteen-row boards (`docs/design/v3/1-desktop-1440-light-result-14-checks.png`, `2-mobile-375-light-result-14-checks.png`). New reason texts are written in T27 and shown in the page as plain text. |
| 8 | Destination line under Where it goes and the fifteen-row result board | Closed 2026-11-29: the owner approved the fifteen-row board and the destination line (`docs/design/v4/`). The same-site sentence is new copy, not drawn; owner to confirm. |
| 9 | Sixteen-row result board with the "Page read" row and the screen line under the destination sentence | Closed 2026-11-29: the owner approved `docs/design/v4/3-mobile-375-light-result-destination-line-16-checks.png` ("Page read" row, password note, new footer). The four screen sentences and the page reasons are written from the code and not all drawn. |

## Changelog
| Date | Change | Why |
|---|---|---|
| 2026-11-17 | Rewritten for direction A "inspection report": new light and dark tokens with ratios, serif / body / mono stacks, new components (top bar, stamp, key figures, richer hops, Checks run, How well it works), full page copy table, v2 frames | The owner chose direction A on 2026-11-17; the boards on page "linkcheck - page v2" are the source |
| 2026-11-17 | Status set to approved; v1 exports moved to `docs/design/v1/` | Owner approved the seven direction A boards at the design gate |
| 2026-11-17 | Four proposed check labels added to Checks run; open question 7 added (fourteen-row board needs the owner's approval). Approval status unchanged. | Owner-approved scope round 3 (ADR-019) |
| 2026-11-17 | Fourteen-row result boards approved by the owner; open question 7 closed | Design check after scope round 3 |
| 2026-11-29 | Destination line component and its eight sentences added; open question 8 added and closed | Owner approved the fifteen-row board and the destination line (FR-36), boards in `docs/design/v4/` |
| 2026-11-29 | Sixteenth check row "Page read", screen line component, copy rows for the four screen sentences, the page reasons and the page row's not-run reasons; open question 9 added and closed | Owner chose the sixteenth row and approved the sixteen-row board (FR-31, ADR-024) |
| 2026-11-29 | Footer privacy line names the three services that receive the site name (rdap.org, URLhaus, Cloudflare) | Owner decision of 2026-11-29 (ADR-023 consequence) |
