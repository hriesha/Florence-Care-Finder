// Checklist page: what to line up, then what Florence found and what Dana told her, each with its source.
const STATUS = { todo: "To do", started: "In progress", done: "Done" };

function todoCard(item) {
  let action = null;
  if (item.status === "todo" && item.say) {
    action = el("button", { class: "primary", onclick: () => textAsDana(item.say) }, "Start on this");
  } else if (item.request_id && item.status !== "todo") {
    action = el("a", { class: "chip", href: `shortlist.html?r=${item.request_id}` }, "See the options ›");
  }
  return el("article", { class: `card todo ${item.status}` },
    el("h3", {}, el("span", { class: "tag" }, STATUS[item.status]), item.title),
    el("p", { class: "lede" }, item.why),
    el("p", { class: "basis" }, `Why it's here: ${item.basis}.`),
    action);
}

(async () => {
  const page = document.getElementById("page");
  try {
    const family = new URLSearchParams(location.search).get("f") || (await dana()).id;
    const list = await api(`/families/${family}/checklist`);
    fill(page,
      el("h2", {}, list.title),
      el("p", { class: "lede" }, "A starting point, not a to-do you owe anyone. Do them in any order, or skip what doesn't apply."),
      list.todo.map(todoCard),
      el("details", { open: "" }, el("summary", {}, "What I found"),
        el("ul", { class: "log" }, list.found.map((f) => el("li", {}, f.text, " ", el("span", { class: "tag" }, f.source))))),
      el("details", {}, el("summary", {}, "What you told me"),
        el("ul", { class: "log" }, list.told.map((t) => el("li", {},
          el("time", {}, t.label), t.value, t.quote ? el("span", { class: "quote" }, ` “${t.quote}”`) : null)))),
      el("details", {}, el("summary", {}, "What I don't know yet"),
        el("ul", { class: "log" }, list.missing.map((m) => el("li", {}, m)))));
  } catch (error) {
    fill(page, el("p", { class: "empty" }, "No checklist yet. Text “checklist” and I'll put one together."));
  }
})();
