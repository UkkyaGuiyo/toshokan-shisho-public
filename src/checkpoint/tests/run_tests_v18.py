# -*- coding: utf-8 -*-
"""チェックポイント巡回係 試験 T34-T44 (設計 v1.8 §13 追加試験).

実行: python3 run_tests_v18.py
結果はコンソールと test_results_v18.json に出す。
T34-T41 は巡回係 (CHK-3 / 通知) の試験。T42/T43 は登録側の弁別
(§3.2.1) の試験であり、巡回係に意味判定を求めるものではない。
T44 は登録経路 (窓口) の適合性試験であり、本 lab では巡回側の
前提 (巡回が目録を書き換えないこと) だけを確認し、保留そのものの
検証は窓口ラインの範囲として明示する。
"""
import hashlib
import importlib.util
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fixture_lib import Lab, ckpt, gate_block, cond_pred  # noqa: E402
import checkpoint_model as M  # noqa: E402
import checkpoint_crawler as C  # noqa: E402

RESULTS = []


def record(tid, name, ok, detail=""):
    RESULTS.append({"id": tid, "name": name,
                    "result": "PASS" if ok else "FAIL", "detail": detail})
    print("%s %s %s %s" % (tid, "PASS" if ok else "FAIL", name, detail[:300]))


def finding_types(lab):
    return {f["type"] for f in lab.state()["findings_seen"].values()}


DUE_ROOT = "2030-02-01T23:59:00+09:00"
DUE_PRE = "2030-01-10T23:59:00+09:00"


def deadline_root_chain(chain="CHAIN-T34", root_role="deadline"):
    root_kw = dict(due=DUE_ROOT, lead=30) if root_role == "deadline" else {}
    root = ckpt("R-ROOT", root_role, title="根", chain=chain, root="R-ROOT",
                **root_kw)
    pre = ckpt("R-PRE", "pre_stage", title="前段階", due=DUE_PRE, lead=3,
               chain=chain, succ="R-ROOT", root="R-ROOT")
    return [pre, root]


# ---------------------------------------------------------------------------
# T34: 正当な deadline 根を持つ2記録の鎖 -> CHK-3 適合
# ---------------------------------------------------------------------------
def t34():
    lab = Lab(deadline_root_chain())
    r = lab.patrol("2030-01-05T06:30:00+09:00")
    ok = r["outcome"] == "COMPLETE" and "root_mismatch" not in finding_types(lab)
    record("T34", "deadline 根 (pre_stage -> deadline) は CHK-3 適合", ok,
           "outcome=%s findings=%s" % (r["outcome"], sorted(finding_types(lab))))


# ---------------------------------------------------------------------------
# T35: 従来の goal 根の鎖 -> 回帰なし
# ---------------------------------------------------------------------------
def t35():
    lab = Lab(deadline_root_chain(chain="CHAIN-T35", root_role="goal"))
    r = lab.patrol("2030-01-05T06:30:00+09:00")
    ok = r["outcome"] == "COMPLETE" and "root_mismatch" not in finding_types(lab)
    record("T35", "goal 根の鎖は従来どおり CHK-3 適合", ok,
           "outcome=%s findings=%s" % (r["outcome"], sorted(finding_types(lab))))


