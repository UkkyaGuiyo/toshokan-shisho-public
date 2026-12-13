# toshokan-shisho-public ― 図書館と司書（個人用ライブラリ・システム）

個人の資料（文書・メモ・記録・ファイル）を、決まった形で蓄え、あとから確実に探し出せるようにするための仕組みです。資料の所在と分類を記した「目録」を持つ**図書館（保管層）**と、目録だけを見て「あの資料はどこ？」に答える**司書（到達層）**、そして目録と実物の差分を見張る**目録巡回係**の3つの部品からできています。資料の登録と改訂は、共通の窓口を通してだけ行います。すべて決定的なプログラムで、AIの推論は使いません。分からないときは推測せず、止まるか、質問を返します（Fail Closed）。

詳しい説明（できること・できないこと・役に立つ場面・導入手順・落とし穴）は、ガイドをご覧ください。

- 日本語ガイド：[`docs/GUIDE.ja.md`](docs/GUIDE.ja.md)
- English guide: [`docs/GUIDE.en.md`](docs/GUIDE.en.md)
- 正式仕様：[`docs/specs/`](docs/specs/)
- 作った目的・ゴール・現在地・効果：[`docs/PROJECT.ja.md`](docs/PROJECT.ja.md)
- 日々の運用の形（駆動・保存・見張り・保持・削除・判断の分担）：[`docs/OPERATIONS.ja.md`](docs/OPERATIONS.ja.md)
- 記憶の置き分け（5つの層と振り分けの規則）：[`docs/MEMORY_LAYERS.ja.md`](docs/MEMORY_LAYERS.ja.md)
- 保持と削除の設計（写し・履歴層・処理待ちの列・圧縮）：[`docs/RETENTION.ja.md`](docs/RETENTION.ja.md)
- チャットの世代交代（継承書の様式と手順）：[`docs/HANDOVER.ja.md`](docs/HANDOVER.ja.md)

## はじめに ― 読む順番

初めての方は、次の順番で読むと迷いません。

1. **まず全体像をつかむ**：この README を読み終えます（5分ほど）。
2. **仕組みを知る**：[`docs/GUIDE.ja.md`](docs/GUIDE.ja.md) を読みます。
   できること・できないことが、平易な言葉で書いてあります。
3. **毎日どう回るかを知る**：[`docs/OPERATIONS.ja.md`](docs/OPERATIONS.ja.md)
   を読みます。導入したあとの日々の動きが分かります。
4. **決まりを正確に知る**：必要になった箇所だけ、正式仕様
   （[`docs/specs/`](docs/specs/)）を当たります。最初から全部を
   読む必要はありません。

困ったときは、ガイドの「よくある落とし穴」（日本語ガイド第11節）
を先に確認してください。大抵の「動かない」は、故障ではなく
設計どおりの停止です。

## なぜ「記録」として残すのか

AIは要約を繰り返すため、詳細な長期記憶を持つことがそもそも苦手です。この仕組みは、詳細を要約で圧縮せず「記録」として図書館に保持し、常時抱えるのは目録だけにすることで、その欠点をカバーします。トークン（AIが文章を読む量の単位）の消費も、記憶のすべてを常に文脈に抱える方式より少なくなります。ただし留保が2つあります。トークンの節約量に実測値はなく、言えるのは構造による桁の違いまでです。また、カバーできるのは取り込まれたものだけで、記録に残っていないものはたどることができません（弱点は保持の仕方ではなく、取り込み漏れの側にあります）。詳しくは日本語ガイドの第5節をご覧ください。

## まず試す

用意するものは Python 3.11 以上だけです（標準ライブラリのみで
動きます）。次の順に進めてください。

1. **司書に質問してみます。**

   ```bash
   python3 src/librarian/librarian_cli.py consult --request 'プロジェクトの進め方ガイドはどこ'
   ```

   これは承認済みのサンプル質問です。サンプルのレコードが
   「FOUND（見つかった）」と返れば、司書・索引・規則が連携して
   動いている証拠です。

