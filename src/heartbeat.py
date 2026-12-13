#!/usr/bin/env python3
"""heartbeat.py — 鼓動 (H1).

60秒に1回、脈ファイルへ現在時刻を書く。それだけをする。
時刻信号以外の仕事は一切しない。配下の駆動判断は管理係の仕事。

使い方:
  python3 heartbeat.py             # 常駐して60秒ごとに打つ
  python3 heartbeat.py --once      # 1回だけ打って終わる
  python3 heartbeat.py --pulse-file /path/to/pulse.json
"""
import argparse
import json
import os
import time
from datetime import datetime
from pathlib import Path

DEFAULT_PULSE = Path(__file__).with_name("pulse.json")
INTERVAL_SECONDS = 60


def beat(pulse_file: Path) -> dict:
    record = {
        "beat_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "epoch": time.time(),
    }
    tmp = pulse_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, pulse_file)
    return record


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--pulse-file", type=Path, default=DEFAULT_PULSE)
    args = ap.parse_args()
    while True:
        beat(args.pulse_file)
        if args.once:
            return 0
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    raise SystemExit(main())
