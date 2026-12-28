// Interface of Paper Nightmare. No framework and no build step.
// Every text that comes from a model or a paper is inserted as text, never as HTML.

const main = document.getElementById("main");
let setup = null;
let setupLoadedAt = 0;
let setupRequest = null;
let poll = null;
let routeRequest = 0;
let routeLoadingTimer = null;

// --- helpers ---

function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key in node && !["list", "form", "role"].includes(key)) node[key] = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

async function api(path, options) {
  let response;
  try { response = await fetch("/api" + path, options); }
  catch { throw new Error("The server does not answer. Is it still running?"); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "The request failed.");
  return data;
}
function loadSetup() {
  const setupCacheTtl = setup?.models.some((model) => model.provider === "ollama" && !model.usable) ? 2_000 : 15_000;
  if (setup && Date.now() - setupLoadedAt < setupCacheTtl) return Promise.resolve(setup);
  if (!setupRequest) {
    setupRequest = api("/setup").then((data) => {
      setup = data;
      setupLoadedAt = Date.now();
      return data;
    }).finally(() => { setupRequest = null; });
  }
  return setupRequest;
}
function invalidateSetup() { setupLoadedAt = 0; }
const post = (path, body) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });

let toastTimer;
function toast(text) {
  const box = document.getElementById("toast");
  box.textContent = text;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.textContent = ""; }, 7000);
}
const attempt = (work) => async (event) => { try { await work(event); } catch (error) { toast(error.message); } };

