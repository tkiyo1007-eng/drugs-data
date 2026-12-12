# メーカー案内データ更新

厚生労働省の供給状況と、メーカーが公表する将来の販売予定は別の情報として管理する。
在庫がある間は「通常出荷」と「販売中止予定」が同時に成立するため、供給状況でメーカー案内の収集対象を絞らない。

## 生成ファイル

| ファイル | 用途 |
|---|---|
| `maker_announcements.json` | Web・iOSが参照する品目ごとの代表案内 |
| `maker_announcement_events.json` | 差し替え前を含む品目ごとの案内履歴 |
| `unmatched_maker_announcements.json` | 公式サイトから取得したが、既存・深掘り・手動登録を含むいずれのCSV品目にも一致しなかった確認待ち案内 |
| `maker_collection_health.json` | 収集元ごとの取得件数・エラー |
| `manual_announcements.json` | 自動照合が難しい案内の共通手動登録 |
| `manual_announcement_groups.json` | 1つの公式文書に複数品目が掲載される場合の対象品目一覧 |
| `maker_links.json` | Web・iOS共通のメーカー公式供給情報ページ |
| `featured_products.json` | Web・iOS共通の注目製品と検索語 |
| `industry_topics.json` | Web・iOS共通の業界トピック |
| `supply_discrepancies.json` | 厚労省区分と、それより新しいメーカー公式案内の差異 |

代表案内と履歴の `event_type` は次のいずれか。

- `discontinued`: 製品全体の販売・製造中止
- `package_discontinued`: 一部包装の中止
- `stopped`: 供給・出荷停止
- `limited`: 限定出荷・出荷調整
- `resumed`: 出荷再開・限定出荷解除
- `supply`: その他の供給案内
- `other`: 上記以外

「他社品販売中止に伴う限定出荷」は `limited` とし、自社品の販売中止にしない。
同じ品目に複数の案内がある場合、製品全体の販売中止、一部包装の中止、一時的な
供給案内の順に代表案内を選ぶ。同じ種別では新しい案内を優先する。代表に選ばれない
旧報・続報も照合済みとして扱い、未照合一覧には残さない。

## 日次処理

`.github/workflows/update_drugs.yml` が毎日以下を実行する。

1. 厚労省データを更新
2. メーカー欄に混入した医療用ガス共通文書の説明を除去（実在会社名は保持）
3. CSVの列・件数・必須値・供給区分・YJコード・日付・鮮度を検査
   続けて `scripts/check_web_client_csv.py` が、公開中の `index.html` のCSV読込検証そのものを
   Nodeで実行し、Webが読めない形式なら公開前に停止する（2026年9月16〜19日の検索停止の再発防止。
   データ側で新しい値を許可するときは、Web側の対応を先に公開する）
4. 前回のメーカー補足・ライフサイクルから新CSVに存在しない参照を除き、再検証
5. 前回検証済みのメーカー案内と最新CSVから供給情報差異を再判定する
6. CSVから生成する品目別・日別・注目製品ページを更新し、検証済み厚労省コアを先にpush
7. メーカー公式サイトから案内を一時領域へ収集
8. メーカー名・正規化商品名・規格を照合し、一時領域の4 JSONをまとめて検証
9. 検証成功時だけ代表案内、履歴、未マッチ一覧、収集状態を置換し、差異も再判定して追加push

メーカー補足情報は厚労省コアとは独立した任意の更新である。取得元の一時障害、
HTML変更、または品質検査の失敗時は、前回の完全な検証済み4 JSONを維持し、すでに
検証した最新の厚労省CSV・version・CSV由来ページの公開を継続する。初回構築などで
前回の4 JSONが揃っていない場合は、安全なフォールバックがないため処理を失敗させる。
前回値はコア公開前に `scripts/reconcile_optional_data.py` が新CSVとの参照整合性を確認する。
手動登録元の `manual_announcement_groups.json` に削除済み品目が残っていても、この
コア整合処理は失敗させない。手動登録の厳格検査は後段のメーカー補足更新と通常CIで行う。
ネットワーク更新に失敗して前回値を採用した日は、メーカー情報から派生するライフサイクル・
注目製品ページ・包装抽出を再実行せず、コア公開時点の検証済み成果物を維持する。この境界は
`scripts/update_maker_enrichment.py` のGitHub Actions出力が担う。

