# REDACTION LOG — how this distribution package was cut

This package was cut from a working, private installation of the
library/librarian system. The owner's conditions were:

1. **Mechanism and specifications only.** No content data: no catalog
   records, no stored bodies, no personal data, no personal examples
   or proper names, no real repository names, no external-service
   page IDs, no production identifiers, no real filesystem paths,
   no addresses, no audit-round numbers, no dates from the owner's
   actual history, no counts of the owner's records.
2. **No external-backup functionality.** No code or configuration
   copies the library to an external service, and no backup
   destination or schedule information is included. Where a design
   statement involved backups, only the generic design idea was
   kept, and only where it stands without the owner's destination
   or schedule; every such place is listed in section 4.
3. **License: The Unlicense**, decided by the owner on 2026-12-06
   (relayed via the main chat: "set a license, something
   appropriate" — The Unlicense matches the owner's
   no-rights-assertion, free-for-anyone policy). The `LICENSE` file
   at the package root carries the canonical Unlicense text, and
   the README states it. No copyright is asserted anywhere in the
   package.

Sources were read-only throughout; nothing in the source trees was
modified. Nothing has been pushed anywhere; this is a staging tree.

---

## 1. Files written fresh for this package (not cut from sources)

| Destination | Note |
|---|---|
| `README.md` | Bilingual (Japanese + English) introduction. |
| `LICENSE` | The canonical text of The Unlicense. |
| `docs/GUIDE.ja.md`, `docs/GUIDE.en.md` | Reader-facing guides written fresh, in generic terms, covering functions, explicit limits, usefulness, scenarios, adoption stages, configuration, the graded-display design note, tests, and pitfalls. The generic substance of the excluded design documents (section 5) is re-presented here. |
| `src/librarian/index_verifier.py` | Reference implementation of the formal index contract. The original engine delegated formal-index verification to a verifier module belonging to a separate indexing system that is not part of this package; the bundled verifier implements exactly the checks the engine's own documentation enumerates (duplicate record_ids, state/classification vocabularies, per-source-system record_id/locator shapes, alias types, unexpected fields). This is an addition, disclosed here, not a silent substitution. |
| `src/librarian/rules_v1.json` | A **sample** rule base with invented content in the production rule format (the original rule base is data — see section 5). Its seed rules point at the bundled sample index so the package runs end-to-end. |
| `samples/sample_index_g1.json` | Synthetic 1.0-g1 index: 12 invented records over three example source systems. |
| `samples/sample_relations.json` | Synthetic LIB-L2 relation base matching the sample index. |
| `samples/sample_catalog_v2.json` | Synthetic 2.0-g1 catalog (3 records) for the adapter; validated by `schema_v2.py` and projected by `catalog_adapter.py` in smoke tests. |
| `REDACTION_LOG.md` | This file. |

## 2. Files included (source → destination)

Library implementation sources are under the original working tree
`munou/library/` (production) and the lab tree
`impl-lab/librarian-expert-system-*/` (development). Paths below are
relative to those roots.

| Source | Destination |
|---|---|
| `munou/library/phase1/ulid_issuance.py` | `src/library/phase1/ulid_issuance.py` |
| `munou/library/phase1/revision_issuance.py` | `src/library/phase1/revision_issuance.py` |
| `munou/library/phase1/read_consistency.py` | `src/library/phase1/read_consistency.py` |
| `munou/library/phase1/schema_v2.py` | `src/library/phase1/schema_v2.py` |
| `munou/library/phase1/schema_v2.json` | `src/library/phase1/schema_v2.json` and `docs/specs/catalog_schema_v2.json` |
| `lab/phase1/tests/*.py` (25 files, synthetic fixtures) | `src/library/phase1/tests/` |
| `munou/library/phase2/stored_ingest.py` | `src/library/phase2/stored_ingest.py` |
| `munou/library/phase2/path_validation.py` | `src/library/phase2/path_validation.py` |
| `lab/phase2/pending_queue.py` | `src/library/phase2/pending_queue.py` |
| `lab/phase2/quarantine_registry.py` | `src/library/phase2/quarantine_registry.py` |
| `lab/phase2/restore_check.py` | `src/library/phase2/restore_check.py` |
| `lab/phase2/run_phase2.py` | `src/library/phase2/run_phase2.py` |
| `lab/phase2/d6d7_harness.py` | `src/library/phase2/d6d7_harness.py` |
| `lab/phase2/real_data_trial.py` | `src/library/phase2/real_data_trial.py` (generalized — see 3.4) |
| `lab/phase2/tests/*.py` (22 files, synthetic fixtures) | `src/library/phase2/tests/` |
| `munou/librarian/consult_engine.py` | `src/librarian/consult_engine.py` (see 3.2) |
| `munou/librarian/relations.py` | `src/librarian/relations.py` |
| `munou/librarian/catalog_adapter.py` | `src/librarian/catalog_adapter.py` (see 3.3) |
| `lab/work/librarian_cli.py` | `src/librarian/librarian_cli.py` (see 3.2) |
| `lab/work/visualize.py` | `src/librarian/visualize.py` |
| `lab/work/tests/test_bounded_response.py` | `src/librarian/tests/test_bounded_response.py` |
| `lab/work/tests/test_c082_evidence.py` | `src/librarian/tests/test_c082_evidence.py` |
| `lab/work/tests/test_rework_085r.py` | `src/librarian/tests/test_rework_085r.py` |
| `munou/catalog_crawler.py` | `src/crawler/catalog_crawler.py` (see 3.5) |
| `lab/phase1/SCHEMA_V2_NOTES.md` | `docs/specs/SCHEMA_V2_NOTES.md` (see 3.6) |
| `lab/pending_classification_queue_spec.md` | `docs/specs/pending_classification_queue_spec.md` (see 3.6) |
| `lab/quarantine_registry_spec.md` | `docs/specs/quarantine_registry_spec.md` (see 3.6 and section 4) |
| `lab/design_addendum_catalog_crawler_v2_*.md` | `docs/specs/design_addendum_catalog_crawler.md` (see 3.6) |

