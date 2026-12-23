# まるっと予算ナビ＠大分市

大分市の令和8年度一般会計当初予算（2,232.6億円）が「どこから入り、何に使われるか」を、サンキー図・事業一覧・補助金一覧・市民税シミュレーター・近隣／類似自治体との決算比較・基金と財政指標で可視化する非公式ページです。

> [!NOTE]
> このサイトは大分市の公式サイトではありません。「みらいぎかいっち＠大分市」運営者（「となりの政治」しおぱん）による非公式プロジェクトです。数字は令和8年度一般会計当初予算（年度はじめの計画）であり、年度途中の補正予算や決算とは異なります。

## 公開ページ・データ

- **公開URL（GitHub Pages）**: https://shiosasa.github.io/budget-navi-oitacity/
- **対象データ**:
  - 大分市「令和8年度一般会計当初予算書」「令和8年度一般会計予算に関する説明書」
  - 住民基本台帳人口（468,585人、2026年11月30日現在）
  - 総務省「市町村別決算状況調」「地方財政状況調査」（近隣市比較・類似中核市比較・大分県内14市比較・長期推移）
- **比較・指標の説明**: [docs/hikaku.md](docs/hikaku.md)

## ローカルでの確認・再ビルド

```bash
# ローカルプレビュー（http://localhost:8000）
python -m http.server 8000

# data/*.json・site.config.json 編集後の再ビルド＆検算
python tools/build_site.py
python tools/check.py
python tools/check.py --release
```

## クレジット・ライセンス

このプロジェクトは、山田ゆうじ氏による [まるっと予算ナビ@小諸（thunder-19900512/komoro-budget）](https://github.com/thunder-19900512/komoro-budget) および [local-budget-navi（bakumon-mirai/local-budget-navi）](https://github.com/bakumon-mirai/local-budget-navi) をベースに作成しています。
ライセンス・著作権表示は [LICENSE](LICENSE)・[NOTICE](NOTICE)・[vendor/d3-LICENSE](vendor/d3-LICENSE) を参照してください。
