"use strict";
/* Aura in the browser — same aura-a2a/0.1 protocol as aura_web/protocol.py.
   Same-origin tabs discover each other over BroadcastChannel and exchange
   task.request / task.response. Cross-origin peers are discovered by
   fetching their agent-card.json and POSTing to their /a2a endpoint.
   Sensitive capabilities (memory.write) always need human approval. */

const PROTOCOL = "aura-a2a/0.1";
const SENSITIVE = new Set(["memory.write", "message.send", "payment.request",
                           "browser.navigate", "file.delete"]);
const CAPABILITIES = ["agent.ping", "text.analyze", "memory.recall", "memory.write"];
const me = "aura-" + Math.random().toString(36).slice(2, 6);
const peers = new Map();      // id -> card
const pending = new Map();    // message id -> resolve
const $ = (id) => document.getElementById(id);

const I18N = {
  en: { honest: "Real local tools, no live model claimed. Sensitive actions need your approval first.",
        peers: "Peer agents in this browser", peersHint: "Open this page in a second tab — the two Auras discover each other and can exchange tasks.",
        noPeers: "No peers yet.", discover: "Discover by agent card", fetch: "Fetch card",
        sendTask: "Send a task", target: "Target agent", capability: "Capability",
        text: "Text / note / query", send: "Send task.request", log: "Protocol log", cardHere: "My agent card:" },
  pl: { honest: "Prawdziwe lokalne narzędzia, bez udawania żywego modelu. Wrażliwe akcje wymagają najpierw Twojej zgody.",
        peers: "Agenci-peerzy w tej przeglądarce", peersHint: "Otwórz tę stronę w drugiej karcie — dwie Aury odkryją się nawzajem i mogą wymieniać zadania.",
        noPeers: "Brak peerów.", discover: "Odkryj przez kartę agenta", fetch: "Pobierz kartę",
        sendTask: "Wyślij zadanie", target: "Agent docelowy", capability: "Możliwość",
        text: "Tekst / notatka / zapytanie", send: "Wyślij task.request", log: "Log protokołu", cardHere: "Moja karta agenta:" },
};
let lang = "en";
$("lang").onclick = () => {
  lang = lang === "en" ? "pl" : "en";
  $("lang").textContent = lang === "en" ? "PL" : "EN";
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.dataset.i18n;
    if (I18N[lang][key]) el.textContent = I18N[lang][key];
  });
};

function log(label, obj) {
  const line = `[${new Date().toLocaleTimeString()}] ${label} ` +
    (obj ? JSON.stringify(obj, null, 1) : "");
  $("log").textContent = (line + "\n" + $("log").textContent).slice(0, 12000);
}

const myCard = () => ({
  protocol: PROTOCOL, id: me, name: "Aura (browser tab)",
  version: "0.1.0", capabilities: CAPABILITIES,
  description: "Browser Aura tab; approval-first for sensitive capabilities.",
  endpoints: { card: "/agent-card.json" },
});
$("identity").textContent = `I am ${me} · ${PROTOCOL}`;

/* ---- local tools (honest, deterministic, no model) ---- */
const memoryKey = "aura-memory-" + me;
const readMemory = () => JSON.parse(localStorage.getItem(memoryKey) || "[]");
const handlers = {
  "agent.ping": (p) => ({ pong: true, echo: p.echo ?? null, from: me }),
  "text.analyze": (p) => {
    const text = String(p.text || "");
    const words = text.match(/\S+/g) || [];
    return { characters: text.length, words: words.length,
             sentences: text.split(/[.!?]+/).filter((s) => s.trim()).length };
  },
  "memory.recall": (p) => {
    const q = String(p.query || "").toLowerCase();
    const notes = readMemory();
    return { notes: q ? notes.filter((n) => n.text.toLowerCase().includes(q)) : notes,
             total: notes.length };
  },
  "memory.write": (p) => {
    const text = String(p.text || "").trim();
    if (!text) throw new Error("memory.write needs payload.text");
    const notes = readMemory();
    notes.push({ text, source: p.source || "unknown", saved_at: Date.now() / 1000 });
    localStorage.setItem(memoryKey, JSON.stringify(notes));
    return { saved: true, notes: notes.length };
  },
};

/* ---- approval card: a human decides, nothing runs before that ---- */
function askApproval(summary) {
  return new Promise((resolve) => {
    const box = $("approval");
    box.innerHTML = "";
    const card = document.createElement("div");
    card.className = "approval";
    card.innerHTML = `<strong>Approval needed</strong><p></p>
      <div class="row"><button type="button" class="ok">Approve</button>
      <button type="button" class="reject">Reject</button></div>`;
    card.querySelector("p").textContent = summary;
    card.querySelector(".ok").onclick = () => { box.innerHTML = ""; resolve(true); };
    card.querySelector(".reject").onclick = () => { box.innerHTML = ""; resolve(false); };
    box.appendChild(card);
  });
}

/* ---- BroadcastChannel transport (tab <-> tab) ---- */
const channel = "BroadcastChannel" in window ? new BroadcastChannel("aura-agentic-web") : null;

