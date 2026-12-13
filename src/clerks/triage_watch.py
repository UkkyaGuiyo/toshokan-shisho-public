#!/usr/bin/env python3
"""triage_watch.py — 振り分け係（検知のみ）.

記憶の置き分け（5層）の入口に立つ係。常駐記憶ファイル（冒頭に
役割表を持つテキストファイル）を読み取り専用で見張り、項目の
単位で「増えた・減った・変わった」を検知して台帳へ記録する。

Stage 0 の権限は「検知のみ」:

- 対象ファイルは読むだけ。項目の移動・圧縮・対象への書き込みは
  一切しない。書き込み先は自分の状態置き場の中だけ。
- 役割表の照合が異常なら全停止（Fail Closed）。基準スナップ
  ショットを更新せず、alert.json を残して異常を上げる。
  役割表は振り分けの正本であり、正本が疑わしい状態で検知を
  続けることはしない。
- check のたびに heartbeat を台帳へ残す（変更なしの実行でも
  残す）。「見に行ったが何もなかった」と「見に行っていない」
  を区別できるようにするためである。
- 検知はするが、振り分けの判断はしない。項目をどの層へ移すか
  は、人間とAIの側の仕事である。

対象ファイルの約束:

- 冒頭に役割表を置く。役割表は `<!-- ROLE-TABLE -->` から
  `<!-- /ROLE-TABLE -->` までの範囲。
- 項目は行頭の `- ` で始まる塊（次の `- ` 行か見出し行まで）。
- 項目の ID は、項目の先頭行か直前の行にある
  `<!-- ID:xxxx -->`、または先頭行の `(ID:xxxx)`。どちらも
  無ければ内容ハッシュ（`HASH:<先頭16桁>`）を鍵にする。

使い方:
  triage_watch.py init [--force]   基準スナップショットと役割表の
                                   期待ハッシュを登録する
  triage_watch.py check [--dry-run]  1回分の検知。最終行に JSON を1行出す

環境変数:
  TRIAGE_TARGET  対象ファイル（既定: このスクリプトと同じ場所の memory.md）
  TRIAGE_HOME    状態の置き場（既定: このスクリプトと同じ場所の triage_watch_data/）
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = Path(os.environ.get("TRIAGE_HOME", HERE / "triage_watch_data"))
TARGET = Path(os.environ.get(
    "TRIAGE_TARGET", HERE / "memory.md"))
STATE_PATH = BASE / "state.json"
CONFIG_PATH = BASE / "config.json"
LEDGER_PATH = BASE / "ledger.jsonl"
ALERT_PATH = BASE / "alert.json"

ROLE_BEGIN = "<!-- ROLE-TABLE -->"
ROLE_END = "<!-- /ROLE-TABLE -->"
ID_COMMENT_RE = re.compile(r"<!--\s*ID:([A-Za-z0-9_-]+)\s*-->")
ID_INTEXT_RE = re.compile(r"\(ID:([A-Za-z0-9_-]+)\)")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_role_table(text: str):
    """役割表の範囲の文字列を返す。見つからなければ None。"""
    begin = text.find(ROLE_BEGIN)
    end = text.find(ROLE_END)
    if begin < 0 or end < 0 or end < begin:
        return None
    return text[begin:end + len(ROLE_END)]


def split_items(text: str) -> list:
    """役割表より後を、行頭 `- ` の塊ごとに項目へ分ける。"""
    role_end = text.find(ROLE_END)
    body = text[role_end + len(ROLE_END):] if role_end >= 0 else text
    items = []
    current = None
    prev_line = ""
    for line in body.splitlines():
        if line.startswith("- ") or line.startswith("#"):
            if current is not None:
                items.append(current)
            current = None
            if line.startswith("- "):
                current = {"first_line": line, "prev_line": prev_line,
                           "lines": [line]}
        elif current is not None:
            current["lines"].append(line)
        prev_line = line
    if current is not None:
        items.append(current)
    return items


def item_id(item: dict) -> str:
    for text in (item["first_line"], item["prev_line"]):
        m = ID_COMMENT_RE.search(text)
        if m:
            return m.group(1)
    m = ID_INTEXT_RE.search(item["first_line"])
    if m:
        return m.group(1)
    return "HASH:" + sha256_text("\n".join(item["lines"]))[:16]


def snapshot(text: str) -> dict:
    """項目 ID → 内容ハッシュ の対応を返す。"""
    result = {}
    for item in split_items(text):
        content = "\n".join(item["lines"]).strip()
        result[item_id(item)] = sha256_text(content)
    return result


def load_json(path: Path):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


def append_ledger(entry: dict) -> None:
    BASE.mkdir(parents=True, exist_ok=True)
    with LEDGER_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def write_alert(kind: str, detail: str) -> None:
    save_json(ALERT_PATH,
              {"kind": kind, "detail": detail, "at": now_iso()})


def read_target():
    if not TARGET.exists():
        return None
    return TARGET.read_text(encoding="utf-8")


def cmd_init(force: bool) -> dict:
    text = read_target()
    if text is None:
        return {"outcome": "TARGET_MISSING"}
    role = extract_role_table(text)
    if role is None:
        return {"outcome": "ROLE_TABLE_MISSING"}
    if STATE_PATH.exists() and not force:
        return {"outcome": "ALREADY_INITIALIZED"}
    save_json(CONFIG_PATH, {"role_table_sha256": sha256_text(role)})
    snap = snapshot(text)
    save_json(STATE_PATH, {"items": snap, "updated_at": now_iso()})
    append_ledger({"event": "init", "at": now_iso(),
                   "item_count": len(snap)})
    return {"outcome": "INITIALIZED", "item_count": len(snap)}


def cmd_check(dry_run: bool) -> dict:
    config = load_json(CONFIG_PATH)
    state = load_json(STATE_PATH)
    if config is None or state is None:
        if not dry_run:
            write_alert("NO_BASELINE",
                        "init が済んでいないため検知できない")
        return {"outcome": "NO_BASELINE"}
    text = read_target()
    if text is None:
        if not dry_run:
            write_alert("TARGET_MISSING", "対象ファイルが無い")
        return {"outcome": "TARGET_MISSING"}
    role = extract_role_table(text)
    if role is None or sha256_text(role) != config["role_table_sha256"]:
        # 役割表の照合が異常なら全停止。基準は更新しない。
        if not dry_run:
            write_alert("ROLE_TABLE_MISMATCH",
                        "役割表が登録時の期待ハッシュと一致しない")
        return {"outcome": "ROLE_TABLE_MISMATCH"}
    current = snapshot(text)
    baseline = state["items"]
    added = sorted(set(current) - set(baseline))
    removed = sorted(set(baseline) - set(current))
    changed = sorted(k for k in current
                     if k in baseline and current[k] != baseline[k])
    outcome = {"outcome": "OK", "added": added,
               "removed": removed, "changed": changed}
    if not dry_run:
        append_ledger({"event": "heartbeat", "at": now_iso()})
        for kind, ids in (("added", added), ("removed", removed),
                          ("changed", changed)):
            for iid in ids:
                append_ledger({"event": kind, "item_id": iid,
                               "at": now_iso()})
        if added or removed or changed:
            save_json(STATE_PATH,
                      {"items": current, "updated_at": now_iso()})
        if ALERT_PATH.exists():
            ALERT_PATH.unlink()
    return outcome


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init")
    p_init.add_argument("--force", action="store_true")
    p_check = sub.add_parser("check")
    p_check.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.command == "init":
        result = cmd_init(args.force)
    else:
        result = cmd_check(args.dry_run)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