## 3. Generalizations and redactions applied

### 3.1 Global pass (all included text files)

- Audit-round identifiers (the private audit protocol's round
  numbers) were replaced by the neutral phrase "design-review"
  (English) / 「外部レビュアー」 (Japanese); the external reviewer's
  name was replaced the same way. Finding IDs (F-numbers) were
  kept: they are internal design-history labels, not personal data.
- All dates from the owner's actual history were shifted to a
  neutral synthetic range (late 2029 – early 2030), preserving
  relative order, so no real date survives. Date-bearing
  identifiers (e.g. a taxonomy version string containing a date)
  were renamed to dateless forms (`lib-tax-v1`).
- The owner's name, the private system's name, the private
  repository owner's account name, and the private home-directory
  paths were replaced with generic forms ("the operator",
  "example-org", `/home/user`).
- Role words: "the user" / 「本人」 in the sense of the system's
  owner-operator were rendered as "the operator" / 「運用者」;
  「当個体」 ("this unit", the private operator agent) as
  「本システム」.

### 3.2 Librarian engine and CLI (`consult_engine.py`, `librarian_cli.py`)

- The engine's hard-coded path to the external indexing system's
  lab directory was removed; formal-index verification now uses
  the bundled `index_verifier.py` (section 1).
- The CLI's `build-index` command was **removed**: it depended on
  the external indexing system's generator module, which is not
  part of this package. The index is documented as an input in the
  GUIDE (the format is fully specified, and a synthetic sample is
  bundled). The `consult`, `related`, and `verify-rules` commands
  are unchanged in behaviour; their default index path now points
  at the bundled sample.

### 3.3 Catalog adapter (`catalog_adapter.py`)

- The production catalog path and the crawler state directory path
  were replaced: the state directory is now read from the
  `TOSHOKAN_CRAWLER_STATE_DIR` environment variable with a
  package-relative default (`var/crawler_state`); the `__main__`
  default input is the bundled sample catalog.
- The header's production-specific facts (a production file's hash,
  the real counts of partial records, connection dates) were
  removed; the mapping documentation is unchanged in substance.
- One source-system name specific to the private installation
  (its hosted-workspace system) was renamed to the generic
  `hosted_workspace`, consistently with the crawler.

### 3.4 Trial ingest driver (`real_data_trial.py`)

- The driver's hard-coded source directory (the owner's private
  memory directory) became the `TOSHOKAN_TRIAL_SOURCE_DIR`
  environment variable with a neutral default.
- The designated source subsets named the owner's real files
  (daily logs by date; person and group files by real names).
  These were replaced with generic example names
  (`logs/log-0001.md`, `people/person-a.md`, `groups/group-a.md`,
  …). The file's role — a trial driver that ingests a designated
  subset through the capped read path — is unchanged.

### 3.5 Catalog crawler (`catalog_crawler.py`)

- The header comment (which recorded the private installation's
  policy decisions, dates, and companion file names) was rewritten
  as a generic statement of the crawler's contract.
- All absolute paths became configuration: `TOSHOKAN_STORE_DIR`,
  `TOSHOKAN_CRAWLER_STATE_DIR`, `TOSHOKAN_LIBRARY_CODE_DIR`
  environment variables with package-relative defaults.
- The private installation's hosted-workspace source system
  (`muse_space`) was generalized to `hosted_workspace` throughout:
  the fingerprint input file is now `external_fingerprints.json`,
  the anomaly codes are `EXTERNAL_FINGERPRINT_*`, and the
  companion-procedure reference points at the GUIDE.
- The store identifier string "production-store" became
  "main-store".

### 3.6 Specification documents

- Provenance headers that cited the private audit rounds and a
  companion supplement document (not included) were replaced with
  a short generic positioning line in
  `pending_classification_queue_spec.md` and
  `quarantine_registry_spec.md`.
- `SCHEMA_V2_NOTES.md`: the basis line citing the excluded frozen
  design document was replaced with a generic basis statement.
- `design_addendum_catalog_crawler.md`: revision dates were
  removed from the header; one private path prefix was replaced
  with a generic "local paths" phrase. The design content
  (conditions C086-01…07, error classes, budgets) is unchanged.
  Two example source systems in it are named by their public
  product names (a code-hosting service and a note service) as
  generic examples of remote storage types — the same usage as in
  the schema itself.

