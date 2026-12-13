# Issuing a taxonomy successor — the registry as the issuance record

Checkpoint registration through the common window names a taxonomy
version (see `docs/specs/write_window_spec.md`, section 7). This
document states how a taxonomy version comes to be usable: what
issuing one means, and what the window does with the registry.

## 1. The registry is the issuance record

The issued taxonomy versions live in one registry file that
travels with the window's code:
`src/window/checkpoint_taxonomy_registry.json`. For each issued
version, the registry records the version's identifier, the
record-kind node and its classification rule, and the
checkpoint-role node-to-rule correspondence — exactly as issued.

The registry is not a cache or a hint. It is the issuance record
itself: a taxonomy version is usable for checkpoint registration
**only if it is listed there**. A version that exists only as a
design input, a draft name, or a future plan is not usable, and
the window refuses it.

## 2. Issuing a successor

Issuing a successor version is the act of **adding an entry** to
the registry:

- The new version's identifier is fixed at issuance and recorded
  as the entry's key; it is not renamed afterwards.
- The previous version's entry is **retained**. Records registered
  under the earlier version keep naming it, and the window keeps
  accepting it for the records that carry it.
- A revision that changes only discrimination wording — the prose
  that tells two roles apart — keeps the role set and the
  role-to-rule correspondence unchanged; the successor entry
  differs from its predecessor only where the issuance itself
  says it differs.

## 3. How the window uses the registry

For every checkpoint registration, the window collates the
request's taxonomy version and role rule against the registry:

- version not listed → the request is refused;
- role rule not matching the registry's correspondence for that
  version → the request is refused;
- registry unreadable or malformed → the window fails closed, and
  the failure is the window's environment, not the requester's.

The window never accepts a version merely because it is a
non-empty string, and never falls back to a "latest" version the
request did not name.
