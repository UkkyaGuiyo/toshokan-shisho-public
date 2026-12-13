# Retention and deletion — copies, the history layer, the processing queue, compression

Records accumulate if left alone. This document states the
skeleton of the rules for things that grow: what is stored,
what happens to full copies, how history is held, how
detection reports are worked off, how cold records are
compressed, and how deletion works. The daily-operation
summary is in sections 4–5 of `docs/OPERATIONS.en.md`.

## 1. What is stored

- **Storage is text only.** Non-text material (audio, images)
  is not stored in the library: mixing kinds in one store
  breaks uniform verification and search.
- Absence is typed. "Not there" has kinds (no record / a count
  of zero / blank / unverified), and gaps are never filled by
  inference.

## 2. Full copies (class A): latest only

Classes of thing that pile up as whole snapshots of a moment —
full catalog copies and the like — keep **only the latest
one**; older ones are not kept. Records that are not copies
(audit trails, for example) are outside this rule. Not
confusing copies with records is the point.

## 3. The git-style two layers — visible layer, history layer

Retention has two layers:

- **The visible layer**: the ordinary store, where only the
  latest of each record is visible.
- **The history layer**: below it, a layer of reversible
  diffs from a base point. Base + diff chain reconstructs a
  past version byte-exactly.

At intake, **verify before dropping**: confirm that the
diff-reconstructed bytes match the original before the
original side is dropped. The design size is on the order of
10–20 MB per year for the copy classes.

The two layers let "only the latest is visible" and "history
can still be traced" hold together. The history layer is not
all-powerful, though: deletion, next, defaults to erasing it
too.

## 4. Deletion and rebase — the default includes history

- Deletion happens only on the operator's **explicit
  instruction**.
- Deletion defaults to **including history** — erasure from
  the history layer (a rebase) is part of it. "Removed from
  the visible layer but still in history" does not count as
  deleted.
- A rebase is executed per instruction, supervised, with
  manual confirmation steps. It is **never part of an
  automatic process**.
- When something is deleted, only **the fact of the deletion**
  is kept (what, when, on whose instruction). The content is
  not kept. The identifier is never reused.

## 5. Detection reports are a processing queue (class B)

A crawler's detection report (a list of "these items exist in
this place") is not a record to be stored; it is a
**processing queue**:

- Flow: detect → register every listed item → **once every
  item is confirmed registered**, the report is deleted. If
  any item remains, the report remains.
- What "registration complete" means: an item counts as
  complete once a formal registration of it was committed at
  any point in the past. A later intentional withdrawal or
  deletion does not revoke completion (having registered it,
  and it being present now, are different facts).
- **Reports without evidence are HOLD.** An old report that
  carries no detection-time content evidence (nothing that
  pins what the content was) cannot, in principle, have its
  registrations confirmed. Such reports are never deleted
  automatically; HOLD (keep, awaiting judgment) is the
  default. The safety rules are never relaxed to increase
  the deletable count.

Working the queue (detect → confirm → delete) is mechanical,
so a clerk carries it. Judgment — widening the rules' scope,
changing the HOLD treatment — stays with the operator.

## 6. Cold compression — two conditions, reversible, verified

- A record is compressed only when **both** hold: (1) more
  than a year since it was stored, and (2) untouched in the
  last month.
- Compression uses a reversible format, placed at the same
  path as the original. Reading decompresses on the way in;
  there is no "keep it warm" mechanism.
- A record with no authoritative access record — whose
  "touched" status cannot be determined — is **not
  compressed**. What cannot be judged falls to the safe side.
- Hashes are collated before and after, confirming the record
  can be restored.

Under this criterion, no exception list for "old but
canonical" records is needed: canonicality is not the line —
the two conditions are.

## 7. What the adopter decides (where judgment sits)

Bringing this skeleton into your own environment, decide
these as the operator; the mechanism never decides them
itself:

- Who keeps the authoritative access record (the basis for
  "touched"), and where. Compression operation starts only
  after observation of that record has begun.
- Whether compression becomes a formal window operation.
- Whether the history layer is ever truncated (dropping old
  diffs). Not truncating, for now, is the safe side.
- Where backups live and how often they run. Retention and
  backup are separate designs.
