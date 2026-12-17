# pseudo-mozc-sysdic-file-gen

医療系 IME（Mozc ベース）の大規模辞書検証向けに、指定行数のダミー辞書データ（100 万行以上対応）を生成する CLI ツールです。  
ランダムなひらがな文字列の「読み」と、それに基づく変換候補（ひらがな・カタカナ・漢字）を生成し、**Mozc システム辞書形式**および **Mozc ユーザー辞書形式**で出力します。

## 主な特徴

- **文字コード・改行コード統一**: 出力ファイルはすべて **UTF-8（BOM なし）**、改行コード **LF（`\n`）** で生成します。
- **省メモリ・ストリーミング出力**: 1 行ずつバッファ付きで逐次ファイルへ書き出すため、100 万行生成時でもメモリ使用量を抑えて高速に動作します。
- **再現性**: `--seed` を指定することで、同じパラメータからバイト単位で完全に同一の辞書データを再生成できます。
- **重複制御**: `--unique-readings` オプションにより、全エントリで重複しない読みを生成できます。
- **柔軟な品詞・コスト設定**: Mozc `id.def` ファイルを直接読み込んで品詞 ID を割り当てることも、デフォルト設定や `--pos-ids` を使うことも可能です。

## スコープ

- **対象**: テスト用ダミー辞書データ生成（読み・候補生成、TSV 出力、進捗表示）
- **対象外**: 実医療・医薬品コーパスを用いた意味のある語彙生成、Mozc バイナリ辞書（`.mozcdic` 等）の自動コンパイル、GUI 提供

## 動作環境

