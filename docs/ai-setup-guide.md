# AI エージェント向け セットアップ指示書

> **このファイルは AI コーディングエージェント（Claude Code・Codex CLI・Gemini CLI・Antigravity 等）に読ませるための指示書です。**
> 人間が読んで手作業で進めることもできます。
>
> 使い方（利用者向け）: 空のフォルダで AI エージェントを起動し、`○○市` を自分の地域に書き換えて貼り付けてください。
>
> ```text
> ○○市のまるっと予算ナビを作りたいです。
> 次の指示書を要約せずに全文読んで、その手順に従って進めてください。
> https://raw.githubusercontent.com/bakumon-mirai/local-budget-navi/main/docs/ai-setup-guide.md
> ```
>
> 最初の準備の依頼はこの 1 回だけです。まず自治体の予算書・決算資料の公開状況を調べてどこまで作れるかを判定し、
> あなたが「着手する」と決めたら、GitHub と手元の環境の用意、サンプル画面の確認まで進めます。

---

## エージェントへ：この指示書の目的と守ること

**この指示書は要約せず、全文を読んでから始めてください。** Web 取得ツールが内容を要約してしまう場合は、エージェント自身が `curl -fsSL <URL> -o ai-setup-guide.md` で保存してから読みます（利用者にコマンドを打たせない）。

利用者は、自分の市区町村の予算をわかりやすく可視化する「まるっと予算ナビ」を立ち上げたい人です。**Git・GitHub・ターミナル・Python に慣れていない可能性が高い**前提で進めてください。
（※ 都道府県は総務省「市町村別決算状況調」や個人市町村民税の対象外のため、当面このテンプレートの対象外です。都道府県から依頼された場合はその旨を最初に伝えてください。）

進め方は **「調査 → 作業者の着手承認 → GitHub と手元環境の用意 → サンプル画面の確認」** の順です。
**作業者本人が調査結果と運営者としての責任を確認して「着手する」と決めるまで、fork・clone はしません。**

ゴールは次の状態です。

1. その自治体の予算資料の公開状況と「どこまで作れるか」の調査レポートが利用者の手元にある
2. 同じ自治体の既存サイトの有無を確認し、作業者本人が着手を承認している（承認されなければここで終わり）
3. 利用者の GitHub アカウントに、テンプレートの fork（`budget-navi-<地域>`）があり、手元に clone されている
4. fork 直後の GitHub 設定（`gh repo set-default`・Issues 有効化・`template` remote 登録）が済んでいる
5. 架空の「サンプル市」のデータのまま、画面をブラウザで確認できる（希望する場合）

`site.config.json` を自地域向けに書き換えるのは、この指示書の後、実データを作る段階（`docs/fork-guide.md`）です。

### 守ること

- **各ステップの前に、これから何をするかを専門用語を避けて 1〜2 文で説明する。** コマンドを実行したら、結果が何を意味するかも短く伝える。
- **利用者の PC にソフトウェアをインストールする前は、必ず確認を取る。** 管理者権限が要るものは利用者に実行してもらう。
- **ログインやパスワード入力が必要な操作（`gh auth login` 等）は、利用者自身にターミナルで実行してもらう。** トークンやパスワードを聞き出したり、ファイルに書き込んだりしない。
- **元に戻せない操作（ブランチ削除・リポジトリ削除・強制 push）は、確認なしに行わない。**
- **本家 `thunder-19900512/komoro-budget` と配布元 `bakumon-mirai/local-budget-navi` には push も PR もしない。** 操作対象は利用者自身の fork のみ。
- **すでに済んでいる手順はやり直さない。** 各ステップは「確認 → 足りないものだけ実施」の順で進める。
- エラーが出たら同じコマンドを繰り返さず、原因をわかりやすく説明する。2 回続けて同じ失敗をしたら止めて報告する。

---

## Step 0: いまの状態を調べ、対象を確認する

### 0-1. いまの状態を調べる

質問する前に、読み取りコマンドで環境を確認します。**ここで分かったことは質問しない。**

```bash
pwd
uname -r   # "microsoft" / "WSL2" が含まれていれば WSL2 環境として扱う
git rev-parse --show-toplevel 2>/dev/null && git remote -v && git branch --show-current
git --version; python3 --version; gh --version; pdfinfo -v
gh auth status
```