### 3.7 Test adaptation (one test)

- `src/library/phase1/tests/test_legacy_discrimination.py`
  originally asserted that the owner's real legacy index file
  (102 records) is identified as legacy. That file is the owner's
  data and is excluded (section 5). The test was repointed at the
  bundled synthetic sample index, the fixed record-count assertion
  was replaced with a non-emptiness assertion, and the comment
  claiming the file "is not user data" was corrected. All other
  tests are byte-identical to the sources apart from the global
  pass (3.1).

## 4. Condition 2 (no external backup) — statements generalized

The storage layer's **local** generational backup mechanism (part
of `revision_issuance.py` / `ulid_issuance.py` and their tests) is
a generic design that stands without any destination or schedule,
and is included as mechanism. The following places mentioned the
owner's actual external backup arrangement; only the destination
and schedule were removed, and the generic rule kept:

- `docs/specs/quarantine_registry_spec.md`, section on deletion
  scope: the sentences naming the backup destination (a specific
  hosting service), its monthly schedule, and the owner's decision
  date were removed. The generic rules remain: a library-side
  deletion does not rewrite backup history; erasing copies inside
  backups is a separate, explicitly instructed procedure; a
  "deleted" report must state this scope. Section headings that
  said "monthly backup" now say "backup".
- No other included file names a backup destination or schedule.
  The GUIDEs state explicitly that no external-backup
  functionality is included and that backup placement/scheduling
  is each operator's own decision.

## 5. Sources excluded, and why

| Source | Reason |
|---|---|
| The entire production store (catalog, stored bodies, journals, anchors, evidence) | The owner's content data itself. |
| All production state files (`*_state.json`), run logs, production result/report files (placement, ingest, connection reports; reach sweeps; production case files) | They record the owner's actual data, counts, and operations. |
| `munou/librarian/rules_v1.json` (original) | Data, not mechanism: its seed rules pin the owner's real records (including external-service page IDs and a real repository path) and carry the real approval record. Replaced by the sample rule base (section 1). |
| The legacy sample index `work/index_g0.json` and `munou/library/work/index_g0.json` | Despite living in a lab tree, it enumerates the owner's real repository files and real external-service page IDs — it is a catalog of the owner's actual materials. Replaced by the synthetic sample index. |
| `work/relations_sample.json` | Contains the owner's real record identifiers. Replaced by the synthetic sample relations. |
| `work/sessions/demo_*.jsonl` | A demo session log naming the owner's real project. |
| Production ingest drivers (`production_ingest*.py`, `full_ingest_batch1.py`, `production_verify*.py`, `production_recheck_stale.py`, `production_withdraw_*.py`) and `run_production_round.py` | One-off drivers encoding the owner's actual data layout (real directories, real record sets, one file is named after a specific excluded record's identifier). The generic ingest mechanism is in phase2. |
| `phase2/d7_daily_snapshot.py` | A measurement script hard-coding the owner's actual observation schedule and dates. The generic measurement harness (`d6d7_harness.py`) is included. |
| `design_frozen_v1_7_4.md` (the frozen design document) | Too entangled to generalize safely: it quotes the owner's own words as design inputs, legislates for specific named private files and named third parties, and carries audit citations on nearly every clause. Its generic substance is re-presented in the GUIDEs and in `SCHEMA_V2_NOTES.md`. |
| `design_addendum_body_storage_*.md` | Its examples are the owner's actual collections (named collaborators, real chat identifiers, real directory layouts and record counts). The generic rules (canonicality A/B, stored vs. in-place, fidelity) are re-presented in the GUIDEs and the schema notes. |
| `design_proposal_confidence_v24_*.md` (graded-display design, 24 audit rounds) | An audit-history document: it embeds the private review correspondence tables, external canon page identifiers, and repository specifics throughout. The design's generic content is summarized in GUIDE section 9. |
| `phase1/D1_D5_MAPPING.md`, measurement plans, audit message drafts, gate/red-team reports, fix reports, submission bundles (`.zip`), evidence directories (`evidence_*`, `f058_evidence`, `rt_scratch`, `evidence_pack_*`, `confidence_submission_staging`), benchmark data | Working and audit-trail material, not specifications; several contain or reference the owner's real catalog data. |
| `work/tests/` files that load the real legacy index or the real relations sample (`test_consult.py`, `test_f058_regressions.py`, `test_l2_relations.py`, `test_rework_003r.py`, `test_rework_087r.py`, `test_v15_revisions.py`) and `work/tests/test_catalog_crawler.py` | Bound to the excluded real data files, or to the lab-only crawler variant that this package does not ship (the package ships the production crawler). The self-contained engine tests are included. |
| The crawler's state directory and its companion fingerprint helper script | State is operational data; the helper is an agent-side procedure tied to the private environment (the fingerprint *input format* is documented in the GUIDE instead). |
| `phase1/manifest_sha256.txt`, `phase1/test_results.txt` | Hashes/logs of the private build; meaningless outside it. |

## 6. Verification performed on the staging tree

