# Aura — Open Agentic Web Edition

## Project status and scope

This edition demonstrates an approval-first agentic browser concept. It does not include a connected LLM in this edition; memory and interactions are local/demo scope. Sensitive actions require human approval, and an approval record is not proof that the underlying action was executed. Add authentication and rate limiting before exposing any deployment publicly.

**Aura (Accelerated Ultimate Robotic Agent)** is a sovereign browser agent
built for the Open Agentic Web: agents that live in the browser, discover
each other, exchange tasks — and never run a sensitive action without a
human saying yes first.

Zero dependencies. Python 3.10+ standard library on the server, plain
HTML/CSS/JS in the browser. Cobalt + glassmorphism UI, PL/EN toggle.

## Run it

```bash
python3 -m aura_web.server        # http://127.0.0.1:8765
python3 -m unittest discover -s tests -v
```

Open the page in **two tabs**: the two Auras discover each other over
BroadcastChannel and can send each other `task.request` messages. Try
`memory.write` — the receiving tab shows an approval card and nothing is
saved until the human approves.

## The protocol (`aura-a2a/0.1`)

Small enough to read in one sitting, implemented twice (Python + JS):

1. **Agent card** — every agent publishes `agent-card.json`:
   who it is, its version, its capabilities, its endpoints.
   Discovery = fetch the card (CORS permitting) or hear an
   `agent.announce` on the BroadcastChannel.
2. **Messages** — JSON envelopes: `task.request` → `task.response`,
   with `from`, `to`, `capability`, `payload`, `reply_to`.
3. **Approval-first** — sensitive capabilities (`memory.write`,
   `message.send`, `payment.request`, `browser.navigate`, `file.delete`)
   return `approval_required` and do **not** execute. A human approves in
   the UI; only then is the request resent/executed.
4. **Provenance** — memory notes record who asked and when.

Transports: BroadcastChannel (tab ↔ tab, same origin) and HTTP
`POST /a2a` (cross-origin peers). Endpoints: `/agent-card.json`,
`/discover`, `/health`, `/a2a`.

Built-in capabilities (honest local tools, no live model claimed):
`agent.ping`, `text.analyze`, `memory.recall`, `memory.write`
(sensitive, approval required).

## Honest limits

- BroadcastChannel peers must share an origin; cross-origin discovery
  needs the peer to serve its card with CORS and expose an `/a2a` endpoint.
- Memory is in-process (server) / `localStorage` (tab) — a demo store,
  not a database.
- No LLM is wired in this edition. An optional model backend belongs
  behind a server you control, with the key only in a server-side `.env`
  — never in the browser, never in this repo.
- The server binds to `127.0.0.1` by default (`AURA_HOST`/`AURA_PORT`
  to change). Put auth + rate limiting in front before exposing it.

## Layout

```
aura_web/protocol.py   cards, messages, approval-first router
aura_web/agent.py      Aura's card + built-in tools + memory
aura_web/server.py     stdlib HTTP server: page, card, /discover, /a2a
static/                cobalt glassmorphism browser agent (PL/EN)
agent-card.json        Aura's published discovery card
tests/                 protocol + server tests (unittest, no deps)
```

MIT licensed. Built by AI be My.