# ---------------------------------------------------------------------------
# T36: schedule / gate / pre_stage を根にする鎖 -> root_mismatch
# ---------------------------------------------------------------------------
def t36():
    oks, details = [], []
    for role in ("schedule", "pre_stage"):
        kw = dict(due=DUE_ROOT, lead=3)
        root = ckpt("R-ROOT", role, title="根", chain="CHAIN-T36", root="R-ROOT", **kw)
        pre = ckpt("R-PRE", "pre_stage", title="前段階", due=DUE_PRE, lead=3,
                   chain="CHAIN-T36", succ="R-ROOT", root="R-ROOT")
        lab = Lab([pre, root])
        lab.patrol("2030-01-05T06:30:00+09:00")
        got = "root_mismatch" in finding_types(lab)
        oks.append(got)
        details.append("%s:%s" % (role, got))
    # gate 根: gate ブロック付き
    g = gate_block({"type": "fixed", "at": "2030-01-01T00:00:00+09:00"},
                   period=14, ej="2030-01-15T00:00:00+09:00",
                   started="2030-01-01T00:00:00+09:00",
                   planned_start="2030-01-01T00:00:00+09:00",
                   conditions=[cond_pred("c1", "R-PRE")])
    root = ckpt("R-ROOT", "gate", title="門根", chain="CHAIN-T36", root="R-ROOT",
                gate=g)
    pre = ckpt("R-PRE", "pre_stage", title="前段階", due=DUE_PRE, lead=3,
               chain="CHAIN-T36", succ="R-ROOT", root="R-ROOT")
    lab = Lab([pre, root])
    lab.patrol("2030-01-05T06:30:00+09:00")
    got = "root_mismatch" in finding_types(lab)
    oks.append(got)
    details.append("gate:%s" % got)
    record("T36", "schedule/gate/pre_stage 根は CHK-3 不適合 (root_mismatch)",
           all(oks), "; ".join(details))


# ---------------------------------------------------------------------------
# T37: deadline 根の due_at / lead_days 欠落 -> 登録必須条件で拒否
# ---------------------------------------------------------------------------
def t37():
    no_due = ckpt("R-ROOT", "deadline", title="根", lead=30)
    no_lead = ckpt("R-ROOT", "deadline", title="根", due=DUE_ROOT)
    e1 = M.validate_registration(no_due)
    e2 = M.validate_registration(no_lead)
    ok = any("due_at" in e for e in e1) and any("lead_days" in e for e in e2)
    record("T37", "deadline 根の due_at/lead_days 欠落は登録検証で拒否される",
           ok, "due欠落=%s lead欠落=%s" % (e1, e2))


# ---------------------------------------------------------------------------
# T38: deadline 根の鎖の断絶・循環・分岐を既存規則で検出
# ---------------------------------------------------------------------------
def t38():
    details, oks = [], []
    # (a) 断絶: 後段が存在しない
    pre = ckpt("R-PRE", "pre_stage", title="前段階", due=DUE_PRE, lead=3,
               chain="CHAIN-T38", succ="R-GHOST", root="R-ROOT")
    root = ckpt("R-ROOT", "deadline", title="根", due=DUE_ROOT, lead=30,
                chain="CHAIN-T38", root="R-ROOT")
    lab = Lab([pre, root])
    lab.patrol("2030-01-05T06:30:00+09:00")
    t = finding_types(lab)
    got = bool(t & {"missing_reference", "chain_unreachable", "root_mismatch"})
    oks.append(got); details.append("断絶:%s" % sorted(t))
    # (b) 循環: A -> B -> A (根に届かない)
    a = ckpt("R-A", "pre_stage", title="A", due=DUE_PRE, lead=3,
             chain="CHAIN-T38", succ="R-B", root="R-ROOT")
    b = ckpt("R-B", "pre_stage", title="B", due=DUE_PRE, lead=3,
             chain="CHAIN-T38", succ="R-A", root="R-ROOT")
    root = ckpt("R-ROOT", "deadline", title="根", due=DUE_ROOT, lead=30,
                chain="CHAIN-T38", root="R-ROOT")
    lab = Lab([a, b, root])
    lab.patrol("2030-01-05T06:30:00+09:00")
    t = finding_types(lab)
    got = "cycle" in t
    oks.append(got); details.append("循環:%s" % sorted(t))
    # (c) 分岐: 2つの段階が同じ後段 (根) を指す
    p1 = ckpt("R-P1", "pre_stage", title="P1", due=DUE_PRE, lead=3,
              chain="CHAIN-T38", succ="R-ROOT", root="R-ROOT")
    p2 = ckpt("R-P2", "pre_stage", title="P2", due=DUE_PRE, lead=3,
              chain="CHAIN-T38", succ="R-ROOT", root="R-ROOT")
    root = ckpt("R-ROOT", "deadline", title="根", due=DUE_ROOT, lead=30,
                chain="CHAIN-T38", root="R-ROOT")
    lab = Lab([p1, p2, root])
    lab.patrol("2030-01-05T06:30:00+09:00")
    t = finding_types(lab)
    got = "chain_unreachable" in t
    oks.append(got); details.append("分岐:%s" % sorted(t))
    record("T38", "deadline 根の鎖の断絶・循環・分岐は既存規則で検出される",
           all(oks), "; ".join(details))