const percent = (x) => Math.round(x * 100) + "%";
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const when = (s) => new Date(s * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const modelLabel = (id) => setup.models.find((m) => m.id === id)?.label ?? id;
const list = (items) => items.length ? h("ul", {}, items.map((i) => h("li", {}, i))) : h("p", { className: "muted" }, "None.");
const link = (url, text) => /^https?:\/\//.test(url) ? h("a", { href: url, target: "_blank", rel: "noreferrer" }, text) : h("span", {}, text);
const STATUS = { queued: "Waiting", running: "Running", done: "Done", paused: "Paused", stopped: "Stopped", failed: "Failed" };
const CHECK = { true: "Confirmed", false: "Wrong", addressed: "Already in the paper", unsure: "Not certain" };
const checkLabel = (c) => CHECK[c] ?? "Not checked";

function verdictText(v) { return v.label + (v.lean ? `, leaning ${v.lean.toLowerCase()}` : ""); }

// --- new review ---

const COST = { subscription: "included in your subscription", paid: "paid", free: "free" };

function modelSelect(props, publicPaper) {
  const usable = setup.models.filter((m) => m.usable);
  return h("select", props, h("option", { value: "auto" }, "Automatic"),
    usable.map((m) => h("option", { value: m.id, disabled: m.trains && !publicPaper },
      m.label + (m.strong ? "" : ", weak") + (m.trains && !publicPaper ? " (public papers only)" : ""))));
}

async function viewNew() {
  setup = await loadSetup();
  if (!setup.models.some((m) => m.usable)) {
    return h("div", { className: "empty" }, h("h1", {}, "No models are ready"),
      h("p", { className: "muted" }, "Connect a provider, start a local model, or raise a monthly app limit."), h("a", { className: "button primary", href: "#/models" }, "Manage models"));
  }
  let file = null;
  const fileName = h("strong", {}, "Choose a file or drop it here");
  const input = h("input", { type: "file", accept: ".pdf,.tex,.zip,.md,.txt", onchange: () => take(input.files[0]) });
  const drop = h("label", { className: "drop" }, input, fileName, h("span", { className: "muted small" }, "PDF, LaTeX (.tex or .zip) or text, up to 50 MB"));
  function take(f) { if (f) { file = f; fileName.textContent = f.name; start.disabled = false; } }
  for (const type of ["dragenter", "dragover"]) drop.addEventListener(type, (e) => { e.preventDefault(); drop.classList.add("over"); });
  for (const type of ["dragleave", "drop"]) drop.addEventListener(type, (e) => { e.preventDefault(); drop.classList.remove("over"); });
  drop.addEventListener("drop", (e) => take(e.dataTransfer.files[0]));

  const venue = h("select", { onchange: showVenue }, setup.venues.map((v) => h("option", { value: v.id }, v.name)));
  const track = h("select"), type = h("select");
  const trackField = h("label", {}, "Track", track), typeField = h("label", {}, "Paper type", type);
  const reviewers = h("div");
  const check = (title, detail, props = {}) => {
    const box = h("input", { type: "checkbox", ...props });
    return [h("label", { className: "check" }, box, h("span", {}, title, h("span", { className: "muted small", style: "display:block;font-weight:400" }, detail))), box];
  };
  const format = h("select", {}, h("option", { value: "off" }, "Do not check"), h("option", { value: "warn" }, "Check and warn"), h("option", { value: "strict" }, "Check, and stop if there is a problem"));
  const formatRow = h("label", { style: "margin-bottom:1.25rem" }, "Format", format, h("span", { className: "muted small", style: "display:block;font-weight:400;margin-top:.3rem" }, "Page limit, anonymity and required sections. Reviewers never see the result."));
  const [finderRow, finder] = check("Look for missed problems", "An extra pass that searches for points no reviewer raised. Takes a few more minutes.");
  const [publicRow, isPublic] = check("This paper is already public", "Allows free models whose provider may keep or use what you send.", { onchange: showModels });
  const until = h("input", { type: "date" });
  const roles = Object.entries({ fact_checker: "Fact checker", aggregator: "Aggregator", meta_reviewer: "Meta-reviewer", problem_finder: "Problem finder" })
    .map(([id, label]) => ({ id, label, holder: h("label", {}, label) }));
  const start = h("button", { className: "primary", type: "submit", disabled: true }, "Start the review");
  let rows = [];

  function showVenue() {
    const v = setup.venues.find((x) => x.id === venue.value);
    const fill = (select, field, options) => {
      select.replaceChildren(...Object.entries(options).map(([id, o]) => h("option", { value: id }, o.name)));
      field.hidden = Object.keys(options).length < 2;
    };
    fill(track, trackField, v.tracks);
    fill(type, typeField, v.types);
    const old = rows;
    rows = Array.from({ length: v.reviewers }, (_, i) => old[i] ?? {
      model: null, choice: "auto",
      background: h("input", { type: "text", maxLength: 300, placeholder: "e.g. theoretical mathematics" }),
      experience: h("input", { type: "text", maxLength: 300, placeholder: "e.g. expert in convergence proofs" }),
      focus: h("input", { type: "text", maxLength: 300, placeholder: "e.g. assumptions and proofs" }) });
    showModels();
  }
  function showModels() {
    const allowed = (id) => id === "auto" || isPublic.checked || !setup.models.find((m) => m.id === id)?.trains;
    reviewers.replaceChildren(...rows.map((r, i) => {
      if (r.model) r.choice = r.model.value;
      r.model = modelSelect({ id: `model-${i}` }, isPublic.checked);
      r.model.value = allowed(r.choice) ? r.choice : "auto";
      r.details ??= h("details", {}, h("summary", { className: "quiet" }, "Background and experience"),
        h("div", { className: "fields" }, h("label", {}, "Background", r.background), h("label", {}, "Experience", r.experience), h("label", {}, "Looks hardest at", r.focus)));
      return h("div", { className: "reviewer" }, h("div", { className: "pick" }, h("label", { htmlFor: `model-${i}` }, `Reviewer ${i + 1}`), r.model), r.details);
    }));
    for (const role of roles) {
      const old = role.select?.value ?? "auto";
      role.select = modelSelect({}, isPublic.checked);
      role.select.value = allowed(old) ? old : "auto";
      role.holder.replaceChildren(role.label, role.select);
    }
  }
  showVenue();

  const submit = attempt(async (event) => {
    event.preventDefault();
    start.disabled = true;
    const body = new FormData();
    body.append("file", file);
    body.append("options", JSON.stringify({
      venue: venue.value, track: track.value, paper_type: type.value || null,
      reviewers: rows.map((r) => ({ model: r.model.value, background: r.background.value, experience: r.experience.value, focus: r.focus.value })),
      roles: Object.fromEntries(roles.map((r) => [r.id, r.select.value])),
      prechecks: format.value, finder: finder.checked, public: isPublic.checked, until: until.value || null }));
    try {
      const run = await api("/runs", { method: "POST", body });
      invalidateSetup();
      location.hash = `#/run/${run.id}`;
    }
    finally { start.disabled = false; }
  });

  return [h("h1", {}, "New review"), h("form", { onsubmit: submit },
    h("h2", {}, "Paper"), drop,
    h("h2", {}, "Venue"), h("div", { className: "fields" }, h("label", {}, "Venue", venue), trackField, typeField),
    h("h2", {}, "Reviewers"),
    h("p", { className: "muted small" }, "Leave a field empty and it is chosen to suit your paper. Different models give more varied reviews."), reviewers,
    h("h2", {}, "Options"), formatRow, finderRow, publicRow,
    h("details", {}, h("summary", { className: "quiet" }, "Advanced"),
      h("div", { className: "fields" }, roles.map((r) => r.holder), h("label", {}, "Ignore related work after", until))),
    h("div", { className: "actions" }, start))];
}

// --- one review ---

const STEPS = [["read", "Read the paper"], ["prechecks", "Check the format"], ["facts", "List the claims, choose the reviewers"],
  ["related", "Search related work"], ["review", "Write the reviews"], ["finder", "Look for missed problems"], ["check", "Check every criticism"],
  ["aggregate", "Merge the criticisms"], ["meta", "Write the meta-review"], ["verdict", "Work out the verdict"]];

function progress(run) {
  const steps = run.steps.filter((s) => run.rebutting ? /^(rebuttal|meta-after)/.test(s.key) : !/^(rebuttal|meta-after)/.test(s.key));
  const rank = (key) => STEPS.findIndex(([k]) => key.startsWith(k));
  const seen = new Set(steps.map((s) => rank(s.key)));
  const waiting = run.rebutting ? [] : STEPS.filter(([k], i) => !seen.has(i) && ![false, "off"].includes(run.options[k]))
    .map(([k, label]) => ({ key: k, label, status: "waiting" }));
  const all = [...steps, ...waiting].sort((a, b) => rank(a.key) - rank(b.key) || a.key.localeCompare(b.key));
  return h("ol", { className: "steps", "aria-label": "Progress" }, all.map((s) => h("li", { className: s.status },
    h("span", { className: "mark", "aria-hidden": "true" }),
    h("span", {}, s.label, s.detail && s.status === "done" ? h("span", { className: "muted" }, ` · ${s.detail}`) : null,
      h("span", { className: "skip" }, ` (${s.status})`)),
    h("span", { className: "muted" }, s.finished ? duration(s.finished - s.started) : s.status === "running" ? "in progress" : ""))));
}
const duration = (s) => s < 60 ? `${Math.max(1, Math.round(s))} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`;

async function viewRun(id, tab = "summary") {
  setup = await loadSetup();
  const holder = h("div");
  let shape = "";
  const current = { tab, order: "severity", drafts: {} };

  async function refresh() {
    const run = await api(`/runs/${id}`);
    const busy = ["queued", "running"].includes(run.status);
    if (!busy) invalidateSetup();
    run.rebutting = busy && !!run.verdict;
    const next = [run.status, run.error, run.reviews?.length, !!run.related, !!run.aggregated, !!run.verdict, JSON.stringify(run.rebuttal ?? 0).length].join();
    if (next !== shape) { shape = next; draw(run, busy); }
    else if (busy) holder.querySelector(".steps")?.replaceWith(progress(run));
    if (busy && location.hash.startsWith(`#/run/${id}`)) poll = setTimeout(() => refresh().catch((e) => toast(e.message)), 2000);
  }

  function draw(run, busy) {
    const venue = setup.venues.find((v) => v.id === run.venue);
    const again = () => { shape = ""; clearTimeout(poll); return refresh(); };
    const actions = h("div", { className: "row" },
      run.verdict && h("a", { className: "button", href: `/api/runs/${id}/report.md` }, "Download report"),
      busy && h("button", { onclick: attempt(async (e) => { e.target.disabled = true; e.target.textContent = "Stopping"; await post(`/runs/${id}/stop`); }) }, "Stop"),
      ["stopped", "paused", "failed"].includes(run.status) && h("button", { className: "primary", onclick: attempt(async () => { await post(`/runs/${id}/continue`); await again(); }) }, "Continue"),
      !busy && h("button", { onclick: () => confirmDelete(run) }, "Delete"));
    const type = venue?.types[run.paper_type]?.name;
    const parts = [h("h1", {}, run.title), h("p", { className: "muted", style: "margin:.4rem 0 1rem" },
      [run.venue_name, venue && Object.keys(venue.tracks).length > 1 && venue.tracks[run.track].name, type && `${type} paper`, when(run.created)].filter(Boolean).join(" · ")), actions];
    if (run.error) parts.push(h("div", { className: `note ${run.status === "failed" ? "bad" : "warn"}`, role: "status" }, h("p", {}, run.error)));
    if (busy || run.status !== "done") parts.push(progress(run));
    if (run.suspicious?.length || run.hidden?.length) parts.push(h("div", { className: "note bad" }, h("p", {}, "Hidden text or instructions to AI reviewers were found in this paper. Remove them: venues reject papers for this."),
      h("ul", {}, [...run.hidden, ...run.suspicious].map((t) => h("li", {}, t)))));

    const tabs = [["summary", "Summary", run.verdict && summary], ["points", "What to fix", run.aggregated && points], ["reviews", "Reviews", run.reviews && reviews],
      ["related", "Related work", run.related && relatedWork], ["rebuttal", "Rebuttal", run.verdict && venue?.rebuttal && rebuttal], ["details", "Details", run.reviews && details]].filter((t) => t[2]);
    if (tabs.length) {
      if (!tabs.some((t) => t[0] === current.tab)) current.tab = tabs[0][0];
      const panel = h("div", { role: "tabpanel", id: "panel", tabIndex: -1 });
      const buttons = tabs.map(([key, label]) => h("button", { role: "tab", id: `tab-${key}`, "aria-controls": "panel", onclick: () => show(key) }, label));
      const show = (key) => {
        current.tab = key;
        history.replaceState(null, "", `#/run/${id}/${key}`);
        buttons.forEach((b, i) => { const on = tabs[i][0] === key; b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1; });
        panel.setAttribute("aria-labelledby", `tab-${key}`);
        panel.replaceChildren(...[tabs.find((t) => t[0] === key)[2](run, venue, current, again, () => show(key))].flat(Infinity).filter(Boolean));
      };
      parts.push(h("div", { className: "tabs", role: "tablist", "aria-label": "Sections of the review", onkeydown: (e) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (!step) return;
        const i = (tabs.findIndex((t) => t[0] === current.tab) + step + tabs.length) % tabs.length;
        show(tabs[i][0]); buttons[i].focus();
      } }, buttons), panel);
      show(current.tab);
    }
    holder.replaceChildren(...parts.filter(Boolean));
  }
  await refresh();
  return holder;
}

