# About this project — purpose, goal, current state, effects

This page states, in one place and for outside readers, why this
record foundation (the "library") was built, what it aims at,
where it stands, and what it has actually delivered. The
mechanism itself is explained in `docs/GUIDE.en.md`, and the
shape of daily operation in `docs/OPERATIONS.en.md`.

## Purpose

- **To bring information into one place, so schedules and
  deadlines can be surveyed at a glance.** When dated things
  (deadlines, appointments, commitments) are scattered, a
  deadline is first seen on the day itself, or the day before.
  Gathered in one place, stages can be laid back from each
  deadline and the work can start ahead of it.
- **To keep the AI's resident memory thin, so reasoning does not
  degrade as memory grows.** Holding every detail in memory makes
  the memory swell and, past a point, hurts judgment. The details
  live as records in the library; memory keeps only the gist and
  where the details are.

## Goal

A unified record foundation in normal operation, where every
save goes through the librarian (the common write window): one
write path, with the disciplines of classification, validation,
idempotency, and recovery applying to every registration in the
same form.

## Current state

- The catalog is in operation, at a scale of more than a
  thousand records.
- The common write window is in production operation; every new
  registration goes through it.
- Access control (the per-record reference-permission
  classification) is deployed on the production catalog.
- Checkpoints — stages chained back from a deadline — are placed
  in production as an extension of the window and are in
  operation. Dated items are registered as checkpoints, and the
  checkpoint crawler watches for each stage's arrival and
  reports it. The separate store that previously held the dated
  items has been migrated into checkpoints and closed.

## Effects

The effects actually obtained are these. They are effects of the
shape of the system, not quantities measured in time or money
saved.

- Questions about state are answered from the library's current
  record, not from a memory snapshot: the canonical record lives
  in one place, and answering from a stale copy is no longer the
  shape of the work.
- The write path is unified into one, so every registration
  passes the same validation, idempotency, and recovery
  discipline; quality no longer differs by route.
- Dated items have begun to gather in one place, giving a
  foundation for surveying deadlines at a glance.
- As a stage's arrival approaches, the crawler reports it, so a
  deadline is structurally unlikely to be first noticed on the
  day itself.