# ---------------------------------------------------------------------------
# T39: pending の deadline 根が期限経過 -> 徒過は一度だけ、自動完了しない
# ---------------------------------------------------------------------------
def t39():
    lab = Lab(deadline_root_chain(chain="CHAIN-T39"))
    lab.patrol("2030-02-02T06:30:00+09:00")
    lab.patrol("2030-02-03T06:30:00+09:00")
    overdue = [ev for ev in lab.state()["outbox"].values()
               if ev["record_id"] == "R-ROOT" and ev["event_kind"] == "overdue"]
    # 目録側の lifecycle は巡回では変わらない (自動完了しない)
    with open(lab.catalog_path, encoding="utf-8") as f:
        cat = json.load(f)
    root_rec = [r for r in cat["records"] if r["record_id"] == "R-ROOT"][0]
    ok = len(overdue) == 1 and root_rec["checkpoint"]["lifecycle"] == "pending"
    record("T39", "deadline 根の徒過は一度だけ出て lifecycle は pending のまま",
           ok, "overdue events=%d lifecycle=%s"
           % (len(overdue), root_rec["checkpoint"]["lifecycle"]))


# ---------------------------------------------------------------------------
# T40: deadline 根の完了改訂は他段階へ自動伝播しない (非伝播)
# ---------------------------------------------------------------------------
def t40():
    recs = deadline_root_chain(chain="CHAIN-T40")
    lab = Lab(recs)
    # 配送失敗でイベントを failed に留め、改訂後の再検証対象にする
    lab.patrol("2030-02-02T06:30:00+09:00", transport=C.FailTransport())
    # 根だけを完了へ改訂 (宣言経路の模擬: 目録側の改訂は係の外)
    recs2 = deadline_root_chain(chain="CHAIN-T40")
    for r in recs2:
        if r["record_id"] == "R-ROOT":
            r["checkpoint"]["lifecycle"] = "completed"
    lab.set_records(recs2)
    r = lab.patrol("2030-02-03T06:30:00+09:00")
    with open(lab.catalog_path, encoding="utf-8") as f:
        cat = json.load(f)
    pre_rec = [x for x in cat["records"] if x["record_id"] == "R-PRE"][0]
    ev = lab.event(["R-ROOT", 1, "overdue", DUE_ROOT])
    ok = (pre_rec["checkpoint"]["lifecycle"] == "pending"
          and ev is not None and (ev.get("blocked") or {}).get("mark") == "suppressed")
    record("T40", "根の完了は前段階へ伝播せず、根の徒過イベントは抑止される",
           ok, "pre lifecycle=%s root overdue blocked=%s outcome=%s"
           % (pre_rec["checkpoint"]["lifecycle"],
              ev.get("blocked") if ev else None, r["outcome"]))


