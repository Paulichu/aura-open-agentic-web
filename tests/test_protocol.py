import json
import unittest
from pathlib import Path

from aura_web import AURA_CARD, AgentCard, Message, ProtocolError, build_router

ROOT = Path(__file__).resolve().parent.parent


def request(capability, payload=None, to="aura", sender="peer-1"):
    return {"type": "task.request", "from": sender, "to": to,
            "capability": capability, "payload": payload or {}}


class CardTests(unittest.TestCase):
    def test_aura_card_valid_and_matches_published_json(self):
        published = json.loads((ROOT / "agent-card.json").read_text())
        self.assertEqual(AgentCard.from_dict(published).to_dict(), AURA_CARD.to_dict())

    def test_bad_card_rejected(self):
        with self.assertRaises(ProtocolError):
            AgentCard.from_dict({"id": "Bad Id!", "name": "x", "version": "1",
                                 "capabilities": ["agent.ping"]})
        with self.assertRaises(ProtocolError):
            AgentCard.from_dict({"id": "ok", "name": "x", "version": "1",
                                 "capabilities": ["nodots"]})
        with self.assertRaises(ProtocolError):
            AgentCard.from_dict({"id": "ok", "name": "x", "version": "1",
                                 "capabilities": []})


class MessageTests(unittest.TestCase):
    def test_round_trip_and_approval_flag(self):
        msg = Message.from_dict(request("memory.write", {"text": "hi"}))
        self.assertTrue(msg.requires_approval)
        self.assertEqual(Message.from_dict(msg.to_dict()).id, msg.id)
        self.assertFalse(Message.from_dict(request("agent.ping")).requires_approval)

    def test_bad_message_rejected(self):
        with self.assertRaises(ProtocolError):
            Message.from_dict(request("ping"))  # capability needs a dot
        with self.assertRaises(ProtocolError):
            Message.from_dict({"type": "task.request", "from": "a", "to": "b",
                               "capability": "agent.ping", "payload": [1]})


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.router = build_router()

    def test_ping_and_text_analyze(self):
        pong = self.router.dispatch(request("agent.ping", {"echo": "cześć"}))
        self.assertEqual(pong["payload"]["status"], "ok")
        self.assertEqual(pong["payload"]["result"], {"pong": True, "echo": "cześć"})
        stats = self.router.dispatch(request("text.analyze", {"text": "One two. Three!"}))
        self.assertEqual(stats["payload"]["result"]["words"], 3)
        self.assertEqual(stats["payload"]["result"]["sentences"], 2)

    def test_sensitive_capability_needs_approval(self):
        blocked = self.router.dispatch(request("memory.write", {"text": "secret note"}))
        self.assertEqual(blocked["payload"]["status"], "approval_required")
        # Nothing was saved while waiting for the human.
        recall = self.router.dispatch(request("memory.recall", {"query": "secret"}))
        self.assertEqual(recall["payload"]["result"]["notes"], [])
        approved = self.router.dispatch(
            request("memory.write", {"text": "secret note", "source": "peer-1"}),
            approved=True)
        self.assertEqual(approved["payload"]["status"], "ok")
        recall = self.router.dispatch(request("memory.recall", {"query": "secret"}))
        notes = recall["payload"]["result"]["notes"]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["source"], "peer-1")  # provenance kept

    def test_unknown_agent_and_capability(self):
        self.assertEqual(self.router.dispatch(request("agent.ping", to="ghost"))
                         ["payload"]["status"], "error")
        self.assertEqual(self.router.dispatch(request("payment.request"))
                         ["payload"]["status"], "error")

    def test_discovery_lists_aura(self):
        cards = self.router.discover()
        self.assertEqual([c["id"] for c in cards], ["aura"])
        self.assertIn("memory.write", cards[0]["capabilities"])

    def test_handler_error_reported_not_hidden(self):
        resp = self.router.dispatch(request("memory.write", {"text": "  "}), approved=True)
        self.assertEqual(resp["payload"]["status"], "error")
        self.assertIn("payload.text", resp["payload"]["error"])


if __name__ == "__main__":
    unittest.main()