- Test suites run in the staging tree: phase1 storage tests —
  382/382 pass; phase2 storage tests — 105/105 pass; librarian
  tests — 21/21 pass.
- Smoke tests: the bundled index verifier accepts the sample
  index; the CLI answers an approved sample question with FOUND;
  the adapter validates and projects the sample 2.0 catalog;
  `schema_v2.py` validates the sample catalog as v2 with no
  problems; the crawler starts against an empty store and stops
  Fail Closed (BLOCKED: exclusion declarations unavailable), as
  designed.
- A marker sweep over the whole staging tree (owner's name,
  private system name, account names, mail domains, external
  page-ID patterns, production identifier prefixes, private paths,
  audit-round patterns, real-history date patterns, and the real
  file/person names found during the cut) was run after all edits;
  its results are reported with this log's delivery. Remaining
  occurrences of public product names (a code-hosting service, a
  note service) are generic example source-system names in the
  schema, the engine's known-systems default, and the crawler
  design's storage-type examples — they name no account, page, or
  repository of the owner's.

---

## Update 2（第2回更新）：共通窓口とスキーマ 4.0-g1 の追加

初回配布の後に仕組みへ加わったもののうち、配布の形に載るものを
収録した更新である。切り分けの基準は初回の条件 1〜6 のままである。

### U2.1 追加・改訂・据え置き

- **追加**：`src/window/` ― 保存の共通窓口（契約・中核・実行部・
  CLI の本番形）と、そのテスト `src/window/tests/`（13 件、
  合成ストアで実行する形に適応）。
- **追加**：`docs/specs/write_window_spec.md`（共通窓口の仕様）、
  `docs/specs/checkpoint_field_contract.md`（チェックポイントの
  フィールド契約）。
- **追加**：`docs/PROJECT.ja.md`／`docs/PROJECT.en.md` ― 作った
  目的・ゴール・現在地・効果を外部の読み手向けに一枚にまとめた
  文書。README はパッケージの入口（何であるか・試し方・
  ライセンス）に徹し、ガイドは仕組みの説明であるため、プロジェ
  クトの経緯と現況は `docs/` の専用の一枚に置き、README から
  案内する形にした。
- **追加**：`samples/sample_catalog_v4.json` ― 4.0-g1 の合成
  サンプル（チェックポイントの鎖：前段→締切→目標、を含む）。
- **改訂**：`src/library/phase1/schema_v2.py`／`schema_v2.json`
  を 4.0-g1 の形へ（3.0-g1 のアクセスフィールドと 4.0-g1 の
  チェックポイントフィールドを含む）。
  `docs/specs/catalog_schema_v2.json` も同じ内容に更新。
- **改訂**：phase1 テスト群を 4.0-g1 の検証器に合わせて更新
  （U2.2 の適応を含む）。
- **改訂**：`docs/specs/SCHEMA_V2_NOTES.md` に、版の履歴と
  アクセス／チェックポイント両フィールドの節（10〜12）を追加。
- **改訂**：README とガイド（日英）に、共通窓口・チェック
  ポイント・プロジェクト文書を反映。あわせて、リポジトリ名の
  変更（`toshokan-shisho` → `toshokan-shisho-public`）に伴い、
  タイトルなどリポジトリを指す表記を新名に合わせた。
- **据え置き**：phase2、司書、巡回係のコードとテスト、同梱
  サンプル（1.0 索引、2.0 目録、関係）、他の仕様文書。

### U2.2 一般化の処理（初回の条件に加えて今回適用したもの）

- 窓口の契約にあった実行者名の固定照合は、モジュール定数
  `OPERATOR_ACTOR`（値 `"operator"`）へ一般化した。各導入先が
  自分の実行者名を固定する形である。
- `decision_reference` の保存先名を一般化した：`evp` →
  `review`（識別子の形も `REV/1-…` の日付なし形へ）、
  `memory` → `note`、`daily` → `log`。検証器（.py）と JSON
  スキーマの両方に同じく適用し、定義差分試験で整合を担保する。
- チェックポイントの判定者の列挙（固有の呼び名）は
  `operator`／`reviewer` に置き換えた。
- 窓口実行部の分類体系識別子は、パッケージの単一形
  `lib-tax-v1` に統一し、経路規則 ID は `LIB-INGEST-ROUTE-001`
  の形にした。
- スキーマ JSON の `description` は、初回の文体に合わせて
  書き直し、版の来歴の要約だけを残した。
- 日付は初回と同じ規則で合成日付へ移した（テストの固定値を
  含む）。
- **テストの版スタンプ適応**：phase1 テスト群の fixture が
  「現行版」として指す版を 4.0-g1 に読み替えた。本番側の
  テストは旧版スタンプの fixture が残っていたため 24 件が
  失敗していたもので、パッケージでは現行版に合わせて全件
  合格の形にした（主張の意味は変えていない）。
  `test_legacy_discrimination.py` は初回 §3.7 と同じ適応を
  維持した（実在の旧索引ではなく同梱サンプルで検証する）。