供給状況の変化ログから作る `resolution_stats.json` と、全品目から算出する
`crisis_index.json` も日次コミットの対象に含める。計算だけ実行してGitの追加対象から
漏らすと公開値が更新されないため、ワークフローの生成処理と `git add` は同時に更新する。

収集元の複数同時失敗や総取得件数の急減は処理を失敗させる。単一メーカーの一時障害は
`maker_collection_health.json` に残し、他のデータ更新は継続する。

GitHub ActionsはUTCで動くが、公開データの確認日・生成日・日次統計は利用者と厚労省
データの基準に合わせて `Asia/Tokyo` の暦日で記録する。収集元ページで同じPDFが
複数箇所に掲載されていても、メーカーとURLの組み合わせで一意化し、取得件数や
未マッチ確認待ちを水増ししない。総取得件数が前回の50%未満、または各収集元が
前回の20%未満へ急減した場合も、少量だけ取得できた状態を成功扱いせず更新を停止する。

## 手動登録

自動収集が難しい案内は `manual_announcements.json` に追加する。商品名は
`drugs_app_ready.csv` の表記と完全一致させ、メーカー公式のHTTPS URLを使用する。
手動登録は自動照合結果より優先され、Web版・iOS版で共通利用される。
1つのPDFに複数品目が掲載され、タイトルだけでは対象規格を特定できない場合は
`manual_announcement_groups.json` の `products` に対象商品名を列挙し、共通の案内を
`announcement` に1回だけ記録する。個別登録はグループ登録より優先される。

## 検証

```sh
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/validate_supply_data.py --csv drugs_app_ready.csv
python3 scripts/validate_maker_announcements.py --min-count 300
python3 scripts/validate_supply_discrepancies.py
python3 scripts/validate_shared_content.py
```

Pull Requestとmainへのpushでは `.github/workflows/validate.yml` が同じ検証を実行する。
日次更新ではさらに、収集確認日が日本時間の実行日と一致することを検査する。代表案内と
履歴の参照整合性、収集状態の型・件数、未マッチ案内の重複URLも公開前に検査する。
メーカー案内の `announced_at` は一次資料の精度を保持し、実在する `YYYY-MM` または
`YYYY-MM-DD` を許可する。`checked`、`first_seen`、`last_checked` は日次運用の時刻なので
引き続き実在する `YYYY-MM-DD` のみを許可する。

## 検証済みの対象だけをPagesへ公開する

通常のmain更新では `Validate data pipeline` の成功を受けてPages公開を開始する。
同じリポジトリのmainに対するpush・手動検証の成功だけを採用し、PRやforkの検証成功を
公開権限へ昇格させない。検証対象の完全なcommit SHAをcheckoutし、開始時と公開直前に
最新mainとの一致を確認する。古い検証結果・遅れて完了した実行は公開しない。

日次更新の `GITHUB_TOKEN` によるpushは通常のpush Workflowを起動しないため、
`毎日データ更新` の完了イベント（成功・失敗とも。メーカー補足の後段が失敗しても
コアは先にcommit済みのため）とmainからの明示的な手動公開を別の入口とする。定刻の
公開scheduleは持たない（`scripts/test_deploy_workflow_contract.py` が検査）。この2経路では、最新mainの
SHAを先に固定して既存 `validate.yml` を `core_release` モードで再利用し、同じ対象の
コア公開検証成功後だけ公開する。CSV・変更履歴・lifecycle・差異・共有設定・ページ検査は
必須のままとし、保持4 JSONの検査は日次整合処理と同じ `validate_retained_bundle` を
読み取り専用で実行する。これにより、新CSVから消えた手動登録元だけを理由に安全な
厚労省コアの公開を止めない。登録元も削除済み対象だけを許容し、URL・構造・重複・現在の
品目との名称やメーカー不一致は公開を止める。回帰テストも通常の全件から登録元の全対象一致検査1件だけを
任意更新側へ委ね、それ以外の失敗は公開を止める。通常PR/main CIと任意メーカー更新の
手動登録の厳格検査は緩和しない。`core_release` は通常CIで既定falseの再利用入力である。
通常の検証成功イベント経路では検証を二重実行しない。日次更新完了・手動経路では
公開前の検証時間が追加されるが、新しい定期実行、新しいsecret、トークン権限は追加しない。
この経路の検証中にbotがmainを更新すると、その公開は安全側へスキップする。botのpushが
後続Workflowを起動しない場合、次の日次更新完了または明示的な手動公開まで反映が遅れる。
公開直前チェック後の極短時間にmainが進む可能性は残るため、Pages公開ジョブは同一groupで
古い実行を取り消す既存方針も維持する。

