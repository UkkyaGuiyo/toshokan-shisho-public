# Extension lab build of the common-window core (2029-12-12,
# the window-extension development tree). Identical to the production
# build except for the F561-3 resume guard (design-review, scope settled
# as method A by design-review R564-3): run() takes a `resumed` flag, set
# when recover() re-executes a transaction under an officer's
# resume decision. The automatic FAILED closure now requires all
# three of: a PRE_INGEST failure code, a fresh (non-resumed) run,
# and no force_recovery mark from the executor. On a resumed run,
# EVERY PRE_INGEST failure -- any operation, checkpoint or
# ordinary -- follows the recovery discipline (RECOVERY_REQUIRED
# + INHIBIT + unresolved intent) instead of closing FAILED,
# because a resumed transaction may already carry persisted
# state and that reason is not checkpoint-specific. This widening
# beyond the checkpoint extension is deliberate and is disclosed
# as a scope change in the design-review resubmission. ALREADY_INGESTED
# keeps its verified resolution in both modes. Every other path
# is byte-for-byte the production logic.
# F567 round (design-review) -- base-window fixes F567-3 and
# the core half of F567-4 (the executor half is in
# window_executor.py; the submitted diffs keep the two apart):
# (1) run() treats an unresolved intent itself as a write barrier,
# independent of INHIBIT -- only the officer-authorized resume of
# that same intent may execute; (2) recover() no longer clears
# INHIBIT/intent at handoff: it stamps the authorization into the
# intent, and the resumed run clears both only at a verified
# resolution, so a stop anywhere in the handoff leaves the
# transaction protected and the authorization cannot be reused by
# another request; (3) exceptions from _finalize_commit are inside
# the recovery discipline; (4) the saved request's canonical digest
# is re-verified before any resume executes it; (5) an
# ALREADY_INGESTED resolution closes a recovery only after the
# transaction's own commit is verified (descriptor / publication
# state), completing publication when the catalog write landed
# but the pointer had not advanced.
# F571 round (design-review) -- the transaction state machine
# is closed as a whole (the state-transition design document); the
# F567 individual fixes above are kept and the following are
# added on top: (1) the commit lock is re-entrant per instance
# and recover() executes the resume under the SAME lock hold --
# the decision and the resumed execution are one hold, with no
# gap in which another process can start a write; (2) the
# officer's stamp binds the candidate, the request_id, the
# request digest fixed at acceptance, the catalog snapshot hash
# at decision time, the intent's base_generation and the decision
# record id; a resumed run verifies all of them before executing
# (snapshot identity across the handoff, design-review section 7.2), and
# the stamp is SINGLE-USE -- it is removed from the intent when
# the resumed execution starts, so a stop during the resume
# requires a fresh officer decision; (3) run(resumed=True)
# without a stamped unresolved intent for the request does not
# execute at all (RESUME_PRECONDITION_MISSING); (4) every
# publication-pointer rewrite is a CAS: the pointer is re-read
# immediately before the rewrite and must still show the expected
# generation, in _finalize_commit and in the verified-generation
# publication inside _resolve_already_ingested alike. INHIBIT is
# never lifted by recover(); it is cleared only at a verified
# resolution, as before.
# Anchor round (the requirements anchor (design-review), 2029-12-13;
# the state-transition design document section 9): the design was
# updated FIRST (section 9.1 gap table), then this module and
# window_executor.py were changed together. (1) F574-1: the
# instance lock is an owner-tracking RLock plus outermost flock
# -- a second thread on the same instance is now EXCLUDED for
# the whole hold (the depth-only form let it walk through).
# (2) F571-3: resume verifies the whole identity set -- intent
# digest, INHIBIT identity, and the durable per-decision record
# (journal/decisions/<id>.json, append-only) the stamp cites.
# (3) F571-5: a fresh intent binds execution_catalog_hash to the
# verified preceding published generation and refuses an
# unexplained live/published divergence; finalize re-checks the
# executor's starting hash against it. (4) F571-1: descriptors
# and results persist the change set (request digest, operation,
# record, revision, body hash, both catalog hashes), and the
# ALREADY_INGESTED resolution verifies all of it. (5) F571-4:
# finalize verifies the terminal outcome from disk before
# removing intent/INHIBIT, and run() completes an interrupted
# INHIBIT removal when the named transaction is terminally
# verified. (6) F571-6: reads are pinned to one verified
# published generation, served from its retained catalog body.
# 577 round (design-review, 2029-12-13; the state-transition design document
# sections 9.11-9.17): the six remaining anchor items are closed
# around ONE core fix (her section 16) -- the verified
# candidate's evidence is fixed in the intent BEFORE the catalog
# landing, and every later verification works from that pre-fixed
# evidence, never from evidence reconstructed out of the current
# catalog. (1) F571-1: the executor fixes the candidate evidence
# through a sink bound by run() (see _bind_executor_context /
# _persist_candidate_evidence); the ALREADY_INGESTED resolution
# attributes a landed catalog to this transaction ONLY against
# that evidence, in full. An intent without the evidence is
# segregated (UNVERIFIABLE), never healed by inference.
# (2) F571-2: the landed-evidence match is revision-pinned and
# source-free (the executor's half is in window_executor.py).
# (3) F571-3: the durable decision record now binds the request
# digest, the base generation and the catalog hash at decision
# time, and carries a decision_digest the stamp cites; any
# alteration of the record (basis included) breaks the digest.
# An intent whose own request_digest is MISSING no longer passes
# the resume collation (INTENT_EVIDENCE_MISSING). (4) F571-4:
# ONE terminal verification (_verify_terminal_outcome) serves
# every path that finalizes or lifts the barrier -- finalize,
# both removal-boundary heals, the finalize-exception heal and
# the verified ALREADY_INGESTED resolution. (5) F571-5: the
# unconditional resume rebind is REMOVED (design-review section 11.2);
# a resume first classifies the live catalog against the
# transaction's originally bound snapshot (BOUND / OWN_LANDED /
# EXPLAINED-by-publication-chain / UNEXPLAINED-refused), and the
# publication-chain verification additionally requires the
# evidence-bound entries and descriptor agreement where this
# journal holds the descriptor. (6) F571-6: the publication
# pointer is verified against its descriptor wherever the
# current generation is trusted (query, fresh start, finalize,
# pinned reads), and continue_query always serves the token's
# own generation.
# 579 round (design-review, 2029-12-13; the state-transition design document
# section 10): the six anchor items stay OPEN on her new
# counterexamples E579-01..08; the closure is organized around
# THREE invariants, not eight patches. (1) The determination
# evidence SURVIVES settlement: the candidate evidence is
# persisted write-once in two places (the home journal's
# evidence file and a content-addressed store-side evidence
# file) BEFORE the descriptor is written, _finalize_commit
# REQUIRES the evidence and collates it in full, the terminal
# verification re-verifies against the persisted evidence, and
# the landed-evidence match now verifies the stored body's
# actual bytes (the executor's _stored_body_verifies, shared
# with the revise path -- no new verifier). (2) The shared
# transaction boundary is bound at STORE level (her section 9.6
# method A): a store-side binding record names the canonical
# window identity; an unresolved transaction writes a
# STORE-side barrier that bars any OTHER journal's fresh
# execution until the transaction's verified resolution; a
# generation-0 journal adopts a published store's live state
# only through the fully verified store-side publication
# chain; and a published transaction can be collected from its
# own verified evidence even when a later verified publication
# has moved the live catalog (her section 6.2). The UNBOUND
# resume classification is WITHDRAWN: a legacy intent without
# the bound snapshot is segregated, never executed on the
# missing binding alone. (3) Pre-publication and terminal
# verification are enforced on EVERY path: publication order
# is evidence -> descriptor -> read-back verification of
# descriptor and retained body -> pointer CAS -> entry ->
# result/row -> terminal verification; the terminal
# verification requires the publication pointer to EXIST for a
# generation >= 1, collates body/evidence hashes as well as
# identity fields, and serves the COMMITTED_RESULT, DUPLICATE
# and read-only result paths in typed forms. The stamp's
# duplicated fields (basis, decided_at) are collated against
# the durable decision record. Removals fsync the parent
# directory. window_executor.py is unchanged in this round.
# 583 round (design-review, 2029-12-13; the state-transition design document
# section 11): her three invariants are kept; what changes is
# that they now hold on EVERY path. (1) F571-5: method A is
# implemented in full -- the store binding collates BOTH the
# environment identity AND the canonical home (a different home
# under the same identity no longer writes independently); the
# core's outermost flock moves to the STORE-side
# window_commit.lock, so the common lock excludes at store
# level; and the store barrier is written when execution STARTS
# (with the PREPARED intent, and on a classified resume), not
# only on transition into the recovery discipline -- an
# unsettled transaction is protected even when the stop bypasses
# every exception handler (BaseException, process kill). The
# publication chain collates each step's evidence execution
# hash against the entry's before-hash directly, and a chain
# root is accepted only where it equals the catalog state
# recorded at binding time. (2) F571-1/6: _finalize_commit
# collates the candidate evidence in FULL (candidate_id,
# base_descriptor_sha256 and validation_result included); the
# previous_revision inference from the outcome revision is
# ABOLISHED (no settlement on an inferred prior state); the
# stored body is verified BEFORE publication on the normal
# finalize and on the descriptor-recovery path alike (the
# executor's _stored_body_verifies, shared); and the
# home-side fallback in _durable_evidence must agree with the
# REQUESTED evidence hash. (3) F571-3/4: terminal verification
# is dispatched by the STORED REQUEST ROW's operation
# (_verified_stored_result), never by the result file's own
# optional fields; _verify_terminal_outcome also collates the
# row against its acceptance digest; the COMMITTED-row heal
# collates the standing intent's recorded request digest in
# full; _verify_duplicate_resolution collates the whole stored
# result and that the record is already published. (4) F571-4:
# residual barriers are collected under ONE rule -- a verified
# settlement whose terminal verification passed, and the
# barrier names that transaction; _clear_inhibit_for now always
# attempts the store-barrier clear for the candidate, and the
# COMMITTED re-execution path collects it too, so a stop at any
# removal boundary recovers. window_executor.py is unchanged
# in this round as well.
# 589 round (design-review, 2029-12-13; the state-transition design document
# section 12): no new paths -- paths are REMOVED and the
# remaining verifications are made common. (1) F571-5: the
# officer binding recovery of section 11.8 is ABOLISHED
# (a verified publication chain proves the catalog's history,
# not that the current home owns the store); recover() checks
# for an unresolved intent BEFORE the binding and never
# repairs a binding, and _check_store_binding no longer adopts
# the store copy into a missing journal copy -- the trust
# direction is journal -> store only, and ownership
# re-establishment is a separate future design, not part of
# transaction recovery. (2) F571-5: the generation-0 /
# no-publications fresh branch collates the live catalog
# against the binding record's initial_catalog_sha256; an
# unexplained change after binding is never adopted as a new
# initial state. (3) F571-1/6: the descriptor-recovery
# publication makes the SAME pre-publication verification as
# the normal finalize for the durable evidence the descriptor
# cites (existence and full transaction identity), re-persisting
# it legitimately from the intent's collated candidate evidence
# when the persisted copies are gone; nothing is published
# with the durable evidence missing. (4) F571-3: the terminal
# verification binds THREE digests -- the stored row's
# recomputed acceptance digest, the durable evidence's
# request_digest, and the committed public evidence's
# (descriptor + result) request_digest. (5) F571-4: the
# COMMITTED side collates the WHOLE stored result (the
# duplicate resolution's form), not a fixed key subset.
# (6) F571-4: EVERY terminal collection path goes through the
# typed dispatch (_verified_stored_result) -- the intent heal,
# the INHIBIT-only heal, the finalize-exception heal, the
# recovered-commit confirmation and the finalize's own
# post-write check -- and a FAILED settlement is persisted
# BEFORE its barriers are collected, so FAILED stands in the
# same stop-boundary table as the other terminal kinds; an
# intent left standing over a recorded FAILED settlement
# heals on the same identity collations and the typed
# verification (found by this round's red-team gate, G6).
# (7) F571-3/4: barrier collection takes the transaction
# identity (candidate_id AND request_id) as MANDATORY arguments
# from the VERIFIED settlement evidence -- never inferred from
# another standing barrier -- and collates the store barrier's
# home and environment_id against the canonical binding too.
# window_executor.py is unchanged in this round as well.
import fcntl
import hashlib
import json
import os
import threading
import uuid
from datetime import datetime
from pathlib import Path
from contextlib import contextmanager

import window_contract
from window_executor import ExecutorError, PRE_INGEST_CODES


def _now():
    return datetime.now().astimezone().isoformat()


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sha(data: bytes):
    return hashlib.sha256(data).hexdigest()


def _fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write_json(path, obj):
    payload = json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8")
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(payload)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    _fsync_dir(path.parent)


def _read_json(path):
    if not Path(path).is_file():
        return None
    return json.loads(Path(path).read_text(encoding="utf-8"))


