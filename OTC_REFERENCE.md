# OTC類似薬の掲載データを更新するとき

[厚生労働省の制度案内](https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryouhoken/juuyou/otc.html)の「対象医薬品リスト等」を確認します。供給情報の日次更新とは別に、手動で照合します。

- [2026年9月30日事務連絡](https://www.mhlw.go.jp/content/001754645.pdf)の[別添1](https://www.mhlw.go.jp/content/001754379.xlsx)が品目と価格の原典です。`published` は通知日、`verified` は照合した制度案内の更新日、`retrieved` は別添1の取得日時（日本時間）です。
- [12月25日訂正](https://www.mhlw.go.jp/content/001786648.pdf#page=5)は[別添2](https://www.mhlw.go.jp/content/001786651.xlsx)の傷病名例からフェキソフェナジン塩酸塩の花粉症に対応する1行を削除しています。傷病名例は参考情報です。別添2は照合とリンクにのみ使います。
- 別添1の9列を原表の順に保持します。YJコードは1,042種類、薬価コードは705種類で、同一薬価コードに複数の製品があります。金額はExcelの浮動小数の誤差だけを除きます。窓口負担額の計算には使いません。

## 確認手順

Python 3.11以上と openpyxl を使い、リポジトリの先頭で実行します。

```sh
python3 -B scripts/build_otc_reference.py --check
python3 -B scripts/build_otc_reference.py --check-upstream
```

前者は手元の `otc/list.json`、後者はさらに厚労省の掲載日・リンク、別添1と訂正済み別添2のファイル内容を検査します。どちらも上書きしません。取得失敗・差異検出時は終了コードが0以外になります。

## 再生成手順

変更があれば、通知と新旧原表で対象・価格・訂正箇所を確認します。確認後に原典URL、版、ファイルと全行のSHA-256、件数、画面の照合設定、テストを併せて更新します。照合値を自動で差し替える処理はありません。

```sh
python3 -B scripts/build_otc_reference.py --build
python3 -B -m unittest discover -s scripts -p 'test_otc_reference.py'
```

`--build` は検証した版を一時ファイルに書き、読み返して検査した後にだけ `otc/list.json` を置き換えます。再生成後は画面の品目・規格・価格・リンクも確認してから公開を判断します。

## 画面での確認

公開用と同じく、供給CSV・version.json・配信時の public-data-manifest.json が同じ版のローカルサイトを用意します。下の例では Web 版にインストールした Playwright、Chromium、WebKit、axe-core を使用します。

```sh
NODE_PATH=../web/node_modules node scripts/test_otc_browser.cjs http://127.0.0.1:8785/otc/
```

1. スマホ幅とPC幅で品名・成分・規格・メーカー・コードの検索、参考額、原文、適用条件を確認します。薬価コードに対応する複数の製品と、YJ指定リンクの1製品を区別します。
2. PCで全行を展開し、9列、供給区分、出荷量の注意、供給情報へのリンクを照合します。差がある場合は版と照合キーを調べ、推定で品目を結び付けません。
3. 供給ファイルの取得失敗、対象薬リストの破損、施行日前後も確認します。制度の原表と供給原表は別管理です。供給情報の取得に失敗しても、確認できた制度の原表は品名やYJで検索できます。
4. ホーム側の掲載マークも、同じ版・件数・原表と9列のハッシュで検証します。別添1の改訂時には専用ページとホームをそれぞれ確認します。版が不一致の間、ホームは照合不能を表示します。

対象一覧は個人の負担判定には使いません。適用条件や施行状況は必ず最新の通知を確認します。日次の供給データの更新で、制度資料の版や掲載対象が自動で切り替わることはありません。
