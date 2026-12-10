// Draft page: exactly what will be sent, whether it has gone, and what has happened so far.
const MADE_BY = { template: "", dana: " · includes your note", florence: " · reworded by Florence" };

(async () => {
  const page = document.getElementById("page");
  try {
    const { request, provider, draft, followups, events } = await api(`/care-requests/${requestId()}`);
    if (!draft) {
      fill(page, el("p", { class: "empty" }, "No message has been written yet. Pick an option first."));
      return;
    }
    const sent = Boolean(draft.sent_at);
    const pending = followups.find((f) => f.status === "pending");
    const addForm = el("form", {
      onsubmit: (event) => {
        event.preventDefault();
        const text = event.target.elements.note.value.trim();
        if (text) textAsDana(`add that ${text}`);
      },
    },
      el("label", { for: "note", hidden: "" }, "Something to add"),
      el("input", { id: "note", name: "note", placeholder: "Add something in your words", maxlength: "500" }),
      el("button", { class: "secondary", type: "submit" }, "Add"));

    fill(page, 
      el("span", { class: `status ${sent ? "sent" : "waiting"}` },
        sent ? `Sent ${when(draft.sent_at)}` : "Not sent. Waiting for your yes."),
      el("article", { class: "card mail" },
        el("dl", {},
          el("dt", {}, "To"), el("dd", {}, provider ? `${provider.name} <${draft.to_address}>` : draft.to_address),
          el("dt", {}, "Subject"), el("dd", {}, draft.subject),
          el("dt", {}, "Version"), el("dd", {}, `${draft.version}${MADE_BY[draft.made_by] || ""}`
            + (draft.kind === "follow_up" ? " · follow-up" : ""))),
        el("pre", {}, draft.body)),
      sent ? null : el("div", { class: "actions" },
        el("button", { class: "primary", onclick: () => textAsDana("yes, send it") }, "Send it"),
        el("button", { class: "secondary", onclick: () => textAsDana("change it") }, "Change it"),
        addForm),
      sent && pending ? el("p", { class: "lede" },
        `If they haven't answered by ${when(pending.due_at)}, I'll check in with you once.`) : null,
      el("p", { class: "lede" }, "Built only from what you've told me. Nothing is sent to the office without your yes."),
      el("details", {}, el("summary", {}, "What's happened so far"),
        el("ul", { class: "log" }, events.map((e) => el("li", {}, el("time", {}, when(e.created_at)), e.reason)))));
  } catch (error) {
    fill(page, el("p", { class: "empty" }, "Couldn't load this message."));
  }
})();
