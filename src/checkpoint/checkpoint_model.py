# -*- coding: utf-8 -*-
"""チェックポイント記録のモデル層 (チェックポイント通知の設計・正式採用版に準拠 / 4.0-g1 寄せ).

設計の正本: the checkpoint notification design (adopted form) (2029-12-13 正式採用)
本版の変更:
  - 役割は分類軸 classification.axes.checkpoint_role から読む (最上位の
    checkpoint_role フィールドは使わない)。
  - access_category の必須要求を廃止。4.0-g1 目録には記録ごとの
    アクセス分類フィールドが存在しないため、明示値がある場合だけ
    それに従い、無い場合は「通常参照」相当として扱う (仮置き:
    本番のアクセス判定経路との接続は配置段階の扱い)。
  - parse_iso を本番検証器 _parse_iso8601 に一致させた
    (前後空白の除去、末尾 Z/z の受理、TZ なしは拒否)。
  - CHK-3 は crawler 側 (_check_roots_and_walks) で v1.8 の例外を実装。
本モジュールは次を担う:
  - 合成目録レコードの構造検証 (巡回開始条件としての validate 相当, §6.3-1)
  - 登録・改訂時の検証条件 (§3.3 役割ごとの必須フィールド, §3.5 前段参照の一致規則)
  - 分類弁別 (§3.2 Q1-Q3 と goal/gate の例外) -- T30 用の決定的関数
  - 通知イベントの冪等キー生成 (§5.2 / §5.5)

巡回係は本文 (body) を決して読まない (§6.3-2)。試験の合成レコードにも
body は置かない (型付きメタデータのみで巡回が完結することの実証を兼ねる)。
"""
import hashlib
import json
import re
from datetime import datetime, timezone, timedelta

JST = timezone(timedelta(hours=9))

ROLES = ("goal", "deadline", "schedule", "pre_stage", "gate")
LIFECYCLES = ("pending", "completed", "cancelled", "occurred")
CONDITION_KINDS = ("observation_count", "predecessor_completed", "attestation")

# アクセス分類 (合成目録側の表現)。本番の分類軸の代わりに lab では
# レコードのメタデータとして持つ。§6.3 の規則はこの値を読む。
ACCESS_CATEGORIES = ("通常参照", "目的限定", "明示許可", "禁止", "UNKNOWN")


def role_of(rec):
    """記録のチェックポイント役割を分類軸から読む (4.0-g1 形式)。

    classification.axes.checkpoint_role が CLASSIFIED で node_id が
    既知の役割のときだけその値を返す。それ以外は None。
    本文・日時・gate の有無からの推定はしない (design-review R6-1)。
    """
    if not isinstance(rec, dict):
        return None
    cl = rec.get("classification")
    axes = cl.get("axes") if isinstance(cl, dict) else None
    if not isinstance(axes, dict):
        return None
    entry = axes.get("checkpoint_role")
    if not isinstance(entry, dict):
        return None
    if entry.get("classification_status") != "CLASSIFIED":
        return None
    node = entry.get("node_id")
    return node if node in ROLES else None


def is_checkpoint_record(rec):
    """チェックポイント記録のマーカー判定 (本番検証器 validate_checkpoint
    のマーカー規則と同型): record_kind 段が checkpoint、checkpoint_role
    軸のエントリが存在する、または checkpoint フィールドが存在する。"""
    if not isinstance(rec, dict):
        return False
    if "checkpoint" in rec:
        return True
    cl = rec.get("classification")
    axes = cl.get("axes") if isinstance(cl, dict) else None
    if not isinstance(axes, dict):
        return False
    rk = axes.get("record_kind")
    if isinstance(rk, dict) and rk.get("node_id") == "checkpoint":
        return True
    return "checkpoint_role" in axes


def access_of(rec):
    """記録のアクセス分類を返す。

    4.0-g1 目録の記録には access_category フィールドが無い。明示値が
    ある場合 (lab 合成記録・将来の明示記録) はそれに従い、無い場合は
    「通常参照」相当として扱う (仮置き ― 報告書に明記)。
    """
    if isinstance(rec, dict):
        v = rec.get("access_category")
        if v in ACCESS_CATEGORIES:
            return v
    return "通常参照"


