"""Test suite for the window checkpoint extension (package form).

Runs against an INDEPENDENT synthetic store (baseline measured at
runtime) with a fresh window home. Covers: backward compatibility
(plain ingest at window/0.1 and 0.2), standalone checkpoint
registration with datetime normalization, idempotency / conflict, a
two-stage chain, a gate-role record, reference failures (FAILED, no
INHIBIT, window keeps working), contract-level rejections, and the
recovery shape (RECOVERY_REQUIRED -> officer resume -> COMMITTED)
for a checkpoint request.

Staging note: the suite builds a synthetic store from scratch
(initial catalog: 0 records) that does not contradict a canonical
home, following the design-review recommendation; the fail-closed
binding judgment is never bypassed to make this suite pass.
"""
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
PKG = SRC.parent
WORK = Path(tempfile.mkdtemp(prefix="window-extension-test-"))
STORE = WORK / "store"
HOME = WORK / "home"
SOURCES = HERE / "sources"
CODE_DIR = PKG / "library"
TAX = "lib-tax-v1-checkpoint"

sys.path.insert(0, str(SRC))
sys.path.insert(0, str(PKG / "library" / "phase1"))
import window_contract  # noqa: E402
import window_core  # noqa: E402
import window_executor  # noqa: E402
from window_executor import ExecutorError  # noqa: E402

RESULTS = []