function confirmDelete(run) {
  const dialog = h("dialog", {}, h("h3", {}, "Delete this review?"), h("p", { className: "muted", style: "margin-top:.5rem" }, "The stored copy of the paper and all its reviews are removed. This cannot be undone."),
    h("div", { className: "row" }, h("button", { onclick: () => dialog.close() }, "Cancel"),
      h("button", { className: "primary", onclick: attempt(async () => { await api(`/runs/${run.id}`, { method: "DELETE" }); dialog.close(); location.hash = "#/"; }) }, "Delete")));
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}

function verdictBox(v, title) {
  return h("div", { className: "verdict" }, h("div", { className: "label" }, title), h("div", { className: "value" }, verdictText(v)),
    v.chance !== null && [h("div", { className: "range", role: "img", "aria-label": `Chance of acceptance between ${percent(v.low)} and ${percent(v.high)}` },
      h("i", { style: `left:${v.low * 100}%;right:${100 - v.high * 100}%` }), h("b", { style: `left:${v.chance * 100}%` })),
      h("div", { className: "scale small muted" }, h("span", {}, "0%"), h("span", {}, `Chance of acceptance: ${percent(v.low)} to ${percent(v.high)}`), h("span", {}, "100%"))],
    h("p", { className: "small" }, v.why),
    h("p", { className: "small muted" }, `${v.confidence === "low" ? "Low" : "Medium"} confidence. Not tuned on past decisions yet, so treat it as a rough guide.`));
}

function metaReview(meta) {
  return [h("p", {}, meta.summary), h("h3", {}, "Strengths"), list(meta.strengths), h("h3", {}, "Weaknesses that weigh most"), list(meta.decisive_weaknesses),
    meta.disagreements.trim() && [h("h3", {}, "Where reviewers disagree"), h("p", {}, meta.disagreements)],
    h("h3", {}, "What would change the picture"), h("p", {}, meta.what_would_change)];
}