def parse_iso(s):
    """ISO 8601 (TZ必須) を datetime に変換する。TZなし・不正は None。

    本番検証器 schema_v2._parse_iso8601 と同一の受理規則:
    前後空白を除去し、末尾 Z/z を受理し、TZ なしは拒否する。
    """
    if not isinstance(s, str):
        return None
    text = s.strip()
    if not text:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt


def to_jst(dt):
    return dt.astimezone(JST)


def jst_date_of(iso_str):
    """ISO 文字列の JST 暦日 (date) を返す。"""
    dt = parse_iso(iso_str)
    if dt is None:
        return None
    return to_jst(dt).date()


# ---------------------------------------------------------------------------
# 構造検証 (巡回開始条件) -- §6.3-1 の validate_index 相当
# ---------------------------------------------------------------------------

def validate_catalog(catalog):
    """目録の構造的整合性を検証し、問題の列を返す (空なら検証成功)。

    4.0-g1 形式への寄せ:
      - 全記録に共通する検査は record_id の存在と重複だけとする
        (access_category は要求しない。state は存在する場合だけ値域を
        検査する ― 本番目録の通常記録は checkpoint を持たず、それを
        理由に巡回全体を止めない)。
      - チェックポイント記録 (マーカーあり) については、巡回が実際に
        読む記録 (ACTIVE かつアクセス許可あり) だけ checkpoint の
        構造検証を行う。読まない記録の checkpoint には触れない
        (design-review R1-2 の規律を維持)。
    """
    problems = []
    if not isinstance(catalog, dict):
        return ["catalog is not an object"]
    records = catalog.get("records")
    if not isinstance(records, list):
        return ["catalog.records is not a list"]
    seen = set()
    for i, rec in enumerate(records):
        if not isinstance(rec, dict):
            problems.append("records[%d] is not an object" % i)
            continue
        rid = rec.get("record_id")
        if not isinstance(rid, str) or not rid:
            problems.append("records[%d] has no record_id" % i)
            continue
        if rid in seen:
            problems.append("duplicate record_id: %s" % rid)
        seen.add(rid)
        st = rec.get("state")
        if st is not None and st not in ("ACTIVE", "STALE", "MISSING"):
            problems.append("%s: invalid freshness state %r" % (rid, st))
        if not is_checkpoint_record(rec):
            continue
        readable = st == "ACTIVE" and access_of(rec) in ("通常参照", "明示許可")
        if readable:
            ck = rec.get("checkpoint")
            if ck is not None and not isinstance(ck, dict):
                problems.append("%s: checkpoint is not an object" % rid)
            elif ck is None:
                if role_of(rec) is not None:
                    # 役割を分類軸で宣言しているのに本体ブロックが無い
                    # 不整合 (F-306-1 の 4.0-g1 形)。
                    problems.append(
                        "%s: checkpoint_role declared (%r) but checkpoint block "
                        "is missing or null" % (rid, role_of(rec)))
            else:
                problems.extend(_validate_checkpoint_structure(rid, rec, ck))
    return problems