`scripts/public_data_manifest.py` は検証済み公開artifactへだけ
`public-data-manifest.json` を作る。CSV、version、主要JSON18本（計20ファイル、一覧は `JSON_FILES`）のサイズとSHA256、
対象commitを記録するが、リポジトリのデータ内容やJSON形式は変更しない。
これは配信物の同一性を確認する表であり、医薬品情報の確認日・鮮度の証明ではない。

### 解除・解消見込みの変更

Pagesの公開準備時に、検証対象のコミットから親をたどり、`scripts/build_outlook_diff.py` が
最新の原表を含む最大15版の `outlook-diff.json` を作成する。日次取込と同じ原表の日付・ハッシュの
再取込は1版にまとめる。品目の識別情報が最新まで連続して一致する場合に、隣り合う版で公表区分が
同じ品目の見込みを比較する。空欄から「未定」や解除を推定しない。

JSONは公開用ファイルにのみ含め、リポジトリには保存しない。履歴の取得や照合に失敗したら
警告を出し、前のJSONを残さず、確認済みの供給情報の公開を続ける。Web側はペイロード、
CSV、原表、原表メタデータの各ハッシュと基準日を照合する。

## 公開後の直接取得検査

`scripts/check_public_data_health.py` はraw側20ファイルに加え、Webが実際に読む
GitHub Pages側のCSV・version・主要JSON18本を直接取得する。`version.csv_url` がrawを
指していてもPages検査をrawへ代替しない。両側でCSVの品質・鮮度、JSON構造、
ライフサイクル・供給差異の参照整合性を検査する。変更履歴は必須文字列、実在日付、
品目ID、供給区分まで検査する。収集健全性と品目キーも監視対象に含む。

鮮度は2種類を分けて判定する。`version.json` は毎日の実行日付なので暦日4日以内、
CSV最新行の更新日は厚労省の開庁日にしか進まないため、土日祝・年末年始（12/29〜1/3）を
除く3営業日以内（`--csv-max-age-business-days 3`）とする。祝日は
`scripts/jp_business_days.py` が現行の祝日法の規則で計算し、臨時の祝日や法改正は含まない。
対応年の範囲外は通過させずに異常として報告する。

厚労省の供給状況Excelは週1回程度の公開で、日次更新は同じファイルを取り込み直す日が多い。
新しいファイルを取得しても後段の検査で止まると鮮度監視（営業日）では気付けないため
（2026-09-26の障害）、日次更新は取り込んだファイル名と日付を `mhlw_source.json` に記録し、
コア公開と同じcommitに含める。公開後・定期の監視は厚労省ページの最新Excelの日付と比べ、
前日以前に公開されたファイルが未反映なら異常とする。公開当日は待機扱い、厚労省ページに
接続できない・ファイル名の形式が変わった場合は警告に留める。

Pagesは公開artifactの整合性表と照合する。データ更新直後はraw/mainが公開より先行する
ことがあるため、動いているraw/mainとの単純な本文差を障害扱いしない。整合性表は取得の
前後で確認し、公開切替中の不一致・取得失敗だけ10秒間隔・最大6試行で再確認する。
通常は各本文を1回だけ取得し、再試行でも一致済みファイルを再ダウンロードしない。

main反映後の監視はPages公開成功後、定期監視は従来の時刻に実施する。監視コードのPR検査は
まだ旧版を公開しているため `--skip-pages` を指定し、Pages検査はローカルの模擬応答テストで
確認する。最初の反映前の本番には整合性表がないため、新監視を旧本番へ手動実行した際の
404を本番障害と混同しない。反映後の通常監視では整合性表の欠損も失敗とする。

## X自動投稿（供給状況の変更）

`.github/workflows/post_x.yml` は `Deploy GitHub Pages` の成功後に動き、
`scripts/x_daily_post.py` が `status_changes.json` の最新変更日を1回だけ投稿する。

