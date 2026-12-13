# Extension lab build of the common-window executor (2029-12-12,
# the window-extension development tree): the production build (placed
# 2029-12-12) plus the checkpoint-registration extension designed in
# this lab's the extension design memo. window_core.py and library_cli.py are
# unchanged from the production build.
# F561 round (design-review): taxonomy-authenticity collation
# against checkpoint_taxonomy_registry.json (F561-1), residual
# "@self" scan and chain-structure checks (F561-2/F561-4), and the
# state-conditioned failure handling for recovery resumes (F561-3):
# ExecutorError.force_recovery marks a failure whose transaction
# already carries persisted state (an adopted stored body), so the
# core keeps the recovery discipline instead of closing FAILED.
# R564 round (design-review): the taxonomy registry loader now
# also refuses structurally malformed entries as
# TAXONOMY_REGISTRY_UNAVAILABLE (R564-1), and the post-adoption
# read-back failure carries force_recovery when a body was adopted
# (R564-3, method A companion in window_core).
# F567 round (design-review): three base-window fixes and one
# extension fix, kept distinguishable in the submitted diffs.
# [BASE] F567-2: a read-back failure AFTER ingestor.ingest() has
# succeeded (a body is persisted) now ALWAYS carries force_recovery,
# on fresh runs and in execute_revise as well -- the FAILED/
# RECOVERY choice rests on the transaction's reached state
# (persisted side effects), not on fresh-vs-resumed.
# [BASE] F567-4: duplicate detection and candidate generation read
# ONE snapshot (find_by_locator no longer re-reads inside
# execute_ingest), and _write_catalog refuses to commit a candidate
# built on a snapshot whose catalog hash no longer matches the
# catalog on disk (expected-version commit condition).
# [EXT] F567-1: the taxonomy registry loader also treats a partial
# registry as unavailable -- empty versions, a record_kind node_id
# missing or not the issued node, and any of the five issued roles
# missing from an entry are TAXONOMY_REGISTRY_UNAVAILABLE, never a
# requester TAXONOMY_MISMATCH. The loaded registry is pinned for
# the lifetime of the executor instance (see DESIGN_MEMO).
# Anchor round (the requirements anchor (design-review), 2029-12-13; design
# section 9): [BASE] F571-6 -- every catalog body is retained
# content-addressed under catalog_generations/<sha256>.json
# (append-only, written before the live catalog is replaced), and
# catalog_body_at() serves a retained body only after its hash
# verifies, so core reads can pin to one published generation.
# [BASE] F571-2 -- execute_revise detects its own already-landed
# catalog write (revision expected+1, body hash and provenance
# bound to this request) and hands it to the core's verified
# ALREADY_INGESTED resolution instead of re-ingesting or issuing
# an extra revision. The checkpoint-extension code in this file
# is unchanged by this round.
# 577 round (design-review, 2029-12-13; design sections 9.11-9.16):
# [BASE] the verified candidate's evidence is fixed through the
# core's evidence sink AFTER validation and BEFORE the catalog
# landing (design-review section 16: never reconstruct evidence from the
# current catalog after a stop); [BASE] the revise self-landing
# detection no longer re-reads the source file -- it verifies the
# stored body for the landed revision (manifest entry + stored
# file re-hash), and stored_provenance_matches can be pinned to
# one revision; [BASE] an ingest whose source file is gone can
# still adopt its own previously stored body, verified against
# the acceptance-time input hash in the request target;
# [BASE] _write_catalog holds a STORE-side commit lock
# (catalog_commit.lock in the store root) across the
# expected-version check and the replacement, so two homes
# sharing one store cannot interleave a lost update; [BASE]
# _archive_catalog_body verifies a pre-existing retained body
# against its content address and re-verifies what it wrote, so
# a corrupted retained body refuses publication instead of
# being silently trusted. The checkpoint-extension code in this
# file is unchanged by this round as well.
import fcntl
import hashlib
import json
from copy import deepcopy
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path


def _evidence_canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


class ExecutorError(Exception):
    def __init__(self, code, detail, force_recovery=False):
        super().__init__(f"[{code}] {detail}")
        self.code = code
        self.detail = detail
        # F561-3: True when the failure was detected while the
        # transaction already had persisted state (a stored body
        # adopted from a previous attempt). The core must then apply
        # the recovery discipline (RECOVERY_REQUIRED + INHIBIT),
        # regardless of the failure code.
        self.force_recovery = force_recovery


PRE_INGEST_CODES = {
    "SOURCE_NOT_FOUND",
    "SOURCE_READ_FAILED",
    "SOURCE_FINGERPRINT_MISMATCH",
    "GUARANTEE_UNKNOWN",
    "ALREADY_INGESTED",
    "NOT_FOUND",
    "REVISION_MISMATCH",
    "NO_CHANGE",
    "PRODUCTION_GUARD",
    # Checkpoint extension (window/0.2): detected before any write
    # on a fresh execution, so the commit outcome is known (nothing
    # was committed) and they take the FAILED path, never INHIBIT.
    # On a recovery resume, or when a stored body was adopted, the
    # F561-3 state condition overrides this (see window_core.run).
    "CHECKPOINT_INVALID",
    "REFERENCE_NOT_FOUND",
    "REFERENCE_MISMATCH",
    "TAXONOMY_MISMATCH",
}

# The checkpoint-extension failure codes whose FAILED/RECOVERY
# selection is state-conditioned under F561-3. REFERENCE_UNREADABLE
# and TAXONOMY_REGISTRY_UNAVAILABLE are deliberately NOT in
# PRE_INGEST_CODES: "cannot determine" is never closed as a
# requester error.
CHECKPOINT_FAILURE_CODES = {
    "CHECKPOINT_INVALID",
    "REFERENCE_NOT_FOUND",
    "REFERENCE_MISMATCH",
    "TAXONOMY_MISMATCH",
}

_CHECKPOINT_JST = timezone(timedelta(hours=9))