def _validate_checkpoint_structure(rid, rec, ck):
    """巡回が参照する型付きフィールド全体の構造検証 (design-review R1)。

    validate_registration (書き込み側の関門) と同じ形の規則を、巡回開始時の
    目録検証として独立に適用する。対象は巡回係が実際に読むフィールド:
    notify_version / overdue_version / lifecycle / checkpoint_role /
    gate.conditions_version / gate.conditions (空配列は不正) /
    役割に応じた due_at の必須性 / trigger に応じた門の日時 /
    search など表示用メタデータの型。
    """
    problems = []

    def add(msg):
        problems.append("%s: %s" % (rid, msg))

    # 表示用メタデータ (§6.3-4): search はオブジェクト、title は文字列
    search = rec.get("search")
    if search is not None:
        if not isinstance(search, dict):
            add("search is not an object: %r" % (search,))
        elif search.get("title") is not None \
                and not isinstance(search.get("title"), str):
            add("search.title is not a string: %r" % (search.get("title"),))

    role = role_of(rec)
    if role not in ROLES:
        add("checkpoint_role missing or invalid (classification axis): %r" % (role,))
        role = None

    # 型付き不在: フィールドは必ず存在する (§3.3)
    for f in ("due_at", "planned_at", "lead_days", "lifecycle",
              "notify_version", "overdue_version", "chain_id",
              "successor_record_id", "chain_root_record_id", "gate"):
        if f not in ck:
            add("checkpoint field missing (typed absence violated): %s" % f)

    lifecycle = ck.get("lifecycle")
    if lifecycle not in LIFECYCLES:
        add("lifecycle missing or invalid: %r" % (lifecycle,))
    elif role is not None:
        if lifecycle == "occurred" and role != "schedule":
            add("lifecycle occurred is schedule-only")
        if lifecycle == "completed" and role == "schedule":
            add("schedule never uses lifecycle completed")

    if not _is_pos_int(ck.get("notify_version")):
        add("notify_version missing or not a positive integer: %r"
            % (ck.get("notify_version"),))

    due = ck.get("due_at")
    if due is not None and parse_iso(due) is None:
        add("due_at is not ISO 8601 with TZ: %r" % (due,))
    if ck.get("planned_at") is not None \
            and parse_iso(ck.get("planned_at")) is None:
        add("planned_at is not ISO 8601 with TZ: %r" % (ck.get("planned_at"),))

    lead = ck.get("lead_days")
    if role == "gate":
        if lead is not None:
            add("gate must have lead_days null: %r" % (lead,))
        if ck.get("overdue_version") is not None:
            add("gate must have overdue_version null: %r"
                % (ck.get("overdue_version"),))
    elif role is not None:
        if not _is_pos_int(ck.get("overdue_version")):
            add("overdue_version missing or not a positive integer: %r"
                % (ck.get("overdue_version"),))
        if role in ("deadline", "schedule", "pre_stage") and due is None:
            add("%s requires due_at (null rejected)" % role)
        if due is not None:
            if not _is_nonneg_int(lead):
                add("lead_days missing or invalid for a dated checkpoint: %r"
                    % (lead,))
        elif role == "goal" and lead is not None:
            add("goal without due_at must have lead_days null: %r" % (lead,))

    if not isinstance(ck.get("chain_id"), str) or not ck.get("chain_id"):
        add("chain_id must be a non-empty string: %r" % (ck.get("chain_id"),))
    if not isinstance(ck.get("chain_root_record_id"), str) \
            or not ck.get("chain_root_record_id"):
        add("chain_root_record_id must be a non-empty string: %r"
            % (ck.get("chain_root_record_id"),))
    succ = ck.get("successor_record_id")
    if succ is not None and (not isinstance(succ, str) or not succ):
        add("successor_record_id must be a record_id or null: %r" % (succ,))

    gate = ck.get("gate")
    if role == "gate":
        if not isinstance(gate, dict):
            add("gate role requires the gate block")
        else:
            for e in _validate_gate_block(gate):
                add("gate block: %s" % e)
    elif gate is not None:
        add("gate block is gate-role only")

    return problems


# ---------------------------------------------------------------------------
# 登録・改訂の検証条件 -- §3.3 / §3.5 (書き込み側の関門, Fail Closed)
# ---------------------------------------------------------------------------

def _is_pos_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