function scoreTable(run, venue, reviews) {
  return h("div", { className: "scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Score"), reviews.map((r) => h("th", { scope: "col" }, r.name)))),
    h("tbody", {}, Object.entries(venue.scores).map(([key, s]) => h("tr", {}, h("th", { scope: "row" }, s.label, s.max ? h("span", { className: "muted" }, ` (${s.min} to ${s.max})`) : null),
      reviews.map((r) => h("td", {}, String(r.scores[key]) + (s.levels?.[r.scores[key]] ? `, ${s.levels[r.scores[key]]}` : "")))) ),
      h("tr", {}, h("th", { scope: "row" }, "Better than"), reviews.map((r) => h("td", {}, `${r.percentile}% of submissions`))))));
}

function summary(run, venue) {
  return [verdictBox(run.verdict, "Simulated verdict"),
    run.warnings.length > 0 && h("div", { className: "note warn" }, run.warnings.map((w) => h("p", {}, w))),
    h("h2", {}, "Scores"), scoreTable(run, venue, run.reviews),
    h("h2", {}, "Meta-review"), metaReview(run.meta),
    h("h2", {}, "Format"), run.prechecks
      ? h("ul", {}, run.prechecks.map((c) => h("li", {}, h("strong", { className: c.status === "ok" ? "good" : c.status === "warn" ? "warn" : "muted" }, `${c.name}: ${{ ok: "fine", warn: "check this", unknown: "unknown" }[c.status]}. `), c.detail)))
      : h("p", { className: "muted" }, "Format not checked.")];
}

const FIXES = [["text", "Fix the text"], ["new_work", "Needs new work"], ["accept", "Cannot be fixed: state it as a limit"], ["clearer", "Already in the paper: make it easier to find"], ["ignore", "Wrong: ignore, or be ready to answer"]];

function points(run, venue, current, again, redraw) {
  const all = Object.fromEntries([...run.reviews.flatMap((r) => r.findings), ...(run.extra ?? [])].map((f) => [f.id, f]));
  const pick = (key, label) => h("button", { type: "button", "aria-pressed": String(current.order === key), onclick: () => { current.order = key; redraw(); } }, label);
  const head = h("div", { className: "row between" }, h("p", { className: "muted", style: "margin:0" }, `${plural(run.reviews.flatMap((r) => r.findings).length, "point")} from the reviewers, merged into ${run.aggregated.length}.`),
    h("div", { className: "segmented", role: "group", "aria-label": "Order" }, pick("severity", "By severity"), pick("action", "By what to do")));
  if (current.order === "action") {
    return [head, FIXES.filter(([k]) => run.fixes[k].length).map(([k, title]) => [h("h2", {}, title), run.fixes[k].map((i) => h("div", { className: "point" },
      h("h3", {}, i.title), h("p", {}, i.action), h("p", { className: "meta small muted" }, h("span", { className: `tag ${i.severity}` }, i.severity), ` · ${checkLabel(i.check)} · ${i.source}`)))])];
  }
  return [head, run.aggregated.map((g) => h("div", { className: "point" + (["false", "addressed"].includes(g.check) ? " dismissed" : "") },
    h("h3", {}, g.title), h("p", {}, g.problem), h("p", {}, h("strong", {}, "Fix: "), g.action),
    g.disagreement && h("p", { className: "muted" }, `Reviewers disagree: ${g.disagreement}`),
    h("p", { className: "meta small muted" }, h("span", { className: `tag ${g.severity}` }, g.severity), ` · ${checkLabel(g.check)} · ${plural(g.reviewers.length, "reviewer")}`),
    h("details", { className: "small" }, h("summary", { className: "quiet" }, "Original comments"), g.members.map((m) => finding(all[m]))))),
    run.extra?.length > 0 && [h("h2", {}, "Points no reviewer raised"), h("p", { className: "muted small" }, "Found by the extra pass. They do not count in the verdict."), run.extra.map(finding)]];
}

function finding(f) {
  return h("div", { className: "point" }, h("p", { style: "margin:0" }, h("strong", {}, f.id), " ", f.claim),
    f.quote && h("blockquote", {}, `“${f.quote}”`, !f.quote_found && h("span", { className: "warn" }, " This quote was not found in the text of the paper.")),
    h("p", { className: "meta small muted" }, h("span", { className: `tag ${f.severity}` }, f.severity), ` · ${f.location}`),
    h("p", { className: "small" }, h("strong", { className: f.check === "true" ? "" : "muted" }, `Fact check: ${checkLabel(f.check).toLowerCase()}. `), f.check_reason,
      f.check_evidence && f.evidence_found && h("span", { className: "muted" }, ` “${f.check_evidence}”`)));
}

function reviews(run, venue) {
  return run.reviews.map((r) => h("article", { className: "review" }, h("h2", {}, r.name),
    h("p", { className: "muted small" }, `${r.profile.background}; ${r.profile.experience}. Model: ${modelLabel(r.model)}.`),
    h("p", {}, Object.entries(venue.scores).map(([k, s]) => `${s.label}: ${r.scores[k]}`).join(" · "), ` · Better than ${r.percentile}% of submissions`),
    h("h3", {}, venue.text_fields.paper_summary), h("p", {}, r.paper_summary),
    h("h3", {}, venue.text_fields.critical_strengths), list(r.critical_strengths),
    h("h3", {}, venue.text_fields.critical_weaknesses), r.findings.length ? r.findings.map(finding) : h("p", { className: "muted" }, "None."),
    h("h3", { style: "margin-top:1rem" }, venue.text_fields.questions_for_authors), list(r.questions_for_authors),
    h("h3", {}, "Reasons for the scores"), h("p", {}, r.rationale)));
}

