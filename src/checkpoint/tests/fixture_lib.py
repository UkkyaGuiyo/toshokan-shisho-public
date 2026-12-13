# -*- coding: utf-8 -*-
"""fixture builders (4.0-g1 形式) — run_tests.py / run_tests_v18.py 共用."""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..")
sys.path.insert(0, SRC)
import checkpoint_model as M  # noqa: E402
import checkpoint_crawler as C  # noqa: E402

CRAWLER_PY = os.path.join(SRC, "checkpoint_crawler.py")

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


