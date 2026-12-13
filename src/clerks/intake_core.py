#!/usr/bin/env python3
"""intake_core.py — 受け皿の土台（共通部品）.

定期的に確認するもの（メール、通知、外部サービスの新着）を、
出所と取得時刻つきで単一の受け皿へ集約するための土台。

- 拾い手（各出所の取得係）は detect/fetch だけを行い、ここへ渡す
- 受け皿は項目を記録し、要対応のものが増えたら旗を立てる
- 意味の判断はしない。判断は受け皿の外（人間・AI）の仕事
- 状態の遷移はイベントとして追記し、後から追えるようにする
"""
import hashlib
import json
import os
from datetime import datetime
from pathlib import Path


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def item_id_for(source: str, external_id: str) -> str:
    digest = hashlib.sha256(f"{source}\x00{external_id}".encode()).hexdigest()
    return "itm_" + digest[:16]


class Intake:
    def __init__(self, base_dir: Path):
        self.base = base_dir
        self.items_dir = base_dir / "items"
        self.items_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.items_dir / "state_events.jsonl"
        self.flag_path = base_dir / "flag.json"

    # --- 記録 ----------------------------------------------------
    def _append_event(self, event: dict) -> None:
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def _load_state(self) -> dict:
        """イベント列を再生して現在の状態を作る。"""
        state = {}
        if not self.events_path.exists():
            return state
        for line in self.events_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            ev = json.loads(line)
            item = state.setdefault(ev["item_id"], {"item_id": ev["item_id"]})
            item.update({k: v for k, v in ev.items()
                         if k not in ("type", "at")})
            item["last_event"] = ev["type"]
        return state

    # --- 公開操作 --------------------------------------------------
    def add(self, source: str, external_id: str, summary: str) -> str:
        """新着を1件登録する。既にある項目は重複登録しない。"""
        item_id = item_id_for(source, external_id)
        state = self._load_state()
        if item_id in state:
            return item_id
        self._append_event({
            "type": "discovered", "at": now_iso(), "item_id": item_id,
            "source": source, "external_id": external_id,
            "summary": summary, "status": "unprocessed",
        })
        self._refresh_flag()
        return item_id

    def set_status(self, item_id: str, status: str) -> None:
        self._append_event({"type": "status", "at": now_iso(),
                            "item_id": item_id, "status": status})
        self._refresh_flag()

    def _refresh_flag(self) -> None:
        state = self._load_state()
        unprocessed = sum(1 for it in state.values()
                          if it.get("status") == "unprocessed")
        flag = {"unprocessed": unprocessed, "updated_at": now_iso()}
        tmp = self.flag_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(flag, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, self.flag_path)

    def unprocessed_count(self) -> int:
        return json.loads(self.flag_path.read_text(encoding="utf-8"))[
            "unprocessed"] if self.flag_path.exists() else 0