def _is_nonneg_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def validate_registration(rec):
    """チェックポイント記録の登録・改訂の検証条件 (§3.3/§3.5)。

    違反の列を返す。空でなければ書き込みは Fail Closed に拒否される。
    巡回係はこの検証を行わない (書き込みは当個体の適法な改訂経路の領分)。
    lab では合成 fixture の生成側と、検証条件そのものの試験に使う。
    """
    errs = []
    ck = rec.get("checkpoint")
    if not isinstance(ck, dict):
        return ["checkpoint object missing"]
    role = role_of(rec)
    if role not in ROLES:
        errs.append("invalid checkpoint_role (classification axis): %r" % (role,))
        return errs

    # 型付き不在: フィールドは必ず存在し、null 可否は役割で決まる。
    for f in ("due_at", "planned_at", "lead_days", "lifecycle",
              "notify_version", "overdue_version", "chain_id",
              "successor_record_id", "chain_root_record_id", "gate"):
        if f not in ck:
            errs.append("field missing (typed absence violated): %s" % f)

    due = ck.get("due_at")
    lead = ck.get("lead_days")
    if due is not None and parse_iso(due) is None:
        errs.append("due_at is not ISO 8601 with TZ: %r" % (due,))
    if ck.get("planned_at") is not None and parse_iso(ck.get("planned_at")) is None:
        errs.append("planned_at is not ISO 8601 with TZ")

    lifecycle = ck.get("lifecycle")
    if lifecycle not in LIFECYCLES:
        errs.append("invalid lifecycle: %r" % (lifecycle,))
    if lifecycle == "occurred" and role != "schedule":
        errs.append("occurred is schedule-only")
    if lifecycle == "completed" and role == "schedule":
        errs.append("schedule never uses completed")

    if not _is_pos_int(ck.get("notify_version")):
        errs.append("notify_version must be a positive integer")

    if not isinstance(ck.get("chain_id"), str) or not ck.get("chain_id"):
        errs.append("chain_id must be a non-empty string")
    if not isinstance(ck.get("chain_root_record_id"), str) or not ck.get("chain_root_record_id"):
        errs.append("chain_root_record_id must be a non-empty string")
    succ = ck.get("successor_record_id")
    if succ is not None and (not isinstance(succ, str) or not succ):
        errs.append("successor_record_id must be a record_id or null")

    # 役割ごとの必須条件 (§3.3 登録の必須条件)
    if role in ("deadline", "schedule", "pre_stage"):
        if due is None:
            errs.append("%s requires due_at (null rejected)" % role)
        if role in ("deadline", "schedule") and not _is_nonneg_int(lead):
            errs.append("%s requires lead_days (non-negative integer)" % role)
    if role == "goal":
        if due is None:
            if lead is not None:
                errs.append("goal without due_at must have lead_days null")
        else:
            if not _is_nonneg_int(lead):
                errs.append("goal with due_at requires lead_days")
    if role == "gate":
        if lead is not None:
            errs.append("gate must have lead_days null")
        if ck.get("overdue_version") is not None:
            errs.append("gate must have overdue_version null")
        gate = ck.get("gate")
        if not isinstance(gate, dict):
            errs.append("gate role requires the gate block")
        else:
            errs.extend(_validate_gate_block(gate))
    else:
        if ck.get("gate") is not None:
            errs.append("gate block is gate-role only")
        if not _is_pos_int(ck.get("overdue_version")):
            errs.append("overdue_version must be a positive integer (non-gate)")
    return errs