- 投稿するのは変更記録がある日だけ。記録がない日・取得失敗の日は投稿せず、
  「変更なし」「供給問題なし」とは書かない。件数は厚労省公表データ上の区分変更の集計で、
  代替薬の推奨・在庫の断定は書かない。詳細は日別ページ `updates/YYYY-MM-DD.html` へ案内する。
- リンク先の日別ページがPagesで公開済みであることを確認してから投稿する。
- 週次まとめ：前週（月〜日、日本時間）に変更記録があれば、月〜水曜の実行で1回だけ
  投稿する（リンクは `updates/index.html`）。記録がない週は投稿しない。
- 月次レポート告知：`reports/YYYY-MM.json` の作成から7日以内に1回だけ投稿する
  （リンクは `reports/YYYY-MM.html`）。
- 二重投稿防止の記録は種類ごとのキー（日別=日付、`weekly:週初日`、`monthly:YYYY-MM`）。
- 同じ日付は二度投稿しない（`x_post_log.json` に投稿日とIDだけを記録）。実行日から
  3日を超える変更日は投稿しないため、初回有効化時に過去分をまとめて流さない。
- 初期状態は試運転で、文面をActionsのSummaryに出すだけ。実投稿には次の両方が必要。
  1. Settings → Secrets and variables → Actions → Secrets に
     `X_API_KEY` / `X_API_SECRET` / `X_ACCESS_TOKEN` / `X_ACCESS_TOKEN_SECRET`
     （X Developer Portalのアプリ権限を Read and Write にしてから発行したもの）
  2. 同じ画面の Variables に `X_POSTING_ENABLED` = `true`
- 停止したいときは `X_POSTING_ENABLED` を削除するか `true` 以外にする。
- 手動実行（workflow_dispatch）は既定で試運転。X APIは従量課金のため、Developer Portalで
  利用上限額を設定しておく。

## 医薬品供給レポート（月次）

`scripts/create_monthly_report.py` は、日次更新でデータ日付（version.json）が新しい月に
入った最初の実行時に、前月の数値を `reports/YYYY-MM.json` に固定する。以後は上書きしない。
`generate_curated_pages.py` がこのJSONから `reports/YYYY-MM.html` と一覧を描画し、
`sitemap-curated.xml` に載せる。

- 月内の区分変更は `status_changes.json`（直近90日）から集計し、保持期間が対象月を
  覆わない場合は作成しない。2026年9月より前の月へは遡らない。
- 公表区分の件数・供給危機指数・解除までの日数は作成時点（データ日付）の値として
  日付付きで記録し、「月末時点」とは表記しない。解除日数は保持期間内に開始と解除が
  そろった品目だけの参考値で、長期の制限を含まない旨を明記する。
- ページに出典表記の例を載せ、医療メディア等が引用しやすくする。

## インヴェガ錠の案内を更新するとき

メーカー原文を確認したら、`manufacturer_notices.json` に案内を追加します。前の案内は履歴として残します。資料の公表日・確認日・原文URL・SHA-256を記録し、3mg・6mg・9mgをYJコードで識別します。在庫消尽や再開の見込みは、原文が対象とする規格のPTP100錠に登録します。月までしか分からない公表日は月のまま記録します。

品目詳細、規格比較、成分ページ、ニュース欄は、同じ台帳から生成します。既存の生成・確認手順は次のとおりです。

```sh
python3 scripts/validate_manufacturer_notices.py
python3 scripts/generate_item_pages.py --csv drugs_app_ready.csv --site .
python3 scripts/generate_curated_pages.py --csv drugs_app_ready.csv --site .
python3 scripts/build_official_news.py
```

ニュース配信用の `official_news.json` は公開時にも生成されます。包装の見込みと厚労省の品目区分は別々に確認します。初回案内は差分に数えず、続報では比較できた変更にだけ日付と原文が付きます。

検索からの利用はGoogle Search Consoleで「インヴェガ 出荷停止」「インヴェガ 出荷調整」「パリペリドン」を個別に絞り、「ページ」で規格比較・3規格・成分ページへの着地を確認します。変更後は7日分がそろった時点で前の7日間と比べ、28日後にも表示回数、クリック数、CTR、平均掲載順位を同じ条件で確認します。
