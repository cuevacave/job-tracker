let tab = "review",
  page = 0,
  start = 0,
  data = null,
  focus = 0,
  reasons = [],
  ints = [];
const $ = (s) => document.querySelector(s),
  esc = (s) =>
    String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const store = {
  get(k, d) {
    try {
      const v = localStorage.getItem(k);
      return v ? JSON.parse(v) : d;
    } catch (e) {
      return d;
    }
  },
  set(k, v) {
    try {
      localStorage.setItem(k, JSON.stringify(v));
    } catch (e) {}
  },
};
let fmore = store.get("jt_fmore", false);
const T12 = ["1", "2", "u"],
  t12 = () => JSON.stringify([...(filt.tier || [])].sort()) === JSON.stringify(T12);
let swhy = "",
  sq = ""; // Skipped tab: who skipped (""=all, "me", "cleared") and its search
let filt = {},
  sort = "new",
  fopen = store.get("jt_fopen", true),
  fq = ""; // the board opens on everything, newest first
const TRACK = ["Track", ["eng", "adj"], { eng: "Engineering", adj: "Other engineering / adjacent" }];
const FL = {
  tier: ["Tier", ["1", "2", "u", "3", "4"], { u: "? (unclear)" }],
  yrs: ["Years", ["0-2", "3+", "none"], { none: "not stated" }],
  age: [
    "Posted",
    ["7", "14", "old", "none"],
    { "7": "this week", "14": "last 2 weeks", old: "older", none: "no date" },
  ],
  role: ["Role", null, {}],
  track: TRACK,
  found: [
    "Found",
    ["latest", "7", "old", "none"],
    { latest: "latest scan", 7: "this week", old: "older", none: "no date" },
  ],
  prio: ["Priority", null, { "-": "not on Watchlist" }],
  grp: ["Group", ["Referral", "Top", "Other"], {}],
  pay: ["Pay", ["listed", "none"], { none: "not listed" }],
};
const FMORE = ["found", "prio", "grp", "pay"]; // under More filters
const ORDERS = [
  ["new", "Newest found"],
  ["mine", "My order"],
  ["years", "Fewest years"],
  ["due", "Due soonest"],
];
// "Closes Dec 18 (3 days)"; red when 3 or fewer days are left. Past deadlines: "Closed Dec 18?" (many stay open).
function closes(o) {
  if (!o.deadline) return "";
  const [y, m, d] = o.deadline.split("-").map(Number),
    day = new Date(y, m - 1, d).toLocaleDateString("en-US", { month: "short", day: "numeric" }),
    n = o.days_left;
  if (n < 0) return `<span class="dl past" title="The posting's deadline has passed; some stay open, so open the link to check">Closed ${day}?</span>`;
  return `<span class="dl${n <= 3 ? " soon" : ""}">Closes ${day} (${n === 0 ? "today" : n === 1 ? "1 day" : n + " days"})</span>`;
}
function shortBadge(o) {
  return o.short
    ? `<span class="g sw" title="The posting gives only a few days between posting and its deadline (Settings: Watch: short window). These go first.">Short window</span>`
    : "";
}
// "Often closes fast": no deadline given, but this company's postings often close within days. Only a hint: it doesn't
// change the order.
function fastBadge(o) {
  const f = o.fast;
  return f
    ? `<span class="g fast" title="No deadline given. About ${f.share}% of this company's postings closed within ${f.days} days (${f.watched} watched${f.rough ? "; rough so far" : ""}). A hint only: it doesn't change the order.">Often closes fast</span>`
    : "";
}
const openFor = (o) => `${o.open_more ? "more than" : "about"} ${o.open_days} day${o.open_days === 1 ? "" : "s"}`;
function usuallyOpen(o) {
  return o.open_days == null
    ? ""
    : `<span class="uo" title="How long this company's postings usually stay up, from your scans. See Settings.">Usually open ${openFor(o)}</span>`;
}
const filtered = () => tab === "review" || tab === "greyed";
async function api(p, b) {
  const r = await fetch(
    p,
    b ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) } : {},
  );
  return r.json();
}
function msg(t) {
  const m = $("#msg");
  m.textContent = t || "";
  m.style.display = t ? "block" : "none";
}
function pend(st) {
  $("#pend").title = st.pending ? "Recorded here; written to the workbook when you press Save or Done" : "";
  $("#pend").innerHTML = st.pending
    ? `<b>${st.pending}</b> unsaved` + (st.excel ? " · close the tracker in Excel before saving" : "")
    : st.excel
      ? "Tracker is open in Excel"
      : "Everything is saved";
  $("#save").disabled = !st.pending;
  if (st.emails != null) $("#etab").innerHTML = st.emails ? `Emails <b class="cnt">${st.emails}</b>` : "Emails";
}
function cover(on, t, p) {
  $("#cover").classList.toggle("on", on);
  if (t) $("#covt").textContent = t;
  $("#covp").textContent = p || "";
}
async function save(quit) {
  const st = await api("/api/status");
  if (st.excel) {
    msg("The tracker is open in Excel. Save and close it there (Cmd+S, Cmd+W), then press Save again.");
    return false;
  }
  cover(
    true,
    quit ? "Saving and closing..." : "Saving to the workbook...",
    st.adds ? `Adding ${st.adds} job(s) to My list: about ${Math.max(5, st.adds * 6)} seconds.` : "A few seconds.",
  );
  const r = await api(quit ? "/api/quit" : "/api/apply", {});
  cover(false);
  if (quit && !r.pending) {
    document.body.innerHTML = `<main><h2>Saved. You can close this tab.</h2><p>${esc(r.message || "")}</p></main>`;
    return true;
  }
  msg(r.message);
  return true;
}
function mark(text, words) {
  let t = esc(text);
  for (const w of words) {
    const re = new RegExp("(?<![\\w])(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")(?![\\w])", "gi");
    t = t.replace(re, "<mark>$1</mark>");
  }
  return t;
}
function query() {
  let q = `show=${tab}&start=${start}&sort=${sort}`;
  if (filtered()) {
    for (const k in FL) if (filt[k] && filt[k].length) q += `&${k}=${encodeURIComponent(filt[k].join(","))}`;
    if (fq) q += `&q=${encodeURIComponent(fq)}`;
  } else if (tab === "skipped") {
    if (swhy) q += `&why=${swhy}`;
    if (sq) q += `&q=${encodeURIComponent(sq)}`;
  }
  return q;
}
let seq = 0; // only the newest request's answer is shown (typing fast sends several)
function keepInput(sel, fn) {
  const o = $(sel),
    live = o && document.activeElement === o ? { v: o.value, s: o.selectionStart, e: o.selectionEnd } : null;
  fn();
  const n = $(sel);
  if (n && live) {
    n.value = live.v;
    n.focus();
    n.setSelectionRange(live.s, live.e);
  }
}
async function load() {
  msg("");
  setHelp();
  if (tab === "list") return loadList();
  if (tab === "emails") return loadEmails();
  if (tab === "settings") {
    $("#filters").innerHTML = "";
    $("#nudge").innerHTML = "";
    return settings();
  }
  const my = ++seq;
  const d = await api(`/api/cards?${query()}`);
  if (my !== seq) return;
  data = d;
  if (data.error) {
    msg(data.error);
    return;
  }
  start = data.start ?? 0;
  pend(data);
  keepInput(tab === "skipped" ? "#sq" : "#fq", renderFilters);
  render();
  if (tab === "review") {
    clearNote();
    breakNote();
  }
  if (data.wrapped) msg("That was the end of the list. Back to the top: these are the jobs you passed with Next.");
}
function skipBar() {
  const c = (data.counts || {}).why || {},
    all = (c.me || 0) + (c.cleared || 0);
  $("#nudge").innerHTML = "";
  $("#filters").innerHTML = `<div id="sbox"><div class="frow"><b>Show</b>${[
    ["", "All", all],
    ["me", "Skipped by me", c.me || 0],
    ["cleared", "Cleared (no decision)", c.cleared || 0],
  ]
    .map(([v, l, n]) => `<button class="fc${swhy === v ? " on" : ""}" data-why="${v}">${l}<span>(${n})</span></button>`)
    .join(
      "",
    )}</div><div class="frow"><b>Search</b><input id="sq" placeholder="company, title, place or reason" value="${esc(sq)}"></div>${data.kept ? `<div class="hint" id="kept">Posting text kept for ${data.kept[0]} of ${data.kept[1]} jobs you've decided on (some were never read: filtered by title, or the site didn't answer).</div>` : ""}</div>`;
  $("#filters")
    .querySelectorAll("[data-why]")
    .forEach(
      (b) =>
        (b.onclick = () => {
          swhy = b.dataset.why;
          refilter();
        }),
    );
  let t;
  $("#sq").oninput = () => {
    clearTimeout(t);
    t = setTimeout(() => {
      sq = $("#sq").value.trim();
      refilter();
    }, 350);
  };
}
function clearNote() {
  const seen = store.get("jt_clear_seen", "");
  const c = (data.clears || []).filter((x) => x.stamp > seen);
  const n = c.reduce((a, x) => a + x.n, 0);
  if (!n) return;
  const last = c[c.length - 1].stamp;
  $("#nudge").insertAdjacentHTML(
    "afterbegin",
    `<div class="nudge" id="cnote">${n} job${n > 1 ? "s" : ""} you hadn't decided on moved to Skipped (${data.clear_far && data.clear_days ? `no decision: Tier 4 after ${data.clear_far} days, the rest after ${data.clear_days}` : "no decision in time"}). Bring back puts one back.<button class="act" id="cseen">See them</button><button class="act" id="cok">OK</button></div>`,
  );
  $("#cseen").onclick = () => {
    store.set("jt_clear_seen", last);
    swhy = "cleared";
    sq = "";
    document.querySelector('.tabs button[data-t="skipped"]').click();
  };
  $("#cok").onclick = () => {
    store.set("jt_clear_seen", last);
    $("#cnote").remove();
  };
}
function label(k, v) {
  const m = FL[k][2];
  return m[v] ?? (k === "prio" ? "P" + v : v);
}
function summary() {
  const on = [sort === "new" ? "newest found first" : sort === "years" ? "fewest years first" : sort === "due" ? "due soonest" : "my order"].concat(
    Object.keys(FL)
      .filter((k) => filt[k] && filt[k].length)
      .map((k) => FL[k][0] + " " + filt[k].map((v) => label(k, v)).join(", ")),
  );
  if (fq) on.push(`"${fq}"`);
  return on.join(" · ") + (on.length === 1 ? " · everything" : "");
}
function renderFilters() {
  const F = $("#filters");
  if (tab === "skipped") return skipBar();
  if (!filtered()) {
    F.innerHTML = "";
    $("#nudge").innerHTML = "";
    return;
  }
  const c = data.counts || {};
  const row = (k) => {
    let vals = FL[k][1];
    const have = c[k] || {};
    if (!vals) {
      vals = Object.keys(have).sort((a, b) => (k === "prio" ? (a === "-") - (b === "-") || a - b : have[b] - have[a]));
    }
    const sel = filt[k] || [];
    vals = vals.filter((v) => have[v] || sel.includes(v));
    if (!vals.length) return "";
    return `<div class="frow"><b>${FL[k][0]}</b>${vals.map((v) => `<button class="fc${sel.includes(v) ? " on" : ""}${have[v] ? "" : " zero"}" data-f="${k}" data-v="${esc(v)}">${esc(label(k, v))}<span>(${have[v] || 0})</span></button>`).join("")}</div>`;
  };
  const main = Object.keys(FL)
      .filter((k) => !FMORE.includes(k))
      .map(row)
      .join(""),
    more = FMORE.map(row).join(""),
    nmore = FMORE.filter((k) => filt[k] && filt[k].length).length,
    any = Object.keys(filt).some((k) => filt[k] && filt[k].length) || fq;
  F.innerHTML = `<details id="fbox" ${fopen ? "open" : ""}><summary>View <span>· ${esc(summary())}</span></summary><div class="frow"><b>Order</b>${ORDERS.map(([k, l]) => `<button class="fc${sort === k ? " on" : ""}" data-s="${k}">${l}</button>`).join("")}<button class="fc${t12() ? " on" : ""}" id="ft12" title="Only Tier 1, 2 and unclear places (tap again for all tiers)">Tier 1-2</button><button class="act" id="fclear" ${any ? "" : "disabled"} title="Show everything again (keeps the order)">Clear filters</button></div>${main}${more ? `<details id="fmore" ${fmore || nmore ? "open" : ""}><summary>More filters${nmore ? ` (${nmore} on)` : ""}</summary>${more}</details>` : ""}<div class="frow"><b>Search</b><input id="fq" placeholder="company, title or place" value="${esc(fq)}"></div><div class="hint" style="font-size:12.5px;color:var(--mut)">Order changes only the order; your filters stay. Tap a chip to show only those; tap again to undo. No chip picked in a row = all of them. Numbers = jobs you'd see with your other filters.</div></details>`;
  $("#fbox").ontoggle = () => {
    fopen = $("#fbox").open;
    store.set("jt_fopen", fopen);
  };
  if ($("#fmore"))
    $("#fmore").ontoggle = () => {
      fmore = $("#fmore").open;
      store.set("jt_fmore", fmore);
    };
  F.querySelectorAll(".fc[data-f]").forEach(
    (b) =>
      (b.onclick = () => {
        const k = b.dataset.f,
          v = b.dataset.v;
        const s = new Set(filt[k] || []);
        s.has(v) ? s.delete(v) : s.add(v);
        filt[k] = [...s];
        refilter();
      }),
  );
  $("#fclear").onclick = () => {
    filt = {};
    fq = "";
    refilter();
  };
  $("#ft12").onclick = () => {
    if (t12()) delete filt.tier;
    else filt.tier = [...T12];
    refilter();
  };
  F.querySelectorAll(".fc[data-s]").forEach(
    (b) =>
      (b.onclick = () => {
        sort = b.dataset.s;
        refilter();
      }),
  );
  let tmr;
  $("#fq").oninput = (e) => {
    clearTimeout(tmr);
    tmr = setTimeout(() => {
      fq = $("#fq").value.trim();
      start = 0;
      focus = 0;
      load();
    }, 350);
  };
  const N = $("#nudge");
  N.innerHTML = "";
  if (tab === "review" && filt.tier && filt.tier.length && data.total <= 5) {
    const more = Object.entries(c.tier || {}).filter(([v, n]) => n && !filt.tier.includes(v));
    if (more.length) {
      N.innerHTML = `<div class="nudge">${data.total ? `Only ${data.total} job(s) left` : "Nothing left"} in Tier ${filt.tier.map((v) => label("tier", v)).join(", ")}. ${more.map(([v, n]) => `Tier ${esc(label("tier", v))} has ${n}`).join(", ")}.<button class="act" id="more">Include them</button></div>`;
      $("#more").onclick = () => {
        filt.tier = [...new Set([...filt.tier, ...more.map((x) => x[0])])];
        refilter();
      };
    }
  }
}
function refilter() {
  start = 0;
  focus = 0;
  load();
}
function cardNext() {
  const shown = document.querySelectorAll(".card[data-i]").length,
    gone = document.querySelectorAll(".card[data-i].done").length;
  start += shown - gone;
  focus = 0;
  load();
}
function cardPrev() {
  start = Math.max(0, start - 5);
  focus = 0;
  load();
}
function rbox(kind, list) {
  return `<span class="reasons" data-kind="${kind}">${list.map((r, j) => `<button data-r="${esc(r)}">${j + 1} ${esc(r)}</button>`).join("")}<button data-o="1">O other...</button><input placeholder="type a reason, Enter"><button data-r="">no reason</button></span>`;
}
function render() {
  const L = $("#list");
  if (!data.cards.length) {
    L.innerHTML = `<p class="help">${tab === "review" ? (data.total === 0 && filtered() ? "Nothing left to review with these filters. New jobs arrive with the next scan." : "Nothing left to review.") : "Nothing here."}</p>`;
    $("#nav").innerHTML = "";
    return;
  }
  L.innerHTML = data.cards
    .map((c, i) => {
      const multi = c.rows.length > 1;
      const locs = c.rows
        .map((r, j) =>
          multi
            ? `<label><input type="checkbox" data-k="${esc(r.key)}" ${j === 0 ? "checked" : ""}> ${esc(r.location)} · Tier ${esc(r.tier ?? "?")}${r.pay && r.pay !== c.pay ? " · " + esc(r.pay) : ""} · <a href="${esc(r.link)}" target="_blank">open</a></label>`
            : `${esc(r.location)} · Tier ${esc(r.tier ?? "?")} · <a href="${esc(r.link)}" target="_blank">open posting</a>`,
        )
        .join("");
      const act =
        tab === "skipped" || tab === "interesting"
          ? `<button class="add" data-a="restore">Bring back</button>`
          : `<button class="add" data-a="add">Add<kbd>A</kbd></button><button class="star" data-a="star" title="Add it as a top pick: it goes to the top of My list">&#9733; Top pick<kbd>T</kbd></button><button class="skip" data-a="skip">Skip<kbd>S</kbd></button><button class="int" data-a="interesting">Interesting<kbd>I</kbd></button><button data-a="later">Later<kbd>L</kbd></button>${rbox("skip", reasons)}${rbox("interesting", ints)}`;
      return `<div class="card" tabindex="0" data-i="${i}"><div class="top"><span class="co">${esc(c.company)}</span><span class="g ${esc(c.group)}">${esc(c.group)}</span>${c.role ? `<span class="g">${esc(c.role)}</span>` : ""}${c.prio ? `<span class="g">P${esc(c.prio)}</span>` : ""}${c.found && c.found === data.latest && tab === "review" ? `<span class="g new">New</span>` : ""}${shortBadge(c)}${fastBadge(c)}</div>
<div class="ti">${esc(c.title)}</div><div class="facts"><span>Years <b>${c.years ?? "not stated"}</b></span><span>Fit <b>${c.fit ?? "?"}</b>/10</span><span>Pay <b>${esc(c.pay || "not listed")}</b></span><span>Posted <b>${c.posted ? esc(c.posted) + " (" + c.ago + "d ago)" : "?"}</b></span><span>Found <b>${c.found ? esc(c.found) : "?"}</b></span>${c.deadline ? `<span>${closes(c)}</span>` : ""}${usuallyOpen(c)}${multi ? `<span><b>${c.rows.length}</b> locations</span>` : ""}</div>
${c.watch.length || c.flags.length ? `<div class="watch">${c.flags.map((w, i) => `<span class="w f" title="${esc((c.flag_tips || [])[i] || "")}">${esc(w)}</span>`).join("")}${c.watch.map((w) => `<span class="w">${esc(w)}</span>`).join("")}</div>` : ""}
<div class="locs">${locs}</div>${c.requirements ? `<div class="req">Requirements: ${esc(c.requirements)}</div>` : ""}${c.filtered ? `<div class="grey">Filtered out: ${esc(c.filtered)}</div>` : ""}${c.reason != null && (tab === "skipped" || tab === "interesting") ? `<div class="grey">${tab === "skipped" ? "Skipped" : "Saved"} ${esc(c.when)}${c.reason ? ": " + esc(c.reason) : ""}</div>` : ""}
${c.fit_notes ? `<div class="notes">Fit: ${esc(c.fit_notes)}</div>` : ""}<details><summary>Description</summary><div class="desc">${c.description ? mark(c.description, c.watch) : "Not saved. Use the link above."}</div></details>
<div class="btns">${c.rows[0].link ? `<button data-a="open" title="Open the job posting in a new tab">Open posting &#8599;<kbd>O</kbd></button>` : ""}${act}</div></div>`;
    })
    .join("");
  $("#nav").innerHTML =
    `<button class="act" id="prev" ${start ? "" : "disabled"}>Previous 5 (P)</button><span>${start + 1}-${start + data.cards.length} of ${data.total} ${tab === "review" ? "left to review" : "jobs"}</span><button class="act" id="next" ${start + data.cards.length < data.total ? "" : "disabled"}>Next 5 (N)</button>`;
  $("#prev").onclick = cardPrev;
  $("#next").onclick = cardNext;
  document.querySelectorAll(".card[data-i]").forEach((el) => {
    el.onclick = (e) => {
      setFocus(+el.dataset.i, false);
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.a) act(+el.dataset.i, b.dataset.a);
      if (b.dataset.o) other(+el.dataset.i);
      if (b.dataset.r !== undefined) choose(+el.dataset.i, b.closest(".reasons").dataset.kind, b.dataset.r);
    };
    el.querySelectorAll(".reasons input").forEach(
      (inp) =>
        (inp.onkeydown = (e) => {
          e.stopPropagation();
          const kind = inp.closest(".reasons").dataset.kind;
          if (e.key === "Enter") choose(+el.dataset.i, kind, inp.value.trim());
          if (e.key === "Escape") {
            inp.closest(".reasons").classList.remove("other");
          }
        }),
    );
  });
  setFocus(Math.min(focus, data.cards.length - 1), false);
}
function setFocus(i, scroll = true) {
  focus = Math.max(0, i);
  document.querySelectorAll(".card[data-i]").forEach((c) => c.classList.toggle("focus", +c.dataset.i === focus));
  const el = document.querySelector(`.card[data-i="${focus}"]`);
  if (el && scroll) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
}
function keysOf(i, picked) {
  const el = document.querySelector(`.card[data-i="${i}"]`),
    c = data.cards[i];
  if (picked && c.rows.length > 1) return [...el.querySelectorAll("input:checked")].map((x) => x.dataset.k);
  return c.rows.map((r) => r.key);
}
async function act(i, a) {
  const el = document.querySelector(`.card[data-i="${i}"]`);
  if (a === "open") {
    const c = data.cards[i],
      r =
        c &&
        (c.rows.find((x) => {
          const b = el && el.querySelector(`input[data-k="${CSS.escape(x.key)}"]`);
          return b && b.checked;
        }) ||
          c.rows[0]);
    if (r && r.link) window.open(r.link, "_blank", "noopener");
    return;
  }
  if (!el || el.classList.contains("done")) return;
  if (a === "skip" || a === "interesting") {
    el.querySelectorAll(".reasons").forEach((r) => r.classList.toggle("on", r.dataset.kind === a));
    el.dataset.asking = a;
    return;
  }
  const all = keysOf(i, false);
  let st;
  if (a === "add" || a === "star") {
    const pick = keysOf(i, true);
    if (!pick.length) {
      msg("Tick at least one location to add.");
      return;
    }
    st = await api("/api/decide", { action: "add", keys: all, add: pick, star: a === "star" });
  } else st = await api("/api/decide", { action: a, keys: all });
  done(el, st);
}
function other(i) {
  const el = document.querySelector(`.card[data-i="${i}"]`);
  const box = el.querySelector(`.reasons[data-kind="${el.dataset.asking || "skip"}"]`);
  box.classList.add("other");
  box.querySelector("input").focus();
}
async function choose(i, kind, r) {
  const el = document.querySelector(`.card[data-i="${i}"]`);
  delete el.dataset.asking;
  const st = await api("/api/decide", { action: kind, keys: keysOf(i, false), reason: r });
  done(el, st);
}
async function done(el, st) {
  el.classList.add("done");
  pend(st);
  const left = [...document.querySelectorAll(".card[data-i]")].filter((c) => !c.classList.contains("done"));
  if (left.length) {
    setFocus(+left[0].dataset.i);
    return;
  }
  focus = 0;
  await load();
  window.scrollTo({ top: 0, behavior: "smooth" });
}
function days(v) {
  const x = parseInt(v, 10);
  return isNaN(x) ? null : Math.max(0, x);
}
async function settings() {
  const s = await api("/api/settings");
  $("#nav").innerHTML = "";
  $("#list").innerHTML = `<div class="card set" id="scanbox"></div><div class="card set" id="openbox"></div><div class="card set">
<label>Referral companies</label><textarea id="s_ref" rows="2">${esc(s.apply_referral || "")}</textarea>
<label>Top companies</label><textarea id="s_top" rows="4">${esc(s.apply_top || "")}</textarea><div class="hint">Comma-separated. These set each job's Group (a filter here, Apply Group in jobs.csv); they don't change the order. Every other company is Other.</div>
<label>Watch-out words</label><textarea id="s_watch" rows="3">${esc(s.review_watch_outs || "")}</textarea><div class="hint">Highlighted on each job (never hidden).</div>
<label>No-relocation wording</label><textarea id="s_relo" rows="2">${esc(s.review_no_relo || "")}</textarea><div class="hint">A job saying one of these is labeled "no relocation help" (never hidden).</div>
<label>Security-clearance wording</label><textarea id="s_clear" rows="2">${esc(s.review_clearance || "")}</textarea><div class="hint">A job saying one of these is labeled "security clearance" (never hidden). Hover the label to see the sentence.</div>
<label>Clear jobs you haven't decided on</label><div>Tier 4 after <input id="s_cfar" type="number" min="0" style="width:70px" value="${esc(s.review_clear_far ?? 5)}"> days, everything else after <input id="s_cdays" type="number" min="0" style="width:70px" value="${esc(s.review_clear_days ?? 20)}"> days</div><div class="hint">They move to Skipped (Show: Cleared), where Bring back returns them. Referral companies always get the longer limit. 0 = never.</div>
<label>Skip reasons</label><textarea id="s_reasons" rows="2">${esc(s.review_skip_reasons || "")}</textarea><div class="hint">Offered when you skip (keys 1-9). "Other" always lets you type one.</div>
<label>Interesting reasons</label><textarea id="s_ints" rows="2">${esc(s.review_interest_reasons || "")}</textarea><div class="hint">Offered when you mark a job Interesting (key I, then 1-9).</div>
<div class="btns"><button class="add" id="s_save">Save settings</button></div></div>`;
  $("#s_save").onclick = async () => {
    const st = await api("/api/settings", {
      apply_referral: $("#s_ref").value,
      apply_top: $("#s_top").value,
      review_watch_outs: $("#s_watch").value,
      review_no_relo: $("#s_relo").value,
      review_clearance: $("#s_clear").value,
      review_skip_reasons: $("#s_reasons").value,
      review_interest_reasons: $("#s_ints").value,
      review_clear_far: days($("#s_cfar").value),
      review_clear_days: days($("#s_cdays").value),
    });
    pend(st);
    const s2 = await api("/api/settings");
    reasons = s2.reasons || [];
    ints = s2.ints || [];
    msg("Settings recorded; they go into the workbook with your next Save.");
  };
  renderScans();
}
let scans = null,
  scanTimer = null;