def _validate_gate_block(g):
    errs = []
    trig = g.get("start_trigger")
    if not isinstance(trig, dict) or trig.get("type") not in ("fixed", "predecessor_completion"):
        errs.append("gate.start_trigger.type invalid")
        trig = {}
    if trig.get("type") == "fixed" and parse_iso(trig.get("at")) is None:
        errs.append("gate.start_trigger.at must be ISO 8601 with TZ (fixed)")
    if trig.get("type") == "predecessor_completion":
        # 前段参照は後続処理 (_check_gate_references 等) が識別子 (辞書キー)
        # として使う値である。存在・真偽ではなく非空文字列であることを
        # 検証側で型保証する (design-review R1-1: 配列等が素通りすると巡回が
        # TypeError: unhashable type で例外終了する)。
        pred = trig.get("predecessor_record_id")
        if not isinstance(pred, str) or not pred:
            errs.append("gate.start_trigger.predecessor_record_id must be a non-empty string")
    if not _is_pos_int(g.get("conditions_version")):
        errs.append("gate.conditions_version must be a positive integer")
    if not _is_nonneg_int(g.get("observation_period_days")):
        errs.append("gate.observation_period_days must be a non-negative integer")
    for f in ("observation_start_planned_at", "observation_started_at", "earliest_judgment_at"):
        v = g.get(f)
        if v is not None and parse_iso(v) is None:
            errs.append("gate.%s is not ISO 8601 with TZ" % f)
    # trigger に応じた門の日時の必須性 (§3.5; design-review R1): fixed では最短判定日は
    # 登録時に (予定開始+期間で) 計算して値として持つ。前段完了 trigger では、
    # 開始実績が埋まった時点で最短判定日も値として持たなければならない。
    ej = g.get("earliest_judgment_at")
    if trig.get("type") == "fixed" and ej is None:
        errs.append("gate.earliest_judgment_at required for fixed trigger")
    if trig.get("type") == "predecessor_completion" \
            and g.get("observation_started_at") is not None and ej is None:
        errs.append("gate.earliest_judgment_at required once observation started")
    jud = g.get("judgments")
    if not isinstance(jud, list):
        errs.append("gate.judgments must be a list")
    else:
        for j in jud:
            if not isinstance(j, dict):
                errs.append("gate.judgments entry invalid")
                continue
            if j.get("outcome") not in ("passed", "not_passed", "deferred"):
                errs.append("gate.judgments entry invalid")
            if not _is_pos_int(j.get("conditions_version")):
                errs.append("gate.judgments entry needs conditions_version")
    conds = g.get("conditions")
    if not isinstance(conds, list) or not conds:
        errs.append("gate.conditions must be a non-empty list")
        return errs
    trig_pred = trig.get("predecessor_record_id")
    for c in conds:
        errs.extend(_validate_condition(c, trig_pred))
    return errs


def _validate_condition(c, trig_pred):
    errs = []
    if not isinstance(c, dict):
        return ["condition is not an object"]
    if not isinstance(c.get("condition_id"), str) or not c.get("condition_id"):
        errs.append("condition_id must be a non-empty string")
    kind = c.get("kind")
    if kind not in CONDITION_KINDS:
        errs.append("invalid condition kind: %r" % (kind,))
        return errs
    if kind == "observation_count":
        if not isinstance(c.get("metric"), str) or not c.get("metric"):
            errs.append("observation_count requires metric")
        if c.get("comparator") not in ("eq", "lte"):
            errs.append("observation_count requires comparator eq/lte")
        if not isinstance(c.get("value"), int) or isinstance(c.get("value"), bool):
            errs.append("observation_count requires integer value")
        if c.get("window") not in ("fixed_from_start", "rolling"):
            errs.append("observation_count requires window")
        src = c.get("source")
        if not isinstance(src, dict) or not src.get("locator"):
            errs.append("observation_count requires source.locator (D9: named source)")
        if c.get("subject_record_id") is not None or c.get("trigger_relation") is not None:
            errs.append("observation_count: subject/trigger_relation must be null")
    elif kind == "predecessor_completed":
        # subject_record_id は後続処理が識別子 (辞書キー) として使う値。
        # 非空文字列であることを検証側で型保証する (design-review R1-1)。
        subj = c.get("subject_record_id")
        if not isinstance(subj, str) or not subj:
            errs.append("predecessor_completed requires subject_record_id (non-empty string)")
        # §3.5 前段参照の一致規則: trigger_relation は必須 (型付き標識だけで完結)。
        tr = c.get("trigger_relation")
        if tr not in ("same", "other"):
            errs.append("predecessor_completed requires trigger_relation same/other")
        elif tr == "same" and trig_pred is not None and c.get("subject_record_id") != trig_pred:
            errs.append("trigger_relation=same but subject != start_trigger predecessor")
        for f in ("metric", "comparator", "value", "window", "source"):
            if c.get(f) is not None:
                errs.append("predecessor_completed: %s must be null" % f)
    else:  # attestation
        for f in ("metric", "comparator", "value", "window", "subject_record_id",
                  "trigger_relation", "source"):
            if c.get(f) is not None:
                errs.append("attestation: %s must be null" % f)
    return errs