- プロジェクト文書の規模の記述（「千件を超える規模」）は、
  所有者の明示の指示により、この粒度で記した。条件 1 の
  「記録の件数」の扱いに対する、所有者指示による例外である。

### U2.3 載せなかったものと理由

- **チェックポイント巡回係の実行コード**：本番側の巡回コード
  は 4.0-g1 の形にまだ揃っていない（役割の読み取り経路と
  検証の前提が旧形のまま）ため、形式（フィールド契約と
  検証器）だけを載せ、巡回実装は載せなかった。ガイド第 4 節
  にもその旨を明記した。
- **目録アダプターの 3.0-g1 受理**：本番のアダプターは
  3.0-g1 も受理するが、その変更はアクセスフィールドの本番
  展開と一体で、本番固有の記述を含むため切り分けが済んで
  いない。同梱アダプターは 2.0-g1 の形のままとし、ガイドの
  記述もその範囲に合わせてある。
- **司書の相談エンジン・巡回係の初回以降の差分**：今回の
  候補範囲外である（差分の大半は初回の適応そのものによる）。
- **窓口の運用成果物**（配置の記録、回復の判断ファイル、
  本番ストアの写しなど）：運用の実物であり、仕組みの配布には
  含めない（初回の方針どおり）。
- **チェックポイントの設計文書そのもの**：監査の来歴と一体の
  ため載せず、内容はフィールド契約とガイドに再構成して
  載せた。

### U2.4 検証（今回の更新で実施したもの）

- テスト：phase1 382 件、phase2 105 件、司書 21 件、共通窓口
  13 件、すべて合格。
- サンプル：`sample_catalog_v4.json` は収録検証器で valid
  （kind `"v2"`、problem 0 件）。`sample_catalog_v2.json` は
  superseded として、`sample_index_g1.json` は legacy として
  識別される（設計どおり）。
- 司書 CLI のサンプル質問は、初回パッケージと同一の結果で
  あることを確認した（回帰なし）。
- マーカー走査（家固有の名称・識別子・絶対パス・実日付）：
  更新で追加・改訂した範囲にヒットなし。push-gate 検査
  （tree モード）：GATE PASS。

## Update 3（第3回更新）：窓口のチェックポイント拡張・チェックポイント巡回係・運用方法の追加

Update 2 の後に本番へ置かれた仕組みの進展を収録した更新である。
切り分けの基準は初回の条件 1〜6 のままである。今回の窓口の形は、
本番に常設されている形（チェックポイント登録への拡張を含む形）を
正とし、審査中の実験室の最新是正は本番の常設形ではないため
収録していない（U3.3）。

### U3.1 追加・改訂・据え置き

- **改訂**：`src/window/` の4モジュール（契約・中核・実行部・CLI）
  を、本番の常設形（窓口拡張を含む形）へ差し替えた。チェック
  ポイント項目の登録（暫定版 `window/0.2`）に対応する。
- **追加**：`src/window/checkpoint_taxonomy_registry.json` ― 発行
  済み分類の登録簿。窓口のコードと一緒に移動する形にした。
- **追加**：`src/window/tests/test_window_extension.py` と試験用
  ソース9件（`src/window/tests/sources/`）。拡張の統合試験
  （基礎＋拡張）を、合成ストアで実行する形に適応したもの。
- **改訂**：`src/window/tests/test_window.py`（13件）― 拡張後の
  窓口に合わせて試験側を適応した（内容は U3.2）。
- **追加**：`src/checkpoint/` ― チェックポイント巡回係の本番形
  （巡回係とモデル層）、その試験（`src/checkpoint/tests/`、
  43件＋13件）、見張り定義の一般化した形
  （`src/checkpoint/hook/checkpoint_crawler_watch.json`）。
- **改訂**：`docs/specs/write_window_spec.md` ― 契約版の注記
  （チェックポイント項目を含む依頼は暫定版 `window/0.2`）、
  チェックポイント登録の節（第7節）を追加。
- **改訂**：`docs/specs/checkpoint_field_contract.md` ― 改訂版の
  差分（鎖の根記録の意味、第8節：窓口拡張との整合と "@self"
  プレースホルダ）を反映した。
- **追加**：`docs/specs/taxonomy_successor_issuance.md` ― 分類の
  後継版の発行の形（登録簿への後継エントリ追加という発行
  手続き）を仕様として起こしたもの。
- **追加**：`docs/OPERATIONS.ja.md`／`docs/OPERATIONS.en.md` ―
  運用方法の文書。駆動の鎖（鼓動 → 管理係 → 各係、独自タイマー
  なし）、保存の窓口の一本化と Fail Closed、チェックポイントの
  運用（検出は係、確認と通知は司書側、徒過の再通知）、保持の
  運用（全体の写しは最新だけ、検出報告は処理待ちの列、冷えた
  記録の圧縮の二段基準）、削除の運用（明示指示のときだけ、
  事実だけを残し識別子は再利用しない）、判断の置き場（機械的
  な仕事は係、判断は人と司書側）を、一般化した記述でまとめた。
