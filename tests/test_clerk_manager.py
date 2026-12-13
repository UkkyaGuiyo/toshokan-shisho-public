import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
import clerk_manager as cm


def write_registry(directory, rows):
    reg = Path(directory) / "registry.tsv"
    reg.write_text("name\tcommand\tinterval_seconds\texpect\n" + rows,
                   encoding="utf-8")
    return reg


class TestClerkManager(unittest.TestCase):
    def test_not_due_within_interval(self):
        with tempfile.TemporaryDirectory() as d:
            reg = write_registry(
                d, "alpha\tpython3 clerks/example_collector.py\t3600\tactive\n")
            state = {"last_run": {"alpha": 9999999999}}
            results = cm.run_due(cm.load_registry(reg), state)
            self.assertEqual(results, [{"name": "alpha", "action": "not_due"}])

    def test_reconcile_flags_missing_script(self):
        with tempfile.TemporaryDirectory() as d:
            reg = write_registry(
                d, "ghost\tpython3 clerks/no_such_file.py\t60\tactive\n")
            problems = cm.reconcile(cm.load_registry(reg))
            self.assertEqual(len(problems), 1)
            self.assertIn("ghost", problems[0])

    def test_reconcile_clean_for_existing_script(self):
        problems = cm.reconcile(cm.load_registry(cm.DEFAULT_REGISTRY))
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