function relatedWork(run) {
  const r = run.related;
  return [h("p", {}, r.assessment || "No close work was found."),
    h("p", { className: "muted small" }, `Based on the abstracts of ${plural(r.searched, "paper")} found with keyword searches up to ${run.options.until}. Check these papers yourself before you rely on this.`),
    r.closest.map((p) => h("div", { className: "point" }, h("h3", {}, link(p.url, p.title), h("span", { className: "muted" }, ` (${p.date.slice(0, 4)})`)),
      h("p", {}, h("strong", {}, "Shares: "), p.shares), h("p", {}, h("strong", {}, "Differs: "), p.differs), h("p", { className: "meta small muted" }, `${p.overlap} overlap`))),
    h("h2", {}, "Claims of the paper"), list(run.facts.claims.map((c) => `${c.text} (${c.location})`)),
    h("h2", {}, "Searches"), list(run.facts.queries)];
}

function rebuttal(run, venue, current, again) {
  const parts = [];
  if (run.rebuttal) {
    const b = run.rebuttal, move = (r) => r.changed ? "Scores changed" : "Scores unchanged";
    const old = (n) => run.reviews.find((r) => r.number === n);
    parts.push(h("div", { className: "fields" }, verdictBox(b.before, "Before"), verdictBox(b.after, "After")),
      b.replies.map((r) => [h("h2", {}, `Reviewer ${r.number}: ${move(r).toLowerCase()}`), h("p", {}, r.rationale),
        r.changed && h("p", {}, Object.entries(venue.scores).filter(([k]) => r.scores[k] !== old(r.number).scores[k]).map(([k, s]) => `${s.label}: ${old(r.number).scores[k]} → ${r.scores[k]}`).concat(`Better than: ${old(r.number).percentile}% → ${r.percentile}%`).join(" · ")),
        r.new_evidence.trim() && h("p", {}, h("strong", {}, "New evidence: "), r.new_evidence),
        h("ul", {}, r.responses.map((x) => h("li", {}, h("strong", {}, `${x.id}, ${x.status}. `), x.comment)))]),
      h("h2", {}, "Updated meta-review"), metaReview(b.meta), h("h2", {}, "Answer again"));
  }
  const busy = run.status !== "done";
  const boxes = run.reviews.map((r) => {
    const box = h("textarea", { maxLength: 50000, value: current.drafts[r.number] ?? run.rebuttal?.replies.find((x) => x.number === r.number)?.answer ?? "", disabled: busy, oninput: () => { current.drafts[r.number] = box.value; } });
    return [h("label", { style: "margin-top:1.25rem" }, `Your answer to ${r.name}`, box),
      h("details", { className: "small", style: "margin-top:.4rem" }, h("summary", { className: "quiet" }, `See ${plural(r.findings.length, "point")} from ${r.name}`), r.findings.map(finding))];
  });
  const send = h("button", { className: "primary", type: "submit", disabled: busy }, "Send the answers");
  parts.push(h("p", { className: "muted" }, "Write your own answers. A reviewer changes a score only for new evidence or a real correction. Leave a box empty to skip that reviewer."),
    h("form", { onsubmit: attempt(async (e) => {
      e.preventDefault();
      send.disabled = true;
      try { await post(`/runs/${run.id}/rebuttal`, { answers: Object.fromEntries(run.reviews.map((r, i) => [r.number, boxes[i][0].querySelector("textarea").value])) }); }
      finally { send.disabled = false; }
      await again();
    }) }, boxes, h("div", { className: "actions" }, send)));
  return parts;
}

function details(run) {
  const total = (key) => run.calls.reduce((sum, c) => sum + (c[key] || 0), 0);
  const billed = run.calls.some((c) => c.model.startsWith("claude-code:"));
  return [h("p", {}, `${plural(run.calls.length, "call")}, about $${total("cost").toFixed(2)} at API prices.`, billed && " Calls through your Claude subscription are not billed: they use your plan's limits."),
    h("div", { className: "scroll" }, h("table", {}, h("thead", {}, h("tr", {}, ["Step", "Model", "Read", "From cache", "Written", "Time"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", {}, run.calls.map((c) => h("tr", {}, h("th", { scope: "row" }, c.step), h("td", {}, modelLabel(c.model), !c.model.endsWith(c.served_by) && h("span", { className: "warn" }, ` (answered by ${c.served_by})`)),
        h("td", {}, c.tokens_in.toLocaleString()), h("td", {}, c.tokens_cached.toLocaleString()), h("td", {}, c.tokens_out.toLocaleString()), h("td", { className: "nowrap" }, duration(c.seconds))))))),
    h("h2", {}, "Steps"), progress({ ...run, rebutting: false }),
    h("p", { className: "muted small" }, `File: ${run.filename}. Run ${run.id}.`)];
}

// --- test set ---

function viewHome() {
  const steps = [
    ["Upload a document", "Choose a PDF, LaTeX source, or text draft."],
    ["Choose a venue", "Select the conference or journal for the review."],
    ["Set the models", "Pick models for reviewers and analysis roles."],
    ["Get the review", "Read the verdict, comments, and suggested fixes."],
  ];
  return h("div", { className: "home" },
    h("section", { className: "home-hero" },
      h("p", { className: "home-eyebrow" }, "Research feedback, step by step"),
      h("h1", { className: "home-title" }, "Paper Nightmare"),
      h("p", { className: "home-intro" }, "Preview how reviewers may assess your paper, then see where you can strengthen it.")),
    h("section", { className: "home-card", "aria-labelledby": "home-how-title" },
      h("div", { className: "home-card-heading" },
        h("p", { className: "home-card-eyebrow" }, "How it works"),
        h("h2", { id: "home-how-title" }, "From draft to feedback in four steps")),
      h("ol", { className: "home-steps" }, steps.map(([title, description], index) =>
        h("li", { className: "home-step" },
          h("span", { className: "home-step-number", "aria-hidden": "true" }, String(index + 1).padStart(2, "0")),
          h("h3", {}, title),
          h("p", {}, description))))),
    h("div", { className: "home-cta" },
      h("a", { className: "button primary", href: "#/new" }, "Start a new review")));
}

