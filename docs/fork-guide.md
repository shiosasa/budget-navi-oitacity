# 別地域向け Fork 手順書

> このガイドは、まるっと予算ナビ汎用ベーステンプレート（[bakumon-mirai/local-budget-navi](https://github.com/bakumon-mirai/local-budget-navi)）を fork して、特定の自治体向けの予算可視化サイトを構築するための手順書です。
> 本家 [thunder-19900512/komoro-budget](https://github.com/thunder-19900512/komoro-budget)（山田ゆうじ氏作成・MIT License）の構造をベースにしています。
>
> **対象自治体**：市区町村（政令指定都市・一般市・特別区・町村）を対象としています。都道府県は総務省「市町村別決算状況調」・個人市町村民税・歳入款の構成が異なるため、**当面対象外**です。
> ※ **東京23区（特別区）の補足**：総務省「市町村別決算状況調」には特別区の「標準財政規模」「財政力指数」が掲載されていないため、「基金と財政」タブの一部指標は非表示または「—」になります。

---

## 0. 作業の全体像

```text
1. 自治体の予算公開資料を調査する（.claude/skills/budget-survey/SKILL.md）
   ↓
2. テンプレートを fork & clone し、fork 直後の GitHub 設定をする
   ↓
3. site.config.json を自地域向けに書き換える（自治体名・配色・税率・比較対象・出典・運営者）
   ↓
4. 予算書 PDF から data/*.json を作成する（歳入・歳出・事業・基金・人口・補助金）
   ↓
5. 総務省データから比較・長期推移データを生成する（build_compare.py / build_choki.py）
   ↓
6. og.png を自地域向けの画像に差し替える（tools/og_maker.html で作れる）
   ↓
7. build_site.py → check.py → check.py --release の順に実行し、同期と検算を通す
   ↓
8. ブラウザで全タブの表示を確認する
   ↓
9. GitHub Pages を有効にして公開する
```

---

## 1. `site.config.json` の設定（最重要）

地域固有の設定はすべてリポジトリ直下の `site.config.json` に集約されています。
編集したら **`python3 tools/build_site.py`** を実行すると、`index.html` のメタタグ・配色・埋め込み設定に自動反映されます。

### 1-0. ルートフラグ（`isSample`・`projectsMode`）

| キー | 値 | 意味 |
|---|---|---|
| `isSample` | `true` / `false` | テンプレート確認用の架空データ中は `true`（画面上部に警告帯を表示）。**実データに差し替えたら必ず `false` にする**（`false` にすると `check.py` がサンプル混入や団体コード不一致を自動検出して NG で止める） |
| `projectsMode` | `"all"` / `"excerpt"` / `"none"` | `"all"`＝全事業（合計＝総額を検算）、`"excerpt"`＝主要事業のみ抜粋（合計≦総額を検算）、`"none"`＝事業一覧タブを非表示 |

### 1-1. `site`（サイト基本情報）

| キー | 内容 |
|---|---|
| `name` | サイト名（例：`まるっと予算ナビ＠○○市`、`○○市 予算ビュー`） |
| `shortName` | 最初のタブ名（例：`○○市の予算`） |
| `badge` | タイトル横のバッジ（例：`β版`、`令和8年度`）。空文字ならバッジを出さない |
| `description` / `ogDescription` | 検索エンジン・SNS シェア用の説明文 |
| `url` / `ogImage` | GitHub Pages 等の公開 URL（`https://<あなたのアカウント>.github.io/<リポジトリ名>/` のように fork 名から決まるため、最初から設定しておく）と OGP 画像 URL |
| `repoUrl` / `issuesUrl` | **自分の公開リポジトリ URL** と Issues URL |
| `iconEmoji` | ファビコンに使う絵文字（例：`📊`, `⛰️`, `🌊`） |

### 1-2. `municipality`（自治体・年度情報）

| キー | 内容 | 例（一般市） | 例（政令市） | 例（町・村） |
|---|---|---|---|---|
| `name` | 自治体名 | `○○市` | `福岡市` | `○○町` / `○○村` |
| `shortName` | グラフ用短縮名 | `○○` | `福岡` | `○○` |
| `prefecture` / `prefectureShort` | 都道府県名 / 短縮 | `○○県` / `県` | `福岡県` / `県` | `北海道` / `道` |
| `type` | 自治体区分（表示用） | `市` | `市` | `町` / `村` |
| `category` | 健全化基準等の判定用区分 | `city` | `designated` | `town`（町・村。特別区は `ward`） |
| `residentTerm` | 住民の呼称 | `市民` | `市民` | `町民` / `村民` |
| `taxName` / `bondName` / `prefGrantName` | 予算書での呼称 | `市税` / `市債` / `県支出金` | `市税` / `市債` / `県支出金` | `町税`・`村税` / `町債`・`村債` / `道支出金` |
| `code` | 総務省の 6 桁団体コード | `112011` | `401307` | `013030` |
| `prefCode` | 都道府県コード 2 桁（県内市比較用。政令市 `xx1xxx`＋一般市 `xx2xxx`、東京 `13` は特別区除外） | `11` | `40` | `""`（非表示時） |
| `fiscalYear` / `fiscalYearShort` | 対象年度 | `令和8年度` / `R8` | `令和8年度` / `R8` | `令和8年度` / `R8` |
| `prevFiscalYear` / `prevFiscalYearShort` | 前年度 | `令和7年度` / `R7` | `令和7年度` / `R7` | `令和7年度` / `R7` |
| `budgetSourceLabel` | ヘッダー等に出る予算書の出典ラベル（例：`○○市「令和8年度一般会計当初予算書」`） | 同左 | 同左 | 同左 |
| `budgetTotalThousand` | 今年度一般会計当初予算総額（千円） | `30000000` | `1100000000` | `10000000` |
| `prevBudgetTotalThousand` | 前年度一般会計当初予算総額（千円） | `28500000` | `1050000000` | `9800000` |
| `taxToOtherThousand` | 目的税（都市計画税等）を特定財源（その他）へ充当する額（千円、通常は `0`） | `0` | `0` | `0` |
| `koufukinToKenkokuThousand` | 「譲与税・各種交付金」のうち、予算書が歳出側の「国県支出金」に数えている額（千円、通常は `0`） | `0` | `0` | `0` |

> [!NOTE]
> 呼び方（`residentTerm`・`taxName`・`tax.taxName`・`ruijiTabLabel` など）が自治体の種類と合わないとき、また団体コードの桁数や検査数字が誤っているときは、`check.py` が NG にします。

> [!TIP]
> **団体コード（6 桁）の確認方法**：総務省「全国地方公共団体コード」または「市町村別決算状況調」の Excel に記載されています（チェックディジット付き 6 桁）。

### 1-3. `operator`（運営者・免責）

- `name`：運営者名（個人名・団体名など）
- `disclosure`：現職議員・会派・後援会・自治体関係者などの場合は立場を明記（一般市民の場合は空文字でも可）
- `disclaimer`：トップの注意書き（必ず「公式サイトではない（非公式）」旨と「当初予算であり補正・決算とは異なる」旨を残す）

### 1-4. `theme`（カラーテーマ）

テンプレート同梱の配色はプレースホルダーです。自地域に合わせた独自の配色に変更してください。

- `primary` / `primaryAccent`：メインカラーと濃いアクセント（ボタン・リンク・折れ線）
- `gradientStart` / `gradientEnd`：選択中タブのピル背景グラデーション
- `bgStart` / `bgEnd`：ページ全体の淡い背景グラデーション
- `c0`〜`c3`：サンキー図の 4 財源色（一般財源・国県支出金・地方債・その他）
- `rowHighlight`：比較表で自自治体の行を強調する淡い背景色

### 1-5. `features`（機能 ON/OFF）

自治体の公開資料の有無に合わせて、使わないタブや機能を `false` にできます。

| フラグ | `false` にすると非表示になるもの |
|---|---|
| `hojo` | 「補助金」サブタブ |
| `zeikin` | 「わたしの税金」タブ |
| `kinrin` | 「近隣と比べる」タブ |
| `ruiji` | 「似た市と比べる」タブ |
| `kikin` | 「基金と財政」タブ |
| `kenCompare` | 「近隣と比べる」内の「県内の市で並べる」カード（※市・政令市向け。町村・特別区は自動で非表示） |
| `choki` | 「基金と財政」内の「国の健康診断と長期推移」カード（市は最大 12 年・LibreOffice 無しは 8 年、町村は 5 年） |
| `gikai` | 事業一覧内の「議会で◯件」折りたたみ |
| `prevKessan` | 事業一覧内の前年度決算・当初比の列と `kessan_prev.csv`（事業データに `prev_budget` がある場合、「前年度から大きく変わった事業」は引き続き表示） |

### 1-6. `tax`（個人住民税シミュレーターの税率・級地設定）

自治体区分によって住民税の税率と非課税基準（級地）が異なります。必ず自自治体の公式ページ（「個人市民税の計算方法」「非課税基準」）で確認して設定してください。

| 自治体区分 | `rate`（所得割） | `adjustmentRate`（調整控除） | `perCapita`（均等割・標準） |
|---|---:|---:|---:|
| **一般市町村** | `0.06`（6%） | `0.03`（3%） | `3000`（※超過課税がある自治体は加算。例：横浜みどり税 900 円など） |
| **特別区（東京23区）** | `0.06`（6%） | `0.03`（3%） | `3000` |
| **政令指定都市**（福岡市・横浜市等） | `0.08`（8%） | `0.04`（4%） | `3000`（※同上） |

非課税基準のうち、**生活保護基準の級地（1 級地〜3 級地）で変わるのは均等割側のみ**です。`tax.kyuchi` に **`1`・`2`・`3` のいずれか（整数）を必ず指定**してください（1 級地: 350,000 / 210,000、2 級地: 315,000 / 189,000、3 級地: 280,000 / 168,000 が自動で適用されます。条例で独自基準がある自治体のみ、`kintoBase` / `kintoAdd` とあわせて根拠ページの URL を `kintoOverrideUrl` に設定してください）。**所得割側（`wariBase: 350000, wariAdd: 320000`）は全国共通**です。最新の条例・公式サイトを必ず確認してください。
税制改正で変わる控除額（`kyuyoMinDeduction` / `kyuyoMinThreshold` / `kisoDeduction` / `spouseIncomeLimitMan`）も `tax` 内に設定できます。

### 1-7. その他の設定ブロック（`compare`・`kikin`・`gikai`・`sources`・`kanDescriptions`・`projectNotes`・`credits`）

| ブロック | 全項目と用途 |
|---|---|
| `compare` | `years`（決算年度配列）、`kinrinTitle` / `kinrinLead` / `kinrinDisclaimer`（`category: "designated"` / `"ward"` のときは政令市・特別区向けの補足が自動で末尾に付きます） / `kinrinWho` / `kinrinCodes`（近隣 6 桁コード辞書）、`ruijiTitle` / `ruijiTabLabel`（町・区の場合は「似た町と比べる」「似た区と比べる」等） / `ruijiLead` / `ruijiWho` / `ruijiGroup`（総務省類型名・全角ハイフン注意。`features.kikin` のみ ON の場合も必須） / `ruijiGroupDesc`（類型の説明文・必ず自地域の類型に合わせて書き換える） / `ruijiCodes`（類似団体辞書） / `ruijiCriteria`（選定基準の箇条書き） / `ruijiNote`（補足文）、`kenTitle` / `kenNote` / `kenExpectedCount`（県内市数の検算値・任意）、`hikakuDocUrl`（自分の fork の `docs/hikaku.md` URL）。※ `kinrinLead` / `kinrinWho` / `ruijiLead` / `ruijiWho` に団体数を書く場合は `kinrinCodes` / `ruijiCodes` の件数と揃えてください（不一致は `check.py` が NG にします。`kinrinWho` / `ruijiWho` は空文字にすると件数から自動表示されます） |
| `kikin` | `reserveProjectName`（歳出側の財政調整基金積立の事業名。無ければ空文字）、`joshoNote`（決算剰余金積立の補足文） |
| `hojo` | `methodNote`（補助金タブに表示する抽出方法の説明文。`features.hojo: true` の実データ版では必須） |
| `gikai` | `label`（会議録システム名）、`url`（会議録トップ URL）、`sinceYear` / `sinceLabel`（検索開始年）、`minuteUrlTemplate`（発言リンク URL テンプレート。`{cid}` `{sid}` `{mid}` を埋め込める）、`methodNote`（議会言及の集計方法の説明文。`features.gikai: true` の実データ版では必須） |
| `projectsLead` | 事業一覧タブ冒頭の説明文を独自に上書きしたい場合に指定（省略時は中立な既定文を表示） |
| `tax`（補足） | `taxName`（市民税／町民税／特別区民税）、`prefTaxName`（県民税／都民税／道民税／府民税）、`incomeYearLabel`（前年名、例：`令和7年`）、`sourceNote`（説明と出典タブに出る税率・級地の注記） |
| `sources` | `[{label, url, note, role?, feature?}]` の配列。「説明と出典」タブに表示される出典一覧。**予算書の出典には `"role": "budget"` を必ず付け、`url` に公式ページの `https://` URL を設定**してください（`--release` で必須）。`"feature": "kikin"` や `"feature": ["kinrin", "ruiji"]` を付けると、対応する機能がすべて OFF のときに自動で非表示になります |
| `kanDescriptions` | `{ "市民費": "市民生活・コミュニティ支援など。", "住宅都市費": "都市計画・市営住宅・公園整備など。", "道路下水道費": "道路・橋梁・下水道の整備・維持など。" }` のように、政令市など自治体独自の款名に対する説明文を追加・上書き可能（サンキー図右パネルに反映） |
| `kanShortDescriptions` | `{ "市民費": "市民生活・コミュニティ", ... }` のように、「わたしの税金」「図の読み方」で使う短い款説明を追加・上書き可能（省略時は既定の短い説明または `kanDescriptions` を使用） |
| `projectNotes` | `{ "事業名": [{ "b": "見出し：" }, "本文", { "t": "リンク文字", "u": "URL" }] }` 形式で、事業一覧の折りたたみ注記を追加可能 |
| `credits` | `upstreamName` / `upstreamUrl`（本家リポジトリへの帰属リンク）、`templateName` / `templateUrl`（汎用テンプレートへのリンク）、`references`（独自に参考にしたサイトがあれば記載。既定は空文字） |

---

## 2. データスキーマ一覧と最小スタート手順（`data/*.json`）

すべての金額単位は **千円** です（`compare.json` の 1 人あたり指標のみ **円**）。

### まずは最小構成（款・項だけ）から始める場合

最初から全事業一覧や補助金一覧を PDF から抽出する必要はありません。まず次の手順で**サンキー図・前年度との違い・わたしの税金**を動かし、続けて総務省比較・基金タブを追加します（予算書 PDF や変換した中間 HTML/TXT は、誤コミット防止のため `.gitignore` 済みの `work/` フォルダに置いてください）：

1. Python 仮想環境を有効にして `openpyxl` を入れる（すでに `.venv` がある場合は 1 行目を飛ばして有効化のみ）：
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate   # Windows Git Bash は source .venv/Scripts/activate
   pip install openpyxl
   ```
2. `site.config.json` で `"isSample": false`, `"projectsMode": "none"`, `"features": { "hojo": false, "gikai": false, "prevKessan": false, "kinrin": false, "ruiji": false, "kikin": false, "kenCompare": false, "choki": false, "zeikin": true }` にし、自治体名・コード・呼び方・総額・運営者名・免責文・配色・リポジトリ URL・出典 URL・税率/級地を自地域向けに書き換える（まずは比較・基金タブを OFF にして予算本体だけ通すのが一番確実です）
3. 使わない機能のサンプルファイルを、**JSON と CSV の両方とも**削除する（あとで自地域のデータを用意したら再作成。消し忘れは `check.py` が NG にする）
   - 事業一覧・補助金・議会：`data/projects.json`, `data/projects.csv`, `data/kessan_prev.csv`, `data/hojo.json`, `data/gikai.json`
   - 検算の参照用：`tools/ref/kessan_card.json`, `tools/ref/josho_tsumitate.json`
   - 比較・基金タブをまだ使わない間：`data/compare.json`, `data/compare.csv`, `data/choki.json`
4. 予算書の「事項別明細書 総括表（数ページ）」から `rev_kan.json`, `exp_kan.json` を作成し、第 1 表から `rev_kou.json`, `exp_kou.json`、繰入金明細から `rev_kikin.json`、人口ページから `population.json` を作成
   - ※ サンプルの `data/*.json` を直接書き換えて作る場合は、各行に含まれている **`"isSample": true` を必ず削除**してください（残っていると `check.py` がサンプル混入として NG にします）。
5. `og.png` を自地域向けの画像に差し替える（作り方は「[og.png の作り方](#ogpng-の作り方)」）
6. 同期・検算・公開前検算をこの順に通す（作業途中で数値検算だけ先に確かめたいときは `python3 tools/check.py --draft` が使えます）：
   ```bash
   python3 tools/build_site.py
   python3 tools/check.py             # 検算結果を画面に反映する
   python3 tools/check.py --release   # 公開前の最終確認（何も書き込まない）
   ```
7. ここまで通ったら、次に `features.kinrin` / `ruiji` / `kikin` / `choki` を `true` にし、`compare` ブロック（`years`, `kinrinTitle`, `kinrinCodes`, `kinrinLead`/`kinrinWho`, `ruijiTitle`, `ruijiTabLabel`, `ruijiCodes`, `ruijiGroup`, `ruijiGroupDesc`, `ruijiCriteria`, `ruijiLead`/`ruijiWho`）と `docs/hikaku.md` を自地域向けに書き換えてから、生成・同期・検算をこの順に実行する：
   ```bash
   python3 tools/build_compare.py
   python3 tools/build_choki.py
   python3 tools/build_site.py
   python3 tools/check.py
   python3 tools/check.py --release
   ```
8. 余裕ができたら `projectsMode` を `"excerpt"`（主要事業抜粋）や `"all"`（全事業）に拡張する

> [!TIP]
> **Excel や Google スプレッドシートで表を作って JSON に変換したい場合**：
> `data/*.csv`（見出し行はそのまま）を表計算ソフトで編集して CSV 保存し、**`build_site.py` より先に必ず** `python3 tools/build_data.py --from-csv` を実行すると、`data/*.json` を一括生成できます（カンマ付き数値や日本語版 Excel の Shift_JIS 形式にも対応しています）。先に `build_site.py` を実行すると、現在の JSON で CSV が上書きされるため順番に注意してください。

### `data/rev_kan.json`（歳入・款別）
```json
[
  {"no": 1, "kan": "市税", "amount": 7800000, "prev": 7650000, "group": "市税"}
]
```
- `group` はサンキー図の左列ラベル。`site.config.json` の `taxName` / `prefGrantName` / `bondName` および `地方交付税`, `地方消費税交付金`, `譲与税・各種交付金`, `国庫支出金`, `基金の取り崩しなど`, `その他の収入` に揃える。
- **廃款・名称変更の注意**：前年度にだけ存在し今年度は 0 円になった款（例：廃止された交付金や名称変更前の款）がある場合は、`amount: 0, prev: <前年度額>` の行を入れないと「前年度総額の合計」検算が一致しません。

> [!NOTE]
> **財源 4 区分の検算が合わない場合**：
> - 目的税（都市計画税等）を特定財源（その他）に充てている自治体では、`site.config.json` の `municipality.taxToOtherThousand` にその充当額（千円）を設定してください。
> - 歳出側の「国県支出金」が歳入の国庫支出金＋県支出金より多い場合は、交通安全対策特別交付金などを国県支出金に数えている可能性があります。予算書で確認できたら、その額（千円）を `municipality.koufukinToKenkokuThousand` に設定してください。
> - いずれも**予算書で根拠を確認できた額だけ**を入れてください。検算を通すために差額を入れてはいけません。

### `data/rev_kou.json`（歳入・項別）
```json
[
  {"kan": "市税", "kou": "市民税", "amount": 3400000}
]
```

### `data/rev_kikin.json`（繰入金の内訳）
```json
[
  {"fund": "財政調整基金", "type": "zaicho", "amount": 1500000, "prev": 1400000},
  {"fund": "減債基金", "amount": 200000, "prev": 150000, "ippan": 100000}
]
```
- 合計が `rev_kan.json` の `繰入金` と一致すること（全行に `prev` を入れた場合は前年度合計も一致すること。前年度に繰入があり今年度 0 円になった基金は `"amount": 0` の行として残してください）。
- 財政調整基金の行には `"type": "zaicho"` を付けてください（予算書上の名称が「財政調整基金繰入金」などの場合でも、サンキー図で一般財源として正しく集計されます）。
- 特別会計繰入金・公営企業会計繰入金など**基金以外の他会計からの繰入**がある場合は `"type": "kaikei"` を付けてください（画面上で「基金取り崩しの小計」と「繰入金の合計」が分かれて表示されます）。
- 財政調整基金以外の基金（減債基金や特定目的基金など）の一部・全額を**一般財源に充てている自治体**では、該当行に `"ippan": <一般財源充当額（千円）>` を設定してください（`ippan` がある行はその値が優先され、残額が特定財源に振り分けられます）。

### `data/exp_kan.json`（歳出・款別）
```json
[
  {
    "no": 3, "kan": "民生費", "amount": 9600000, "prev": 9200000,
    "kenkoku": 4500000, "chihousai": 100000, "sonota": 300000, "ippan": 4700000,
    "group": "民生費"
  }
]
```
- 各行で `kenkoku + chihousai + sonota + ippan == amount` であること。
- 金額の小さい款（労働費・災害復旧費・諸支出金・予備費など）は `group` を `"その他の款"` にまとめ、**12〜13 区分以内**を目安にするとサンキー図が見やすくなります（15 款以上の政令市でも自動で図を縦に広げますが、まとめると視認性が上がります）。
- 自治体独自の款名（例：`福祉費`・`健康医療費` など）がある場合は、`site.config.json` の `kanDescriptions`（サンキー図の解説用、短い説明にも自動流用されます）に説明を追記してください（短い説明を別にしたい場合は `kanShortDescriptions` も設定可）。`kanDescriptions` に未登録の款があると `check.py` が警告（WARN）を出します。

### `data/exp_kou.json`（歳出・項別）
```json
[
  {"kan": "民生費", "kou": "児童福祉費", "amount": 3300000}
]
```

### `data/projects.json`（事業一覧）
```json
[
  {
    "id": "P001", "kan": "教育費", "kou": "教育総務費",
    "name": "中央小学校長寿命化改修事業", "amount": 1450000, "page": 120,
    "prev_budget": 850000, "prev_kessan": 830000, "prev_page": 100
  }
]
```
- 項ごとの合計が `exp_kou.json` と一致し、全件合計が予算総額と一致すること。
- `projectsMode: "excerpt"`（抜粋）の場合は、款・項の名前が `exp_kou.json` にあり、項ごとの合計が項の額を超えないこと。
- 直すのは `projects.json` だけでよい。`projects.csv` と `kessan_prev.csv` は `build_site.py` が作り直す。
- 前年度予算・決算が取得できない事業は `prev_budget` / `prev_kessan` / `prev_page` を `null` にする（新規事業で前年度額がない場合は `prev_budget: 0`）。`prev_budget` が 1 割超 `null` の場合は `check.py` が警告（WARN）を出す。全件に `prev_budget` を設定した場合は、款ごとの前年度合計が `exp_kan.json` の `prev` と一致するかも自動検算される。
- 廃止・統合などで前年度にだけ存在し今年度にない目・事業がある場合は、`amount: 0`・`prev_budget` に前年度額を入れた行を追加すると、`projectsMode: "all"` でも款の前年度合計と一致する。

### `data/population.json`（人口）
```json
[
  {"date": "2026-04-01", "population": 50000, "basis": "住民基本台帳（○○市）"}
]
```
- 複数行ある場合は、`date` が最も新しい行が 1 人あたり計算に使われます。

### `data/hojo.json`（補助金一覧・任意）
```json
[
  {"name": "住宅用太陽光・蓄電池導入補助金", "proj": "脱炭素推進事業", "amount": 420000, "page": 69}
]
```

### `data/gikai.json`（議会会議録での言及・任意）
```json
{
  "P001": {
    "q": "検索語", "n": 14,
    "hits": [{"when": "令和8年3月定例会 3月5日", "who": "教育部長", "cid": 142, "sid": 2, "mid": 74}]
  }
}
```

### `tools/ref/kessan_card.json`（決算カードとの突き合わせ・任意）
総務省「市町村決算カード」から、年度ごとに次の 10 項目を転記します（金額は千円）。
```json
{
  "_meta": {"code": "992011"},
  "R6": {
    "財政力指数": 0.66, "経常収支比率": 92.1, "実質公債費比率": 6.9,
    "標準財政規模": 14800000, "財調": 4200000, "減債": 1150000, "特定目的": 3200000,
    "地方債現在高": 20019000, "単年度収支": -30000, "実質単年度収支": -250000
  }
}
```

### `tools/ref/josho_tsumitate.json`（決算剰余金の積み立て・任意）
前年度の決算剰余金から財政調整基金に積み立てた額（千円）を、**積み立てた年度**をキーにして書きます。
`kessan` は剰余金が出た決算年度、`src` は根拠資料です。
```json
{
  "_code": "992011",
  "R6": {"amount": 400000, "kessan": "R5", "src": "令和6年9月定例会 決算資料"}
}
```

### 2-1. 予算書 PDF から `data/*.json` を作る手順（読み取り → JSON 化 → 項ごとの照合）

予算書 PDF のレイアウトは自治体ごとに大きく異なります。次の順に進めると、手戻りを最小限に抑えられます。

1. **作業フォルダ `work/` に PDF を置く**（`.gitignore` 済みのため誤コミットされません）
   ```bash
   mkdir -p work
   # 予算書 PDF を work/budget.pdf に配置し、ページ数と目次を確認
   pdfinfo work/budget.pdf
   pdftotext -layout -f 1 -l 30 work/budget.pdf work/toc.txt
   ```
2. **まず総括表（款・項・繰入金）だけ JSON 化する**
   - 予算書前半の「第1表 歳入歳出予算（款・項）」と「事項別明細書 総括表（歳入・歳出・財源内訳）」は通常 5〜15 ページ程度です。
   - `pdftotext -layout` でテキスト化するか、`pdfplumber` で表を抽出し、`rev_kan.json`, `rev_kou.json`, `exp_kan.json`, `exp_kou.json`, `rev_kikin.json` を作成します（数が多い事業一覧より先に、ここだけで `projectsMode: "none"` にして検算を通すのがおすすめです）。
3. **事業一覧・補助金・前年度決算・議会言及を必要に応じて追加する（上級者向け・小諸市レイアウト参考スクリプト）**
   - `tools/` には本家（小諸市）の帳票レイアウトや外部検索ツールを前提にした参考スクリプトが置いてあります。新しい地域はまず `projectsMode: "none"`・`features.gikai: false` で立ち上げ、必要に応じて対象自治体の PDF 座標・記号に合わせて調整してください。
     - `tools/extract_projects.py`: 事項別明細書 PDF から事業を抽出し、`projects.json` 形式（`id`, `kan`, `kou`, `name`, `amount`, `page`）で標準出力へ書き出します（標準エラー出力に款・項ごとの小計も出ます。`◎` 記号・x 座標 590/770 は小諸市向け前提）。
     - `tools/build_hojo.py`: 予算書の説明欄から補助金・助成金・交付金を抽出して `data/hojo.json` を作る参考スクリプト（款名の正規表現は対象自治体に合わせて調整が必要）。
     - `tools/build_kessan.py`: 前年度予算書・成果説明書から `projects.json` に `prev_budget` / `prev_kessan` / `prev_page` を突き合わせる参考スクリプト。
     - `tools/build_gikai.py`: 外部の会議録検索ツール（環境変数 `GIKAI_SEARCH_TOOL`）と連携して `data/gikai.json` を作る上級者向け参考スクリプト（外部ツールがない場合は `features.gikai: false` にしてください）。
   - 全事業を抽出しきれない自治体では、`site.config.json` の `projectsMode` を `"excerpt"`（主要事業のみ抜粋）にすれば、総額一致ではなく「各項の額を超えないこと」で検算できます。
4. **項ごとの合計を検算で照合する**
   ```bash
   python3 tools/build_site.py
   python3 tools/check.py
   ```
   - `歳出の項ごとに、事業の合計＝項の額` や `サンキー図の財源4区分の流入合計＝歳出側の財源内訳合計` が `NG` になったら、該当の款・項だけ予算書 PDF と突き合わせて漏れ・二重計上を修正します。

---

## 3. 総務省データから比較・長期推移を自動生成する

`site.config.json` に `municipality.code`, `municipality.prefCode`, `compare.kinrinCodes`, `compare.ruijiCodes`, `compare.ruijiGroup` を設定すれば、総務省の公開 Excel から比較データを自動生成できます。

```bash
# Python 仮想環境を有効にして openpyxl を入れる（すでに .venv がある場合は 1 行目を飛ばす）
python3 -m venv .venv
source .venv/bin/activate   # Windows Git Bash は source .venv/Scripts/activate
pip install openpyxl

# 近隣・類似・県内比較データ（data/compare.json / .csv）を生成して index.html に埋め込む
python3 tools/build_compare.py

# 長期推移（data/choki.json）を生成して index.html に埋め込む
# ※ H25〜H28 の .xls 変換に LibreOffice（soffice）が必要。無くても H29〜R6（町村は R2〜R6）で生成可能
python3 tools/build_choki.py
```

ダウンロードした総務省の xlsx（初回は約 50 ファイル・1 分前後かかります）は `tools/.cache/` にキャッシュされます（`.gitignore` 済み）。

> [!NOTE]
> **政令指定都市の場合**：総務省「市町村別決算状況調」では政令指定都市は「都市」の表に含まれ、類似団体区分は `"政令指定都市"` として登録されています。`site.config.json` の `compare.ruijiGroup` に `"政令指定都市"`、`compare.ruijiCodes` に他の政令指定都市を指定すれば、そのまま動作します。また、政令指定都市は都道府県業務の一部や県費負担教職員の給与を市が担っているため、近隣・県内比較では一般市と比べて 1 人あたりの歳出・教育費・職員数が大きく出る傾向がある点に留意してください（`compare.kinrinDisclaimer` にも補足しておくと親切です）。

---

> [!NOTE]
> **新年度の決算データが公表されたときの更新方法**：総務省「市町村別決算状況調」に新しい年度（例：`R7`）が公開されたら、`tools/ref/soumu_files.json` の `kessan`・`ruiji_list`・`age` に新年度のファイル ID を追加し、`site.config.json` の `compare.years` を更新してから `build_compare.py`・`build_choki.py`・`build_site.py`・`check.py`・`check.py --release` を順に実行します。
> - **ファイル ID の調べ方**：総務省の決算状況調・類似団体一覧・年齢階級別人口ページで、対象 Excel のリンク URL をコピーすると `https://www.soumu.go.jp/main_content/<9桁の数字>.xlsx` の形になっています。この 9 桁の数字がファイル ID です（配布元テンプレート側でも毎年度更新予定のため、セクション 6 の手順で `template/main` から取り込むこともできます）。
> - **`soumu_files.json` の `kessan` 配列（5 表の順）**：`[0]` 概況、`[1]` 歳入、`[2]` 目的別歳出、`[3]` 性質別歳出、`[4]` 積立金・地方債現在高

### 更新時期の目安

基本は**年 2 回（4〜5 月と 8〜9 月）**です。余力があれば、前年度の決算が出る秋以降にもう 1 回更新します。AI エージェントに頼むときの文は [update-guide.md](update-guide.md) にあります。

| 時期 | 更新するもの | 新しくする資料 |
|---|---|---|
| 4〜5 月 | 予算（お金の流れ・前年度との違い・事業一覧・補助金）、「基金と財政」の今年度の予定 | 新年度の当初予算書 |
| 4〜5 月（遅くとも 6 月の納税通知の前） | わたしの税金 | 新年度の税制 |
| 4〜5 月 | 近隣と比べる、「基金と財政」の決算部分（都道府県は「似た県と比べる」も） | 決算状況調（都道府県は 2 月、市町村は 3 月に公表）、都道府県財政指数表（3 月に公表） |
| 8〜9 月 | 似た市と比べる（市区町村）、高齢化率 | 類似団体別市町村財政指数表（8 月に公表）、住民基本台帳の年齢階級別人口（7〜8 月に公表） |
| 9〜12 月（任意） | 事業一覧の前年度決算 | 自治体の決算書・成果説明書 |
| 会議録の公開後（任意） | 事業一覧の議会での言及 | 会議録 |

- 公表月は、総務省「[地方財政状況調査関係資料](https://www.soumu.go.jp/iken/jokyo_chousa_shiryo.html)」の令和 5・6 年度決算分の実績などによる目安です。自治体の資料が出る時期は団体ごとに違うため、地元の日程に合わせてください。
- 市区町村版を春に更新すると、類似団体の区分と高齢化率は、登録済みの最も新しい表で代用されます（`build_compare.py` が警告を出します）。8 月ごろに新しい表が出たら、ファイル ID を追加して作り直してください。
- 当初予算を見せるサイトなので、補正予算の反映は不要です。議決の前に公開するときは「予算案」と明記してください。
- 数字の誤りは、時期を待たずに直してください。
- 「説明と出典」タブの「資料が出る時期」は、使っている機能に合わせて自動で表示されます。年度を書いていないので、毎年の書き換えは不要です。

### 翌年度の予算に更新するとき

`prev` / `prev_*` は「今年度の 1 つ前の年度」を指します。**持つのは常に 1 年分だけ**で、過去の年度は積み上がりません。更新時は中身を次のように入れ替えます（項目名は変えません）。

1. 更新前の版を残す：`git tag fy2026` のように年度のタグを付けてコミットを記録しておく（上書きした年度は、このタグから見られる）
2. `site.config.json` の `fiscalYear` / `fiscalYearShort` / `prevFiscalYear` / `prevFiscalYearShort`、`budgetTotalThousand` / `prevBudgetTotalThousand`、出典・説明文・税の年度表記を 1 年進める（令和 9 年度以降は税制改正に合わせて `tax.kyuyoMinDeduction`（例：`740000`）・`tax.kyuyoMinThreshold`（例：`2200000`）・`tax.spouseIncomeLimitMan`（例：`136`）の 3 項目を必ず更新する）
3. `data/*.json` を新しい予算書から作り直す。`amount` は新年度、`prev` は**新しい予算書に載っている前年度の額**を使う（款の組み替えがあるため、去年の `amount` をそのまま移さない）
4. 事業一覧の `prev_budget` / `prev_kessan` / `prev_page` を前年度の予算書・成果説明書から入れ直す。決算がまだ公表されていなければ `prev_kessan` と `prev_page` は `null` にし、公表後に追記する
5. `og.png` を作り直し、「4. 検算と反映」を実行する

総務省データの比較・長期推移（`compare.json` / `choki.json`）は `R5`・`R6` のように年度をキーにしているので、こちらは年度を足していけます。

## 4. 検算と反映（必須）

データを更新したら、必ず次の順に実行します。

```bash
python3 tools/build_site.py         # 設定とデータを index.html に反映
python3 tools/check.py              # 検算し、結果を「説明と出典」タブに反映
python3 tools/check.py --release    # 公開前の最終確認（isSample: true やプレースホルダー残存、古い検算結果を NG にする）
```

`--release` は何も書き込みません。2 行目を飛ばすと、画面に載る検算結果が古いままになるため NG になります。

- `tools/ref/kessan_card.json`（総務省「市町村決算カード」から転記）を置くと、決算状況調との 50 項目突き合わせ検算が自動で走ります（カード上で `－` の項目は `0` と記入。総務省の資料どうしで公表値に差がある項目がある場合は、該当年度内に `"_ignore": {"実質公債費比率": "総務省資料間の公表差のため除外"}` のように理由付きで除外可能）。
- `tools/ref/josho_tsumitate.json`（決算剰余金の財調積立額）を置くと、財政調整基金の年度末残高増減の検算が自動で走ります。
- これらの参照ファイルをまだ用意していない場合は、削除すると予算・基金合計の基本検算のみが実行されます。

### og.png の作り方

SNS でシェアしたときに出る画像です。`--release` はサンプル画像のままだと NG になるので、公開前検算の前に差し替えます。

1. `python3 -m http.server 8000` を起動し、http://localhost:8000/tools/og_maker.html を開く
2. `site.config.json` の自治体名・年度・配色で作られた画像を確認し、「og.png を保存する」を押す
3. 保存した画像をリポジトリ直下の `og.png` に上書きする

自分で用意した画像を使う場合は、1280×670 の PNG にしてください。

---

## 5. コミット・push して GitHub Pages で公開する

検算（`python3 tools/check.py --release`）とローカル表示の確認が終わったら、変更を自分の fork へ push します（作業途中のバックアップ push は別ブランチで行い、`main` へは `--release` 通過後に反映すると CI エラーを避けられます）。

```bash
git status
git add .
git commit -m "<自治体名>の令和8年度予算データを反映"
git push origin main
```

続けて GitHub Actions と GitHub Pages を有効にして公開します：

1. 自分の fork リポジトリ（`https://github.com/<アカウント>/budget-navi-<地域>`）を開く
2. **Actions** タブを開き、「I understand my workflows, go ahead and enable them」を押してワークフローを有効にする（fork 直後は初期状態で無効になっています）
3. **Settings** → **Pages** を開く
4. **Build and deployment** の Source を **GitHub Actions** に設定する（推奨）
   - 同梱の `.github/workflows/pages.yml` が `python3 tools/check.py --release` を実行し、**全項目 OK のときだけ**公開します（検算 NG のデータが誤って公開されるのを防げます）。
   - ※ **Deploy from a branch**（`main` / `/ (root)`）は検算結果にかかわらず公開されてしまうため**非推奨**です。必ず **GitHub Actions** を使用してください。
5. **初回公開の実行**：Actions を有効化する前に push していた場合、ワークフローは自動では走りません。**Actions** タブ → 左の「**検算して GitHub Pages に公開**」→ 右の「**Run workflow**」→「**Run workflow**」を押して初回デプロイを開始します（2 回目以降は `main` への push で自動実行されます）。
6. 数分で `https://<アカウント>.github.io/budget-navi-<地域>/` が公開されます（独自ドメインを使う場合のみ `site.config.json` の `site.url` / `site.ogImage` を更新して再ビルド・push してください）

---

## 6. テンプレートの更新を取り込む

```bash
git fetch template main
git log main..template/main --oneline
# 必要な修正だけ cherry-pick で取り込むのが安全です
git cherry-pick <コミットハッシュ>
```

衝突（CONFLICT）が出た場合は、`git status` で衝突ファイルを確認し、下の表に従って解消してから `git cherry-pick --continue` を実行します。

| 衝突したファイル | 採用する側 | コマンド例 |
|---|---|---|
| `index.html`・`tools/`（`tools/ref/` の自地域ファイルを除く）・`.github/` | **テンプレート側（`--theirs`）**（※ `index.html` を独自編集している場合は先に控えておく） | `git checkout --theirs index.html && git add index.html` |
| `README.md`・`site.config.json`・`data/`・`docs/hikaku.md`・`tools/ref/kessan_card.json`・`tools/ref/josho_tsumitate.json` | **自地域版（`--ours`）** | `git checkout --ours README.md && git add README.md` |
| 自地域版で削除したファイル（使わない機能の `data/*.json` や `tools/ref/` など） | **削除のままにする（`git rm`）** | `git rm data/hojo.json` |

取り込み後、`site.config.json` と `data/*.json` から `index.html` を再同期し、検算を通してコミットします。

```bash
python3 tools/build_site.py && python3 tools/check.py && python3 tools/check.py --release
git add index.html data/
git commit -m "テンプレート更新を取り込み・再同期"
```

---

## 7. リリース前チェックリスト

### 設定・コンプライアンス
- [ ] `LICENSE` の元の著作権表示（`Copyright (c) 2026 Yuji Yamada`・MIT License 本文）と `NOTICE` を削除していない（自地域の変更点を `NOTICE` に追記するのは可）
- [ ] `site.config.json` の `isSample` を `false` にし、「サンプル市」やプレースホルダー文言が残っていない
- [ ] 非公式である旨（自治体の公式サイトではなく、原著作者や特定政党の公認プロジェクトでもないこと）が伝わる表記になっている
- [ ] 運営者名と、必要な立場開示（議員・会派・後援会等）を記載した
- [ ] `site.repoUrl` / `site.issuesUrl` が自分の公開リポジトリを指している
- [ ] `sources` に自治体公式サイト・総務省統計の正確な出典 URL を記載した
- [ ] カラーテーマ（`theme`）を自地域向けに調整した
- [ ] `og.png`（1280×670）を自地域向けの画像に差し替えた
- [ ] `README.md` をテンプレートの説明から自地域向けの説明に書き換えた（ライセンス節も自地域の公開資料の出典・利用条件に合わせて更新する）
- [ ] `docs/hikaku.md` に自地域の比較先選定理由を記録した（`ruiji: true` の場合）
- [ ] `tax` の税率（一般市 6% / 政令指定都市 8%）と級地（非課税基準）を公式サイトと照合した（`zeikin: true` の場合）

### データ・検算
- [ ] `tools/ref/` のサンプル用ファイル（架空サンプル市の値）を自地域の値に差し替えるか削除した
- [ ] 使わない機能のサンプルファイルを、JSON と CSV の両方とも削除した
- [ ] `python3 tools/build_site.py` と `python3 tools/check.py` がエラーなく完了する
- [ ] `python3 tools/check.py --release` の全項目が `OK`（終了コード 0）になる
- [ ] `grep -rn "サンプル市\|サンプル県" site.config.json data/ index.html` で残存がない

### 表示確認（PC・スマホ幅）
- [ ] `python3 -m http.server 8000` で開き、コンソールエラーが出ていない
- [ ] 「お金の流れ」のサンキー図で各ノードをクリックして右パネルの内訳が正しく出る
- [ ] 「前年度との違い」「事業一覧」「補助金」「わたしの税金」「近隣と比べる」「似た市と比べる」「基金と財政」「説明と出典」の各タブ（有効化したもの）が正しく表示される
- [ ] `features.*` で `false` にしたタブ・列が非表示になっている
- [ ] フッターに非公式文言と自分のリポジトリリンクが出ている
