# -*- coding: utf-8 -*-
"""チェックポイント巡回係 (チェックポイント通知の設計・正式採用版に準拠 / 4.0-g1 寄せ).

設計の正本: the checkpoint notification design (adopted form) (2029-12-13 正式採用)
本版の変更:
  - 役割は分類軸 (checkpoint_role 軸) から読む。
  - access_category は必須としない (M.access_of: 明示値があれば従い、
    無ければ通常参照相当)。
  - CHK-3 に v1.8 の例外を実装: 複数記録の鎖の根は goal、または
    due_at を持つ deadline (独立した時間的拘束)。それ以外の役割の
    根は従来どおり root_mismatch。
  - §5.1 リードタイム (JST・暦日ベース, 通知日 = due_at の日付 - lead_days)
  - §5.2 通知 Outbox と配送保証 (案B: 永続記録付き best-effort)
  - §5.3 変更への追随 / §5.4 遅延と徒過 (Q11 案B・併記)
  - §5.5 門の通知意味論 (出来事別の独立キー, 案C)
  - §6.3 読み取り規則 (検証済み目録・本文を読まない・許可と鮮度)
  - §4.5 鎖の整合性検査 CHK-1..7

保証水準は best-effort である。到達確認は現行機構では通常得られず、
`delivered` は肯定的な到達確認が得られた場合にだけ付く (§5.2)。
成否不明のイベントは自動再送しない。

配送は transport オブジェクトに委ねる:
  - FileTransport: 束ね payload を mailbox (JSONL) へ書く
    (= 見張り hook が主チャネルへ wake する payload の模擬)
  - FailTransport: 常に配送失敗
  - Crash*Transport: 試行記録の保存直後にプロセスが死ぬ状況の再現 (T7/T11/T29)
巡回係は図書館の記録を書かない。書くのは自係状態だけである。
"""
import fcntl
import json
import os
import sys
from datetime import datetime, time as dtime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import checkpoint_model as M  # noqa: E402

JST = M.JST
WINDOW_START = dtime(6, 30)
WINDOW_END = dtime(21, 30)

TERMINAL_STATES = ("sent", "delivered", "outcome_unknown", "exhausted")


class DeliveryError(Exception):
    pass


# ---------------------------------------------------------------------------
# Transports
# ---------------------------------------------------------------------------

class FileTransport:
    """束ね payload を mailbox ファイルへ追記する (hook wake の模擬)。"""

    def __init__(self, mailbox_path):
        self.mailbox_path = mailbox_path

    def deliver(self, payload):
        line = json.dumps(payload, ensure_ascii=False)
        with open(self.mailbox_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())


class FailTransport:
    def deliver(self, payload):
        raise DeliveryError("simulated delivery failure")


class CrashAfterSendTransport:
    """配送 (mailbox 書き込み) の直後、結果を状態へ書く前にプロセスが死ぬ。"""

    def __init__(self, mailbox_path):
        self.inner = FileTransport(mailbox_path)

    def deliver(self, payload):
        self.inner.deliver(payload)
        os._exit(70)


class CrashBeforeSendTransport:
    """試行記録の保存直後、配送の前にプロセスが死ぬ。"""

    def deliver(self, payload):
        os._exit(70)


# ---------------------------------------------------------------------------
# 状態の永続化 (原子書き込み: tmp -> fsync -> rename -> dir fsync, §5.2)
# ---------------------------------------------------------------------------

def atomic_write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    dirfd = os.open(os.path.dirname(path) or ".", os.O_RDONLY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)


