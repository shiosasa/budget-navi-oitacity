# Repository Guidelines

> **Note**: `CLAUDE.md` と `GEMINI.md` は `AGENTS.md` を参照するファイルです（Windows 互換のため実ファイルとして配置しています）。ルールの追加・編集は必ず `AGENTS.md` を直接編集してください。

## 必須ルール

### 1. 新地域の立ち上げは調査から始める
「○○市のまるっと予算ナビを作りたい」「○○市版を fork したい」「○○市でどこまで作れる？」等と**新規立ち上げ**を依頼されたら、**実装やデータ作成より先に** `budget-survey` スキル（[.claude/skills/budget-survey/SKILL.md](.claude/skills/budget-survey/SKILL.md)）を Step 0 から順に実行すること（すでに `work/` 等に調査レポートがあり、「続きを進めたい」と依頼された場合は再調査せず既存レポートを参照する）。

- 自治体ごとに予算書 PDF の形式（事業単位の明示有無・財源内訳の粒度・成果説明書の有無・会議録検索システムの有無）は大きく異なる。調査せずに着手しない。
- 調査は読み取りのみで行う。調査レポートを提示し、既存サイトの重複確認と作業者本人の着手承認（運営者名・立場開示・非公式明記・出典記載の確認）を得てから fork・設定変更に進む。
- 調査後の実作業は [docs/fork-guide.md](docs/fork-guide.md) に従う。

### 2. 数字の正確性と検算の徹底（最重要）
予算・決算の数値は市民の判断材料になるため、**推測や丸めによる誤魔化しを一切行わないこと**。

- `data/*.json` または `site.config.json` を変更したら、**必ず**以下を実行すること：
  ```bash
  python3 tools/build_site.py
  python3 tools/check.py
  ```
- 作業用ブランチへの途中コミット（WIP）やデータ作成の途中確認には **`python3 tools/check.py --draft`**（読み取り専用・数値検算のみ）を使えるが、`main` へマージ・push する前には必ず `tools/check.py` の全項目が `OK` になる状態にすること。公開前（実データ版）は必ず **`python3 tools/check.py --release`** を通し、サンプル混入・プレースホルダー残存・区分/税率の不整合がないことを確認する（`--release` は読み取り専用。先に通常の `python3 tools/check.py` を実行して検算結果を `index.html` に反映しておかないと NG になる）。
- 検算を通すために、根拠のない差額を `taxToOtherThousand` や `koufukinToKenkokuThousand` に入れない。予算書で確認できた額だけを設定する。
- `tools/` を変更したら `python3 tools/test_check.py` も通す。
- 予算書に記載がないため差額で推計している箇所（サンキー図の点線部分など）は、必ず「推計」であることを明記する。
- すべてのデータに出典（自治体公式ページ URL・総務省統計ページ URL 等）を `site.config.json` の `sources` に記載する。

### 3. 中立性・非公式の明記・ライセンス遵守
- 「○○市の公式サイトではない（非公式）」こと、および運営者情報（現職議員・会派・後援会等の場合はその立場の開示）を `site.config.json` の `operator` に明記する。各地域版は有志がそれぞれの責任・名称で公開する独立したサイトであり、原著作者や特定政党の公認プロジェクトではない。
- 特定の政党・会派・候補者の宣伝や批判になる表現を混ぜない。事実に即した中立的な解説のみを記載する。
- テンプレート同梱の架空「サンプル市」のデータ・配色・プレースホルダー `og.png` をそのまま公開しない。
- **`LICENSE` の原著作者の著作権表示（`Copyright (c) 2026 Yuji Yamada`）および MIT License 本文と、`NOTICE` は削除しないこと**（fork 運営者の著作権行を `LICENSE` に追記したり、自地域の変更点を `NOTICE` に追記するのは可）。
- （fork 先で作業する場合）本家（`thunder-19900512/komoro-budget`）やテンプレート配布元（`bakumon-mirai/local-budget-navi`）へ直接 push や PR を出さない。操作対象は利用者自身の fork のみ。

### 4. `index.html` の直接編集に関する注意
- `index.html` 内の `<script id="site-config">`, `<script id="dash-data">`, `<script id="cmp-data">`, `<script id="choki-data">`, `<script id="hojo-data">`, `<script id="gikai-data">`, `<script id="check-data">` および `/* THEME-START */` 〜 `/* THEME-END */` は、`tools/build_site.py` によって自動上書きされる。
- 地域設定・配色・出典・注記は `index.html` を直接書き換えず、必ず `site.config.json` を編集してから `python3 tools/build_site.py` を実行すること。

## よく使うコマンド

```bash
# 2回目以降の作業開始時は Python 仮想環境を有効化（openpyxl / pdfplumber を使うコマンドの前に必須）
source .venv/bin/activate      # Windows Git Bash は source .venv/Scripts/activate

# 設定と data/*.json を index.html / data/*.csv に反映
python3 tools/build_site.py

# 全項目の検算（不一致があれば終了コード 1）
python3 tools/check.py

# 総務省 xlsx から近隣・類似・県内比較データを自動生成（openpyxl が必要）
python3 tools/build_compare.py

# 総務省 xlsx から長期推移（H25〜R6）を自動生成（H25〜H28 変換に soffice が必要）
python3 tools/build_choki.py

# ローカルプレビュー（http://localhost:8000）
python3 -m http.server 8000
```

## ディレクトリ構成

- `site.config.json`: 自治体名・年度・配色・機能 ON/OFF・税率・比較対象コード・出典・運営者情報
- `index.html`: 静的サイト本体（単一 HTML・外部 JS ライブラリ依存なし）
- `data/`: 予算・決算比較・事業・補助金・議会言及・検算結果の JSON / CSV
- `tools/`: 同期・検算・総務省データ取得・PDF 抽出参考スクリプト
- `tools/ref/`: 検算用の参照ファイル（`kessan_card.json`, `josho_tsumitate.json`）
- `docs/`: AI セットアップ指示書・fork 手順書・比較先選定ガイド
- `.claude/skills/budget-survey/`: 自治体の予算公開資料を調べる調査スキル