- **改訂**：`docs/PROJECT.ja.md`／`docs/PROJECT.en.md`（現在地：
  窓口拡張の配置済み、チェックポイント稼働開始、前任の置き場の
  移行と閉鎖を反映）、`docs/GUIDE.ja.md`／`docs/GUIDE.en.md`
  （チェックポイント巡回係を収録済みに改め、構成表と試験表を
  更新）、`README.md`（構成表・試験コマンド・運用文書への案内）。
- **据え置き**：`samples/sample_catalog_v4.json` ― 目録スキーマは
  4.0-g1 のままで、チェックポイント項目の形は前回収録分と同一で
  あることを実物同士の照合で確認したため、更新しない。今回の
  変更はフィールド契約の文書側の意味の文だけである。

### U3.2 一般化の処理（初回・Update 2 の条件に加えて今回適用したもの）

- 窓口モジュールの行為者リテラルは、Update 2 と同じ
  OPERATOR_ACTOR の形（モジュール定数＋ヘッダ注記）にした。
  チェックポイントの関門の判定者の列挙は、目録スキーマ側の
  列挙と揃えて operator／reviewer の一般名にした。
- 分類の版識別子は日付なしの形にした（初版 → `lib-tax-v1-checkpoint`、
  後継版 → `lib-tax-v1-checkpoint-rev2`）。規則 ID は -001 形に
  統一した。登録簿のコメントは、発行の仕組みだけが残るよう
  一般化して書き直した（個別の発行経緯は載せない）。
- 窓口拡張の試験は、実在の項目名を合成の試験名に置き換え、
  実在の記録 ID に似せた固定値は合成の識別子に置き換えた。
  試験の置き場は一時ディレクトリに変えた（実験室の実パスは
  載せない）。
- `test_window.py` の適応（試験側のみ、収録モジュールの振る舞い
  は変えていない）：(1) 試験ごとに新しいストアを与える形にした
  （拡張後の窓口は、窓口のホームが見ていない世代のあるストアへ
  は Fail Closed で止まるため、共有ストアの前提が成り立たない。
  各試験は自己完結している）。(2) 中断回復の試験は、実物の
  実行経路を通す形（実行部が意図を書いた後に落ちる模擬）に
  変えた。手書きの意図ファイルは検証できる結び付きを持たず、
  拡張後の窓口では回復できないのが設計どおりである。
  (3) 版の競合の期待値を是正後の意味に合わせた（着地済みの
  改訂と同一の由来を持つ再試行は ALREADY_INGESTED として
  解決する。異なる由来の古い版指定は REVISION_MISMATCH）。
  (4) 世代ピンの継続照会で、検証できない将来世代は
  UNAVAILABLE を期待する形にした。
- チェックポイント試験の適応：検証器の読み込み先をパッケージ
  同梱の検証器に変えた。見張りの到達確認の試験からは、固有の
  環境にしか存在しない実行基盤ファイルの存在確認を外した
  （配送路の定義とペイロードの形の確認は残す。到達そのものは
  試験の範囲外である旨は試験自身の注記のとおり）。
- チェックポイント巡回係のヘッダとコメントは、設計文書の
  実名・監査の回次・配置の経緯を一般化した。アクセス判定の
  接続形についてのコメントは、配置で正式になった形に合わせて
  記述を是正した（コメントのみ）。

### U3.3 載せなかったものと理由

- **審査中の実験室の最新是正一式**：本番の常設形ではないため。
  収録は本番に置かれている形を正とする。
- **監査の回次ごとの試験群・探査ファイル・ゲート攻撃スクリプト**：
  監査の来歴そのものであり、仕組みの配布には含めない。
- **配置・運用の実物**（配置記録、判断ファイル、登録の依頼文、
  本番ストアの写し、実在の項目を名指しするスクリプト）：運用の
  実物であり、含めない（初回の方針どおり）。
- **試験の実行結果ファイル**：実行のたびに再生成されるもので
  あり、仕組みではないため含めない。

### U3.4 検証（今回の更新で実施したもの）

- テスト：phase1 382 件、phase2 105 件、司書 21 件、共通窓口
  13 件、共通窓口（チェックポイント拡張）40 件、チェックポイント
  巡回係 43 件＋13 件、すべて合格。
- サンプル：目録スキーマの形が前回から変わっていないことを
  実物同士の照合で確認し、`samples/` は据え置いた。
- マーカー走査（家固有の名称・識別子・絶対パス・実日付・実在の
  項目名）：更新で追加・改訂した範囲にヒットなし。push-gate
  検査（tree モード）：GATE PASS。

### U3.5 拡張分の追加収録（記憶まわりの運用の全体）

Update 3 の範囲は、図書館の仕組みから「記憶まわりの運用の
全体」へ広げられた（運用方法を分かりやすく入れる指示と一組）。
図書館分は構成要素の一つとして残し、次の文書を一般化して
追加した。いずれも設計と運用の形であり、家の固有値・事情・
実在の項目は落としてある（数値が必要な箇所は「設定の一例」
として明示した）。

- `docs/MEMORY_LAYERS.ja.md`／`docs/MEMORY_LAYERS.en.md` ―
  記憶の置き分け：5層（受け口／短期／中期／長期／図書館）、
  項目の属性（種別・状態・範囲・保持の種別など）、振り分けの
  判定順序、容量と圧縮の段階。「ボンヤリ覚えて詳細は司書に
  聞く」運用（常駐は引き金と所在だけ、詳細は図書館の現在の
  記録を当たる）を含む。