2. **テストを実行します。** すべて通れば、部品が壊れていない
   ことの確認になります。

   ```bash
   cd src/library/phase1/tests && python3 -m unittest discover -s . -p 'test_*.py'
   cd src/library/phase2 && python3 run_phase2.py
   cd src/librarian && python3 -m unittest discover -s tests -p 'test_*.py'
   cd src/window/tests && python3 -m unittest test_window
   cd src/window/tests && python3 test_window_extension.py
   cd src/checkpoint/tests && python3 run_tests.py && python3 run_tests_v18.py
   python3 -m unittest discover -s tests -p 'test_*.py'   # リポジトリのルートから
   ```

3. **次に読むもの**：仕組みの詳しい説明はガイド
   （[`docs/GUIDE.ja.md`](docs/GUIDE.ja.md)）へ、日々の回し方は
   運用方法（[`docs/OPERATIONS.ja.md`](docs/OPERATIONS.ja.md)）へ
   進んでください。

同梱のサンプルデータ（`samples/`）はすべて架空のものです。

## 構成

| 場所 | 内容 |
|---|---|
| `src/library/phase1/` | 保管層の核：識別子・版の発行、安全な読み取り、スキーマ検証（目録スキーマ 4.0-g1） |
| `src/library/phase2/` | 収蔵の実行、分類保留キュー、隔離レジストリ、復元残留チェック |
| `src/librarian/` | 司書エンジン、関係（LIB-L2）、目録アダプター、CLI、索引検証器 |
| `src/window/` | 保存の共通窓口（登録・改訂の唯一の書き込み経路：契約・実行・回復。チェックポイント登録の拡張と発行済み分類の登録簿を含む） |
| `src/checkpoint/` | チェックポイント巡回係（段階の到達の検出と通知） |
| `src/crawler/` | 目録巡回係 |
| `src/heartbeat.py`・`src/clerk_manager.py`・`src/registry.tsv` | 駆動の鎖：鼓動、管理係、係の登録簿（係は独自のタイマーを持たない） |
| `src/clerks/` | 係の置き場：世代交代の検出係、振り分け係（検知のみ）、受け皿の土台、係の典型形サンプル |
| `tests/` | 駆動の鎖と係の試験 |
| `samples/` | 合成サンプルデータ（索引・関係・2.0目録・4.0目録） |
| `docs/specs/` | 正式仕様（スキーマ定義ノート、チェックポイントのフィールド契約、共通窓口の仕様、保留キュー仕様、隔離レジストリ仕様、巡回係設計） |
| `docs/` | ガイド（日本語・英語）、プロジェクト文書（目的・ゴール・現在地・効果） |

## ライセンス

このパッケージは **The Unlicense** で公開されています（ルートの `LICENSE` ファイルをご覧ください）。どなたでも、どのような目的でも自由に使えます。権利の主張はしません。

---

# toshokan-shisho-public — Library & Librarian (a personal library system)

A system for storing a person's materials (documents, notes, records, files) in one fixed shape, so they can be found again reliably later. It consists of three deterministic programs: the **Library** (a storage layer holding a catalog of locations and classifications), the **Librarian** (an arrival layer that answers "where is that document?" from the catalog alone), and the **Catalog Crawler** (which watches for differences between the catalog and the originals). Registrations and revisions enter through one common window only. No AI inference is used. When something is unknown, the system never guesses: it stops, or asks a question (Fail Closed).

For the full explanation — what it can and cannot do, where it is useful, adoption steps, and common pitfalls — read the guide:

- English guide: [`docs/GUIDE.en.md`](docs/GUIDE.en.md)
- 日本語ガイド：[`docs/GUIDE.ja.md`](docs/GUIDE.ja.md)
- Formal specifications: [`docs/specs/`](docs/specs/)
- Purpose, goal, current state, effects: [`docs/PROJECT.en.md`](docs/PROJECT.en.md)
- How it runs day to day (drive, saves, watching, retention, deletion, the split of judgment): [`docs/OPERATIONS.en.md`](docs/OPERATIONS.en.md)
- Memory layering (the five layers and the routing rules): [`docs/MEMORY_LAYERS.en.md`](docs/MEMORY_LAYERS.en.md)
- Retention and deletion design (copies, the history layer, the processing queue, compression): [`docs/RETENTION.en.md`](docs/RETENTION.en.md)
- Chat generation handover (the inheritance document's format and procedure): [`docs/HANDOVER.en.md`](docs/HANDOVER.en.md)

## Start here — reading order

If this is your first visit, read in this order and you will not get lost:

1. **Get the whole picture**: finish this README (about five minutes).
2. **Learn the mechanism**: read [`docs/GUIDE.en.md`](docs/GUIDE.en.md).
   What it can and cannot do is written there in plain words.
3. **See how it runs day to day**: read
   [`docs/OPERATIONS.en.md`](docs/OPERATIONS.en.md). It shows what
   daily operation looks like after adoption.
4. **Check the exact rules**: consult the formal specifications
   ([`docs/specs/`](docs/specs/)) only for the parts you need.
   There is no need to read them all up front.

When something seems wrong, check "Common pitfalls" (section 11 of
the English guide) first. Most "it doesn't work" cases are not
faults — they are the system stopping exactly as designed.

## Why keep records at all?

AI systems are poor at holding detailed long-term memory: they hand summaries forward, and each summary drops more detail. This system covers that drawback by keeping the detail itself as records in the library, while holding only the catalog at all times — so token consumption (a token is the unit in which an AI measures the text it reads) stays lower than with the approach of keeping all memory in context from the start. Two caveats apply. There is no measured value for the token savings; only an order-of-magnitude difference arising from the structure can be claimed. And only what was ingested can be covered — anything never recorded cannot be traced later (the weak point is ingestion gaps, not storage). See "Long-term memory, held as records" in section 5 of the English guide for the full discussion.

## Quick start

You need only Python 3.11+ (standard library only). Go in order:

1. **Ask the librarian a question.**

   ```bash
   python3 src/librarian/librarian_cli.py consult --request 'プロジェクトの進め方ガイドはどこ'
   ```

   This is an approved sample question (Japanese: "Where is the
   project guide?"). If the sample record comes back as FOUND,
   the librarian, the index, and the rules are working together.

2. **Run the tests.** If they all pass, the parts are intact.

   ```bash
   cd src/library/phase1/tests && python3 -m unittest discover -s . -p 'test_*.py'
   cd src/library/phase2 && python3 run_phase2.py
   cd src/librarian && python3 -m unittest discover -s tests -p 'test_*.py'
   cd src/window/tests && python3 -m unittest test_window
   cd src/window/tests && python3 test_window_extension.py
   cd src/checkpoint/tests && python3 run_tests.py && python3 run_tests_v18.py
   python3 -m unittest discover -s tests -p 'test_*.py'   # from the repository root
   ```

3. **Read next**: the guide
   ([`docs/GUIDE.en.md`](docs/GUIDE.en.md)) for the mechanism in
   detail, and operations
   ([`docs/OPERATIONS.en.md`](docs/OPERATIONS.en.md)) for how it
   runs day to day.

All bundled sample data (in `samples/`) is invented.

## Layout

| Place | Content |
|---|---|
| `src/library/phase1/` | Storage core: identifier/revision issuance, safe reading, schema validation (catalog schema 4.0-g1) |
| `src/library/phase2/` | Stored ingest, pending-classification queue, quarantine registry, restore-residue check |
| `src/librarian/` | Consultation engine, relations (LIB-L2), catalog adapter, CLI, index verifier |
| `src/window/` | The common write window (the single write path for registrations and revisions: contract, execution, recovery; includes the checkpoint-registration extension and the issued-taxonomy registry) |
| `src/checkpoint/` | The checkpoint crawler (stage-arrival detection and notification) |
| `src/crawler/` | Catalog crawler |
| `src/heartbeat.py`, `src/clerk_manager.py`, `src/registry.tsv` | The drive chain: the heartbeat, the clerk manager, and the clerk registry (no clerk has its own timer) |
| `src/clerks/` | The clerks: generation-handover detection, triage watch (detection only), the intake base, and a typical-clerk sample |
| `tests/` | Tests for the drive chain and the clerks |
| `samples/` | Synthetic sample data (index, relations, 2.0 catalog, 4.0 catalog) |
| `docs/specs/` | Formal specifications (schema notes, checkpoint field contract, write-window spec, queue spec, quarantine spec, crawler design) |
| `docs/` | Guides (Japanese and English), project document (purpose, goal, current state, effects) |

## License

This package is released under **The Unlicense** (see the `LICENSE` file at the package root). Anyone may use it, for any purpose. No rights are asserted.
