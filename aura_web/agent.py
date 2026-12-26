"""Aura herself: the built-in browser agent and her honest local tools.

No live model is claimed here. Aura's built-in capabilities are local,
deterministic tools (ping, text analysis, memory with provenance).
An optional LLM backend can be wired later through environment variables
on a server you control — keys never belong in the browser or in chat.
"""
from __future__ import annotations

import re
import time
from typing import Any

from .protocol import AgentCard, Router

AURA_CARD = AgentCard(
    id="aura",
    name="Aura — Accelerated Ultimate Robotic Agent",
    version="0.1.0",
    description=(
        "Sovereign browser agent: discovers peer agents from their agent "
        "cards, exchanges task.request/task.response messages, and never "
        "runs a sensitive capability without human approval."
    ),
    capabilities=[
        "agent.ping",
        "text.analyze",
        "memory.recall",
        "memory.write",  # sensitive: approval required
    ],
    endpoints={"a2a": "/a2a", "card": "/agent-card.json"},
)


class Memory:
    """In-process memory with provenance: who asked, when, what."""

    def __init__(self) -> None:
        self._notes: list[dict[str, Any]] = []

    def write(self, payload: dict[str, Any]) -> dict[str, Any]:
        text = str(payload.get("text", "")).strip()
        if not text:
            raise ValueError("memory.write needs payload.text")
        note = {"text": text, "source": str(payload.get("source", "unknown")),
                "saved_at": time.time()}
        self._notes.append(note)
        return {"saved": True, "notes": len(self._notes)}

    def recall(self, payload: dict[str, Any]) -> dict[str, Any]:
        query = str(payload.get("query", "")).lower()
        hits = [n for n in self._notes if query in n["text"].lower()] if query else list(self._notes)
        return {"notes": hits, "total": len(self._notes)}


def text_analyze(payload: dict[str, Any]) -> dict[str, Any]:
    text = str(payload.get("text", ""))
    words = re.findall(r"\S+", text)
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    return {
        "characters": len(text),
        "words": len(words),
        "sentences": len(sentences),
        "reading_time_seconds": round(len(words) / 3.3) if words else 0,
    }


def build_router(memory: Memory | None = None) -> Router:
    memory = memory or Memory()
    router = Router()
    router.register(AURA_CARD, {
        "agent.ping": lambda payload: {"pong": True, "echo": payload.get("echo")},
        "text.analyze": text_analyze,
        "memory.recall": memory.recall,
        "memory.write": memory.write,
    })
    return router
