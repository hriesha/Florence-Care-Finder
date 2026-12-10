// Shortlist page: each option in a breath, with the full scoring behind a dropdown.
const LABELS = {
  condition: "Treats the condition", insurance: "Takes your insurance",
  accepting_new: "Taking new patients", wait: "How soon they can see you",
  distance: "How close they are", parent_notes: "What other parents say",
};
const STATUS_TAGS = { stale: "old info", unknown: "not known" };
const CAN_PICK = ["shortlisted", "drafted"];

function card(row, canPick) {
  const counted = row.breakdown.filter((p) => p.max > 0);
  const known = counted.filter((p) => p.status === "known");
  const good = known.filter((p) => p.points >= p.max * 0.8).sort((a, b) => b.max - a.max);
  const bad = known.filter((p) => p.points === 0);
  const unconfirmed = row.unknowns.unconfirmed || [];
  const unsure = (row.unknowns.unknowns || []).map((u) => u.text).filter((t) => !unconfirmed.includes(t));

  const why = el("ul", { class: "why" },
    unconfirmed.map((t) => el("li", { class: "unsure" }, `Can't confirm a must: ${t}`)),
    good.map((p) => el("li", { class: "good" }, p.reason)),
    bad.map((p) => el("li", { class: "bad" }, p.reason)),
    unsure.map((t) => el("li", { class: "unsure" }, t)));

  const rows = el("div", { class: "rows" }, row.breakdown.map((p) => el("div", { class: "row" },
    el("div", { class: "top" }, el("span", {}, LABELS[p.criterion] || p.criterion),
      el("span", {}, p.max > 0 ? `${p.points} of ${p.max}` : "not counted")),
    el("div", { class: "meter", role: "presentation" },
      el("b", { style: `width:${p.max > 0 ? Math.round((p.points / p.max) * 100) : 0}%` })),
    el("div", { class: "reason" }, p.reason,
      STATUS_TAGS[p.status] ? el("span", { class: "tag" }, STATUS_TAGS[p.status]) : null))));

  return el("article", { class: "card" },
    el("h3", {}, el("span", { class: "rank" }, `${row.rank}.`), row.name),
    why,
    canPick ? el("button", { class: "primary", onclick: () => textAsDana(`let's go with option ${row.rank}, ${row.name}`) },
      "Choose this one") : null,
    el("details", {}, el("summary", {}, `How I ranked this (${Math.round(row.score)} of 100)`), rows));
}

(async () => {
  const page = document.getElementById("page");
  try {
    const data = await api(`/care-requests/${requestId()}`);
    const prefs = data.request.preferences || {};
    const yourWay = (prefs.must || []).length || prefs.max_wait_days != null || (prefs.more || []).length
      || (prefs.less || []).length || (prefs.ignore || []).length;
    fill(page, 
      el("h2", {}, data.request.specialty ? data.request.specialty.replace(/^./, (c) => c.toUpperCase()) : "Options"),
      el("p", { class: "lede" }, yourWay
        ? "Ranked the way you asked. Open “How I ranked this” on any option to see the scoring."
        : "Best match first. Open “How I ranked this” on any option to see the scoring. "
          + "Text me if something matters more to you and I'll re-rank."),
      data.shortlist.length
        ? data.shortlist.map((row) => card(row, CAN_PICK.includes(data.request.state)))
        : el("p", { class: "empty" }, "No options yet."));
  } catch (error) {
    fill(page, el("p", { class: "empty" }, "Couldn't load these options."));
  }
})();