# ---------------------------------------------------------------------------
# 分類弁別 -- §3.2 (T30)
# ---------------------------------------------------------------------------

def classify_candidate(desc):
    """到達点の記述から checkpoint かどうかと役割を弁別する決定的関数。

    desc のキー:
      body_subject: "arrival_point" (到達点そのものが主体) | "context" (経緯が主体)
      refers_single_moment: 単一の日時/日に結びつくか
      is_future_spec: 未来への指定か (過去の出来事の記録ではないか)
      needs_judgment: 通過が誰かの判定で決まるか
      has_concrete_attainment: 到達状態が具体的に記述できるか
      is_chain_root: 鎖の根か
      in_chain: 鎖に属するか (後段を持つ/前提として参照される)
      has_successor_or_referenced: 同上
      is_temporal_constraint: 独立に監視すべき時間的拘束か
      is_moment_arrival: 時点の到来そのものか
    戻り値: (is_checkpoint: bool, role or None, reason: str)
    """
    if desc.get("body_subject") != "arrival_point":
        return (False, None, "Q3: context is the subject -> not checkpoint")
    # gate の例外 (§3.2): 判定依存なら日時未定でも checkpoint。
    if desc.get("needs_judgment"):
        return (True, "gate", "gate exception: passage decided by judgment")
    if not desc.get("is_future_spec"):
        return (False, None, "Q2: record of a past event -> not checkpoint")
    if not desc.get("refers_single_moment"):
        # goal の例外 (§3.2, v1.6): 具体的な到達状態を持つ鎖の根は日付なしでも可。
        if desc.get("is_chain_root") and desc.get("has_concrete_attainment"):
            return (True, "goal", "goal exception: concrete attainment state, chain root")
        return (False, None, "Q1: no single moment and no concrete attainment -> anchor, not checkpoint")
    # 主役割の決定手順 (§3.2.1): gate > pre_stage > goal > deadline/schedule
    if desc.get("in_chain") and desc.get("has_successor_or_referenced"):
        return (True, "pre_stage", "main-role order 2: stage inside a chain")
    if desc.get("is_chain_root") and desc.get("has_concrete_attainment"):
        return (True, "goal", "main-role order 3: chain-terminal attainment state")
    if desc.get("is_chain_root") and desc.get("is_temporal_constraint"):
        # v1.8 §3.2.1: 終端が到達状態ではなく独立した時間的拘束そのもの
        # である場合は deadline (CHK-3(ii) 例外の対象)。到達状態として
        # 記述できる終端には例外を適用しない (T42)。
        return (True, "deadline",
                "main-role order 4 (v1.8): chain terminal is an independent "
                "temporal constraint, not an attainment state")
    if desc.get("is_chain_root"):
        return (True, "goal", "main-role order 3: chain-terminal attainment state")
    if desc.get("is_moment_arrival"):
        return (True, "schedule", "main-role order 4: arrival of a moment")
    if desc.get("is_temporal_constraint"):
        return (True, "deadline", "main-role order 4: independent temporal constraint")
    return (True, "deadline", "default: temporal specification")


# ---------------------------------------------------------------------------
# 冪等キー -- §5.2 / §5.5
# ---------------------------------------------------------------------------

def lead_time_key(rec):
    ck = rec["checkpoint"]
    return [rec["record_id"], ck["notify_version"], "lead_time", ck["due_at"], ck["lead_days"]]


def overdue_key(rec):
    ck = rec["checkpoint"]
    return [rec["record_id"], ck["overdue_version"], "overdue", ck["due_at"]]


def gate_event_key(rec, event_kind):
    ck = rec["checkpoint"]
    g = ck["gate"]
    return [rec["record_id"], ck["notify_version"], g["conditions_version"],
            event_kind, g["earliest_judgment_at"]]


def key_str(key):
    return json.dumps(key, ensure_ascii=False, separators=(",", ":"))


def fingerprint(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(json.dumps(p, ensure_ascii=False, sort_keys=True).encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()
