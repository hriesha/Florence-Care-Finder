// Shared by the thread and the two linked pages.
const API = `http://${location.hostname || "localhost"}:8000`;

async function api(path, options) {
  const res = await fetch(API + path, options);
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}

function post(path, body) {
  return api(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
}

// Dana is the only family in the demo.
async function dana() {
  const families = await api("/families");
  return families.find((f) => f.parent_name === "Dana") || families[0];
}

// Buttons on the linked pages act by texting as Dana, so there is one path into Florence.
async function textAsDana(body) {
  const family = await dana();
  await post("/messages", { family_id: family.id, body });
  location.href = "index.html";
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== false && value != null) node.setAttribute(key, value);
  }
  for (const child of children.flat()) {
    if (child != null) node.append(child.nodeType ? child : document.createTextNode(child));
  }
  return node;
}

function when(iso, withTime = true) {
  const options = { month: "short", day: "numeric" };
  if (withTime) Object.assign(options, { hour: "numeric", minute: "2-digit" });
  return new Date(iso).toLocaleString([], options);
}

function requestId() {
  return new URLSearchParams(location.search).get("r");
}

// Replace a node's contents. Accepts nested arrays and skips nulls.
function fill(node, ...children) {
  node.replaceChildren(...children.flat(Infinity).filter((child) => child != null && child !== false));
}