def load_state(state_dir):
    path = os.path.join(state_dir, "checkpoint_crawler_state.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"outbox": {}, "findings_seen": {}, "deliveries": [], "delivery_seq": 0}


def save_state(state_dir, state):
    os.makedirs(state_dir, exist_ok=True)
    atomic_write_json(os.path.join(state_dir, "checkpoint_crawler_state.json"), state)


# ---------------------------------------------------------------------------
# 設定 (§5.2 再試行上限: max_attempts は巡回係の自係設定)
# ---------------------------------------------------------------------------

def load_config(state_dir):
    path = os.path.join(state_dir, "config.json")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def valid_max_attempts(cfg):
    v = cfg.get("max_attempts")
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


# ---------------------------------------------------------------------------
# 所見
# ---------------------------------------------------------------------------

class Findings:
    def __init__(self, state):
        self.state = state
        self.new = []

    def raise_once(self, ftype, record_id, detail, now_iso):
        fp = M.fingerprint(ftype, record_id, detail)
        if fp in self.state["findings_seen"]:
            return
        entry = {"type": ftype, "record_id": record_id,
                 "detail": detail, "first_seen_at": now_iso}
        self.state["findings_seen"][fp] = entry
        self.new.append(entry)


# ---------------------------------------------------------------------------
# 読み取り規則 (§6.3): 許可と鮮度。本文は決して読まない。
# ---------------------------------------------------------------------------

def read_view(rec, findings, now_iso):
    """レコードの巡回用ビューを返す。読めない場合は None と理由を返す。

    戻り値: (view or None, reason or None)
    view は型付きメタデータだけ (record_id/state/role/checkpoint/search.title)。
    """
    cat = M.access_of(rec)
    if cat == "禁止":
        return None, "forbidden_category"      # checkpoint object を読まない
    if cat == "目的限定":
        # §6.3-3 / design-review 条件4: system_operation が正式に確立するまでは読まない。
        return None, "purpose_limited_not_read"
    if cat == "UNKNOWN":
        findings.raise_once("access_unverified", rec["record_id"],
                            "access permission unknown; not notified", now_iso)
        return None, "access_unknown"
    # 通常参照 / 明示許可
    if rec.get("state") == "STALE":
        findings.raise_once("stale_record", rec["record_id"],
                            "STALE record excluded from normal notification", now_iso)
        return None, "stale"
    if rec.get("state") == "MISSING":
        findings.raise_once("missing_record", rec["record_id"],
                            "MISSING record not notified", now_iso)
        return None, "missing"
    if not M.is_checkpoint_record(rec):
        return None, "not_checkpoint"
    ck = rec.get("checkpoint")
    if ck is None:
        return None, "not_checkpoint"
    search = rec.get("search")
    title = search.get("title") if isinstance(search, dict) else None
    if not isinstance(title, str) or not title:
        title = rec["record_id"]
    return {
        "record_id": rec["record_id"],
        "state": rec["state"],
        "access_category": cat,
        "role": M.role_of(rec),
        "title": title,
        "checkpoint": ck,
    }, None


# ---------------------------------------------------------------------------
# 鎖の整合性検査 (§4.5 CHK-1..7 + §4.2 順序不整合)
# ---------------------------------------------------------------------------

def run_chain_checks(views, catalog_by_id, findings, now_iso):
    by_id = {v["record_id"]: v for v in views}

    def target_view(rid):
        return by_id.get(rid)

    for v in views:
        ck = v["checkpoint"]
        succ = ck.get("successor_record_id")
        if succ is not None:
            if succ not in catalog_by_id:
                findings.raise_once("missing_reference", v["record_id"],
                                    "CHK-1 successor %s not in catalog" % succ, now_iso)
            else:
                tv = target_view(succ)
                if tv is not None:
                    if tv["checkpoint"].get("chain_id") != ck.get("chain_id"):
                        findings.raise_once(
                            "cross_chain_reference", v["record_id"],
                            "CHK-2 successor %s in another chain" % succ, now_iso)
                    if tv["checkpoint"].get("lifecycle") == "cancelled":
                        findings.raise_once(
                            "cancelled_reference", v["record_id"],
                            "CHK-5 successor %s is cancelled" % succ, now_iso)
                    # §4.2 順序不整合 (後段の due_at が前段より早い)
                    d1, d2 = ck.get("due_at"), tv["checkpoint"].get("due_at")
                    if d1 and d2 and M.parse_iso(d2) < M.parse_iso(d1):
                        findings.raise_once(
                            "order_inconsistency", v["record_id"],
                            "successor due_at %s earlier than own due_at %s" % (d2, d1),
                            now_iso)
        _check_gate_references(v, catalog_by_id, by_id, findings, now_iso)

    _check_roots_and_walks(views, by_id, findings, now_iso)


def _check_gate_references(v, catalog_by_id, by_id, findings, now_iso):
    ck = v["checkpoint"]
    if v["role"] != "gate":
        return
    g = ck.get("gate") or {}
    trig = g.get("start_trigger") or {}
    refs = []
    if trig.get("type") == "predecessor_completion" and trig.get("predecessor_record_id"):
        refs.append(("start_trigger", trig["predecessor_record_id"]))
    for c in g.get("conditions") or []:
        if c.get("kind") == "predecessor_completed" and c.get("subject_record_id"):
            refs.append(("condition:%s" % c.get("condition_id"), c["subject_record_id"]))
    # CHK-7: 前段参照そのものの健全性
    for label, rid in refs:
        if rid not in catalog_by_id:
            findings.raise_once("missing_reference", v["record_id"],
                                "CHK-7 %s -> %s not in catalog" % (label, rid), now_iso)
            continue
        tv = by_id.get(rid)
        trec = catalog_by_id[rid]
        if tv is not None and tv["checkpoint"].get("lifecycle") == "cancelled":
            findings.raise_once("cancelled_reference", v["record_id"],
                                "CHK-7 %s -> %s is cancelled" % (label, rid), now_iso)
        elif trec.get("state") in ("STALE", "MISSING") or tv is None:
            findings.raise_once("unverified_reference", v["record_id"],
                                "CHK-7 %s -> %s cannot be verified" % (label, rid), now_iso)
    # CHK-6: 型付き標識だけで機械判定する (本文は読まない)
    trig_pred = trig.get("predecessor_record_id") if trig.get("type") == "predecessor_completion" else None
    for c in g.get("conditions") or []:
        if c.get("kind") != "predecessor_completed":
            continue
        tr = c.get("trigger_relation")
        subj = c.get("subject_record_id")
        if tr == "same" and trig_pred is not None and subj != trig_pred:
            findings.raise_once("predecessor_mismatch", v["record_id"],
                                "CHK-6 condition %s declares same but subject %s != trigger %s"
                                % (c.get("condition_id"), subj, trig_pred), now_iso)
        if tr == "other" and trig_pred is not None and subj == trig_pred:
            findings.raise_once("predecessor_mismatch", v["record_id"],
                                "CHK-6 condition %s declares other but subject == trigger %s"
                                % (c.get("condition_id"), trig_pred), now_iso)
    # §4.4: 前段の完了と後段の開始フィールドの整合
    if trig_pred is not None:
        tv = by_id.get(trig_pred)
        if tv is not None:
            pred_done = tv["checkpoint"].get("lifecycle") == "completed"
            started = g.get("observation_started_at") is not None
            if pred_done and not started:
                findings.raise_once("predecessor_mismatch", v["record_id"],
                                    "CHK-6 predecessor completed but observation_started_at is null",
                                    now_iso)
            if not pred_done and started:
                findings.raise_once("predecessor_mismatch", v["record_id"],
                                    "CHK-6 observation started but predecessor not completed",
                                    now_iso)


def _check_roots_and_walks(views, by_id, findings, now_iso):
    # 後段として指されている記録の集合 (分岐検出用)
    pointed_by = {}
    for v in views:
        succ = v["checkpoint"].get("successor_record_id")
        if succ is not None:
            pointed_by.setdefault(succ, []).append(v["record_id"])
    for succ, sources in pointed_by.items():
        if len(sources) > 1:
            findings.raise_once("chain_unreachable", succ,
                                "CHK-3 non-linear: pointed by %s" % ",".join(sorted(sources)),
                                now_iso)
    chains = {}
    for v in views:
        chains.setdefault(v["checkpoint"].get("chain_id"), []).append(v)
    for chain_id, members in chains.items():
        member_ids = {m["record_id"] for m in members}
        standalone = (
            len(members) == 1
            and members[0]["record_id"] == chain_id
            and members[0]["checkpoint"].get("successor_record_id") is None
            and members[0]["record_id"] not in pointed_by
        )
        if standalone:
            m = members[0]
            if m["checkpoint"].get("chain_root_record_id") != m["record_id"]:
                findings.raise_once("root_mismatch", m["record_id"],
                                    "CHK-3 standalone record root is not itself", now_iso)
            continue
        roots = {m["checkpoint"].get("chain_root_record_id") for m in members}
        if len(roots) != 1:
            for m in members:
                findings.raise_once("root_mismatch", m["record_id"],
                                    "CHK-3 chain members disagree on root", now_iso)
            continue
        root_id = roots.pop()
        root = by_id.get(root_id)
        if root is None or root_id not in member_ids:
            for m in members:
                findings.raise_once("root_mismatch", m["record_id"],
                                    "CHK-3 root %s not a readable chain member" % root_id, now_iso)
            continue
        # CHK-3(ii) v1.8: 根は goal が原則。例外として、due_at を持つ
        # deadline (独立した時間的拘束そのものが終端) も根になれる。
        # due_at/lead_days の存在・型は目録検証 (構造検証) が担い、
        # ここでは役割と due_at の有無だけを見る (意味的な弁別の
        # 正しさは登録側の責任であり、CHK-3 の通過はそれを証明しない
        # ― §4.5「CHK-3 の通過の意味」)。
        root_role = root["role"]
        root_ok = (
            root["checkpoint"].get("chain_root_record_id") == root_id
            and (root_role == "goal"
                 or (root_role == "deadline"
                     and root["checkpoint"].get("due_at") is not None))
        )
        if not root_ok:
            findings.raise_once("root_mismatch", root_id,
                                "CHK-3 root is not a goal, nor a deadline with "
                                "due_at (v1.8 exception), pointing at itself",
                                now_iso)
        # 到達可能性の歩行 (CHK-3(iii)) と循環 (CHK-4)
        for m in members:
            seen = set()
            cur = m
            ok = False
            while True:
                if cur["record_id"] in seen:
                    findings.raise_once("cycle", m["record_id"],
                                        "CHK-4 cycle detected in chain walk", now_iso)
                    ok = True  # cycle は CHK-4 が担う
                    break
                seen.add(cur["record_id"])
                succ = cur["checkpoint"].get("successor_record_id")
                if succ is None:
                    ok = (cur["record_id"] == root_id)
                    break
                nxt = by_id.get(succ)
                if nxt is None:
                    ok = True  # 読めない先は検証不能として歩行を打ち切る (CHK-1/7 が別途担う)
                    break
                if nxt["checkpoint"].get("chain_id") != chain_id:
                    ok = True  # cross-chain は CHK-2 が担う
                    break
                if nxt["checkpoint"].get("lifecycle") == "cancelled":
                    findings.raise_once("chain_unreachable", m["record_id"],
                                        "CHK-3 walk enters cancelled record %s" % succ, now_iso)
                    ok = True
                    break
                cur = nxt
            if not ok:
                findings.raise_once("chain_unreachable", m["record_id"],
                                    "CHK-3 walk does not reach root %s" % root_id, now_iso)


# ---------------------------------------------------------------------------
# 門の条件評価 (§3.5 / §5.5)。係は成否を述べられる範囲でのみ述べる。
# ---------------------------------------------------------------------------

def evaluate_conditions(view, catalog_by_id, views_by_id):
    """(met_ids, unmet_ids, unverified_ids) を返す。

    - observation_count: D9 により現段階では一律に未確認 (出所の有無を問わない)。
    - attestation: 検証手段がないため常に未確認。
    - predecessor_completed: 対象の lifecycle が completed なら成立。
      対象が読めない/鮮度不良なら未確認 (§4.5 CHK-7 の規律: 完了と推定しない)。
      取消済みは「完了することはない」ため未達として扱う (解釈は報告書に明記)。
    """
    g = view["checkpoint"]["gate"]
    met, unmet, unverified = [], [], []
    for c in g.get("conditions") or []:
        cid = c.get("condition_id")
        kind = c.get("kind")
        if kind in ("observation_count", "attestation"):
            unverified.append(cid)
        elif kind == "predecessor_completed":
            subj = c.get("subject_record_id")
            trec = catalog_by_id.get(subj)
            tv = views_by_id.get(subj)
            if trec is None or tv is None or trec.get("state") in ("STALE", "MISSING"):
                unverified.append(cid)
            elif tv["checkpoint"].get("lifecycle") == "completed":
                met.append(cid)
            else:
                unmet.append(cid)
    return met, unmet, unverified


# ---------------------------------------------------------------------------
# イベント生成 (§5.1/§5.4/§5.5)。同じキーでは二度と新しいイベントを作らない。
# ---------------------------------------------------------------------------

def ensure_event(state, key, view, event_kind, now_iso, named=None):
    ks = M.key_str(key)
    if ks in state["outbox"]:
        return state["outbox"][ks], False
    ev = {
        "key": key,
        "key_str": ks,
        "record_id": view["record_id"],
        "event_kind": event_kind,
        "state": "pending",
        "attempts": [],
        "blocked": None,
        "created_at": now_iso,
        "named_conditions": named or [],
    }
    state["outbox"][ks] = ev
    return ev, True


def derive_events(state, views, catalog_by_id, views_by_id, now, now_iso,
                  findings=None):
    created = []
    today = M.to_jst(now).date()
    for v in views:
        ck = v["checkpoint"]
        if ck.get("lifecycle") != "pending":
            continue
        role = v["role"]
        if role == "gate":
            g = ck.get("gate") or {}
            ej = g.get("earliest_judgment_at")
            ej_dt = M.parse_iso(ej) if ej is not None else None
            if ej is not None and ej_dt is None:
                # 型不正は目録検証で BLOCKED になるのが本筋。万一すり抜けても
                # 巡回を落とさず、所見を上げてその記録だけを外す (Fail Closed)。
                if findings is not None:
                    findings.raise_once(
                        "invalid_record", v["record_id"],
                        "gate.earliest_judgment_at unparseable: %r" % (ej,), now_iso)
                continue
            if ej is None or now < ej_dt:
                continue  # 未開始の門は黙って見送る (§4.4)
            if g.get("observation_started_at") is None:
                _, is_new = ensure_event(
                    state, M.gate_event_key(v, "observation_start_unconfirmed"),
                    v, "observation_start_unconfirmed", now_iso)
                if is_new:
                    created.append("observation_start_unconfirmed")
                continue  # 評価自体に入らない (§3.5 R3)
            met, unmet, unverified = evaluate_conditions(v, catalog_by_id, views_by_id)
            if unmet:
                _, is_new = ensure_event(
                    state, M.gate_event_key(v, "gate_not_opened"),
                    v, "gate_not_opened", now_iso, named=unmet)
                if is_new:
                    created.append("gate_not_opened")
            if unverified:
                _, is_new = ensure_event(
                    state, M.gate_event_key(v, "conditions_unverified"),
                    v, "conditions_unverified", now_iso, named=unverified)
                if is_new:
                    created.append("conditions_unverified")
            if not unmet and not unverified:
                _, is_new = ensure_event(
                    state, M.gate_event_key(v, "judgment_ready"),
                    v, "judgment_ready", now_iso)
                if is_new:
                    created.append("judgment_ready")
            continue
        # 通常チェックポイント
        due = ck.get("due_at")
        if due is None:
            continue  # 日付なし goal は通知対象でない (§3.3)
        due_dt = M.parse_iso(due)
        if due_dt is None:
            if findings is not None:
                findings.raise_once("invalid_record", v["record_id"],
                                    "due_at unparseable: %r" % (due,), now_iso)
            continue
        if now < due_dt:
            lead = ck.get("lead_days")
            if not (isinstance(lead, int) and not isinstance(lead, bool)
                    and lead >= 0):
                if findings is not None:
                    findings.raise_once(
                        "invalid_record", v["record_id"],
                        "lead_days missing or invalid: %r" % (lead,), now_iso)
                continue
            notify_date = M.jst_date_of(due) - timedelta(days=lead)
            if today >= notify_date:
                _, is_new = ensure_event(state, M.lead_time_key(v), v, "lead_time", now_iso)
                if is_new:
                    created.append("lead_time")
        else:
            if role == "schedule":
                continue  # 到来は徒過ではない (§5.4)
            _, is_new = ensure_event(state, M.overdue_key(v), v, "overdue", now_iso)
            if is_new:
                created.append("overdue")
    return created


# ---------------------------------------------------------------------------
# 配送直前の再検証 (§5.2: 記録状態の軸 + 時間的有効性の軸)
# ---------------------------------------------------------------------------

def revalidate_event(ev, view_by_id, catalog_by_id, now):
    """配送可否を返す: (ok: bool, mark or None, reason)。

    view_by_id は今回の巡回で読めた記録だけを含む。読めなかった理由は
    catalog 側の生情報から判定する。
    """
    rid = ev["record_id"]
    rec = catalog_by_id.get(rid)
    if rec is None:
        return False, "held", "record no longer in catalog"
    cat = M.access_of(rec)
    if cat in ("禁止", "目的限定"):
        return False, "forbidden", "access explicitly not permitted for patrol"
    if cat == "UNKNOWN":
        return False, "held_unverified", "access permission unverified"
    if rec.get("state") in ("STALE", "MISSING"):
        return False, "held", "freshness %s" % rec.get("state")
    view = view_by_id.get(rid)
    if view is None:
        return False, "held", "record not readable in this patrol"
    ck = view["checkpoint"]
    if ck.get("lifecycle") in ("completed", "cancelled"):
        return False, "suppressed", "lifecycle %s" % ck.get("lifecycle")
    # 版の照合: キーに含めた版が進んでいれば旧イベントは失効する
    key = ev["key"]
    if ev["event_kind"] == "lead_time":
        if key[1] != ck.get("notify_version"):
            return False, "superseded", "notify_version advanced"
    elif ev["event_kind"] == "overdue":
        if key[1] != ck.get("overdue_version"):
            return False, "superseded", "overdue_version advanced"
    elif ev["event_kind"] in ("judgment_ready", "gate_not_opened",
                              "conditions_unverified", "observation_start_unconfirmed"):
        g = ck.get("gate") or {}
        if key[1] != ck.get("notify_version") or key[2] != g.get("conditions_version"):
            return False, "superseded", "gate versions advanced"
    # 時間的有効性 (門のイベントには適用しない, §5.2)
    if ev["event_kind"] == "lead_time":
        due_dt = M.parse_iso(ck["due_at"])
        if due_dt is None:
            return False, "held", "due_at unparseable"
        if now >= due_dt:
            return False, "suppressed", "lead_time expired at due_at (temporal validity)"
    if ev["event_kind"] == "overdue":
        due_dt = M.parse_iso(ck["due_at"])
        if due_dt is None:
            return False, "held", "due_at unparseable"
        if now < due_dt:
            return False, "superseded", "due_at moved after now; overdue not yet valid"
    return True, None, ""


# ---------------------------------------------------------------------------
# 通知文の生成 (§6.3-4 許可された表示項目だけを使う。本文は使わない)
# ---------------------------------------------------------------------------

def _fmt_md(dt):
    d = M.to_jst(dt)
    return "%d月%d日" % (d.month, d.day)


def render_message(ev, view, state, now):
    ck = view["checkpoint"]
    title = view["title"]
    kind = ev["event_kind"]
    if kind == "lead_time":
        notify_date = M.jst_date_of(ck["due_at"]) - timedelta(days=ck["lead_days"])
        late = M.to_jst(now).date() > notify_date
        msg = "【チェックポイント】%s（%s）の時期が来ました。期限：%s" % (
            title, view["role"], ck["due_at"])
        if late:
            msg += "（遅延：通知日を過ぎてからのお知らせです）"
        return msg
    if kind == "overdue":
        msg = "【チェックポイント】期限を過ぎています。完了が記録されていません。対象：%s（期限：%s）" % (
            title, ck["due_at"])
        note = _overdue_note(ev, state)
        if note:
            msg += "（%s）" % note
        return msg
    if kind == "judgment_ready":
        return "【チェックポイント】門が判定可能になりました：%s" % title
    if kind == "gate_not_opened":
        return "【チェックポイント】門は開かなかった：%s。未達の条件：%s" % (
            title, "、".join(ev.get("named_conditions") or []))
    if kind == "conditions_unverified":
        return "【チェックポイント】判定日が来た。条件は係では確認できない：%s。未確認の条件：%s" % (
            title, "、".join(ev.get("named_conditions") or []))
    if kind == "observation_start_unconfirmed":
        return "【チェックポイント】開始実績が記録されていません：%s" % title
    return "【チェックポイント】%s：%s" % (kind, title)


def _overdue_note(ev, state):
    """Q11 併記。証拠水準に応じて書き分ける (§5.4)。

    水準の強い順に探す: (1) 肯定的な到達確認 (delivered) があれば
    「○日に事前にお知らせした件」、(2) 送信の証拠があれば
    「○日に事前通知を送信した件」、(3) 成否不明・送信失敗だけなら併記しない。

    証拠は2か所から取る (design-review R2): 配送試行履歴 (attempts の result=sent)
    と配送記録 (deliveries)。個別通知の発生は試行履歴には残らない
    (試行ではないため) ので、その証拠は deliveries の
    kind=individually_notified の記録が担う。
    到達日は、到達が確認された送信試行の finished_at とする (design-review R4):
    失敗した試行など、最初に見つかった試行の日付は使わない。

    紐付けは record_id だけでなく期限 (due_at) の同一性も要る (design-review R2-1):
    期限が変更されれば旧期限の lead_time イベントと新期限の overdue
    イベントは別物であり、旧期限への事前通知は新期限の事前通知として
    併記しない。イベントキーは双方とも [.., due_at, ..] (lead_time は
    index 3、overdue も index 3) に期限を持つため、キー同士で照合する。
    個別通知の deliveries も、lead_keys が同一期限のキーだけを含むことで
    同じ規則に従う。
    """
    rid = ev["record_id"]
    ev_key = ev.get("key") or []
    target_due = ev_key[3] if len(ev_key) > 3 else None
    lead_keys = set()
    delivered_date = None
    sent_date = None

    def later(cur, cand_iso):
        cand = M.parse_iso(cand_iso) if cand_iso else None
        if cand is None:
            return cur
        if cur is None or cand > cur:
            return cand
        return cur

    for other in state["outbox"].values():
        if other["record_id"] != rid or other["event_kind"] != "lead_time":
            continue
        okey = other.get("key") or []
        if len(okey) <= 3 or okey[3] != target_due:
            continue  # 別の期限への事前通知は証拠にしない (design-review R2-1)
        lead_keys.add(other["key_str"])
        sent_finishes = [a.get("finished_at") for a in other["attempts"]
                         if a.get("result") == "sent" and a.get("finished_at")]
        if other["state"] == "delivered":
            # 到達が確認されたのは送信に成功した試行である。その試行の
            # finished_at を到達日とする (失敗試行の日付は使わない)。
            for fin in sent_finishes:
                delivered_date = later(delivered_date, fin)
        for fin in sent_finishes:
            sent_date = later(sent_date, fin)
    for d in state["deliveries"]:
        if d.get("kind") != "individually_notified":
            continue
        if lead_keys.intersection(d.get("event_keys") or []):
            sent_date = later(sent_date, d.get("at"))
    if delivered_date is not None:
        return "%sに事前にお知らせした件" % _fmt_md(delivered_date)
    if sent_date is not None:
        return "%sに事前通知を送信した件" % _fmt_md(sent_date)
    return None


# ---------------------------------------------------------------------------
# 配送 (§5.2 状態遷移と試行履歴 / §6.2 束ね)
# ---------------------------------------------------------------------------

def _attempt_open(ev, now_iso):
    att = {"attempt_id": len(ev["attempts"]) + 1, "started_at": now_iso,
           "finished_at": None, "result": None}
    ev["attempts"].append(att)
    ev["state"] = "attempting"
    return att


def _attempt_close(ev, att, result, now_iso, state_dir, state, findings, cfg):
    att["finished_at"] = now_iso
    att["result"] = result
    if result == "sent":
        ev["state"] = "sent"
    else:
        ev["state"] = "failed"
        if len(ev["attempts"]) >= cfg["max_attempts"]:
            ev["state"] = "exhausted"
            findings.raise_once("exhausted", ev["record_id"],
                                "event %s reached max_attempts" % ev["key_str"], now_iso)


def deliver_candidates(state, state_dir, candidates, views_by_id, transport,
                       now, now_iso, findings, cfg, individually_notified):
    """候補イベントを1通に束ねて配送する。配送記録を自係状態へ残す (§5.2)。"""
    if not candidates:
        return []
    bundle = [ev for ev in candidates if ev["key_str"] not in individually_notified]
    skipped = [ev for ev in candidates if ev["key_str"] in individually_notified]
    deliveries = []
    if bundle:
        for ev in bundle:
            _attempt_open(ev, now_iso)
        save_state(state_dir, state)  # 試行記録の保存が引き渡しに先行する (§5.2)
        payload = {
            "surface": "main",
            "at": now_iso,
            "events": [ev["key_str"] for ev in bundle],
            "messages": [render_message(ev, views_by_id[ev["record_id"]], state, now)
                         for ev in bundle],
        }
        try:
            transport.deliver(payload)
            result = "sent"
        except DeliveryError:
            result = "failed"
        for ev in bundle:
            att = ev["attempts"][-1]
            _attempt_close(ev, att, result, now_iso, state_dir, state, findings, cfg)
        state["delivery_seq"] += 1
        rec = {"delivery_id": "d%04d" % state["delivery_seq"], "at": now_iso,
               "kind": "bundle", "event_keys": [ev["key_str"] for ev in bundle],
               "result": result}
        state["deliveries"].append(rec)
        deliveries.append(rec)
    for ev in skipped:
        # 個別通知済みの項目は束ねから落とし、その旨を配送記録に残す (§6.2 Q10)。
        # 試行履歴 (§5.2) は巡回係自身の配送試行だけを記録するものであり、
        # result は sent / failed / outcome_unknown の3種のみである。
        # 個別通知の発生は試行ではないので attempts には追記しない (design-review R2)。
        # 発生の証拠は deliveries 側の記録 (kind: individually_notified) と、
        # イベントへの individually_notified 注記が担い、Q11 の併記は
        # その両方を参照する (_overdue_note)。以後の束ねには載せない。
        state["delivery_seq"] += 1
        rec = {"delivery_id": "d%04d" % state["delivery_seq"], "at": now_iso,
               "kind": "individually_notified", "event_keys": [ev["key_str"]],
               "result": "skipped_bundle"}
        state["deliveries"].append(rec)
        deliveries.append(rec)
        ev["individually_notified"] = {"at": now_iso,
                                        "delivery_id": rec["delivery_id"]}
        ev["state"] = "sent"
    return deliveries


def manual_resend(state, state_dir, key_str, views_by_id, catalog_by_id,
                  transport, now, now_iso, findings, cfg):
    """運用者/本システムの確認に基づく再送 (§5.2)。上限では止めないが試行として追記する。"""
    if not valid_max_attempts(cfg):
        return {"ok": False, "reason": "config invalid (Fail Closed)"}
    ev = state["outbox"].get(key_str)
    if ev is None:
        return {"ok": False, "reason": "event not found"}
    if ev["state"] not in ("outcome_unknown", "failed", "exhausted"):
        return {"ok": False, "reason": "state %s is not resendable" % ev["state"]}
    ok, mark, reason = revalidate_event(ev, views_by_id, catalog_by_id, now)
    if not ok:
        ev["blocked"] = {"mark": mark, "reason": reason, "at": now_iso}
        save_state(state_dir, state)
        return {"ok": False, "reason": "revalidation: %s (%s)" % (mark, reason)}
    ev["blocked"] = None
    att = _attempt_open(ev, now_iso)
    save_state(state_dir, state)
    view = views_by_id[ev["record_id"]]
    payload = {"surface": "main", "at": now_iso, "events": [key_str],
               "messages": [render_message(ev, view, state, now)],
               "resend_of": key_str}
    try:
        transport.deliver(payload)
        result = "sent"
    except DeliveryError:
        result = "failed"
    _attempt_close(ev, att, result, now_iso, state_dir, state, findings, cfg)
    state["delivery_seq"] += 1
    state["deliveries"].append(
        {"delivery_id": "d%04d" % state["delivery_seq"], "at": now_iso,
         "kind": "manual_resend", "event_keys": [key_str], "result": result})
    save_state(state_dir, state)
    return {"ok": True, "result": result, "state": ev["state"],
            "attempt_count": len(ev["attempts"])}


# ---------------------------------------------------------------------------
# 巡回本体
# ---------------------------------------------------------------------------

def run_patrol(catalog_path, state_dir, now, transport, occurrence_path=None):
    now_iso = M.to_jst(now).isoformat()
    os.makedirs(state_dir, exist_ok=True)
    lock_path = os.path.join(state_dir, "patrol.lock")
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(lock_fd)
        return {"outcome": "BLOCKED", "reason": "another patrol holds the lock"}
    try:
        return _run_patrol_locked(catalog_path, state_dir, now, now_iso,
                                  transport, occurrence_path)
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def _run_patrol_locked(catalog_path, state_dir, now, now_iso, transport, occurrence_path):
    state = load_state(state_dir)
    findings = Findings(state)
    cfg = load_config(state_dir)

    # 設定不正は Fail Closed (§5.2): 配送試行を行わず、状態を変更しない。
    if not valid_max_attempts(cfg):
        findings.raise_once("config_invalid", None,
                            "max_attempts is not a positive integer: %r"
                            % (cfg.get("max_attempts"),), now_iso)
        save_state(state_dir, state)
        return {"outcome": "BLOCKED", "reason": "config_invalid",
                "new_findings": findings.new}

    # 再起動時の規則: attempting のまま残ったイベントは outcome_unknown へ (§5.2)
    for ev in state["outbox"].values():
        if ev["state"] == "attempting":
            att = ev["attempts"][-1]
            att["finished_at"] = now_iso
            att["result"] = "outcome_unknown"
            ev["state"] = "outcome_unknown"

    # 巡回開始条件: 目録の検証が通らない回は通知を一切出さない (§6.3-1)
    try:
        with open(catalog_path, encoding="utf-8") as f:
            catalog = json.load(f)
    except Exception as exc:
        save_state(state_dir, state)
        return {"outcome": "BLOCKED", "reason": "catalog unreadable: %s" % exc,
                "new_findings": findings.new}
    problems = M.validate_catalog(catalog)
    if problems:
        save_state(state_dir, state)
        return {"outcome": "BLOCKED", "reason": "catalog validation failed",
                "problems": problems, "new_findings": findings.new}

    catalog_by_id = {r["record_id"]: r for r in catalog["records"]}
    views, views_by_id = [], {}
    for rec in catalog["records"]:
        view, _reason = read_view(rec, findings, now_iso)
        if view is not None:
            views.append(view)
            views_by_id[view["record_id"]] = view

    run_chain_checks(views, catalog_by_id, findings, now_iso)
    created = derive_events(state, views, catalog_by_id, views_by_id, now, now_iso,
                            findings=findings)

    # 個別通知の発生記録 (当個体が所有) を読み取り専用で照合する (§6.2 Q10)
    individually_notified = set()
    occurrence_note = None
    if occurrence_path is not None:
        try:
            with open(occurrence_path, encoding="utf-8") as f:
                occ = json.load(f)
            individually_notified = {M.key_str(k) for k in occ.get("event_keys", [])}
        except Exception:
            occurrence_note = "occurrence record unreadable; fell back to routing rules"

    # 配送直前の再検証 (§5.2)。pending と failed の双方が対象 (T21)。
    in_window = WINDOW_START <= M.to_jst(now).time() <= WINDOW_END
    candidates = []
    for ev in state["outbox"].values():
        if ev["state"] in TERMINAL_STATES:
            continue
        if ev["state"] not in ("pending", "failed"):
            continue
        if ev["state"] == "failed" and len(ev["attempts"]) >= cfg["max_attempts"]:
            continue  # _attempt_close で exhausted へ遷移済みのはず (防御)
        ok, mark, reason = revalidate_event(ev, views_by_id, catalog_by_id, now)
        if ok:
            ev["blocked"] = None
            if in_window:
                candidates.append(ev)
        else:
            ev["blocked"] = {"mark": mark, "reason": reason, "at": now_iso}

    deliveries = deliver_candidates(state, state_dir, candidates, views_by_id,
                                    transport, now, now_iso, findings, cfg,
                                    individually_notified)
    save_state(state_dir, state)
    delivery_outcome = "none"
    if deliveries:
        delivery_outcome = "failed" if any(d["result"] == "failed" for d in deliveries) else "sent"
    return {"outcome": "COMPLETE", "delivery_outcome": delivery_outcome,
            "new_findings": findings.new, "events_created": created,
            "deliveries": deliveries, "in_window": in_window,
            "occurrence_note": occurrence_note}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _make_transport(name, mailbox):
    if name == "ok":
        return FileTransport(mailbox)
    if name == "fail":
        return FailTransport()
    if name == "crash_after_send":
        return CrashAfterSendTransport(mailbox)
    if name == "crash_before_send":
        return CrashBeforeSendTransport()
    raise SystemExit("unknown transport: %s" % name)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("--now", required=True)
    ap.add_argument("--transport", default="ok")
    ap.add_argument("--mailbox", default=None)
    ap.add_argument("--occurrence-file", default=None)
    ap.add_argument("--manual-resend", default=None)
    args = ap.parse_args(argv)
    now = M.parse_iso(args.now)
    if now is None:
        raise SystemExit("--now must be ISO 8601 with TZ")
    mailbox = args.mailbox or os.path.join(args.state_dir, "mailbox.jsonl")
    transport = _make_transport(args.transport, mailbox)
    if args.manual_resend:
        state = load_state(args.state_dir)
        findings = Findings(state)
        cfg = load_config(args.state_dir)
        with open(args.catalog, encoding="utf-8") as f:
            catalog = json.load(f)
        catalog_by_id = {r["record_id"]: r for r in catalog["records"]}
        views_by_id = {}
        for rec in catalog["records"]:
            view, _ = read_view(rec, findings, M.to_jst(now).isoformat())
            if view is not None:
                views_by_id[view["record_id"]] = view
        res = manual_resend(state, args.state_dir, args.manual_resend, views_by_id,
                            catalog_by_id, transport, now,
                            M.to_jst(now).isoformat(), findings, cfg)
        print(json.dumps(res, ensure_ascii=False))
        return 0
    result = run_patrol(args.catalog, args.state_dir, now, transport,
                        occurrence_path=args.occurrence_file)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