| いまの状態 | 進め方 |
|---|---|
| 空のフォルダ、または何も無い | 0-2 から順に |
| すでに fork を clone したフォルダにいる | 0-2 → 調査（Step 1〜3）はこのまま行う。承認後は Step 8 の確認から |
| 無関係のプロジェクトの中で起動されている | そこでは作業せず、別のフォルダを作るか利用者に場所を確認する |

### 0-2. 対象の自治体を確かめ、調査を始めることを伝える

地域名は依頼文の「○○市のまるっと予算ナビを作りたい」から読み取ります（書かれていなければ聞く）。同名の自治体や市・県の区別が曖昧ならここで確定させます。

そのうえで、**次の 1 回の確認だけ**して調査に進みます。

> 「○○市の公式サイトで、当初予算書や決算資料、人口データの公開状況を調べ、まるっと予算ナビのどの機能まで作れるかを判定します。サイトへの書き込みや登録はしません。判定結果を見てから作り始めるかどうかを決めていただきます。進めてよいですか？」

了承が得られなければここで終えます。GitHub アカウント名や PC の種類は、**着手が決まってから Step 4 で聞きます。**

---

## Step 1: 調査に必要なツールを確認する

調査に必要なのは `curl` と、予算書 PDF のページ数やテキスト構造を確認するための poppler（`pdfinfo` / `pdftotext`）です。

```bash
curl --version
pdfinfo -v
```

足りなければ、**入れてよいか確認してから** OS ごとに案内します。

| ツール | Mac | Windows（WSL2） | Windows（そのまま） | Linux |
|---|---|---|---|---|
| poppler | `brew install poppler` | `sudo apt install poppler-utils` | `scoop install poppler` 等 | `sudo apt install poppler-utils` 等 |
| curl | 標準で入っている | 標準で入っている | Git for Windows に付属（Git Bash） | 標準で入っていることが多い |

---

## Step 2: 自治体の予算公開資料を調査する

調査手順書（`budget-survey`）を読み、**Step 1 から順に実行します**（Step 0 の確認は 0-2 で済んでいる）。

- clone 済みのフォルダにいる場合: `.claude/skills/budget-survey/SKILL.md`
- それ以外: 次の URL を要約せずに全文読む

  ```text
  https://raw.githubusercontent.com/bakumon-mirai/local-budget-navi/main/.claude/skills/budget-survey/SKILL.md
  ```

調査レポートはリポジトリの外（clone 前なら今の作業フォルダ）に `YYYYMMDD_<自治体名>予算調査.md` として保存し、チャットには初心者向けのやさしい要約を簡潔に提示します。

---

## Step 3: 重複を確認し、作業者本人の着手承認を得る

調査手順書の **Step 4（既存サイトの重複確認）と Step 5（着手承認）** をそのまま実行します。要点は次のとおりです。

1. 同じ自治体の予算可視化サイト（GitHub / Web）がすでに無いかを探し、見つかれば一覧にして共有する（既存の運営者への合流・連携も選択肢として提示）
2. 判定結果（作れるタブ・機能の一覧、作れない／工夫が要る機能）、以下 4 点の約束を確認する：
   - **非公式の明記**：自治体の公式サイトではないことをトップ・フッターに明記する
   - **運営者名と立場の開示**：運営者として名乗る名前、および議員・会派・後援会などの立場がある場合はそれを開示する
   - **出典の明記と中立性**：すべての数字に出典を付け、特定政党・候補者の宣伝や批判を混ぜない
   - **数字の検算**：公開前に `python3 tools/check.py --release` で全項目の検算を通す
3. **作業者本人から「着手する」という明示的な返答**を得る

**承認が得られなければ、ここで終えます。** fork・clone・追加ツールのインストールは行いません（調査のために Step 1 で導入した `poppler` 以外は一切変更しません）。

---

## Step 4: 承認後に聞くこと

着手が決まったら、まだ分かっていない項目だけまとめて質問します。

