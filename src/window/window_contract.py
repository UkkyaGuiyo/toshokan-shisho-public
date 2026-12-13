# The common-window contract (write-request validation), extended
# with the checkpoint-registration block.
# NOTE on the contract version: "window/0.1" and "window/0.2" below
# are PROVISIONAL placeholders. The formal contract version number
# is not yet assigned (numbering deferred at design-review); neither
# 0.1 nor 0.2 has been adopted as the formal number, and no formal
# number is created here. 0.2 is the provisional identifier for the
# extended shape (a checkpoint block travels only under 0.2); 0.1
# remains supported for the operations without a checkpoint block.
# NOTE on the actor check: a request's origin.actor must name the
# operator identity pinned by the installation (OPERATOR_ACTOR in
# this module). The bundled value is the generic "operator"; an
# installation replaces it with its own operator name.
# NOTE on the checkpoint judge check: a gate judgment's judge must
# be one of the installation's pinned judge names (CHECKPOINT_JUDGES
# in this module). The bundled values are the generic "operator" and
# "reviewer", matching the catalog schema's judge enumeration.
import re
import json
import hashlib
from copy import deepcopy
from datetime import datetime

ABSENCE_KINDS = ("NONE", "UNKNOWN", "UNVERIFIED")

def is_absence(v):
    if not isinstance(v, dict):
        return False
    keys = list(v.keys())
    return len(keys) == 1 and keys[0] == "@absence" and v["@absence"] in ABSENCE_KINDS

def absence_kind(v):
    if is_absence(v):
        return v["@absence"]
    return None

def make_absence(kind):
    if kind not in ABSENCE_KINDS:
        raise ValueError(f"Invalid absence kind: {kind}")
    return {"@absence": kind}

class ContractError(Exception):
    def __init__(self, code, detail):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")

OPERATOR_ACTOR = "operator"
CHECKPOINT_JUDGES = ("operator", "reviewer")

