import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src" / "clerks"))
import triage_watch as tw


SAMPLE = """# 常駐メモリ（サンプル）

<!-- ROLE-TABLE -->
層: 受け口／短期／中期／長期／図書館
規則: 役割表が異常なら全停止する。
<!-- /ROLE-TABLE -->

## 項目

<!-- ID:item-001 -->
- 項目その一。本文。
- (ID:item-002) 項目その二。本文。
"""


class TestTriageWatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.target = base / "memory.md"
        self.target.write_text(SAMPLE, encoding="utf-8")
        self._env = dict(os.environ)
        os.environ["TRIAGE_TARGET"] = str(self.target)
        os.environ["TRIAGE_HOME"] = str(base / "home")
        import importlib
        importlib.reload(tw)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)
        import importlib
        importlib.reload(tw)
        self.tmp.cleanup()

    def test_init_then_check_no_change(self):
        self.assertEqual(tw.cmd_init(False)["outcome"], "INITIALIZED")
        result = tw.cmd_check(False)
        self.assertEqual(result["outcome"], "OK")
        self.assertEqual(result["added"], [])
        self.assertEqual(result["removed"], [])
        self.assertEqual(result["changed"], [])

    def test_added_and_changed_items_detected(self):
        tw.cmd_init(False)
        self.target.write_text(
            SAMPLE.replace("項目その一。本文。", "項目その一。書き換えた。")
            + "- 項目その三。本文。\n",
            encoding="utf-8")
        result = tw.cmd_check(False)
        self.assertEqual(result["outcome"], "OK")
        self.assertEqual(result["changed"], ["item-001"])
        self.assertEqual(len(result["added"]), 1)

    def test_role_table_tamper_stops_fail_closed(self):
        tw.cmd_init(False)
        before = tw.load_json(tw.STATE_PATH)
        self.target.write_text(
            SAMPLE.replace("役割表が異常なら全停止する。",
                           "役割表が異常でも続ける。"),
            encoding="utf-8")
        result = tw.cmd_check(False)
        self.assertEqual(result["outcome"], "ROLE_TABLE_MISMATCH")
        # 基準スナップショットは更新されていない（全停止）
        self.assertEqual(tw.load_json(tw.STATE_PATH), before)
        self.assertTrue(tw.ALERT_PATH.exists())

    def test_check_before_init_is_no_baseline(self):
        result = tw.cmd_check(False)
        self.assertEqual(result["outcome"], "NO_BASELINE")


if __name__ == "__main__":
    unittest.main()