function renderPeers() {
  const list = $("peers");
  const target = $("target");
  const keep = target.value;
  target.innerHTML = '<option value="aura">aura (server /a2a)</option>';
  if (!peers.size) {
    list.innerHTML = `<li class="muted">${I18N[lang].noPeers}</li>`;
    return;
  }
  list.innerHTML = "";
  for (const card of peers.values()) {
    const li = document.createElement("li");
    li.textContent = `${card.id} — ${card.capabilities.join(", ")}`;
    list.appendChild(li);
    const opt = document.createElement("option");
    opt.value = card.id; opt.textContent = `${card.id} (browser tab)`;
    target.appendChild(opt);
  }
  target.value = [...target.options].some((o) => o.value === keep) ? keep : "aura";
}

async function handleRequest(msg) {
  const respond = (status, result, error) => channel.postMessage({
    protocol: PROTOCOL, id: crypto.randomUUID().replaceAll("-", ""),
    type: "task.response", from: me, to: msg.from, capability: msg.capability,
    reply_to: msg.id, payload: { status, ...(result ? { result } : {}),
                                 ...(error ? { error } : {}) },
  });
  if (!CAPABILITIES.includes(msg.capability)) {
    return respond("error", null, `${me} does not offer ${msg.capability}`);
  }
  if (SENSITIVE.has(msg.capability)) {
    const ok = await askApproval(
      `${msg.from} asks ${me} to run ${msg.capability}: ` +
      JSON.stringify(msg.payload).slice(0, 200));
    if (!ok) return respond("error", null, "rejected by human");
  }
  try { respond("ok", handlers[msg.capability](msg.payload || {})); }
  catch (err) { respond("error", null, String(err.message || err)); }
}

if (channel) {
  channel.onmessage = (event) => {
    const msg = event.data;
    if (!msg || msg.from === me) return;
    if (msg.type === "agent.announce" && msg.payload?.card) {
      const isNew = !peers.has(msg.from);
      peers.set(msg.from, msg.payload.card);
      renderPeers();
      if (isNew) { log("discovered peer", msg.payload.card); announce(); }
    } else if (msg.type === "task.request" && msg.to === me) {
      log("← task.request", msg);
      handleRequest(msg);
    } else if (msg.type === "task.response" && msg.to === me) {
      log("← task.response", msg);
      pending.get(msg.reply_to)?.(msg);
      pending.delete(msg.reply_to);
    }
  };
}
function announce() {
  channel?.postMessage({ protocol: PROTOCOL, id: crypto.randomUUID().replaceAll("-", ""),
    type: "agent.announce", from: me, to: "broadcast", capability: "",
    payload: { card: myCard() } });
}
announce();
setInterval(announce, 15000);
log("ready", myCard());

/* ---- sending tasks ---- */
function payloadFor(capability, text) {
  if (capability === "agent.ping") return { echo: text };
  if (capability === "memory.recall") return { query: text };
  if (capability === "memory.write") return { text, source: me };
  return { text };
}

$("send").onclick = async () => {
  const target = $("target").value;
  const capability = $("capability").value;
  const msg = {
    protocol: PROTOCOL, id: crypto.randomUUID().replaceAll("-", ""),
    type: "task.request", from: me, to: target, capability,
    payload: payloadFor(capability, $("payload").value),
    created_at: Date.now() / 1000,
  };
  log("→ task.request", msg);

  if (target !== "aura") {  // peer tab over BroadcastChannel
    if (!channel) return log("error", { error: "BroadcastChannel unavailable" });
    const reply = new Promise((resolve) => {
      pending.set(msg.id, resolve);
      setTimeout(() => resolve({ payload: { status: "error", error: "peer timeout" } }), 30000);
    });
    channel.postMessage(msg);
    log("result", (await reply).payload);
    return;
  }

  // Server Aura over HTTP; approval_required comes back, human decides, resend.
  const post = async (approved) => {
    const res = await fetch("/a2a", { method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: msg, approved }) });
    return res.json();
  };
  try {
    let response = await post(false);
    log("← task.response", response);
    if (response.payload?.status === "approval_required") {
      const ok = await askApproval(response.payload.result.summary);
      if (!ok) return log("rejected by human", { capability });
      response = await post(true);
      log("← task.response (approved)", response);
    }
  } catch (err) {
    log("error", { error: `server unreachable (${err.message}). ` +
      "Open a second tab and target the peer Aura instead." });
  }
};

/* ---- discovery by agent-card URL (cross-origin peers) ---- */
$("fetchCard").onclick = async () => {
  const url = $("cardUrl").value.trim();
  if (!url) return;
  try {
    const res = await fetch(url);
    const card = await res.json();
    if (!card.id || !Array.isArray(card.capabilities)) throw new Error("not an agent card");
    log("discovered card", card);
    const li = document.createElement("li");
    li.textContent = `${card.id} — ${card.name || ""} · ${card.capabilities.join(", ")}`;
    $("cards").appendChild(li);
  } catch (err) {
    log("discovery error", { url, error: String(err.message || err),
      hint: "The peer must serve the card with CORS (Access-Control-Allow-Origin)." });
  }
};