class WindowCore:
    def __init__(self, home, executor, environment_id):
        self.home = Path(home)
        self.executor = executor
        self.environment_id = environment_id
        # Anchor F574-1 (design section 9.9): owner-tracking
        # instance lock. The RLock admits re-entry ONLY by the
        # thread that owns the hold and excludes every other
        # thread for the whole hold; the flock below it is taken
        # only at the outermost hold and serializes across
        # instances and processes.
        self._instance_rlock = threading.RLock()
        self._flock_depth = 0
        self._flock_fd = None

    def _requests_dir(self):
        return self.home / "requests"

    def _journal_dir(self):
        return self.home / "journal"

    def _generations_dir(self):
        return self.home / "generations"

    def _results_dir(self):
        return self.home / "results"

    def _row_path(self, request_id):
        return self._requests_dir() / f"{request_id}.json"

    def _result_path(self, request_id):
        return self._results_dir() / f"{request_id}.json"

    def _intent_path(self):
        return self._journal_dir() / "intent.json"

    def _decisions_dir(self):
        return self._journal_dir() / "decisions"

    def _decision_path(self, decision_id):
        # Anchor F571-3 (design section 9.4): officer decisions
        # are durable evidence, one append-only file per decision
        # (never overwritten), so a resume can be verified against
        # the decision that actually authorized it -- not against
        # whichever decision happened to be written last.
        return self._decisions_dir() / f"{decision_id}.json"

    def _inhibit_path(self):
        return self.home / "INHIBIT.json"

    # ---- 579 round: store-unit boundary and durable evidence --
    # (design section 10)

    def _evidence_dir(self):
        return self._journal_dir() / "evidence"

    def _evidence_path(self, candidate_id):
        return self._evidence_dir() / f"{candidate_id}.json"

    def _store_evidence_path(self, evidence_sha256):
        return (self.executor.store_root / "publication_evidence"
                / f"{evidence_sha256}.json")

    def _binding_path(self):
        return self.executor.store_root / "window_home_binding.json"

    def _barrier_path(self):
        return self.executor.store_root / "window_barrier.json"

    @staticmethod
    def _remove_file(path):
        # design-review section 8.4 (design section 10.3): a removal is a
        # persistence boundary too -- the parent directory is
        # fsync'd after the unlink, so a removal the barrier
        # logic relies on is durable, not merely issued.
        try:
            Path(path).unlink()
        except FileNotFoundError:
            return
        _fsync_dir(Path(path).parent)

    def _journal_binding_path(self):
        return self.home / "journal" / "store_binding.json"

    def _write_store_binding(self, record):
        _atomic_write_json(self._binding_path(), record)

    def _write_journal_binding(self, record):
        p = self._journal_binding_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(p, record)

    def _store_ownership_signs(self):
        """Signs that a window has executed against this store
        before: a publication entry, a persisted candidate
        evidence body, or a standing store barrier. A store
        with none of these has never been executed against by
        an extended window (the production store, written by
        the pre-extension code, is such a store)."""
        pub = self._publication_dir()
        if pub.is_dir() and any(pub.glob("*.json")):
            return True
        ev = self.executor.store_root / "publication_evidence"
        if ev.is_dir() and any(ev.glob("*.json")):
            return True
        return self._barrier_path().is_file()

    def _has_publications(self):
        pub = self._publication_dir()
        return pub.is_dir() and any(pub.glob("*.json"))

    def _check_store_binding(self):
        """design-review F571-5 (design section 10.2; her section 9.6
        method A), completed by design-review section 4.4 (design
        section 11.1): the store records the canonical window
        that owns it -- its environment identity and its journal
        of record (this home). The refusal collation uses BOTH:
        a window under a different environment identity OR from
        a different home is refused before any state change. The
        579 form collated only the identity, so a second home
        under the same identity still wrote independently --
        that is not method A (her E583-01). One store, one
        canonical window, one journal, one publication pointer.
        The binding also records the catalog hash at binding
        time (initial_catalog_sha256): the known initial state
        the publication chain's root is bound to (design
        section 11.5). Returns a refusal dict, or None when
        this window may proceed (recording the binding first
        when the store is unbound).
        Red-team round (design section 11.8): the store-side
        binding file alone is not self-authenticating -- a hand
        rewrite of its `home` field, or its deletion, must not
        transfer or dissolve the canonical ownership. The
        binding is therefore CROSS-ANCHORED: the canonical
        home's journal holds its own copy (journal/
        store_binding.json), written when the binding is
        created. Admission on a store that already carries
        publications requires the journal copy to exist and
        agree; a missing store copy is restored FROM the
        journal copy; a new binding is created only on a store
        with no signs of prior window ownership (a deleted
        binding on an owned store is STORE_BINDING_MISSING,
        Fail Closed, and the non-owner's run changes nothing).
        design-review section 5 (design section 12.1): there are NO
        repairs beyond that. The 583 round's officer binding
        recovery is ABOLISHED -- a verified publication chain
        proves the catalog's history, not that the current
        home owns the store -- and this check no longer adopts
        the store copy into a missing journal copy: the store
        copy alone is not self-authenticating, so the trust
        direction is journal -> store only. A lost journal
        copy is BINDING_JOURNAL_MISSING, Fail Closed, in run()
        and recover() alike; re-establishing ownership is a
        separate future design, not part of transaction
        recovery."""
        path = self._binding_path()
        binding = _read_json(path)
        journal = _read_json(self._journal_binding_path())
        if binding is None:
            if journal is not None:
                if (journal.get("environment_id")
                        != self.environment_id
                        or journal.get("home") != str(self.home)):
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "BINDING_DIVERGENCE",
                        "detail": "the journal's binding record "
                                  "names a different window than "
                                  "this one; refusing to restore "
                                  "a binding from it",
                    }
                # The journal of record restores the store copy.
                self._write_store_binding(journal)
                return None
            if self._store_ownership_signs():
                return {
                    "outcome": "RECOVERY_REQUIRED",
                    "code": "STORE_BINDING_MISSING",
                    "detail": "this store shows signs of prior "
                              "window ownership (publications, "
                              "persisted evidence, or a standing "
                              "barrier) but its binding record "
                              "is missing; a new binding is not "
                              "created over an owned store",
                }
            try:
                initial_hash = _sha(self.executor._catalog_bytes())
            except Exception:
                initial_hash = None
            record = {
                "environment_id": self.environment_id,
                "home": str(self.home),
                "initial_catalog_sha256": initial_hash,
                "bound_at": _now(),
            }
            self._write_store_binding(record)
            self._write_journal_binding(record)
            return None
        if (binding.get("environment_id") != self.environment_id
                or binding.get("home") != str(self.home)):
            return {
                "outcome": "REJECTED",
                "code": "STORE_HOME_BINDING_MISMATCH",
                "detail": "this store is bound to a different "
                          "canonical window (environment "
                          f"{binding.get('environment_id')!r}, "
                          f"home {binding.get('home')!r}); a "
                          "store has one canonical window and "
                          "another window's executions are refused",
            }
        # The store binding names this window.
        if journal is None:
            if self._has_publications():
                return {
                    "outcome": "RECOVERY_REQUIRED",
                    "code": "BINDING_JOURNAL_MISSING",
                    "detail": "the store binding names this "
                              "window, but this home's journal "
                              "holds no binding record while the "
                              "store already carries "
                              "publications; the binding's "
                              "provenance is unverifiable from "
                              "here, and no path re-establishes "
                              "it from the store copy (design-review "
                              "section 5; design section 12.1)",
                }
            try:
                live_hash = _sha(self.executor._catalog_bytes())
            except Exception:
                live_hash = None
            if binding.get("initial_catalog_sha256") != live_hash:
                return {
                    "outcome": "RECOVERY_REQUIRED",
                    "code": "BINDING_UNVERIFIABLE",
                    "detail": "the store binding names this "
                              "window and no publication exists, "
                              "but the binding's recorded initial "
                              "state is not the store's current "
                              "state; the binding is not adopted",
                }
            # design-review section 5 (design section 12.1): the 583
            # form ADOPTED the store copy into the journal here
            # when the recorded initial state still matched.
            # That adoption is removed: the store copy alone
            # does not confirm the owner, so a journal copy
            # lost after binding is not re-established from it
            # -- Fail Closed, exactly as on a published store.
            return {
                "outcome": "RECOVERY_REQUIRED",
                "code": "BINDING_JOURNAL_MISSING",
                "detail": "the store binding names this "
                          "window, but this home's journal "
                          "holds no binding record; the store "
                          "copy alone does not re-establish "
                          "the journal anchor (design-review section "
                          "5; design section 12.1)",
            }
        if (journal.get("environment_id")
                != binding.get("environment_id")
                or journal.get("home") != binding.get("home")
                or journal.get("initial_catalog_sha256")
                != binding.get("initial_catalog_sha256")):
            return {
                "outcome": "RECOVERY_REQUIRED",
                "code": "BINDING_DIVERGENCE",
                "detail": "the journal's binding record and "
                          "the store's binding record disagree; "
                          "refusing to execute on a divergent "
                          "binding",
            }
        return None

    # design-review section 5 (design section 12.1): the 583 round's
    # officer binding recovery stood here. It is ABOLISHED and
    # removed, not disabled: a verified publication chain proves
    # the catalog's history, not that the current home owns the
    # store, so no recovery path re-establishes a binding whose
    # owner cannot be confirmed from the journal anchor itself.
    # Ownership re-establishment, if ever needed, is a separate
    # design outside transaction recovery.

    def _write_store_barrier(self, row, reason):
        # The store-side form of the write barrier: while a
        # transaction is unresolved, the STORE itself records
        # that fact, so the unsettled state is visible at store
        # level and not only inside the owning journal.
        # design-review section 4.3 (design section 11.1): the barrier
        # is written when execution STARTS -- immediately after
        # the PREPARED intent, and again (if absent) when a
        # classified resume begins executing -- NOT only when a
        # transaction transitions into the recovery discipline.
        # The 579 form depended on the recovery transition
        # running, so a stop that bypasses every exception
        # handler (a BaseException at the finalize entrance, a
        # killed process) left no store barrier at all (her
        # E583-01). A fresh-start refusal BEFORE execution still
        # writes no store barrier -- that transaction never
        # entered execution, and its own journal's intent and
        # INHIBIT, plus the binding refusal of every other home,
        # are its barrier (design section 10.2, kept). Cleared
        # only at that transaction's verified resolution, under
        # the one collection rule of design section 11.4.
        record = {
            "candidate_id": row["candidate_id"],
            "request_id": row["request_id"],
            "home": str(self.home),
            "environment_id": self.environment_id,
            "reason": reason,
            "since": _now(),
        }
        existing = _read_json(self._barrier_path())
        if existing is not None:
            # design-review section 6 (design section 14.2): an
            # existing barrier is never overwritten. When it is
            # this transaction's OWN barrier (the shared
            # identity judgment: candidate, request, home,
            # environment), keeping it is the previous behavior.
            # When it is NOT this transaction's own, it is
            # another transaction's unsettled-state evidence
            # and stands; the foreign-barrier gate governs what
            # may execute while it stands. The 599 form kept
            # the existing barrier only on a candidate match
            # and overwrote a foreign one.
            return
        _atomic_write_json(self._barrier_path(), record)

    def _clear_store_barrier(self, candidate_id, request_id):
        # design-review section 11 (design section 12.7): the request_id
        # is a MANDATORY argument, taken by every caller from
        # the VERIFIED settlement evidence -- never inferred
        # from another standing barrier. The 583 form collected
        # on the candidate alone whenever the caller passed no
        # request, so a barrier whose request_id had been
        # rewritten was collected by a settlement it did not
        # belong to (her E589-07). Collection now requires the
        # barrier's FULL identity to agree: candidate, request,
        # and the barrier's home and environment_id collated
        # against this window's canonical binding. A barrier
        # that disagrees in any field is left standing as
        # evidence; a barrier spliced from two transactions'
        # halves names neither in full and is collected for
        # neither.
        barrier = _read_json(self._barrier_path())
        if not self._barrier_identity_ok(
                barrier, candidate_id, request_id):
            return
        self._remove_file(self._barrier_path())

    def _barrier_identity_ok(self, barrier, candidate_id,
                             request_id):
        # design-review section 6 (design section 14.2): THE one
        # barrier-ownership judgment, shared by execution
        # start (_foreign_barrier), resume, barrier rewrite
        # (_write_store_barrier) and collection
        # (_clear_store_barrier). The conditions are the
        # release side's strict form (design-review section 11, design
        # section 12.7): candidate, request, home and
        # environment must ALL agree. A field missing from the
        # barrier record is a disagreement -- absence is not
        # identity.
        return (barrier is not None
                and barrier.get("candidate_id") == candidate_id
                and barrier.get("request_id") == request_id
                and barrier.get("home") == str(self.home)
                and barrier.get("environment_id")
                == self.environment_id)

    def _foreign_barrier(self, request_id=None,
                         candidate_id=None):
        """The standing store barrier, when it belongs to a
        DIFFERENT transaction than the one asking. Ownership is
        judged by transaction, not only by journal (design-review
        section 8.2; design section 11.1): a barrier naming
        another request of this same home is foreign to this
        request too. The barrier of the asking transaction
        itself never bars it: its executions are governed by
        its own intent rules and the collection rule.
        design-review section 6 (design section 14.2): the ownership
        judgment is the shared _barrier_identity_ok -- when
        the asking transaction's candidate is known, a barrier
        whose candidate_id differs is foreign EVEN IF home,
        environment and request_id all agree. The 599 form
        compared home and request_id only, so such a barrier
        was treated as the transaction's own and vanished on
        its settlement (her E603-03)."""
        barrier = _read_json(self._barrier_path())
        if barrier is None:
            return None
        if candidate_id is not None:
            if self._barrier_identity_ok(
                    barrier, candidate_id, request_id):
                return None
            return barrier
        if barrier.get("home") != str(self.home):
            return barrier
        if barrier.get("environment_id") != self.environment_id:
            return barrier
        if (request_id is not None
                and barrier.get("request_id") != request_id):
            return barrier
        return None

    def _persist_durable_evidence(self, ev):
        """design-review F571-1 (design section 10.1): the candidate
        evidence is persisted write-once in TWO places before
        publication -- the home journal (journal/evidence/
        <candidate_id>.json) and the store (publication_evidence/
        <evidence_sha256>.json, content-addressed) -- so the full
        evidence survives the settlement that removes the
        intent, and later verification (terminal checks,
        publication-chain steps by any journal) works from the
        persisted body, not from a bare hash. An existing file
        must be identical; a different body under the same key
        is a conflict and the commit does not proceed."""
        self._evidence_dir().mkdir(parents=True, exist_ok=True)
        for path in (self._evidence_path(ev["candidate_id"]),
                     self._store_evidence_path(
                         ev["evidence_sha256"])):
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.is_file():
                existing = _read_json(path)
                if existing != ev:
                    raise RuntimeError(
                        "durable candidate evidence conflict at "
                        f"{path}: a different evidence body is "
                        "already persisted under this key")
                continue
            _atomic_write_json(path, ev)

    def _durable_evidence(self, evidence_sha256, candidate_id):
        """The persisted candidate evidence for a settled (or
        settling) transaction, verified by its own hash. The
        store-side content-addressed copy is authoritative for
        cross-journal verification; the home journal copy is the
        same body under the candidate's key. Returns the
        evidence dict, or None when no verified body exists."""
        if evidence_sha256:
            ev = _read_json(self._store_evidence_path(
                evidence_sha256))
            if ev is not None:
                body = {k: v for k, v in ev.items()
                        if k != "evidence_sha256"}
                if _sha(_canonical(body)) == evidence_sha256:
                    return ev
                return None
        if candidate_id:
            ev = _read_json(self._evidence_path(candidate_id))
            if ev is not None:
                body = {k: v for k, v in ev.items()
                        if k != "evidence_sha256"}
                if _sha(_canonical(body)) == ev.get(
                        "evidence_sha256"):
                    # design-review section 5.2 (design section 11.2):
                    # the home-side FALLBACK is a substitute for
                    # the store-side copy, so it must be the
                    # evidence that was REQUESTED -- when the
                    # caller named an evidence hash, a home body
                    # whose own hash differs from it is not the
                    # requested evidence and is not returned.
                    if (evidence_sha256
                            and ev.get("evidence_sha256")
                            != evidence_sha256):
                        return None
                    return ev
        return None

    def _pointer_path(self):
        return self._generations_dir() / "current.json"

    def _descriptor_path(self, n):
        return self._generations_dir() / f"gen-{n}.json"

    def _ensure(self):
        self.home.mkdir(parents=True, exist_ok=True)
        self._requests_dir().mkdir(parents=True, exist_ok=True)
        self._journal_dir().mkdir(parents=True, exist_ok=True)
        self._generations_dir().mkdir(parents=True, exist_ok=True)
        self._results_dir().mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _lock(self):
        # F571-1: recover() holds the lock across the handoff and
        # calls run() inside the same hold, so the officer
        # decision and the resumed execution are serialized as
        # one unit -- there is no window between them in which
        # another writer can acquire the lock and start a write.
        # Anchor F574-1 (the requirements anchor (design-review), design
        # section 9.9; supersedes the depth-only form): the
        # earlier per-instance depth counter was shared by every
        # thread using the instance, so a second thread saw the
        # first thread's depth and walked through WITHOUT any
        # exclusion. The hold is now an owner-tracking RLock:
        # re-entry is admitted only to the thread that owns the
        # hold; any other thread waits until the hold ends. Only
        # the outermost hold touches the flock (which serializes
        # across instances and processes), and the depth counter
        # is touched only by the owning thread, inside the RLock.
        with self._instance_rlock:
            if self._flock_depth == 0:
                self._ensure()
                # design-review section 4.4 (design section 11.1): the
                # common lock excludes at STORE level. The
                # outermost flock is taken on the store-side
                # window_commit.lock, not on a lock file inside
                # this home -- a per-home lock cannot serialize
                # two processes that reach the same store through
                # different instances, and method A names the
                # store as the unit of exclusion. The executor's
                # catalog_commit.lock remains the inner guard of
                # its check-and-replace section (a different file,
                # always taken after this one). A connection from
                # another process to the canonical home executes
                # through this same store lock, as before.
                lock_path = (self.executor.store_root
                             / "window_commit.lock")
                fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
                fcntl.flock(fd, fcntl.LOCK_EX)
                self._flock_fd = fd
            self._flock_depth += 1
            try:
                yield
            finally:
                self._flock_depth -= 1
                if self._flock_depth == 0:
                    fd, self._flock_fd = self._flock_fd, None
                    fcntl.flock(fd, fcntl.LOCK_UN)
                    os.close(fd)

    def current_generation(self) -> int:
        pointer = _read_json(self._pointer_path())
        return pointer["generation"] if pointer else 0

    def _descriptor(self, n):
        return _read_json(self._descriptor_path(n))

    def _verified_descriptor(self, n):
        # A generation descriptor is trusted only if its own
        # self-hash verifies (the same check query_record makes).
        desc = self._descriptor(n)
        if desc is None:
            return None
        body = {k: v for k, v in desc.items()
                if k != "descriptor_sha256"}
        if _sha(_canonical(body)) != desc.get("descriptor_sha256"):
            return None
        return desc

    def _row_digest_ok(self, row):
        # F567-3(4): the saved request row must still hash to the
        # canonical digest recorded at acceptance. A row whose
        # content was altered after acceptance is not executed.
        try:
            return (window_contract.request_digest(row["request"])
                    == row["canonical_sha256"])
        except Exception:
            return False

    # design-review sections 8/9 (design section 13.3/13.4): the
    # change-set block a current-format descriptor carries.
    # _finalize_commit writes the block as ONE unit; the
    # pre-anchor code wrote none of it. A descriptor's format
    # is judged on the block as a whole -- never on the
    # evidence field alone.
    _CHANGE_SET_FIELDS = ("request_digest", "operation",
                          "record_id", "revision",
                          "body_sha256",
                          "catalog_sha256_before",
                          "evidence_sha256")

    def _descriptor_format(self, desc):
        # "current": the descriptor carries any part of the
        # change-set block, so the WHOLE block -- evidence
        # included -- is mandatory for it. "legacy": the
        # descriptor carries none of the block (written by the
        # pre-anchor code); the section 12.3 tolerance applies
        # to that pinned legacy form only.
        if desc is None:
            return "legacy"
        for field in self._CHANGE_SET_FIELDS:
            if field in desc:
                return "current"
        return "legacy"

    def _journal_descriptor_max_generation(self):
        # The highest generation for which THIS journal holds
        # a descriptor file. Existence is the evidence: the
        # finalize always leaves the descriptor in this
        # journal BEFORE the pointer moves, so a descriptor
        # file at generation N proves this journal reached N,
        # whether or not its body still parses.
        gens = self._generations_dir()
        top = 0
        if gens.is_dir():
            for path in gens.glob("gen-*.json"):
                try:
                    n = int(path.name[4:-5])
                except ValueError:
                    continue
                top = max(top, n)
        return top

    def _store_publication_evidence(self):
        # design-review sections 4/15 (design section 14.1): the
        # store-side publication evidence. Under method A
        # (one store = one canonical window = one publication
        # history), a store whose binding this window has
        # verified attributes its publication history to THIS
        # window: the publication entries and the persisted
        # evidence bodies are this window's own record, not an
        # unattributable remnant. Returns (max_generation,
        # any_evidence, indeterminate): indeterminate is True
        # when an entry exists but cannot be read or carries
        # no generation -- attribution or generation cannot be
        # determined, and the caller must stop as UNKNOWN
        # rather than fall back to an initial state.
        max_gen = 0
        any_evidence = False
        indeterminate = False
        log_dir = self._publication_dir()
        if log_dir.is_dir():
            for path in sorted(log_dir.glob("*.json")):
                any_evidence = True
                try:
                    entry = _read_json(path)
                except Exception:
                    # An entry that cannot even be parsed is
                    # evidence whose generation cannot be
                    # determined: indeterminate, never absent.
                    entry = None
                gen = (entry.get("generation")
                       if isinstance(entry, dict) else None)
                if not isinstance(gen, int):
                    indeterminate = True
                    continue
                max_gen = max(max_gen, gen)
        ev_dir = self.executor.store_root / "publication_evidence"
        if ev_dir.is_dir() and any(ev_dir.iterdir()):
            any_evidence = True
        return (max_gen, any_evidence, indeterminate)

    def _journal_publication_claims(self):
        # design-review section 7 (design section 15.3), EXTENDED by
        # design-review section 6 (design section 16.1): this
        # journal's own settled records are publication
        # evidence, and the request rows and the result files
        # are INDEPENDENT attestations of it. A COMMITTED row
        # of a publication-bearing operation (ingest_stored /
        # revise_stored) and its settled result attest that a
        # publication happened, at the generation the result
        # names; a COMMITTED RESULT FILE attests the same ON
        # ITS OWN, even when the request row that produced it
        # is gone (her E605-01). Detecting the claim does not
        # CERTIFY the result as a legitimate publication --
        # it only bars the INITIAL identification while the
        # corresponding publication state cannot be confirmed
        # (design-review section 6.3); no row is rebuilt and no result
        # is repaired. Evidence that EXISTS but cannot be
        # read is not evidence that does not exist: a row or
        # result file that cannot be parsed makes the scan
        # INDETERMINATE, and the caller stops on the safe
        # side rather than treating the unreadable evidence
        # as absent (design-review section 6.2). Returns
        # (max_generation, any_claim, indeterminate):
        # any_claim is True when a publication-bearing
        # COMMITTED row or result exists even if its
        # generation cannot be read. FAILED rows and results
        # and result_query settlements are NOT publication
        # claims -- neither publishes (design-review section 7.3);
        # an ALREADY_INGESTED result is not counted either,
        # the original COMMITTED row and result exist for it.
        max_gen = 0
        any_claim = False
        indeterminate = False

        def note_result(res):
            nonlocal max_gen, any_claim
            if (isinstance(res, dict)
                    and res.get("outcome") == "COMMITTED"
                    and res.get("operation") in
                    ("ingest_stored", "revise_stored")):
                any_claim = True
                gen = res.get("generation")
                if isinstance(gen, int) and gen >= 1:
                    max_gen = max(max_gen, gen)

        req_dir = self._requests_dir()
        if req_dir.is_dir():
            for path in sorted(req_dir.glob("*.json")):
                try:
                    row = _read_json(path)
                except Exception:
                    indeterminate = True
                    continue
                if not isinstance(row, dict):
                    indeterminate = True
                    continue
                if row.get("state") != "COMMITTED":
                    continue
                op = (row.get("request") or {}).get("operation")
                if op not in ("ingest_stored", "revise_stored"):
                    continue
                any_claim = True
                res = None
                rpath = self._result_path(
                    row.get("request_id") or "")
                if rpath.is_file():
                    try:
                        res = _read_json(rpath)
                    except Exception:
                        indeterminate = True
                        res = None
                    if (res is not None
                            and not isinstance(res, dict)):
                        indeterminate = True
                        res = None
                if not isinstance(res, dict):
                    res = row.get("result")
                if (isinstance(res, dict)
                        and res.get("outcome") == "COMMITTED"):
                    gen = res.get("generation")
                    if isinstance(gen, int) and gen >= 1:
                        max_gen = max(max_gen, gen)
        res_dir = self._results_dir()
        if res_dir.is_dir():
            for path in sorted(res_dir.glob("*.json")):
                try:
                    res = _read_json(path)
                except Exception:
                    indeterminate = True
                    continue
                if not isinstance(res, dict):
                    indeterminate = True
                    continue
                note_result(res)
        return (max_gen, any_claim, indeterminate)

    def _candidate_evidence_attribution(self):
        # design-review sections 4.2/6 (design section 17.2): the
        # persisted candidate evidence is attributed to a
        # GENERATION and a TRANSACTION STAGE -- it is not
        # counted by mere existence. A candidate evidence
        # body is persisted at the ENTRANCE of
        # _finalize_commit, BEFORE the generation descriptor
        # is written and before the pointer advances (design
        # section 10.1), so a body attests that its
        # transaction ENTERED the commit for generation
        # base_generation + 1; it does not by itself attest
        # that the publication completed. Published,
        # unsettled and unknown are kept distinct (design-review
        # section 17): simply raising the attested maximum
        # with every evidence body would misread the
        # standing state of a transaction that stopped
        # mid-commit as a pointer regression and refuse its
        # legitimate recovery. Each self-verified body (the
        # store-side content-addressed copy and the journal
        # copy are the same body, persisted write-once in
        # both places) is attributed through the transaction
        # it names:
        # - the standing intent names this candidate ->
        #   UNSETTLED (the transaction's own recovery
        #   discipline owns it);
        # - its request row is COMMITTED and the settled
        #   result names this generation -> PUBLISHED (the
        #   generation counts as publication history);
        # - its request row is FAILED -> settled WITHOUT a
        #   publication (counts for nothing);
        # - its request row is in any other state ->
        #   UNSETTLED;
        # - no such row, a candidate mismatch, or a settled
        #   result that does not name this generation ->
        #   UNKNOWN (the body survives while the traces
        #   that would settle its stage are gone -- her
        #   E606-02: the descriptor, the publication entry,
        #   the row and the result of generation 2 removed,
        #   the pointer and the live catalog rolled back to
        #   generation 1, and only the candidate evidence
        #   remained; the state was read as PUBLISHED at
        #   generation 1 and generation 2 was reused).
        # A body that exists but cannot be read, is not a
        # dict, does not verify against its own hash, or
        # carries no integer base_generation is
        # INDETERMINATE: evidence that cannot be read is
        # not evidence that does not exist (design-review section
        # 6.2; the same rule section 16.1 fixed for rows and
        # results). So is a body in the UNKNOWN branch whose
        # claimed generation is contradicted by that
        # generation's independent attestation -- its
        # descriptor or its publication entry names a
        # different transaction: the body is verified only
        # by its own hash, so a substituted body, rewritten
        # to claim a lower generation and re-hashed
        # self-consistently, could otherwise duck under the
        # pointer as an old body of unknown stage (gate
        # attack G4 of this round;
        # _evidence_claim_contradicted). Returns
        # (published_max, unknown_gens,
        # any_body, indeterminate): unknown_gens holds the
        # generations named by UNKNOWN bodies; any_body is
        # True when at least one self-verified body naming
        # a generation was seen, whatever its stage -- the
        # survival of a commit-stage body is itself a trace
        # the INITIAL identification must not ignore (the
        # same standing the store-side existence signal
        # already had in the no-pointer branch).
        published_max = 0
        unknown_gens = set()
        any_body = False
        indeterminate = False
        bodies = {}
        for ev_dir in (self.executor.store_root
                       / "publication_evidence",
                       self._evidence_dir()):
            if not ev_dir.is_dir():
                continue
            for path in sorted(ev_dir.glob("*.json")):
                try:
                    ev = _read_json(path)
                except Exception:
                    indeterminate = True
                    continue
                if not isinstance(ev, dict):
                    indeterminate = True
                    continue
                body = {k: v for k, v in ev.items()
                        if k != "evidence_sha256"}
                if _sha(_canonical(body)) != ev.get(
                        "evidence_sha256"):
                    indeterminate = True
                    continue
                key = ev["evidence_sha256"]
                if key in bodies and bodies[key] != ev:
                    indeterminate = True
                    continue
                bodies[key] = ev
        try:
            intent = _read_json(self._intent_path())
        except Exception:
            intent = None
        for ev in bodies.values():
            base = ev.get("base_generation")
            if not isinstance(base, int) or base < 0:
                indeterminate = True
                continue
            gen = base + 1
            any_body = True
            cand = ev.get("candidate_id")
            if (intent is not None and cand is not None
                    and intent.get("candidate_id") == cand):
                continue  # UNSETTLED: the standing intent's
                # own transaction; its recovery discipline
                # owns it, and the intent itself bars a fresh
                # execution -- the identification is unchanged.
            row_path = self._row_path(ev.get("request_id")
                                      or "")
            try:
                row = _read_json(row_path)
            except Exception:
                # A request row that exists but cannot be
                # read is indeterminate evidence, exactly as
                # in the claims scan (section 16.1): the
                # body's stage cannot be determined, and the
                # identification stops on the safe side
                # rather than guessing from an unreadable
                # record.
                indeterminate = True
                continue
            if (not isinstance(row, dict)
                    or row.get("candidate_id") != cand):
                if self._evidence_claim_contradicted(gen, ev):
                    indeterminate = True
                else:
                    unknown_gens.add(gen)
                continue
            state = row.get("state")
            if state == "FAILED":
                continue  # settled without a publication:
                # the body is a remnant, but the settlement
                # itself proves no publication happened at
                # this generation through this transaction.
            if state != "COMMITTED":
                continue  # UNSETTLED: a live row in a
                # non-terminal state owns this evidence.
            res = None
            rpath = self._result_path(row.get("request_id")
                                      or "")
            if rpath.is_file():
                try:
                    res = _read_json(rpath)
                except Exception:
                    res = None
                if (res is not None
                        and not isinstance(res, dict)):
                    res = None
            if not isinstance(res, dict):
                res = row.get("result")
            if (isinstance(res, dict)
                    and res.get("outcome") == "COMMITTED"
                    and res.get("generation") == gen):
                published_max = max(published_max, gen)
            else:
                unknown_gens.add(gen)
        return (published_max, unknown_gens, any_body,
                indeterminate)

    def _evidence_claim_contradicted(self, generation, ev):
        # 606 round, pre-submission gate attack G4 (design
        # section 17.2): a candidate evidence body is verified
        # only by its OWN hash, so a body can be SUBSTITUTED --
        # rewritten to claim a lower base generation and
        # re-hashed self-consistently -- and duck under the
        # pointer as an "old" body of unknown stage. The
        # body's claimed generation is therefore cross-checked
        # against the INDEPENDENT attestation of that
        # generation, the same discipline sections 16.2/16.3
        # apply to descriptors: the generation's descriptor,
        # or its publication entry, names the transaction that
        # published that generation (candidate, request, the
        # catalog hash it landed, and the evidence hash it
        # cites). A body whose claim contradicts that
        # attestation is not evidence OF the claimed
        # generation at all; its claim is irreconcilable and
        # the body is indeterminate -- the identification
        # stops on the safe side rather than improving on the
        # strength of a rewritten body. Where NO attestation
        # of the claimed generation survives (her probe B:
        # the descriptor and the entry are both gone), there
        # is nothing to contradict, and the body is UNKNOWN
        # at its claimed generation as section 17.2 fixes.
        # The check runs only where the body's own
        # transaction record no longer accounts for it (the
        # UNKNOWN branch of the attribution): a body whose
        # row survives is classified by its row's stage --
        # in particular an abandoned transaction's persisted
        # body, whose row is settled FAILED, is explained by
        # its row and never reaches this check, so a later
        # legitimate publication of the same generation is
        # not refused on its account.
        try:
            desc = _read_json(self._descriptor_path(generation))
        except Exception:
            desc = None
        if isinstance(desc, dict):
            if (desc.get("candidate_id")
                    != ev.get("candidate_id")
                    or desc.get("request_id")
                    != ev.get("request_id")
                    or desc.get("catalog_sha256")
                    != ev.get("candidate_catalog_sha256")):
                return True
            named = desc.get("evidence_sha256")
            if (named is not None
                    and named != ev.get("evidence_sha256")):
                return True
            return False
        log_dir = self._publication_dir()
        if log_dir.is_dir():
            for path in sorted(log_dir.glob("*.json")):
                try:
                    entry = _read_json(path)
                except Exception:
                    continue
                if (not isinstance(entry, dict)
                        or entry.get("generation")
                        != generation):
                    continue
                if (entry.get("request_id")
                        != ev.get("request_id")
                        or entry.get("catalog_sha256_after")
                        != ev.get("candidate_catalog_sha256")):
                    return True
                named = entry.get("evidence_sha256")
                if (named is not None
                        and named != ev.get("evidence_sha256")):
                    return True
                return False
        return False

    def _publication_state(self):
        # design-review section 9 (design section 13.4), REVISED by
        # design-review sections 4/15 (design section 14.1), and by
        # design-review section 7 (design section 15.3): THE one
        # place where the publication state's identification
        # is fixed. Three properties are distinguished: the
        # pointer's EXISTENCE, the pointer's CONSISTENCY with
        # the descriptor it names (_pointer_binding_ok), and
        # the pointer's consistency with the PUBLICATION
        # HISTORY -- it must name the legitimate latest
        # published state. The first two never admit a new
        # execution without the third. Returns (state,
        # generation):
        # ("INITIAL", 0) -- no pointer, no descriptor in this
        # journal, NO store-side publication evidence, no
        # publication claim in this journal's own settled
        # rows and results, and no settled row or result that
        # exists but cannot be read: the never-published
        # initial state.
        # ("PUBLISHED", gen) -- a pointer exists and its
        # generation is at least the highest generation the
        # evidence (this journal's descriptors, the store's
        # publication entries, this journal's settled
        # publication claims, and the candidate evidence
        # attributed as published) attests, and no candidate
        # evidence above the pointer's generation is of an
        # undeterminable stage and no evidence body is
        # unreadable.
        # ("POINTER_LOST", None) -- no pointer, but a
        # descriptor, store-side publication evidence, a
        # settled publication claim, or a settled row or
        # result that exists but cannot be read remains:
        # publication happened (or its evidence cannot be
        # read) and its index is gone; never INITIAL
        # (her E599-05, E603-01, E604-03, E605-01).
        # ("POINTER_REGRESSED", gen) -- a pointer exists but
        # names a generation BELOW the highest the evidence
        # attests (a rollback), or a publication entry -- or
        # one of this journal's settled rows or results --
        # cannot be read so history consistency cannot be
        # determined: never a normal state (her E603-02,
        # E605-01).
        # The 599 form fixed the judgment on this journal's
        # records alone; design-review section 4 REJECTED that scope
        # limitation -- under method A the store-side
        # evidence IS this window's history once the binding
        # is verified, and where attribution cannot be
        # determined the state stops as UNKNOWN, never as
        # INITIAL. The 603 form in turn counted only the
        # descriptors and the store-side evidence; design-review
        # section 7 adds this journal's settled rows and
        # results, which are publication evidence of exactly
        # the same standing; design-review section 6 completes the
        # scan -- the result files are counted independently
        # of the rows, and a row or result that exists but
        # cannot be read makes the identification
        # indeterminate rather than absent. The one limit
        # that remains is
        # the one design-review section 7.2 ACCEPTED: when EVERY
        # observable trace is gone and the observable state
        # is identical to the initial state, identification
        # is impossible -- no evidence can attest what no
        # evidence records. No pointer-repair or ownership-
        # transfer function is built: detect and stop.
        # design-review sections 4.2/6 (design section 17.2)
        # completes the judgment material on one more side:
        # the persisted candidate evidence is attributed to
        # a generation and a transaction stage
        # (_candidate_evidence_attribution). A body
        # attributed PUBLISHED attests its generation
        # exactly as an entry, a descriptor or a settled
        # claim does. A body whose stage is UNKNOWN and
        # which names a generation ABOVE the pointer's
        # leaves the history consistency undeterminable --
        # the pointer may have been rolled back past a
        # publication whose other traces are gone -- and a
        # body that cannot be read at all is indeterminate
        # in the same way; both stop on the safe side. An
        # UNSETTLED body does not move the identification:
        # it belongs to a standing transaction whose intent
        # bars a fresh execution and whose resume follows
        # its own discipline -- counting it as publication
        # history would refuse that legitimate recovery
        # (design-review section 17). An unknown body at or below
        # the pointer's generation does not change the
        # identification either: that generation is
        # already superseded by the verified pointer
        # generation, and the question here is only whether
        # the pointer names the legitimate latest state.
        pointer = _read_json(self._pointer_path())
        jmax = self._journal_descriptor_max_generation()
        smax, any_evidence, indeterminate = \
            self._store_publication_evidence()
        cmax, any_claim, claims_indeterminate = \
            self._journal_publication_claims()
        cand_pub, cand_unknown, cand_any, \
            cand_indeterminate = \
            self._candidate_evidence_attribution()
        if pointer is not None:
            pgen = pointer.get("generation")
            if not isinstance(pgen, int):
                return ("POINTER_REGRESSED", None)
            if (indeterminate or claims_indeterminate
                    or cand_indeterminate
                    or pgen < jmax or pgen < smax
                    or pgen < cmax or pgen < cand_pub
                    or any(g > pgen for g in cand_unknown)):
                return ("POINTER_REGRESSED", pgen)
            return ("PUBLISHED", pgen)
        if (jmax >= 1 or any_evidence or any_claim
                or claims_indeterminate or cand_any
                or cand_indeterminate):
            return ("POINTER_LOST", None)
        return ("INITIAL", 0)

    def _pointer_binding_ok(self):
        # design-review F571-6 (design section 9.14): the publication
        # pointer must actually point at the descriptor it names.
        # A descriptor's self-hash proves the descriptor; it does
        # not prove the pointer refers to it. Wherever the
        # current generation is trusted (reads, fresh starts,
        # finalize), the pointer's descriptor_sha256 is compared
        # with the descriptor's real hash first.
        pointer = _read_json(self._pointer_path())
        if pointer is None:
            return True
        desc = self._verified_descriptor(pointer.get("generation"))
        return (desc is not None
                and pointer.get("descriptor_sha256")
                == desc.get("descriptor_sha256"))

    def _verify_terminal_outcome(self, row):
        # design-review F571-4 (design section 9.12): THE terminal
        # verification. Every path that reports a commit or lifts
        # the barrier (intent / INHIBIT) -- finalize's own
        # post-write check, the heal of a committed row with the
        # barriers still standing, the INHIBIT-only removal
        # boundary, the finalize-exception heal -- uses this one
        # verification, re-read from disk: the row is COMMITTED
        # and names this candidate; the result file names this
        # candidate, request, record and generation and agrees
        # with the result embedded in the row; the generation's
        # descriptor verifies and binds the same candidate,
        # request, record and revision, and its catalog hash is
        # the result's committed hash; the retained catalog body
        # of that hash verifies and contains the record at the
        # result's revision; and the publication pointer binds
        # its own current descriptor. Returns the verified result
        # dict, or None when anything fails to verify -- in which
        # case NOTHING is lifted and no result is reported.
        rid = row["request_id"]
        row_disk = _read_json(self._row_path(rid))
        if (row_disk is None
                or row_disk.get("state") != "COMMITTED"
                or row_disk.get("candidate_id")
                != row["candidate_id"]):
            return None
        # design-review section 7.2 (design section 11.3; her E583-04):
        # the stored row itself must still be the request that
        # was accepted -- its content collated against the
        # acceptance digest fixed in the row. A settled fact is
        # reported only when the accepted request, the durable
        # candidate evidence and the result belong to the SAME
        # transaction; a row whose request content was altered
        # after acceptance (the digest left untouched) verifies
        # as nothing here.
        if not self._row_digest_ok(row_disk):
            return None
        res = _read_json(self._result_path(rid))
        if (res is None
                or res.get("outcome") != "COMMITTED"
                or res.get("candidate_id") != row["candidate_id"]
                or res.get("request_id") != rid):
            return None
        embedded = row_disk.get("result") or {}
        # design-review F571-4 (design section 10.3; her E579-03): the
        # collation between the result file and the result
        # embedded in the row covers the WHOLE determination
        # evidence -- body hash and evidence hash included --
        # not only the four identity fields. A result that
        # agrees in part is not a verified terminal outcome.
        # design-review section 9 (design section 12.5): the fixed-key
        # subset is replaced by the WHOLE-result equality the
        # duplicate resolution already used (section 11.3a) --
        # a result file altered in ANY field the subset did
        # not name (her E589-05 altered finished_at) is not a
        # verified terminal outcome.
        if embedded != res:
            return None
        # design-review section 8 (design section 12.4): the THREE-WAY
        # digest binding. (1) The stored row's acceptance
        # digest: _row_digest_ok above recomputed the digest
        # from the row's current content and found it equal to
        # the row's canonical_sha256. (2) The durable candidate
        # evidence's request_digest (collated in the evidence
        # block below). (3) The committed public evidence's
        # request_digest: the result's, here, and the
        # descriptor's, collated against the result's below.
        # A row whose content AND self-digest were both
        # rewritten (her E589-04) passes (1) alone; it is the
        # binding to the independent persisted evidence that
        # detects it. All three must agree before the result
        # is served as this transaction's verified outcome.
        if res.get("request_digest") != row_disk[
                "canonical_sha256"]:
            return None
        gen = res.get("generation")
        if not isinstance(gen, int) or gen < 1:
            return None
        desc = self._verified_descriptor(gen)
        if (desc is None
                or desc.get("candidate_id") != row["candidate_id"]
                or desc.get("request_id") != rid
                or desc.get("record_id") != res.get("record_id")
                or desc.get("revision") != res.get("revision")
                or desc.get("catalog_sha256")
                != res.get("committed_catalog_hash")
                or desc.get("body_sha256")
                != res.get("body_sha256")
                or desc.get("evidence_sha256")
                != res.get("evidence_sha256")
                or desc.get("request_digest")
                != res.get("request_digest")):
            return None
        body = self.executor.catalog_body_at(desc["catalog_sha256"])
        if body is None:
            return None
        rec = next((r for r in body["records"]
                    if r.get("record_id") == res.get("record_id")),
                   None)
        if (rec is None
                or (rec.get("body") or {}).get("revision")
                != res.get("revision")):
            return None
        # design-review F571-1 (design section 10.1): when the commit
        # cites candidate evidence, the PERSISTED evidence body
        # must still exist and bind this very commit -- its
        # catalog hash, record, revision and body hash -- so a
        # settled transaction stays re-verifiable after the
        # intent that carried the evidence is gone (her
        # E579-08).
        # design-review section 8 (design section 13.3): for a
        # current-format descriptor the candidate evidence is
        # MANDATORY -- its absence is not a legacy tolerance.
        # (The equality collation above already refuses when
        # the result carries an evidence hash the descriptor
        # lacks; this refuses the symmetric case, where the
        # reference was removed from BOTH.)
        if (self._descriptor_format(desc) == "current"
                and desc.get("evidence_sha256") is None):
            return None
        if desc.get("evidence_sha256") is not None:
            ev = self._durable_evidence(
                desc["evidence_sha256"], row["candidate_id"])
            if (ev is None
                    or ev.get("candidate_id")
                    != row["candidate_id"]
                    or ev.get("request_id") != rid
                    # design-review section 8 (design section 12.4):
                    # leg (2) of the three-way digest binding --
                    # the durable evidence must name the SAME
                    # acceptance digest the stored row carries.
                    or ev.get("request_digest")
                    != row_disk["canonical_sha256"]
                    or ev.get("candidate_catalog_sha256")
                    != desc["catalog_sha256"]
                    or ev.get("record_id") != res.get("record_id")
                    or ev.get("resulting_revision")
                    != res.get("revision")
                    or ev.get("body_sha256")
                    != res.get("body_sha256")):
                return None
        # design-review F571-1 (design section 10.3, candidate
        # verification): the stored body's ACTUAL bytes verify
        # against the result's body hash -- the same check the
        # landed-evidence match makes (her E579-01).
        if res.get("body_sha256") is not None:
            if not self.executor._stored_body_verifies(
                    res["record_id"], res["revision"],
                    res["body_sha256"]):
                return None
        if not self._pointer_binding_ok():
            return None
        # design-review F571-4 (design section 10.3; her E579-02): for a
        # committed generation >= 1, a MISSING publication
        # pointer is an anomaly, not an uninitialized state --
        # generation 0 has no pointer by construction, but this
        # result claims generation >= 1, so the pointer must
        # exist and must not lag behind it.
        pointer = _read_json(self._pointer_path())
        if pointer is None or gen > pointer.get("generation"):
            return None
        return res

    def _landed_evidence_matches(self, intent, row, ev):
        # design-review F571-1/F571-2 (design section 9.11): the landed
        # catalog state matches the candidate evidence that was
        # fixed BEFORE the landing -- the evidence's own hash
        # verifies; it names this request, candidate and accepted
        # digest, and the snapshot this intent bound; the record
        # in the live catalog is at the evidence's resulting
        # revision with the evidence's body hash; and the stored
        # provenance FOR THAT REVISION is this request's. Used by
        # the resume classification and by the ALREADY_INGESTED
        # resolution alike.
        try:
            body = {k: v for k, v in ev.items()
                    if k != "evidence_sha256"}
            if _sha(_canonical(body)) != ev.get("evidence_sha256"):
                return False
        except Exception:
            return False
        if (ev.get("request_id") != row["request_id"]
                or ev.get("candidate_id") != row["candidate_id"]
                or ev.get("request_digest")
                != row["canonical_sha256"]
                or ev.get("execution_catalog_hash")
                != intent.get("execution_catalog_hash")):
            return False
        rec = self.executor.get_record(ev.get("record_id"))
        if rec is None:
            return False
        rbody = rec.get("body") or {}
        if (rbody.get("revision") != ev.get("resulting_revision")
                or rbody.get("sha256_at_storage")
                != ev.get("body_sha256")):
            return False
        # design-review F571-1 (design section 10.1; her E579-01): the
        # stored body's ACTUAL bytes are re-read and re-hashed
        # here too -- the catalog entry's recorded hash agreeing
        # with the evidence is not enough, because the body file
        # itself can be altered after the landing without
        # touching the catalog. This is the executor's existing
        # _stored_body_verifies (shared with the revise path);
        # no new verifier is introduced.
        if not self.executor._stored_body_verifies(
                ev.get("record_id"), ev.get("resulting_revision"),
                ev.get("body_sha256")):
            return False
        try:
            provenance = row["request"]["judgment"]["provenance"]
        except Exception:
            return False
        return self.executor.stored_provenance_matches(
            ev["record_id"], provenance,
            revision=ev.get("resulting_revision"))

    def _classify_resume_state(self, intent, row, snap):
        # design-review F571-5 (design section 9.13; her section 11.2
        # table): classify the live catalog against the snapshot
        # this transaction ORIGINALLY bound, before a resume
        # executes. The officer's decision selects a recovery
        # procedure for a verified state; it never converts an
        # unverified change into a legitimate one, so a state the
        # officer merely SAW is not thereby admissible.
        bound = intent.get("execution_catalog_hash")
        live = snap["sha256"]
        if bound is None:
            # A pre-binding legacy intent: design-review section 9.6
            # (design section 10.2) WITHDRAWS the former
            # proceed-on-UNBOUND path -- run() segregates this
            # classification as INTENT_EVIDENCE_MISSING and never
            # executes on the missing binding alone.
            return ("UNBOUND", None)
        if live == bound:
            return ("BOUND", 0)
        ev = intent.get("candidate_evidence")
        if (ev is not None
                and ev.get("candidate_catalog_sha256") == live):
            if self._landed_evidence_matches(intent, row, ev):
                return ("OWN_LANDED", ev)
            return ("UNEXPLAINED", None)
        steps = self._verify_publication_chain(live, bound)
        if steps is not None:
            return ("EXPLAINED", steps)
        return ("UNEXPLAINED", None)

    def _bind_executor_context(self, row, intent):
        # design-review F571-1 (design section 9.11): the transaction
        # context the executor needs to fix the verified
        # candidate's evidence before the catalog landing, plus
        # the sink that persists it into the standing intent.
        base_gen = intent.get("base_generation") if intent else None
        desc = (self._verified_descriptor(base_gen)
                if base_gen else None)
        self.executor._txn_context = {
            "request_id": row["request_id"],
            "candidate_id": row["candidate_id"],
            "request_digest": row["canonical_sha256"],
            "base_generation": base_gen,
            "base_descriptor_sha256": (
                desc.get("descriptor_sha256") if desc else None),
            "execution_catalog_hash": (
                intent.get("execution_catalog_hash")
                if intent else None),
        }
        self.executor._evidence_sink = \
            self._persist_candidate_evidence

    def _unbind_executor_context(self):
        self.executor._txn_context = None
        self.executor._evidence_sink = None

    def _persist_candidate_evidence(self, evidence):
        # The evidence sink: the candidate evidence is fixed
        # INTO the standing intent (fsync'd atomic write) before
        # the executor lands the catalog. Evidence that does not
        # name the standing intent is refused -- the landing then
        # does not happen (the executor raises).
        intent = _read_json(self._intent_path())
        if (intent is None
                or intent.get("request_id")
                != evidence.get("request_id")
                or intent.get("candidate_id")
                != evidence.get("candidate_id")):
            raise RuntimeError(
                "candidate evidence does not name the standing "
                "intent; refusing to fix it")
        intent["candidate_evidence"] = evidence
        _atomic_write_json(self._intent_path(), intent)

    def _clear_inhibit_for(self, candidate_id, request_id):
        # design-review section 11 (design section 12.7): the identity
        # used for collection comes from the VERIFIED settlement
        # evidence (the result that passed the typed terminal
        # verification), passed by every caller as mandatory
        # arguments -- never inferred from another standing
        # barrier. The 583 form took the request_id from the
        # INHIBIT file when one was present and passed None
        # otherwise, so the full-identity collation held only
        # when the caller happened to know the request (her
        # E589-07). The INHIBIT itself is removed only when it
        # names THIS transaction in full (candidate AND
        # request); an INHIBIT naming another transaction is
        # that transaction's barrier and stays.
        inh = _read_json(self._inhibit_path())
        if (inh is not None
                and inh.get("candidate_id") == candidate_id
                and inh.get("request_id") == request_id):
            self._remove_file(self._inhibit_path())
        # A verified resolution of this transaction also clears
        # the store-side barrier it owned (design section 10.2).
        # design-review section 8.2 (design section 11.4): the store
        # barrier clear is attempted ALWAYS, not only when an
        # INHIBIT file was present to clear -- a stop after the
        # INHIBIT was removed but before the barrier's removal
        # leaves ONLY the barrier, and the one collection rule
        # (verified settlement + the barrier names this
        # transaction in full) must still collect it (her
        # E583-05). _clear_store_barrier collates the barrier's
        # candidate, request, home and environment_id.
        self._clear_store_barrier(candidate_id, request_id)

    def submit(self, request_obj) -> dict:
        try:
            validated = window_contract.validate_request(request_obj)
        except window_contract.ContractError as e:
            return {"outcome": "REJECTED", "code": e.code, "detail": e.detail}

        digest = window_contract.request_digest(validated)
        rid = validated["request_id"]

        self._ensure()
        path = self._row_path(rid)

        existing = _read_json(path)
        if existing is not None:
            if existing["canonical_sha256"] == digest:
                return {
                    "outcome": "ACCEPTED",
                    "duplicate": True,
                    "request_id": rid,
                    "candidate_id": existing["candidate_id"],
                    "state": existing["state"],
                    "reference": rid,
                }
            else:
                return {
                    "outcome": "CONFLICT",
                    "request_id": rid,
                    "detail": "same request_id with different content; the original request and its recipient are kept",
                }

        candidate_id = "cand_" + uuid.uuid4().hex[:26]
        snap = self.executor.snapshot()
        state = "BLOCKED" if _read_json(self._inhibit_path()) is not None else "ACCEPTED"

        row = {
            "request_id": rid,
            "environment_id": self.environment_id,
            "candidate_id": candidate_id,
            "canonical_sha256": digest,
            "request": validated,
            "state": state,
            "enqueue_catalog_hash": snap["sha256"],
            "received_at": _now(),
            "result": None,
        }
        payload = json.dumps(row, ensure_ascii=False, indent=1).encode("utf-8")

        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            with os.fdopen(fd, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
        except FileExistsError:
            existing = _read_json(path)
            if existing is not None:
                if existing["canonical_sha256"] == digest:
                    return {
                        "outcome": "ACCEPTED",
                        "duplicate": True,
                        "request_id": rid,
                        "candidate_id": existing["candidate_id"],
                        "state": existing["state"],
                        "reference": rid,
                    }
                else:
                    return {
                        "outcome": "CONFLICT",
                        "request_id": rid,
                        "detail": "same request_id with different content; the original request and its recipient are kept",
                    }
            raise

        _fsync_dir(self._requests_dir())
        return {
            "outcome": "ACCEPTED",
            "duplicate": False,
            "request_id": rid,
            "candidate_id": candidate_id,
            "state": state,
            "reference": rid,
        }

    def _advance_pointer(self, gen, descriptor_sha256, expected_current):
        # F571-4 (design-review section 6.5): CAS for the publication
        # pointer. The pointer is re-read immediately before the
        # rewrite and must still show the expected generation; if
        # publication has moved since the caller's check, the
        # rewrite does NOT happen (a stale publication is never
        # finalized over a moved pointer) and the caller takes
        # the recovery discipline.
        current = self.current_generation()
        if current != expected_current:
            raise RuntimeError(
                f"publication pointer moved before rewrite: "
                f"expected generation {expected_current}, found "
                f"{current}")
        _atomic_write_json(self._pointer_path(), {
            "generation": gen,
            "descriptor_sha256": descriptor_sha256
        })

    def _finalize_commit(self, row, outcome, base_generation=None):
        # design-review F571-6 (design section 9.14): a publication
        # pointer that does not bind its descriptor is not a
        # verified published state; nothing is finalized on top
        # of it.
        if not self._pointer_binding_ok():
            raise RuntimeError(
                "publication pointer does not bind its "
                "generation descriptor; refusing to finalize")
        base = self.current_generation()
        # F567-4 (core half): the publication must build on the
        # generation the transaction started from (recorded in the
        # intent). A moved base means the verified input and the
        # commit target have come apart; refuse and let the caller
        # take the recovery discipline.
        if base_generation is not None and base != base_generation:
            raise RuntimeError(
                f"base generation moved: intent base "
                f"{base_generation}, current {base}")
        # Anchor F571-5 (design section 9.6): the change set must
        # build on the execution snapshot bound into the intent at
        # execution start. If the catalog the executor started
        # from is not that snapshot, the change is unexplained;
        # refuse and take the recovery discipline. The bound hash
        # is read from the intent on disk (the intent is the
        # transaction's own persisted state), so this signature
        # stays the one the F571 round fixed.
        intent_now = _read_json(self._intent_path())
        execution_catalog_hash = None
        acceptable_befores = set()
        if (intent_now is not None
                and intent_now.get("request_id") == row["request_id"]):
            execution_catalog_hash = intent_now.get(
                "execution_catalog_hash")
            if execution_catalog_hash is not None:
                acceptable_befores.add(execution_catalog_hash)
            # A resumed finalization of a write that landed
            # BEFORE the resume builds on the ORIGINALLY bound
            # snapshot (recorded as the rebind's "from"), not on
            # the rebound current state: the rebind authorizes
            # executions that run under the officer's decision,
            # while a landed write is verified against the
            # snapshot its own execution started from.
            rebound = intent_now.get("snapshot_rebound") or {}
            if rebound.get("from") is not None:
                acceptable_befores.add(rebound["from"])
            # design-review F571-5 (design section 9.13): a resume whose
            # live state was verified as EXPLAINED by the
            # publication chain executes against that verified
            # live state; its hash is an acceptable before-hash.
            # The originally bound snapshot itself is NOT
            # rewritten -- the verification is recorded alongside
            # it (resume_state_verified), not over it.
            rsv = intent_now.get("resume_state_verified") or {}
            if rsv.get("catalog_sha256") is not None:
                acceptable_befores.add(rsv["catalog_sha256"])
        if (execution_catalog_hash is not None
                and outcome.get("catalog_sha256_before") is not None
                and outcome["catalog_sha256_before"]
                not in acceptable_befores):
            raise RuntimeError(
                f"execution snapshot moved: intent bound "
                f"{execution_catalog_hash}, executor started from "
                f"{outcome['catalog_sha256_before']}")
        # design-review F571-1 (design section 9.11): the candidate
        # evidence fixed in the intent before the landing is
        # cited (by its own hash) in the descriptor, the result
        # and the publication entry, so all four persisted
        # artifacts bind to the same evidence without duplicating
        # it in full.
        # design-review F571-1 (design section 10.1): the evidence is a
        # MANDATORY condition of settlement. It must exist in the
        # standing intent, verify by its own hash, and bind this
        # transaction in full -- identity, operation, base
        # generation, execution snapshot, record, revisions, body
        # hash and candidate catalog hash -- against the row and
        # the execution outcome. A commit whose evidence cannot
        # be collated in full is refused here (the caller takes
        # the recovery discipline), because after settlement the
        # intent is gone and only the collated evidence remains.
        ev_now = None
        if (intent_now is not None
                and intent_now.get("request_id")
                == row["request_id"]):
            cand_ev = intent_now.get("candidate_evidence")
            if (cand_ev is not None
                    and cand_ev.get("candidate_id")
                    == row["candidate_id"]):
                ev_now = cand_ev
        if ev_now is None:
            raise RuntimeError(
                "no candidate evidence is bound to this "
                "transaction; settlement without durable "
                "determination evidence is refused (design-review "
                "F571-1)")
        ev_body = {k: v for k, v in ev_now.items()
                   if k != "evidence_sha256"}
        if _sha(_canonical(ev_body)) != ev_now.get(
                "evidence_sha256"):
            raise RuntimeError(
                "candidate evidence failed its own digest check "
                "in _finalize_commit (design-review F571-1)")
        # The previous revision is collated against the BEFORE
        # state itself (the retained catalog body the execution
        # started from): the record is absent there for an
        # ingest (previous revision 0) and present at exactly
        # the evidence's previous revision for a revise. (The
        # executor's outcome dict carries no previous_revision
        # field; the before-body is the independent source.)
        # design-review section 5.1 (design section 11.2): the former
        # fallback INFERRED the previous revision (outcome
        # revision - 1) when the before-body could not be
        # obtained. That is abolished: a settlement whose prior
        # state is required to be verified does not pass on an
        # inferred value -- if the retained before-body cannot
        # be obtained, the commit does not finalize.
        before_body = self.executor.catalog_body_at(
            outcome["catalog_sha256_before"])
        if before_body is not None:
            prev_rec = next(
                (r for r in before_body["records"]
                 if r.get("record_id") == outcome["record_id"]),
                None)
            prev_ok = (
                (prev_rec is None
                 and ev_now.get("previous_revision") == 0)
                or (prev_rec is not None
                    and (prev_rec.get("body") or {}).get("revision")
                    == ev_now.get("previous_revision")))
        else:
            prev_ok = False
        # design-review sections 5.1/6.3 (design section 11.2): the
        # mandatory collation covers the evidence IN FULL --
        # candidate_id, base_descriptor_sha256 and
        # validation_result included. The base descriptor hash
        # is collated against the verified descriptor of the
        # generation the evidence names as its base (null for a
        # generation-0 base, where no descriptor exists); the
        # validation result must be the one form the executor
        # fixes for a verified candidate (PASS, zero problems)
        # -- an evidence body whose own hash verifies but whose
        # recorded validation is not a pass does not settle.
        base_gen_ev = ev_now.get("base_generation")
        base_desc = (self._verified_descriptor(base_gen_ev)
                     if base_gen_ev else None)
        base_desc_ok = (
            (not base_gen_ev
             and ev_now.get("base_descriptor_sha256") is None)
            or (base_desc is not None
                and base_desc.get("descriptor_sha256")
                == ev_now.get("base_descriptor_sha256")))
        if not (
                ev_now.get("candidate_id") == row["candidate_id"]
                and ev_now.get("request_id") == row["request_id"]
                and ev_now.get("request_digest")
                == row["canonical_sha256"]
                and ev_now.get("operation")
                == row["request"]["operation"]
                and ev_now.get("base_generation") == base
                and base_desc_ok
                and ev_now.get("validation_result")
                == {"status": "PASS", "problems": 0}
                and ev_now.get("record_id")
                == outcome["record_id"]
                and prev_ok
                and ev_now.get("resulting_revision")
                == outcome["revision"]
                and ev_now.get("body_sha256")
                == outcome.get("sha256_at_storage")
                and ev_now.get("candidate_catalog_sha256")
                == outcome["catalog_sha256_after"]
                and ev_now.get("execution_catalog_hash")
                in acceptable_befores):
            raise RuntimeError(
                "candidate evidence does not bind this "
                "transaction in full; settlement is refused "
                "(design-review F571-1)")
        # The full evidence is persisted write-once in the home
        # journal and in the store BEFORE the descriptor is
        # written, so it survives the settlement that removes
        # the intent (design section 10.1).
        self._persist_durable_evidence(ev_now)
        # design-review section 6.3 (design section 11.2; her E583-02):
        # PRE-PUBLICATION body verification. The stored body of
        # the record about to be published is verified HERE --
        # its manifest entry for the outcome revision is unique,
        # its recorded hash is the outcome's body hash, and the
        # stored file's ACTUAL bytes re-hash to it (the
        # executor's existing _stored_body_verifies, shared
        # with the landed-evidence match; no new verifier). The
        # 579 form verified the retained CATALOG before
        # publication but left the BODY to terminal
        # verification, so a body corrupted at the finalize
        # entrance was published and failed only afterwards.
        # A failure here keeps the previous pointer: nothing is
        # published.
        if not self.executor._stored_body_verifies(
                outcome["record_id"], outcome["revision"],
                outcome.get("sha256_at_storage")):
            raise RuntimeError(
                "the stored body of the record to be published "
                "does not verify against its manifest entry and "
                "its actual stored bytes; the pointer is not "
                "advanced (design-review F571-6)")
        gen = base + 1
        # Anchor F571-1 (design section 9.2): the descriptor
        # persists the whole change set as evidence -- the
        # verified candidate, the request and its input digest,
        # the operation, the record and revision, the body hash
        # and both catalog hashes -- so a later recovery can
        # verify that a published catalog is THIS transaction's
        # commit and not a misattributed one.
        descriptor = {
            "generation": gen,
            "parent": base,
            "catalog_sha256": outcome["catalog_sha256_after"],
            "records": outcome["records_after"],
            "candidate_id": row["candidate_id"],
            "request_id": row["request_id"],
            "request_digest": row["canonical_sha256"],
            "operation": row["request"]["operation"],
            "record_id": outcome["record_id"],
            "revision": outcome["revision"],
            "body_sha256": outcome.get("sha256_at_storage"),
            "catalog_sha256_before": outcome.get(
                "catalog_sha256_before"),
            "committed_at": _now()
        }
        descriptor["evidence_sha256"] = ev_now.get(
            "evidence_sha256")
        descriptor["descriptor_sha256"] = _sha(_canonical(descriptor))
        # design-review section 9 (design section 13.4): a
        # generation descriptor is IMMUTABLE for its
        # generation number. Re-confirming a byte-identical
        # descriptor is idempotent; replacing an existing
        # descriptor with a DIFFERENT transaction's is
        # refused -- the overwrite her E599-05 performed
        # through a lost pointer cannot recur on any path
        # that reaches this write.
        existing_desc = _read_json(self._descriptor_path(gen))
        if (existing_desc is not None
                and existing_desc != descriptor):
            raise RuntimeError(
                "generation %d already has a descriptor with "
                "different content; generation descriptors "
                "are immutable" % gen)
        _atomic_write_json(self._descriptor_path(gen), descriptor)
        # design-review F571-6 (design section 10.3; her E579-07):
        # PRE-PUBLICATION verification. The descriptor is read
        # back from disk and verified, and the retained
        # candidate body is verified to carry this record at
        # the outcome revision, BEFORE the pointer moves. A
        # failure here keeps the previous pointer: publication
        # has not happened yet.
        if self._verified_descriptor(gen) != descriptor:
            raise RuntimeError(
                "the generation descriptor failed read-back "
                "verification before publication; the pointer "
                "is not advanced (design-review F571-6)")
        retained = self.executor.catalog_body_at(
            outcome["catalog_sha256_after"])
        retained_rec = None
        if retained is not None:
            retained_rec = next(
                (r for r in retained["records"]
                 if r.get("record_id") == outcome["record_id"]),
                None)
        if (retained_rec is None
                or (retained_rec.get("body") or {}).get("revision")
                != outcome["revision"]):
            raise RuntimeError(
                "the retained candidate body does not carry "
                "this record at the outcome revision; the "
                "pointer is not advanced (design-review F571-6)")
        # F571-4: the pointer rewrite itself is CAS-guarded
        # against the generation verified at entry (base), not
        # merely checked once at finalize entry.
        self._advance_pointer(gen, descriptor["descriptor_sha256"],
                              expected_current=base)
        # Anchor F571-1/F571-5 (design sections 9.2 and 9.6): the
        # same change-set evidence is also persisted store-side as
        # a publication entry, keyed by the after-hash, so the
        # published chain can be verified from the store itself,
        # by any window instance, without trusting another
        # journal.
        self._write_publication_entry(descriptor)
        result = {
            "request_id": row["request_id"],
            "candidate_id": row["candidate_id"],
            "outcome": "COMMITTED",
            "record_id": outcome["record_id"],
            "revision": outcome["revision"],
            "committed_catalog_hash": outcome["catalog_sha256_after"],
            "generation": gen,
            "request_digest": row["canonical_sha256"],
            "operation": row["request"]["operation"],
            "body_sha256": outcome.get("sha256_at_storage"),
            "finished_at": _now()
        }
        result["evidence_sha256"] = ev_now.get("evidence_sha256")
        _atomic_write_json(self._result_path(row["request_id"]), result)
        row["state"] = "COMMITTED"
        row["result"] = result
        _atomic_write_json(self._row_path(row["request_id"]), row)
        # Anchor F571-4 (design section 9.5), unified by design-review
        # (design section 9.12): the barrier is removed only
        # after THE terminal verification passes on the state
        # just written (row, result, descriptor, pointer and
        # retained body, all re-read from disk). If
        # verification fails, the intent and INHIBIT stay in
        # place and the caller takes the recovery discipline.
        # design-review section 10 (design section 12.6): the check
        # goes through the typed dispatch like every other
        # terminal collection path; for the COMMITTED result
        # just written the dispatch IS _verify_terminal_outcome.
        if self._verified_stored_result(row) is None:
            raise RuntimeError(
                "terminal outcome could not be verified from disk; "
                "the intent and INHIBIT are left in place")
        intent = self._intent_path()
        if intent.exists():
            self._remove_file(intent)
        # A verified resolution also clears an INHIBIT that names
        # this candidate (the resumed-run path keeps INHIBIT in
        # place until this point), and the store-side barrier
        # this transaction owned (design section 10.2).
        self._clear_inhibit_for(row["candidate_id"],
                                row["request_id"])
        self._clear_store_barrier(row["candidate_id"],
                        row["request_id"])
        return result

    # ---- store-side publication log (anchor F571-1 / F571-5) ----

    def _publication_dir(self):
        return self.executor.store_root / "publication_log"

    def _write_publication_entry(self, descriptor):
        entry = {
            "catalog_sha256_before": descriptor.get(
                "catalog_sha256_before"),
            "catalog_sha256_after": descriptor["catalog_sha256"],
            "record_id": descriptor["record_id"],
            "revision": descriptor["revision"],
            "body_sha256": descriptor.get("body_sha256"),
            "request_id": descriptor["request_id"],
            "request_digest": descriptor["request_digest"],
            "operation": descriptor["operation"],
            "generation": descriptor["generation"],
            "published_at": descriptor["committed_at"],
        }
        # design-review F571-5 (design section 9.15): the entry cites the
        # candidate evidence by its hash, so a publication-chain
        # step can be tied to the pre-fixed evidence of the
        # transaction that published it, not only to the shape of
        # its change set.
        if descriptor.get("evidence_sha256") is not None:
            entry["evidence_sha256"] = descriptor[
                "evidence_sha256"]
        path = (self._publication_dir()
                / f"{entry['catalog_sha256_after']}.json")
        if path.is_file():
            try:
                existing = _read_json(path)
            except Exception:
                existing = None
            keys = [k for k in entry
                    if k not in ("published_at", "generation")]
            if (existing is not None
                    and all(existing.get(k) == entry[k] for k in keys)):
                return
            raise RuntimeError(
                "publication entry conflict for the same "
                "after-hash; refusing to publish")
        self._publication_dir().mkdir(parents=True, exist_ok=True)
        _atomic_write_json(path, entry)

    @staticmethod
    def _change_set_matches(before_body, after_body, entry):
        # The two retained bodies must differ in exactly the
        # entry's one record, and that record's revision and
        # stored body hash must be the entry's. Anything else is
        # not the change the entry claims to publish.
        try:
            b = {r["record_id"]: r for r in before_body["records"]}
            a = {r["record_id"]: r for r in after_body["records"]}
        except Exception:
            return False
        changed = {rid for rid in set(a) | set(b)
                   if a.get(rid) != b.get(rid)}
        if changed != {entry["record_id"]}:
            return False
        rec = a[entry["record_id"]]
        body = rec.get("body") or {}
        if body.get("revision") != entry["revision"]:
            return False
        if (entry.get("body_sha256") is not None
                and body.get("sha256_at_storage")
                != entry["body_sha256"]):
            return False
        return True

    def _chain_step_before(self, cur, descs):
        """One verified publication-chain step: the before-hash
        of the publication that produced catalog `cur`, or None
        when the step cannot be verified in full (entry, cited
        evidence body, descriptor agreement where held, retained
        bodies and change set). Shared by the anchored walk and
        the walk to the chain's root (design section 10.2)."""
        try:
            entry = _read_json(self._publication_dir()
                               / f"{cur}.json")
        except Exception:
            return None
        if (entry is None
                or entry.get("catalog_sha256_after") != cur):
            return None
        # An entry that does not cite the candidate evidence
        # fixed before its landing cannot explain a step:
        # entries written before the evidence binding existed
        # are treated as unexplained (fail-closed), like
        # legacy intents without evidence.
        if not entry.get("evidence_sha256"):
            return None
        # design-review section 9.4 (design section 10.2): citing the
        # evidence hash is not enough -- the PERSISTED evidence
        # body the hash names must exist, verify by its own
        # hash, and bind this very step (its candidate catalog
        # is this step's after-hash; its record, revision, body
        # hash and request digest are the entry's). A step whose
        # evidence body is gone or disagrees explains nothing.
        step_ev = self._durable_evidence(
            entry["evidence_sha256"], None)
        if (step_ev is None
                or step_ev.get("candidate_catalog_sha256") != cur
                or step_ev.get("record_id")
                != entry.get("record_id")
                or step_ev.get("resulting_revision")
                != entry.get("revision")
                or step_ev.get("body_sha256")
                != entry.get("body_sha256")
                or step_ev.get("request_digest")
                != entry.get("request_digest")):
            return None
        before_hash = entry.get("catalog_sha256_before")
        if not before_hash:
            return None
        # design-review section 4.4 (design section 11.5): the step's
        # evidence is collated DIRECTLY against the entry's
        # before-hash -- the execution snapshot the publishing
        # transaction bound (its evidence's
        # execution_catalog_hash) must BE the before-state this
        # entry claims. The 579 form verified the evidence
        # against the entry's after-side and change set, but
        # never this pair directly.
        if step_ev.get("execution_catalog_hash") != before_hash:
            return None
        d = descs.get(cur)
        if (d is not None
                and (d.get("request_digest")
                     != entry.get("request_digest")
                     or d.get("record_id")
                     != entry.get("record_id")
                     or d.get("catalog_sha256_before")
                     != before_hash)):
            return None
        after_body = self.executor.catalog_body_at(cur)
        before_body = self.executor.catalog_body_at(before_hash)
        if after_body is None or before_body is None:
            return None
        if not self._change_set_matches(before_body, after_body,
                                        entry):
            return None
        return before_hash

    def _chain_descriptors(self):
        # design-review F571-5 (design section 9.15): where THIS journal
        # holds a generation descriptor for a step's catalog, the
        # entry must agree with it -- the chain then shows not
        # only that the change SET has the right shape, but that
        # the step is the publication this journal recorded.
        descs = {}
        for n in range(1, self.current_generation() + 1):
            d = self._verified_descriptor(n)
            if d is not None:
                descs[d["catalog_sha256"]] = d
        return descs

    def _verify_publication_chain(self, live_hash, anchor_hash):
        """Anchor F571-5 (design section 9.6): walk the store-side
        publication log backward from the live catalog hash to
        this journal's latest published generation, verifying
        every step against the retained catalog bodies. Returns
        the number of verified steps, or None if any step cannot
        be verified (an unexplained change)."""
        if live_hash == anchor_hash:
            return 0
        descs = self._chain_descriptors()
        cur = live_hash
        seen = set()
        steps = 0
        while cur != anchor_hash:
            if cur in seen or steps >= 100000:
                return None
            seen.add(cur)
            before_hash = self._chain_step_before(cur, descs)
            if before_hash is None:
                return None
            cur = before_hash
            steps += 1
        return steps

    def _verify_publication_chain_to_root(self, live_hash,
                                          initial_hash=None):
        """design-review F571-5 (design section 10.2; her E579-04): the
        same walk, continued to the chain's ROOT. Used when a
        generation-0 journal adopts a published store's live
        state: the state is adopted only when every step back
        to the root verifies. Returns the number of verified
        steps, or None.
        design-review section 4.4 (design section 11.5): the root is no
        longer ANY point that merely has a retained body and no
        publication entry -- such a point is accepted as the
        root only when it IS the known initial state: the
        catalog hash recorded in the store binding when the
        canonical window bound this store (for a store the
        window has owned since its first publication, that is
        the store's initial catalog itself). A retained body
        whose entry is missing mid-chain therefore explains
        nothing: the walk fails instead of stopping there."""
        # The root may be given explicitly (the officer
        # binding recovery collates against the JOURNAL copy's
        # initial state, whose store copy may be the divergent
        # artifact -- design section 11.8); by default it is
        # the store binding's recorded initial state.
        if initial_hash is None:
            binding = _read_json(self._binding_path())
            initial_hash = (binding or {}).get(
                "initial_catalog_sha256")
        if not initial_hash:
            return None
        descs = self._chain_descriptors()
        cur = live_hash
        seen = set()
        steps = 0
        while True:
            if cur in seen or steps >= 100000:
                return None
            seen.add(cur)
            if not (self._publication_dir()
                    / f"{cur}.json").is_file():
                if cur != initial_hash:
                    return None
                if self.executor.catalog_body_at(cur) is None:
                    return None
                return steps
            before_hash = self._chain_step_before(cur, descs)
            if before_hash is None:
                return None
            cur = before_hash
            steps += 1

    def _recovery_evidence_collates(self, ev, own, row,
                                    intent=None):
        """design-review section 7 (design section 12.3): the full
        transaction-identity collation for the candidate
        evidence a descriptor-recovery publication relies on --
        the same binding the normal finalize requires of the
        evidence it settles on: the evidence verifies by its
        own hash, is the evidence the descriptor cites, and
        binds this request, its acceptance digest, the record,
        the revision, the body hash and the candidate catalog
        the descriptor publishes.
        design-review section 8 (design section 13.3): the field set
        is the SAME set the normal commit collates in
        _finalize_commit -- operation, base generation, base
        descriptor, execution catalog, previous revision and
        the validation result included. Where a normal and a
        recovery commit handle the same verified candidate,
        the evidence collation is not maintained twice with
        different fields (her E599-04, source-level part)."""
        try:
            body = {k: v for k, v in ev.items()
                    if k != "evidence_sha256"}
            if _sha(_canonical(body)) != ev.get(
                    "evidence_sha256"):
                return False
        except Exception:
            return False
        if not (
            ev.get("evidence_sha256")
            == own.get("evidence_sha256")
            and ev.get("candidate_id") == row["candidate_id"]
            and ev.get("request_id") == row["request_id"]
            and ev.get("request_digest")
            == row["canonical_sha256"]
            and ev.get("record_id") == own.get("record_id")
            and ev.get("resulting_revision")
            == own.get("revision")
            and ev.get("body_sha256")
            == own.get("body_sha256")
            and ev.get("candidate_catalog_sha256")
            == own.get("catalog_sha256")):
            return False
        try:
            if ev.get("operation") != own.get("operation"):
                return False
            if ev.get("operation") != row["request"]["operation"]:
                return False
            base = own.get("parent")
            if ev.get("base_generation") != base:
                return False
            if not base:
                if ev.get("base_descriptor_sha256") is not None:
                    return False
            else:
                base_desc = self._verified_descriptor(base)
                if (base_desc is None
                        or ev.get("base_descriptor_sha256")
                        != base_desc["descriptor_sha256"]):
                    return False
            # The execution catalog must be one of the
            # before-states the finalize discipline accepts:
            # the descriptor's own before-hash, or the
            # execution context bound in the standing intent.
            acceptable_befores = {own.get("catalog_sha256_before")}
            if isinstance(intent, dict):
                acceptable_befores.add(
                    intent.get("execution_catalog_hash"))
                rb = intent.get("rebound") or {}
                acceptable_befores.add(rb.get("from"))
                rsv = intent.get("resume_state_verified") or {}
                acceptable_befores.add(rsv.get("catalog_sha256"))
            if ev.get("execution_catalog_hash") \
                    not in acceptable_befores:
                return False
            before_body = self.executor.catalog_body_at(
                own.get("catalog_sha256_before"))
            if before_body is None:
                return False
            prev = None
            for rec in before_body["records"]:
                if rec["record_id"] == own.get("record_id"):
                    prev = rec
                    break
            if prev is None:
                if ev.get("previous_revision") != 0:
                    return False
            elif ev.get("previous_revision") \
                    != prev["body"]["revision"]:
                return False
            if ev.get("validation_result") != {"status": "PASS",
                                                "problems": 0}:
                return False
        except Exception:
            return False
        return True


    def _resolve_already_ingested(self, row, record_id, intent):
        """F567-3(5): decide what an ALREADY_INGESTED raised during
        THIS transaction means. Returns (status, payload):
        - ("COMMITTED_RESULT", result): the record is this
          transaction's own commit and its generation is verified
          published (the pointer is advanced here if the descriptor
          was written but the pointer had not moved).
        - ("NEEDS_FINALIZE", outcome): the catalog write landed
          but publication never started; the caller completes it
          through _finalize_commit.
        - ("DUPLICATE", None): the record pre-existed in the
          published generation -- another transaction's commit;
          the classic duplicate resolution applies.
        - ("UNVERIFIABLE", None): the record cannot be tied to
          this transaction's verified commit; the caller keeps the
          recovery discipline instead of closing on the claim.
        """
        if intent is None or intent.get("candidate_id") != row["candidate_id"]:
            return ("DUPLICATE", None)
        rec = self.executor.get_record(record_id)
        if rec is None:
            return ("UNVERIFIABLE", None)
        live = self.executor.snapshot()
        gen = self.current_generation()
        own = None
        for n in range(1, gen + 2):
            d = self._verified_descriptor(n)
            if d is not None and d.get("candidate_id") == row["candidate_id"]:
                own = d
                break
        if own is not None:
            # design-review section 9 residual condition (design
            # section 14.4): the legacy tolerance does NOT
            # extend to a descriptor AHEAD of the pointer.
            # Such a descriptor is what would settle a
            # CURRENTLY UNSETTLED transaction, and the
            # field-set format judgment proves format, not
            # provenance -- it does not prove the descriptor
            # was issued in the legacy era. A legacy-format
            # descriptor ahead of the pointer is refused here;
            # below the pointer, the descriptor is one of the
            # known legacy descriptors, fixed in the published
            # history, and the tolerance of design section
            # 12.3/13.3 remains for its collection.
            if (own["generation"] > gen
                    and self._descriptor_format(own) == "legacy"):
                return ("UNVERIFIABLE", None)
            if own["catalog_sha256"] != live["sha256"]:
                # design-review F571-2 (design section 10.2; her section
                # 6.2): a published transaction is collected from
                # its own verified evidence; the live catalog
                # having moved on is not by itself a reason to
                # refuse collection, PROVIDED every intervening
                # step is explained by the fully verified
                # store-side publication chain. An unexplained
                # move stays unverifiable.
                if self._verify_publication_chain(
                        live["sha256"],
                        own["catalog_sha256"]) is None:
                    return ("UNVERIFIABLE", None)
            # Anchor F571-1 (design section 9.2): the descriptor
            # must bind THIS record, THIS body and THIS request --
            # a descriptor that names the candidate but a
            # different record, body or input is a misattributed
            # catalog and is never published on recovery.
            # Descriptors written before the evidence block
            # existed simply lack the fields; the candidate and
            # catalog binding above remains their verification.
            # design-review section 8 (design section 13.3): the
            # conditional collation is the LEGACY tolerance,
            # and it applies only to a descriptor carrying
            # none of the change-set block. For a
            # current-format descriptor the block's fields
            # are mandatory: a missing field is not a pass.
            if self._descriptor_format(own) == "current":
                if (own.get("record_id") != record_id
                        or own.get("body_sha256")
                        != rec["body"]["sha256_at_storage"]
                        or own.get("request_digest")
                        != row["canonical_sha256"]):
                    return ("UNVERIFIABLE", None)
            else:
                if (own.get("record_id") is not None
                        and own["record_id"] != record_id):
                    return ("UNVERIFIABLE", None)
                if (own.get("body_sha256") is not None
                        and own["body_sha256"]
                        != rec["body"]["sha256_at_storage"]):
                    return ("UNVERIFIABLE", None)
                if (own.get("request_digest") is not None
                        and own["request_digest"]
                        != row["canonical_sha256"]):
                    return ("UNVERIFIABLE", None)
            if gen == own["generation"] - 1:
                # Descriptor written, pointer not advanced: complete
                # the publication of the verified generation.
                # design-review F571-6 (design section 10.3; her E579-07):
                # the retained body of the descriptor's catalog is
                # verified BEFORE the pointer moves -- the same
                # pre-publication order _finalize_commit uses --
                # so a damaged retained body leaves the previous
                # pointer in place.
                own_body = self.executor.catalog_body_at(
                    own["catalog_sha256"])
                own_rec = None
                if own_body is not None:
                    own_rec = next(
                        (r for r in own_body["records"]
                         if r.get("record_id") == record_id), None)
                if (own_rec is None
                        or (own_rec.get("body") or {}).get(
                            "revision") != own.get("revision")):
                    return ("UNVERIFIABLE", None)
                # design-review section 6.3 (design section 11.2): the
                # recovery-from-existing-descriptor path makes the
                # SAME pre-publication body verification as the
                # normal finalize -- the descriptor's record body
                # verifies against its manifest entry and its
                # actual stored bytes BEFORE the pointer moves,
                # so a body corrupted after the descriptor was
                # written is not published by the recovery either.
                if (own.get("body_sha256") is not None
                        and not self.executor._stored_body_verifies(
                            record_id, own.get("revision"),
                            own["body_sha256"])):
                    return ("UNVERIFIABLE", None)
                # design-review section 7 (design section 12.3): the
                # SAME pre-publication verification covers the
                # DURABLE EVIDENCE the descriptor cites -- its
                # existence and its full transaction identity --
                # BEFORE the pointer moves. The 583 form verified
                # the retained body and the stored body here but
                # not the evidence, so a recovery whose durable
                # evidence had been removed from BOTH persisted
                # copies published first and failed the terminal
                # verification only afterwards (her E589-03).
                # When the persisted copies are gone but the
                # standing intent still holds the candidate
                # evidence, the evidence is collated in full and
                # legitimately RE-PERSISTED before publication
                # (her section 7.4 allows exactly this); when it
                # cannot be collated either way, nothing is
                # published. A descriptor citing no evidence is
                # a pre-evidence legacy descriptor and keeps the
                # existing tolerance (design section 12.3).
                # design-review section 8 (design section 13.3): for
                # a current-format descriptor the evidence
                # reference is MANDATORY here too -- a
                # descriptor from which ONLY the reference was
                # removed (the block otherwise intact) must
                # not be published on the strength of the
                # legacy tolerance (her E599-04).
                if (self._descriptor_format(own) == "current"
                        and own.get("evidence_sha256") is None):
                    return ("UNVERIFIABLE", None)
                if own.get("evidence_sha256") is not None:
                    ev = self._durable_evidence(
                        own["evidence_sha256"],
                        row["candidate_id"])
                    if ev is None:
                        cand = (intent.get("candidate_evidence")
                                if intent else None)
                        if (cand is not None
                                and self
                                ._recovery_evidence_collates(
                                    cand, own, row, intent)):
                            try:
                                self._persist_durable_evidence(
                                    cand)
                            except Exception:
                                return ("UNVERIFIABLE", None)
                            ev = cand
                    if (ev is None
                            or not self
                            ._recovery_evidence_collates(
                                ev, own, row, intent)):
                        return ("UNVERIFIABLE", None)
                # The rewrite is CAS-guarded like every pointer rewrite
                # (F571-4): if the pointer moved after `gen` was
                # read, the state is not what was verified and the
                # transaction stays in the recovery discipline.
                try:
                    self._advance_pointer(
                        own["generation"], own["descriptor_sha256"],
                        expected_current=own["generation"] - 1)
                except RuntimeError:
                    return ("UNVERIFIABLE", None)
            elif gen < own["generation"] - 1:
                return ("UNVERIFIABLE", None)
            # design-review F571-4/F571-6 (design sections 9.12/9.14):
            # the verified resolution also binds the publication
            # pointer (when this generation IS the current one)
            # and the retained catalog body of the descriptor's
            # hash, before the result is reported and the barrier
            # lifted by the caller.
            pointer = _read_json(self._pointer_path())
            if (pointer is not None
                    and pointer.get("generation")
                    == own["generation"]
                    and pointer.get("descriptor_sha256")
                    != own["descriptor_sha256"]):
                return ("UNVERIFIABLE", None)
            if self.executor.catalog_body_at(
                    own["catalog_sha256"]) is None:
                return ("UNVERIFIABLE", None)
            # 583 round (design section 11.5): a completion on
            # this path IS a publication, and it must leave the
            # same store-side evidence the finalize leaves. The
            # finalize writes the publication entry AFTER the
            # pointer CAS, so a stop between the descriptor
            # write and the entry write -- or a pointer CAS
            # failure in the first finalize (the T571-04 shape)
            # -- left the published catalog with NO entry: a
            # hole no later chain walk can verify across (the
            # walk binds a no-entry point to the known initial
            # state only). Writing the entry here is idempotent
            # (keyed by the catalog hash, derived from the
            # verified descriptor).
            self._write_publication_entry(own)
            result = {
                "request_id": row["request_id"],
                "candidate_id": row["candidate_id"],
                "outcome": "COMMITTED",
                "record_id": record_id,
                "revision": rec["body"]["revision"],
                "committed_catalog_hash": own["catalog_sha256"],
                "generation": own["generation"],
                "request_digest": own.get("request_digest"),
                "operation": own.get("operation"),
                "body_sha256": own.get("body_sha256"),
                "finished_at": _now()
            }
            if own.get("evidence_sha256") is not None:
                result["evidence_sha256"] = own["evidence_sha256"]
            return ("COMMITTED_RESULT", result)
        published = self._verified_descriptor(gen) if gen >= 1 else None
        if published is not None and published["catalog_sha256"] == live["sha256"]:
            return ("DUPLICATE", None)
        # No descriptor for this candidate, and the live catalog is
        # ahead of the published generation: the catalog write
        # landed unpublished. Attribute it to THIS transaction only
        # on manifest evidence -- the stored body must carry this
        # request's provenance (the _adopt_partial evidence). A
        # pre-existing record without that evidence is a duplicate,
        # not this transaction's commit.
        try:
            provenance = row["request"]["judgment"]["provenance"]
            own_body = self.executor.stored_provenance_matches(
                record_id, provenance)
        except Exception:
            return ("UNVERIFIABLE", None)
        if not own_body:
            return ("DUPLICATE", None)
        # design-review F571-1 (design section 9.11; her E577-01): the
        # landed catalog is attributed to THIS transaction only
        # against the candidate evidence fixed BEFORE the
        # landing, verified in full -- and the completion is
        # rebuilt FROM THE EVIDENCE, never from values read off
        # the current catalog. (The previous form took
        # catalog_sha256_after and records_after from the live
        # catalog as found, so a catalog tampered after the
        # landing was published as this transaction's verified
        # commit.) An intent WITHOUT the pre-fixed evidence --
        # written before the evidence binding existed -- is
        # segregated here: provenance alone no longer attributes
        # a landing, and no value is inferred from the current
        # request row or catalog to substitute for it.
        ev = intent.get("candidate_evidence")
        if (ev is None
                or not self._landed_evidence_matches(
                    intent, row, ev)
                or live["sha256"]
                != ev.get("candidate_catalog_sha256")):
            return ("UNVERIFIABLE", None)
        outcome = {
            "record_id": record_id,
            "revision": ev["resulting_revision"],
            "previous_revision": ev["previous_revision"],
            "catalog_sha256_after": ev["candidate_catalog_sha256"],
            "records_after": live["count"],
            "catalog_sha256_before": ev["execution_catalog_hash"],
            "sha256_at_storage": ev["body_sha256"],
        }
        return ("NEEDS_FINALIZE", outcome)

    def _verify_duplicate_resolution(self, row, record_id):
        """design-review section 8.3 (design section 10.3): the typed
        terminal verification for an ALREADY_INGESTED resolution
        -- distinct from the COMMITTED terminal verification.
        The ALREADY_INGESTED result must be PERSISTED (the
        result file and the row, re-read from disk, agree), and
        the duplicate attribution must hold: the record is
        present in the live catalog, and NO verified generation
        descriptor of THIS journal attributes it to this
        candidate (that case is a commit, resolved as
        COMMITTED_RESULT, not a duplicate).
        design-review section 8.3 (design section 11.3a): the collation
        is completed -- the result file and the result embedded
        in the row must agree as WHOLE results (not only in
        kind), and the record must be an ALREADY PUBLISHED
        record: present in the retained body of the current
        published generation (or, where the live catalog stands
        ahead of this journal's latest descriptor, in the
        retained body whose advance the publication chain
        verifies in full; at generation 0 on a store with no
        publications, the initial state IS the published state,
        so presence in the live catalog is that collation)."""
        rid = row["request_id"]
        res = _read_json(self._result_path(rid))
        row_disk = _read_json(self._row_path(rid))
        if (res is None
                or res.get("outcome") != "ALREADY_INGESTED"
                or res.get("request_id") != rid
                or res.get("candidate_id") != row["candidate_id"]
                or row_disk is None
                or row_disk.get("state") != "COMMITTED"
                or (row_disk.get("result") or {}).get("outcome")
                != "ALREADY_INGESTED"
                or row_disk.get("result") != res):
            return False
        # design-review section 7 (design section 13.2): the
        # acceptance-identity collation the COMMITTED side
        # has always had -- the stored row must still hash to
        # its acceptance digest. The 589 form collated the
        # result's fields against the row AS FOUND, so a row
        # whose locator and title were rewritten after
        # acceptance (its digest field left untouched) still
        # served its ALREADY_INGESTED (her E599-03).
        if not self._row_digest_ok(row_disk):
            return False
        # The record the result names must be the duplicate
        # record the ACCEPTED request identifies: the record
        # whose source locator is the request's target
        # locator. A result naming some other existing record
        # does not resolve this request.
        rec = self.executor.get_record(record_id)
        if rec is None:
            return False
        try:
            want_locator = (row_disk["request"]["target"]
                            ["locator"])
        except Exception:
            return False
        if (rec.get("source") or {}).get("locator") \
                != want_locator:
            return False
        gen = self.current_generation()
        for n in range(1, gen + 2):
            d = self._verified_descriptor(n)
            if (d is not None
                    and d.get("candidate_id")
                    == row["candidate_id"]):
                return False
        # Already-published collation.
        live = self.executor.snapshot()
        published_hash = None
        if gen >= 1:
            desc = self._verified_descriptor(gen)
            if desc is not None:
                published_hash = desc["catalog_sha256"]
        target_hash = None
        if (published_hash is not None
                and live["sha256"] == published_hash):
            target_hash = published_hash
        elif (published_hash is not None
                and self._verify_publication_chain(
                    live["sha256"], published_hash) is not None):
            target_hash = live["sha256"]
        elif gen == 0:
            pub_dir = self._publication_dir()
            if not (pub_dir.is_dir() and any(pub_dir.iterdir())):
                # No publication has ever been made on this
                # store: the live catalog is the initial state,
                # which is the published state by construction.
                target_hash = live["sha256"]
            elif self._verify_publication_chain_to_root(
                    live["sha256"]) is not None:
                target_hash = live["sha256"]
        if target_hash is None:
            return False
        body = self.executor.catalog_body_at(target_hash)
        if body is not None:
            records = body["records"]
        elif target_hash == live["sha256"]:
            records = live["records"]
        else:
            return False
        return any(r.get("record_id") == record_id
                   for r in records)

    def _verified_stored_result(self, row):
        """design-review section 8.1 (design section 11.3): THE typed
        terminal-verification dispatch. Whether a stored result
        may be reported as a verified terminal outcome is
        decided by the STORED REQUEST ROW's operation and the
        stored result's kind -- never by the result file's own
        optional fields. (The 579 form keyed the COMMITTED
        checks on the result carrying an integer `generation`,
        so a result file with that one field removed escaped
        verification entirely -- her E583-03.) The table:
        ingest_stored / revise_stored with a COMMITTED result
        -> the mandatory publication-settlement verification
        (_verify_terminal_outcome); an ALREADY_INGESTED result
        -> the duplicate-resolution verification
        (_verify_duplicate_resolution); a result_query row ->
        its stored result is served as a query result, gated on
        the row's acceptance digest; an unknown operation, a
        kind that does not match the operation, or a missing
        mandatory field -> UNVERIFIED (None). Results that make
        no publication claim (FAILED and the like) are served
        as stored, likewise gated on the row's digest. Returns
        the verified stored result dict, or None.
        Red-team round (design section 11.9): two holes in the
        first form are closed -- a query row never serves a
        settlement kind (the operation field itself is part of
        the row and its digest is recomputable, so the branch
        must not trust it to waive the settlement evidence),
        and on a row whose state is COMMITTED any kind other
        than the two settlement kinds is a mismatch, not a
        pass-through.
        design-review sections 6/7/14 (design section 13.2): THE
        common identity gate now stands BEFORE the per-kind
        dispatch, and the FAILED kind is verified, not passed
        through. The 589 form applied the strict identity
        collation to COMMITTED only: a FAILED result whose
        candidate_id and code were rewritten after settlement
        was served as stored and its barriers collected (her
        E599-02). The common gate, applied to every kind:
        the stored row, re-read from disk, still hashes to
        its acceptance digest; the result file names THIS
        row's request_id and candidate_id; and the result's
        kind agrees with the row's settled state (a COMMITTED
        result on a COMMITTED row, an ALREADY_INGESTED result
        on a COMMITTED row, a FAILED result on a FAILED row).
        FAILED additionally requires the result embedded in
        the row to equal the result file AS A WHOLE -- the
        same whole-equality the COMMITTED and duplicate sides
        have. FAILED requires no publication evidence: its
        settlement is the persisted row and result themselves
        (design section 12.6)."""
        rid = row["request_id"]
        res = _read_json(self._result_path(rid))
        if res is None:
            return None
        row_disk = _read_json(self._row_path(rid))
        if row_disk is None:
            return None
        # THE common gate (design section 13.2).
        if not self._row_digest_ok(row_disk):
            return None
        if (res.get("request_id") != rid
                or res.get("candidate_id")
                != row_disk["candidate_id"]):
            return None
        op = (row_disk.get("request") or {}).get("operation")
        outcome = res.get("outcome")
        state = row_disk.get("state")
        if op == "result_query":
            # A query row never settles a publication: a stored
            # result claiming a settlement kind on a query row
            # is a kind mismatch, not a query answer (red-team
            # round: an ingest row relabeled result_query, its
            # self-digest recomputed, was served its COMMITTED
            # result with the descriptor deleted -- the query
            # branch must never serve a settlement).
            if outcome in ("COMMITTED", "ALREADY_INGESTED"):
                return None
            return res
        if op not in ("ingest_stored", "revise_stored"):
            return None
        if outcome == "COMMITTED":
            if state != "COMMITTED":
                return None
            return self._verify_terminal_outcome(row_disk)
        if outcome == "ALREADY_INGESTED":
            if state != "COMMITTED":
                return None
            record_id = res.get("detail")
            if not isinstance(record_id, str):
                return None
            if self._verify_duplicate_resolution(row_disk,
                                                  record_id):
                return res
            return None
        if outcome == "FAILED":
            if state != "FAILED":
                return None
            if (row_disk.get("result") or {}) != res:
                return None
            return res
        # Any other kind on a SETTLED row is a kind mismatch:
        # the row claims a settlement, so a result naming any
        # other outcome -- a foreign kind string included --
        # does not pass. A result that makes no publication
        # claim on an UNSETTLED row is served as stored,
        # through the common gate above.
        if state in ("COMMITTED", "FAILED"):
            return None
        if outcome is None:
            return None
        return res


    def run(self, request_id, resumed=False):
        with self._lock():
            # design-review F571-5 (design section 10.2): the store's
            # canonical-window binding is checked before anything
            # else; a window of a different identity never
            # executes against this store.
            binding_refusal = self._check_store_binding()
            if binding_refusal is not None:
                binding_refusal["request_id"] = request_id
                return binding_refusal
            # F567-3 (design-review, design-review Part I.4): an unresolved intent
            # is itself a write barrier, independent of INHIBIT.
            # The previous form checked INHIBIT only, so a stop
            # after the intent was written but before INHIBIT was
            # issued left the intent unprotected, and the next
            # unrelated run overwrote and discarded it (her
            # E567-03). While an intent is unresolved, the ONLY
            # execution admitted is the officer-authorized resume
            # of that same intent: recover() stamps the
            # authorization into the intent, naming its candidate;
            # the stamp admits no other request and is not a
            # general lifting of the write barrier.
            intent_state = _read_json(self._intent_path())
            inhibit_state = _read_json(self._inhibit_path())
            if intent_state is not None:
                if intent_state.get("request_id") != request_id:
                    return {
                        "outcome": "BLOCKED",
                        "code": "RECOVERY_REQUIRED",
                        "request_id": request_id,
                        "detail": "an unresolved intent for another request bars any new execution"
                    }
                row = _read_json(self._row_path(request_id))
                if row is None:
                    return {"outcome": "NOT_FOUND", "request_id": request_id}
                if row["state"] == "COMMITTED":
                    # The transaction did finalize; only the
                    # intent cleanup was lost. Heal it here --
                    # design-review F571-4 (design section 9.12): ONLY on
                    # the unified terminal verification. A result
                    # file that merely exists and names the
                    # candidate is not enough (her E577-03: a
                    # result whose record_id / generation were
                    # altered was returned and the barrier lifted).
                    # design-review section 7.3 (design section 10.3): the
                    # heal first checks the standing intent IS
                    # this row's transaction -- an intent naming
                    # another candidate is never removed on this
                    # row's verification.
                    if (intent_state.get("candidate_id")
                            != row["candidate_id"]):
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "INTENT_IDENTITY_MISMATCH",
                            "request_id": request_id,
                            "detail": "the standing intent names a different candidate than the COMMITTED row; the intent is not removed and the barrier is not lifted"
                        }
                    # design-review section 7.2 (design section 11.3):
                    # the heal collates the standing intent in
                    # FULL, not only its candidate -- the digest
                    # the intent recorded at execution start must
                    # be the row's accepted digest (a missing
                    # digest does not pass: nothing is inferred),
                    # and a standing INHIBIT must name this same
                    # transaction. Only then is the intent removed
                    # on this row's verification.
                    if (intent_state.get("request_digest")
                            != row["canonical_sha256"]
                            or (inhibit_state is not None
                                and (inhibit_state.get(
                                        "candidate_id")
                                     != row["candidate_id"]
                                     or inhibit_state.get(
                                        "request_id")
                                     != request_id))):
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "INTENT_IDENTITY_MISMATCH",
                            "request_id": request_id,
                            "detail": "the standing intent's recorded request digest, or the standing INHIBIT's identity, does not match the COMMITTED row's accepted digest and transaction; the intent is not removed and the barrier is not lifted"
                        }
                    # design-review section 10 (design section 12.6):
                    # the heal goes through the TYPED dispatch,
                    # not the COMMITTED-only verification -- a
                    # transaction settled as ALREADY_INGESTED
                    # heals here too (her E589-06: the direct
                    # call left a verified duplicate resolution
                    # unrecoverable forever).
                    verified = self._verified_stored_result(row)
                    if verified is not None:
                        if self._intent_path().exists():
                            self._remove_file(self._intent_path())
                        self._clear_inhibit_for(row["candidate_id"],
                                                request_id)
                        out = dict(verified)
                        out["already"] = True
                        return out
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "TERMINAL_OUTCOME_UNVERIFIABLE",
                        "request_id": request_id,
                        "detail": "the row claims COMMITTED but the terminal outcome does not verify against the result, the generation descriptor, the publication pointer and the retained catalog body; the intent and INHIBIT are left in place"
                    }
                if row["state"] == "FAILED":
                    # design-review section 11.3 (design section 12.6):
                    # FAILED stands in the SAME stop-boundary
                    # table. The FAILED branch records the
                    # settlement BEFORE collecting its barriers,
                    # so a stop between the recording and the
                    # collection leaves the intent standing over
                    # a FAILED row. The collection completes
                    # here, on the same full identity collations
                    # as the COMMITTED heal and on the typed
                    # verification of the stored FAILED result
                    # (which requires no publication evidence --
                    # only that the stored result is this row's,
                    # gated on its acceptance digest). Without
                    # this heal the recorded settlement could
                    # never be collected: a plain re-run is
                    # barred by the standing intent, and a
                    # resumed execution never closes FAILED.
                    # (Found by the 589 round's pre-submission
                    # red-team gate, attack G6.)
                    if (intent_state.get("candidate_id")
                            != row["candidate_id"]
                            or intent_state.get("request_digest")
                            != row["canonical_sha256"]
                            or (inhibit_state is not None
                                and (inhibit_state.get(
                                        "candidate_id")
                                     != row["candidate_id"]
                                     or inhibit_state.get(
                                        "request_id")
                                     != request_id))):
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "INTENT_IDENTITY_MISMATCH",
                            "request_id": request_id,
                            "detail": "the standing intent's recorded request digest, or the standing INHIBIT's identity, does not match the FAILED row's accepted digest and transaction; the intent is not removed and the barrier is not lifted"
                        }
                    verified = self._verified_stored_result(row)
                    if verified is not None:
                        if self._intent_path().exists():
                            self._remove_file(self._intent_path())
                        self._clear_inhibit_for(row["candidate_id"],
                                                request_id)
                        out = dict(verified)
                        out["already"] = True
                        return out
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "TERMINAL_OUTCOME_UNVERIFIABLE",
                        "request_id": request_id,
                        "detail": "the row claims FAILED but the stored result does not verify as this row's settlement; the intent and INHIBIT are left in place"
                    }
                stamp = intent_state.get("resume_authorized")
                if not resumed or not stamp:
                    return {
                        "outcome": "BLOCKED",
                        "code": "RECOVERY_REQUIRED",
                        "request_id": request_id,
                        "detail": "this request has an unresolved intent; execution resumes only through officer recovery"
                    }
                # F571-2/F571-3: the stamp must bind THIS intent,
                # THIS candidate, THIS request and the request
                # digest fixed at acceptance. Anything less is not
                # the officer's decision for this transaction.
                if (intent_state.get("candidate_id") != row["candidate_id"]
                        or stamp.get("candidate_id") != row["candidate_id"]
                        or stamp.get("request_id") != request_id
                        or stamp.get("request_digest")
                        != row["canonical_sha256"]):
                    return {
                        "outcome": "BLOCKED",
                        "code": "INTENT_IDENTITY_MISMATCH",
                        "request_id": request_id,
                        "detail": "the unresolved intent or its officer stamp does not name this request, its candidate and its accepted digest"
                    }
                if not self._row_digest_ok(row):
                    # F567-3(4): the saved request no longer
                    # matches its acceptance digest; never execute
                    # altered content. The intent and INHIBIT stay
                    # in place for an officer decision.
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "REQUEST_DIGEST_MISMATCH",
                        "request_id": request_id,
                        "detail": "the saved request's content does not match its canonical digest; refusing to execute it"
                    }
                # Anchor F571-3 (the requirements anchor (design-review), design
                # section 9.4): the comparison set is the WHOLE
                # identity of the transaction, not only the stamp.
                # (a) The intent's own digest, recorded when the
                # intent was prepared, must still name the saved
                # request. (b) The barrier's identity: an INHIBIT
                # standing for a different candidate or request is
                # a disagreement, not this transaction's barrier.
                # (c) The officer's decision must exist as a
                # durable, per-decision record and must match the
                # stamp that cites it. Any disagreement is
                # rejected WITHOUT execution; the intent and
                # INHIBIT stay exactly as they are.
                if intent_state.get("request_digest") is None:
                    # design-review F571-3 (design section 9.15): a
                    # missing digest no longer passes the
                    # collation. An intent written before the
                    # digest binding existed is segregated until
                    # recovery evidence is established by a
                    # separate procedure; the missing value is
                    # never inferred from the current request row.
                    return {
                        "outcome": "BLOCKED",
                        "code": "INTENT_EVIDENCE_MISSING",
                        "request_id": request_id,
                        "detail": "the unresolved intent lacks the request digest fixed at execution start; refusing to resume it on inferred values"
                    }
                if (intent_state["request_digest"]
                        != row["canonical_sha256"]):
                    return {
                        "outcome": "BLOCKED",
                        "code": "INTENT_IDENTITY_MISMATCH",
                        "request_id": request_id,
                        "detail": "the intent's recorded request digest does not match the saved request's canonical digest"
                    }
                if (inhibit_state is not None
                        and (inhibit_state.get("candidate_id")
                             != row["candidate_id"]
                             or inhibit_state.get("request_id")
                             != request_id)):
                    return {
                        "outcome": "BLOCKED",
                        "code": "INTENT_IDENTITY_MISMATCH",
                        "request_id": request_id,
                        "detail": "the standing INHIBIT names a different candidate or request than this transaction"
                    }
                dec = _read_json(self._decision_path(
                    stamp.get("decision_id") or ""))
                # design-review F571-3 (design section 9.15): the stamp
                # cites the decision record's IDENTITY (its
                # digest), not only a few of its fields. The
                # record binds the request digest, the base
                # generation and the catalog hash at decision
                # time; altering ANY field of the record -- the
                # basis included (her E577-05) -- breaks the
                # digest and is refused here.
                dec_ok = dec is not None
                if dec_ok:
                    try:
                        dec_body = {
                            k: v for k, v in dec.items()
                            if k != "decision_digest"}
                        dec_ok = (
                            _sha(_canonical(dec_body))
                            == dec.get("decision_digest")
                            and stamp.get("decision_digest")
                            == dec.get("decision_digest"))
                    except Exception:
                        dec_ok = False
                if (not dec_ok
                        or dec.get("candidate_id")
                        != row["candidate_id"]
                        or dec.get("request_id") != request_id
                        or dec.get("action") != "resume"
                        or dec.get("officer") != stamp.get("officer")
                        or dec.get("request_digest")
                        != row["canonical_sha256"]
                        or dec.get("base_generation")
                        != intent_state.get("base_generation")
                        or dec.get("catalog_sha256_at_decision")
                        != stamp.get("snapshot_sha256")
                        # design-review F571-3 (design section 10.3; her
                        # E579-05): the fields the stamp
                        # DUPLICATES from the decision record --
                        # basis and decided_at -- are collated
                        # against the record itself. Altering the
                        # stamp's copy alone (the record left
                        # untouched, its digest still valid) is a
                        # disagreement and is refused here.
                        or dec.get("basis") != stamp.get("basis")
                        or dec.get("decided_at")
                        != stamp.get("decided_at")):
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "DECISION_RECORD_MISMATCH",
                        "request_id": request_id,
                        "detail": "the durable officer decision record cited by the stamp is missing, altered, or does not match it; refusing to execute"
                    }
                # design-review section 5 (design section 15.1): the
                # store barrier's ownership judgment is
                # mandatory on the RESUME path too, BEFORE any
                # side effect on the store. The 603 form ran
                # _foreign_barrier only on the fresh path
                # (intent_state is None), so a resume admitted
                # by a valid officer stamp executed and
                # published while a barrier naming a DIFFERENT
                # candidate stood on the store (her E604-01);
                # CORRESPONDENCE_603R section 2's statement
                # that the resume path passes the same entrance
                # as execution start did not match the actual
                # control flow, and is corrected in design
                # section 15.0. The judgment itself is the
                # shared _barrier_identity_ok, reached through
                # _foreign_barrier with this row's candidate --
                # unchanged. A foreign barrier refuses the
                # execution here, before the snapshot collation
                # and before the stamp is consumed, and
                # EVERYTHING is preserved: the intent, the
                # INHIBIT, the officer stamp and the barrier
                # itself. The settled-row heals above are NOT
                # gated by this check -- reading an already
                # settled result is not barred (design-review
                # section 5.4).
                foreign = self._foreign_barrier(
                    request_id, row["candidate_id"])
                if foreign is not None:
                    return {
                        "outcome": "BLOCKED",
                        "code": "STORE_WIDE_BARRIER",
                        "request_id": request_id,
                        "detail": "a store barrier naming a different transaction stands (candidate "
                                  f"{foreign.get('candidate_id')}); a resumed execution is refused before any side effect on the store, and the barrier, the intent, the INHIBIT and the officer stamp are preserved"
                    }
                # design-review sections 4.1/5 (design section 17.1):
                # the base-generation evidence verification of
                # section 16.3 is mandatory on the RESUME path
                # too -- what is verified at execution start is
                # verified the same way at resume. The 605 form
                # scoped the gate to fresh executions (design
                # section 16.3 fixed the fresh start only, and
                # said nothing about the resume path), so a
                # resumed execution proceeded on a base
                # generation whose descriptor the read path
                # refuses as UNAVAILABLE, as long as the
                # intent's own preconditions collated (her
                # E606-01: the generation-2 descriptor's
                # catalog hash rewritten to generation 1's,
                # the publication entry and the candidate
                # evidence left genuine; the current-state
                # query answered UNAVAILABLE, and the officer
                # resume then COMMITTED generation 3 on that
                # base). The gate sits with this path's other
                # pre-execution refusals -- after the decision
                # record verification and the section 15.1
                # barrier judgment, BEFORE the snapshot
                # collation and before the stamp is consumed:
                # a refusal preserves the intent, the INHIBIT,
                # the officer stamp and the barrier exactly as
                # section 15.1 does, and carries the fresh
                # gate's outcome and code (RECOVERY_REQUIRED /
                # BASE_GENERATION_EVIDENCE_MISMATCH), the
                # transaction already standing in the recovery
                # discipline. The generation verified is the
                # base this resume adopts -- the standing
                # intent's base_generation, while the pointer
                # still names it. The base+1 position (this
                # transaction's own commit already landed and
                # the pointer advanced onto it) is NOT gated
                # here: that generation is this transaction's
                # own landing, not a preceding generation, and
                # its verification is the ALREADY_INGESTED
                # resolution's, which collates the base
                # descriptor against the pre-fixed candidate
                # evidence in _finalize_commit. Any other
                # pointer position is refused by the snapshot
                # collation below. The settled-row heals above
                # are NOT gated -- reading an already settled
                # result is not an execution (section 15.1's
                # distinction). Generation 0 has no base
                # generation and is not gated, as on the fresh
                # path.
                _resume_op = (row.get("request") or {}).get(
                    "operation")
                _resume_base = intent_state.get(
                    "base_generation")
                if (_resume_op in ("ingest_stored",
                                   "revise_stored")
                        and isinstance(_resume_base, int)
                        and _resume_base >= 1
                        and self.current_generation()
                        == _resume_base):
                    _resume_desc = self._verified_descriptor(
                        _resume_base)
                    if _resume_desc is None or not (
                            self._descriptor_evidence_binding_ok(
                                _resume_base, _resume_desc)):
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code":
                                "BASE_GENERATION_EVIDENCE_MISMATCH",
                            "request_id": request_id,
                            "detail": "the base generation this resume would adopt does not pass the publication-evidence verification the read path and the fresh-execution start apply; the resumed execution is refused before the snapshot collation and before the stamp is consumed, and the intent, the INHIBIT, the officer stamp and the barrier are preserved"
                        }
                # F571 (design-review section 7.2): snapshot identity
                # across the recover()->run() handoff. The officer
                # decided against a specific catalog snapshot and
                # a specific base generation; if either has moved,
                # the decision's premise is gone. The stamp is
                # voided (a fresh officer decision is required)
                # and nothing executes; the intent and INHIBIT
                # stay in place. The one legitimate moved state
                # is base+1 where the verified descriptor for that
                # generation is THIS candidate's own commit and
                # its catalog hash is the live one (publication
                # completed, result recording was the stop point).
                snap = self.executor.snapshot()
                base_gen = intent_state.get("base_generation")
                gen_now = self.current_generation()
                gen_ok = gen_now == base_gen
                if (not gen_ok and base_gen is not None
                        and gen_now == base_gen + 1):
                    desc = self._verified_descriptor(gen_now)
                    gen_ok = (
                        desc is not None
                        and desc.get("candidate_id")
                        == row["candidate_id"]
                        and desc.get("catalog_sha256") == snap["sha256"])
                if (stamp.get("snapshot_sha256") != snap["sha256"]
                        or stamp.get("base_generation") != base_gen
                        or not gen_ok):
                    intent_state.pop("resume_authorized", None)
                    intent_state["phase"] = "COMMIT_UNKNOWN"
                    intent_state["reason"] = (
                        "SNAPSHOT_MOVED_SINCE_DECISION")
                    _atomic_write_json(self._intent_path(),
                                       intent_state)
                    self._write_store_barrier(
                        row, "SNAPSHOT_MOVED_SINCE_DECISION")
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "SNAPSHOT_MOVED_SINCE_DECISION",
                        "request_id": request_id,
                        "detail": "the catalog or the published generation moved after the officer's decision; the authorization is void and a fresh decision is required"
                    }
                # design-review F571-5 (design sections 9.6 SUPERSEDED /
                # 9.13): the anchor round's resume REBIND stood
                # here -- the intent's bound snapshot was
                # rewritten to the stamp's snapshot (the state the
                # officer decided against). design-review section 11.2
                # does NOT accept that: an officer's decision
                # selects a recovery procedure for a verified
                # state; it never converts an unverified change
                # into a legitimate one. The originally bound
                # snapshot therefore STANDS. Whether the live
                # state is admissible for this resume is decided
                # by the classification in the execution branch
                # below (BOUND / OWN_LANDED / EXPLAINED /
                # UNEXPLAINED), against the ORIGINAL binding.
                # (snapshot_rebound is still honoured in
                # _finalize_commit's collation for legacy intents
                # written before this round; it is no longer
                # produced.)
            else:
                if resumed:
                    # F571-3 (design-review section 6.4): a resume is
                    # defined only against a stamped unresolved
                    # intent for this request. With no intent there
                    # is nothing to resume -- the flag must never
                    # turn into a plain execution.
                    return {
                        "outcome": "REJECTED",
                        "code": "RESUME_PRECONDITION_MISSING",
                        "request_id": request_id,
                        "detail": "resumed execution requires an officer-stamped unresolved intent for this request; none exists"
                    }
                if inhibit_state is not None:
                    # Anchor F571-4 (design section 9.5): the
                    # second removal boundary. A stop after the
                    # intent was removed but before INHIBIT was
                    # cleared leaves a standing INHIBIT for a
                    # transaction that DID reach its terminal
                    # outcome. If the INHIBIT names THIS request
                    # and that request's terminal outcome verifies
                    # from disk (row COMMITTED, result present,
                    # candidate matching), the removal was merely
                    # interrupted: complete it and return the
                    # stored result. Any other standing INHIBIT
                    # keeps barring execution.
                    named = _read_json(self._row_path(
                        inhibit_state.get("request_id") or ""))
                    if (inhibit_state.get("request_id") == request_id
                            and named is not None
                            and named.get("state")
                            in ("COMMITTED", "FAILED")
                            and named.get("candidate_id")
                            == inhibit_state.get("candidate_id")):
                        # design-review F571-4 (design section 9.12):
                        # this removal-boundary heal uses the
                        # SAME unified terminal verification as
                        # every other path -- a result naming
                        # only the candidate no longer lifts the
                        # barrier (her E577-03).
                        # design-review section 10 (design section
                        # 12.6): through the TYPED dispatch, as
                        # on every collection path -- an
                        # ALREADY_INGESTED settlement heals at
                        # this boundary too (her E589-06).
                        verified = self._verified_stored_result(
                            named)
                        if verified is not None:
                            self._clear_inhibit_for(
                                named["candidate_id"],
                                named["request_id"])
                            out = dict(verified)
                            out["already"] = True
                            return out
                    return {
                        "outcome": "BLOCKED",
                        "code": "RECOVERY_REQUIRED",
                        "request_id": request_id,
                        "detail": "an unresolved intent requires recovery before any new execution"
                    }
                row = _read_json(self._row_path(request_id))
                if row is None:
                    return {"outcome": "NOT_FOUND", "request_id": request_id}
                # design-review section 5 (design section 13.1): THE
                # settled-row gate is unified -- a row settled
                # FAILED is identified here exactly as a row
                # settled COMMITTED is, and goes to the typed
                # terminal verification BEFORE any new
                # execution. The 589 form routed only
                # COMMITTED rows here, so a FAILED settlement
                # that stopped after its intent was removed
                # (the store barrier still standing) fell
                # through to a fresh execution and was
                # re-executed once its input reappeared (her
                # E599-01). A settled FAILED is never implicitly
                # re-executed; a retry is a separate request or
                # a formal retry discipline.
                if row["state"] in ("COMMITTED", "FAILED"):
                    res = _read_json(self._result_path(request_id))
                    if res is None and row["state"] == "COMMITTED":
                        return {"outcome": "UNKNOWN", "request_id": request_id}
                    # design-review section 8.1 (design section 11.3):
                    # a bare re-execution serves the stored
                    # result only through the TYPED terminal-
                    # verification dispatch, keyed on this row's
                    # stored operation -- never on the result
                    # file's own optional fields. (The 579 form
                    # keyed the check on the result carrying an
                    # integer `generation`, so a result with that
                    # one field removed was served unverified --
                    # her E583-03. The same result file is served
                    # by the heal paths above, and a tampered one
                    # must not be returned here either -- her
                    # E577-03.)
                    verified = self._verified_stored_result(row)
                    if verified is None:
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "TERMINAL_OUTCOME_UNVERIFIABLE",
                            "request_id": request_id,
                            "detail": "the stored result does not verify under the terminal verification its operation requires (the publication evidence, the duplicate resolution, or the accepted request digest)"
                        }
                    # design-review section 8.4 (design section 11.4):
                    # the one barrier-collection rule -- a
                    # verified settlement collects the store
                    # barrier naming this transaction, even when
                    # the barrier is the ONLY one left (a stop
                    # just before its removal -- her E583-05).
                    self._clear_store_barrier(row["candidate_id"],
                        row["request_id"])
                    out = dict(verified)
                    out["already"] = True
                    return out
            # F567-3(4), applied to every execution, not only
            # resumes: the request about to execute must still
            # match the canonical digest recorded at acceptance
            # (design-review I.2 identity). A fresh run whose saved row was
            # altered is refused outright; the resume path above
            # reports the same condition as RECOVERY_REQUIRED
            # because a transaction is already in flight there.
            if intent_state is None and not self._row_digest_ok(row):
                return {
                    "outcome": "REJECTED",
                    "code": "REQUEST_DIGEST_MISMATCH",
                    "request_id": request_id,
                    "detail": "the saved request's content does not match its canonical digest; refusing to execute it"
                }
            if intent_state is None:
                # design-review F571-5 (design section 10.2): while
                # another journal's transaction is unresolved,
                # the STORE-side barrier bars a fresh execution
                # from this journal too -- the unresolved
                # transaction is protected at store level, not
                # only inside its own journal.
                foreign = self._foreign_barrier(
                    request_id, row["candidate_id"])
                if foreign is not None:
                    return {
                        "outcome": "BLOCKED",
                        "code": "STORE_WIDE_BARRIER",
                        "request_id": request_id,
                        "detail": "another window journal has an unresolved transaction on this store (candidate "
                                  f"{foreign.get('candidate_id')}); fresh executions are barred until it resolves"
                    }
            req = row["request"]
            op = req["operation"]
            if op == "result_query":
                target_id = req["target"]["target_request_id"]
                trow = _read_json(self._row_path(target_id))
                if trow is None:
                    result = {"outcome": "NOT_FOUND", "target_request_id": target_id}
                else:
                    tres = _read_json(self._result_path(target_id))
                    if tres is not None:
                        # design-review section 8.1 (design section
                        # 11.3): a read path does not serve an
                        # unverified result as a verified commit.
                        # A COMMITTED target's stored result is
                        # served only through the same typed
                        # terminal-verification dispatch as every
                        # other path (keyed on the target row's
                        # operation, not on the result file's own
                        # fields); one that cannot verify is
                        # reported UNVERIFIED, not FOUND_RESULT.
                        # design-review section 6 (design section
                        # 13.2): a settled FAILED target is
                        # verified exactly as a COMMITTED one,
                        # and the VERIFIED result is what is
                        # served -- the 589 form served a
                        # FAILED target's stored result file
                        # unverified (her E599-02).
                        # design-review section 7 (design section
                        # 14.3): the verification trigger is
                        # the SAME as result()'s -- it fires
                        # when the target ROW is settled OR the
                        # target RESULT itself claims a
                        # settlement kind (COMMITTED /
                        # ALREADY_INGESTED / FAILED). The 599
                        # form keyed the trigger on the row's
                        # state alone, so a row whose state was
                        # rewritten to an unsettled value let
                        # its settlement-claiming result be
                        # served unverified, where result()
                        # refused the same pair UNVERIFIED (her
                        # E603-04). When verification is
                        # required and fails, the query reports
                        # UNVERIFIED and the stored result is
                        # not served; when it passes, the
                        # VERIFIED result is served.
                        tsettled = trow.get("state") in (
                            "COMMITTED", "FAILED")
                        tclaims = tres.get("outcome") in (
                            "COMMITTED", "ALREADY_INGESTED",
                            "FAILED")
                        tverified = None
                        if tsettled or tclaims:
                            tverified = \
                                self._verified_stored_result(trow)
                        if ((tsettled or tclaims)
                                and tverified is None):
                            result = {
                                "outcome": "UNVERIFIED",
                                "target_request_id": target_id,
                                "detail": "the target's stored result does not pass the terminal verification its operation requires"
                            }
                        else:
                            result = {
                                "outcome": "FOUND_RESULT",
                                "target_request_id": target_id,
                                "target_result": (tverified
                                                  if tverified
                                                  is not None
                                                  else tres)
                            }
                    else:
                        result = {
                            "outcome": "UNKNOWN",
                            "target_request_id": target_id,
                            "target_state": trow["state"]
                        }
                result["request_id"] = request_id
                result["candidate_id"] = row["candidate_id"]
                result["finished_at"] = _now()
                _atomic_write_json(self._result_path(request_id), result)
                row["state"] = "COMMITTED"
                row["result"] = result
                _atomic_write_json(self._row_path(request_id), row)
                return result
            if intent_state is not None:
                # Officer-authorized resume: the SAME intent stays
                # in place for the whole resumed execution. It is
                # cleared only at a verified resolution (commit,
                # verified ALREADY_INGESTED) -- never at handoff.
                # F571-2: the stamp is single-use. It is consumed
                # HERE, as the resumed execution starts, so if
                # this execution stops anywhere the transaction
                # falls back to RECOVERY_REQUIRED with NO live
                # authorization: a further resume needs a fresh
                # officer decision, and the approval can never be
                # replayed beyond the execution it was issued for.
                intent = intent_state
                intent.pop("resume_authorized", None)
                intent["phase"] = "RESUMED"
                intent["resumed_at"] = _now()
                _atomic_write_json(self._intent_path(), intent)
                # design-review F571-5 (design section 9.13; her section
                # 11.2 table): before the resumed execution runs,
                # the live catalog is classified against the
                # snapshot this transaction ORIGINALLY bound. The
                # officer's decision selected a recovery procedure
                # for a verified state; it never made an
                # unverified change admissible, so the
                # unconditional rebind of the anchor round is
                # REMOVED. An unexplained live state is refused
                # here -- the stamp is already consumed, so a
                # further resume needs a fresh officer decision
                # made against the state as it then stands.
                try:
                    snap_cls = self.executor.snapshot()
                    cls, cls_ev = self._classify_resume_state(
                        intent, row, snap_cls)
                except Exception:
                    cls, cls_ev = "UNEXPLAINED", None
                if cls == "UNEXPLAINED":
                    self._write_store_barrier(
                        row, "CATALOG_PUBLICATION_MISMATCH")
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "CATALOG_PUBLICATION_MISMATCH",
                        "request_id": request_id,
                        "detail": "the live catalog moved from the snapshot this transaction bound, and the change is explained neither by this transaction's own verified candidate evidence nor by the publication chain; refusing to execute against an unverified state"
                    }
                if cls == "UNBOUND":
                    # design-review section 9.6 note (design section
                    # 10.2): the UNBOUND classification is
                    # WITHDRAWN as an execution path. A legacy
                    # intent without the bound execution snapshot
                    # is segregated as missing evidence; it is
                    # never executed on the missing binding alone,
                    # and no compatibility path re-admits it here.
                    self._write_store_barrier(
                        row, "INTENT_EVIDENCE_MISSING")
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "INTENT_EVIDENCE_MISSING",
                        "request_id": request_id,
                        "detail": "the unresolved intent does not bind the execution snapshot; a transaction whose prior state cannot be established is not executed on a compatibility path"
                    }
                if cls == "EXPLAINED":
                    intent["resume_state_verified"] = {
                        "catalog_sha256": snap_cls["sha256"],
                        "via_publication_chain_steps": cls_ev,
                        "verified_at": _now(),
                    }
                    _atomic_write_json(self._intent_path(), intent)
                # BOUND / OWN_LANDED proceed: for
                # OWN_LANDED the executor raises ALREADY_INGESTED
                # and the verified resolution below finalizes the
                # landing against the pre-fixed evidence.
            else:
                # design-review section 9 (design section 13.4): a
                # fresh execution does not start when the
                # publication pointer is LOST -- absent, with
                # publication evidence remaining. That state is
                # not the never-published initial state, and
                # treating it as generation 0 let a new
                # registration re-commit the existing generation
                # number over its descriptor (her E599-05).
                # The transaction enters the recovery
                # discipline with the evidence preserved; no
                # pointer-repair is attempted.
                pub_state, _pub_gen = self._publication_state()
                if pub_state == "POINTER_LOST":
                    intent = {
                        "candidate_id": row["candidate_id"],
                        "request_id": request_id,
                        "phase": "COMMIT_UNKNOWN",
                        "base_generation":
                            self.current_generation(),
                        "request_digest": row["canonical_sha256"],
                        "execution_catalog_hash": None,
                        "reason": (
                            "PUBLICATION_POINTER_LOST: the "
                            "publication pointer is absent but "
                            "publication evidence remains"),
                        "prepared_at": _now()
                    }
                    _atomic_write_json(self._intent_path(), intent)
                    _atomic_write_json(self._inhibit_path(), {
                        "candidate_id": row["candidate_id"],
                        "request_id": request_id,
                        "reason": intent["reason"],
                        "since": _now()
                    })
                    row["state"] = "RECOVERY_REQUIRED"
                    _atomic_write_json(self._row_path(request_id),
                                       row)
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "PUBLICATION_POINTER_LOST",
                        "request_id": request_id,
                        "detail": "the publication pointer is absent but publication evidence remains; the state is not the never-published initial state and execution does not start"
                    }
                # design-review sections 5/15 (design section 14.1): a
                # fresh execution does not start on a pointer
                # that REGRESSED below the publication history
                # -- the pointer exists and binds its (older)
                # descriptor, but it no longer names the
                # legitimate latest published state. The 599
                # form read that state as PUBLISHED at the older
                # generation; the new registration then landed
                # in the live catalog and failed only at
                # finalize, over the existing descriptor (her
                # E603-02). The rollback is detected HERE,
                # before execution starts; the transaction
                # enters the recovery discipline with the
                # evidence preserved, and no pointer repair is
                # attempted.
                if pub_state == "POINTER_REGRESSED":
                    intent = {
                        "candidate_id": row["candidate_id"],
                        "request_id": request_id,
                        "phase": "COMMIT_UNKNOWN",
                        "base_generation":
                            self.current_generation(),
                        "request_digest": row["canonical_sha256"],
                        "execution_catalog_hash": None,
                        "reason": (
                            "PUBLICATION_POINTER_REGRESSED: the "
                            "publication pointer names a "
                            "generation below the publication "
                            "history the evidence attests"),
                        "prepared_at": _now()
                    }
                    _atomic_write_json(self._intent_path(), intent)
                    _atomic_write_json(self._inhibit_path(), {
                        "candidate_id": row["candidate_id"],
                        "request_id": request_id,
                        "reason": intent["reason"],
                        "since": _now()
                    })
                    row["state"] = "RECOVERY_REQUIRED"
                    _atomic_write_json(self._row_path(request_id),
                                       row)
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "PUBLICATION_POINTER_REGRESSED",
                        "request_id": request_id,
                        "detail": "the publication pointer names a generation below the publication history the evidence attests (or the history cannot be determined); the state is not a normal published state and execution does not start"
                    }
                # design-review F571-6 (design section 9.14): a fresh
                # execution does not start on a publication
                # pointer that fails to bind its descriptor --
                # the state it would build on is not a verified
                # published state. The transaction enters the
                # recovery discipline with the evidence preserved.
                if not self._pointer_binding_ok():
                    intent = {
                        "candidate_id": row["candidate_id"],
                        "request_id": request_id,
                        "phase": "COMMIT_UNKNOWN",
                        "base_generation": self.current_generation(),
                        "request_digest": row["canonical_sha256"],
                        "execution_catalog_hash": None,
                        "reason": (
                            "PUBLICATION_POINTER_MISMATCH: the "
                            "publication pointer does not bind "
                            "its generation descriptor"),
                        "prepared_at": _now()
                    }
                    _atomic_write_json(self._intent_path(), intent)
                    _atomic_write_json(self._inhibit_path(), {
                        "candidate_id": row["candidate_id"],
                        "request_id": request_id,
                        "reason": intent["reason"],
                        "since": _now()
                    })
                    row["state"] = "RECOVERY_REQUIRED"
                    _atomic_write_json(self._row_path(request_id),
                                       row)
                    return {
                        "outcome": "RECOVERY_REQUIRED",
                        "code": "CATALOG_PUBLICATION_MISMATCH",
                        "request_id": request_id,
                        "detail": "the publication pointer does not bind its generation descriptor; refusing to start execution"
                    }
                # design-review section 8.3 (design section 16.3): the
                # evidence verification is SHARED between the
                # read path and the fresh-execution start. The
                # base generation this execution would adopt --
                # the pointer's generation -- must itself pass
                # the same verification the pinned read applies
                # (_descriptor_evidence_binding_ok): a preceding
                # generation the read path refuses as
                # UNAVAILABLE must not silently become the
                # foundation of a new publication (her
                # E605-03). Only the base generation is
                # verified -- not every generation, every time;
                # an anomaly in an older generation does not
                # cascade into this gate. Generation 0 has no
                # base generation and is not gated here.
                _base_gen0 = self.current_generation()
                if _base_gen0 >= 1:
                    _desc_base = self._verified_descriptor(
                        _base_gen0)
                    if _desc_base is None or not (
                            self._descriptor_evidence_binding_ok(
                                _base_gen0, _desc_base)):
                        intent = {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "phase": "COMMIT_UNKNOWN",
                            "base_generation": _base_gen0,
                            "request_digest":
                                row["canonical_sha256"],
                            "execution_catalog_hash": None,
                            "reason": (
                                "BASE_GENERATION_EVIDENCE_MISMATCH: "
                                "the base generation's descriptor "
                                "does not bind to the independent "
                                "publication evidence fixed at its "
                                "publication moment"),
                            "prepared_at": _now()
                        }
                        _atomic_write_json(self._intent_path(),
                                           intent)
                        _atomic_write_json(self._inhibit_path(), {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "reason": intent["reason"],
                            "since": _now()
                        })
                        row["state"] = "RECOVERY_REQUIRED"
                        _atomic_write_json(
                            self._row_path(request_id), row)
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code":
                                "BASE_GENERATION_EVIDENCE_MISMATCH",
                            "request_id": request_id,
                            "detail": "the base generation the execution would adopt does not pass the publication-evidence verification the read path applies; refusing to start execution"
                        }
                # Anchor F571-5 (design section 9.6): the intent
                # binds the execution snapshot to the VERIFIED
                # preceding published generation -- not merely
                # its number. For generation >= 1 the bound hash
                # is the verified descriptor's catalog hash, and
                # the live catalog must still BE that body: a
                # live catalog that differs from the published
                # generation it claims to follow is an unexplained
                # change (an unpublished write or tampering), and
                # execution does not start. The transaction enters
                # the recovery discipline with the evidence
                # preserved (design-review Part I.4 stop table). For
                # generation 0 there is no published predecessor;
                # the live catalog at start is the bound state.
                base_gen = self.current_generation()
                # The binding needs only the live hash; take it
                # from the raw bytes. Parsing the catalog here
                # would let an unreadable catalog escape as an
                # exception before the executor can report it
                # under its own taxonomy (CATALOG_UNREADABLE).
                snap0 = {"sha256": _sha(
                    self.executor._catalog_bytes())}
                if base_gen >= 1:
                    desc0 = self._verified_descriptor(base_gen)
                    bound_hash = (desc0["catalog_sha256"]
                                  if desc0 is not None else None)
                    explanation = None
                    if bound_hash is not None:
                        if snap0["sha256"] == bound_hash:
                            execution_hash = bound_hash
                            explanation = (
                                "live catalog is this journal's "
                                "latest published generation")
                        else:
                            steps = self._verify_publication_chain(
                                snap0["sha256"], bound_hash)
                            if steps is not None:
                                execution_hash = snap0["sha256"]
                                explanation = (
                                    f"live catalog explained by "
                                    f"{steps} verified store-side "
                                    f"publication(s) after "
                                    f"generation {base_gen}")
                    if bound_hash is None or explanation is None:
                        intent = {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "phase": "COMMIT_UNKNOWN",
                            "base_generation": base_gen,
                            "request_digest": row["canonical_sha256"],
                            "execution_catalog_hash": bound_hash,
                            "reason": (
                                "CATALOG_PUBLICATION_MISMATCH: live "
                                "catalog does not match the verified "
                                "published generation"),
                            "prepared_at": _now()
                        }
                        _atomic_write_json(self._intent_path(), intent)
                        _atomic_write_json(self._inhibit_path(), {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "reason": intent["reason"],
                            "since": _now()
                        })
                        row["state"] = "RECOVERY_REQUIRED"
                        _atomic_write_json(self._row_path(request_id),
                                           row)
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "CATALOG_PUBLICATION_MISMATCH",
                            "request_id": request_id,
                            "detail": "the live catalog does not match the verified preceding published generation; refusing to start execution"
                        }
                elif self._publication_dir().is_dir() and any(
                        self._publication_dir().iterdir()):
                    # design-review F571-5 (design section 10.2; her
                    # E579-04): this journal has no published
                    # generation of its own, but the STORE has
                    # publications. The live state is adopted as
                    # the starting state ONLY when the store-side
                    # publication chain explains it in full, back
                    # to the chain's root. A live state the chain
                    # cannot explain -- a hand edit outside the
                    # window included -- is never adopted as this
                    # transaction's before-state.
                    steps = self._verify_publication_chain_to_root(
                        snap0["sha256"])
                    if steps is None:
                        intent = {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "phase": "COMMIT_UNKNOWN",
                            "base_generation": base_gen,
                            "request_digest":
                                row["canonical_sha256"],
                            "execution_catalog_hash": None,
                            "reason": (
                                "CATALOG_PUBLICATION_MISMATCH: "
                                "live catalog is not explained by "
                                "the store-side publication chain"),
                            "prepared_at": _now()
                        }
                        _atomic_write_json(self._intent_path(),
                                           intent)
                        _atomic_write_json(self._inhibit_path(), {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "reason": intent["reason"],
                            "since": _now()
                        })
                        row["state"] = "RECOVERY_REQUIRED"
                        _atomic_write_json(
                            self._row_path(request_id), row)
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "CATALOG_PUBLICATION_MISMATCH",
                            "request_id": request_id,
                            "detail": "the live catalog is not explained by the verified store-side publication chain back to its root; refusing to adopt it as the starting state"
                        }
                    execution_hash = snap0["sha256"]
                    explanation = (
                        f"adopted the store's published state "
                        f"after {steps} verified store-side "
                        f"publication(s) back to the chain root")
                else:
                    # design-review section 6 (design section 12.2):
                    # even the FIRST transaction on a store with
                    # no publication chain yet is bound to the
                    # FIXED initial state. The 583 form adopted
                    # the live catalog hash unconditionally here,
                    # so a catalog changed after the binding was
                    # fixed (her E589-02 altered only
                    # snapshot_at) was silently adopted as a new
                    # initial state. When a binding already
                    # exists, the live hash must equal the
                    # initial state recorded in it; an unexplained
                    # change is refused under the same discipline
                    # as the chain branch above. (A binding
                    # created by THIS call recorded the current
                    # hash as its initial state, so the collation
                    # is trivially satisfied on a first binding.)
                    binding_now = _read_json(self._binding_path())
                    initial_now = (
                        binding_now.get("initial_catalog_sha256")
                        if binding_now is not None else None)
                    if initial_now != snap0["sha256"]:
                        intent = {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "phase": "COMMIT_UNKNOWN",
                            "base_generation": base_gen,
                            "request_digest":
                                row["canonical_sha256"],
                            "execution_catalog_hash": initial_now,
                            "reason": (
                                "CATALOG_PUBLICATION_MISMATCH: "
                                "live catalog does not match the "
                                "initial state fixed in the store "
                                "binding"),
                            "prepared_at": _now()
                        }
                        _atomic_write_json(self._intent_path(),
                                           intent)
                        _atomic_write_json(self._inhibit_path(), {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "reason": intent["reason"],
                            "since": _now()
                        })
                        row["state"] = "RECOVERY_REQUIRED"
                        _atomic_write_json(
                            self._row_path(request_id), row)
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "CATALOG_PUBLICATION_MISMATCH",
                            "request_id": request_id,
                            "detail": "the live catalog does not match the initial state fixed when this store was bound; refusing to adopt the changed state as a new initial state"
                        }
                    execution_hash = snap0["sha256"]
                    explanation = (
                        "no published generation in this journal "
                        "yet; the live catalog is the initial "
                        "state fixed in the store binding")
                intent = {
                    "candidate_id": row["candidate_id"],
                    "request_id": request_id,
                    "phase": "PREPARED",
                    "base_generation": base_gen,
                    "request_digest": row["canonical_sha256"],
                    "execution_catalog_hash": execution_hash,
                    "snapshot_explanation": explanation,
                    "prepared_at": _now()
                }
                _atomic_write_json(self._intent_path(), intent)
            # design-review section 4.3 (design section 11.1): the store
            # barrier is written as execution STARTS -- here,
            # with the intent standing (fresh PREPARED, or the
            # classified resume) and the executor about to run --
            # not only when a failure later transitions the
            # transaction into the recovery discipline. A stop
            # that bypasses every exception handler (a
            # BaseException inside the executor or the finalize,
            # an OS-level process kill) therefore leaves the
            # intent AND the store barrier standing, and the
            # unsettled candidate cannot be reached by another
            # path. (At this point any standing barrier is this
            # transaction's own: a foreign one barred the fresh
            # execution above, and a resume executes only its own
            # intent.)
            self._write_store_barrier(row, "EXECUTION_IN_PROGRESS")
            # design-review F571-1 (design section 9.11): the transaction
            # context is bound for the executor call, so the
            # executor can fix the verified candidate's evidence
            # into the intent (through the sink) BEFORE the
            # catalog landing. The context is unbound as soon as
            # the call ends, whichever way it ends.
            self._bind_executor_context(row, intent)
            try:
                try:
                    outcome = (
                        self.executor.execute_ingest(req)
                        if op == "ingest_stored"
                        else self.executor.execute_revise(req)
                    )
                finally:
                    self._unbind_executor_context()
                    # The evidence sink persisted the candidate
                    # evidence into the intent ON DISK during the
                    # call; mirror it into this run's in-memory
                    # intent, so the error handlers below -- which
                    # rewrite the intent from memory -- do not
                    # erase the pre-fixed evidence.
                    disk_intent = _read_json(self._intent_path())
                    if (disk_intent is not None
                            and disk_intent.get("candidate_id")
                            == row["candidate_id"]
                            and disk_intent.get(
                                "candidate_evidence") is not None):
                        intent["candidate_evidence"] = \
                            disk_intent["candidate_evidence"]
            except ExecutorError as e:
                if e.code == "ALREADY_INGESTED":
                    # F567-3(5): ALREADY_INGESTED closes the
                    # transaction only after verification of what
                    # the existing record is. If it is THIS
                    # transaction's own commit (an earlier attempt
                    # wrote the catalog and stopped before or during
                    # publication), the verified resolution is
                    # COMMITTED -- completing publication first when
                    # the pointer had not advanced. If it is another
                    # transaction's record, the classic duplicate
                    # resolution applies. If it cannot be verified
                    # either way, the recovery discipline is kept.
                    status, payload = self._resolve_already_ingested(
                        row, e.detail, intent)
                    if status == "UNVERIFIABLE":
                        intent["phase"] = "COMMIT_UNKNOWN"
                        intent["reason"] = (
                            "ALREADY_INGESTED_UNVERIFIABLE: "
                            + str(e.detail))
                        _atomic_write_json(self._intent_path(), intent)
                        _atomic_write_json(self._inhibit_path(), {
                            "candidate_id": row["candidate_id"],
                            "request_id": request_id,
                            "reason": intent["reason"],
                            "since": _now()
                        })
                        self._write_store_barrier(
                            row, intent["reason"])
                        row["state"] = "RECOVERY_REQUIRED"
                        _atomic_write_json(self._row_path(request_id), row)
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "ALREADY_INGESTED_UNVERIFIABLE",
                            "detail": e.detail,
                            "request_id": request_id
                        }
                    if status == "NEEDS_FINALIZE":
                        try:
                            result = self._finalize_commit(
                                row, payload,
                                base_generation=intent.get(
                                    "base_generation"))
                        except Exception as fe:
                            intent["phase"] = "COMMIT_UNKNOWN"
                            intent["reason"] = (
                                "FINALIZE_FAILED: " + repr(fe))
                            _atomic_write_json(self._intent_path(),
                                               intent)
                            _atomic_write_json(self._inhibit_path(), {
                                "candidate_id": row["candidate_id"],
                                "request_id": request_id,
                                "reason": intent["reason"],
                                "since": _now()
                            })
                            self._write_store_barrier(
                                row, intent["reason"])
                            row["state"] = "RECOVERY_REQUIRED"
                            _atomic_write_json(
                                self._row_path(request_id), row)
                            return {
                                "outcome": "RECOVERY_REQUIRED",
                                "code": "FINALIZE_FAILED",
                                "detail": repr(fe),
                                "request_id": request_id
                            }
                        return result
                    if status == "COMMITTED_RESULT":
                        result = payload
                        _atomic_write_json(
                            self._result_path(request_id), result)
                        row["state"] = "COMMITTED"
                        row["result"] = result
                        _atomic_write_json(
                            self._row_path(request_id), row)
                        # design-review section 8.3 (design section
                        # 10.3): this branch passes the SAME
                        # terminal verification before any
                        # barrier is lifted -- the payload was
                        # verified inside the resolution, and the
                        # state just persisted (result file and
                        # row, re-read from disk) must verify as
                        # a terminal outcome too. On failure the
                        # intent and INHIBIT stay in place.
                        # design-review section 10 (design section
                        # 12.6): through the TYPED dispatch, as
                        # on every collection path.
                        if self._verified_stored_result(row) \
                                is None:
                            self._write_store_barrier(
                                row, "TERMINAL_OUTCOME_"
                                "UNVERIFIABLE")
                            return {
                                "outcome": "RECOVERY_REQUIRED",
                                "code": "TERMINAL_OUTCOME_"
                                        "UNVERIFIABLE",
                                "request_id": request_id,
                                "detail": "the resolved commit does not pass terminal verification on the persisted result and row; the intent and INHIBIT are left in place"
                            }
                        if self._intent_path().exists():
                            self._remove_file(self._intent_path())
                        self._clear_inhibit_for(row["candidate_id"],
                                                request_id)
                        return result
                    # DUPLICATE: the record is in the catalog from
                    # another transaction; a verified resolution in
                    # fresh runs and resumes alike.
                    # design-review section 8.3 (design section 10.3): the
                    # ALREADY_INGESTED terminal condition is a
                    # DIFFERENT type from COMMITTED, with its own
                    # verification -- the result is persisted
                    # FIRST, then the duplicate attribution (the
                    # record is present in the live catalog and
                    # is NOT this candidate's own verified commit)
                    # and the persistence of the result itself
                    # (re-read from disk) are verified, and only
                    # then are the barriers lifted.
                    result = {
                        "outcome": "ALREADY_INGESTED",
                        "request_id": request_id,
                        "candidate_id": row["candidate_id"],
                        "detail": e.detail,
                        "finished_at": _now()
                    }
                    _atomic_write_json(
                        self._result_path(request_id), result)
                    row["state"] = "COMMITTED"
                    row["result"] = result
                    _atomic_write_json(
                        self._row_path(request_id), row)
                    if not self._verify_duplicate_resolution(
                            row, e.detail):
                        self._write_store_barrier(
                            row, "DUPLICATE_UNVERIFIABLE")
                        return {
                            "outcome": "RECOVERY_REQUIRED",
                            "code": "DUPLICATE_UNVERIFIABLE",
                            "request_id": request_id,
                            "detail": "the duplicate attribution or the persistence of the ALREADY_INGESTED result could not be verified; the intent and INHIBIT are left in place"
                        }
                    if self._intent_path().exists():
                        self._remove_file(self._intent_path())
                    self._clear_inhibit_for(row["candidate_id"],
                                            request_id)
                    return result
                # F561-3 (design-review) as settled by design-review R564-3
                # (method A): FAILED vs RECOVERY_REQUIRED is
                # selected by the transaction's reached stage and
                # persisted state, not by the failure code alone.
                # A failure is closed FAILED only when it is a
                # known pre-ingest code AND this execution is a
                # fresh run AND the executor did not detect it
                # while adopted/persisted state existed
                # (force_recovery). A resumed execution NEVER
                # closes FAILED automatically, whatever the
                # PRE_INGEST code and whatever the operation:
                # resumed and force_recovery failures fall through
                # to the recovery discipline below (unresolved
                # intent and INHIBIT are kept).
                state_guarded = getattr(e, "force_recovery", False) or resumed
                if e.code in PRE_INGEST_CODES and not state_guarded:
                    # A FAILED closure is a settlement (a
                    # pre-ingest failure with no persisted side
                    # effects). design-review section 11.3 (design
                    # section 12.6): FAILED stands in the SAME
                    # stop-boundary table as the other terminal
                    # kinds -- the settlement is RECORDED FIRST
                    # (result file and row), and only then are
                    # the intent and the store barrier collected.
                    # The 583 form removed the barriers before
                    # persisting the settlement, so a stop in
                    # between left no barrier and no recorded
                    # outcome. No publication evidence is
                    # required of a FAILED transaction; only the
                    # order changes.
                    result = {
                        "outcome": "FAILED",
                        "code": e.code,
                        "detail": e.detail,
                        "request_id": request_id,
                        "candidate_id": row["candidate_id"],
                        "finished_at": _now()
                    }
                    _atomic_write_json(self._result_path(request_id), result)
                    row["state"] = "FAILED"
                    row["result"] = result
                    _atomic_write_json(self._row_path(request_id), row)
                    if self._intent_path().exists():
                        self._remove_file(self._intent_path())
                    self._clear_store_barrier(row["candidate_id"],
                        row["request_id"])
                    return result
                intent["phase"] = "COMMIT_UNKNOWN"
                intent["reason"] = e.code + ": " + e.detail
                _atomic_write_json(self._intent_path(), intent)
                _atomic_write_json(self._inhibit_path(), {
                    "candidate_id": row["candidate_id"],
                    "request_id": request_id,
                    "reason": intent["reason"],
                    "since": _now()
                })
                self._write_store_barrier(row, intent["reason"])
                row["state"] = "RECOVERY_REQUIRED"
                _atomic_write_json(self._row_path(request_id), row)
                return {
                    "outcome": "RECOVERY_REQUIRED",
                    "code": e.code,
                    "detail": e.detail,
                    "request_id": request_id
                }
            except Exception as e:
                intent["phase"] = "COMMIT_UNKNOWN"
                intent["reason"] = "UNEXPECTED: " + repr(e)
                _atomic_write_json(self._intent_path(), intent)
                _atomic_write_json(self._inhibit_path(), {
                    "candidate_id": row["candidate_id"],
                    "request_id": request_id,
                    "reason": intent["reason"],
                    "since": _now()
                })
                self._write_store_barrier(row, intent["reason"])
                row["state"] = "RECOVERY_REQUIRED"
                _atomic_write_json(self._row_path(request_id), row)
                return {
                    "outcome": "RECOVERY_REQUIRED",
                    "code": "UNEXPECTED",
                    "detail": repr(e),
                    "request_id": request_id
                }
            # F567-3(3): the finalize step itself is inside the
            # recovery discipline. Previously this call sat outside
            # the exception handling, so an OSError while writing
            # the descriptor / pointer / result propagated to the
            # caller and left the intent unprotected (her E567-04).
            try:
                return self._finalize_commit(
                    row, outcome,
                    base_generation=intent.get("base_generation"))
            except Exception as fe:
                # If the commit in fact completed and only the
                # intent cleanup was lost, report the commit and
                # heal the intent -- design-review F571-4 (design section
                # 9.12): on the SAME unified terminal
                # verification, not on the mere presence of a
                # result file and a COMMITTED row.
                # design-review section 10 (design section 12.6):
                # through the TYPED dispatch, as on every
                # collection path.
                verified = self._verified_stored_result(row)
                if verified is not None:
                    if self._intent_path().exists():
                        self._remove_file(self._intent_path())
                    self._clear_inhibit_for(row["candidate_id"],
                                            request_id)
                    return verified
                intent["phase"] = "COMMIT_UNKNOWN"
                intent["reason"] = "FINALIZE_FAILED: " + repr(fe)
                _atomic_write_json(self._intent_path(), intent)
                _atomic_write_json(self._inhibit_path(), {
                    "candidate_id": row["candidate_id"],
                    "request_id": request_id,
                    "reason": intent["reason"],
                    "since": _now()
                })
                self._write_store_barrier(row, intent["reason"])
                row["state"] = "RECOVERY_REQUIRED"
                _atomic_write_json(self._row_path(request_id), row)
                return {
                    "outcome": "RECOVERY_REQUIRED",
                    "code": "FINALIZE_FAILED",
                    "detail": repr(fe),
                    "request_id": request_id
                }

    def recover(self, decision):
        if not isinstance(decision, dict):
            return {"outcome": "REJECTED", "code": "BAD_DECISION"}
        for key in ("candidate_id", "action", "officer", "basis"):
            if decision.get(key) in (None, ""):
                return {"outcome": "REJECTED", "code": "BAD_DECISION", "detail": key}
        if decision["action"] not in ("resume", "report_only"):
            return {"outcome": "REJECTED", "code": "BAD_DECISION", "detail": "action"}
        
        with self._lock():
            # design-review section 5 (design section 12.1): the ORDER
            # is fixed -- the existence of a recovery target is
            # established BEFORE the binding is even consulted,
            # and a recovery with no target changes NO state at
            # all. The 583 form checked (and, through the
            # officer repair, MUTATED) the binding first, so a
            # report_only recovery naming a nonexistent
            # candidate re-established a foreign home's journal
            # binding and admitted its independent execution
            # (her E589-01). The officer binding repair itself
            # is abolished: a binding refusal is returned as it
            # stands, in recovery as in execution.
            intent = _read_json(self._intent_path())
            if intent is None:
                return {"outcome": "NOT_FOUND", "code": "NO_UNRESOLVED_INTENT"}
            # design-review F571-5 (design section 10.2): recovery is an
            # execution against the store too; a window of a
            # different identity is refused here as in run().
            binding_refusal = self._check_store_binding()
            if binding_refusal is not None:
                return binding_refusal
            if intent["candidate_id"] != decision["candidate_id"]:
                return {"outcome": "REJECTED", "code": "CANDIDATE_MISMATCH"}
            rid = intent["request_id"]
            row = _read_json(self._row_path(rid))
            if row is None:
                return {"outcome": "NOT_FOUND", "code": "ROW_MISSING"}

            # F567-3(4): never resume a saved request whose content
            # no longer matches the canonical digest recorded at
            # acceptance. The decision is refused and the barrier
            # (intent + INHIBIT) stays exactly as it was.
            if not self._row_digest_ok(row):
                return {
                    "outcome": "REJECTED",
                    "code": "REQUEST_DIGEST_MISMATCH",
                    "detail": "the saved request's content does not match its canonical digest; refusing to resume altered content"
                }

            # design-review F571-3 (design section 9.15): the decision
            # record binds WHAT was decided about -- the request
            # and its accepted digest, the base generation, and
            # the catalog hash at decision time -- and carries a
            # digest of itself (decision_digest) that the stamp
            # cites. Altering any field of the record afterwards,
            # the basis included, breaks the digest and the
            # resumed run refuses (her E577-05).
            snap = self.executor.snapshot()
            record = {
                "decision_id": "dec_" + uuid.uuid4().hex[:26],
                "candidate_id": decision["candidate_id"],
                "request_id": rid,
                "action": decision["action"],
                "officer": decision["officer"],
                "basis": decision["basis"],
                "request_digest": row["canonical_sha256"],
                "base_generation": intent.get("base_generation"),
                "catalog_sha256_at_decision": snap["sha256"],
                "decided_at": _now()
            }
            record["decision_digest"] = _sha(_canonical(record))

            # Anchor F571-3 (design section 9.4): the decision is
            # persisted as durable evidence in its own append-only
            # file BEFORE it takes any effect, so the resumed run
            # can verify the stamp against the decision that
            # actually authorized it. The legacy single-file
            # record (recovery_decisions.json) is still written at
            # the resume handoff below as the latest-decision
            # view; it is never the verification source.
            self._decisions_dir().mkdir(parents=True, exist_ok=True)
            _atomic_write_json(
                self._decision_path(record["decision_id"]), record)

            if decision["action"] == "report_only":
                _atomic_write_json(self.home / "recovery_report.json", record)
                return {"outcome": "REPORTED", **record}

            # F567-3(2): the handoff no longer clears INHIBIT or
            # the intent, and no longer rewrites the row to
            # ACCEPTED. The officer's decision is stamped INTO the
            # intent, bound to this candidate and request; the
            # resumed run below is the only execution the barrier
            # admits, and it clears intent + INHIBIT only at a
            # verified resolution. A stop anywhere between here
            # and the resolution leaves the transaction unresolved
            # and protected, and the stamp cannot be reused by any
            # other request -- the officer's approval is not a
            # general lifting of the write barrier.
            # F571-1/F571-2: the stamp additionally binds the
            # request identity (request_id + the digest fixed at
            # acceptance), the catalog snapshot and the base
            # generation the officer decided against, and the
            # decision record id; the resumed run verifies all of
            # them and consumes the stamp as it starts. And the
            # handoff itself is gapless: this recover() call holds
            # the commit lock (re-entrant) and run() executes
            # under the SAME hold, so no other process can start
            # a write between the decision and the execution.
            # INHIBIT is not lifted here or anywhere in the
            # handoff; it stands for the whole validity period of
            # the approval and is cleared only at the verified
            # resolution inside the resumed execution.
            # F574-1 clarification (design-review section 10.2): two
            # different removals must not be conflated. The STAMP
            # is removed neither here nor at the resolution: it
            # is consumed inside run() at the START of the resumed
            # execution, where the intent is rewritten to phase
            # RESUMED with resume_authorized popped, BEFORE the
            # executor is invoked. What is cleared only at a
            # verified resolution is the intent FILE and INHIBIT.
            # So if the resumed execution stops anywhere, the
            # intent left on disk carries no stamp, and a further
            # resume always needs a fresh officer decision made
            # through this recover() again.
            intent["resume_authorized"] = {
                "candidate_id": decision["candidate_id"],
                "request_id": rid,
                "request_digest": row["canonical_sha256"],
                "snapshot_sha256": snap["sha256"],
                "base_generation": intent.get("base_generation"),
                "decision_id": record["decision_id"],
                "decision_digest": record["decision_digest"],
                "officer": decision["officer"],
                "basis": decision["basis"],
                "decided_at": record["decided_at"]
            }
            intent["phase"] = "RESUME_AUTHORIZED"
            _atomic_write_json(self._intent_path(), intent)
            _atomic_write_json(self.home / "recovery_decisions.json", record)

            return self.run(rid, resumed=True)

    def status(self, request_id):
        row = _read_json(self._row_path(request_id))
        if row is None:
            return {"outcome": "NOT_FOUND", "request_id": request_id}
        return {
            "outcome": "FOUND",
            "request_id": request_id,
            "candidate_id": row["candidate_id"],
            "state": row["state"],
            "canonical_sha256": row["canonical_sha256"],
            "enqueue_catalog_hash": row["enqueue_catalog_hash"],
            "received_at": row["received_at"]
        }

    def result(self, request_id):
        res = _read_json(self._result_path(request_id))
        if res is None:
            return {"outcome": "NOT_FOUND", "request_id": request_id}
        # design-review section 8.1 (design section 11.3): a read path
        # does not serve an unverified result as a verified
        # commit. A COMMITTED or ALREADY_INGESTED result is
        # returned only when the TYPED terminal verification for
        # the owning row's operation passes -- the dispatch is
        # keyed on the stored request, never on the result
        # file's own optional fields (the 579 form keyed on the
        # result carrying an integer `generation`, so a result
        # with that field removed was served unverified -- her
        # E583-03). Otherwise the read reports UNVERIFIED (the
        # read itself changes nothing).
        row = _read_json(self._row_path(request_id))
        # Red-team round (design section 11.9): the gate is the
        # ROW's settled state, not the result file's claimed
        # kind -- a result file rewritten to a non-settlement
        # kind on a COMMITTED row escaped the check entirely
        # when the gate keyed on the claimed outcome.
        # design-review section 6 (design section 13.2): the gate
        # covers a FAILED settlement exactly as a COMMITTED
        # one -- a settled row (either kind) or a settlement
        # kind claimed by the result file both require the
        # typed verification. The 589 form let a FAILED row's
        # altered result file pass here unverified (her
        # E599-02).
        if (row is not None
                and (row.get("state") in ("COMMITTED", "FAILED")
                     or res.get("outcome") in ("COMMITTED",
                                               "ALREADY_INGESTED",
                                               "FAILED"))):
            if self._verified_stored_result(row) is None:
                return {"outcome": "UNVERIFIED",
                        "request_id": request_id,
                        "detail": "the stored result does not pass the terminal verification its operation requires"}
        elif (row is None
                and res.get("outcome") in ("COMMITTED",
                                           "ALREADY_INGESTED",
                                           "FAILED")):
            return {"outcome": "UNVERIFIED",
                    "request_id": request_id,
                    "detail": "the stored result does not pass the terminal verification its operation requires"}
        out = dict(res)
        out["outcome"] = res.get("outcome", "UNKNOWN")
        return out

    def resume_report(self, request_id):
        row = _read_json(self._row_path(request_id))
        if row is None:
            return {"outcome": "NOT_FOUND", "request_id": request_id}
        res = _read_json(self._result_path(request_id))
        if res is not None:
            # design-review section 8.1 (design section 11.3): COMPLETE
            # is claimed only for a result that passes the same
            # typed terminal verification as every other path,
            # keyed on the stored request's operation -- a result
            # whose `generation` field was removed no longer
            # escapes the claim's condition (her E583-03).
            # Red-team round (design section 11.9): as in
            # result(), the gate is the row's settled state, not
            # the result file's claimed kind.
            if (row.get("state") in ("COMMITTED", "FAILED")
                    or res.get("outcome") in ("COMMITTED",
                                               "ALREADY_INGESTED",
                                               "FAILED")):
                if self._verified_stored_result(row) is None:
                    return {"outcome": "UNVERIFIED",
                            "request_id": request_id,
                            "detail": "the stored result does not pass the terminal verification its operation requires"}
            return {"outcome": "COMPLETE", "request_id": request_id, "result": res}
        return {"outcome": "PENDING", "request_id": request_id, "state": row["state"]}

    def _descriptor_publication_binding_ok(self, generation,
                                           desc):
        # design-review section 6 (design section 15.2): a CURRENT-
        # format generation descriptor is trusted for a
        # pinned read only when the independent persistent
        # evidence this window already holds attests that
        # THIS descriptor is the one fixed at that
        # generation's publication moment, naming THAT
        # publication's catalog entity. The descriptor's
        # self-hash proves only its own internal consistency:
        # rewriting an old generation's catalog_sha256 to a
        # newer generation's hash and recomputing the self-
        # hash passes every self-contained check (her
        # E604-02), but the publication entry and the
        # persisted candidate evidence were fixed at the
        # publication moment and still name the ORIGINAL
        # catalog entity. Two bindings are required:
        # (a) the store-side publication entry keyed by the
        # descriptor's own catalog_sha256 agrees with the
        # descriptor on the publication's identity --
        # generation, before/after catalog hashes, record,
        # revision, body hash, request, request digest,
        # operation and evidence hash;
        # (b) the persisted candidate evidence the
        # descriptor names exists, self-verifies (via
        # _durable_evidence), and agrees with the descriptor
        # on the candidate's identity -- candidate catalog
        # hash, record, resulting revision, body hash,
        # request digest, operation, request and candidate --
        # and its base is the previous generation
        # (base_generation == generation - 1; at generation 1
        # the base is generation 0 and names no descriptor).
        # The base DESCRIPTOR hash is deliberately NOT
        # re-collated against the on-disk previous descriptor
        # at read time: chain continuity is enforced at
        # publication time (the finalize collation), and
        # re-collating here would let tampering with ONE old
        # descriptor cascade into refusing every later
        # generation whose own publication evidence is
        # complete and genuine (design section 15.2).
        try:
            entry = _read_json(self._publication_dir()
                               / f"{desc.get('catalog_sha256')}"
                                 ".json")
        except Exception:
            return False
        if not isinstance(entry, dict):
            return False
        if (entry.get("generation") != generation
                or entry.get("catalog_sha256_after")
                != desc.get("catalog_sha256")
                or entry.get("catalog_sha256_before")
                != desc.get("catalog_sha256_before")
                or entry.get("record_id")
                != desc.get("record_id")
                or entry.get("revision")
                != desc.get("revision")
                or entry.get("body_sha256")
                != desc.get("body_sha256")
                or entry.get("request_id")
                != desc.get("request_id")
                or entry.get("request_digest")
                != desc.get("request_digest")
                or entry.get("operation")
                != desc.get("operation")
                or entry.get("evidence_sha256")
                != desc.get("evidence_sha256")):
            return False
        ev = self._durable_evidence(desc.get("evidence_sha256"),
                                    desc.get("candidate_id"))
        if ev is None:
            return False
        if (ev.get("candidate_catalog_sha256")
                != desc.get("catalog_sha256")
                or ev.get("record_id") != desc.get("record_id")
                or ev.get("resulting_revision")
                != desc.get("revision")
                or ev.get("body_sha256")
                != desc.get("body_sha256")
                or ev.get("request_digest")
                != desc.get("request_digest")
                or ev.get("operation") != desc.get("operation")
                or ev.get("request_id")
                != desc.get("request_id")
                or ev.get("candidate_id")
                != desc.get("candidate_id")):
            return False
        if ev.get("base_generation") != generation - 1:
            return False
        if generation == 1:
            return ev.get("base_descriptor_sha256") is None
        return isinstance(ev.get("base_descriptor_sha256"), str)

    def _generation_current_format_evidence(self, generation):
        # design-review section 7.3 (design section 16.2): the
        # POSITIVE evidence that a generation was published
        # in the CURRENT format. Any ONE of these suffices:
        # (a) a publication entry naming this generation --
        # publication entries are written only by a
        # current-format publication; (b) a persisted
        # candidate evidence body, self-verified, whose base
        # is the previous generation -- candidate evidence is
        # persisted only by a current-format publication;
        # (c) a settled COMMITTED result of a publication-
        # bearing operation naming this generation. Evidence
        # that cannot be read or does not self-verify proves
        # nothing on either side and is not counted.
        log_dir = self._publication_dir()
        if log_dir.is_dir():
            for path in sorted(log_dir.glob("*.json")):
                try:
                    entry = _read_json(path)
                except Exception:
                    continue
                if (isinstance(entry, dict)
                        and entry.get("generation")
                        == generation):
                    return True
        for ev_dir in (self.executor.store_root
                       / "publication_evidence",
                       self._evidence_dir()):
            if not ev_dir.is_dir():
                continue
            for path in sorted(ev_dir.glob("*.json")):
                try:
                    ev = _read_json(path)
                except Exception:
                    continue
                if not isinstance(ev, dict):
                    continue
                body = {k: v for k, v in ev.items()
                        if k != "evidence_sha256"}
                if _sha(_canonical(body)) != ev.get(
                        "evidence_sha256"):
                    continue
                if ev.get("base_generation") == generation - 1:
                    return True
        res_dir = self._results_dir()
        if res_dir.is_dir():
            for path in sorted(res_dir.glob("*.json")):
                try:
                    res = _read_json(path)
                except Exception:
                    continue
                if (isinstance(res, dict)
                        and res.get("outcome") == "COMMITTED"
                        and res.get("operation") in
                        ("ingest_stored", "revise_stored")
                        and res.get("generation") == generation):
                    return True
        return False

    def _legacy_introduction_record(self):
        # design-review section 7.3 (design section 16.2): the
        # introduction-time record pinning the KNOWN legacy
        # generations of this journal: the set of
        # (generation, descriptor_sha256) pairs fixed when
        # the legacy generations were taken into this
        # window's custody. The record lives in this
        # journal's home as legacy_generations.json
        # ({"entries": [{"generation": n,
        # "descriptor_sha256": "..."}]}). It is placed by
        # the introduction act itself; no execution path of
        # the window creates it. A record that cannot be
        # read confirms nothing -- every legacy descriptor
        # is then of unknown provenance (the safe side).
        try:
            data = _read_json(self.home
                              / "legacy_generations.json")
        except Exception:
            return set()
        pairs = set()
        if isinstance(data, dict):
            entries = data.get("entries")
            if isinstance(entries, list):
                for entry in entries:
                    if (isinstance(entry, dict)
                            and isinstance(
                                entry.get("generation"), int)
                            and isinstance(
                                entry.get("descriptor_sha256"),
                                str)):
                        pairs.add((entry["generation"],
                                   entry["descriptor_sha256"]))
        return pairs

    def _legacy_descriptor_attested(self, generation, desc):
        # design-review section 7.3 (design section 16.2) REPLACES
        # the design-review section 9 form: the legacy allowance
        # rests on POSITIVE provenance, fixed as a table.
        # A generation with current-format publication
        # evidence is verified in the current format, never
        # under the legacy allowance -- the absence of a
        # contradiction in a (possibly lost) publication log
        # is not proof of legacy issuance, and evidence that
        # was lost does not downgrade the generation. A
        # legacy descriptor is admitted ONLY when the
        # introduction-time record pins this exact
        # (generation, descriptor hash) pair. Otherwise the
        # provenance is unknown and the read stops on the
        # safe side (UNAVAILABLE). The previous bases -- the
        # pointer binding and the next generation's evidence
        # naming this descriptor as its base -- showed only
        # the ABSENCE of a contradiction, not positive legacy
        # provenance, and are withdrawn as bases; the
        # publication-log non-contradiction precondition of
        # the 604 round is subsumed by the first row of the
        # table (where current-format evidence exists, the
        # legacy allowance does not apply at all). The
        # recovery path's legacy tolerance (design sections
        # 12.3 and 14.4) is a different path and is unchanged.
        if self._generation_current_format_evidence(generation):
            return False
        return (generation, desc.get("descriptor_sha256")) in \
            self._legacy_introduction_record()

    def _descriptor_evidence_binding_ok(self, generation,
                                        desc):
        # design-review section 8.3 (design section 16.3): THE one
        # evidence verification for a published generation,
        # shared by the pinned read (_pinned_record) and the
        # fresh-execution start gate in run(). design-review
        # sections 4.1/5 (design section 17.1) extends the
        # sharing to the RESUME path's start gate in run():
        # the same verifier, applied to the base generation
        # the resume adopts -- no resume-specific verifier
        # is introduced. A current-
        # format descriptor must bind to the publication
        # entry and the persisted candidate evidence fixed at
        # its publication moment; a legacy-format descriptor
        # must carry the positive provenance of design
        # section 16.2. The verification covers the ONE
        # generation it is asked about -- no other
        # generation's state is consulted, so an anomaly in
        # an old generation cannot cascade into refusing a
        # later genuine generation (design section 15.2).
        if self._descriptor_format(desc) == "legacy":
            return self._legacy_descriptor_attested(
                generation, desc)
        return self._descriptor_publication_binding_ok(
            generation, desc)

    def _pinned_record(self, generation, record_id):
        # Anchor F571-6 (the requirements anchor (design-review), design
        # section 9.7; design-review Part I.4): a read is pinned to ONE
        # verified published generation. The generation's
        # descriptor must verify (self-hash), and the record is
        # served from the retained catalog body OF THAT
        # GENERATION (content-addressed in the store), whose own
        # hash is verified before use. A missing or corrupted
        # retained body is UNAVAILABLE -- a wrong body is never
        # presented as the pinned generation, and the live
        # catalog is never silently substituted for it.
        # design-review section 6 (design section 15.2) STRENGTHENS
        # the trust basis: the descriptor's self-hash alone
        # no longer suffices for ANY generation -- the
        # shared evidence verification
        # (_descriptor_evidence_binding_ok) requires a
        # current-format descriptor to bind to the
        # publication entry and the persisted candidate
        # evidence fixed at its publication moment, and a
        # legacy-format descriptor to carry the positive
        # provenance of design-review section 7.3 (design section
        # 16.2).
        # Agreement with the LIVE catalog is never required
        # for an old generation -- that would defeat the
        # purpose of retaining old generations (design-review section
        # 6.3); what is required is identity with the catalog
        # entity published at that generation.
        desc = self._verified_descriptor(generation)
        if desc is None:
            return {"outcome": "UNAVAILABLE", "record_id": record_id,
                    "generation": generation,
                    "detail": "generation descriptor missing or fails verification"}
        # design-review F571-6 (design section 9.14): when the pinned
        # generation IS the current one, the publication pointer
        # must bind it -- a pointer naming another descriptor
        # hash means the published state the reader would be
        # shown is not the state the pointer publishes.
        if generation == self.current_generation():
            pointer = _read_json(self._pointer_path())
            if (pointer is not None
                    and pointer.get("descriptor_sha256")
                    != desc["descriptor_sha256"]):
                return {"outcome": "UNAVAILABLE",
                        "record_id": record_id,
                        "generation": generation,
                        "detail": "the publication pointer does not bind the current generation descriptor"}
        if not self._descriptor_evidence_binding_ok(
                generation, desc):
            if self._descriptor_format(desc) == "legacy":
                return {"outcome": "UNAVAILABLE",
                        "record_id": record_id,
                        "generation": generation,
                        "detail": "the legacy generation descriptor lacks positive provenance: the generation either has current-format publication evidence or is not pinned by the introduction-time record (design-review section 7.3); refusing the pinned read"}
            return {"outcome": "UNAVAILABLE",
                    "record_id": record_id,
                    "generation": generation,
                    "detail": "the generation descriptor does not bind to the publication entry and persisted candidate evidence fixed at its publication moment (design-review section 6); refusing the pinned read"}
        body = self.executor.catalog_body_at(desc["catalog_sha256"])
        if body is None:
            return {"outcome": "UNAVAILABLE", "record_id": record_id,
                    "generation": generation,
                    "detail": "the retained catalog body of the published generation is missing or fails verification"}
        for rec in body["records"]:
            if rec.get("record_id") == record_id:
                return {"outcome": "FOUND", "record_id": record_id,
                        "generation": generation,
                        "catalog_sha256": desc["catalog_sha256"],
                        "record": rec}
        return {"outcome": "NOT_FOUND", "record_id": record_id,
                "generation": generation,
                "catalog_sha256": desc["catalog_sha256"]}

    def query_record(self, record_id):
        gen = self.current_generation()
        if gen == 0:
            return {"outcome": "UNAVAILABLE", "record_id": record_id}
        # design-review F571-6 (design section 9.14): the pointer must
        # bind the descriptor of the generation being read; a
        # tampered pointer makes the current published state
        # UNAVAILABLE rather than FOUND (her E577-06).
        if not self._pointer_binding_ok():
            return {"outcome": "UNAVAILABLE", "record_id": record_id,
                    "generation": gen,
                    "detail": "the publication pointer does not bind the current generation descriptor"}
        # design-review section 6.3 (design section 15.2): a query
        # for the CURRENT published state is served only when
        # the publication state identifies as PUBLISHED. When
        # the pointer has been rolled back (POINTER_REGRESSED)
        # or publication evidence outlives the pointer
        # (POINTER_LOST), the generation the pointer happens
        # to name must not be presented as if it were the
        # normal latest state -- the reader is told the state
        # is UNAVAILABLE instead. An explicitly generation-
        # pinned read (continue_query) is a different query
        # and keeps serving the token's own generation under
        # the section 15.2 bindings.
        state, _ = self._publication_state()
        if state != "PUBLISHED":
            return {"outcome": "UNAVAILABLE",
                    "record_id": record_id,
                    "generation": gen,
                    "detail": f"the publication state is {state}, not the legitimate latest published state (design-review section 6.3); refusing to serve the pointer's generation as the current state"}
        out = self._pinned_record(gen, record_id)
        if out["outcome"] == "FOUND":
            # The pinned answer stands even when the live catalog
            # has since moved (an unpublished write or a later
            # state): the reader asked for the published
            # generation and gets exactly that generation. The
            # divergence is reported, not papered over.
            live = self.executor.snapshot()
            out["live_differs"] = (
                live["sha256"] != out["catalog_sha256"])
        return out

    def continue_query(self, token):
        if not isinstance(token, dict) or "record_id" not in token or "generation" not in token:
            return {"outcome": "UNAVAILABLE", "detail": "bad continuation token"}
        gen = token["generation"]
        current = self.current_generation()
        if not isinstance(gen, int) or gen < 1 or gen > current:
            return {"outcome": "UNAVAILABLE", "record_id": token["record_id"], "generation": gen,
                    "detail": "the token's generation is not a published generation"}
        # design-review F571-6 (design section 9.14): a continuation is
        # ALWAYS served from the token's own generation -- never
        # rerouted to the current generation's read (the previous
        # form delegated to query_record when the token named
        # the current generation, so a continuation could be
        # answered from a state other than the one it pinned).
        # An older generation remains readable from its retained
        # body for as long as it is retained (design-review Part I.4).
        return self._pinned_record(gen, token["record_id"])

__all__ = ["WindowCore"]