# ---------------------------------------------------------------------------
# T41-a: due_at の実質的変更 -> notify/overdue 両版が繰り上がり再武装
# ---------------------------------------------------------------------------
def t41a():
    root = ckpt("R-ROOT", "deadline", title="根", due=DUE_ROOT, lead=30,
                chain="R-ROOT")
    lab = Lab([root])
    lab.patrol("2030-01-02T06:30:00+09:00")  # 旧通知日 (2/1 - 30日)
    ev1 = lab.event(["R-ROOT", 1, "lead_time", DUE_ROOT, 30])
    # due_at を実質変更し、§5.3 どおり両版を繰り上げる改訂
    new_due = "2030-03-01T23:59:00+09:00"
    root2 = ckpt("R-ROOT", "deadline", title="根", due=new_due, lead=30,
                 chain="R-ROOT", nv=2, ov=2)
    lab.set_records([root2])
    lab.patrol("2030-01-30T06:30:00+09:00")  # 新通知日 (3/1 - 30日)
    ev2 = lab.event(["R-ROOT", 2, "lead_time", new_due, 30])
    lab.patrol("2030-03-02T06:30:00+09:00")  # 新期限の徒過
    ev3 = lab.event(["R-ROOT", 2, "overdue", new_due])
    ok = ev1 is not None and ev2 is not None and ev3 is not None
    record("T41-a", "due_at 変更で notify_version/overdue_version とも繰り上がり再武装",
           ok, "old lead=%s new lead(nv=2)=%s new overdue(ov=2)=%s"
           % (ev1 is not None, ev2 is not None, ev3 is not None))


# ---------------------------------------------------------------------------
# T41-b: lead_days のみの変更 -> notify_version のみ繰り上げ (版別照合)
# ---------------------------------------------------------------------------
def t41b():
    root = ckpt("R-ROOT", "deadline", title="根", due=DUE_ROOT, lead=30,
                chain="R-ROOT", nv=1, ov=1)
    lab = Lab([root])
    lab.patrol("2030-02-02T06:30:00+09:00")  # 徒過 (ov=1) を先に成立させる
    ev_overdue_1 = lab.event(["R-ROOT", 1, "overdue", DUE_ROOT])
    # lead_days のみの変更: §5.3 どおり notify_version のみ繰り上げ
    root2 = ckpt("R-ROOT", "deadline", title="根", due=DUE_ROOT, lead=10,
                 chain="R-ROOT", nv=2, ov=1)
    lab.set_records([root2])
    # 新しい通知日 (2/1 - 10日 = 1/22) 以降・期限前に巡回 -> lead_time 再武装
    lab.patrol("2030-01-23T06:30:00+09:00")
    ev_lead_2 = lab.event(["R-ROOT", 2, "lead_time", DUE_ROOT, 10])
    overdue_events = [ev for ev in lab.state()["outbox"].values()
                      if ev["record_id"] == "R-ROOT"
                      and ev["event_kind"] == "overdue"]
    collation = {
        "notify_version": "1 -> 2 (繰り上げ)",
        "overdue_version": "1 -> 1 (維持)",
        "lead_time": "再武装 (nv=2 の新規キー)",
        "overdue": "再武装せず (overdue イベントは ov=1 の1件のみ)",
    }
    ok = (ev_overdue_1 is not None and ev_lead_2 is not None
          and len(overdue_events) == 1
          and overdue_events[0]["key"][1] == 1)
    record("T41-b", "lead_days のみ変更: notify_version のみ繰り上げ、overdue は再武装しない",
           ok, "版別照合=%s" % json.dumps(collation, ensure_ascii=False))


# ---------------------------------------------------------------------------
# T42: 到達状態を持つ終端は deadline 根の例外を適用しない (登録側弁別)
# ---------------------------------------------------------------------------
def t42():
    attainment = {"body_subject": "arrival_point", "needs_judgment": False,
                  "is_future_spec": True, "refers_single_moment": True,
                  "is_chain_root": True, "has_concrete_attainment": True,
                  "in_chain": False, "has_successor_or_referenced": False,
                  "is_temporal_constraint": False, "is_moment_arrival": False}
    constraint = {"body_subject": "arrival_point", "needs_judgment": False,
                  "is_future_spec": True, "refers_single_moment": True,
                  "is_chain_root": True, "has_concrete_attainment": False,
                  "in_chain": True, "has_successor_or_referenced": False,
                  "is_temporal_constraint": True, "is_moment_arrival": False}
    r1 = M.classify_candidate(attainment)
    r2 = M.classify_candidate(constraint)
    ok = r1[1] == "goal" and r2[1] == "deadline"
    record("T42", "到達状態の終端は goal と弁別され例外を適用しない (§3.2.1)",
           ok, "attainment=%s constraint=%s" % (r1, r2))