- `docs/RETENTION.ja.md`／`docs/RETENTION.en.md` ― 保持と
  削除の設計の骨格：テキストのみ収蔵、全体の写しは最新だけ、
  Git方式の二層（見える層＋差分の履歴層、捨てる前に照合）、
  削除は既定で履歴ごと（リベースは監督下・自動化しない）、
  検出報告の処理待ちの列（登録完了の数え方、証拠の無い報告は
  HOLD を既定）、冷えた記録の圧縮の二条件（収蔵から1年超＋
  直近1カ月未接触、可逆・照合付き）。保持設計・類Bキュー
  設計・リベース基本設計の骨格を、監査の来歴なしに再構成した。
- `docs/HANDOVER.ja.md`／`docs/HANDOVER.en.md` ― チャットの
  世代交代：発動の目安（使用量の閾値または要約の発生）、
  継承書の様式（途中状態・次の手・合図待ち・決着済みの決定を
  含む）、復元の確認が取れるまで旧チャットを消さない手順。
- 駆動の鎖（鼓動 → 管理係 → 各係）とチェックポイントの運用は
  `docs/OPERATIONS.*.md` が担う（U3.1）。リポジトリは既存の
  本リポジトリを拡張する形とし、新規の傘リポジトリは作ら
  なかった（受け取る側のまとまりは既存の構成で足りるため）。

### U3.6 使い方の説明の整え（Update 3 追補）

本人の追加指示により、案内と運用方法の「使い方」に当たる
部分だけを、初めて読む人が迷わず追えるように書き直した。

- 対象：`README.md`（読む順番の新設、「まず試す／Quick start」
  の手順化）、`docs/GUIDE.ja.md`／`docs/GUIDE.en.md`（冒頭に
  「この文書でできること」を追加、第7節の進め方の目安と
  第11節の位置づけの明示）、`docs/OPERATIONS.ja.md`／
  `docs/OPERATIONS.en.md`（冒頭に「この文書でできること」を
  追加、保存と締切見張りの流れの手順化、末尾に「困ったときの
  確認先」を追加）。
- 変えたのは説明の側だけである。仕様文書（`docs/specs/`）、
  コード、試験、サンプルには触れていない。説明の書き直しに
  よって仕様の意味が変わらないことを、変更箇所ごとに確認した。
- 日本語版と英語版は内容を揃えて対で改訂した。
- あわせて、README 日本語側の相互参照の誤り（長期記憶の議論
  への参照が「第4節」となっていたもの。正しくは日本語ガイド
  第5節）を訂正した。仕様の意味は変わらない、案内文の参照先
  だけの訂正である。
- 適用時（2026-12-13）に、配布ツリー全体へ push-gate 検査
  （tree モード）を実施し、禁止識別子のヒットなし（PASS）を
  確認した。変更6ファイルのアンカー（新設節の見出し等）が
  各1件ずつ入っていることも適用後に照合した。

## Update 4（第4回更新）：駆動の鎖と係群の追加収録

Update 3 で運用方法の文書（OPERATIONS）は収録されたが、その
第1節が前提とする駆動の鎖（鼓動 → 管理係 → 各係）のコードと、
記憶まわりの運用に要る係のコードは未収録だった。受け取った
側が文書どおりに運用を回せるよう、仕組みと一体で要る係群を
一般化して追加収録した更新である。切り分けの基準は初回の
条件 1〜6 のままである。

### U4.1 追加・改訂・据え置き

- **追加**：`src/heartbeat.py` ― 鼓動。一定間隔で時刻信号
  （パルス）を書くだけの最小プログラム。
- **追加**：`src/clerk_manager.py` ― 管理係。鼓動の脈で起き、
  登録簿を読み、実経過時間で期限の来た係を駆動し、登録簿と
  実態の食い違いを旗で知らせる。
- **追加**：`src/registry.tsv` ― 登録簿の様式とサンプル。
  本リポジトリの係に合わせた行（典型形・世代交代・振り分け）
  を載せ、巡回係2種の登録方法をコメントで案内した。間隔の
  数値は設定の一例である。
- **追加**：`src/clerks/generation_handover.py` ― 世代交代の
  検出係。窓の使用量と圧縮の発生を観測し、発動ラインに達した
  ら報告だけを行う（実施はしない）。
- **追加**：`src/clerks/triage_watch.py` ― 振り分け係
  （検知のみ）。常駐記憶ファイルを読み取り専用で見張り、項目
  の増減・変更を検知して台帳へ記録する。役割表の照合が異常
  なら全停止する（Fail Closed）。移動・圧縮・判断はしない。
- **追加**：`src/clerks/intake_core.py` ― 受け皿の土台。
  拾ったものを一か所に集め、状態の遷移を記録する共通部品。
- **追加**：`src/clerks/example_collector.py` ― 係の典型形
  （検出→取得→記録→旗）のサンプル。