- Python 3.10 以上（標準ライブラリのみ使用）
- [`uv`](https://docs.astral.sh/uv/)

## クイックスタート

### ヘルプの表示

```powershell
uv run python main.py --help
```

### MVP サンプル生成（100 行）

システム辞書（`system_dict.txt`）とユーザー辞書（`user_dict.txt`）をそれぞれ 100 行生成します。

```powershell
uv run python main.py --lines 100 --format both --seed 42 --unique-readings
```

### 100 万行生成例

システム辞書のみ、または両方を 100 万行生成する例です（100,000 行ごとに標準エラー出力へ進捗と経過時間を表示します）。

```powershell
uv run python main.py --lines 1000000 --format both --seed 42 --unique-readings --comment test_1m
```

## CLI オプション一覧

| オプション | デフォルト値 | 説明 |
| --- | --- | --- |
| `-n`, `--lines` | `100` | 生成する辞書行数 |
| `--format` | `both` | 出力形式（`system` / `user` / `both`） |
| `--system-output` | `system_dict.txt` | Mozc システム辞書形式の出力ファイルパス |
| `--user-output` | `user_dict.txt` | Mozc ユーザー辞書形式の出力ファイルパス |
| `--min-len` | `3` | ひらがな読みの最小文字数 |
| `--max-len` | `12` | ひらがな読みの最大文字数 |
| `--hiragana-chars` | 標準ひらがな（清音・濁音・半濁音・`ん`） | 読み生成に使用するひらがな文字セット |
| `--kanji-chars` | 医療・一般系ダミー漢字プール | ダミー漢字候補生成に使用する漢字文字セット |
| `--unique-readings` | 無効（`False`） | 全行で重複しない読みを生成するモード |
| `--candidate-types` | `hiragana,katakana,kanji` | 出力に含める候補種別（カンマ区切り） |
| `--cost-min` | `3000` | システム辞書コストの最小値（整数） |
| `--cost-max` | `7000` | システム辞書コストの最大値（整数） |
| `--pos-ids` | `(1851,1851),(1917,1917),(1847,1847)` | システム辞書の左/右品詞 ID（`ID` または `LEFT:RIGHT` のカンマ区切り） |
| `--pos-mode` | `random` | 品詞 ID の割り当て方法（`random` / `rotate`） |
| `--id-def` | なし | Mozc の `id.def` ファイルから品詞 ID を読み込む場合のパス |
| `--id-def-prefix` | `名詞` | `--id-def` 読み込み時の品詞特徴プレフィックスフィルタ（空文字で全件） |
| `--user-pos` | `名詞,固有名詞,短縮よみ` | ユーザー辞書用 POS ラベル（カンマ区切り） |
| `--comment` | `dummy` | ユーザー辞書コメント列のプレフィックス（`{prefix}_{行番号}_{候補種別}`） |
| `--no-comment` | 無効（`False`） | ユーザー辞書のコメント列を空にする |
| `--seed` | なし | 再現性確保のための乱数シード |
| `--progress-interval` | `100000` | 進捗ログの出力間隔（行数）。`0` で無効化 |

## 出力フォーマットとカスタマイズ

### 1. Mozc システム辞書形式（5 列 TSV）

```text
読み<TAB>左品詞ID<TAB>右品詞ID<TAB>コスト<TAB>表記
```

出力例:
```text
いとたじ	1851	1851	3895	気七
ろりごげほみとばずしま	1851	1851	3881	ロリゴゲホミトバズシマ
ききどろ	1847	1847	4881	ききどろ
```

> **Note:** デフォルトの品詞 ID（`1851`, `1917`, `1847`）は一般的な Mozc `id.def` の名詞系 ID を想定していますが、Mozc のバージョンやビルド構成により数値が異なる場合があります。対象環境の `id.def` に厳密に合わせる場合は `--id-def path/to/id.def` または `--pos-ids` を指定してください。デフォルト値の定義場所は `src/mozc_dic_gen/constants.py` です。

### 2. Mozc ユーザー辞書形式（4 列 TSV）

```text
読み<TAB>表記<TAB>品詞<TAB>コメント
```

出力例:
```text
いとたじ	気七	名詞	dummy_1_kanji
ろりごげほみとばずしま	ロリゴゲホミトバズシマ	固有名詞	dummy_2_katakana
ききどろ	ききどろ	短縮よみ	dummy_3_hiragana
```

## 出力ファイルの検証方法

生成したファイルが UTF-8（BOM なし）・LF 改行・期待行数・期待列数であることを以下のコマンドで確認できます。

```powershell
uv run python -c "
from pathlib import Path
for name, cols_expected in [('system_dict.txt', 5), ('user_dict.txt', 4)]:
    p = Path(name)
    raw = p.read_bytes()
    assert not raw.startswith(b'\xef\xbb\xbf'), f'BOM detected in {name}'
    assert b'\r\n' not in raw, f'CRLF detected in {name}'
    lines = raw.decode('utf-8').splitlines()
    assert all(len(l.split('\t')) == cols_expected for l in lines), f'Column mismatch in {name}'
    print(f'{name}: OK ({len(lines)} lines, UTF-8 no-BOM, LF, {cols_expected} cols)')
"
```

## Mozc 辞書統合とスモークテスト

実際の Mozc ソースツリーへダミーシステム辞書を統合し、ビルドした `converter_main` で変換動作を検証するためのスクリプトを用意しています。

### 1. Mozc 辞書統合（`scripts/prepare_mozc_dict.py`）

Mozc リポジトリの `src/data/dictionary_oss/id.def` から品詞 ID を自動取得してダミーシステム辞書を生成し、`dictionary09.txt`（または指定ファイル）へ統合します。

- **統合モード（`--mode`）**: `append`（既存末尾に追記・デフォルト）／`replace`（置換）／`new`（新規作成＋必要に応じ `BUILD.bazel` 更新）
- **冪等性**: `append` / `replace` 実行時に初回のみ `<target>.orig` をバックアップし、再実行時は元ファイルから再構築します（`--no-backup` で無効化可）。
- **検証（`--verify`）**: UTF-8（BOM なし）・LF 改行・TSV 列数・`id.def` の品詞 ID 整合性を検証します。

```powershell
uv run python scripts/prepare_mozc_dict.py `
  --mozc-root mozc `
  --lines 500 `
  --seed 42 `
  --output-dict smoke_dict.txt `
  --verify
```

### 2. `converter_main` スモークテスト（`scripts/smoke_test_mozc.py`）

スモークテストでは、ダミー辞書を組み込んでビルドした Mozc の `converter_main` バイナリが異常終了せず変換候補を出力できるかを検証します。

1. **バイナリ探索**: `--converter-main` または `mozc/src/bazel-bin/converter/converter_main(.exe)` / `PATH` から実行ファイルを検出します。
2. **リザーバーサンプリング**: `--dict-file` からメモリ消費を抑えつつ決定的に `--sample-count` 件（デフォルト 10 件、`--seed` 指定可）の `(読み, 表記)` ペアを抽出します。
3. **変換実行**: `--line-template`（デフォルト `"{reading}"`、Mozc `converter_main` では `"startconversion {reading}"` 等）でコマンド文字列を組み立てて標準入力（UTF-8）から流し込み、`--timeout`（デフォルト 30 秒）以内で実行します。
4. **合否判定**:
   - 終了コードが `0` であること
   - 標準出力が空でないこと
   - `--require-hit` 指定時は、抽出した期待表記（`surface`）が標準出力に 1 件以上含まれること

```powershell
uv run python scripts/smoke_test_mozc.py `
  --mozc-root mozc `
  --dict-file smoke_dict.txt `
  --sample-count 10 `
  --seed 42 `
  --line-template "startconversion {reading}"
```

### 3. GitHub Actions CI（`.github/workflows/mozc-ci.yml`）

`windows-2025` と `macos-26` で 2 段階の検証ワークフローを実行できます（`python-tests` は `push` / `pull_request` でも自動実行）。

- **Stage 1（`stage1-smoke`）**: 少数行（デフォルト `1000` 行）を統合し、`//converter:converter_main` をビルドして `smoke_test_mozc.py` を実行
- **Stage 2（`stage2-package`）**: Stage 1 成功後、大規模辞書（デフォルト `1000000` 行）を統合して Mozc パッケージ（`Mozc64.msi` / `Mozc.pkg`）をビルド

```powershell
gh workflow run mozc-ci.yml -f smoke_lines=500 -f package_lines=1000000
```

## ディレクトリ構成

```text
.
├── .github/
│   └── workflows/
│       └── mozc-ci.yml
├── AGENTS.md
├── README.md
├── main.py
├── pyproject.toml
├── scripts/
│   ├── prepare_mozc_dict.py
│   └── smoke_test_mozc.py
├── src/
│   └── mozc_dic_gen/
│       ├── __init__.py
│       ├── cli.py
│       ├── constants.py
│       └── generator.py
└── tests/
    ├── test_generator.py
    └── test_scripts.py
```

## テストの実行

```powershell
uv run python -m unittest discover -s tests -v
```