# ---------------------------------------------------------------------------
# T43: 改訂で例外の根拠が失われれば再判定で例外を維持しない (登録・改訂側)
# ---------------------------------------------------------------------------
def t43():
    # 改訂後の記述 (終端が到達状態に変わった) を再弁別すると goal になる。
    # deadline のままの改訂は提出されない、という登録側の規律の確認。
    revised = {"body_subject": "arrival_point", "needs_judgment": False,
               "is_future_spec": True, "refers_single_moment": True,
               "is_chain_root": True, "has_concrete_attainment": True,
               "in_chain": False, "has_successor_or_referenced": False,
               "is_temporal_constraint": True, "is_moment_arrival": False}
    r = M.classify_candidate(revised)
    ok = r[1] == "goal"
    record("T43", "根拠喪失後の再判定では deadline 例外を維持しない (§3.2.1 再判定)",
           ok, "revised classification=%s" % (r,))


# ---------------------------------------------------------------------------
# T44: U-1 保留 ― 巡回側の前提 (巡回は目録・分類を書き換えない)
# ---------------------------------------------------------------------------
def t44():
    # 登録経路の保留そのものは窓口ラインの検証範囲。本 lab では、
    # 巡回係が役割変更を含むいかなる目録書き換えも行わないこと
    # (保留の判断主体が登録経路だけである前提) を確認する。
    lab = Lab(deadline_root_chain(chain="CHAIN-T44"))
    with open(lab.catalog_path, "rb") as f:
        before = hashlib.sha256(f.read()).hexdigest()
    lab.patrol("2030-02-02T06:30:00+09:00")
    with open(lab.catalog_path, "rb") as f:
        after = hashlib.sha256(f.read()).hexdigest()
    ok = before == after
    record("T44", "巡回は目録・分類を書き換えない (U-1 保留は登録経路のみが担う前提)",
           ok, "catalog sha before==after: %s" % (before == after))


# ---------------------------------------------------------------------------
# AUX-V18: パッケージ検証器 validate_checkpoint との不整合がないこと
# ---------------------------------------------------------------------------
def aux_consistency():
    schema_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                               "..", "..", "library", "phase1", "schema_v2.py")
    spec = importlib.util.spec_from_file_location("prod_schema_v2", schema_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    recs = deadline_root_chain(chain="CHAIN-AUX")
    g = gate_block({"type": "predecessor_completion",
                    "predecessor_record_id": "R-ROOT"},
                   period=14, ej="2030-01-15T00:00:00+09:00",
                   started="2030-01-01T00:00:00+09:00",
                   planned_start="2030-01-01T00:00:00+09:00",
                   conditions=[cond_pred("c1", "R-ROOT")])
    recs.append(ckpt("R-GATE", "gate", title="門", chain="CHAIN-AUX",
                     root="R-ROOT", gate=g))
    problems = []
    for r in recs:
        problems.extend(mod.validate_checkpoint(r, "rec"))
    record("AUX-V18", "fixture はパッケージ検証器 validate_checkpoint と矛盾しない",
           not problems, "problems=%s" % problems[:5])


def main():
    for fn in (t34, t35, t36, t37, t38, t39, t40, t41a, t41b, t42, t43, t44,
               aux_consistency):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            record(fn.__name__.upper(), "exception", False, repr(exc))
    passed = sum(1 for r in RESULTS if r["result"] == "PASS")
    print("== %d/%d PASS ==" % (passed, len(RESULTS)))
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "test_results_v18.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
