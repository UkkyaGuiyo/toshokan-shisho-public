#!/usr/bin/env python3
"""generation_handover.py — 世代交代の検出係.

長いチャットは、応答のたびに過去の全文が文脈として読み込まれ、
トークン消費が繰り返される。そこで「要点だけを継承書にまとめて
新しいチャットへ移る」世代交代を運用する。この係はその検出だけを
行う（実施はしない）。

- 観測（窓の使用トークン数・文脈圧縮の回数）を受け口から取り込む
- チャットごとの観測を蓄積する（測れなかった次元は不明のまま残す。
  0で埋めない）
- 発動ライン（窓の使用量が上限、または圧縮が1回でも起きた）に
  達したチャットを TRIGGERED として報告ファイルに書く
"""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "generation_handover_data"
INBOX = BASE / "inbox"
LEDGER = BASE / "ledger.json"
REPORTS = BASE / "reports"

TOKEN_LIMIT = 250_000  # 発動ライン: 窓の使用量


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_ledger(base=BASE) -> dict:
    path = base / "ledger.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"chats": {}}


def save_ledger(data: dict, base=BASE) -> None:
    base.mkdir(parents=True, exist_ok=True)
    tmp = (base / "ledger.json").with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, base / "ledger.json")


def triggered(chat: dict) -> bool:
    tokens = chat.get("context_tokens")
    if tokens is not None and tokens >= TOKEN_LIMIT:
        return True
    return (chat.get("compression_count") or 0) >= 1


def run_cycle(base=BASE) -> dict:
    """inbox の観測ファイルを台帳へ統合し、報告を書く。"""
    inbox = base / "inbox"
    reports = base / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    data = load_ledger(base)
    chats = data.setdefault("chats", {})
    handled = []
    if inbox.exists():
        for path in sorted(inbox.glob("*.json")):
            obs = json.loads(path.read_text(encoding="utf-8"))
            chat = chats.setdefault(obs["chat_id"], {
                "chat_id": obs["chat_id"], "title": obs.get("title"),
                "context_tokens": None, "compression_count": None,
                "state": "MONITORING"})
            # 次元ごとに統合する。片方だけの観測も有効。
            # 圧縮回数は単調なので最大値を取る。
            if obs.get("context_tokens") is not None:
                chat["context_tokens"] = obs["context_tokens"]
            if obs.get("compression_count") is not None:
                prev = chat.get("compression_count") or 0
                chat["compression_count"] = max(prev,
                                                obs["compression_count"])
            chat["last_observed_at"] = obs.get("observed_at")
            if chat["state"] == "MONITORING" and triggered(chat):
                chat["state"] = "TRIGGERED"
                chat["triggered_at"] = now_iso()
            path.unlink()
            handled.append(obs["chat_id"])
    save_ledger(data, base)
    active = [c for c in chats.values() if c["state"] == "TRIGGERED"]
    if active:
        lines = ["generation handover: chats at the handover line", ""]
        for c in active:
            lines.append(
                f"- {c.get('title') or c['chat_id']}: "
                f"tokens={c.get('context_tokens')} "
                f"compressions={c.get('compression_count')}")
        stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
        (reports / f"triggered_{stamp}.md").write_text(
            "\n".join(lines) + "\n", encoding="utf-8")
    return {"handled": handled,
            "triggered": [c["chat_id"] for c in active]}


if __name__ == "__main__":
    print(json.dumps(run_cycle(), ensure_ascii=False))