const isRun = (sc) => sc && sc.catchup && (sc.catchup.state === "running" || sc.catchup.state === "starting");
const when = (x) =>
  String(x || "")
    .replace("T", " ")
    .slice(0, 16);
const nco = (n) => `${n} compan${n === 1 ? "y" : "ies"}`;
function progress(sc) {
  const c = sc.catchup || {},
    tot = c.company ? 1 : sc.companies.length;
  return `Catching up${c.company ? " on " + esc(c.company) : ""} (the last ${esc(c.days || sc.first_days)} days): ${Math.min(sc.progress.done || 0, tot)} of ${nco(tot)} read${sc.progress.last ? ` · <span class="sub">${esc(sc.progress.last)}</span>` : ""}. You'll get a notification when it's done; the new jobs appear on New matches.`;
}
async function getScans() {
  scans = await api("/api/scans");
  return scans;
}
function scansHTML(sc) {
  const c = sc.catchup || {},
    run = isRun(sc);
  const auto = sc.auto.available
    ? `<label>Automatic daily scan</label><div><b>${sc.auto.on ? "On" : "Off"}</b> <button class="act" id="s_auto">${sc.auto.on ? "Turn off" : "Turn on"}</button></div><div class="hint">Scans every active company once a day, from 6:30 am. If your Mac is asleep or the tracker is open in Excel, it tries again each hour until 9:30 pm. ${sc.auto.last_done ? `Last automatic scan: ${esc(sc.auto.last_done)}${sc.auto.last_found != null ? ` (${esc(sc.auto.last_found)} new)` : ""}. ` : ""}The first time it runs, macOS may ask whether Python can open this folder: click Allow.</div>`
    : "";
  const last = sc.last_scan
    ? `Last scan: ${esc(sc.last_scan)}${sc.days_since ? ` (${sc.days_since} day${sc.days_since > 1 ? "s" : ""} ago)` : " (today)"}.`
    : "No scan yet.";
  const line = run
    ? `<div class="nudge">${progress(sc)}</div>`
    : c.state === "done"
      ? `<div class="hint">Last catch-up, ${esc(when(c.finished))}: ${esc(c.found)} new match(es), ${esc(c.best)} in Tier 1-2.</div>`
      : c.state === "error"
        ? `<div class="hint">The last catch-up didn't finish: ${esc(c.message || "")}.</div>`
        : "";
  return `<h3 style="margin:0 0 6px">Scans</h3>${auto}<label>Catch up on the last ${sc.first_days} days</label><div><select id="s_cuco"><option value="">All companies</option>${sc.companies.map((x) => `<option>${esc(x)}</option>`).join("")}</select> <button class="act" id="s_cu" ${run || sc.running ? "disabled" : ""}>Catch up</button>${sc.running && !run ? ` <span class="sub">(a scan is running)</span>` : ""}</div><div class="hint">Checks postings from the last ${sc.first_days} days that are still open, with your current settings. Use it after changing keywords, skip words or places, or after a long break. Jobs you've already been shown, skipped or saved aren't repeated. ${last} It runs in the background: keep the tracker closed in Excel until it's done.</div>${line}`;
}
function openHTML(o) {
  const ok = o.rows.filter((r) => r.enough),
    no = o.rows.filter((r) => !r.enough);
  const table = ok.length
    ? `<table class="ot"><thead><tr><th>Company</th><th>Usually open</th><th>Closed within ${o.days} days</th><th>Postings watched</th></tr></thead><tbody>${ok
        .map(
          (r) =>
            `<tr><td>${esc(r.company)}</td><td>${openFor({ open_days: r.days, open_more: r.more })}${r.rough ? ` <span class="sub" title="Partly from the older weekly link checks, which can be a week or more off">rough</span>` : ""}</td><td>${Math.round(r.fast * 100)}%</td><td>${r.watched} <span class="sub">(${r.closed} closed)</span></td></tr>`,
        )
        .join("")}</tbody></table>`
    : `<div>Not enough data yet. Each daily scan adds to it; expect the first companies after a week or two.</div>`;
  return `<h3 style="margin:0 0 6px">How long postings stay open</h3>${table}<div class="hint">Most companies don't post a deadline, so this shows how long their postings usually last, fastest first. It comes from your scans and link checks. "Usually open" is when about half have closed.</div>${no.length ? `<details><summary>Not enough data yet: ${nco(no.length)}</summary><div class="hint">A company needs ${o.min_watched} postings watched and ${o.min_closed} closed.</div><div class="sub">${no.map((r) => `${esc(r.company)} (${r.watched})`).join(", ")}</div></details>` : ""}`;
}
async function renderScans() {
  const sc = await getScans(),
    B = $("#scanbox");
  if (!B || tab !== "settings") return;
  B.innerHTML = scansHTML(sc);
  if ($("#openbox") && sc.open) {
    const shown = !!$("#openbox details[open]");
    $("#openbox").innerHTML = openHTML(sc.open);
    if (shown && $("#openbox details")) $("#openbox details").open = true;
  }
  if ($("#s_auto"))
    $("#s_auto").onclick = async () => {
      $("#s_auto").disabled = true;
      const r = await api("/api/autoscan", { on: !sc.auto.on });
      msg(r.message || "");
      renderScans();
    };
  $("#s_cu").onclick = async () => {
    $("#s_cu").disabled = true;
    const r = await api("/api/catchup", { company: $("#s_cuco").value });
    msg(
      r.ok
        ? "Catch-up started. You'll get a notification when it's done; the new jobs appear on New matches."
        : r.message,
    );
    renderScans();
  };
  clearTimeout(scanTimer);
  if (isRun(sc)) scanTimer = setTimeout(renderScans, 4000);
}
async function breakNote() {
  if (!scans || isRun(scans)) await getScans();
  const sc = scans,
    run = isRun(sc);
  let t = "",
    key = "";
  if (run) t = progress(sc);
  else if (sc.gap) {
    t = `A scan on ${esc(sc.gap.date)} came after a long break, so postings older than ${esc(sc.gap.days)} days weren't checked at ${nco(sc.gap.companies)}.`;
    key = "gap " + sc.gap.date;
  } else if (sc.days_since != null && sc.days_since > sc.cap) {
    t = `The last scan was ${sc.days_since} days ago, so newer postings haven't been checked.`;
    key = "since " + sc.last_scan;
  }
  if (!t || (key && store.get("jt_break_ok", "") === key)) return;
  $("#nudge").insertAdjacentHTML(
    "afterbegin",
    `<div class="nudge" id="bnote">${t}${run ? "" : `<button class="act" id="bcu">Catch up on the last ${sc.first_days} days</button><button class="act" id="bok">OK</button>`}</div>`,
  );
  if ($("#bcu"))
    $("#bcu").onclick = async () => {
      $("#bcu").disabled = true;
      const r = await api("/api/catchup", { company: "" });
      scans = null;
      msg(r.ok ? "Catch-up started. You'll get a notification when it's done; the new jobs appear here." : r.message);
      load();
    };
  if ($("#bok"))
    $("#bok").onclick = () => {
      store.set("jt_break_ok", key);
      $("#bnote").remove();
    };
}
document.querySelectorAll(".tabs button").forEach(
  (b) =>
    (b.onclick = () => {
      document.querySelectorAll(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
      tab = b.dataset.t;
      page = 0;
      start = 0;
      focus = 0;
      load();
    }),
);
if ($("#resumes"))
  $("#resumes").onclick = async (e) => {
    e.preventDefault();
    const w = window.open("about:blank", "_blank");
    const r = await api("/api/open-resumes", {});
    if (r.state === "running") {
      if (w) w.location.href = r.url;
      else window.open(r.url, "_blank");
    } else {
      if (w) w.close();
      msg(r.message);
    }
  };
$("#addjob").onclick = () => {
  const b = $("#addbox");
  b.hidden = !b.hidden;
  if (!b.hidden) {
    window.scrollTo({ top: 0 });
    $("#a_url").focus();
  }
};
$("#a_close").onclick = () => {
  $("#addbox").hidden = true;
};
$("#a_go").onclick = async () => {
  const m = $("#a_msg"),
    go = $("#a_go");
  m.className = "";
  m.textContent = "Reading the posting...";
  go.disabled = true;
  try {
    const r = await api("/api/add-job", {
      url: $("#a_url").value.trim(),
      text: $("#a_text").value,
      title: $("#a_title").value,
      company: $("#a_co").value,
      star: $("#a_star").checked,
    });
    m.className = r.ok ? "good" : "bad";
    m.textContent = r.message || r.error || "";
    if (r.need === "text") $("#a_text").focus();
    if (r.need === "title") $("#a_title").focus();
    if (r.need === "company") $("#a_co").focus();
    if (r.ok) {
      ["#a_url", "#a_text", "#a_title", "#a_co"].forEach((s) => ($(s).value = ""));
      $("#a_star").checked = false;
    }
  } catch (e) {
    m.className = "bad";
    m.textContent = "Couldn't reach My Job Board. Is its Terminal window still open?";
  }
  go.disabled = false;
};
$("#save").onclick = async () => {
  if (await save(false)) {
    const t = $("#msg").textContent;
    await load();
    msg(t);
  }
};
$("#quit").onclick = () => save(true);
document.addEventListener("keydown", (e) => {
  if (tab === "list") {
    listKey(e);
    return;
  }
  if (!data || !data.cards || tab === "settings" || e.metaKey || e.ctrlKey || e.target.matches("input,textarea"))
    return;
  const k = e.key.toLowerCase();
  const el = document.querySelector(`.card[data-i="${focus}"]`);
  if (el && el.dataset.asking) {
    const kind = el.dataset.asking,
      list = kind === "skip" ? reasons : ints;
    if (/^[1-9]$/.test(k) && list[+k - 1]) {
      choose(focus, kind, list[+k - 1]);
      e.preventDefault();
    } else if (k === "o") {
      other(focus);
      e.preventDefault();
    } else if (k === "enter") {
      choose(focus, kind, "");
      e.preventDefault();
    } else if (k === "escape") {
      delete el.dataset.asking;
      el.querySelectorAll(".reasons").forEach((r) => r.classList.remove("on"));
    }
    return;
  }
  if (k === "o") act(focus, "open");
  else if (k === "a") act(focus, "add");
  else if (k === "t") act(focus, "star");
  else if (k === "s") act(focus, "skip");
  else if (k === "i") act(focus, "interesting");
  else if (k === "l") act(focus, "later");
  else if (k === "j") setFocus(Math.min(focus + 1, data.cards.length - 1));
  else if (k === "k") setFocus(focus - 1);
  else if (k === "f" && $("#fbox")) {
    const d = $("#fbox");
    d.open = !d.open;
  } else if (k === "e" && el) {
    const d = el.querySelector("details:not(#fbox)");
    d.open = !d.open;
  } else if (k === "n" && $("#next") && !$("#next").disabled) {
    cardNext();
  } else if (k === "p" && start) {
    cardPrev();
  }
});
const HELP0 = $("#help").innerHTML;
function setHelp() {
  $("#help").innerHTML =
    tab === "emails"
      ? "Check Email puts an email here when it can't tell which of your jobs it's about. Pick the job (its best guesses first; the list has every application), or <b>Not about a job I track</b>. Your answer updates that job when you press <b>Save</b>, and it's remembered: later emails in the same conversation, or from the same recruiter, go to that job by themselves.<br><b>Matched automatically</b> shows what it did by itself in the last 30 days. If one went to the wrong job, press <b>Wrong job?</b>: Save moves the update to the right one."
      : tab === "list"
      ? "My list is the To Apply tab of your tracker. <b>Sort</b>: the apply order (short-window jobs without a resume first, soonest deadline on top; then top picks (&#9733;); then Fit, then freshest: the same as jobs.csv's Apply Rank, what the Resume Builder goes by), referrals first, last added, fewest years, or due soonest (upcoming deadlines first). A red <b>Closes</b> date = 3 or fewer days left. <b>Group</b> filters to Referral, Top or Other companies. <b>Top pick</b> moves a job to the top; <b>Applied</b> moves it to Applied; <b>Not interested</b> or <b>Job closed / expired</b> takes it off (to the Closed tab); <b>Open posting</b> opens the job's page; <b>Copy posting</b> copies the full posting to paste into ChatGPT or Claude. <b>N/P</b> next/previous 5.<br>Changes go into the workbook when you press <b>Save</b> or <b>Done</b>."
      : HELP0;
}
const LFL = {
  tier: ["Tier", ["1", "2", "u", "3", "4"], { u: "? (unclear)" }],
  grp: ["Group", ["Referral", "Top", "Other"], {}],
  role: ["Role", null, {}],
  track: TRACK,
};
let lwhich = "todo",
  lall = store.get("jt_lall", false),
  lf = {},
  lq = "",
  lsort = store.get("jt_lsort", "fit");
const LSORTS = [
  ["fit", "Apply order"],
  ["referral", "Referrals first"],
  ["added", "Last added"],
  ["years", "Fewest years"],
  ["due", "Due soonest"],
];
if (!LSORTS.some((x) => x[0] === lsort)) lsort = "fit";
function lquery() {
  let q = `which=${lwhich}&page=${page}&all=${lall ? 1 : 0}&sort=${lsort}`;
  for (const k in LFL) if (lf[k] && lf[k].length) q += `&${k}=${encodeURIComponent(lf[k].join(","))}`;
  if (lq) q += `&q=${encodeURIComponent(lq)}`;
  return q;
}
async function loadList() {
  const my = ++seq;
  const d = await api(`/api/list?${lquery()}`);
  if (my !== seq) return;
  data = d;
  if (data.error) {
    msg(data.error);
    return;
  }
  if (!data.jobs.length && page > 0) {
    page--;
    return loadList();
  }
  pend(data);
  keepInput("#lq", renderListBar);
  renderList();
}
function renderListBar() {
  const c = data.counts || {},
    T = data.totals || {};
  const chips = Object.keys(LFL)
    .map((k) => {
      let vals = LFL[k][1];
      const have = c[k] || {};
      if (!vals) vals = Object.keys(have).sort((a, b) => have[b] - have[a]);
      const sel = lf[k] || [];
      vals = vals.filter((v) => have[v] || sel.includes(v));
      if (!vals.length) return "";
      return `<div class="frow"><b>${LFL[k][0]}</b>${vals.map((v) => `<button class="fc${sel.includes(v) ? " on" : ""}${have[v] ? "" : " zero"}" data-lf="${k}" data-v="${esc(v)}">${esc(LFL[k][2][v] ?? v)}<span>(${have[v] || 0})</span></button>`).join("")}</div>`;
    })
    .join("");
  $("#filters").innerHTML =
    `<div id="lbox"><div class="frow"><b>Show</b><button class="fc${lwhich === "todo" ? " on" : ""}" data-w="todo">To apply<span>(${T.todo ?? 0})</span></button><button class="fc${lwhich === "applied" ? " on" : ""}" data-w="applied">Applied<span>(${T.applied ?? 0})</span></button><span class="gap"></span><button class="fc${lall ? "" : " on"}" data-all="0">5 at a time</button><button class="fc${lall ? " on" : ""}" data-all="1">Show all</button></div>${lwhich === "todo" ? `<div class="frow"><b>Sort</b>${LSORTS.map(([k, l]) => `<button class="fc${lsort === k ? " on" : ""}" data-ls="${k}" title="${k === "fit" ? "Short-window jobs without a resume first (soonest deadline on top), then top picks, then Fit: the same as jobs.csv's Apply Rank, what the Resume Builder goes by" : k === "due" ? "Jobs with an upcoming deadline first, soonest on top; then the rest in the apply order" : k === "referral" ? "Jobs at your referral companies first, then the rest; each part in the apply order" : k === "years" ? "Fewest years asked first (not stated last); each step in the apply order" : ""}">${l}</button>`).join("")}</div>` : ""}${chips}<div class="frow"><b>Search</b><input id="lq" placeholder="company, title, place or notes" value="${esc(lq)}"></div></div>`;
  $("#nudge").innerHTML = "";
  const B = $("#lbox");
  B.querySelectorAll("[data-w]").forEach(
    (b) =>
      (b.onclick = () => {
        lwhich = b.dataset.w;
        page = 0;
        loadList();
      }),
  );
  B.querySelectorAll("[data-ls]").forEach(
    (b) =>
      (b.onclick = () => {
        lsort = b.dataset.ls;
        store.set("jt_lsort", lsort);
        page = 0;
        loadList();
      }),
  );
  B.querySelectorAll("[data-all]").forEach(
    (b) =>
      (b.onclick = () => {
        lall = b.dataset.all === "1";
        store.set("jt_lall", lall);
        page = 0;
        loadList();
      }),
  );
  B.querySelectorAll("[data-lf]").forEach(
    (b) =>
      (b.onclick = () => {
        const k = b.dataset.lf,
          v = b.dataset.v;
        const s = new Set(lf[k] || []);
        s.has(v) ? s.delete(v) : s.add(v);
        lf[k] = [...s];
        page = 0;
        loadList();
      }),
  );
  let tmr;
  $("#lq").oninput = (e) => {
    clearTimeout(tmr);
    tmr = setTimeout(() => {
      lq = $("#lq").value.trim();
      page = 0;
      loadList();
    }, 350);
  };
}
const OUT = `<button class="skip" data-l="remove!" title="Not for you: it leaves My list (saved as Skipped on the Closed tab)">Not interested</button><button data-l="closed" title="The posting is closed or expired: it leaves My list (saved as Expired on the Closed tab)">Job closed / expired</button>`;
function openBtn(j) {
  return j.link ? `<button data-l="open" title="Open the job posting in a new tab">Open posting &#8599;</button>` : "";
}
function lbtns(j) {
  if (lwhich === "applied")
    return `${j.status === "Applied" ? `<button data-l="unapply" title="Marked applied by mistake? Move it back to To apply">Not applied</button>` : `<span class="g">${esc(j.status || "")}</span>`}${openBtn(j)}<button data-l="copy">Copy posting</button>`;
  return `<button class="star${j.top ? " on" : ""}" data-l="${j.top ? "unstar" : "star"}" title="${j.top ? "Make it a regular job again" : "Move it to the top of My list"}">${j.top ? "Not a top pick" : "&#9733; Top pick"}</button><button class="add" data-l="applied">Applied</button>${OUT}${openBtn(j)}<button data-l="copy" title="Copy the full posting, to paste into ChatGPT or Claude">Copy posting</button>`;
}
function flags(j) {
  return (
    shortBadge(j) +
    fastBadge(j) +
    closes(j) +
    (lwhich === "applied" ? "" : usuallyOpen(j)) +
    (j.labels || []).map((f) => `<span class="g lcbad" title="${esc(f[1])}">${esc(f[0])}</span>`).join("") +
    (j.resume
      ? `<span class="g rb" title="A resume was made for it in the Resume Builder, but it isn't marked Submitted there">Resume built</span>`
      : "") +
    (j.same_as
      ? `<span class="g lcbad" title="A different posting with the same title at this company: you applied to #${esc(j.same_as)}">Same title as #${esc(j.same_as)} (applied)</span>`
      : "")
  );
}
function jtitle(j) {
  return j.link ? `<a href="${esc(j.link)}" target="_blank" rel="noopener">${esc(j.title)}</a>` : esc(j.title);
}
function renderList() {
  const L = $("#list"),
    N = $("#nav");
  if (!data.jobs.length) {
    L.innerHTML = `<p class="help">${lwhich === "applied" ? "No applied jobs here yet." : data.totals.todo ? "No jobs with these filters." : "Nothing on My list yet. Add jobs from New matches, or with + Add a job."}</p>`;
    N.innerHTML = "";
    return;
  }
  if (lall) {
    L.innerHTML = `<table class="ltab"><thead><tr><th></th><th>Company</th><th>Job</th><th>Fit</th><th>Tier</th><th>${lwhich === "applied" ? "Applied" : lsort === "added" ? "Added" : lsort === "years" ? "Years" : lsort === "due" ? "Deadline" : "Posted"}</th><th></th></tr></thead><tbody>${data.jobs.map((j) => `<tr data-id="${esc(j.id)}"><td>${lwhich === "todo" ? `<button class="tpb${j.top ? " on" : ""}" data-l="${j.top ? "unstar" : "star"}" title="${j.top ? "Top pick (click to make it a regular job)" : "Make it a top pick"}">${j.top ? "&#9733;" : "&#9734;"}</button>` : ""}</td><td>${esc(j.company)}</td><td>${jtitle(j)}<div class="sub">${esc(j.location || "")}${j.pay ? " · " + esc(j.pay) : ""} ${flags(j)}</div></td><td>${j.fit ?? "?"}</td><td>${esc(j.tier)}</td><td>${esc(lwhich === "applied" ? j.applied || "" : lsort === "added" ? j.added || "?" : lsort === "years" ? (j.years ?? "not stated") : lsort === "due" ? j.deadline || "none" : j.posted || "?")}</td><td class="rb">${lwhich === "applied" ? (j.status === "Applied" ? `<button data-l="unapply">Not applied</button>` : `<span class="sub">${esc(j.status || "")}</span> `) : `<button data-l="applied">Applied</button>${OUT}`}${j.link ? `<button data-l="open" title="Open the job posting">Open &#8599;</button>` : ""}<button data-l="copy">Copy</button></td></tr>`).join("")}</tbody></table>`;
    N.innerHTML = `<span>${data.total} job(s)</span>`;
    return;
  }
  L.innerHTML = data.jobs
    .map(
      (
        j,
      ) => `<div class="card" data-id="${esc(j.id)}"><div class="top">${j.top ? `<span class="g tp">&#9733; Top pick</span>` : ""}<span class="co">${esc(j.company)}</span><span class="g ${esc(j.group)}">${esc(j.group)}</span>${j.role ? `<span class="g">${esc(j.role)}</span>` : ""}${j.link_check ? `<span class="g${/^Closed|closed once/.test(j.link_check) ? " lcbad" : ""}">Link: ${esc(j.link_check)}</span>` : ""}${flags(j)}</div>
<div class="ti">${jtitle(j)}</div><div class="facts"><span>Fit <b>${j.fit ?? "?"}</b>/10</span><span>Pay <b>${esc(j.pay || "not listed")}</b></span><span>${esc(j.location || "?")} · Tier <b>${esc(j.tier)}</b></span><span>Posted <b>${j.posted ? esc(j.posted) + (j.ago != null ? " (" + j.ago + "d ago)" : "") : "?"}</b></span>${j.deadline ? `<span>${closes(j)}</span>` : ""}<span>Years <b>${esc(j.years ?? "not stated")}</b></span>${j.applied ? `<span>Applied <b>${esc(j.applied)}</b></span>` : ""}${j.added ? `<span>Added <b>${esc(j.added)}</b></span>` : ""}</div>
${j.notes ? `<div class="notes">Notes: ${esc(j.notes)}</div>` : ""}${j.fit_notes ? `<div class="notes">Fit: ${esc(j.fit_notes)}</div>` : ""}<details><summary>Description</summary><div class="desc">${j.description ? esc(j.description) : "Not saved. Use the link above."}</div></details>
<div class="btns">${lbtns(j)}</div></div>`,
    )
    .join("");
  const pages = Math.ceil(data.total / 5);
  N.innerHTML = `<button class="act" id="prev" ${page ? "" : "disabled"}>Previous 5 (P)</button><span>${page * 5 + 1}-${Math.min(data.total, page * 5 + 5)} of ${data.total} jobs</span><button class="act" id="next" ${page + 1 < pages ? "" : "disabled"}>Next 5 (N)</button>`;
  $("#prev").onclick = () => {
    page--;
    loadList();
  };
  $("#next").onclick = () => {
    page++;
    loadList();
  };
}
function listKey(e) {
  if (e.metaKey || e.ctrlKey || e.target.matches("input,textarea")) return;
  const k = e.key.toLowerCase();
  if (k === "n" && $("#next") && !$("#next").disabled) {
    page++;
    loadList();
  } else if (k === "p" && page) {
    page--;
    loadList();
  }
}
function undoMsg(t, id, kind) {
  const m = $("#msg");
  m.innerHTML = esc(t) + ` <button class="act" id="undo">Undo</button>`;
  m.style.display = "block";
  $("#undo").onclick = async () => {
    const st = await api("/api/list-act", { id, action: "undo", kind });
    pend(st);
    msg("");
    loadList();
  };
}
async function copyPosting(id) {
  const get = () => api(`/api/posting?id=${encodeURIComponent(id)}`).then((r) => r.text || "");
  try {
    if (window.ClipboardItem && navigator.clipboard && navigator.clipboard.write) {
      await navigator.clipboard.write([
        new ClipboardItem({ "text/plain": get().then((t) => new Blob([t], { type: "text/plain" })) }),
      ]);
    } else {
      await navigator.clipboard.writeText(await get());
    }
    msg("Posting copied. Paste it into ChatGPT, Claude or your notes to tailor your resume.");
  } catch (e) {
    const t = await get();
    const m = $("#msg");
    m.innerHTML = `Couldn't copy it automatically. Press Cmd+C now (the text is selected):<textarea id="cpy" rows="6" style="width:100%">${esc(t)}</textarea>`;
    m.style.display = "block";
    const a = $("#cpy");
    a.focus();
    a.select();
  }
}
$("#list").addEventListener("click", async (e) => {
  if (tab !== "list") return;
  const b = e.target.closest("button[data-l]");
  if (!b) return;
  const el = b.closest("[data-id]");
  const id = el.dataset.id,
    a = b.dataset.l;
  if (a === "copy") return copyPosting(id);
  if (a === "open") {
    const jj = data.jobs.find((x) => String(x.id) === String(id));
    if (jj && jj.link) window.open(jj.link, "_blank", "noopener");
    return;
  }
  const act = a === "remove!" ? "remove" : a;
  const j = data.jobs.find((x) => String(x.id) === String(id)) || {};
  const st = await api("/api/list-act", { id, action: act });
  if (st.error) {
    msg(st.error);
    return;
  }
  pend(st);
  await loadList();
  const what = {
    applied: "Marked applied",
    remove: "Removed (not interested)",
    closed: "Removed (job closed)",
    unapply: "Moved back to To apply",
    star: "Top pick",
    unstar: "No longer a top pick",
  }[act];
  undoMsg(`${what}: ${j.title} @ ${j.company}.`, id, act === "star" || act === "unstar" ? "star" : "status");
});
setInterval(async () => {
  const st = await api("/api/status");
  if (data) pend(st);
}, 15000);
api("/api/settings").then((s) => {
  reasons = s.reasons || [];
  ints = s.ints || [];
  load();
});

// ------------------------------------------------------------------ Emails: which job is this email about?
let edata = null,
  eopen = null, // the matched email whose "Wrong job?" picker is open
  enew = null; // the email whose "add it as an application" form is open
const jobLabel = (j) => `#${j.id} ${j.title}${j.location ? " · " + j.location : ""}${j.status ? " · " + j.status : ""}`;
function jobDetails(j) {
  return [j.location, j.ref ? "Req " + j.ref : "", j.pay, j.status, j.applied ? "applied " + j.applied.slice(5) : ""]
    .filter(Boolean)
    .join(" · ");
}
// does the email name this job's city or requisition ID? (from the whole email when Check Email read it)
function hint(it, j) {
  if (it.hints && it.hints[j.id]) return it.hints[j.id];
  const t = `${it.subject} ${it.snippet}`.toLowerCase();
  if (j.ref && j.ref.length >= 4 && t.includes(j.ref.toLowerCase())) return "requisition " + j.ref;
  if (j.city && j.city.length >= 4 && t.includes(j.city.toLowerCase())) return j.city;
  return "";
}
function picker(it) {
  const opts =
    it.kind === "auto" ? it.company_jobs.filter((j) => !it.job || j.id !== it.job.id).slice(0, 4) : it.options;
  const seen = new Set(opts.map((j) => j.id));
  if (it.kind === "auto" && it.job) seen.add(it.job.id);
  const hints = opts.map((j) => hint(it, j));
  const some = hints.filter(Boolean).length;
  const rows = opts
    .map((j, n) => {
      const h = some && some < opts.length ? hints[n] : "";
      return `<div class="opt${h ? " hit" : ""}"><button class="add" data-pick="${esc(j.id)}">#${esc(j.id)} ${esc(j.title)}</button><span class="od">${esc(jobDetails(j))}</span>${
        h ? `<span class="g">The email mentions ${esc(h)}</span>` : ""
      }${j.link ? `<a class="lnk" href="${esc(j.link)}" target="_blank" rel="noopener">Posting &#8599;</a>` : ""}</div>`;
    })
    .join("");
  const same = it.company_jobs.filter((j) => !seen.has(j.id));
  const near = new Set(same.map((j) => j.id));
  const rest = edata.all_jobs.filter((j) => !seen.has(j.id) && !near.has(j.id));
  const o = (j, co) =>
    `<option value="${esc(j.id)}">${esc((co ? j.company + ": " : "") + `#${j.id} ${j.title} · ` + jobDetails(j))}</option>`;
  return `<div class="opts">${rows}</div><div class="btns"><select data-sel><option value="">${rows ? "Another job..." : "Pick the job..."}</option>${
    same.length ? `<optgroup label="${esc(it.company || "This company")}">${same.map((j) => o(j)).join("")}</optgroup>` : ""
  }<optgroup label="All your applications">${rest.map((j) => o(j, true)).join("")}</optgroup></select><button data-new="1">It's an application that's missing here</button><button data-pick="none">Not about a job I track</button>${
    it.link ? `<a class="lnk" href="${esc(it.link)}" target="_blank" rel="noopener">Open in Gmail &#8599;</a>` : ""
  }</div>${enew === it.id ? newForm(it) : ""}`;
}
// what the email itself names, with a link to look the job up
function saidLine(it) {
  const s = it.said || {};
  if (!s.title && !s.ref) return "";
  return `<div class="said">The email says: <b>${esc([s.title, s.ref ? "Req " + s.ref : ""].filter(Boolean).join(" \u00b7 "))}</b> <a class="lnk" href="${esc(s.search)}" target="_blank" rel="noopener" title="Postings that were taken down won't show">Search ${esc(s.where)} &#8599;</a></div>`;
}
function twinLine(it) {
  const t = it.twins || [];
  return t.length
    ? `<div class="said">#${t.map(esc).join(", #")} look the same on your tracker (same title and date, no requisition ID), so any of them is fine. Use a different one for each application.</div>`
    : "";
}
function newForm(it) {
  const s = it.said || {};
  return `<div class="enew"><b>Add it as an application</b><label>Company <input data-n="company" value="${esc(s.company || "")}"></label><label>Job title <input data-n="title" class="wide" value="${esc(s.title || "")}"></label><label>Requisition ID <input data-n="ref" value="${esc(s.ref || "")}"></label><label>Applied on, if you know <input type="date" data-n="applied" max="${esc(it.date)}"></label><button class="add" data-addnew="1">Add it</button><button data-new="1">Cancel</button></div>`;
}
function picked(it) {
  const what = it.new && !it.picked ? `a new application: ${it.new.title} (${it.new.company})` : it.answer === "none" ? "not about a job you track" : it.picked ? jobLabel(it.picked) : "#" + it.answer;
  const how = it.by_why ? ` <span class="sub">(${esc(it.by_why)} as an email you answered)</span>` : "";
  return `<div class="picked">You picked: <b>${esc(what)}</b>${how}${it.saved ? " (saved)" : ` <button class="act" data-undo="1">Undo</button>`}</div>`;
}
function emailHead(it) {
  return `<div class="top"><span class="co">${esc(it.company || it.from_name || it.from_addr)}</span><span class="g">${esc(it.cat)}</span><span class="sub">${esc(it.date)}</span></div><div class="ti">${esc(it.subject)}</div><div class="sub">From ${esc(it.from_name)} &lt;${esc(it.from_addr)}&gt;</div>${
    it.snippet ? `<p class="snip">${esc(it.snippet)}</p>` : ""
  }`;
}
function emailCard(it) {
  return `<div class="card em" data-id="${esc(it.id)}">${emailHead(it)}${
    it.answer != null ? picked(it) : `${saidLine(it)}<div class="why">${esc(it.why)}</div>${twinLine(it)}${picker(it)}`
  }</div>`;
}
function autoCard(it) {
  const open = eopen === it.id;
  return `<div class="card em auto" data-id="${esc(it.id)}"><div class="arow"><span class="sub">${esc(it.date)}</span><span class="asub">${esc(it.subject)}</span><span class="arr">&rarr;</span><b>${esc(it.job ? it.job.company + " " + jobLabel(it.job) : "?")}</b><span class="sub">(${esc(it.why)})</span>${
    it.answer == null ? `<button class="act" data-wrong="1">${open ? "Close" : "Wrong job?"}</button>` : ""
  }</div><div class="sub">${esc(it.what || "")}</div>${
    it.answer != null ? picked(it) : open ? `${emailHead(it)}<div class="why">Which job is it really about?</div>${picker(it)}` : ""
  }</div>`;
}
async function loadEmails() {
  msg("");
  data = null;
  $("#filters").innerHTML = "";
  $("#nudge").innerHTML = "";
  $("#nav").innerHTML = "";
  const d = await api("/api/emails");
  if (tab !== "emails") return;
  if (d.error) return msg(d.error);
  edata = d;
  pend(d);
  renderEmails();
}
function renderEmails() {
  const d = edata,
    st = d.stats;
  const how = [
    st.asked ? `For the ${st.asked} email(s) it asked about, the right job was one of its guesses ${st.among} time(s).` : "",
    st.matched ? `You've corrected ${st.auto_fixed} of the ${st.matched} it matched by itself.` : "",
  ].filter(Boolean).join(" ");
  const L = $("#list");
  L.innerHTML = `<h2 class="eh">Which job is this? <span class="sub">${d.ask.filter((x) => x.answer == null).length} waiting</span></h2>${
    d.ask.length
      ? d.ask.map(emailCard).join("")
      : `<p class="help">Nothing to answer. Emails Check Email can't place come here after each run (option 2 in Check Email).</p>`
  }<h2 class="eh">Matched automatically <span class="sub">last 30 days</span></h2>${
    how ? `<p class="sub" id="estats">${how}</p>` : ""
  }${d.auto.length ? d.auto.map(autoCard).join("") : `<p class="help">None yet.</p>`}`;
}
async function emailAnswer(id, job, extra) {
  const st = await api("/api/email-answer", { id, job, new: extra });
  if (st.error) return msg(st.error);
  pend(st);
  eopen = enew = null;
  await loadEmails();
  if (st.also) msg(`Also answered ${st.also} other waiting email(s) from the same recruiter or conversation. Undo there if one is about another job.`);
}
$("#list").addEventListener("click", (e) => {
  if (tab !== "emails") return;
  const card = e.target.closest(".em");
  if (!card) return;
  const id = card.dataset.id;
  if (e.target.dataset.pick) emailAnswer(id, e.target.dataset.pick);
  else if (e.target.dataset.undo) emailAnswer(id, null);
  else if (e.target.dataset.new) {
    enew = enew === id ? null : id;
    renderEmails();
  } else if (e.target.dataset.addnew) {
    const f = {};
    card.querySelectorAll("[data-n]").forEach((x) => (f[x.dataset.n] = x.value));
    emailAnswer(id, "new", f);
  } else if (e.target.dataset.wrong) {
    eopen = eopen === id ? null : id;
    renderEmails();
  }
});
$("#list").addEventListener("change", (e) => {
  if (tab === "emails" && e.target.matches("[data-sel]") && e.target.value)
    emailAnswer(e.target.closest(".em").dataset.id, e.target.value);
});
api("/api/status").then(pend);