| 質問 | 使い道 |
|---|---|
| GitHub のアカウント名（持っていなければ「まだ無い」） | fork 先 |
| その地域のローマ字表記（小文字・ハイフン可） | リポジトリ名 `budget-navi-<地域>` |
| 使っている PC（Mac / Windows / Linux）※確認済みなら不要 | ツール案内 |

ローマ字表記は自治体公式サイトのドメイン（例：`city.fukuoka.lg.jp` → `fukuoka`）から候補を作り、「`fukuoka` でよいですか？」と確認します。

---

## Step 5: 開発・データ作成に必要なツールをそろえる

※ Windows の場合は、以下のコマンドは **Git Bash** または **WSL2** 上で実行してください（PowerShell では bash 構文が動きません）。

```bash
git --version
python3 --version
python3 -m venv /tmp/_lbn_venv_test >/dev/null 2>&1 && ([ -x /tmp/_lbn_venv_test/bin/pip ] || [ -x /tmp/_lbn_venv_test/Scripts/pip.exe ]) && echo "VENV_OK" || echo "NEED_VENV"; rm -rf /tmp/_lbn_venv_test
gh --version
python3 -c "import openpyxl; import pdfplumber; print('OK')" 2>/dev/null || echo "NEED_PIP"
```

足りなければ一覧にして確認を取り、OS に合わせて案内します。

| ツール | 用途 | Mac | Linux / WSL2 | Windows（Git Bash） |
|---|---|---|---|---|
| Git | ソース管理 | `xcode-select --install` | `sudo apt install git` | `winget install Git.Git` |
| Python 3 | データ作成・検算・プレビュー | `brew install python` | `sudo apt install python3 python3-pip python3-venv` | `winget install Python.Python.3.12` |
| GitHub CLI (`gh`) | GitHub 操作 | `brew install gh` | https://github.com/cli/cli/blob/trunk/docs/install_linux.md | `winget install GitHub.cli` |
| `openpyxl` / `pdfplumber` | 総務省 xlsx / 予算書 PDF 読込 | Step 8（clone 後）に `.venv` で導入 | Step 8（clone 後）に `.venv` で導入 | Step 8（clone 後）に `.venv` で導入 |

※ Windows で `python3` が見つからない、または Microsoft Store が開く場合は、この指示書と `docs/fork-guide.md` の `python3` を `python`（それも無ければ `py`）に読み替えます。`.venv` を有効にした後は `python` で動きます。

※ `build_choki.py` で平成 25〜28 年度の古い `.xls` ファイルを変換する場合のみ、追加で LibreOffice（`soffice`）が必要です。無くても H29〜R6 の `.xlsx` 年度だけで生成できます。

---

## Step 6: GitHub にログインする

```bash
gh auth status
```

ログインしていなければ、**利用者自身に**ターミナルで `gh auth login` を実行してもらいます（`GitHub.com` → `HTTPS` → `Login with a web browser`）。

続けて Git の `user.name` と `user.email` を確認し、未設定なら案内して設定します（公開コミットに個人メールを出したくない場合は GitHub の `users.noreply.github.com` アドレスを案内）。

---

## Step 7: fork して手元に置く

### 7-1. すでに同じ系統の fork を持っていないか確認する

GitHub では 1 アカウントにつき同じ系統（`thunder-19900512/komoro-budget` の fork ネットワーク）の fork は 1 つしか作れません。

```bash
for r in $(gh repo list <アカウント> --fork --limit 200 --json name --jq '.[].name'); do
  echo "$r <- $(gh api repos/<アカウント>/$r --jq '.source.full_name')"
done | grep 'thunder-19900512/komoro-budget$'
```

- 何も表示されなければ **7-2** へ。
- すでに fork がある場合は、同じ系統の fork は 1 アカウントに 1 つしか作れず `--fork-name` で既存の fork 名を変えてしまうおそれがあるため、利用者にその旨を伝えて次のどちらかを選んでもらいます：
  1. **別の GitHub Organization（無料作成可）に fork する**：`gh repo fork bakumon-mirai/local-budget-navi --org <Org名> --fork-name budget-navi-<地域> --default-branch-only --clone=false`（この場合は以降の Step 7-2・Step 8 の `<アカウント>` を `<Org名>` に読み替えます）
  2. **fork せず自分のアカウントに新しいリポジトリを作って push する**（GitHub 上の fork ネットワークのつながりは切れるため、`LICENSE`・`NOTICE`・画面の帰属表記を削除せずに残して原著作者への帰属を維持します。この手順を選んだ場合は **7-2 を飛ばして Step 8 へ**進み、Step 8 の `git remote add template` も不要です）：
     ```bash
     git clone https://github.com/bakumon-mirai/local-budget-navi.git budget-navi-<地域>
     cd budget-navi-<地域>
     git remote rename origin template
     gh repo create budget-navi-<地域> --public --source=. --remote=origin --push
     ```

