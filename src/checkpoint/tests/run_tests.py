# -*- coding: utf-8 -*-
"""チェックポイント巡回係 試験 T1-T33 (設計 §13) + 補助検査.

本版: fixture は 4.0-g1 形式
(classification 軸に record_kind=checkpoint と checkpoint_role を持ち、
body は stored、canonicality は B) で生成する。access は明示値がある
場合だけ access_category として載せ、既定 (通常参照) では字段自体を
置かない (4.0-g1 目録に同フィールドが無いことの再現)。

実行: python3 run_tests.py
結果はコンソールと test_results.json に出す。
クラッシュ系 (T7/T11/T29/T33) と手動再送は CLI をサブプロセスで実行し、
プロセスの死と再起動を実際に経由させる。
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..")
sys.path.insert(0, SRC)
import checkpoint_model as M  # noqa: E402
import checkpoint_crawler as C  # noqa: E402

CRAWLER_PY = os.path.join(SRC, "checkpoint_crawler.py")
RESULTS = []


def record(tid, name, ok, detail=""):
    RESULTS.append({"id": tid, "name": name, "result": "PASS" if ok else "FAIL",
                    "detail": detail})
    print("%s %s %s %s" % (tid, "PASS" if ok else "FAIL", name, detail[:200]))


# ---------------------------------------------------------------------------
# fixture builders
# ---------------------------------------------------------------------------

def ckpt(rid, role, title="対象", state="ACTIVE", access="通常参照", due=None,
         lead=None, lifecycle="pending", nv=1, ov=None, chain=None, succ=None,
         root=None, gate=None, planned=None):
    # overdue_version の既定: gate では null (§3.3)、それ以外では 1
    if ov is None:
        ov = None if role == "gate" else 1
    rec = {
        "record_id": rid,
        "state": state,
        "search": {"title": title, "aliases": []},
        "canonicality": "B",
        "body": {"mode": "stored", "store_locator": "package://store/%s" % rid,
                 "sha256_at_storage": "0" * 64, "revision": 1,
                 "stored_at": "2029-12-13T00:00:00+09:00"},
        "classification": {"axes": {
            "record_kind": {
                "axis_id": "record_kind", "node_id": "checkpoint",
                "parent_node_id": "record",
                "taxonomy_version": "lib-tax-v1-checkpoint",
                "classification_status": "CLASSIFIED",
                "rule_id": "LIB-KIND-CHECKPOINT-001",
                "provenance": "package fixture"},
            "checkpoint_role": {
                "axis_id": "checkpoint_role", "node_id": role,
                "parent_node_id": None,
                "taxonomy_version": "lib-tax-v1-checkpoint",
                "classification_status": "CLASSIFIED",
                "rule_id": "LIB-ROLE-CKPT-%s-001" % role.upper(),
                "provenance": "package fixture"},
        }},
        "checkpoint": {
            "due_at": due, "planned_at": planned, "lead_days": lead,
            "lifecycle": lifecycle, "notify_version": nv,
            "overdue_version": ov, "chain_id": chain or rid,
            "successor_record_id": succ,
            "chain_root_record_id": root or rid, "gate": gate,
        },
    }
    if access != "通常参照":
        # 明示のアクセス分類がある場合だけ載せる (access_of が従う値)。
        rec["access_category"] = access
    return rec


def gate_block(trigger, period=14, ej=None, started=None, planned_start=None,
               conditions=(), cv=1, judgments=()):
    return {
        "start_trigger": trigger,
        "observation_start_planned_at": planned_start,
        "observation_started_at": started,
        "conditions_version": cv,
        "judgments": list(judgments),
        "observation_period_days": period,
        "earliest_judgment_at": ej,
        "conditions": list(conditions),
    }


def cond_count(cid="c_count", metric="missed_detections"):
    return {"condition_id": cid, "kind": "observation_count", "metric": metric,
            "comparator": "eq", "value": 0, "window": "fixed_from_start",
            "subject_record_id": None, "trigger_relation": None,
            "source": {"locator": "package://counts", "note": "synthetic"}}


def cond_pred(cid, subject, relation="same"):
    return {"condition_id": cid, "kind": "predecessor_completed", "metric": None,
            "comparator": None, "value": None, "window": None,
            "subject_record_id": subject, "trigger_relation": relation,
            "source": None}


def cond_attest(cid="c_attest"):
    return {"condition_id": cid, "kind": "attestation", "metric": None,
            "comparator": None, "value": None, "window": None,
            "subject_record_id": None, "trigger_relation": None, "source": None}


class Lab:
    def __init__(self, records, max_attempts=3):
        self.dir = tempfile.mkdtemp(prefix="ckpt_lab_")
        self.catalog_path = os.path.join(self.dir, "catalog.json")
        self.state_dir = os.path.join(self.dir, "state")
        os.makedirs(self.state_dir, exist_ok=True)
        self.mailbox = os.path.join(self.state_dir, "mailbox.jsonl")
        self.set_records(records)
        if max_attempts is not None:
            with open(os.path.join(self.state_dir, "config.json"), "w") as f:
                json.dump({"max_attempts": max_attempts}, f)

    def set_records(self, records):
        with open(self.catalog_path, "w", encoding="utf-8") as f:
            json.dump({"records": records}, f, ensure_ascii=False)

    def patrol(self, now_iso, transport=None):
        now = M.parse_iso(now_iso)
        tp = transport if transport is not None else C.FileTransport(self.mailbox)
        return C.run_patrol(self.catalog_path, self.state_dir, now, tp)

    def cli(self, now_iso, transport="ok", extra=()):
        cmd = [sys.executable, CRAWLER_PY, "--catalog", self.catalog_path,
               "--state-dir", self.state_dir, "--now", now_iso,
               "--transport", transport] + list(extra)
        return subprocess.run(cmd, capture_output=True, text=True)

    def state(self):
        return C.load_state(self.state_dir)

    def mailbox_lines(self):
        if not os.path.exists(self.mailbox):
            return []
        with open(self.mailbox, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]

    def event(self, key):
        return self.state()["outbox"].get(M.key_str(key))


DUE = "2029-12-20T18:00:00+09:00"  # 通知日 (lead 3) = 2029-12-17


def std_deadline(rid="R-DL", **kw):
    args = dict(due=DUE, lead=3)
    args.update(kw)
    return ckpt(rid, "deadline", title="締切X", **args)


# ---------------------------------------------------------------------------
# T1-T10
# ---------------------------------------------------------------------------

def t01():
    subj = ckpt("R-SUB", "pre_stage", title="前提工程", state="STALE",
                due="2029-12-10T09:00:00+09:00", lead=3)
    gate = ckpt("R-G1", "gate", title="門1", gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started="2029-12-01T00:00:00+09:00",
        planned_start="2029-12-01T00:00:00+09:00",
        conditions=[cond_pred("c_pred", "R-SUB", relation="other")]))
    # trigger_relation は start_trigger が fixed のときは起点が無いため null を許す
    # (validate は predecessor_completion 起点がある場合にのみ same 照合する)
    lab = Lab([subj, gate])
    r1 = lab.patrol("2029-12-15T06:30:00+09:00")
    ev_u = lab.event(["R-G1", 1, 1, "conditions_unverified", "2029-12-15T00:00:00+09:00"])
    ok1 = ev_u is not None and ev_u["state"] == "sent" and len(lab.mailbox_lines()) == 1
    subj2 = ckpt("R-SUB", "pre_stage", title="前提工程", state="ACTIVE",
                 due="2029-12-10T09:00:00+09:00", lead=3, lifecycle="completed")
    lab.set_records([subj2, gate])
    lab.patrol("2029-12-16T06:30:00+09:00")
    ev_r = lab.event(["R-G1", 1, 1, "judgment_ready", "2029-12-15T00:00:00+09:00"])
    ok2 = ev_r is not None and ev_r["state"] == "sent" and len(lab.mailbox_lines()) == 2
    record("T1", "未確認通知の後に judgment_ready が改めて通知される", ok1 and ok2,
           "unverified sent=%s, ready sent=%s" % (ok1, ok2))


def t02():
    subj = ckpt("R-SUB", "pre_stage", title="前提工程",
                due="2030-01-10T09:00:00+09:00", lead=3)
    gate = ckpt("R-G2", "gate", title="門2", gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started="2029-12-01T00:00:00+09:00",
        conditions=[cond_pred("c_pred", "R-SUB", relation="other"), cond_count()]))
    lab = Lab([subj, gate])
    lab.patrol("2029-12-15T06:30:00+09:00")
    e1 = lab.event(["R-G2", 1, 1, "gate_not_opened", "2029-12-15T00:00:00+09:00"])
    e2 = lab.event(["R-G2", 1, 1, "conditions_unverified", "2029-12-15T00:00:00+09:00"])
    lines1 = lab.mailbox_lines()
    lab.patrol("2029-12-16T06:30:00+09:00")
    ok = (e1 and e1["state"] == "sent" and e1["named_conditions"] == ["c_pred"]
          and e2 and e2["state"] == "sent" and e2["named_conditions"] == ["c_count"]
          and len(lines1) == 1 and len(lines1[0]["messages"]) == 2
          and len(lab.mailbox_lines()) == 1)
    record("T2", "未達と未確認が同時に存在し、それぞれ一度ずつ通知される", bool(ok))


def t03():
    subj = ckpt("R-SUB", "pre_stage", title="前提工程",
                due="2029-12-10T09:00:00+09:00", lead=3, lifecycle="completed")
    g1 = ckpt("R-G3", "gate", title="門3", gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started="2029-12-01T00:00:00+09:00",
        conditions=[cond_pred("c_pred", "R-SUB", relation="other")], cv=1))
    lab = Lab([subj, g1])
    lab.patrol("2029-12-15T06:30:00+09:00")
    g2 = ckpt("R-G3", "gate", title="門3", nv=2, gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started="2029-12-01T00:00:00+09:00",
        conditions=[cond_pred("c_pred", "R-SUB", relation="other")], cv=2))
    lab.set_records([subj, g2])
    lab.patrol("2029-12-16T06:30:00+09:00")
    e2 = lab.event(["R-G3", 2, 2, "judgment_ready", "2029-12-15T00:00:00+09:00"])
    ok = e2 is not None and e2["state"] == "sent" and len(lab.mailbox_lines()) == 2
    record("T3", "conditions_version の繰り上げで同じ判定日時でも再通知される", bool(ok))


def t04():
    pred = ckpt("R-PRED", "pre_stage", title="前段",
                due="2030-01-10T09:00:00+09:00", lead=3)
    gate = ckpt("R-G4", "gate", title="門4", gate=gate_block(
        {"type": "predecessor_completion", "predecessor_record_id": "R-PRED"},
        period=14, ej=None, started=None, planned_start=None,
        conditions=[cond_pred("c_pred", "R-PRED")]))
    lab = Lab([pred, gate])
    r = lab.patrol("2029-12-15T06:30:00+09:00")
    ok = (len(lab.state()["outbox"]) == 0 and lab.mailbox_lines() == []
          and r["new_findings"] == [])
    record("T4", "前段が完了する前の門は通知されない (未開始の門の沈黙)", ok)


def t05():
    pred = ckpt("R-PRED", "pre_stage", title="前段",
                due="2029-12-10T09:00:00+09:00", lead=3)
    gate = ckpt("R-G5", "gate", title="門5", gate=gate_block(
        {"type": "predecessor_completion", "predecessor_record_id": "R-PRED"},
        period=14, ej=None, started=None, planned_start=None,
        conditions=[cond_pred("c_pred", "R-PRED")]))
    lab = Lab([pred, gate])
    pred_done = ckpt("R-PRED", "pre_stage", title="前段",
                     due="2029-12-10T09:00:00+09:00", lead=3, lifecycle="completed")
    lab.set_records([pred_done, gate])
    r = lab.patrol("2029-12-11T06:30:00+09:00")
    finding_ok = any(f["type"] == "predecessor_mismatch" for f in r["new_findings"])
    # 当個体の改訂 (§4.4): 完了日時を開始に、開始+期間を最短判定日に値として書く
    started = "2029-12-10T09:00:00+09:00"
    ej = "2029-12-24T09:00:00+09:00"  # 開始 + 14日
    gate2 = ckpt("R-G5", "gate", title="門5", gate=gate_block(
        {"type": "predecessor_completion", "predecessor_record_id": "R-PRED"},
        period=14, ej=ej, started=started, planned_start=started,
        conditions=[cond_pred("c_pred", "R-PRED")]))
    lab.set_records([pred_done, gate2])
    lab.patrol("2029-12-25T06:30:00+09:00")
    ev = lab.event(["R-G5", 1, 1, "judgment_ready", ej])
    ok = finding_ok and ev is not None and ev["state"] == "sent"
    record("T5", "前段の完了後に後段の開始日時が正しく設定され判定可能になる", ok,
           "mismatch finding=%s, ready=%s" % (finding_ok, ev is not None))


def t06():
    pred = ckpt("R-PRED", "pre_stage", title="前段",
                due="2029-12-10T09:00:00+09:00", lead=3, lifecycle="cancelled")
    gate = ckpt("R-G6", "gate", title="門6", gate=gate_block(
        {"type": "predecessor_completion", "predecessor_record_id": "R-PRED"},
        period=14, ej=None, started=None, planned_start=None,
        conditions=[cond_pred("c_pred", "R-PRED")]))
    lab = Lab([pred, gate])
    r = lab.patrol("2029-12-15T06:30:00+09:00")
    ok = (any(f["type"] == "cancelled_reference" for f in r["new_findings"])
          and len(lab.state()["outbox"]) == 0 and lab.mailbox_lines() == [])
    record("T6", "前段の取消後に後段は開始されず cancelled_reference になる", ok)


def t07():
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    p1 = lab.cli("2029-12-17T06:30:00+09:00", transport="crash_after_send")
    ok_crash = p1.returncode == 70 and len(lab.mailbox_lines()) == 1
    ev = lab.event(key)
    ok_attempting = ev is not None and ev["state"] == "attempting"
    lab.cli("2029-12-17T07:00:00+09:00", transport="ok")
    ev = lab.event(key)
    ok_unknown = (ev["state"] == "outcome_unknown" and len(lab.mailbox_lines()) == 1
                  and ev["attempts"][0]["result"] == "outcome_unknown")
    p3 = lab.cli("2029-12-17T08:00:00+09:00", transport="ok",
                 extra=("--manual-resend", M.key_str(key)))
    ev = lab.event(key)
    lines = lab.mailbox_lines()
    ok_resend = (ev["state"] == "sent" and len(lines) == 2
                 and lines[0]["events"] == lines[1]["events"] == [M.key_str(key)])
    record("T7", "送信直後の停止でも同一イベントとして識別可能に収まる",
           ok_crash and ok_attempting and ok_unknown and ok_resend,
           "crash=%s attempting=%s unknown=%s resend=%s"
           % (ok_crash, ok_attempting, ok_unknown, ok_resend))


def t08():
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    occ = os.path.join(lab.dir, "occurrence.json")
    with open(occ, "w") as f:
        json.dump({"event_keys": [key]}, f)
    now = M.parse_iso("2029-12-17T06:30:00+09:00")
    C.run_patrol(lab.catalog_path, lab.state_dir, now,
                 C.FileTransport(lab.mailbox), occurrence_path=occ)
    st = lab.state()
    ok = (lab.mailbox_lines() == []
          and any(d["kind"] == "individually_notified" for d in st["deliveries"]))
    record("T8", "個別通知と束ね通知の重複は機械照合で束ねから落とす", ok)


def t09():
    stale = std_deadline("R-ST", state="STALE")
    missing = std_deadline("R-MI", state="MISSING")
    lab = Lab([stale, missing])
    r = lab.patrol("2029-12-17T06:30:00+09:00")
    types = {f["type"] for f in r["new_findings"]}
    ok = (lab.mailbox_lines() == [] and len(lab.state()["outbox"]) == 0
          and "stale_record" in types and "missing_record" in types)
    record("T9", "STALE は所見になり通常通知から外れ、MISSING は通知されない", ok)


def t10():
    lab = Lab([std_deadline()])
    lab.patrol("2029-12-17T22:00:00+09:00")  # 時間帯外の復旧
    ok_held = lab.mailbox_lines() == [] and len(lab.state()["outbox"]) == 1
    lab.patrol("2029-12-18T06:30:00+09:00")  # 翌 06:30 の日次巡回
    lines = lab.mailbox_lines()
    ok_sent = (len(lines) == 1 and any("遅延" in m for m in lines[0]["messages"]))
    record("T10", "21:30 以降の復旧は翌 06:30 に乗り、遅延と明示される",
           ok_held and ok_sent)


# ---------------------------------------------------------------------------
# T11-T22
# ---------------------------------------------------------------------------

def t11():
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    p1 = lab.cli("2029-12-17T06:30:00+09:00", transport="crash_before_send")
    ok_crash = p1.returncode == 70 and lab.mailbox_lines() == []
    lab.cli("2029-12-17T07:00:00+09:00", transport="ok")
    ev = lab.event(key)
    ok = (ok_crash and ev is not None and ev["state"] == "outcome_unknown"
          and ev["attempts"][0]["result"] == "outcome_unknown"
          and lab.mailbox_lines() == [])
    record("T11", "試行記録の保存直後・送信前の停止は未配送を成功扱いしない", ok)


def t12():
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    lab.patrol("2029-12-17T06:30:00+09:00", transport=C.FailTransport())
    ev = lab.event(key)
    ok_failed = ev is not None and ev["state"] == "failed"
    done = std_deadline(nv=2, ov=2, lifecycle="completed")
    lab.set_records([done])
    lab.patrol("2029-12-18T06:30:00+09:00")
    ev = lab.event(key)
    ok = (ok_failed and ev["blocked"] and ev["blocked"]["mark"] == "suppressed"
          and lab.mailbox_lines() == [])
    record("T12", "失敗イベントの再送前に記録が完了したら再送しない (suppressed)", ok)


def t13():
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    lab.patrol("2029-12-17T06:30:00+09:00", transport=C.FailTransport())
    lab.set_records([std_deadline(access="禁止")])
    lab.patrol("2029-12-18T06:30:00+09:00")
    ev = lab.event(key)
    ok = (ev is not None and ev["blocked"] and ev["blocked"]["mark"] == "forbidden"
          and lab.mailbox_lines() == [])
    record("T13", "再送前にアクセス許可が取り消されたら配送しない (forbidden)", ok)


def t14():
    gate = ckpt("R-G14", "gate", title="門14", gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started=None,
        planned_start="2029-12-01T00:00:00+09:00",
        conditions=[cond_count()]))
    lab = Lab([gate])
    lab.patrol("2029-12-15T06:30:00+09:00")
    kinds = {ev["event_kind"] for ev in lab.state()["outbox"].values()}
    lab.patrol("2029-12-16T06:30:00+09:00")
    ok = (kinds == {"observation_start_unconfirmed"}
          and len(lab.mailbox_lines()) == 1)
    record("T14", "観測開始実績なしで最短判定日に達しても判定可能通知を出さない", ok)


def t15():
    lab = Lab([std_deadline()])
    r = lab.patrol("2029-12-17T06:30:00+09:00")
    ok = r["new_findings"] == [] and len(lab.mailbox_lines()) == 1
    record("T15", "単独の締切に CHK-3 を適用しても root_mismatch を出さない", ok)


def t16():
    a_due, b_due = "2029-12-25T23:59:00+09:00", "2029-12-28T23:59:00+09:00"
    lab = Lab([std_deadline(due=a_due)])
    lab.patrol("2029-12-22T06:30:00+09:00")
    k1 = M.key_str(["R-DL", 1, "lead_time", a_due, 3])
    lab.set_records([std_deadline(due=b_due, nv=2, ov=2)])
    lab.patrol("2029-12-25T06:30:00+09:00")
    k2 = M.key_str(["R-DL", 2, "lead_time", b_due, 3])
    lab.set_records([std_deadline(due=a_due, nv=3, ov=3)])
    lab.patrol("2029-12-25T07:00:00+09:00")
    k3 = M.key_str(["R-DL", 3, "lead_time", a_due, 3])
    sent_keys = [l["events"][0] for l in lab.mailbox_lines()]
    ok = sent_keys == [k1, k2, k3] and len({k1, k2, k3}) == 3
    record("T16", "日時変更 A->B->A は notify_version で再武装する", ok,
           "keys=%s" % (sent_keys,))


def t17():
    subj = ckpt("R-SUB", "pre_stage", title="前提工程",
                due="2029-12-10T09:00:00+09:00", lead=3, lifecycle="completed")
    judgment = {"judged_at": "2029-12-15T10:00:00+09:00", "judge": "operator",
                "outcome": "not_passed", "note_ref": "package://judgment1",
                "conditions_version": 1}
    g1 = ckpt("R-G17", "gate", title="門17", gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started="2029-12-01T00:00:00+09:00",
        conditions=[cond_pred("c_pred", "R-SUB", relation="other")],
        cv=1, judgments=[judgment]))
    lab = Lab([subj, g1])
    lab.patrol("2029-12-15T06:30:00+09:00")
    g2 = ckpt("R-G17", "gate", title="門17", nv=2, gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started="2029-12-01T00:00:00+09:00",
        conditions=[cond_pred("c_pred", "R-SUB", relation="other")],
        cv=2, judgments=[judgment]))
    lab.set_records([subj, g2])
    lab.patrol("2029-12-16T06:30:00+09:00")
    ev1 = lab.event(["R-G17", 1, 1, "judgment_ready", "2029-12-15T00:00:00+09:00"])
    ev2 = lab.event(["R-G17", 2, 2, "judgment_ready", "2029-12-15T00:00:00+09:00"])
    ok = (ev1 is not None and ev1["state"] == "sent"
          and ev2 is not None and ev2["state"] == "sent"
          and ev1["key_str"] != ev2["key_str"]
          and len(lab.mailbox_lines()) == 2)
    record("T17", "条件版1の判定後に条件版2へ変えても版2を判定済みと扱わない", ok)


def t18():
    # 件数の出所ファイルが実際に読める形で存在しても、D9 の間は未確認のまま。
    gate = ckpt("R-G18", "gate", title="門18", gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started="2029-12-01T00:00:00+09:00",
        conditions=[cond_count()]))
    lab = Lab([gate])
    with open(os.path.join(lab.dir, "counts.json"), "w") as f:
        json.dump({"missed_detections": 0, "false_detections": 0}, f)
    lab.patrol("2029-12-15T06:30:00+09:00")
    kinds = {ev["event_kind"] for ev in lab.state()["outbox"].values()}
    ok = kinds == {"conditions_unverified"} and len(lab.mailbox_lines()) == 1
    record("T18", "D9 の引き上げ条件があっても Q7 未承認なら件数条件は未確認のまま", ok)


def t19():
    hook_path = os.path.join(HERE, "..", "hook", "checkpoint_crawler_watch.json")
    with open(hook_path, encoding="utf-8") as f:
        hook = json.load(f)
    lab = Lab([std_deadline()])
    p = lab.cli("2029-12-17T06:30:00+09:00", transport="ok")
    cli_json_ok = False
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
        cli_json_ok = out.get("outcome") == "COMPLETE"
    except Exception:
        cli_json_ok = False
    lines = lab.mailbox_lines()
    ok = (hook.get("delivery", {}).get("surface") == "main"
                    and cli_json_ok and len(lines) == 1
          and lines[0].get("surface") == "main")
    record("T19", "主チャネルへの通知配送路 (surface: main) を確認する", ok,
           "hook surface=main, payload surface=main"
           " / SCOPE: lab-verified route definition + payload contract only;"
           " live arrival at main is UNVERIFIED (production gate item)")


def t20():
    lab = Lab([std_deadline()])
    lab.patrol("2029-12-17T06:30:00+09:00")
    lab.patrol("2029-12-21T06:30:00+09:00")
    lab.patrol("2029-12-22T06:30:00+09:00")
    lines = lab.mailbox_lines()
    kinds = [ev["event_kind"] for ev in lab.state()["outbox"].values()]
    ok = (len(lines) == 2 and sorted(kinds) == ["lead_time", "overdue"]
          and any("期限を過ぎています。完了が記録されていません" in m
                  for m in lines[1]["messages"])
          and any("事前通知を送信した件" in m for m in lines[1]["messages"]))
    record("T20", "事前通知と徒過通知は別キーで双方一度ずつ、併記つきで出る", ok)


def t21():
    # (a) failed は再検証を通して再試行される
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    lab.patrol("2029-12-17T06:30:00+09:00", transport=C.FailTransport())
    lab.patrol("2029-12-18T06:30:00+09:00")
    ev = lab.event(key)
    ok_a = (ev["state"] == "sent"
            and [a["result"] for a in ev["attempts"]] == ["failed", "sent"])
    # (b) outcome_unknown は自動再送されない
    lab2 = Lab([std_deadline()])
    lab2.cli("2029-12-17T06:30:00+09:00", transport="crash_after_send")
    lab2.patrol("2029-12-18T06:30:00+09:00")
    lab2.patrol("2029-12-19T06:30:00+09:00")
    ev2 = lab2.event(key)
    ok_b = (ev2["state"] == "outcome_unknown" and len(lab2.mailbox_lines()) == 1)
    # (c) failed のイベントにも再検証が適用される (完了で suppressed)
    lab3 = Lab([std_deadline()])
    lab3.patrol("2029-12-17T06:30:00+09:00", transport=C.FailTransport())
    ev3 = lab3.event(key)
    was_failed = ev3["state"] == "failed"
    lab3.set_records([std_deadline(nv=2, ov=2, lifecycle="completed")])
    lab3.patrol("2029-12-18T06:30:00+09:00")
    ev3 = lab3.event(key)
    ok_c = (was_failed and ev3["blocked"] and ev3["blocked"]["mark"] == "suppressed"
            and lab3.mailbox_lines() == [])
    record("T21", "failed と成否不明の再試行は状態に応じて扱われる",
           ok_a and ok_b and ok_c, "a=%s b=%s c=%s" % (ok_a, ok_b, ok_c))


def t22():
    sched = ckpt("R-SC", "schedule", title="予定X",
                 due="2029-12-20T10:00:00+09:00", lead=1)
    lab = Lab([sched])
    lab.patrol("2029-12-19T06:30:00+09:00")
    lab.patrol("2029-12-21T06:30:00+09:00")
    kinds = [ev["event_kind"] for ev in lab.state()["outbox"].values()]
    ok = kinds == ["lead_time"] and len(lab.mailbox_lines()) == 1
    record("T22", "schedule の時刻経過を徒過と誤判定しない", ok)


# ---------------------------------------------------------------------------
# T23-T33
# ---------------------------------------------------------------------------

def t23():
    a = ckpt("R-A", "pre_stage", title="段階A", due="2029-12-10T09:00:00+09:00",
             lead=3, chain="CH1", succ="R-B", root="R-G")
    b = ckpt("R-B", "pre_stage", title="段階B", due="2029-12-15T09:00:00+09:00",
             lead=3, chain="CH1", succ=None, root="R-G")
    g = ckpt("R-G", "goal", title="目標", due="2030-01-10T09:00:00+09:00",
             lead=7, chain="CH1", succ=None, root="R-G")
    lab = Lab([a, b, g])
    r = lab.patrol("2029-12-05T06:30:00+09:00")
    ok = any(f["type"] == "chain_unreachable" and f["record_id"] == "R-A"
             for f in r["new_findings"])
    record("T23", "successor 経路が断絶した鎖を CHK-3 の歩行で検出する", ok)


def t24():
    gate = ckpt("R-G24", "gate", title="門24", gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-15T00:00:00+09:00", started=None,
        planned_start="2029-12-01T00:00:00+09:00",
        conditions=[cond_pred("c_pred", "R-SUB", relation="other")]))
    subj = ckpt("R-SUB", "pre_stage", title="前提工程",
                due="2029-12-10T09:00:00+09:00", lead=3, lifecycle="completed")
    lab = Lab([subj, gate])
    lab.patrol("2029-12-15T06:30:00+09:00")
    lab.patrol("2029-12-16T06:30:00+09:00")
    ok_once = len(lab.mailbox_lines()) == 1
    # 開始実績が適法な改訂で記録され、最短判定日も組み直される
    gate2 = ckpt("R-G24", "gate", title="門24", nv=2, gate=gate_block(
        {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
        ej="2029-12-20T00:00:00+09:00", started="2029-12-06T00:00:00+09:00",
        planned_start="2029-12-01T00:00:00+09:00",
        conditions=[cond_pred("c_pred", "R-SUB", relation="other")], cv=2))
    lab.set_records([subj, gate2])
    lab.patrol("2029-12-20T06:30:00+09:00")
    ev = lab.event(["R-G24", 2, 2, "judgment_ready", "2029-12-20T00:00:00+09:00"])
    ok = ok_once and ev is not None and ev["state"] == "sent"
    record("T24", "開始実績未記録の門は専用種別で一度だけ知らせ、後を抑止しない", ok)


def t25():
    lab = Lab([std_deadline(access="UNKNOWN")])
    r = lab.patrol("2029-12-17T06:30:00+09:00")
    ok_a = (lab.mailbox_lines() == []
            and any(f["type"] == "access_unverified" for f in r["new_findings"]))
    lab2 = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    lab2.patrol("2029-12-17T22:00:00+09:00")  # 時間帯外: pending のまま
    lab2.set_records([std_deadline(access="UNKNOWN")])
    lab2.patrol("2029-12-18T06:30:00+09:00")
    ev = lab2.event(key)
    ok_b = (ev is not None and ev["blocked"]
            and ev["blocked"]["mark"] == "held_unverified"
            and lab2.mailbox_lines() == [])
    record("T25", "アクセス許可 UNKNOWN を FORBIDDEN と混同せず通知を止める",
           ok_a and ok_b, "a=%s b=%s" % (ok_a, ok_b))


def t26():
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]

    class ReviseThenDeliver:
        def __init__(self, inner):
            self.inner = inner

        def deliver(self, payload):
            # 再検証の直後・引き渡しの前に、記録が適法な改訂で変わる競合を再現
            lab.set_records([std_deadline(nv=2, ov=2, lifecycle="completed")])
            self.inner.deliver(payload)

    lab.patrol("2029-12-17T06:30:00+09:00",
               transport=ReviseThenDeliver(C.FileTransport(lab.mailbox)))
    ok_delivered = len(lab.mailbox_lines()) == 1  # 検証時点の状態に基づく配送
    lab.patrol("2029-12-18T06:30:00+09:00")
    ev = lab.event(key)
    ok_next = len(lab.mailbox_lines()) == 1 and ev["state"] == "sent"
    record("T26", "送信直前の記録改訂は検証時点を確定時点とする競合処理に従う",
           ok_delivered and ok_next)


def t27():
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    lab.patrol("2029-12-17T06:30:00+09:00", transport=C.FailTransport())
    lab.patrol("2029-12-21T06:30:00+09:00")
    ev = lab.event(key)
    lines = lab.mailbox_lines()
    ok = (ev["blocked"] and ev["blocked"]["mark"] == "suppressed"
          and len(lines) == 1
          and any("期限を過ぎています" in m for m in lines[0]["messages"]))
    record("T27", "failed の lead_time が期限経過後に残っても overdue へ移行する", ok)


def t28():
    sched = ckpt("R-SC", "schedule", title="予定X",
                 due="2029-12-20T10:00:00+09:00", lead=1)
    lab = Lab([sched])
    key = ["R-SC", 1, "lead_time", "2029-12-20T10:00:00+09:00", 1]
    lab.patrol("2029-12-19T06:30:00+09:00", transport=C.FailTransport())
    lab.patrol("2029-12-21T06:30:00+09:00")
    ev = lab.event(key)
    kinds = [e["event_kind"] for e in lab.state()["outbox"].values()]
    ok = (lab.mailbox_lines() == [] and kinds == ["lead_time"]
          and ev["blocked"] and ev["blocked"]["mark"] == "suppressed")
    record("T28", "schedule の lead_time が到来後も残存しても事前通知も徒過も出さない", ok)


def t29():
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    lab.cli("2029-12-17T06:30:00+09:00", transport="fail")
    ev = lab.event(key)
    ok1 = ev["state"] == "failed" and len(ev["attempts"]) == 1
    p = lab.cli("2029-12-18T06:30:00+09:00", transport="ok",
                extra=("--manual-resend", M.key_str(key)))
    try:
        resend_out = json.loads(p.stdout.strip().splitlines()[-1])
        ok0 = resend_out.get("ok") is True and resend_out.get("result") == "sent"
    except Exception:
        ok0 = False
    # 手動再送の試行開始直後にプロセスが死ぬ形にするため crash を使う
    lab2 = Lab([std_deadline()])
    lab2.cli("2029-12-17T06:30:00+09:00", transport="fail")
    lab2.cli("2029-12-18T06:30:00+09:00", transport="crash_before_send",
             extra=("--manual-resend", M.key_str(key)))
    ev2 = lab2.event(key)
    ok_mid = ev2["state"] == "attempting" and len(ev2["attempts"]) == 2
    lab2.cli("2029-12-19T06:30:00+09:00", transport="ok")
    ev2 = lab2.event(key)
    results = [a["result"] for a in ev2["attempts"]]
    ok = (ok0 and ok1 and ok_mid and ev2["state"] == "outcome_unknown"
          and results == ["failed", "outcome_unknown"])
    record("T29", "再試行中の停止でも失敗履歴を保持し現在の試行を成否不明と識別する",
           ok, "results=%s" % (results,))


def t30():
    base = {"body_subject": "arrival_point", "is_future_spec": True,
            "refers_single_moment": False, "needs_judgment": False,
            "has_concrete_attainment": True, "is_chain_root": True,
            "in_chain": True, "has_successor_or_referenced": True,
            "is_temporal_constraint": False, "is_moment_arrival": False}
    r1 = M.classify_candidate(base)                       # 具体的な鎖の根 -> goal
    r2 = M.classify_candidate(dict(base, has_concrete_attainment=False))  # アンカー
    r3 = M.classify_candidate(dict(base, is_future_spec=False))           # 過去の記録
    r4 = M.classify_candidate(dict(base, body_subject="context"))         # 経緯が主体
    r5 = M.classify_candidate(dict(base, needs_judgment=True,
                                   has_concrete_attainment=False,
                                   is_chain_root=False))                  # 門
    ok = (r1 == (True, "goal", r1[2]) and r2[0] is False and r3[0] is False
          and r4[0] is False and r5[0] is True and r5[1] == "gate")
    record("T30", "日付なし goal の分類で具体的な鎖の根とアンカーを区別できる", ok,
           "root=%s anchor=%s" % (r1[:2], r2[:2]))


def t31():
    # 行動レベルで確認する: lead_days のみの変更 (nv 繰り上げ) で lead_time が
    # 新しいキーで再武装して実際に届き、overdue は再武装しない。
    lab = Lab([std_deadline()])
    lab.patrol("2029-12-17T06:30:00+09:00")
    ok_a = len(lab.mailbox_lines()) == 1
    rec_before = std_deadline()
    rec_after = std_deadline(lead=5, nv=2)  # lead_days のみ変更: ov は不変
    key_change_ok = (M.overdue_key(rec_before) == M.overdue_key(rec_after)
                     and M.lead_time_key(rec_before) != M.lead_time_key(rec_after))
    lab.set_records([rec_after])
    lab.patrol("2029-12-17T07:30:00+09:00")  # 通知日は 12-15 へ前倒し済み
    lines = lab.mailbox_lines()
    new_key = M.key_str(M.lead_time_key(rec_after))
    ok_b = len(lines) == 2 and new_key in lines[1]["events"]
    lab.patrol("2029-12-21T06:30:00+09:00")  # overdue は一度だけ出る
    lab.patrol("2029-12-22T06:30:00+09:00")
    lines = lab.mailbox_lines()
    overdue_lines = [l for l in lines if any("overdue" in e for e in l["events"])]
    ok_c = len(lines) == 3 and len(overdue_lines) == 1
    ok = ok_a and key_change_ok and ok_b and ok_c
    record("T31", "lead_days のみの変更では lead_time だけが再武装し overdue はしない", ok)


def t32():
    lab = Lab([std_deadline()], max_attempts=3)
    key = ["R-DL", 1, "lead_time", DUE, 3]
    lab.patrol("2029-12-17T06:30:00+09:00", transport=C.FailTransport())
    ev = lab.event(key)
    ok1 = ev["state"] == "failed" and len(ev["attempts"]) == 1
    lab.patrol("2029-12-18T06:30:00+09:00", transport=C.FailTransport())
    ev = lab.event(key)
    ok2 = ev["state"] == "failed" and len(ev["attempts"]) == 2
    r3 = lab.patrol("2029-12-19T06:30:00+09:00", transport=C.FailTransport())
    ev = lab.event(key)
    ok3 = (ev["state"] == "exhausted" and len(ev["attempts"]) == 3
           and any(f["type"] == "exhausted" for f in r3["new_findings"]))
    lab.patrol("2029-12-20T06:30:00+09:00", transport=C.FailTransport())
    ev = lab.event(key)
    ok4 = len(ev["attempts"]) == 3  # 以後は自動試行しない
    p = lab.cli("2029-12-20T07:00:00+09:00", transport="ok",
                extra=("--manual-resend", M.key_str(key)))
    ev = lab.event(key)
    ok5 = ev["state"] == "sent" and len(ev["attempts"]) == 4
    record("T32", "再試行上限の境界 (上限-1 で再試行可、上限で exhausted)",
           ok1 and ok2 and ok3 and ok4 and ok5,
           "1=%s 2=%s 3=%s 4=%s manual=%s" % (ok1, ok2, ok3, ok4, ok5))


def t33():
    lab = Lab([std_deadline()], max_attempts=3)
    key = ["R-DL", 1, "lead_time", DUE, 3]
    ks = M.key_str(key)
    lab.cli("2029-12-17T06:30:00+09:00", transport="crash_after_send")
    lab.cli("2029-12-17T07:00:00+09:00", transport="ok")  # outcome_unknown, count=1
    lab.cli("2029-12-17T08:00:00+09:00", transport="fail",
            extra=("--manual-resend", ks))                # attempt2 failed, count=2
    ev = lab.event(key)
    ok_mid = ev["state"] == "failed" and len(ev["attempts"]) == 2
    lab.cli("2029-12-17T09:00:00+09:00", transport="crash_after_send",
            extra=("--manual-resend", ks))                # attempt3 開始直後に死ぬ
    lab.cli("2029-12-17T10:00:00+09:00", transport="ok")  # outcome_unknown, count=3
    lab.cli("2029-12-17T11:00:00+09:00", transport="fail",
            extra=("--manual-resend", ks))                # attempt4 failed, count=4 >= 3
    ev = lab.event(key)
    exhausted_findings = [v for v in lab.state()["findings_seen"].values()
                          if v["type"] == "exhausted"]
    ok = (ok_mid and ev["state"] == "exhausted" and len(ev["attempts"]) == 4
          and len(exhausted_findings) == 1)
    record("T33", "手動再送で上限を超えて failed になると exhausted へ遷移する", ok,
           "state=%s attempts=%d findings=%d"
           % (ev["state"], len(ev["attempts"]), len(exhausted_findings)))


def t_aux_config():
    lab = Lab([std_deadline()], max_attempts=None)  # 設定ファイルなし
    r = lab.patrol("2029-12-17T06:30:00+09:00")
    ok_missing = (r["outcome"] == "BLOCKED" and len(lab.state()["outbox"]) == 0)
    lab2 = Lab([std_deadline()], max_attempts=0)
    r2 = lab2.patrol("2029-12-17T06:30:00+09:00")
    ok_zero = (r2["outcome"] == "BLOCKED"
               and any(f["type"] == "config_invalid" for f in r2["new_findings"]))
    record("AUX", "max_attempts 未設定/不正は Fail Closed (設計 §5.2, design-review 条件2の型)",
           ok_missing and ok_zero)


def t_aux_registration():
    good = std_deadline()
    ok_good = M.validate_registration(good) == []
    bad_lead = std_deadline(lead=None)
    ok_bad1 = M.validate_registration(bad_lead) != []
    gate = ckpt("R-GB", "gate", title="門B", gate=gate_block(
        {"type": "predecessor_completion", "predecessor_record_id": "R-P1"},
        conditions=[cond_pred("c1", "R-P2")]))  # same なのに subject が起点と違う
    ok_bad2 = M.validate_registration(gate) != []
    record("AUX2", "登録検証条件 (§3.3/§3.5): 必須欠落と前段不一致を書き込み時に拒否",
           ok_good and ok_bad1 and ok_bad2)


def t_aux_malformed():
    # 再ゲート F1 の回帰: 登録不正な型付きデータ (lead_days 欠落 / due_at 不正) が
    # 目録に混ざっても、巡回は例外で死なず BLOCKED で収まり (Fail Closed)、
    # 他の記録の通知も巻き添えにせず、最終行 JSON の契約を守る。
    shapes = [std_deadline(lead=None),
              std_deadline(due="not-a-date"),
              ckpt("R-GL", "goal", title="目標", due=DUE, lead=None)]
    ok_all = True
    details = []
    for rec in shapes:
        lab = Lab([rec])
        try:
            r = lab.patrol("2029-12-17T06:30:00+09:00")
            good = (r["outcome"] == "BLOCKED" and lab.mailbox_lines() == [])
            details.append("%s->%s" % (rec["record_id"], r["outcome"]))
        except Exception as exc:
            good = False
            details.append("%s->RAISED %s" % (rec["record_id"], type(exc).__name__))
        ok_all = ok_all and good
    lab = Lab(shapes)
    p = lab.cli("2029-12-17T06:30:00+09:00", transport="ok")
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
        ok_cli = out.get("outcome") == "BLOCKED" and lab.mailbox_lines() == []
    except Exception:
        ok_cli = False
    record("AUX3", "型不正データでも巡回は例外死せず BLOCKED で収まる (再ゲート F1 回帰)",
           ok_all and ok_cli, "; ".join(details))


def t_aux_gate_shapes_r301():
    # design-review R1 の回帰: the external reviewer が実測した異常形状9件すべてについて、巡回は
    # 例外で死なず・黙殺せず・誤った judgment_ready を出さず、BLOCKED で収まる。
    def gate_rec(**gkw):
        args = dict(trigger={"type": "fixed", "at": "2029-12-01T00:00:00+09:00"},
                    period=14, ej="2029-12-15T00:00:00+09:00",
                    started="2029-12-01T00:00:00+09:00",
                    conditions=[cond_count()])
        args.update(gkw)
        return ckpt("R-GS", "gate", title="門S", gate=gate_block(**args))

    def s_nv_missing():
        r = std_deadline()
        del r["checkpoint"]["notify_version"]
        return r, "2029-12-17T06:30:00+09:00"

    def s_ov_missing():
        r = std_deadline()
        del r["checkpoint"]["overdue_version"]
        return r, "2029-12-17T06:30:00+09:00"

    def s_cv_missing():
        r = gate_rec()
        del r["checkpoint"]["gate"]["conditions_version"]
        return r, "2029-12-15T06:30:00+09:00"

    def s_search_string():
        r = std_deadline()
        r["search"] = "対象は文字列"
        return r, "2029-12-17T06:30:00+09:00"

    def s_due_missing():
        return std_deadline(due=None), "2029-12-17T06:30:00+09:00"

    def s_conditions_empty():
        return gate_rec(conditions=[]), "2029-12-15T06:30:00+09:00"

    def s_ej_missing():
        return gate_rec(ej=None), "2029-12-15T06:30:00+09:00"

    def s_lifecycle_missing():
        r = std_deadline()
        del r["checkpoint"]["lifecycle"]
        return r, "2029-12-17T06:30:00+09:00"

    def s_role_missing():
        r = std_deadline()
        del r["classification"]["axes"]["checkpoint_role"]
        return r, "2029-12-17T06:30:00+09:00"

    shapes = [("notify_version欠落", s_nv_missing),
              ("overdue_version欠落", s_ov_missing),
              ("conditions_version欠落", s_cv_missing),
              ("searchが文字列", s_search_string),
              ("due_at欠落", s_due_missing),
              ("conditions空配列", s_conditions_empty),
              ("earliest_judgment_at欠落", s_ej_missing),
              ("lifecycle欠落", s_lifecycle_missing),
              ("checkpoint_role欠落", s_role_missing)]
    ok_all = True
    details = []
    all_records = []
    for name, build in shapes:
        rec, when = build()
        all_records.append(rec)
        lab = Lab([rec])
        try:
            r = lab.patrol(when)
            good = (r["outcome"] == "BLOCKED" and lab.mailbox_lines() == []
                    and len(lab.state()["outbox"]) == 0)
            details.append("%s->%s" % (name, r["outcome"]))
        except Exception as exc:
            good = False
            details.append("%s->RAISED %s" % (name, type(exc).__name__))
        ok_all = ok_all and good
    # 9件を一括投入した CLI でも最終行 JSON の契約 (BLOCKED) が守られる
    lab = Lab(all_records)
    p = lab.cli("2029-12-17T06:30:00+09:00", transport="ok")
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
        ok_cli = (p.returncode == 0 and out.get("outcome") == "BLOCKED"
                  and lab.mailbox_lines() == [])
    except Exception:
        ok_cli = False
    record("AUX4", "異常形状9件すべてで巡回は BLOCKED に収まる (design-review R1 回帰)",
           ok_all and ok_cli, "; ".join(details))


def t_aux_individual_note_r301():
    # design-review R2 の回帰 (旧 P12 相当の置き換え): 個別通知で閉じたイベントについて
    # Outbox の状態・試行履歴・徒過通知文面のすべてを確認する。
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    ks = M.key_str(key)
    occ = os.path.join(lab.dir, "occurrence.json")
    with open(occ, "w") as f:
        json.dump({"event_keys": [key]}, f)
    now = M.parse_iso("2029-12-17T06:30:00+09:00")
    C.run_patrol(lab.catalog_path, lab.state_dir, now,
                 C.FileTransport(lab.mailbox), occurrence_path=occ)
    st = lab.state()
    ev = st["outbox"].get(ks)
    # 試行履歴: 個別通知は試行ではないので attempts は空のまま。
    # 全イベントを通じて result の語彙は設計 §5.2 の3種だけ。
    ok_attempts = ev is not None and ev["attempts"] == []
    vocab = {a["result"] for e in st["outbox"].values() for a in e["attempts"]
             if a["result"] is not None}
    ok_vocab = vocab <= {"sent", "failed", "outcome_unknown"}
    # 発生の証拠は deliveries 側に区別して残り、イベントにも注記が付く。
    ok_delivery = any(d["kind"] == "individually_notified"
                      and d["event_keys"] == [ks] for d in st["deliveries"])
    ok_mark = (ev is not None
               and ev.get("individually_notified", {}).get("at")
               == "2029-12-17T06:30:00+09:00")
    ok_bundle = lab.mailbox_lines() == []
    # 徒過通知の文面: 試行履歴に証拠がない分は deliveries の証拠で併記される。
    lab.patrol("2029-12-21T06:30:00+09:00")
    lines = lab.mailbox_lines()
    msgs = lines[0]["messages"] if lines else []
    ok_overdue = any("期限を過ぎています" in m
                     and "12月17日に事前通知を送信した件" in m for m in msgs)
    record("AUX5", "個別通知は試行でなく deliveries に残り Q11 併記が両証拠を参照する (design-review R2)",
           ok_attempts and ok_vocab and ok_delivery and ok_mark and ok_bundle
           and ok_overdue,
           "attempts=%s vocab=%s delivery=%s mark=%s overdue=%s"
           % (ok_attempts, ok_vocab, ok_delivery, ok_mark, ok_overdue))


def t_aux_delivered_date_r301():
    # design-review R4 の回帰: 失敗試行の後に送信成功・到達確認が続く複数試行で、
    # Q11 の併記日付は最初に見つかった試行 (失敗した 12/17) ではなく
    # delivered な試行 (送信成功した 12/18) を指す。
    lab = Lab([std_deadline()])
    key = ["R-DL", 1, "lead_time", DUE, 3]
    ks = M.key_str(key)
    lab.patrol("2029-12-17T06:30:00+09:00", transport=C.FailTransport())
    lab.patrol("2029-12-18T06:30:00+09:00")
    ev = lab.event(key)
    ok_pre = (ev is not None and ev["state"] == "sent"
              and [a["result"] for a in ev["attempts"]] == ["failed", "sent"])
    # 到達確認は機構の外から得られるもの (§5.2)。自係状態への反映を模擬する。
    st = lab.state()
    st["outbox"][ks]["state"] = "delivered"
    C.save_state(lab.state_dir, st)
    lab.patrol("2029-12-21T06:30:00+09:00")
    lines = lab.mailbox_lines()
    msgs = lines[-1]["messages"] if lines else []
    ok_msg = any("12月18日に事前にお知らせした件" in m for m in msgs)
    ok_not_failed_date = not any("12月17日" in m for m in msgs)
    record("AUX6", "到達確認のある複数試行では併記日付は delivered な試行を指す (design-review R4)",
           ok_pre and ok_msg and ok_not_failed_date,
           "pre=%s msg=%s not17=%s" % (ok_pre, ok_msg, ok_not_failed_date))


def t_aux_block_missing_306():
    # F-306-1 の回帰 (提出前ゲート 306 の指摘): checkpoint_role を宣言して
    # いるのに checkpoint ブロック自体が欠落/null の記録は、構造検証を
    # 素通りして巡回が COMPLETE・無通知・所見なしで終わっていた (黙殺)。
    # 欠落形・null 形 × deadline/gate の4形状すべてで BLOCKED に収まること。
    def s_dl_key_missing():
        r = std_deadline()
        del r["checkpoint"]
        return r, "2029-12-17T06:30:00+09:00"

    def s_dl_null():
        r = std_deadline()
        r["checkpoint"] = None
        return r, "2029-12-17T06:30:00+09:00"

    def s_gate_key_missing():
        r = ckpt("R-GS", "gate", title="門S", gate=gate_block(
            {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
            ej="2029-12-15T00:00:00+09:00",
            started="2029-12-01T00:00:00+09:00",
            conditions=[cond_count()]))
        del r["checkpoint"]
        return r, "2029-12-15T06:30:00+09:00"

    def s_gate_null():
        r = ckpt("R-GS", "gate", title="門S", gate=gate_block(
            {"type": "fixed", "at": "2029-12-01T00:00:00+09:00"}, period=14,
            ej="2029-12-15T00:00:00+09:00",
            started="2029-12-01T00:00:00+09:00",
            conditions=[cond_count()]))
        r["checkpoint"] = None
        return r, "2029-12-15T06:30:00+09:00"

    shapes = [("deadline・ブロック欠落", s_dl_key_missing),
              ("deadline・ブロックnull", s_dl_null),
              ("gate・ブロック欠落", s_gate_key_missing),
              ("gate・ブロックnull", s_gate_null)]
    ok_all = True
    details = []
    for name, build in shapes:
        rec, when = build()
        lab = Lab([rec])
        try:
            r = lab.patrol(when)
            good = (r["outcome"] == "BLOCKED" and lab.mailbox_lines() == []
                    and len(lab.state()["outbox"]) == 0)
            details.append("%s->%s" % (name, r["outcome"]))
        except Exception as exc:
            good = False
            details.append("%s->RAISED %s" % (name, type(exc).__name__))
        ok_all = ok_all and good
    record("AUX7", "checkpoint_role 宣言ありでブロック欠落/null の記録は BLOCKED に収まる (F-306-1 回帰)",
           ok_all, "; ".join(details))


def t_aux_reference_types_r306():
    # design-review R1-1 の回帰: 前段参照 (start_trigger.predecessor_record_id と
    # conditions[].subject_record_id) は後続処理が識別子 (辞書キー) として
    # 使う値であり、非空文字列でなければ検証で止まる。the external reviewer の実測では
    # 配列が validate_catalog() を素通りし、run_patrol() が
    # TypeError: unhashable type: 'list' で例外終了した。
    def gate_rec(pred, subject):
        return ckpt("R-GR", "gate", title="門R", gate=gate_block(
            {"type": "predecessor_completion", "predecessor_record_id": pred},
            period=14, ej="2029-12-15T00:00:00+09:00", started=None,
            conditions=[cond_pred("c_p", subject)]))

    bads = [("配列", ["NOT-STRING"]), ("辞書", {"x": 1}), ("数値", 123),
            ("null", None), ("空文字列", "")]
    shapes = []
    for name, bad in bads:
        shapes.append(("trigger.predecessor_record_id=%s" % name,
                       gate_rec(bad, "R-PRED")))
        shapes.append(("conditions.subject_record_id=%s" % name,
                       gate_rec("R-PRED", bad)))
    ok_all = True
    details = []
    all_records = []
    for name, rec in shapes:
        all_records.append(rec)
        lab = Lab([rec])
        try:
            r = lab.patrol("2029-12-15T06:30:00+09:00")
            good = (r["outcome"] == "BLOCKED" and lab.mailbox_lines() == []
                    and len(lab.state()["outbox"]) == 0)
            details.append("%s->%s" % (name, r["outcome"]))
        except Exception as exc:
            good = False
            details.append("%s->RAISED %s" % (name, type(exc).__name__))
        ok_all = ok_all and good
    lab = Lab(all_records)
    p = lab.cli("2029-12-15T06:30:00+09:00", transport="ok")
    try:
        out = json.loads(p.stdout.strip().splitlines()[-1])
        ok_cli = (p.returncode == 0 and out.get("outcome") == "BLOCKED"
                  and lab.mailbox_lines() == [])
    except Exception:
        ok_cli = False
    # 登録検証側 (書き込み側の関門) でも同じ形状が拒否されること
    ok_reg = all(M.validate_registration(gate_rec(b, "R-PRED"))
                 and M.validate_registration(gate_rec("R-PRED", b))
                 for _n, b in bads)
    record("AUX8", "前段参照の型不正 (配列/辞書/数値/null/空) は検証で止まり巡回は例外死しない (design-review R1-1)",
           ok_all and ok_cli and ok_reg, "; ".join(details))


def t_aux_access_order_r306():
    # design-review R1-2 の回帰: validate_catalog() の構造検証はアクセス分類で
    # 読まない記録 (禁止/目的限定/UNKNOWN/STALE/MISSING) の checkpoint には
    # 一切触れない。読めば落ちる毒入り checkpoint (非オブジェクト文字列 /
    # 構造不正な辞書) を置いても、検証はそれらを問題にせず、巡回は通常の
    # 記録だけを通知して COMPLETE で終わる。対照として、同じ毒が読める
    # 記録 (ACTIVE+通常参照) にあれば BLOCKED になる。
    poisons = ["POISON-STRING",
               {"lifecycle": "pending"}]  # 型付きフィールド欠落の構造不正
    unread = [("禁止", "ACTIVE", "禁止"), ("目的限定", "ACTIVE", "目的限定"),
              ("UNKNOWN", "ACTIVE", "UNKNOWN"), ("STALE", "STALE", "通常参照"),
              ("MISSING", "MISSING", "通常参照")]
    ok_all = True
    details = []
    for pname, poison in zip(("文字列", "構造不正辞書"), poisons):
        for label, st, acc in unread:
            rec = ckpt("R-U-%s" % label, "deadline", title="読まない記録",
                       state=st, access=acc, due=DUE, lead=3)
            rec["checkpoint"] = poison
            probs = M.validate_catalog({"records": [rec]})
            lab = Lab([rec, std_deadline()])
            try:
                r = lab.patrol("2029-12-17T06:30:00+09:00")
                lines = lab.mailbox_lines()
                msgs = lines[0]["messages"] if lines else []
                good = (probs == [] and r["outcome"] == "COMPLETE"
                        and len(msgs) == 1 and "締切X" in msgs[0])
                details.append("%s/%s->%s" % (pname, label, r["outcome"]))
            except Exception as exc:
                good = False
                details.append("%s/%s->RAISED %s"
                               % (pname, label, type(exc).__name__))
            ok_all = ok_all and good
    # 対照: 読める記録の毒は従来どおり検証で止まる
    rec = std_deadline()
    rec["checkpoint"] = "POISON-STRING"
    lab = Lab([rec])
    r = lab.patrol("2029-12-17T06:30:00+09:00")
    ok_contrast = (r["outcome"] == "BLOCKED" and lab.mailbox_lines() == [])
    record("AUX9", "読まない記録の checkpoint は検証でも触れず、読める記録の毒だけが止まる (design-review R1-2)",
           ok_all and ok_contrast, "; ".join(details))


def t_aux_q11_due_identity_r306():
    # design-review R2-1 の回帰 (the external reviewer の実測シナリオ): 事前通知の紐付けは
    # record_id だけでなく期限 (due_at) の同一性も要る。
    # 12/17 旧期限12/20 の事前通知が送信成功 → 12/18 期限を12/25へ変更し
    # 版を繰り上げ → 12/26 新期限の徒過通知で旧期限の通知を併記しない。
    OLD_DUE = "2029-12-20T18:00:00+09:00"
    NEW_DUE = "2029-12-25T18:00:00+09:00"

    # --- Lab A: 試行履歴 (attempts) の証拠 ---
    lab = Lab([std_deadline(due=OLD_DUE, nv=1, ov=1)])
    lab.patrol("2029-12-17T06:30:00+09:00")  # 旧期限の事前通知を送信
    lab.set_records([std_deadline(due=NEW_DUE, nv=2, ov=2)])
    lab.patrol("2029-12-22T06:30:00+09:00")  # 新期限の事前通知を送信
    lab.patrol("2029-12-26T06:30:00+09:00")  # 新期限の徒過通知
    lines = lab.mailbox_lines()
    msgs = lines[-1]["messages"] if lines else []
    ok_new = any("期限を過ぎています" in m
                 and "12月22日に事前通知を送信した件" in m for m in msgs)
    ok_not_old = not any("12月17日" in m for m in msgs)

    # --- Lab B: 個別通知 (deliveries) の証拠も同じ規則に従う ---
    lab = Lab([std_deadline(due=OLD_DUE, nv=1, ov=1)])
    old_key = ["R-DL", 1, "lead_time", OLD_DUE, 3]
    occ = os.path.join(lab.dir, "occurrence.json")
    with open(occ, "w") as f:
        json.dump({"event_keys": [old_key]}, f)
    now = M.parse_iso("2029-12-17T06:30:00+09:00")
    C.run_patrol(lab.catalog_path, lab.state_dir, now,
                 C.FileTransport(lab.mailbox), occurrence_path=occ)
    lab.set_records([std_deadline(due=NEW_DUE, nv=2, ov=2)])
    lab.patrol("2029-12-26T06:30:00+09:00")
    lines = lab.mailbox_lines()
    msgs = lines[-1]["messages"] if lines else []
    ok_no_note = any("期限を過ぎています" in m and "事前通知を送信した件" not in m
                     and "事前にお知らせした件" not in m for m in msgs)
    record("AUX10", "期限変更後は旧期限の事前通知を新期限の徒過通知に併記しない (design-review R2-1)",
           ok_new and ok_not_old and ok_no_note,
           "new=%s not_old=%s deliveries_no_note=%s"
           % (ok_new, ok_not_old, ok_no_note))


def main():
    for fn in (t01, t02, t03, t04, t05, t06, t07, t08, t09, t10,
               t11, t12, t13, t14, t15, t16, t17, t18, t19, t20,
               t21, t22, t23, t24, t25, t26, t27, t28, t29, t30,
               t31, t32, t33, t_aux_config, t_aux_registration,
               t_aux_malformed, t_aux_gate_shapes_r301,
               t_aux_individual_note_r301, t_aux_delivered_date_r301,
               t_aux_block_missing_306, t_aux_reference_types_r306,
               t_aux_access_order_r306, t_aux_q11_due_identity_r306):
        try:
            fn()
        except Exception as exc:
            import traceback
            record(fn.__name__.upper(), "exception", False,
                   "%s: %s" % (type(exc).__name__, exc))
            traceback.print_exc()
    out = os.path.join(HERE, "test_results.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(RESULTS, f, ensure_ascii=False, indent=1)
    passed = sum(1 for r in RESULTS if r["result"] == "PASS")
    print("== %d/%d PASS ==" % (passed, len(RESULTS)))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
