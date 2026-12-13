# Chat generation handover — passing a line on with an inheritance document

A chat (a "line") that carries one job for a long time grows
heavy: repeated summarization (compaction) drops detail, and
token consumption (the unit in which an AI measures the text
it reads) climbs. Instead of discarding a crowded chat, this
mechanism writes an **inheritance document** and hands the
line to a fresh successor chat. This document states the
procedure and the document's format.

## 1. Trigger lines

Consider a handover when either is reached (the number is one
working configuration):

- The chat's usage reaches a threshold (example: 250,000
  tokens).
- One summarization (compaction) has occurred.

Detection is a clerk's job (a detect-only program) — it raises
a flag, and no more. Whether to carry the handover out is the
deciding side's call.

## 2. Procedure

1. **Write the inheritance document**: the current holder
   prepares it in the format below. In-progress state, next
   steps, and signal-waiting items are included, in plain
   language.
2. **Start the successor**: open the successor chat, handing
   it the inheritance document as-is.
3. **Verify restoration**: the successor checks, against the
   inheritance document and the library's current records,
   that the state can be restored. **If anything is unclear,
   do not delete the old chat — stop** and escalate to the
   deciding side.
4. **Close the old chat**: once restoration is confirmed, the
   old chat may be deleted. Until then, it is not deleted.

What the successor inherits is only what can be restored from
the inheritance document and the library's records. What the
old chat "remembered" is not a basis for inheritance — the
library's current record is the canon for detail.

## 3. The inheritance document format

```markdown
# Inheritance document — (line name)

## What this line is
- Its scope; the related chats and stores

## The rules that govern this line
- Reporting forms, operations needing approval, prohibitions

## Current state
- Measured numbers and states (as of when), with pointers to
  the canonical records (detail lives in the library)

## Work in flight
- What has been dispatched or is running, and its state

## Next steps (in order)
1. What to do next, and its preconditions

## Signal-waiting
- Whose judgment is awaited, for what (with the date the wait
  began)

## Settled decisions (do not re-ask)
- Decisions already made

## Pending decisions
- Matters left with the deciding side

## How work is done in this line
- Line-specific procedures, pitfalls, verification methods

## Finished work (digest)
- Recent completions, one line each
```

## 4. Rules to keep

- The inheritance document always includes in-progress state
  and signal-waiting items. A handover that only says "all is
  well" is not a handover.
- State numbers (counts, generations, hashes) are written
  only from a fresh measurement taken just before writing.
  Never transcribe a stale copy.
- If restoration turns up an unclear point, stop without
  deleting. Deleting the old chat while something is unknown
  is the failure to avoid most.
- A generation handover is a change of holder, for token
  economy. It does not change the work's content or its rules.