# F567-1: the issued content the registry must state completely
# (taxonomy v1.8 checkpoint revision, design-review; gate-(4) S1 issuance).
# A registry entry that cannot state the issued record_kind node or
# any of the five issued roles is itself broken; the failure is the
# registry's (TAXONOMY_REGISTRY_UNAVAILABLE), never the requester's.
ISSUED_RECORD_KIND_NODE = "checkpoint"
ISSUED_CHECKPOINT_ROLES = ("goal", "deadline", "schedule",
                           "pre_stage", "gate")


class WindowExecutor:
    def __init__(self, store_root, code_dir, allowed_source_roots,
                 designated_store_root):
        # Production form of the lab guard (placement 2029-12-12):
        # the target store must be designated explicitly. Omitting
        # designated_store_root is a TypeError at construction; a
        # designation that does not resolve to the actual store root,
        # or a store root carrying the lab-copy marker, is refused
        # with PRODUCTION_GUARD. There is no implicit default target.
        self.store_root = Path(store_root)
        self.code_dir = Path(code_dir)
        self.allowed_source_roots = [Path(r) for r in allowed_source_roots]
        self.catalog_path = self.store_root / "catalog_v2.json"
        self._taxonomy_registry = None

        if Path(designated_store_root).resolve() != self.store_root.resolve():
            raise ExecutorError(
                "PRODUCTION_GUARD",
                "designated store root does not match the actual store root; refusing",
            )
        if (self.store_root / "WINDOW_LAB_COPY").is_file():
            raise ExecutorError(
                "PRODUCTION_GUARD",
                "store root carries the WINDOW_LAB_COPY marker (a lab copy); refusing",
            )

        p1 = str(self.code_dir / "phase1")
        p2 = str(self.code_dir / "phase2")
        if p2 in sys.path:
            sys.path.remove(p2)
        if p1 in sys.path:
            sys.path.remove(p1)
        sys.path.insert(0, p2)
        sys.path.insert(0, p1)

        import read_consistency
        import revision_issuance
        import schema_v2
        import stored_ingest
        import ulid_issuance

        self._rc = read_consistency
        self._ri = revision_issuance
        self._sv = schema_v2
        self._si = stored_ingest
        self._ui = ulid_issuance

    def _taxonomy_registry_path(self):
        # The issued-taxonomy registry travels with the window code
        # (in production placement it sits beside this module in the
        # window directory). It is data, not code: making a future
        # issued taxonomy version usable for checkpoint registration
        # is the issuance-side act of adding its entry here.
        return Path(__file__).resolve().parent / "checkpoint_taxonomy_registry.json"

    def _load_taxonomy_registry(self):
        if self._taxonomy_registry is not None:
            return self._taxonomy_registry

        path = self._taxonomy_registry_path()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            raise ExecutorError(
                "TAXONOMY_REGISTRY_UNAVAILABLE",
                f"Failed to read or parse taxonomy registry file at {path}: {e}"
            )

        if not isinstance(data, dict):
            raise ExecutorError(
                "TAXONOMY_REGISTRY_UNAVAILABLE",
                "Taxonomy registry top-level structure must be a dictionary."
            )

        versions = data.get("versions")
        if not isinstance(versions, dict):
            raise ExecutorError(
                "TAXONOMY_REGISTRY_UNAVAILABLE",
                "Taxonomy registry missing 'versions' dictionary."
            )
        # F567-1: an empty versions dictionary cannot ground any
        # collation; it is a registry failure, not evidence that a
        # requested version is unissued.
        if not versions:
            raise ExecutorError(
                "TAXONOMY_REGISTRY_UNAVAILABLE",
                "Taxonomy registry 'versions' dictionary is empty."
            )

        # R564-1 (design-review): a structurally incomplete entry is a
        # registry failure, not a requester mismatch. An entry that
        # cannot state its record_kind rule or its role -> rule
        # correspondence can never ground a collation, so the whole
        # registry is treated as unavailable (recovery discipline),
        # never as TAXONOMY_MISMATCH against the request.
        # F567-1 (design-review): completeness is checked against the issued
        # content itself -- the record_kind node_id must be the
        # issued node, and ALL five issued roles must be present.
        # A partial registry (e.g. the 'goal' correspondence deleted)
        # otherwise misclassifies a correct request as a requester
        # TAXONOMY_MISMATCH (her independent test E567-01).
        for vname, entry in versions.items():
            bad = None
            if not isinstance(entry, dict):
                bad = "entry is not a dictionary"
            else:
                rk = entry.get("record_kind")
                if (not isinstance(rk, dict)
                        or not isinstance(rk.get("rule_id"), str)
                        or not rk.get("rule_id")):
                    bad = "record_kind rule_id missing or not a string"
                elif rk.get("node_id") != ISSUED_RECORD_KIND_NODE:
                    bad = ("record_kind node_id missing or not the "
                           f"issued node '{ISSUED_RECORD_KIND_NODE}'")
                roles = entry.get("checkpoint_role")
                if bad is None and (
                        not isinstance(roles, dict) or not roles
                        or any(not isinstance(k, str)
                               or not isinstance(v, str) or not v
                               for k, v in roles.items())):
                    bad = "checkpoint_role correspondence missing or malformed"
                if bad is None:
                    missing = [r for r in ISSUED_CHECKPOINT_ROLES
                               if r not in roles]
                    if missing:
                        bad = ("checkpoint_role correspondence is "
                               "partial; issued role(s) missing: "
                               + ", ".join(sorted(missing)))
            if bad is not None:
                raise ExecutorError(
                    "TAXONOMY_REGISTRY_UNAVAILABLE",
                    f"Taxonomy registry entry '{vname}' is malformed: {bad}."
                )

        # Cache semantics (F567-1, stated in DESIGN_MEMO): the
        # registry is pinned for the lifetime of this executor
        # instance. The CLI builds one executor per invocation, so
        # each CLI run re-reads the file; a long-lived instance does
        # NOT observe later version additions or later corruption
        # until it is replaced. Registry changes are issuance acts
        # performed while writes are stopped, and take effect at the
        # next executor construction.
        self._taxonomy_registry = data
        return data

    def _check_taxonomy(self, ck_block, judgment):
        registry = self._load_taxonomy_registry()
        versions = registry["versions"]

        version = ck_block.get("taxonomy_version")
        if version not in versions:
            raise ExecutorError(
                "TAXONOMY_MISMATCH",
                f"Taxonomy version '{version}' is not registered."
            )

        entry = versions[version]

        kind_rule_id = judgment.get("kind_rule_id")
        expected_kind_rule_id = entry.get("record_kind", {}).get("rule_id")
        if kind_rule_id != expected_kind_rule_id:
            raise ExecutorError(
                "TAXONOMY_MISMATCH",
                f"Judgment kind_rule_id '{kind_rule_id}' does not match expected '{expected_kind_rule_id}'."
            )

        role = ck_block.get("role")
        checkpoint_roles = entry.get("checkpoint_role", {})
        if role not in checkpoint_roles:
            raise ExecutorError(
                "TAXONOMY_MISMATCH",
                f"Checkpoint role '{role}' is not defined in taxonomy version '{version}'."
            )

        role_rule_id = ck_block.get("role_rule_id")
        expected_role_rule_id = checkpoint_roles[role]
        if role_rule_id != expected_role_rule_id:
            raise ExecutorError(
                "TAXONOMY_MISMATCH",
                f"Role rule ID '{role_rule_id}' does not match expected '{expected_role_rule_id}' for role '{role}'."
            )

        return None

    def _catalog_bytes(self):
        return self.catalog_path.read_bytes()

    def snapshot(self):
        data = self._catalog_bytes()
        index = json.loads(data.decode("utf-8"))
        return {
            "count": len(index["records"]),
            "sha256": hashlib.sha256(data).hexdigest(),
            "records": index["records"],
            "index": index,
        }

    def get_record(self, record_id):
        for rec in self.snapshot()["records"]:
            if rec.get("record_id") == record_id:
                return rec
        return None

    @staticmethod
    def _find_in_records(records, locator):
        for rec in records:
            source = rec.get("source", {})
            if isinstance(source, dict) and source.get("locator") == locator:
                return rec
        return None

    def find_by_locator(self, locator):
        # Standalone lookup (fresh read). The execution paths do
        # NOT use this: F567-4 requires duplicate detection and
        # candidate generation to come from ONE snapshot read.
        return self._find_in_records(self.snapshot()["records"], locator)

    def _ingestor(self):
        registry = self._ui.ULIDRegistry(
            self.store_root / "ulid_state",
            anchor_path=self.store_root / "ulid_anchor.json",
        )
        ulid_issuer = self._ui.MonotonicULIDIssuer(registry)
        rev_issuer = self._ri.StoredRevisionIssuer(
            self.store_root / "revision_state",
            anchor_path=self.store_root / "revision_anchor.json",
        )
        ingestor = self._si.StoredIngestor(
            self.store_root / "store",
            revision_issuer=rev_issuer,
            allowed_source_roots=self.allowed_source_roots,
        )
        return (ulid_issuer, ingestor)

    def _domain_provenance(self, declared):
        # Production convention (placement fix 2029-12-12): no domain
        # classification rule reaches the domain axis under taxonomy
        # lib-tax-v1 (every CLASSIFIED domain axis in the
        # catalog is legacy L1), and the production schema refuses a
        # CLASSIFIED axis without a rule_id. As in the production
        # drivers, the axis is therefore left UNCLASSIFIED; the value
        # declared in the window request is preserved here verbatim
        # so the correction is transparent, never silent.
        if declared == "UNCLASSIFIED":
            return ("Domain axis declared UNCLASSIFIED in the window "
                    "request; left UNCLASSIFIED.")
        return ("Domain axis as declared in the window request: "
                f"'{declared}'. No domain classification rule exists "
                "in taxonomy lib-tax-v1, so the axis is left "
                "UNCLASSIFIED per the abstraction-ladder rule (the "
                "production driver convention); the declared value is "
                "preserved in this provenance.")

    def _check_source(self, target):
        src = Path(target["source_path"])
        if not src.is_file():
            raise ExecutorError("SOURCE_NOT_FOUND", str(src))
        exp = target["expected_source"]
        if isinstance(exp, dict) and "@absence" in exp:
            raise ExecutorError("GUARANTEE_UNKNOWN", "expected_source is UNKNOWN")
        read = self._rc.read_hash(src)
        if read.status != "OK":
            raise ExecutorError("SOURCE_READ_FAILED", read.detail)
        nbytes = src.stat().st_size
        if exp["bytes"] != nbytes or exp["sha256"] != read.sha256:
            raise ExecutorError(
                "SOURCE_FINGERPRINT_MISMATCH",
                f"Expected bytes/sha256 do not match source at {src}",
            )
        return (src, nbytes, read.sha256)

    def _fsync_dir(self, path):
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _generations_dir(self):
        # Anchor F571-6 (the requirements anchor (design-review), design section
        # 9.7): content-addressed retention of catalog bodies.
        # Every catalog body that is or was the live catalog is
        # kept once, under its own SHA-256, inside the store, so a
        # published generation remains readable after later
        # generations supersede it (design-review Part I.4: immutable
        # generations; a reader pins to one published generation).
        # Bodies are never deleted or rewritten by the window;
        # retention ends only by a separate officer decision,
        # which is not implemented here.
        return self.store_root / "catalog_generations"

    def _archive_catalog_body(self, data: bytes):
        sha = hashlib.sha256(data).hexdigest()
        d = self._generations_dir()
        path = d / f"{sha}.json"
        if path.is_file():
            # design-review F571-6 (design section 9.14): a retained body
            # that already sits under this content address is
            # re-verified before it is trusted -- a file whose
            # bytes no longer hash to its name is a corrupted
            # retained body, and publication must not proceed
            # over it.
            existing = path.read_bytes()
            if hashlib.sha256(existing).hexdigest() != sha:
                raise ExecutorError(
                    "RETENTION_MISMATCH",
                    f"retained catalog body at {path} does not "
                    f"hash to its content address; refusing to "
                    f"publish over a corrupted retained body")
            return sha
        d.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        self._fsync_dir(str(d))
        # Verify the retained entity's actual hash after the
        # write, before anything is published on top of it.
        written = path.read_bytes()
        if hashlib.sha256(written).hexdigest() != sha:
            raise ExecutorError(
                "RETENTION_MISMATCH",
                f"retained catalog body at {path} failed its "
                f"post-write hash verification")
        return sha

    def catalog_body_at(self, sha256):
        # Anchor F571-6: the retained body for a catalog hash,
        # returned only if the retained bytes hash back to the
        # requested value. A missing or corrupted body yields
        # None; a wrong body is never presented as the pinned
        # generation.
        path = self._generations_dir() / f"{sha256}.json"
        if not path.is_file():
            return None
        try:
            data = path.read_bytes()
        except OSError:
            return None
        if hashlib.sha256(data).hexdigest() != sha256:
            return None
        try:
            return json.loads(data.decode("utf-8"))
        except Exception:
            return None

    def _write_catalog(self, index, expected_sha256=None,
                       payload=None):
        # F567-4 (design-review, design-review Part I.4): the commit is bound to the
        # snapshot the candidate was built and verified from. If
        # the catalog on disk no longer hashes to the expected
        # snapshot hash, the verified input and the commit target
        # have come apart: refuse to commit the stale candidate and
        # take the recovery discipline (CATALOG_VERSION_CHANGED is
        # deliberately not a PRE_INGEST code -- the outcome of the
        # transaction is not known to be "nothing persisted").
        # design-review F571-5 (design section 9.16): the window's own
        # commit.lock lives in the HOME, so it cannot serialize two
        # different homes writing the SAME store. The check-and-
        # replace section below therefore also holds a store-side
        # commit lock (catalog_commit.lock in the store root):
        # whichever home commits, the expected-version check and
        # the replacement are one serialized section per store,
        # and the loser of a race is refused by the version check
        # instead of silently overwriting the winner's commit.
        if payload is None:
            payload = json.dumps(index, ensure_ascii=False,
                                 indent=1).encode("utf-8")
        lock_path = self.store_root / "catalog_commit.lock"
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            if expected_sha256 is not None:
                current = hashlib.sha256(
                    self._catalog_bytes()).hexdigest()
                if current != expected_sha256:
                    raise ExecutorError(
                        "CATALOG_VERSION_CHANGED",
                        "catalog changed after the snapshot this "
                        "candidate was verified against; refusing "
                        "to commit a stale candidate")
            # Anchor F571-6: retain the predecessor body (if it
            # was never archived) and the new body under their
            # content hashes BEFORE the live catalog is replaced,
            # so every published generation stays readable.
            # Archiving is append-only; a crash here leaves at
            # most an unpublished retained body, which no
            # descriptor can reference.
            self._archive_catalog_body(self._catalog_bytes())
            new_sha = self._archive_catalog_body(payload)
            # design-review F571-6 (design section 9.14): before the new
            # body can be published, the retained entity's actual
            # hash is confirmed by reading it back through the
            # verifying accessor.
            if self.catalog_body_at(new_sha) is None:
                raise ExecutorError(
                    "RETENTION_MISMATCH",
                    "the retained body of the candidate catalog "
                    "does not verify after archiving; refusing "
                    "to publish")
            tmp = self.catalog_path.with_suffix(".json.tmp")
            with open(tmp, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.catalog_path)
            self._fsync_dir(str(self.catalog_path.parent))
            return hashlib.sha256(payload).hexdigest()
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def _emit_candidate_evidence(self, *, operation, record_id,
                                 previous_revision,
                                 resulting_revision, body_sha256,
                                 source_sha256,
                                 candidate_catalog_sha256):
        # design-review F571-1 (design section 9.11; her section 16
        # model): the verified candidate's evidence is fixed as
        # ONE durable record BEFORE the catalog landing, through
        # the sink the core bound for this execution. The fields
        # are her section 16 list. If fixing the evidence fails,
        # the landing does not happen.
        sink = getattr(self, "_evidence_sink", None)
        ctx = getattr(self, "_txn_context", None)
        if sink is None or ctx is None:
            return
        ev = {
            "request_id": ctx.get("request_id"),
            "candidate_id": ctx.get("candidate_id"),
            "request_digest": ctx.get("request_digest"),
            "operation": operation,
            "base_generation": ctx.get("base_generation"),
            "base_descriptor_sha256": ctx.get(
                "base_descriptor_sha256"),
            "execution_catalog_hash": ctx.get(
                "execution_catalog_hash"),
            "record_id": record_id,
            "previous_revision": previous_revision,
            "resulting_revision": resulting_revision,
            "body_sha256": body_sha256,
            "source_sha256": source_sha256,
            "candidate_catalog_sha256": candidate_catalog_sha256,
            "validation_result": {"status": "PASS", "problems": 0},
            "fixed_at": datetime.now().astimezone().isoformat(),
        }
        ev["evidence_sha256"] = hashlib.sha256(
            _evidence_canonical(ev)).hexdigest()
        try:
            sink(ev)
        except Exception as exc:
            raise ExecutorError(
                "EVIDENCE_PERSIST_FAILED",
                f"the verified candidate evidence could not be "
                f"fixed before the catalog landing: {exc!r}")

    def _axis(
        self, axis_id, node_id, rule_id, provenance, taxonomy_version
    ):
        if node_id is None:
            return {
                "axis_id": axis_id,
                "node_id": None,
                "parent_node_id": None,
                "taxonomy_version": taxonomy_version,
                "classification_status": "UNCLASSIFIED",
                "rule_id": None,
                "provenance": provenance,
            }
        else:
            return {
                "axis_id": axis_id,
                "node_id": node_id,
                "parent_node_id": "record",
                "taxonomy_version": taxonomy_version,
                "classification_status": "CLASSIFIED",
                "rule_id": rule_id,
                "provenance": provenance,
            }

    def _adopt_partial(self, ingestor, provenance, src_sha, catalog_ids):
        """Resume adoption (production fix, placement 2029-12-12):
        if a previous execution of this same request stored the body
        and then stopped before the catalog write, the store manifest
        holds exactly one record whose provenance and stored hash
        match this request and whose record_id is not yet in the
        catalog. Adopt that record_id instead of issuing a new ULID,
        so the recovery resume completes the SAME record and the
        partially stored body is not orphaned."""
        matches = []
        for rid, entries in ingestor._manifest()["records"].items():
            if rid in catalog_ids:
                continue
            for e in entries:
                if (e.get("provenance") == provenance
                        and e.get("sha256_at_storage") == src_sha):
                    matches.append(rid)
                    break
        if len(matches) == 1:
            return matches[0]
        return None

    def _prepare_checkpoint_object(self, obj, rid):
        prepared = deepcopy(obj)
        for key in ("chain_id", "successor_record_id", "chain_root_record_id"):
            if prepared.get(key) == "@self":
                prepared[key] = rid
        gate = prepared.get("gate")
        if isinstance(gate, dict):
            st = gate.get("start_trigger")
            if isinstance(st, dict) and st.get("predecessor_record_id") == "@self":
                st["predecessor_record_id"] = rid
            conds = gate.get("conditions")
            if isinstance(conds, list):
                for cond in conds:
                    if isinstance(cond, dict) and cond.get("subject_record_id") == "@self":
                        cond["subject_record_id"] = rid
        self._normalize_checkpoint_datetimes(prepared)
        return prepared

    def _normalize_checkpoint_datetimes(self, ck):
        def parse_and_format(v):
            if v is None:
                return None
            parsed = self._sv._parse_iso8601(v)
            if parsed is None:
                raise ExecutorError("CHECKPOINT_INVALID", f"unparseable datetime: {v!r}")
            return parsed.astimezone(_CHECKPOINT_JST).isoformat(timespec="auto")

        for key in ("due_at", "planned_at"):
            if key in ck and ck[key] is not None:
                ck[key] = parse_and_format(ck[key])

        gate = ck.get("gate")
        if isinstance(gate, dict):
            for key in ("observation_start_planned_at", "observation_started_at", "earliest_judgment_at"):
                if key in gate and gate[key] is not None:
                    gate[key] = parse_and_format(gate[key])
            st = gate.get("start_trigger")
            if isinstance(st, dict) and st.get("at") is not None:
                st["at"] = parse_and_format(st["at"])
            judgments = gate.get("judgments")
            if isinstance(judgments, list):
                for j in judgments:
                    if isinstance(j, dict) and j.get("judged_at") is not None:
                        j["judged_at"] = parse_and_format(j["judged_at"])
        return None

    def _assert_no_residual_self(self, node):
        # F561-2: after substitution, no unresolved "@self" may remain
        # anywhere in the checkpoint object (a placeholder outside the
        # five substitution positions is never resolved, so a record
        # carrying one must not be committed).
        if isinstance(node, str):
            if node == "@self":
                raise ExecutorError(
                    "CHECKPOINT_INVALID",
                    "unresolved '@self' placeholder remains in the checkpoint object"
                )
        elif isinstance(node, dict):
            for v in node.values():
                self._assert_no_residual_self(v)
        elif isinstance(node, list):
            for item in node:
                self._assert_no_residual_self(item)
        return None

    def _check_chain_references(self, ck, rid, records):
        # F561-3: a catalog that cannot be read as records cannot
        # ground a determination of absence.
        for rec in records:
            if not isinstance(rec, dict):
                raise ExecutorError(
                    "REFERENCE_UNREADABLE",
                    f"Catalog record is not a dictionary: {rec}"
                )

        by_id = {}
        for rec in records:
            if "record_id" in rec:
                by_id[rec["record_id"]] = rec

        def resolve_target(target_id):
            if target_id not in by_id:
                raise ExecutorError(
                    "REFERENCE_NOT_FOUND",
                    f"Target record ID not found in catalog: {target_id}"
                )
            target_rec = by_id[target_id]
            if "checkpoint" not in target_rec:
                raise ExecutorError(
                    "REFERENCE_MISMATCH",
                    f"Target record is not a checkpoint record: {target_id}"
                )
            cp = target_rec["checkpoint"]
            if not isinstance(cp, dict):
                raise ExecutorError(
                    "REFERENCE_UNREADABLE",
                    f"Target record checkpoint is not a dictionary: {target_id}"
                )
            t_chain = cp.get("chain_id")
            if not isinstance(t_chain, str) or not t_chain:
                raise ExecutorError(
                    "REFERENCE_UNREADABLE",
                    f"Target record checkpoint has invalid or missing chain_id: {target_id}"
                )
            return cp

        succ = ck.get("successor_record_id")
        root = ck.get("chain_root_record_id")
        chain = ck.get("chain_id")

        if succ is not None and succ == rid:
            raise ExecutorError(
                "REFERENCE_MISMATCH",
                f"Record cannot be its own successor: {rid}"
            )

        if succ is not None:
            target_cp = resolve_target(succ)
            if target_cp.get("chain_id") != chain:
                raise ExecutorError(
                    "REFERENCE_MISMATCH",
                    f"Successor record chain_id does not match: {succ}"
                )

        # F561-4: the chain is linear (design v1.7 section 4.5,
        # CHK-3) -- at most one record may point at a given
        # successor, so a second claim is refused at registration.
        if succ is not None:
            for rec in records:
                cp = rec.get("checkpoint")
                if isinstance(cp, dict) and cp.get("successor_record_id") == succ:
                    raise ExecutorError(
                        "REFERENCE_MISMATCH",
                        f"Duplicate successor claim for successor_record_id: {succ}"
                    )

        if root == rid:
            # This record declares itself the chain root: it is the
            # terminal of the chain, and the chain_id must be new
            # (a chain has exactly one root; members can only exist
            # after their root, so any existing member with this
            # chain_id means a root already exists).
            if succ is not None:
                raise ExecutorError(
                    "REFERENCE_MISMATCH",
                    f"Chain root record cannot have a successor: {rid}"
                )
            for rec in records:
                cp = rec.get("checkpoint")
                if isinstance(cp, dict) and cp.get("chain_id") == chain:
                    raise ExecutorError(
                        "REFERENCE_MISMATCH",
                        f"Chain already has a member or root for chain_id: {chain}"
                    )
        else:
            # A chain member: the successor walk must be able to
            # reach the root, so a member without a successor is a
            # dead end (design v1.7 section 4.5, CHK-3(iii)).
            if succ is None:
                raise ExecutorError(
                    "REFERENCE_MISMATCH",
                    f"Non-root chain member must have a successor: {rid}"
                )
            root_cp = resolve_target(root)
            if root_cp.get("chain_id") != chain:
                raise ExecutorError(
                    "REFERENCE_MISMATCH",
                    f"Root record chain_id does not match: {root}"
                )
            if root_cp.get("chain_root_record_id") != root:
                raise ExecutorError(
                    "REFERENCE_MISMATCH",
                    f"Specified chain_root_record_id does not point to itself as root: {root}"
                )

        return None

    def execute_ingest(self, req):
        """req is a validated window request dict with req["target"] and req["judgment"]."""
        target = req["target"]
        judgment = req["judgment"]
        snap = self.snapshot()
        index = snap["index"]
        # F567-4: duplicate detection reads the SAME snapshot the
        # candidate is generated from (one read, per design-review I.4).
        existing = self._find_in_records(index["records"],
                                         target["locator"])
        if existing is not None:
            raise ExecutorError("ALREADY_INGESTED", existing["record_id"])
        ulid_issuer, ingestor = self._ingestor()
        adopted_entry = None
        try:
            src, nbytes, src_sha = self._check_source(target)
        except ExecutorError as e:
            if e.code != "SOURCE_NOT_FOUND":
                raise
            # design-review F571-2 (design section 9.11): the source file
            # is gone, but a previous attempt of THIS request may
            # already have stored the body. The stored body is
            # adopted only against the acceptance-time input hash
            # carried in the request target itself (never a value
            # inferred from the current catalog): the manifest
            # entry must bind this request's provenance to that
            # hash, and the stored file must re-hash to it. The
            # original SOURCE_NOT_FOUND stands otherwise.
            exp = target["expected_source"]
            if not isinstance(exp, dict) or "@absence" in exp:
                raise
            rid0 = self._adopt_partial(
                ingestor, judgment["provenance"], exp["sha256"],
                {r["record_id"] for r in index["records"]})
            if rid0 is None:
                raise
            matches = [
                en for en in
                ingestor._manifest()["records"].get(rid0, [])
                if en.get("provenance") == judgment["provenance"]
                and en.get("sha256_at_storage") == exp["sha256"]
                and en.get("revision") == 1]
            if len(matches) != 1:
                raise
            adopted_entry = matches[0]
            stored_path0 = (ingestor.storage
                            / adopted_entry["stored_name"])
            read0 = self._rc.read_hash(stored_path0)
            if read0.status != "OK" or read0.sha256 != exp["sha256"]:
                raise
            src, nbytes, src_sha = None, exp["bytes"], exp["sha256"]
            rid = rid0
        if adopted_entry is None:
            rid = self._adopt_partial(
                ingestor, judgment["provenance"], src_sha,
                {r["record_id"] for r in index["records"]})
            # F561-3: adoption means a previous attempt of this same
            # transaction already persisted a body. Any checkpoint
            # failure detected from here on is therefore NOT a
            # no-side-effect failure, even though nothing is committed
            # yet; the checkpoint section below marks such failures
            # force_recovery so the core keeps the recovery discipline.
            adopted = rid is not None
            if rid is None:
                rid = ulid_issuer.issue()
        else:
            adopted = True
        ck_block = judgment.get("checkpoint")
        record_kind_taxonomy = "lib-tax-v1"
        if ck_block is not None:
            record_kind_taxonomy = ck_block["taxonomy_version"]
        axes = {
            "route": self._axis(
                "route",
                "stored",
                "LIB-INGEST-ROUTE-001",
                "Ingestion route: stored, executed through the common window (production, placed 2029-12-12) wrapping StoredIngestor; route is a mechanical property of the ingestion act.",
                "lib-tax-v1"
            ),
            "record_kind": self._axis(
                "record_kind",
                judgment["record_kind"],
                judgment["kind_rule_id"] if isinstance(judgment["kind_rule_id"], str) else None,
                judgment["change_reason"],
                record_kind_taxonomy
            ),
            "domain": self._axis(
                "domain",
                None,
                None,
                self._domain_provenance(judgment["domain"]),
                "lib-tax-v1"
            )
        }
        ck_object = None
        if ck_block is not None:
            axes["checkpoint_role"] = self._axis(
                "checkpoint_role",
                ck_block["role"],
                ck_block["role_rule_id"],
                "Checkpoint role '" + ck_block["role"] + "' as declared in the window request (checkpoint extension, contract window/0.2); rule " + ck_block["role_rule_id"] + " under taxonomy " + ck_block["taxonomy_version"] + ".",
                ck_block["taxonomy_version"]
            )
            try:
                # F561-1: collate the declared taxonomy version and
                # rule ids against the issued-taxonomy registry
                # before anything is built on them.
                self._check_taxonomy(ck_block, judgment)
                ck_object = self._prepare_checkpoint_object(ck_block["object"], rid)
                # F561-2: no unresolved "@self" may survive
                # substitution anywhere in the object.
                self._assert_no_residual_self(ck_object)
                skeleton = {
                    "classification": {"axes": axes},
                    "checkpoint": ck_object,
                    "body": {"mode": "stored"},
                    "canonicality": "B"
                }
                ck_problems = self._sv.validate_checkpoint(skeleton, "record")
                if ck_problems:
                    raise ExecutorError("CHECKPOINT_INVALID", str(ck_problems))
                self._check_chain_references(ck_object, rid, index["records"])
            except ExecutorError as e:
                if adopted and not e.force_recovery:
                    raise ExecutorError(e.code, e.detail, force_recovery=True)
                raise
        if adopted_entry is not None:
            # design-review F571-2: the body was stored by a previous
            # attempt and verified above against the acceptance-
            # time input hash; there is no source file to ingest
            # from, and none is needed.
            entry = adopted_entry
            ing = {"revision": entry["revision"],
                   "sha256": entry["sha256_at_storage"]}
        else:
            try:
                ing = ingestor.ingest(rid, src, provenance=judgment["provenance"])
            except Exception as exc:
                raise ExecutorError("INGEST_FAILED", str(exc))
            if ing["revision"] != 1 or ing["sha256"] != src_sha:
                raise ExecutorError("INGEST_RESULT_MISMATCH", repr(ing))
            entries = ingestor._manifest()["records"][rid]
            entry = next(e for e in entries if e["revision"] == ing["revision"])
        stored_path = ingestor.storage / entry["stored_name"]
        read = self._rc.read_hash(stored_path)
        if read.status != "OK":
            # F567-2 (design-review, supersedes the R564-3 adoption-only
            # condition): ingestor.ingest() above has SUCCEEDED, so
            # a body is persisted whether or not it was adopted.
            # A read-back failure from here is a state over
            # persisted state -- the FAILED/RECOVERY choice rests
            # on the transaction's reached state, not on fresh vs
            # resumed and not on adoption. Always force_recovery
            # (her independent test E567-02 reproduced the fresh-run
            # FAILED closure this removes).
            raise ExecutorError("SOURCE_READ_FAILED", read.detail,
                                force_recovery=True)
        if not (read.sha256 == src_sha == entry["sha256_at_storage"]):
            raise ExecutorError("THREE_WAY_MISMATCH", "stored copy, source and manifest hashes differ")
        rec = {
            "record_id": rid,
            "source": {
                "system": "local_filesystem",
                "resource_id": target["resource_id"],
                "locator": target["locator"]
            },
            "search": {
                "title": judgment["title"],
                "aliases": judgment["aliases"]
            },
            "state": "ACTIVE",
            "canonicality": "B",
            "body": {
                "mode": "stored",
                "store_locator": str(stored_path),
                "sha256_at_storage": entry["sha256_at_storage"],
                "revision": entry["revision"],
                "stored_at": entry["stored_at"]
            },
            "classification": {
                "axes": axes
            }
        }
        if ck_object is not None:
            rec["checkpoint"] = ck_object
        index["records"].append(rec)
        index["snapshot_at"] = datetime.now().astimezone().isoformat()
        kind, problems = self._sv.validate_index(index)
        if problems:
            raise ExecutorError("VALIDATION_FAILED", str(problems))
        locators = [r.get("source", {}).get("locator") for r in index["records"]]
        for loc in locators:
            if loc is not None and locators.count(loc) > 1:
                raise ExecutorError("DUPLICATE_LOCATOR", loc)
        cross = ingestor.cross_check()
        if rid not in cross["active"]:
            raise ExecutorError("CROSS_CHECK_FAILED", rid)
        # design-review F571-1 (design section 9.11): fix the verified
        # candidate's evidence BEFORE the catalog landing. The
        # candidate hash is taken from the exact payload that is
        # about to be written, and that same payload is handed to
        # _write_catalog, so the evidence names the bytes that
        # actually land.
        payload = json.dumps(index, ensure_ascii=False,
                             indent=1).encode("utf-8")
        self._emit_candidate_evidence(
            operation="ingest_stored", record_id=rid,
            previous_revision=0,
            resulting_revision=entry["revision"],
            body_sha256=entry["sha256_at_storage"],
            source_sha256=src_sha,
            candidate_catalog_sha256=hashlib.sha256(
                payload).hexdigest())
        sha_after = self._write_catalog(index,
                                        expected_sha256=snap["sha256"],
                                        payload=payload)
        return {
            "outcome": "COMMITTED",
            "record_id": rid,
            "revision": entry["revision"],
            "sha256_at_storage": entry["sha256_at_storage"],
            "stored_at": entry["stored_at"],
            "records_before": snap["count"],
            "records_after": len(index["records"]),
            "catalog_sha256_before": snap["sha256"],
            "catalog_sha256_after": sha_after
        }

    def execute_revise(self, req):
        target = req["target"]; judgment = req["judgment"]
        snap = self.snapshot(); index = snap["index"]
        rec = next((r for r in index["records"] if r["record_id"] == target["record_id"]), None)
        if rec is None: raise ExecutorError("NOT_FOUND", target["record_id"])
        if rec["body"]["revision"] == target["expected_revision"] + 1:
            # Anchor F571-2 (the requirements anchor (design-review), design
            # section 9.3): a previous execution of THIS revise may
            # already have landed its catalog write and stopped
            # before or during publication. That state is this
            # transaction's own commit, not a revision conflict:
            # hand it to the core's verified ALREADY_INGESTED
            # resolution instead of re-ingesting (which would
            # issue an extra revision) or redoing committed work.
            # design-review F571-2 (design section 9.11): the detection no
            # longer re-reads the SOURCE file (her E577-04: with
            # the source removed, the landed revise could not be
            # recovered at all). The landing is attributed to this
            # request on the stored evidence alone: the manifest
            # entry FOR THE LANDED REVISION carries this request's
            # provenance, and the stored body file re-hashes to
            # the hash the catalog records for that revision. The
            # core then makes the final attribution against the
            # candidate evidence fixed before the landing.
            landed_rev = target["expected_revision"] + 1
            if (self.stored_provenance_matches(
                        target["record_id"], judgment["provenance"],
                        revision=landed_rev)
                    and self._stored_body_verifies(
                        target["record_id"], landed_rev,
                        rec["body"]["sha256_at_storage"])):
                raise ExecutorError("ALREADY_INGESTED",
                                    target["record_id"])
            raise ExecutorError("REVISION_MISMATCH", f"expected {target['expected_revision']}, current {rec['body']['revision']}")
        if rec["body"]["revision"] != target["expected_revision"]: raise ExecutorError("REVISION_MISMATCH", f"expected {target['expected_revision']}, current {rec['body']['revision']}")
        src, nbytes, src_sha = self._check_source(target)
        if src_sha == rec["body"]["sha256_at_storage"]: raise ExecutorError("NO_CHANGE", "source identical to the current stored revision")
        _, ingestor = self._ingestor()
        try: ing = ingestor.ingest(target["record_id"], src, provenance=judgment["provenance"])
        except Exception as exc: raise ExecutorError("INGEST_FAILED", str(exc))
        if ing["sha256"] != src_sha: raise ExecutorError("INGEST_RESULT_MISMATCH", repr(ing))
        entry = next(e for e in ingestor._manifest()["records"][target["record_id"]] if e["revision"] == ing["revision"])
        stored_path = ingestor.storage / entry["stored_name"]; read = self._rc.read_hash(stored_path)
        # F567-2: ingestor.ingest() above has succeeded -- a revised
        # body is persisted. A read-back failure is over persisted
        # state and takes the recovery discipline, exactly as in
        # execute_ingest (this path previously had no force_recovery
        # at all).
        if read.status != "OK": raise ExecutorError("SOURCE_READ_FAILED", read.detail, force_recovery=True)
        if not (read.sha256 == src_sha == entry["sha256_at_storage"]): raise ExecutorError("THREE_WAY_MISMATCH", "stored copy, source and manifest hashes differ")
        rec["source"] = {"system": "local_filesystem", "resource_id": target["resource_id"], "locator": target["locator"]}
        rec["body"] = {"mode": "stored", "store_locator": str(stored_path), "sha256_at_storage": entry["sha256_at_storage"], "revision": entry["revision"], "stored_at": entry["stored_at"]}
        index["snapshot_at"] = datetime.now().astimezone().isoformat()
        kind, problems = self._sv.validate_index(index)
        if problems: raise ExecutorError("VALIDATION_FAILED", str(problems))
        locs = [r.get("source", {}).get("locator") for r in index["records"] if r.get("source", {}).get("locator") is not None]
        seen = set()
        for loc in locs:
            if loc in seen: raise ExecutorError("DUPLICATE_LOCATOR", loc)
            seen.add(loc)
        cross = ingestor.cross_check()
        if target["record_id"] not in cross["active"]: raise ExecutorError("CROSS_CHECK_FAILED", target["record_id"])
        # design-review F571-1 (design section 9.11): fix the verified
        # candidate's evidence BEFORE the catalog landing, from
        # the exact payload about to be written (as in
        # execute_ingest).
        payload = json.dumps(index, ensure_ascii=False,
                             indent=1).encode("utf-8")
        self._emit_candidate_evidence(
            operation="revise_stored",
            record_id=target["record_id"],
            previous_revision=target["expected_revision"],
            resulting_revision=entry["revision"],
            body_sha256=entry["sha256_at_storage"],
            source_sha256=src_sha,
            candidate_catalog_sha256=hashlib.sha256(
                payload).hexdigest())
        sha_after = self._write_catalog(index, expected_sha256=snap["sha256"], payload=payload)
        return {"outcome": "COMMITTED", "record_id": target["record_id"], "revision": entry["revision"], "sha256_at_storage": entry["sha256_at_storage"], "stored_at": entry["stored_at"], "records_before": snap["count"], "records_after": len(index["records"]), "catalog_sha256_before": snap["sha256"], "catalog_sha256_after": sha_after}

    def stored_provenance_matches(self, record_id, provenance,
                                  revision=None):
        # F567-3(5) support: True when the stored body for
        # record_id carries the given request provenance in the
        # store manifest -- the same evidence _adopt_partial uses
        # to attribute a stored body to a transaction.
        # design-review F571-2 (design section 9.11): with `revision`
        # given, the match must be the entry FOR THAT REVISION,
        # so the provenance of the CURRENT revision is shown
        # directly, not merely the provenance of some revision
        # the record once had.
        _, ingestor = self._ingestor()
        entries = ingestor._manifest()["records"].get(record_id, [])
        return any(e.get("provenance") == provenance
                   and (revision is None
                        or e.get("revision") == revision)
                   for e in entries)

    def _stored_body_verifies(self, record_id, revision,
                              expected_sha256):
        # design-review F571-2 (design section 9.11): the stored body for
        # (record_id, revision) verifies WITHOUT the source file:
        # exactly one manifest entry names that revision, its
        # recorded hash is the catalog's hash for the revision,
        # and the stored file itself re-hashes to it.
        _, ingestor = self._ingestor()
        entries = [e for e in
                   ingestor._manifest()["records"].get(record_id, [])
                   if e.get("revision") == revision]
        if len(entries) != 1:
            return False
        entry = entries[0]
        if entry.get("sha256_at_storage") != expected_sha256:
            return False
        read = self._rc.read_hash(
            ingestor.storage / entry["stored_name"])
        return read.status == "OK" and read.sha256 == expected_sha256

    def cross_check(self):
        _, ingestor = self._ingestor()
        return ingestor.cross_check()


__all__ = ["ExecutorError", "WindowExecutor", "PRE_INGEST_CODES",
           "CHECKPOINT_FAILURE_CODES"]