async function viewTestset() {
  const data = await api("/testset");
  return [h("h1", {}, "Reviews"),
    h("p", { className: "muted", style: "margin-top:.5rem" }, "A benchmark of papers with known decisions, reviewed blind by the simulated panel. Ratings go from 1 to 4."),
    data.done > 0 && h("aside", { className: "accuracy-note", "aria-label": "Accuracy validation update" },
      h("div", { className: "accuracy-note-heading" },
        h("span", { className: "accuracy-note-title" }, h("span", { className: "accuracy-status-dot", "aria-hidden": "true" }), "Accuracy validation in progress"),
        h("strong", { className: "accuracy-agreement" }, `Same decision for ${data.agree} of ${data.done} papers.`)),
      h("p", {}, "We’re expanding testing to about 150 papers and refining the scoring to improve accuracy.")),
    h("div", { className: "scroll review-table" }, h("table", {}, h("thead", {}, h("tr", {}, ["Paper", "Real decision", "Human ratings", "Simulated verdict", "Simulated ratings"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", {}, data.rows.map((r) => h("tr", {}, h("th", { scope: "row" }, r.run ? h("a", { href: `#/run/${r.run}` }, r.title) : r.title),
        h("td", { "data-label": "Real decision" }, r.decision),
        h("td", { className: "nowrap", "data-label": "Human ratings" }, r.ratings.join(", ")),
        h("td", { className: "verdict-cell", "data-label": "Simulated verdict" }, r.run ? `${verdictText(r)} (${percent(r.chance)})` : h("span", { className: "muted nowrap" }, "Not yet")),
        h("td", { className: "nowrap", "data-label": "Simulated ratings" }, r.run ? r.ai_ratings.join(", ") : ""))))))];
}

// --- models ---

