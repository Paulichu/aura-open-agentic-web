"""Open Agentic Web protocol core for Aura.

A small, dependency-free agent-to-agent (A2A) protocol:

* Agents publish an *agent card* (JSON) describing who they are and which
  capabilities they offer, so other agents can discover them.
* Agents exchange JSON *messages*: ``task.request`` / ``task.response``.
* Sensitive capabilities never execute without explicit human approval.
  The router returns ``approval_required`` instead of running the handler.

The same protocol is implemented in the browser (``static/app.js``) over
BroadcastChannel for same-origin tabs, and over HTTP ``POST /a2a`` for
cross-origin peers that expose an endpoint.
"""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

PROTOCOL_VERSION = "aura-a2a/0.1"

# Capabilities that must never run without a human saying yes first.
SENSITIVE_CAPABILITIES = {
    "memory.write",
    "message.send",
    "payment.request",
    "browser.navigate",
    "file.delete",
}

_SLUG = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_CAPABILITY = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")


class ProtocolError(ValueError):
    """Raised when a card or message does not follow the protocol."""


@dataclass
class AgentCard:
    """Public identity card an agent publishes for discovery."""

    id: str
    name: str
    version: str
    capabilities: list[str]
    description: str = ""
    endpoints: dict[str, str] = field(default_factory=dict)
    protocol: str = PROTOCOL_VERSION

    def validate(self) -> "AgentCard":
        if not _SLUG.match(self.id or ""):
            raise ProtocolError(f"invalid agent id: {self.id!r}")
        if not self.name.strip():
            raise ProtocolError("agent card needs a name")
        if not self.version.strip():
            raise ProtocolError("agent card needs a version")
        if not self.capabilities:
            raise ProtocolError("agent card needs at least one capability")
        for cap in self.capabilities:
            if not _CAPABILITY.match(cap):
                raise ProtocolError(f"invalid capability name: {cap!r}")
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "capabilities": list(self.capabilities),
            "endpoints": dict(self.endpoints),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "AgentCard":
        if not isinstance(data, dict):
            raise ProtocolError("agent card must be a JSON object")
        try:
            card = cls(
                id=str(data["id"]),
                name=str(data["name"]),
                version=str(data["version"]),
                capabilities=[str(c) for c in data["capabilities"]],
                description=str(data.get("description", "")),
                endpoints={str(k): str(v) for k, v in (data.get("endpoints") or {}).items()},
                protocol=str(data.get("protocol", PROTOCOL_VERSION)),
            )
        except (KeyError, TypeError) as exc:
            raise ProtocolError(f"malformed agent card: {exc}") from exc
        return card.validate()


@dataclass
class Message:
    """One A2A message. ``task.request`` asks, ``task.response`` answers."""

    type: str
    from_agent: str
    to_agent: str
    capability: str
    payload: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    reply_to: str | None = None
    created_at: float = field(default_factory=time.time)
    protocol: str = PROTOCOL_VERSION

    @property
    def requires_approval(self) -> bool:
        return self.capability in SENSITIVE_CAPABILITIES

    def validate(self) -> "Message":
        if self.type not in {"task.request", "task.response", "agent.announce"}:
            raise ProtocolError(f"unknown message type: {self.type!r}")
        for label, value in (("from", self.from_agent), ("to", self.to_agent)):
            if not _SLUG.match(value or ""):
                raise ProtocolError(f"invalid {label} agent id: {value!r}")
        if self.type == "task.request" and not _CAPABILITY.match(self.capability or ""):
            raise ProtocolError(f"invalid capability: {self.capability!r}")
        if not isinstance(self.payload, dict):
            raise ProtocolError("payload must be a JSON object")
        return self

    def to_dict(self) -> dict[str, Any]:
        return {
            "protocol": self.protocol,
            "id": self.id,
            "type": self.type,
            "from": self.from_agent,
            "to": self.to_agent,
            "capability": self.capability,
            "payload": self.payload,
            "reply_to": self.reply_to,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Message":
        if not isinstance(data, dict):
            raise ProtocolError("message must be a JSON object")
        try:
            msg = cls(
                type=str(data["type"]),
                from_agent=str(data["from"]),
                to_agent=str(data["to"]),
                capability=str(data.get("capability", "")),
                payload=data.get("payload") or {},
                id=str(data.get("id") or uuid.uuid4().hex),
                reply_to=data.get("reply_to"),
                created_at=float(data.get("created_at") or time.time()),
                protocol=str(data.get("protocol", PROTOCOL_VERSION)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ProtocolError(f"malformed message: {exc}") from exc
        return msg.validate()

    def respond(self, status: str, result: Any = None, error: str | None = None) -> dict[str, Any]:
        """Build the task.response envelope answering this request."""
        payload: dict[str, Any] = {"status": status}
        if result is not None:
            payload["result"] = result
        if error is not None:
            payload["error"] = error
        return Message(
            type="task.response",
            from_agent=self.to_agent,
            to_agent=self.from_agent,
            capability=self.capability,
            payload=payload,
            reply_to=self.id,
        ).to_dict()


Handler = Callable[[dict[str, Any]], Any]


class Router:
    """Routes task.requests to registered agents, approval-first.

    A handler only runs when the capability exists on the target agent's
    card *and*, for sensitive capabilities, a human approved the request.
    """

    def __init__(self) -> None:
        self._cards: dict[str, AgentCard] = {}
        self._handlers: dict[str, dict[str, Handler]] = {}

    def register(self, card: AgentCard, handlers: dict[str, Handler]) -> AgentCard:
        card.validate()
        missing = [c for c in handlers if c not in card.capabilities]
        if missing:
            raise ProtocolError(f"handlers not declared on card: {missing}")
        self._cards[card.id] = card
        self._handlers[card.id] = dict(handlers)
        return card

    def discover(self) -> list[dict[str, Any]]:
        """All known agent cards — the local discovery registry."""
        return [card.to_dict() for card in self._cards.values()]

    def dispatch(self, data: Any, *, approved: bool = False) -> dict[str, Any]:
        """Dispatch one task.request dict; always returns a response dict."""
        try:
            msg = Message.from_dict(data)
        except ProtocolError as exc:
            return {"protocol": PROTOCOL_VERSION, "type": "task.response",
                    "payload": {"status": "error", "error": str(exc)}}
        if msg.type != "task.request":
            return msg.respond("error", error=f"cannot dispatch {msg.type}")
        card = self._cards.get(msg.to_agent)
        if card is None:
            return msg.respond("error", error=f"unknown agent: {msg.to_agent}")
        if msg.capability not in card.capabilities:
            return msg.respond(
                "error", error=f"{msg.to_agent} does not offer {msg.capability}")
        handler = self._handlers[msg.to_agent].get(msg.capability)
        if handler is None:
            return msg.respond(
                "error", error=f"{msg.capability} declared but not implemented")
        if msg.requires_approval and not approved:
            # Approval-first: nothing runs, the human decides.
            return msg.respond("approval_required", result={
                "capability": msg.capability,
                "summary": f"{msg.from_agent} asks {msg.to_agent} to run "
                           f"{msg.capability}. A human must approve first.",
            })
        try:
            return msg.respond("ok", result=handler(msg.payload))
        except Exception as exc:  # handler errors are reported, never hidden
            return msg.respond("error", error=f"{type(exc).__name__}: {exc}")
