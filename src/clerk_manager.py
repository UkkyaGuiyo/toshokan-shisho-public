#!/usr/bin/env python3
"""clerk_manager.py — 管理係.

鼓動の脈で起き、登録簿 (registry.tsv) を読み、実経過時間で
「次に動かすべき係」を判定して駆動する。自分では時間を持たない
（鼓動が唯一の起点）。

仕事は3つだけ:
  1. 駆動: 前回実行からの経過時間が間隔以上になった係を実行する
  2. 照合: 登録簿の記載と実態（係ファイルの存在）の食い違いを検出する
  3. 通知: 食い違いや実行失敗があれば旗ファイル (flag) を書く
正常な回は何も知らせない。

使い方:
  python3 clerk_manager.py --once     # 脈を1回読んで処理する
  python3 clerk_manager.py            # 脈ファイルを監視して常駐する
"""
import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_REGISTRY = HERE / "registry.tsv"
DEFAULT_PULSE = HERE / "pulse.json"
DEFAULT_STATE = HERE / "manager_state.json"
DEFAULT_FLAG = HERE / "flags" / "clerk_manager_alert.flag"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_registry(path: Path) -> list:
    entries = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if parts[0] == "name":
            continue
        if len(parts) != 4:
            continue
        name, command, interval, expect = parts
        entries.append({"name": name, "command": command,
                        "interval": int(interval), "expect": expect})
    return entries


def load_state(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"last_run": {}}


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1),
                   encoding="utf-8")
    os.replace(tmp, path)


def command_target_exists(command: str) -> bool:
    """コマンド中の .py ファイルが実在するか（照合用）。"""
    for token in command.split():
        if token.endswith(".py"):
            return (HERE / token).exists()
    return True


def run_due(registry, state, runner=subprocess.run) -> list:
    """期限の来た係を実行し、結果の一覧を返す。"""
    results = []
    now = time.time()
    for entry in registry:
        if entry["expect"] != "active":
            continue
        last = state["last_run"].get(entry["name"], 0)
        if now - last < entry["interval"]:
            results.append({"name": entry["name"], "action": "not_due"})
            continue
        proc = runner(entry["command"], shell=True, cwd=HERE,
                      capture_output=True, text=True, timeout=600)
        state["last_run"][entry["name"]] = now
        results.append({"name": entry["name"], "action": "ran",
                        "returncode": proc.returncode})
    return results


def reconcile(registry) -> list:
    """登録簿と実態の食い違い（登録はあるが実物がない）を返す。"""
    problems = []
    for entry in registry:
        if not command_target_exists(entry["command"]):
            problems.append(
                f"{entry['name']}: registered but its script is missing")
    return problems


def write_flag(flag_path: Path, lines: list) -> None:
    flag_path.parent.mkdir(parents=True, exist_ok=True)
    body = f"[{now_iso()}] clerk manager found problems:\n"
    body += "\n".join(f"- {line}" for line in lines) + "\n"
    tmp = flag_path.with_suffix(".flag.tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, flag_path)


def cycle(registry_path=DEFAULT_REGISTRY, state_path=DEFAULT_STATE,
          flag_path=DEFAULT_FLAG) -> dict:
    registry = load_registry(registry_path)
    state = load_state(state_path)
    results = run_due(registry, state)
    save_state(state_path, state)
    problems = reconcile(registry)
    problems += [f"{r['name']}: run failed (rc={r['returncode']})"
                 for r in results
                 if r["action"] == "ran" and r["returncode"] != 0]
    if problems:
        write_flag(flag_path, problems)
    return {"ran": [r["name"] for r in results if r["action"] == "ran"],
            "problems": problems}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--pulse-file", type=Path, default=DEFAULT_PULSE)
    args = ap.parse_args()
    if args.once:
        print(json.dumps(cycle(), ensure_ascii=False))
        return 0
    last_epoch = 0.0
    while True:
        try:
            pulse = json.loads(args.pulse_file.read_text(encoding="utf-8"))
            epoch = float(pulse["epoch"])
        except Exception:
            epoch = 0.0
        if epoch > last_epoch:
            last_epoch = epoch
            cycle()
        time.sleep(5)


if __name__ == "__main__":
    raise SystemExit(main())