VERSION_RE = re.compile(r"^window/(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
SUPPORTED_VERSIONS = {"window/0.1", "window/0.2"}
OPERATIONS_PHASE1 = {"ingest_stored", "revise_stored", "result_query"}
OPERATIONS_KNOWN_LATER = {"ingest_in_place", "register_locator", "correct", "withdraw", "delete", "orphan_disposition", "revalidate", "route_conversion"}
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")

def _check_keys(d, allowed, where):
    if not isinstance(d, dict):
        raise ContractError("BAD_TYPE", f"{where} must be a dictionary")
    d_keys = set(d.keys())
    for k in d_keys:
        if k not in allowed:
            raise ContractError("UNKNOWN_FIELD", f"Unknown field '{k}' in {where}")
    for k in allowed:
        if k not in d_keys:
            raise ContractError("MISSING_FIELD", f"Missing required field '{k}' in {where}")

def _req_str(d, key, where):
    if not isinstance(d, dict) or key not in d:
        raise ContractError("MISSING_FIELD", f"Missing required field '{key}' in {where}")
    val = d[key]
    if not isinstance(val, str):
        raise ContractError("BAD_TYPE", f"Field '{key}' in {where} must be a string")
    if not val:
        raise ContractError("EMPTY_VALUE", f"Field '{key}' in {where} cannot be empty")
    return val

def _str_or_absence(d, key, allowed_kinds, where):
    if not isinstance(d, dict) or key not in d:
        raise ContractError("MISSING_FIELD", f"Missing required field '{key}' in {where}")
    val = d[key]
    if is_absence(val):
        if val["@absence"] not in allowed_kinds:
            raise ContractError("BAD_ABSENCE_KIND", f"Invalid absence kind in '{key}' for {where}")
        return val
    if isinstance(val, str):
        if not val:
            raise ContractError("EMPTY_VALUE", f"Field '{key}' in {where} cannot be empty")
        return val
    raise ContractError("BAD_TYPE", f"Field '{key}' in {where} must be a string or absence marker")

def _expected_source(value, where):
    if is_absence(value):
        if value["@absence"] != "UNKNOWN":
            raise ContractError("BAD_ABSENCE_KIND", f"Expected source absence kind must be 'UNKNOWN' in {where}")
        return value
    if not isinstance(value, dict):
        raise ContractError("BAD_TYPE", f"Expected source in {where} must be a dict or absence marker")
    _check_keys(value, {"bytes", "sha256"}, where)
    b = value["bytes"]
    if isinstance(b, bool) or not isinstance(b, int) or b < 0:
        raise ContractError("BAD_TYPE", f"Field 'bytes' in {where} must be a non-negative integer")
    s = value["sha256"]
    if not isinstance(s, str) or not SHA256_RE.match(s):
        raise ContractError("BAD_TYPE", f"Field 'sha256' in {where} must be a valid 64-char hex string")
    return value

def validate_request(obj):
    if not isinstance(obj, dict):
        raise ContractError("NOT_AN_OBJECT", "Request root must be a JSON object")
    
    _check_keys(obj, {"contract_version", "request_id", "operation", "origin", "target", "judgment", "evidence"}, "request")
    
    cv = obj["contract_version"]
    if not isinstance(cv, str) or not VERSION_RE.match(cv):
        raise ContractError("BAD_VERSION_FORM", "Invalid contract_version format")
    if cv not in SUPPORTED_VERSIONS:
        raise ContractError("UNSUPPORTED_VERSION", f"Unsupported contract_version: {cv}")
        
    rid = obj["request_id"]
    if not isinstance(rid, str) or not REQUEST_ID_RE.match(rid):
        raise ContractError("BAD_REQUEST_ID", "Invalid request_id format")
        
    op = obj["operation"]
    if not isinstance(op, str):
        raise ContractError("BAD_TYPE", "Operation must be a string")
    if op in OPERATIONS_KNOWN_LATER:
        raise ContractError("UNSUPPORTED_IN_PHASE1", f"Operation '{op}' is not supported in Phase 1")
    if op not in OPERATIONS_PHASE1:
        raise ContractError("UNKNOWN_OPERATION", f"Unknown operation '{op}'")
        
    origin = obj["origin"]
    _check_keys(origin, {"requester_chat", "actor", "origin_kind", "instruction_id", "approval_basis"}, "origin")
    _req_str(origin, "requester_chat", "origin")
    actor = _req_str(origin, "actor", "origin")
    if actor != OPERATOR_ACTOR:
        raise ContractError("BAD_ACTOR", f"Invalid actor: {actor}")
    okind = _req_str(origin, "origin_kind", "origin")
    if okind not in {"HUMAN", "PRECEDENT", "SYSTEM"}:
        raise ContractError("BAD_ORIGIN_KIND", f"Invalid origin_kind: {okind}")
    _str_or_absence(origin, "instruction_id", ABSENCE_KINDS, "origin")
    _str_or_absence(origin, "approval_basis", ABSENCE_KINDS, "origin")
    
    evidence = obj["evidence"]
    _check_keys(evidence, {"recipient"}, "evidence")
    _req_str(evidence, "recipient", "evidence")
    
    _validate_operation_specific(op, obj["target"], obj["judgment"], cv)
    
    return deepcopy(obj)

def canonical_bytes(validated):
    return json.dumps(validated, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

def request_digest(validated):
    return hashlib.sha256(canonical_bytes(validated)).hexdigest()

__all__ = [
    "ABSENCE_KINDS",
    "ContractError",
    "SUPPORTED_VERSIONS",
    "OPERATIONS_PHASE1",
    "OPERATIONS_KNOWN_LATER",
    "is_absence",
    "absence_kind",
    "make_absence",
    "validate_request",
    "canonical_bytes",
    "request_digest"
]

def _validate_operation_specific(operation, target, judgment, contract_version=None):
    """Validate the target and judgment blocks per operation.
    Raise ContractError on any problem; return None on success."""
    if operation == "ingest_stored":
        _check_keys(target, {"source_path", "resource_id", "locator", "expected_source"}, "target")
        _req_str(target, "source_path", "target")
        _req_str(target, "resource_id", "target")
        _req_str(target, "locator", "target")
        _expected_source(target["expected_source"], "target.expected_source")

        _judgment_keys = {"canonicality", "body_mode", "record_kind", "kind_rule_id", "kind_rule_version", "domain", "title", "aliases", "change_reason", "provenance"}
        if "checkpoint" in judgment:
            _judgment_keys = _judgment_keys | {"checkpoint"}
        _check_keys(judgment, _judgment_keys, "judgment")
        
        canon = judgment.get("canonicality")
        if canon is None or isinstance(canon, bool) or not isinstance(canon, str):
            raise ContractError("BAD_TYPE", "judgment.canonicality must be a string")
        if canon != "B":
            raise ContractError("BAD_CANONICALITY", "judgment.canonicality must be 'B' for ingest_stored")

        bm = judgment.get("body_mode")
        if bm is None or isinstance(bm, bool) or not isinstance(bm, str):
            raise ContractError("BAD_TYPE", "judgment.body_mode must be a string")
        if bm != "stored":
            raise ContractError("BAD_BODY_MODE", "judgment.body_mode must be 'stored'")

        _req_str(judgment, "record_kind", "judgment")
        _str_or_absence(judgment, "kind_rule_id", ("NONE",), "judgment")
        _str_or_absence(judgment, "kind_rule_version", ("NONE",), "judgment")

        if "domain" not in judgment:
            raise ContractError("MISSING_FIELD", "judgment.domain is missing")
        dom = judgment["domain"]
        if dom is None or isinstance(dom, bool) or not isinstance(dom, str):
            raise ContractError("BAD_TYPE", "judgment.domain must be a string")
        if not dom:
            raise ContractError("EMPTY_VALUE", "judgment.domain cannot be empty")

        _req_str(judgment, "title", "judgment")
        
        if "aliases" not in judgment:
            raise ContractError("MISSING_FIELD", "judgment.aliases is missing")
        aliases = judgment["aliases"]
        if not isinstance(aliases, list) or isinstance(aliases, bool):
            raise ContractError("BAD_TYPE", "judgment.aliases must be a list")
        for alias in aliases:
            if not isinstance(alias, str):
                raise ContractError("BAD_TYPE", "judgment.aliases items must be strings")

        _req_str(judgment, "change_reason", "judgment")
        _req_str(judgment, "provenance", "judgment")

        if judgment.get("record_kind") == "checkpoint" and "checkpoint" not in judgment:
            raise ContractError("BAD_CHECKPOINT", "judgment.record_kind 'checkpoint' requires the judgment.checkpoint block")
        if "checkpoint" in judgment:
            _validate_checkpoint_block(judgment, contract_version, "judgment")

    elif operation == "revise_stored":
        _check_keys(target, {"record_id", "expected_revision", "source_path", "resource_id", "locator", "expected_source"}, "target")
        _req_str(target, "record_id", "target")
        
        if "expected_revision" not in target:
            raise ContractError("MISSING_FIELD", "target.expected_revision is missing")
        rev = target["expected_revision"]
        if isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
            raise ContractError("BAD_TYPE", "target.expected_revision must be an integer >= 1")

        _req_str(target, "source_path", "target")
        _req_str(target, "resource_id", "target")
        _req_str(target, "locator", "target")
        _expected_source(target["expected_source"], "target.expected_source")

        _check_keys(judgment, {"change_reason", "provenance"}, "judgment")
        _req_str(judgment, "change_reason", "judgment")
        _req_str(judgment, "provenance", "judgment")

    elif operation == "result_query":
        _check_keys(target, {"target_request_id"}, "target")
        if "target_request_id" not in target:
            raise ContractError("MISSING_FIELD", "target.target_request_id is missing")
        req_id = target["target_request_id"]
        if not isinstance(req_id, str) or not REQUEST_ID_RE.match(req_id):
            raise ContractError("BAD_REQUEST_ID", "target.target_request_id is invalid")

        if not is_absence(judgment) or absence_kind(judgment) != "NONE":
            raise ContractError("BAD_JUDGMENT", "judgment must be absence of kind 'NONE'")
    return None


# ---- checkpoint extension (window/0.2) ----

CHECKPOINT_ROLES = {"goal", "deadline", "schedule", "pre_stage", "gate"}
CHECKPOINT_LIFECYCLES = {"pending", "completed", "cancelled", "occurred"}
CHECKPOINT_FIELDS = {"due_at", "planned_at", "lead_days", "lifecycle", "notify_version", "overdue_version", "chain_id", "successor_record_id", "chain_root_record_id", "gate"}
SELF_REFERENCE = "@self"

def _ck_is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)

def _ck_nonblank(v):
    return isinstance(v, str) and v.strip() != ""

def _ck_parse_dt(value):
    if not isinstance(value, str):
        return None
    s = value.strip()
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            return None
        return dt
    except ValueError:
        return None

def _ck_dt_ok(value):
    return value is None or _ck_parse_dt(value) is not None

def _validate_checkpoint_object(obj, role, where):
    if role not in CHECKPOINT_ROLES:
        raise ContractError("BAD_CHECKPOINT", f"{where}: invalid role '{role}'")

    _check_keys(obj, CHECKPOINT_FIELDS, where)

    if not _ck_dt_ok(obj.get("due_at")):
        raise ContractError("BAD_CHECKPOINT", f"{where}.due_at: invalid datetime")

    if not _ck_dt_ok(obj.get("planned_at")):
        raise ContractError("BAD_CHECKPOINT", f"{where}.planned_at: invalid datetime")

    lead_days = obj.get("lead_days")
    if lead_days is not None and not (_ck_is_int(lead_days) and lead_days >= 0):
        raise ContractError("BAD_CHECKPOINT", f"{where}.lead_days: must be non-negative int or None")

    lifecycle = obj.get("lifecycle")
    if lifecycle not in CHECKPOINT_LIFECYCLES:
        raise ContractError("BAD_CHECKPOINT", f"{where}.lifecycle: invalid lifecycle '{lifecycle}'")

    notify_version = obj.get("notify_version")
    if not (_ck_is_int(notify_version) and notify_version >= 1):
        raise ContractError("BAD_CHECKPOINT", f"{where}.notify_version: must be int >= 1")

    overdue_version = obj.get("overdue_version")
    if overdue_version is not None and not (_ck_is_int(overdue_version) and overdue_version >= 1):
        raise ContractError("BAD_CHECKPOINT", f"{where}.overdue_version: must be int >= 1 or None")

    chain_id = obj.get("chain_id")
    if not _ck_nonblank(chain_id):
        raise ContractError("BAD_CHECKPOINT", f"{where}.chain_id: must be non-blank string")

    successor_record_id = obj.get("successor_record_id")
    if successor_record_id is not None and not _ck_nonblank(successor_record_id):
        raise ContractError("BAD_CHECKPOINT", f"{where}.successor_record_id: must be non-blank string or None")

    chain_root_record_id = obj.get("chain_root_record_id")
    if not _ck_nonblank(chain_root_record_id):
        raise ContractError("BAD_CHECKPOINT", f"{where}.chain_root_record_id: must be non-blank string")

    gate = obj.get("gate")
    if gate is not None:
        if not isinstance(gate, dict):
            raise ContractError("BAD_CHECKPOINT", f"{where}.gate: must be a dict")
        _validate_checkpoint_gate(gate, where + ".gate")

    _validate_checkpoint_role_table(obj, role, where)

def _validate_checkpoint_role_table(ck, role, where):
    due_at = ck.get("due_at")
    lead_days = ck.get("lead_days")
    overdue_version = ck.get("overdue_version")
    gate = ck.get("gate")
    lifecycle = ck.get("lifecycle")

    if role in {"deadline", "schedule", "pre_stage"}:
        if due_at is None or _ck_parse_dt(due_at) is None:
            raise ContractError("BAD_CHECKPOINT", f"{where}.due_at: required and must parse for role '{role}'")
        if not (_ck_is_int(lead_days) and lead_days >= 0):
            raise ContractError("BAD_CHECKPOINT", f"{where}.lead_days: required non-negative int for role '{role}'")
        if not (_ck_is_int(overdue_version) and overdue_version >= 1):
            raise ContractError("BAD_CHECKPOINT", f"{where}.overdue_version: required int >= 1 for role '{role}'")
        if gate is not None:
            raise ContractError("BAD_CHECKPOINT", f"{where}.gate: must be None for role '{role}'")

    elif role == "goal":
        if gate is not None:
            raise ContractError("BAD_CHECKPOINT", f"{where}.gate: must be None for role 'goal'")
        if not (_ck_is_int(overdue_version) and overdue_version >= 1):
            raise ContractError("BAD_CHECKPOINT", f"{where}.overdue_version: required int >= 1 for role 'goal'")
        if due_at is not None:
            if _ck_parse_dt(due_at) is None:
                raise ContractError("BAD_CHECKPOINT", f"{where}.due_at: must parse if present for role 'goal'")
            if not (_ck_is_int(lead_days) and lead_days >= 0):
                raise ContractError("BAD_CHECKPOINT", f"{where}.lead_days: required non-negative int when due_at is present for role 'goal'")
        else:
            if lead_days is not None:
                raise ContractError("BAD_CHECKPOINT", f"{where}.lead_days: must be None when due_at is None for role 'goal'")

    elif role == "gate":
        if lead_days is not None:
            raise ContractError("BAD_CHECKPOINT", f"{where}.lead_days: must be None for role 'gate'")
        if overdue_version is not None:
            raise ContractError("BAD_CHECKPOINT", f"{where}.overdue_version: must be None for role 'gate'")
        if gate is None or not isinstance(gate, dict):
            raise ContractError("BAD_CHECKPOINT", f"{where}.gate: must be a dict for role 'gate'")

    if lifecycle == "occurred" and role != "schedule":
        raise ContractError("BAD_CHECKPOINT", f"{where}.lifecycle: 'occurred' is only valid for role 'schedule'")
    if role == "schedule" and lifecycle == "completed":
        raise ContractError("BAD_CHECKPOINT", f"{where}.lifecycle: 'completed' is not valid for role 'schedule'")

def _validate_checkpoint_judgment(j, where):
    if not isinstance(j, dict):
        raise ContractError("BAD_TYPE", f"{where} must be a dictionary")
    _check_keys(j, {"judged_at", "judge", "outcome", "note_ref", "conditions_version"}, where)
    
    dt = _ck_parse_dt(j.get("judged_at"))
    if dt is None:
        raise ContractError("BAD_CHECKPOINT", f"{where}.judged_at must be a valid datetime")
        
    judge = j.get("judge")
    if judge not in CHECKPOINT_JUDGES:
        raise ContractError("BAD_CHECKPOINT", f"{where}.judge must be one of the pinned judge names")
        
    if j.get("outcome") not in {"passed", "not_passed", "deferred"}:
        raise ContractError("BAD_CHECKPOINT", f"{where}.outcome must be passed, not_passed, or deferred")
        
    if not _ck_nonblank(j.get("note_ref")):
        raise ContractError("BAD_CHECKPOINT", f"{where}.note_ref must be a non-blank string")
        
    cv = j.get("conditions_version")
    if not _ck_is_int(cv) or cv < 1:
        raise ContractError("BAD_CHECKPOINT", f"{where}.conditions_version must be an integer >= 1")


def _validate_checkpoint_condition(cond, gate, where):
    if not isinstance(cond, dict):
        raise ContractError("BAD_TYPE", f"{where} must be a dictionary")
    _check_keys(cond, {"condition_id", "kind", "metric", "comparator", "value", "window", "subject_record_id", "trigger_relation", "source"}, where)
    
    if not _ck_nonblank(cond.get("condition_id")):
        raise ContractError("BAD_CHECKPOINT", f"{where}.condition_id must be a non-blank string")
        
    kind = cond.get("kind")
    if kind not in {"observation_count", "predecessor_completed", "attestation"}:
        raise ContractError("BAD_CHECKPOINT", f"{where}.kind must be a valid checkpoint condition kind")
        
    metric = cond.get("metric")
    comparator = cond.get("comparator")
    value = cond.get("value")
    window = cond.get("window")
    subject_record_id = cond.get("subject_record_id")
    trigger_relation = cond.get("trigger_relation")
    source = cond.get("source")
    
    if metric is not None and not _ck_nonblank(metric):
        raise ContractError("BAD_CHECKPOINT", f"{where}.metric must be non-blank if present")
    if comparator is not None and comparator not in {"eq", "lte"}:
        raise ContractError("BAD_CHECKPOINT", f"{where}.comparator must be eq or lte if present")
    if value is not None and not _ck_is_int(value):
        raise ContractError("BAD_CHECKPOINT", f"{where}.value must be an integer if present")
    if window is not None and window not in {"fixed_from_start", "rolling"}:
        raise ContractError("BAD_CHECKPOINT", f"{where}.window must be fixed_from_start or rolling if present")
    if subject_record_id is not None and not _ck_nonblank(subject_record_id):
        raise ContractError("BAD_CHECKPOINT", f"{where}.subject_record_id must be non-blank if present")
    if trigger_relation is not None and trigger_relation not in {"same", "other"}:
        raise ContractError("BAD_CHECKPOINT", f"{where}.trigger_relation must be same or other if present")
    if source is not None and not isinstance(source, dict):
        raise ContractError("BAD_CHECKPOINT", f"{where}.source must be a dictionary if present")

    if kind == "observation_count":
        if not _ck_nonblank(metric):
            raise ContractError("BAD_CHECKPOINT", f"{where}.metric is required for observation_count")
        if comparator not in {"eq", "lte"}:
            raise ContractError("BAD_CHECKPOINT", f"{where}.comparator is required for observation_count")
        if not _ck_is_int(value):
            raise ContractError("BAD_CHECKPOINT", f"{where}.value is required for observation_count")
        if window not in {"fixed_from_start", "rolling"}:
            raise ContractError("BAD_CHECKPOINT", f"{where}.window is required for observation_count")
        if subject_record_id is not None:
            raise ContractError("BAD_CHECKPOINT", f"{where}.subject_record_id must be None for observation_count")
        if trigger_relation is not None:
            raise ContractError("BAD_CHECKPOINT", f"{where}.trigger_relation must be None for observation_count")
        if not isinstance(source, dict):
            raise ContractError("BAD_CHECKPOINT", f"{where}.source is required for observation_count")
        _check_keys(source, {"locator", "note"}, where + ".source")
        if not _ck_nonblank(source.get("locator")):
            raise ContractError("BAD_CHECKPOINT", f"{where}.source.locator must be non-blank")
        note = source.get("note")
        if note is not None and not isinstance(note, str):
            raise ContractError("BAD_CHECKPOINT", f"{where}.source.note must be a string or None")

    elif kind == "predecessor_completed":
        if not _ck_nonblank(subject_record_id):
            raise ContractError("BAD_CHECKPOINT", f"{where}.subject_record_id is required for predecessor_completed")
        if trigger_relation not in {"same", "other"}:
            raise ContractError("BAD_CHECKPOINT", f"{where}.trigger_relation is required for predecessor_completed")
        if metric is not None or comparator is not None or value is not None or window is not None or source is not None:
            raise ContractError("BAD_CHECKPOINT", f"{where}: metric, comparator, value, window, source must be None for predecessor_completed")
        
        if trigger_relation == "same":
            start_trigger = gate.get("start_trigger")
            if not isinstance(start_trigger, dict) or start_trigger.get("type") != "predecessor_completion":
                raise ContractError("BAD_CHECKPOINT", f"{where}: trigger_relation 'same' requires gate start_trigger of type predecessor_completion")
            if subject_record_id != start_trigger.get("predecessor_record_id"):
                raise ContractError("BAD_CHECKPOINT", f"{where}: subject_record_id must equal gate start_trigger predecessor_record_id for 'same'")

    elif kind == "attestation":
        if metric is not None or comparator is not None or value is not None or window is not None or subject_record_id is not None or trigger_relation is not None or source is not None:
            raise ContractError("BAD_CHECKPOINT", f"{where}: all specific fields must be None for attestation")

def _validate_checkpoint_gate(gate, where):
    allowed_keys = {
        "start_trigger",
        "observation_start_planned_at",
        "observation_started_at",
        "conditions_version",
        "judgments",
        "observation_period_days",
        "earliest_judgment_at",
        "conditions",
    }
    _check_keys(gate, allowed_keys, where)

    trig = gate.get("start_trigger")
    if not isinstance(trig, dict):
        raise ContractError("BAD_CHECKPOINT", "start_trigger must be a dict")
    trig_type = trig.get("type")
    at_dt = None
    if trig_type == "fixed":
        _check_keys(trig, {"type", "at"}, where + ".start_trigger")
        at_dt = _ck_parse_dt(trig.get("at"))
        if at_dt is None:
            raise ContractError("BAD_CHECKPOINT", "invalid at datetime in fixed start_trigger")
    elif trig_type == "predecessor_completion":
        _check_keys(trig, {"type", "predecessor_record_id"}, where + ".start_trigger")
        if not _ck_nonblank(trig.get("predecessor_record_id")):
            raise ContractError("BAD_CHECKPOINT", "invalid predecessor_record_id")
    else:
        raise ContractError("BAD_CHECKPOINT", "unknown start_trigger type")

    planned_raw = gate.get("observation_start_planned_at")
    if planned_raw is not None:
        planned_dt = _ck_parse_dt(planned_raw)
        if planned_dt is None:
            raise ContractError("BAD_CHECKPOINT", "invalid observation_start_planned_at")
    else:
        planned_dt = None

    started_raw = gate.get("observation_started_at")
    if started_raw is not None:
        started_dt = _ck_parse_dt(started_raw)
        if started_dt is None:
            raise ContractError("BAD_CHECKPOINT", "invalid observation_started_at")
    else:
        started_dt = None

    earliest_raw = gate.get("earliest_judgment_at")
    if earliest_raw is not None:
        earliest_dt = _ck_parse_dt(earliest_raw)
        if earliest_dt is None:
            raise ContractError("BAD_CHECKPOINT", "invalid earliest_judgment_at")
    else:
        earliest_dt = None

    cv = gate.get("conditions_version")
    if not _ck_is_int(cv) or cv < 1:
        raise ContractError("BAD_CHECKPOINT", "conditions_version must be int >= 1")

    judgments = gate.get("judgments")
    if not isinstance(judgments, list):
        raise ContractError("BAD_CHECKPOINT", "judgments must be a list")
    for i, j in enumerate(judgments):
        _validate_checkpoint_judgment(j, f"{where}.judgments[{i}]")

    period = gate.get("observation_period_days")
    if not _ck_is_int(period) or period < 0:
        raise ContractError("BAD_CHECKPOINT", "observation_period_days must be int >= 0")

    conditions = gate.get("conditions")
    if not isinstance(conditions, list) or not conditions:
        raise ContractError("BAD_CHECKPOINT", "conditions must be a non-empty list")
    
    seen_cond_ids = set()
    for i, c in enumerate(conditions):
        if not isinstance(c, dict):
            raise ContractError("BAD_CHECKPOINT", "condition must be a dict")
        _validate_checkpoint_condition(c, gate, f"{where}.conditions[{i}]")
        cid = c.get("condition_id")
        if cid in seen_cond_ids:
            raise ContractError("BAD_CHECKPOINT", "duplicate condition_id")
        seen_cond_ids.add(cid)

    if trig_type == "fixed":
        if planned_raw is None or planned_dt != at_dt:
            raise ContractError("BAD_CHECKPOINT", "fixed trigger requires observation_start_planned_at to match 'at'")
        if started_raw is None and earliest_raw is None:
            raise ContractError("BAD_CHECKPOINT", "earliest_judgment_at required when observation is not started")
    elif trig_type == "predecessor_completion":
        if started_raw is None:
            if planned_raw is not None or earliest_raw is not None:
                raise ContractError("BAD_CHECKPOINT", "unstarted predecessor gate cannot have planned or earliest datetimes")
        else:
            if planned_raw is None or planned_dt != started_dt:
                raise ContractError("BAD_CHECKPOINT", "started predecessor gate requires planned_at to match started_at")

    if earliest_raw is not None and started_raw is not None and earliest_dt < started_dt:
        raise ContractError("BAD_CHECKPOINT", "earliest_judgment_at cannot be before observation_started_at")

    if period == 0 and started_raw is not None:
        if earliest_raw is None or earliest_dt != started_dt:
            raise ContractError("BAD_CHECKPOINT", "period 0 started gate requires earliest_judgment_at to equal started_at")


def _validate_checkpoint_block(judgment, contract_version, where):
    if contract_version != "window/0.2":
        raise ContractError("UNSUPPORTED_VERSION", "the checkpoint block requires contract_version 'window/0.2'")
    if judgment.get("record_kind") != "checkpoint":
        raise ContractError("BAD_CHECKPOINT", "judgment.checkpoint requires judgment.record_kind to be 'checkpoint'")
    
    kr = judgment.get("kind_rule_id")
    if is_absence(kr) or not isinstance(kr, str) or not kr:
        raise ContractError("BAD_CHECKPOINT", "judgment.kind_rule_id must be a plain string for checkpoint records")

    block = judgment.get("checkpoint")
    if not isinstance(block, dict):
        raise ContractError("BAD_CHECKPOINT", "checkpoint must be a dict")
    
    _check_keys(block, {"role", "role_rule_id", "taxonomy_version", "object"}, where + ".checkpoint")

    role = block.get("role")
    if role not in CHECKPOINT_ROLES:
        raise ContractError("BAD_CHECKPOINT", "invalid checkpoint role")

    if not _ck_nonblank(block.get("role_rule_id")):
        raise ContractError("BAD_CHECKPOINT", "invalid role_rule_id")
    if not _ck_nonblank(block.get("taxonomy_version")):
        raise ContractError("BAD_CHECKPOINT", "invalid taxonomy_version")

    obj = block.get("object")
    if not isinstance(obj, dict):
        raise ContractError("BAD_TYPE", "checkpoint object must be a dict")
    
    _validate_checkpoint_object(obj, role, where + ".checkpoint.object")
    return None
