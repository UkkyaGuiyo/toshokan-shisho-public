# Operations — how this library runs, day to day

This document describes, separately from the mechanism itself
(the guide and the formal specifications), how the library is
run day to day: how its workers are driven, how saves flow,
how deadlines are watched, the retention and deletion rules,
and where judgment sits. It is written plainly, so a reader
can follow what daily operation would look like.

### What you can do with this document

Reading this document shows you what each day looks like after
adoption:

- How the clerks (the small programs doing the periodic work)
  are driven (section 1)
- The order in which a save flows (section 2)
- How deadline watching flows, from detection to notification
  (section 3)
- The placement of things that accumulate (retention), and the
  rules of deletion (sections 4 and 5)
- The split of "who decides what" (section 6)

The mechanism itself is explained in the guide
(`docs/GUIDE.en.md`), and the exact rules are in the formal
specifications (`docs/specs/`). This document is for following
the daily motion that comes after those two.

## 1. The drive chain — no clerk has its own timer

Periodic work (patrols, detection) is done by small programs
called clerks. They are driven in one fixed way:

- **The heartbeat**: a single mechanism that only emits a time
  signal (a pulse) at a fixed interval. It does no work itself.
- **The clerk manager**: on each pulse, it checks whether any
  clerk's scheduled time has come, and starts that clerk.
- **The clerks**: one per job — the catalog crawler (watching
  for differences between the catalog and the originals), the
  checkpoint crawler (watching for the arrival of deadline
  stages), and so on.

No clerk has its own timer. Keeping the drive in one chain
avoids the same job running twice, or a job stopping with
nobody noticing.

The drive chain and the clerks are included in this repository:

| Part | Place | Role |
|---|---|---|
| Heartbeat | `src/heartbeat.py` | Only emits a time signal (a pulse) at a fixed interval; does no work itself |
| Clerk manager | `src/clerk_manager.py` | On each pulse, reads the registry and starts the clerks whose time has come; differences between the registry and reality are reported by a flag |
| Registry | `src/registry.tsv` | The single table of which clerk runs at what interval (the interval values are example settings) |
| Generation-handover detection clerk | `src/clerks/generation_handover.py` | Watches chat usage and only reports when a handover line is reached (it never performs the handover). The procedure is in `docs/HANDOVER.en.md` |
| Triage watch clerk | `src/clerks/triage_watch.py` | Only detects additions, removals, and changes of items in the resident memory file; if the role table fails its collation, it stops entirely. The layering rules are in `docs/MEMORY_LAYERS.en.md` |
| Intake base | `src/clerks/intake_core.py` | A shared part that gathers picked-up items in one place and records state transitions |
| Typical clerk shape | `src/clerks/example_collector.py` | A sample showing the clerk shape: detect → fetch → record → flag |

The catalog crawler (`src/crawler/`) and the checkpoint
crawler (`src/checkpoint/`) can also be registered in the
same registry, in the same format, and driven by this chain.

## 2. The write window — one path for every save

Every save and revision goes through the librarian's window.
There is no route in normal operation that rewrites the
catalog directly.

A save proceeds in this order:

1. **Prepare the request**: the caller prepares the judgment —
   what the record is, how it is classified, what it rests on —
   and hands it to the window.
2. **The window executes**: the window measures the source,
   validates the shape, issues the identifier, and writes the
   catalog, as one transaction.
3. **Receive the result and collate it**: the result comes back
   with a generation number and a hash (a fingerprint of the
   content), so it can later be collated — which catalog this
   result belongs to. Resubmitting the same request is
   idempotent: sending it twice has the effect of once.

If a run stops midway, the window is **Fail Closed**: it does
not proceed in an unknown state. All new executions stay
stopped until recovery on an officer's decision. Nothing moves
forward on "probably fine".

## 3. Checkpoint operation — detection, judgment, notification

Dated items are registered as checkpoints: stages chained back
from the deadline (pre-stages → … → the deadline). The number
of stages differs per item. Daily operation splits into three
roles:

- **Detection is the clerk's**: the checkpoint crawler detects
  a stage's arrival (its notification time has come) and hands
  it to the librarian side. The clerk never notifies the
  operator directly.
- **Confirmation is the librarian side's**: before notifying,
  it checks the library's **current** record. It never notifies
  from a stale copy or a remembered summary.
- **Notification is from the librarian side to the operator**:
  the stages that arrived that day are reported together, once.

Seen as one day's flow, it looks like this:

1. The checkpoint crawler finds the stages whose time has come.
2. The librarian side checks the item's current state in the
   library's **current** record.
3. The stages that arrived that day are reported to the
   operator, together, once.

For an item still unfinished after its deadline (overdue):
even if it was notified in advance, it is notified **once more,
afresh**, after the deadline passes — with the date of the
earlier notification included. The rule assumes forgetting,
rather than assuming "we told them once, so they remember".

Notification is best-effort: it can be delayed, duplicated, or
lost. A missing notification is not proof that no deadline
exists.

## 4. Retention — latest copies only, reports as a queue

For things that accumulate, the placement is decided in
advance. The design skeleton for retention and deletion is in
`docs/RETENTION.en.md`:

- **Full copies: latest only.** Whole-catalog copies and other
  full snapshots of a moment are kept as the single latest one;
  older ones are not kept.
- **Detection reports are a processing queue.** A crawler's
  detection report is not a "record" to be stored; it is a
  queue of work: detect → register → once every listed item is
  confirmed registered, that report's job is done.
- **Cold compression has a two-stage criterion.** Compressing
  a record (a reversible transform that reduces its size)
  happens only when **both** hold: (1) more than a year has
  passed since it was stored, and (2) it has not been touched
  in the last month. One condition alone is not enough. A
  record whose "touched" status cannot be determined is not
  compressed.

## 5. Deletion — only on the operator's explicit instruction

- Deletion happens only when the operator has explicitly
  instructed it. The mechanism never deletes a record on its
  own judgment.
- When something is deleted, only **the fact of the deletion**
  is kept; the content is not.
- A deleted record's identifier is **never reused**. No later
  record will ever carry the same identifier.

## 6. Where judgment sits — clerks do the mechanical work

The split of roles is consistent throughout:

- **The clerks' work** is only detection, fetching, syncing,
  and notification — work whose shape is fixed and can be done
  mechanically, repeated quietly.
- **Judgment** — what to register, what to delete, whether to
  allow an exception, how to recover a stopped transaction —
  stays with the operator and the librarian side. A clerk
  never brings judgment of its own.

Because of this split, adding more clerks never produces a
state where nobody knows who decided something. Only the
mechanical parts run automatically; what must be decided
stays where the deciding belongs.

## 7. Where to check when something seems wrong

- **A notification did not arrive**: notification is
  best-effort (section 3), and a missing one is not proof that
  no deadline exists. Check for deadlines in the library's
  current record.
- **A save is stuck and nothing moves**: when a transaction
  has stopped midway, the window stops all new executions for
  safety (section 2). Recovery on an officer's decision comes
  first; there is no route that proceeds on "probably fine".
- **You cannot tell what has been decided**: the daily motion
  is in this document, the mechanism in the guide, and the
  exact rules in the formal specifications (`docs/specs/`).
  Anything in none of them has not been decided yet. Do not
  fill it in by guessing.
