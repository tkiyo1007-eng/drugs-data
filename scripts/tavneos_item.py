"""タブネオスの承認取消し決定。日々の出荷区分、販売中止・回収の実施情報とは分けて扱う。"""

from unicodedata import normalize

KEY = "3999056M1026"
EDITED = "2026-12-23"
INDEX_NOTE = "製造販売承認の取消し決定（2026年12月22日発表）"
TITLE = "タブネオスカプセル10mgの承認取消し決定と供給状況｜医薬品供給ナビ"
DESCRIPTION = ("タブネオスカプセル10mg（アバコパン）について、厚生労働省は2026年12月22日、"
               "2027年3月31日をもって製造販売承認を取り消すと発表しました。"
               "服用中の方は自己判断で中止や用量変更をせず、主治医にご相談ください。")


def matches(row):
    return (row.get("YJコード") == KEY
            and normalize("NFKC", row.get("商品名") or "").strip() == "タブネオスカプセル10mg"
            and normalize("NFKC", row.get("規格") or "").strip() == "10mg1カプセル"
            and (row.get("一般名") or "").strip() == "アバコパン"
            and (row.get("製造メーカー") or "").strip() == "キッセイ薬品工業"
            and (row.get("販売メーカー") or "").strip() == "キッセイ薬品工業")


LEAD = """<section class="approval" aria-labelledby="approvalTitle">
<h2 id="approvalTitle">製造販売承認の取消しを決定</h2>
<p>厚生労働省は2026年12月22日、タブネオス（アバコパン）について、<strong>2027年3月31日</strong>をもって製造販売承認を取り消すと発表しました。</p>
<p><strong>服用中の方へ</strong>　自己判断で服用を中止したり、用量を変えたりせず、主治医にご相談ください。</p>
<p>キッセイ薬品工業は同日、承認取消日までに使用されない製品を回収する方針を示しました。発表に出荷停止日の記載はありません。</p>
<div><a href="https://www.mhlw.go.jp/stf/newpage_78212.html" data-dsn-event="official-source-open">厚労省の発表</a>
<a href="https://www.pmda.go.jp/files/000283466.pdf#page=8" data-dsn-event="official-source-open">患者向け資料（PDF）</a></div>
</section>"""

DETAILS = """<section class="approval-details" aria-labelledby="approvalDetailsTitle">
<h2 id="approvalDetailsTitle">医療機関への通知と製品の取扱い</h2>
<p>厚生労働省は2026年12月22日、患者さんごとの病状などを踏まえ、2027年3月31日までに投与の中止または代替治療への切替えを完了できるよう、医療機関に計画的な対応を求めました。</p>
<a href="https://www.pmda.go.jp/files/000284114.pdf" data-dsn-event="official-source-open">医療機関向け通知（PDF）</a>
<h3>発注・返品の確認先</h3>
<p>キッセイ薬品工業の2026年12月22日の発表に返品期限の記載はありません。取扱いの有無や発注・返品の条件は、取引卸の担当支店にご確認ください。</p>
<a href="https://ssl4.eir-parts.net/doc/4547/tdnet/2932245/00.pdf#page=2" data-dsn-event="official-source-open">キッセイ薬品工業の発表（PDF）</a>
<p>キッセイ薬品工業の2022年5月の資料には「アルフレッサ関連会社による一元流通」とあります。現在も取扱いがアルフレッサグループに限られるかは未確認です。</p>
<a href="https://www.kissei.co.jp/investor/library/result/uploaded/57954886e1243e09988301acc4bdf2f4.pdf#page=13" data-dsn-event="official-source-open">キッセイ薬品工業の2022年5月資料（PDF）</a>
<h3>承認取消しの理由</h3>
<p>厚生労働省によると、承認申請時の資料には、臨床試験（ADVOCATE試験）の当初の解析結果と、試験実施計画書に定めのない再判定を行ったことが記載されていませんでした。</p>
</section>"""

STYLE = """<style>
.wrap main .card>h1:first-child{font-size:clamp(1.25rem,6.6vw,1.8rem);overflow-wrap:anywhere}
.card>h1+.maker{margin:0}
.card .approval,.card .approval-details{margin:12px 0 16px;padding:14px 16px;border-radius:12px;font-size:.9375rem;line-height:1.7;overflow-wrap:anywhere}
.card .approval{background:#fff5e6;border:1px solid #e5b972;color:#563600}
.card .approval-details{background:#f5f9ff;border:1px solid #c9dbf4;color:#193767}
.card .approval h2,.card .approval-details h2{color:inherit;font-size:1.1rem;margin:0 0 6px}
.approval strong{display:inline-block}.approval p+p,.approval-details h3{margin:8px 0 0}
.approval-details h3{font-size:1rem;color:inherit}
.approval div{display:flex;flex-wrap:wrap;gap:0 14px}
.card :is(.approval,.approval-details) a{display:inline-flex;align-items:center;min-height:44px;font-size:.875rem;color:#174da6;text-decoration:underline;text-underline-offset:3px;font-weight:700}
</style>"""
