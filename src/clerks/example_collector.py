#!/usr/bin/env python3
"""example_collector.py — 係の典型形のサンプル.

係の仕事は4つだけ: 検出 (detect) → 取得 (fetch) → 記録 (record)
→ 必要な時だけ通知 (notify)。判断はしない。

このサンプルは「対象ディレクトリに新しいファイルが増えたら
記録して旗を立てる」係。実運用では fetch の中身を、自分の
拾いたいもの（メール、Webページ、外部サービスの新着）に
置き換える。
"""
import argparse
import json
import os
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_STATE = HERE / "example_collector_state.json"
DEFAULT_FLAG = HERE.parent / "flags" / "example_collector.flag"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def detect(watch_dir: Path, known: set) -> list:
    """まだ記録していないファイル名を返す。"""
    if not watch_dir.exists():
        return []
    return sorted(p.name for p in watch_dir.iterdir()
                  if p.is_file() and p.name not in known)


def notify(flag_path: Path, message: str) -> None:
    flag_path.parent.mkdir(parents=True, exist_ok=True)
    body = f"[{now_iso()}] {message}\n"
    tmp = flag_path.with_suffix(".flag.tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, flag_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch-dir", type=Path, default=HERE)
    ap.add_argument("--state", type=Path, default=DEFAULT_STATE)
    ap.add_argument("--flag", type=Path, default=DEFAULT_FLAG)
    args = ap.parse_args()

    known = set()
    if args.state.exists():
        known = set(json.loads(args.state.read_text(encoding="utf-8")))
    new_files = detect(args.watch_dir, known)
    if new_files:
        known.update(new_files)
        tmp = args.state.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(sorted(known), ensure_ascii=False),
                       encoding="utf-8")
        os.replace(tmp, args.state)
        notify(args.flag,
               f"new files detected: {', '.join(new_files)}")
    print(json.dumps({"new": new_files}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