- **追加**：`tests/` ― 駆動の鎖と係の試験（管理係3件・
  世代交代3件・振り分け4件）。
- **改訂**：`docs/OPERATIONS.ja.md`／`docs/OPERATIONS.en.md`
  の第1節に、収録した駆動の鎖と係の一覧（場所と役割、関連
  文書への相互参照）を追加。`README.md` と
  `docs/GUIDE.ja.md`／`docs/GUIDE.en.md` の構成表と試験表に
  駆動の鎖と係の行を追加し、README の「まず試す」のテスト
  手順にルートの試験を加えた。仕様の意味は変えていない。
- **据え置き**：他のコード・仕様・サンプルは変更していない。
  目録巡回係とチェックポイント巡回係は Update 3 で収録済み
  であり、今回の登録簿から駆動できる形になった。

### U4.2 jinkou-munou-public との揃え

- 駆動の鎖と世代交代の検出係は、人工無能群の公開リポジトリ
  `jinkou-munou-public` に一般化済みの形がある。重なる係が
  2つのリポジトリで違う一般化になると受け取った側が混乱
  するため、`heartbeat.py`、`clerk_manager.py`、
  `clerks/example_collector.py`、`clerks/intake_core.py`、
  `clerks/generation_handover.py` と、その試験2件
  （`tests/test_clerk_manager.py`、
  `tests/test_generation_handover.py`）は、そちらの一般化と
  **バイト同一**の形で収録した（相対位置も同じに揃えた）。
- 登録簿（`registry.tsv`）は書式と見出しをそちらと同一に
  し、行の内容だけを本リポジトリの係構成に合わせた（設定の
  サンプルは置き場ごとに収録物が違うため）。
- 振り分け係は `jinkou-munou-public` 側に対応物が無いため、
  本リポジトリで新たに一般化して起こした（U4.3）。書き方の
  流儀（仕組みの要点だけを残す・相対指定か設定値・架空の
  サンプル）はそちらに合わせた。
- なお `jinkou-munou-public` の README が記すとおり、チェッ
  クポイント巡回係の正本は本リポジトリ側であり、あちらには
  二重収録されていない。この分担は今回も維持した。

### U4.3 一般化の処理（今回適用したもの）

- 振り分け係は、本番の検知専用ランナーから仕組みの要点
  （対象ファイルの読み取り専用の見張り、項目 ID の解決順序、
  基準スナップショットとの差分検知、check ごとの heartbeat
  台帳、役割表の期待ハッシュ照合と異常時の全停止）だけを
  残して新たに書き起こした。本番固有の項目 ID 形式・対象
  ファイル名・設計の来歴は落とし、ID の印は `ID:xxxx` の
  一般形に、対象と状態の置き場は環境変数
  （`TRIAGE_TARGET`／`TRIAGE_HOME`）か相対指定にした。
  試験のサンプルデータは架空のものである。
- 駆動の鎖と世代交代係は U4.2 のとおり一般化済みの形を
  そのまま使ったため、追加の書き換えはしていない。

### U4.4 載せなかったものと理由

- **保持まわりの係の実装**（検出報告の処理待ちの列を回す係、
  冷えた記録の圧縮係）：本番では実験室の段階にあり、本番
  運用に必須の形が定まっていない。設計の骨格は
  `docs/RETENTION.ja.md` に収録済みであり、コードは載せ
  なかった。
- **収蔵係の実装**：窓口への登録を担う係は本番配置の前段階
  にある。保存の経路そのもの（共通窓口）は収録済みであり、
  係の実装は載せなかった。
- **ファイル保持の係**（タグと経過時間でファイルを仕分ける
  本番の係）：図書館・記憶の仕組みではなく、作業ファイル
  管理の係であるため、本リポジトリの範囲外として載せ
  なかった。
- **鼓動の見張り役**（鼓動そのものの生存を見張る小さな
  スクリプト）：公開済み文書が前提としておらず、実行基盤
  （常駐の仕組み）への依存が強いため、載せなかった。
- **本番の管理係デーモンと登録簿の実物**：本番固有の配置
  （常駐の登録先・実在の係の一覧・状態ファイル）を含む
  運用の実物であり、含めない（初回の方針どおり）。駆動の
  仕組みは `src/clerk_manager.py` と `src/registry.tsv` の
  一般化した形で収録した。

### U4.5 検証（今回の更新で実施したもの）

- テスト：既存の全スイート（phase1 382 件、phase2 105 件、
  司書 21 件、共通窓口 13 件、共通窓口（チェックポイント
  拡張）40 件、チェックポイント巡回係 43 件＋13 件）に
  回帰なし。追加した試験（駆動の鎖と係）10 件はすべて合格。
- 煙試験：一時コピー上で鼓動を1回打ち、管理係を1回駆動
  して、登録簿の3係が問題なし（照合の食い違いなし）で
  実行されることを確認した。
- バイト同一の照合：U4.2 の7ファイルは、収録時に
  `jinkou-munou-public` 側の実ファイルとハッシュが一致
  することを確認した。
- マーカー走査と push-gate 検査（tree モード）は、push 前
  に配布ツリー全体へ実施する（結果は本ログの納品報告に
  添える）。
