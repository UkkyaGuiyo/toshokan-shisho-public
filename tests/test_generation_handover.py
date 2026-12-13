import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "clerks"))
import generation_handover as gh


def put_obs(base, chat_id, tokens=None, comps=None):
    inbox = base / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / f"obs-{chat_id}.json").write_text(json.dumps({
        "chat_id": chat_id, "title": "sample",
        "context_tokens": tokens, "compression_count": comps,
        "observed_at": "2026-01-01T00:00:00+00:00"}), encoding="utf-8")


class TestGenerationHandover(unittest.TestCase):
    def test_partial_observation_keeps_missing_dimension_null(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            put_obs(base, "c1", tokens=120000, comps=None)
            gh.run_cycle(base=base)
            chat = gh.load_ledger(base)["chats"]["c1"]
            self.assertEqual(chat["context_tokens"], 120000)
            self.assertIsNone(chat["compression_count"])
            self.assertEqual(chat["state"], "MONITORING")

    def test_compression_alone_triggers(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            put_obs(base, "c2", tokens=None, comps=1)
            result = gh.run_cycle(base=base)
            self.assertEqual(result["triggered"], ["c2"])

    def test_compression_count_is_monotonic(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            put_obs(base, "c3", comps=3)
            gh.run_cycle(base=base)
            put_obs(base, "c3", comps=1)
            gh.run_cycle(base=base)
            chat = gh.load_ledger(base)["chats"]["c3"]
            self.assertEqual(chat["compression_count"], 3)


if __name__ == "__main__":
    unittest.main()