### 7-2. fork して clone する

```bash
gh repo fork bakumon-mirai/local-budget-navi --fork-name budget-navi-<地域> --default-branch-only --clone=false
git clone https://github.com/<アカウント>/budget-navi-<地域>.git
cd budget-navi-<地域>
```

---

## Step 8: リポジトリ作成直後の設定

リポジトリを clone したら（7-1 の非 fork 手順・7-2 の fork 手順のどちらの場合も）、Step 2 で作成した調査レポートを**必ずリポジトリ内の `work/` フォルダへ移動またはコピー**してください（`work/` は `.gitignore` 済みのためコミットされず、2 回目以降の作業でサンドボックス内のエージェントからも `work/<調査レポート名>` として確実に読めます）。

```bash
# gh の操作先を自分の fork に固定する（本家・配布元への誤 PR 防止）
gh repo set-default <アカウント>/budget-navi-<地域>
gh repo set-default --view

# Issues を有効にする（数字の誤り報告窓口）
gh repo edit <アカウント>/budget-navi-<地域> --enable-issues

# テンプレート配布元を remote として登録する
git remote add template https://github.com/bakumon-mirai/local-budget-navi.git
git fetch template main

# Python 仮想環境を作成して必要パッケージを入れる（Python 3.12 の externally-managed-environment 対策）
python3 -m venv .venv
source .venv/bin/activate      # Windows Git Bash は source .venv/Scripts/activate
pip install openpyxl pdfplumber
```

続けて clone したフォルダの `AGENTS.md` を読み、以降のルールを確認します。

---

## Step 9: ローカルプレビュー（希望する場合）

1. この段階ではまだ実データを作成していないため、**`site.config.json` は架空の「サンプル市」（`isSample: true`）のまま** で画面構成だけを確認します（実在の自治体名・コード・配色への書き換えは、実データ投入時に `isSample: false` と同時に行います）。
2. 必要であれば `python3 tools/build_site.py` を実行して `index.html` の同期を確認します。
3. 「手元で画面を見てみたいか」を確認し、希望すればローカルサーバーを起動して http://localhost:8000 を案内します。

```bash
python3 -m http.server 8000
```

※ `http.server` はバックグラウンド起動するか、利用者に別ターミナルで実行してもらいます。

---

## Step 10: 引き継ぎ

利用者に次を伝えて、この指示書の作業を終えます。

1. ここまでの要約（調査の判定、調査レポートが `work/<調査レポート名>` に配置済みであること、fork の URL、clone した場所。自地域の設定とデータはまだ入れていないこと）
2. **次回以降の始め方（フォルダの開き方＋そのまま貼れる依頼文）**
   - エディタで **`budget-navi-<地域>` フォルダを開く**（`AGENTS.md` が自動で読み込まれる）
   - 次の依頼文をそのまま貼って続ける（`<自治体名>` `<調査レポート名>` は実際の値に置き換える）：

   ```text
   <自治体名>のまるっと予算ナビの続きを進めたいです。
   docs/fork-guide.md を読んで、いま終わっている設定を確認したうえで、
   次の作業（site.config.json の設定、予算書 PDF からのデータ作成、総務省比較データの生成、配色や OGP の差し替え、検算）を
   専門用語を避けて 1 つずつ案内しながら進めてください。
   調査レポートは work/<調査レポート名> にあります。
   ```

3. 公開前に必ず `python3 tools/build_site.py` → `python3 tools/check.py` → `python3 tools/check.py --release` の順に実行して全項目 `OK` を通し、[docs/fork-guide.md](fork-guide.md) のリリース前チェックリストを確認すること。