def check(label, cond, detail=""):
    RESULTS.append((label, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + label + (f" -- {detail}" if detail and not cond else ""))


def target(name):
    p = SOURCES / name
    data = p.read_bytes()
    return {"source_path": str(p), "resource_id": f"window-extension-test/sources/{name}",
            "locator": f"file://{p}",
            "expected_source": {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}}


ORIGIN = {"requester_chat": "librarian-window-extension-test", "actor": "operator",
          "origin_kind": "SYSTEM", "instruction_id": "window-extension-test-test-2029-12-12",
          "approval_basis": "Owner decision 2029-12-12 (extend the window); lab test on a store copy."}


def plain_request(rid, name, title, cv="window/0.1"):
    return {"contract_version": cv, "request_id": rid, "operation": "ingest_stored",
            "origin": dict(ORIGIN), "target": target(name),
            "judgment": {"canonicality": "B", "body_mode": "stored", "record_kind": "document",
                         "kind_rule_id": "LIB-KIND-DOCUMENT-001", "kind_rule_version": "1",
                         "domain": "UNCLASSIFIED", "title": title, "aliases": [],
                         "change_reason": "Window extension lab test registration.",
                         "provenance": "Window extension lab test 2029-12-12."},
            "evidence": {"recipient": "librarian-window-extension-test"}}


def ck_request(rid, name, title, obj, role, role_rule):
    return {"contract_version": "window/0.2", "request_id": rid, "operation": "ingest_stored",
            "origin": dict(ORIGIN), "target": target(name),
            "judgment": {"canonicality": "B", "body_mode": "stored", "record_kind": "checkpoint",
                         "kind_rule_id": "LIB-KIND-CHECKPOINT-001", "kind_rule_version": "1",
                         "domain": "UNCLASSIFIED", "title": title, "aliases": [],
                         "change_reason": "Window extension lab test registration.",
                         "provenance": "Window extension lab test 2029-12-12.",
                         "checkpoint": {"role": role, "role_rule_id": role_rule,
                                        "taxonomy_version": TAX, "object": obj}},
            "evidence": {"recipient": "librarian-window-extension-test"}}


def build_synthetic_store(path):
    # The independent store of the staging note above: built
    # from scratch, consistent with a fresh home (no binding
    # record, no publication history), initial catalog empty.
    if path.exists():
        shutil.rmtree(path)
    (path / "ulid_state").mkdir(parents=True)
    (path / "revision_state").mkdir(parents=True)
    (path / "store").mkdir(parents=True)
    (path / "catalog_v2.json").write_text(json.dumps(
        {"schema_version": "4.0-g1",
         "snapshot_at": "2029-12-13T00:00:00+09:00", "records": []},
        ensure_ascii=False, indent=1), encoding="utf-8")


def catalog():
    return json.loads((STORE / "catalog_v2.json").read_text(encoding="utf-8"))


def by_id(index, rid):
    return next(r for r in index["records"] if r["record_id"] == rid)


def validate_all(index):
    sys.path.insert(0, str(CODE_DIR / "phase1"))
    import schema_v2
    return schema_v2.validate_index(index)


def main():
    if HOME.exists():
        shutil.rmtree(HOME)
    build_synthetic_store(STORE)
    executor = window_executor.WindowExecutor(STORE, CODE_DIR, [SOURCES], STORE)
    core = window_core.WindowCore(HOME, executor, "window-extension-test")
    base_count = len(catalog()["records"])
    print(f"baseline records: {base_count}")
    committed = 0

    def submit_run(req):
        s = core.submit(req)
        assert s["outcome"] == "ACCEPTED", (req["request_id"], s)
        return core.run(req["request_id"])

    # 1. backward compatibility: plain ingest at window/0.1
    r = submit_run(plain_request("pkg-t01-plain", "plain_document.md", "通常記録の試験文書"))
    check("plain ingest window/0.1 COMMITTED", r["outcome"] == "COMMITTED", str(r))
    committed += 1
    kind, problems = validate_all(catalog())
    check("catalog valid after plain ingest", kind == "v2" and problems == [], str(problems[:3]))

    # 2. standalone deadline checkpoint; due_at given in UTC, stored normalized to JST
    obj1 = {"due_at": "2029-12-13T14:59:00Z", "planned_at": None, "lead_days": 3,
            "lifecycle": "pending", "notify_version": 1, "overdue_version": 1,
            "chain_id": "@self", "successor_record_id": None,
            "chain_root_record_id": "@self", "gate": None}
    req2 = ck_request("pkg-t02-item1", "deadline_single.md",
                      "単独の締切の試験記録", obj1,
                      "deadline", "LIB-ROLE-CKPT-DEADLINE-001")
    r = submit_run(req2)
    check("standalone deadline COMMITTED", r["outcome"] == "COMMITTED", str(r))
    committed += 1
    rec = by_id(catalog(), r["record_id"])
    ck = rec["checkpoint"]
    check("chain_id substituted to own id", ck["chain_id"] == r["record_id"])
    check("chain_root substituted to own id", ck["chain_root_record_id"] == r["record_id"])
    check("successor stays null", ck["successor_record_id"] is None)
    check("due_at normalized to JST", ck["due_at"] == "2029-12-13T23:59:00+09:00", ck["due_at"])
    axes = rec["classification"]["axes"]
    check("record_kind axis is checkpoint with issued taxonomy",
          axes["record_kind"]["node_id"] == "checkpoint"
          and axes["record_kind"]["taxonomy_version"] == TAX
          and axes["record_kind"]["rule_id"] == "LIB-KIND-CHECKPOINT-001")
    check("checkpoint_role axis present and classified",
          axes["checkpoint_role"]["node_id"] == "deadline"
          and axes["checkpoint_role"]["rule_id"] == "LIB-ROLE-CKPT-DEADLINE-001"
          and axes["checkpoint_role"]["taxonomy_version"] == TAX
          and axes["checkpoint_role"]["parent_node_id"] == "record")
    kind, problems = validate_all(catalog())
    check("catalog valid after checkpoint ingest", kind == "v2" and problems == [], str(problems[:3]))

    # 3. idempotency and conflict
    s = core.submit(req2)
    check("resubmit is duplicate ACCEPTED", s["outcome"] == "ACCEPTED" and s.get("duplicate") is True, str(s))
    r2 = core.run("pkg-t02-item1")
    check("re-run returns existing result", r2["outcome"] == "COMMITTED" and r2.get("already") is True, str(r2))
    check("count unchanged after idempotent re-run", len(catalog()["records"]) == base_count + committed)
    conflict = json.loads(json.dumps(req2))
    conflict["judgment"]["title"] = "書き換えた題名"
    s = core.submit(conflict)
    check("same id different content is CONFLICT", s["outcome"] == "CONFLICT", str(s))

    # 4. two-stage chain (chain example): root first, then pre_stage
    registry = executor._ui.ULIDRegistry(STORE / "ulid_state", anchor_path=STORE / "ulid_anchor.json")
    chain_id = executor._ui.MonotonicULIDIssuer(registry).issue()
    root_obj = {"due_at": "2029-12-24T23:59:00+09:00", "planned_at": None, "lead_days": 7,
                "lifecycle": "pending", "notify_version": 1, "overdue_version": 1,
                "chain_id": chain_id, "successor_record_id": None,
                "chain_root_record_id": "@self", "gate": None}
    r = submit_run(ck_request("pkg-t04-item3-root", "chain_root.md",
                              "鎖の試験記録 ― 根", root_obj,
                              "goal", "LIB-ROLE-CKPT-GOAL-001"))
    check("chain root (goal) COMMITTED", r["outcome"] == "COMMITTED", str(r))
    committed += 1
    root_id = r["record_id"]
    pre_obj = {"due_at": "2029-12-21T23:59:00+09:00", "planned_at": None, "lead_days": 3,
               "lifecycle": "pending", "notify_version": 1, "overdue_version": 1,
               "chain_id": chain_id, "successor_record_id": root_id,
               "chain_root_record_id": root_id, "gate": None}
    r = submit_run(ck_request("pkg-t04-item3-pre", "chain_pre.md",
                              "鎖の試験記録 ― 前段階", pre_obj,
                              "pre_stage", "LIB-ROLE-CKPT-PRESTAGE-001"))
    check("chain pre_stage COMMITTED", r["outcome"] == "COMMITTED", str(r))
    committed += 1
    index = catalog()
    root_rec, pre_rec = by_id(index, root_id), by_id(index, r["record_id"])
    check("chain walk pre -> root",
          pre_rec["checkpoint"]["successor_record_id"] == root_id
          and root_rec["checkpoint"]["successor_record_id"] is None
          and root_rec["checkpoint"]["chain_root_record_id"] == root_id
          and pre_rec["checkpoint"]["chain_id"] == root_rec["checkpoint"]["chain_id"] == chain_id)

    # 5. gate-role record (fixed trigger, one observation_count condition, one judgment)
    gate_obj = {"due_at": None, "planned_at": None, "lead_days": None, "lifecycle": "pending",
                "notify_version": 1, "overdue_version": None, "chain_id": "@self",
                "successor_record_id": None, "chain_root_record_id": "@self",
                "gate": {"start_trigger": {"type": "fixed", "at": "2029-12-20T00:00:00+09:00"},
                         "observation_start_planned_at": "2029-12-20T00:00:00+09:00",
                         "observation_started_at": None, "conditions_version": 1,
                         "judgments": [{"judged_at": "2029-12-21T00:00:00Z", "judge": "operator",
                                        "outcome": "deferred", "note_ref": "pkg-test-note",
                                        "conditions_version": 1}],
                         "observation_period_days": 14,
                         "earliest_judgment_at": "2030-01-03T00:00:00+09:00",
                         "conditions": [{"condition_id": "c1", "kind": "observation_count",
                                         "metric": "patrol_runs", "comparator": "lte", "value": 0,
                                         "window": "fixed_from_start", "subject_record_id": None,
                                         "trigger_relation": None,
                                         "source": {"locator": "package://patrol", "note": None}}]}}
    r = submit_run(ck_request("pkg-t05-gate", "gate_synthetic.md", "門の合成試験記録",
                              gate_obj, "gate", "LIB-ROLE-CKPT-GATE-001"))
    check("gate record COMMITTED", r["outcome"] == "COMMITTED", str(r))
    committed += 1
    rec = by_id(catalog(), r["record_id"])
    j = rec["checkpoint"]["gate"]["judgments"][0]
    check("judged_at normalized to JST", j["judged_at"] == "2029-12-21T09:00:00+09:00", j["judged_at"])
    kind, problems = validate_all(catalog())
    check("catalog valid after gate ingest", kind == "v2" and problems == [], str(problems[:3]))

    # 6a. reference failure: root does not exist -> FAILED, no INHIBIT, window keeps working
    bad_obj = {"due_at": "2030-01-01T23:59:00+09:00", "planned_at": None, "lead_days": 3,
               "lifecycle": "pending", "notify_version": 1, "overdue_version": 1,
               "chain_id": "01AAAAAAAAAAAAAAAAAAAAAAAA", "successor_record_id": "01AAAAAAAAAAAAAAAAAAAAAAAA",
               "chain_root_record_id": "01AAAAAAAAAAAAAAAAAAAAAAAA", "gate": None}
    r = submit_run(ck_request("pkg-t06-badref", "badref_stage.md", "参照失敗試験用の段",
                              bad_obj, "pre_stage", "LIB-ROLE-CKPT-PRESTAGE-001"))
    check("missing root is FAILED/REFERENCE_NOT_FOUND",
          r["outcome"] == "FAILED" and r.get("code") == "REFERENCE_NOT_FOUND", str(r))
    check("no INHIBIT after reference failure", not (HOME / "INHIBIT.json").exists())
    check("count unchanged after reference failure", len(catalog()["records"]) == base_count + committed)
    r = submit_run(plain_request("pkg-t06-plain2", "plain_document2.md", "通常記録の試験文書 2", cv="window/0.2"))
    check("window still works after reference failure (plain at 0.2)", r["outcome"] == "COMMITTED", str(r))
    committed += 1

    # 6b. chain mismatch: stage names chain A but points at chain B's root
    chain_b = executor._ui.MonotonicULIDIssuer(
        executor._ui.ULIDRegistry(STORE / "ulid_state", anchor_path=STORE / "ulid_anchor.json")).issue()
    root_b_obj = {"due_at": "2030-02-01T23:59:00+09:00", "planned_at": None, "lead_days": 7,
                  "lifecycle": "pending", "notify_version": 1, "overdue_version": 1,
                  "chain_id": chain_b, "successor_record_id": None,
                  "chain_root_record_id": "@self", "gate": None}
    r = submit_run(ck_request("pkg-t06-rootb", "mismatch_stage.md", "鎖Bの根",
                              root_b_obj, "goal", "LIB-ROLE-CKPT-GOAL-001"))
    check("chain B root COMMITTED", r["outcome"] == "COMMITTED", str(r))
    committed += 1
    root_b_id = r["record_id"]
    mm_obj = {"due_at": "2030-01-20T23:59:00+09:00", "planned_at": None, "lead_days": 3,
              "lifecycle": "pending", "notify_version": 1, "overdue_version": 1,
              "chain_id": chain_id, "successor_record_id": root_b_id,
              "chain_root_record_id": root_b_id, "gate": None}
    # reuse of mismatch_stage.md as a source is fine: the earlier run FAILED before ingest
    r = submit_run(ck_request("pkg-t06-mismatch", "badref_stage.md", "鎖不一致試験用の段",
                              mm_obj, "pre_stage", "LIB-ROLE-CKPT-PRESTAGE-001"))
    check("cross-chain pointer is FAILED/REFERENCE_MISMATCH",
          r["outcome"] == "FAILED" and r.get("code") == "REFERENCE_MISMATCH", str(r))
    check("count unchanged after mismatch failure", len(catalog()["records"]) == base_count + committed)

    # 7. contract-level rejections at submit
    def rejected(req, label, code=None):
        s = core.submit(req)
        ok = s["outcome"] == "REJECTED" and (code is None or s.get("code") == code)
        check(label, ok, str(s))

    req = ck_request("pkg-t07-v01", "deadline_single.md", "x", obj1, "deadline",
                     "LIB-ROLE-CKPT-DEADLINE-001")
    req["contract_version"] = "window/0.1"
    rejected(req, "checkpoint block at window/0.1 rejected", "UNSUPPORTED_VERSION")
    req = ck_request("pkg-t07-v02", "deadline_single.md", "x",
                     dict(obj1, gate={"start_trigger": {"type": "fixed", "at": "2029-12-20T00:00:00+09:00"}}),
                     "deadline", "LIB-ROLE-CKPT-DEADLINE-001")
    rejected(req, "role-table violation rejected")
    req = ck_request("pkg-t07-v03", "deadline_single.md", "x",
                     dict(obj1, unknown_key=1), "deadline", "LIB-ROLE-CKPT-DEADLINE-001")
    rejected(req, "unknown field in checkpoint object rejected", "UNKNOWN_FIELD")
    req = ck_request("pkg-t07-v04", "deadline_single.md", "x", obj1, "deadline",
                     "LIB-ROLE-CKPT-DEADLINE-001")
    req["judgment"]["checkpoint"] = None
    rejected(req, "checkpoint null rejected")
    req = ck_request("pkg-t07-v05", "deadline_single.md", "x",
                     dict(obj1, due_at="2029-12-13 23:59"), "deadline",
                     "LIB-ROLE-CKPT-DEADLINE-001")
    rejected(req, "naive datetime rejected")

    # 8. recovery shape: simulated post-intent failure -> RECOVERY_REQUIRED -> officer resume
    req = ck_request("pkg-t08-recovery", "recovery_record.md", "回復試験用のチェックポイント記録",
                     {"due_at": "2030-03-01T23:59:00+09:00", "planned_at": None, "lead_days": 3,
                      "lifecycle": "pending", "notify_version": 1, "overdue_version": 1,
                      "chain_id": "@self", "successor_record_id": None,
                      "chain_root_record_id": "@self", "gate": None},
                     "deadline", "LIB-ROLE-CKPT-DEADLINE-001")
    s = core.submit(req)
    candidate_id = s["candidate_id"]
    original = executor.execute_ingest

    def boom(r):
        raise ExecutorError("VALIDATION_FAILED", "simulated post-intent failure (test)")

    executor.execute_ingest = boom
    try:
        r = core.run("pkg-t08-recovery")
    finally:
        executor.execute_ingest = original
    check("simulated failure is RECOVERY_REQUIRED", r["outcome"] == "RECOVERY_REQUIRED", str(r))
    check("INHIBIT set after recovery-required", (HOME / "INHIBIT.json").exists())
    s = core.submit(plain_request("pkg-t08-blocked", "plain_document.md", "blocked"))
    check("new submits queue as BLOCKED while INHIBIT stands",
          s["outcome"] == "ACCEPTED" and s.get("state") == "BLOCKED", str(s))
    r = core.run("pkg-t08-blocked")
    check("runs BLOCKED while INHIBIT stands", r["outcome"] == "BLOCKED", str(r))
    r = core.recover({"candidate_id": candidate_id, "action": "resume",
                      "officer": "window-extension-test", "basis": "simulated failure; no state changed"})
    check("officer resume completes the checkpoint request",
          r["outcome"] == "COMMITTED", str(r))
    committed += 1
    check("INHIBIT cleared after resume", not (HOME / "INHIBIT.json").exists())

    # 9. final state
    index = catalog()
    kind, problems = validate_all(index)
    check("final catalog valid, problems 0", kind == "v2" and problems == [], str(problems[:3]))
    check("final count matches commits",
          len(index["records"]) == base_count + committed,
          f"{len(index['records'])} vs {base_count}+{committed}")
    n_ck = sum(1 for rec in index["records"] if "checkpoint" in rec)
    print(f"checkpoint records in catalog: {n_ck}; committed this run: {committed}")

    failed = [x for x in RESULTS if not x[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} checks passed")
    if failed:
        print("FAILED:", [x[0] for x in failed])
        return 1
    print("ALL TESTS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