async function viewModels() {
  setup = await loadSetup();
  const names = { five_hour: "5-hour window", seven_day: "7-day window" };
  const providerNames = { anthropic: "Anthropic", openai: "OpenAI", gemini: "Google Gemini", openrouter: "OpenRouter", ollama: "Ollama (local)" };
  let labelTouched = false;
  let catalogRequest = 0;
  let catalogItems = new Map();
  const provider = h("select", { onchange: () => { updateFields(); loadCatalog(); } }, Object.entries(providerNames).map(([id, name]) => h("option", { value: id }, name)));
  const modelChoice = h("select", { required: true, onchange: selectModel }, h("option", { value: "" }, "Choose a provider first"));
  const modelId = h("input", { type: "text", maxLength: 180, placeholder: "Provider's model ID", oninput: () => { if (!labelTouched) label.value = modelId.value; } });
  const label = h("input", { type: "text", required: true, maxLength: 100, placeholder: "A name shown in the review form", oninput: () => { labelTouched = true; } });
  const apiKey = h("input", { type: "password", autocomplete: "new-password", maxLength: 8192, placeholder: "API key" });
  const baseUrl = h("input", { type: "text", placeholder: "http://127.0.0.1:11434" });
  const inputPrice = h("input", { type: "number", min: 0, step: "any" });
  const outputPrice = h("input", { type: "number", min: 0, step: "any" });
  const monthlyLimit = h("input", { type: "number", min: .01, step: .01, placeholder: "e.g. 10.00" });
  const catalogHint = h("p", { className: "field-hint", role: "status" }, "Loading model list and current prices…");
  const modelIdHint = h("span", { className: "field-hint" });
  modelIdHint.hidden = true;
  const priceHint = h("p", { className: "field-hint" }, "Prices are USD per million tokens.");
  const keyField = h("label", {}, "API key", apiKey, h("span", { className: "field-hint" }, "Saved locally for this provider. Leave blank to keep the current key."));
  const urlField = h("label", {}, "Ollama URL", baseUrl, h("span", { className: "field-hint" }, "The address where Ollama is running."));
  const priceFields = h("div", { className: "model-price-fields" }, h("div", { className: "fields" }, h("label", {}, "Input price per million tokens (USD)", inputPrice),
    h("label", {}, "Output price per million tokens (USD)", outputPrice)), priceHint);
  const capField = h("label", {}, "Monthly app spend limit (USD)", monthlyLimit,
    h("span", { className: "field-hint" }, "Stops starting new calls after recorded usage reaches this amount."));
  const customModelField = h("label", {}, "Custom model ID", modelId);
  customModelField.hidden = true;
  const catalogField = h("label", {}, "Model", modelChoice, modelIdHint, catalogHint);
  const checkbox = (title, detail, checked = false) => {
    const input = h("input", { type: "checkbox", checked });
    return [h("label", { className: "check" }, input, h("span", {}, title,
      h("span", { className: "muted small", style: "display:block;font-weight:400" }, detail))), input];
  };
  const [pdfRow, pdf] = checkbox("This model can read PDF files", "Otherwise the paper text is sent without the PDF.");
  const [strongRow, strong] = checkbox("Use for automatic reviewer selection", "Only turn this on for a model you trust for full reviews.");
  const [trainsRow, trains] = checkbox("Provider may keep or use submitted papers", "Keep enabled unless the provider's terms say your papers are not used.", true);
  const addForm = h("form", { className: "model-form", onsubmit: attempt(async (event) => {
    event.preventDefault();
    const chosenId = modelChoice.value === "__other_model__" ? modelId.value.trim() : modelChoice.value;
    const body = { provider: provider.value, model_id: chosenId, label: label.value.trim(),
      input_price: Number(inputPrice.value || 0), output_price: Number(outputPrice.value || 0),
      monthly_limit: monthlyLimit.value ? Number(monthlyLimit.value) : null, api_key: apiKey.value,
      base_url: baseUrl.value.trim(), pdf: pdf.checked, strong: strong.checked, trains: trains.checked };
    await post("/models", body);
    invalidateSetup();
    await route();
    toast("Model saved. It is available in New review when the provider is ready.");
  }) }, h("div", { className: "fields" }, h("label", {}, "Provider", provider), catalogField, customModelField,
    h("label", {}, "Display name", label), keyField, urlField, priceFields, capField),
    h("div", { className: "model-flags" }, pdfRow, strongRow, trainsRow),
    h("div", { className: "actions" }, h("button", { className: "primary", type: "submit" }, "Save model")));

  function updateFields() {
    const local = provider.value === "ollama";
    const info = setup.providers.find((p) => p.id === provider.value);
    keyField.hidden = local;
    urlField.hidden = !local;
    priceFields.hidden = local;
    capField.hidden = local;
    apiKey.required = !local && !info?.ready;
    monthlyLimit.required = !local;
    modelId.placeholder = local ? "e.g. qwen3.5:4b" : provider.value === "openrouter" ? "e.g. openai/model-name" : "Provider's model ID";
  }

  function selectModel() {
    const other = modelChoice.value === "__other_model__";
    const item = catalogItems.get(modelChoice.value);
    modelIdHint.hidden = other || !item;
    customModelField.hidden = !other;
    modelId.required = other;
    inputPrice.required = other && provider.value !== "ollama";
    outputPrice.required = other && provider.value !== "ollama";
    inputPrice.readOnly = !other && !!item;
    outputPrice.readOnly = !other && !!item;
    if (other) {
      modelId.value = "";
      if (!labelTouched) label.value = "";
      inputPrice.value = "";
      outputPrice.value = "";
      pdf.checked = false;
      strong.checked = false;
      trains.checked = true;
      priceHint.textContent = "No catalog rate is available for this ID. Enter both prices, or enter 0 for a free model.";
      return;
    }
    if (!item) {
      if (!labelTouched) label.value = "";
      inputPrice.value = "";
      outputPrice.value = "";
      priceHint.textContent = "Prices are USD per million tokens.";
      return;
    }
    modelIdHint.textContent = `Model ID: ${item.model_id}`;
    if (!labelTouched) label.value = item.label;
    inputPrice.value = String(item.input_price);
    outputPrice.value = String(item.output_price);
    const configured = setup.models.find((model) => model.id === `${provider.value}:${item.model_id}`);
    pdf.checked = item.pdf ?? configured?.pdf ?? false;
    strong.checked = configured?.strong ?? false;
    trains.checked = configured?.trains ?? true;
    priceHint.replaceChildren(...(item.source === "Models.dev"
      ? ["Current rates from ", link("https://models.dev", "Models.dev"), "."]
      : ["Rates from this app's saved model settings."]));
  }

  async function loadCatalog() {
    const request = ++catalogRequest;
    const selectedProvider = provider.value;
    catalogItems = new Map();
    modelChoice.replaceChildren(h("option", { value: "" }, "Loading models…"), h("option", { value: "__other_model__" }, "Enter a model ID manually…"));
    modelChoice.value = "";
    modelChoice.disabled = true;
    modelIdHint.hidden = true;
    customModelField.hidden = true;
    modelId.required = false;
    if (!labelTouched) label.value = "";
    inputPrice.value = "";
    outputPrice.value = "";
    pdf.checked = false;
    strong.checked = false;
    trains.checked = true;
    priceHint.textContent = "Prices are USD per million tokens.";
    catalogHint.textContent = "Loading model list and current prices…";
    let source = "";
    try {
      const data = await api(`/model-catalog/${selectedProvider}`);
      if (request !== catalogRequest || selectedProvider !== provider.value) return;
      source = data.source;
      for (const item of data.models) catalogItems.set(item.model_id, item);
    } catch (error) {
      if (request !== catalogRequest || selectedProvider !== provider.value) return;
      source = "";
    }
    const configured = setup.models.filter((model) => model.provider === selectedProvider);
    for (const model of configured) {
      const modelName = model.id.slice(selectedProvider.length + 1);
      if (!catalogItems.has(modelName)) catalogItems.set(modelName, {
        model_id: modelName, label: model.label, input_price: model.price[0], output_price: model.price[1],
        pdf: model.pdf, source: "saved settings",
      });
    }
    const items = [...catalogItems.values()].sort((a, b) => a.label.localeCompare(b.label));
    modelChoice.replaceChildren(h("option", { value: "" }, "Choose a model…"),
      ...items.map((item) => h("option", { value: item.model_id }, `${item.label} · ${item.model_id}`)),
      h("option", { value: "__other_model__" }, "Enter a model ID manually…"));
    modelChoice.disabled = false;
    catalogHint.replaceChildren(...(source === "Models.dev"
      ? ["Model list and rates from ", link("https://models.dev", "Models.dev"), ". Prices are USD per million tokens."]
      : selectedProvider === "ollama" ? ["Installed models from Ollama. Local models have no token price."]
        : source ? ["Model list from ", source, "."]
          : ["Live catalog unavailable. Showing saved models; use the manual option for others."]));
  }
  updateFields();
  loadCatalog();

  const modelCard = (m) => {
    const price = m.cost === "paid" ? `$${m.price[0]} input · $${m.price[1]} output per million tokens` : COST[m.cost];
    const usage = m.monthly_limit === null
      ? h("p", { className: "model-usage muted small" }, m.cost === "subscription"
        ? "Included in your subscription · provider limits apply"
        : m.cost === "paid" ? `$${m.spent.toFixed(2)} estimated API cost recorded this month · No app cap` : "Free · No app cap")
      : h("div", { className: "model-budget" },
        h("p", { className: "model-usage small" }, `$${m.spent.toFixed(2)} recorded · $${m.remaining.toFixed(2)} remaining of $${m.monthly_limit.toFixed(2)} this month`),
        h("div", { className: "meter", role: "img", "aria-label": `${percent(m.monthly_limit ? Math.min(1, m.spent / m.monthly_limit) : 0)} of monthly app spend limit used` },
          h("i", { style: `width:${m.monthly_limit ? Math.min(100, m.spent / m.monthly_limit * 100) : 0}%` })));
    return h("article", { className: "model-card" },
      h("div", { className: "row between model-card-head" }, h("h3", {}, m.label),
        h("span", { className: `model-state ${m.usable ? "ready" : "muted"}` }, m.usable ? "Ready" : "Unavailable")),
      h("p", { className: "model-meta small muted" }, `${m.id} · ${price}`),
      usage,
      h("p", { className: "model-meta small muted" }, [m.trains && "Provider may keep or use papers", !m.pdf && "Text only", !m.strong && "Not used automatically"].filter(Boolean).join(" · ") || "Private by provider terms · PDF supported"));
  };
  return [h("h1", {}, "Models"), h("p", { className: "muted", style: "margin-top:.5rem" }, "Manage the models used by reviewers and track their monthly spend."),
    h("details", { className: "model-add" }, h("summary", { className: "model-add-summary" }, "Add a model"),
      h("p", { className: "muted small" }, "Provider keys and model settings stay in this computer's data folder. Add a key for cloud providers or an Ollama URL for local models."),
      addForm),
    h("p", { className: "note warn model-budget-note" }, "Monthly app limits stop new calls after recorded usage reaches the limit. A request that starts below the limit can finish above it, and provider billing can differ from the estimate."),
    setup.providers.map((p) => h("section", { className: "model-provider" },
      h("div", { className: "row between provider-heading" }, h("h2", {}, p.label),
        h("span", { className: `model-state ${p.ready ? "ready" : "muted"}` }, p.ready ? "Connected" : "Not set up")),
      p.id === "claude-code" && p.ready && setup.usage.map((u) => h("p", { className: "small muted" },
        `${names[u.window] ?? u.window}: ${percent(u.used)} used. Reviews pause at ${percent(setup.usage_limit)}.`)),
      p.id === "claude-code" && !p.ready && h("p", { className: "small muted" }, p.setup.replaceAll("`", "")),
      !p.ready && p.env && h("p", { className: "small muted" }, ["Add a key from ", link(p.setup, p.setup.replace("https://", "")), ` or enter it in Add a model.`]),
      !p.env && !p.ready && p.id === "ollama" && h("p", { className: "small muted" }, "Start Ollama and pull a model, then add its model ID and local URL."),
      h("div", { className: "model-grid" }, setup.models.filter((m) => m.provider === p.id).map(modelCard))))];
}

