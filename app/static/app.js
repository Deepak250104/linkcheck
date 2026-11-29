// linkcheck page script. Every string from the network or the visitor goes in with
// textContent / createTextNode only, and no href is built from a result (DESIGN_SYSTEM section 5).
"use strict";
(() => {
  const form = document.getElementById("check-form");
  const input = document.getElementById("link");
  const follow = document.getElementById("follow");
  const button = document.getElementById("check-btn");
  const region = document.getElementById("result");
  const fieldError = document.getElementById("link-error");
  const emptyCard = region.querySelector(".empty");

  const LABELS = {
    parse: "Link format",
    skeleton: "Same-look letters",
    pairs: "Letter pairs (rn, vv)",
    typo: "Typos",
    mixed_scripts: "Mixed alphabets",
    brand_position: "Brand in the wrong place",
    redirects: "Redirects",
    domain_age: "Domain age",
    certificate: "Certificate",
    blocklist: "Blocklist",
    risky_action: "Risky action on a real site",
    shared_hosting: "Free hosting or tunnel",
    download: "File download",
    nested_link: "Link inside the link",
  };
  const STATUS_WORDS = {
    flagged: "Flagged",
    nothing_found: "Nothing found",
    not_run: "Not run",
    info: "Shown, not scored",
  };
  const VERDICTS = {
    likely_scam: { words: "Likely a scam", icon: "ico-strong" },
    be_careful: { words: "Be careful", icon: "ico-medium" },
    no_warning_signs: { words: "No warning signs found", icon: "ico-none" },
  };
  const STRENGTH = {
    strong: ["Strong signal", "s-strong"],
    medium: ["Medium signal", "s-medium"],
    note: ["Note", "s-note"],
    info: ["Note", "s-note"],
  };
  const NOT_RUN = "Not run";
  const WAKE_LINE = "The server may have been asleep. The first check can take about a minute.";

  let busy = false;
  let wakeTimer = null;

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function icon(id) {
    return document.getElementById(id).content.firstElementChild.cloneNode(true);
  }

  function plural(n, word) {
    return n + " " + word + (n === 1 ? "" : "s");
  }

  function ageText(days) {
    if (typeof days !== "number") return NOT_RUN;
    return days < 365 ? plural(days, "day") : plural(Math.floor(days / 365), "year");
  }

  // The API may mark a name inside a sentence with backticks; those parts become <code>.
  function fillWithCode(parent, text) {
    String(text).split("`").forEach((part, i) => {
      if (!part) return;
      parent.append(i % 2 ? el("code", null, part) : document.createTextNode(part));
    });
  }

  function pathOf(url) {
    try {
      const u = new URL(url);
      return u.pathname === "/" && !u.search ? "" : u.pathname + u.search;
    } catch (_) {
      return "";
    }
  }

  function setRegion(node, busyFlag) {
    clearTimeout(wakeTimer);
    region.setAttribute("aria-busy", busyFlag ? "true" : "false");
    region.replaceChildren(node);
  }

  function showEmpty() {
    setRegion(emptyCard, false);
  }

  function showError() {
    setRegion(el("p", "notice-err", "Error: Something went wrong on our side. Please try again."), false);
  }

  function showRateLimit(retryAfter) {
    const secs = Number.parseInt(retryAfter, 10);
    const when = Number.isFinite(secs) && secs >= 0 ? "in " + plural(secs, "second") : "in a little while";
    const box = el("section", "notice-429");
    box.append(el("h2", null, "Too many checks"), el("p", null, "You are checking links too fast. Try again " + when + "."));
    setRegion(box, false);
  }

  function showLoading() {
    const box = el("section", "loading");
    const track = el("div", "track");
    track.append(el("span", "fill"));
    const wake = el("p", null, WAKE_LINE);
    wake.hidden = true;
    box.append(el("h2", null, "Checking the link..."), track, wake);
    setRegion(box, true);
    wakeTimer = setTimeout(() => { wake.hidden = false; }, 8000);
  }

  function setFieldError(message) {
    input.setAttribute("aria-invalid", "true");
    input.setAttribute("aria-describedby", "link-error link-help");
    fieldError.textContent = "Error: " + message;
    fieldError.hidden = false;
    input.focus();
  }

  function clearFieldError() {
    input.removeAttribute("aria-invalid");
    input.setAttribute("aria-describedby", "link-help");
    fieldError.hidden = true;
    fieldError.textContent = "";
  }

  // ---- result card ----

  function stamp(verdict) {
    const v = VERDICTS[verdict];
    const part = el("div", "part stamp-band");
    const h2 = el("h2", "stamp v-" + verdict);
    const inner = el("span", "stamp-in");
    inner.append(icon(v.icon), el("span", null, v.words));
    h2.append(inner);
    part.append(h2);
    return part;
  }

  function figures(data, followed) {
    const facts = data.facts || {};
    const items = [
      ["Domain age", ageText(facts.domain_age_days)],
      ["Certificate age", ageText(facts.cert_age_days)],
      ["Hops", followed ? String(data.hops.length) : NOT_RUN],
      ["Check time", typeof data.duration_ms === "number" ? (data.duration_ms / 1000).toFixed(1) + " s" : NOT_RUN],
    ];
    const dl = el("dl", "part figs");
    for (const [label, value] of items) {
      const cell = el("div", "fig");
      cell.append(el("dt", null, label), el("dd", null, value));
      dl.append(cell);
    }
    return dl;
  }

  function hostLine(hop, registrable) {
    const host = String(hop.host == null ? "" : hop.host);
    const line = el("div", "hop-host");
    if (registrable && (host === registrable || host.endsWith("." + registrable))) {
      const lead = host.slice(0, host.length - registrable.length);
      if (lead) line.append(document.createTextNode(lead));
      line.append(el("strong", null, registrable));
    } else {
      line.append(el("strong", null, host));
    }
    const path = pathOf(hop.url);
    if (path) line.append(document.createTextNode(path));
    return line;
  }

  function hopItem(hop, i, last, data, followed) {
    const li = el("li", "hop");
    li.append(el("span", "hop-n", String(i + 1)));
    const body = el("div", "hop-body");
    body.append(hostLine(hop, i === last ? data.registrable_domain : null));
    if (hop.host_unicode && hop.host_unicode !== hop.host) {
      const aka = el("div", "hop-aka", "Reads as: ");
      aka.append(el("code", null, hop.host_unicode));
      body.append(aka);
    }
    const note = !followed ? "The link was not followed." : hop.note || (i === last ? "Final address" : "");
    if (note) body.append(el("div", "hop-note", note));
    if (hop.real_name) {
      const real = el("div", "hop-aka", "Real site name: ");
      real.append(el("code", null, hop.real_name));
      body.append(real);
    }
    const meta = el("div", "hop-meta");
    if (followed && typeof hop.status === "number") meta.append(el("span", "chip", String(hop.status)));
    if (followed && typeof hop.elapsed_ms === "number") meta.append(el("span", "time", hop.elapsed_ms + " ms"));
    const flags = Array.isArray(hop.flags) ? hop.flags : [];
    if (flags.includes("new_site")) meta.append(el("span", "marker marker-new", "New site"));
    if (flags.includes("https_to_http")) meta.append(el("span", "marker marker-http", "https to http"));
    if (meta.childNodes.length) body.append(meta);
    li.append(body);
    return li;
  }

  // The mono part is bold code only when it is an exact piece of the sentence; else plain text.
  function destinationLine(d) {
    const sentence = String(d.sentence);
    const line = el("p", "dest-line");
    const at = typeof d.mono === "string" && d.mono ? sentence.indexOf(d.mono) : -1;
    if (at < 0) {
      line.textContent = sentence;
      return line;
    }
    line.append(document.createTextNode(sentence.slice(0, at)), el("code", null, d.mono), document.createTextNode(sentence.slice(at + d.mono.length)));
    return line;
  }

  function whereItGoes(data, ctx) {
    const part = el("section", "part");
    const head = el("div", "hops-head");
    head.append(el("h3", null, "Where it goes"));
    if (ctx.follow) head.append(el("span", "hop-count", plural(data.hops.length, "hop")));
    part.append(head);
    if (ctx.assumedScheme) part.append(el("p", "scheme-line", "No scheme was typed, so https:// was assumed."));
    if (data.destination && typeof data.destination.sentence === "string") {
      part.append(el("p", "dest-label", "Ends at"), destinationLine(data.destination));
      if (typeof data.destination.screen === "string") part.append(el("p", "dest-line", data.destination.screen));
    }
    const hops = data.hops.length ? data.hops : [{ host: data.final_host }];
    const ol = el("ol");
    hops.forEach((hop, i) => ol.append(hopItem(hop, i, hops.length - 1, data, ctx.follow)));
    part.append(ol);
    return part;
  }

  function reasons(data) {
    const part = el("section", "part");
    part.append(el("h3", null, "Reasons"));
    const list = Array.isArray(data.reasons) ? data.reasons : [];
    const ul = el("ul");
    const scored = list.some((r) => r.strength === "strong" || r.strength === "medium");
    if (!scored) {
      const li = el("li", "reason");
      li.append(el("p", "reason-text", "No warning signs were found by these checks."));
      ul.append(li);
    }
    for (const r of list) {
      const [words, cls] = STRENGTH[r.strength] || STRENGTH.note;
      const li = el("li", "reason");
      const text = el("p", "reason-text");
      fillWithCode(text, r.text);
      li.append(el("p", "reason-label " + cls, words), text);
      ul.append(li);
    }
    part.append(ul);
    return part;
  }

  function checksRun(data) {
    const part = el("section", "part");
    part.append(el("h3", null, "Checks run"));
    const ul = el("ul", "checks");
    for (const c of data.checks) {
      const status = STATUS_WORDS[c.status] ? c.status : "not_run";
      const li = el("li", "check is-" + status);
      const st = el("span", "check-status");
      st.append(icon("ico-" + status), el("span", null, STATUS_WORDS[status]));
      li.append(el("span", null, LABELS[c.id] || c.label || ""), st);
      ul.append(li);
    }
    part.append(ul);
    return part;
  }

  function notChecked(data) {
    const part = el("section", "part");
    part.append(el("h3", null, "What was not checked"));
    for (const line of data.not_checked) part.append(el("p", "nc", line));
    return part;
  }

  function renderResult(data, ctx) {
    const card = el("section", "card");
    card.append(stamp(data.verdict), figures(data, ctx.follow), whereItGoes(data, ctx), reasons(data), checksRun(data), notChecked(data));
    setRegion(card, false);
  }

  function valid(d) {
    return d && VERDICTS[d.verdict] && Array.isArray(d.hops) && Array.isArray(d.checks) && Array.isArray(d.not_checked);
  }

  // ---- submit ----

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    const link = input.value.trim();
    clearFieldError();
    if (!link) {
      setFieldError("Enter a link to check.");
      return;
    }
    const ctx = {
      follow: follow.checked,
      assumedScheme: !/^<?[a-z][a-z0-9+.-]*:\/\//i.test(link),
    };
    busy = true;
    button.setAttribute("aria-disabled", "true");
    button.textContent = "Checking...";
    showLoading();
    try {
      const res = await fetch("/api/check", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ link, follow: ctx.follow }),
        credentials: "omit",
        cache: "no-store",
      });
      if (res.status === 422) {
        const body = await res.json().catch(() => ({}));
        showEmpty();
        setFieldError(typeof body.message === "string" && body.message ? body.message : "This does not look like a web link.");
      } else if (res.status === 429) {
        showRateLimit(res.headers.get("Retry-After"));
      } else if (res.ok) {
        const data = await res.json();
        if (!valid(data)) throw new Error("bad response");
        renderResult(data, ctx);
      } else {
        showError();
      }
    } catch (_) {
      showError();
    } finally {
      busy = false;
      button.removeAttribute("aria-disabled");
      button.textContent = "Check link";
    }
  }

  form.addEventListener("submit", submit);
  input.addEventListener("input", clearFieldError);
})();
