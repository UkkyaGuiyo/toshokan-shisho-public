# Memory layering — five layers and the routing rules

An AI's resident memory (the memory it always carries) swells
the more it holds, and past a point the swelling hurts
judgment. This design splits memory into five layers, keeps
only "the gist and the location" resident, and puts the detail
in the library's records. This document states the design: the
layers, the attributes every item carries, and the order in
which routing is decided. Daily operation is in
`docs/OPERATIONS.en.md`.

## 1. The five layers

| Layer | Role |
|---|---|
| Intake tray | Where new items land. No routing yet |
| Short-term | Things in progress, things awaiting a signal, dated states |
| Mid-term | Summaries and the index (pointers to detail files) |
| Long-term | The resident integrated memory: rules and decisions only, kept thin |
| The library | Where records live. The canon (verified originals) is here |

The idea is simple: **resident memory is an index; the detail
is in the library.** An answer that needs a date, an amount, a
state, or a verbatim text is given from the library's
**current** record — never from a memory copy.

## 2. "Remember vaguely; ask the librarian for detail"

- The resident layers hold only triggers: what exists, and
  where its record lives. Holding the detail itself is not
  their job.
- When detail is needed, ask the librarian (the library's
  arrival layer) or read the library's current record directly.
  State is never reported from a memory snapshot — a snapshot
  may be stale.
- The triggers themselves must stay accurate. A wrong trigger
  loses the detail entirely.
- A new durable item is written to memory as gist + pointer,
  with the full record registered into the library.

## 3. Item attributes

Every item carries these attributes. An item missing
attributes is not routed (rule 2 below).

| Attribute | Meaning |
|---|---|
| `item_id` | The item's identifier. Never reused |
| `revision` | Version: 1 at first, +1 per change |
| `created_at` / `updated_at` | Creation / update times |
| `previous_revision` | Reference to the previous version |
| `kind` | RULE / DECISION / STATUS / PERSON / RECORD |
| `state` | ACTIVE / PENDING / CLOSED / SUPERSEDED |
| `scope` | GLOBAL / PROJECT / TEMPORARY |
| `source` | Where it came from (whose statement or record, and when) |
| `expiry` | Expiry, or none |
| `mixed` | Whether several kinds are mixed into one item |
| `conditional` | Whether the item is conditional |
| `retention_class` | REPEAT / EVENT / EVIDENCE / UNKNOWN (the initial value) |

## 4. The routing order

Placement is decided mechanically, in this order. The order
itself is the rule; no step is skipped.

1. **The role table itself is abnormal** (e.g. these rules were
   altered): stop all routing and escalate to the deciding
   side.
2. **Missing attributes** → hold the item. No automatic
   movement, deletion, or compression. An item without an
   identifier is identified temporarily by position + content
   hash and held as UNKNOWN (a formal identifier is assigned
   by the deciding side).
3. **`mixed = true`** → escalate to the deciding side. Mixed
   items are never split mechanically.
4. **SUPERSEDED** → leave only a pointer to the successor and
   remove the item from the resident layers.
5. **CLOSED** → move to the library side only when the canon
   is verified and nothing remains open. Canon UNKNOWN → hold.
6. **PENDING** → short-term.
7. **Short-term STATUS** (has a deadline / in progress / due
   today) → short-term.
8. **Mid-term STATUS** (ACTIVE, not short-term, canon
   explicit) → mid-term (the index).
9. **Long-term** admits an item only when **all** hold: kind is
   RULE or DECISION, state ACTIVE, scope GLOBAL, no expiry,
   not mixed, not conditional.
10. Anything else stays in the intake tray.

## 5. Capacity and compression

- Each layer has a byte budget. One working configuration:
  role table 2,000 / intake 12,000 / short-term 8,000 /
  mid-term index 12,000 / long-term 61,440 / overall cap
  100,000. Exceeding a budget **never deletes anything
  automatically**.
- Compression has stages: C0 (full detail) → C1 (summary) →
  C2 (trigger only).
- Automatic compression may advance only items whose canon is
  verified and whose `retention_class` is REPEAT. Nothing else
  advances. Summaries are made by the deciding side; anything
  needing judgment is escalated.

The point of the design is to hold two things together:
staying thin (done mechanically, by the routing and
compression rules) and never deleting on the machine's own
judgment (deletion always remains a human decision — see
`docs/RETENTION.en.md`).