// --- router ---

function routeLoading(title) {
  return h("div", { className: "route-loading" },
    h("h1", {}, title),
    h("p", { className: "route-loading-status", role: "status" },
      h("span", { className: "route-spinner", "aria-hidden": "true" }), `Loading ${title.toLowerCase()}…`));
}

async function route() {
  const request = ++routeRequest;
  clearTimeout(poll);
  const [, page = "", id, tab] = location.hash.split("/");
  const views = { "": viewHome, home: viewHome, reviews: viewTestset, new: viewNew, run: () => viewRun(id, tab), testset: viewTestset, models: viewModels };
  const title = page === "models" ? "Models" : page === "new" ? "New review"
    : page === "run" ? "Review" : page === "reviews" || page === "testset" ? "Reviews" : "Paper Nightmare";
  const activePage = ["run", "reviews", "testset"].includes(page) ? "reviews" : page;
  document.querySelectorAll("nav a").forEach((a) => {
    const on = !!activePage && a.hash === `#/${activePage}`;
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  const here = location.hash;
  main.setAttribute("aria-busy", "true");
  clearTimeout(routeLoadingTimer);
  routeLoadingTimer = setTimeout(() => {
    if (request === routeRequest) main.replaceChildren(routeLoading(title));
  }, 120);
  document.title = `${title} · Paper Nightmare`;
  let content;
  try { content = await (views[page] ?? viewTestset)(); }
  catch (error) { content = h("div", { className: "note bad" }, h("p", {}, error.message)); }
  if (request !== routeRequest || location.hash !== here) return;
  clearTimeout(routeLoadingTimer);
  main.removeAttribute("aria-busy");
  main.replaceChildren(...[content].flat(Infinity).filter(Boolean));
  const heading = main.querySelector("h1")?.textContent ?? "Review";
  document.title = heading === "Paper Nightmare" ? heading : `${heading} · Paper Nightmare`;
}
window.addEventListener("hashchange", () => {
  main.focus({ preventScroll: true });
  scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  route();
});
document.querySelectorAll('a[href="#/models"], a[href="#/new"]').forEach((anchor) => {
  const warmSetup = () => { loadSetup().catch(() => {}); };
  anchor.addEventListener("pointerenter", warmSetup);
  anchor.addEventListener("focus", warmSetup);
});
route();
loadSetup().catch(() => {});
