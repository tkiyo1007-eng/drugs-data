"""タブネオスの承認取消し決定と自主回収。日々の供給区分とは分けて扱う。"""

from unicodedata import normalize

KEY = "3999056M1026"
RECALL_ID = "kissei-tavneos-10mg-recall-20261223"
EDITED = "2026-12-23"
INDEX_NOTE = "自主回収（クラスⅡ）2026年12月23日開始・製造販売承認取消しは2027年3月31日付"
TITLE = "タブネオスカプセル10mgの自主回収・承認取消しと供給状況｜医薬品供給ナビ"
DESCRIPTION = ("タブネオスカプセル10mg（アバコパン）は2026年12月23日に自主回収（クラスⅡ）を開始。"
               "使用期限内の全ロットが対象です。回収期限と製造販売承認の取消日は2027年3月31日です。"
               "服用中の方は自己判断で中止や用量変更をせず、主治医にご相談ください。")


def matches(row):
    return (row.get("YJコード") == KEY
            and normalize("NFKC", row.get("商品名") or "").strip() == "タブネオスカプセル10mg"
            and normalize("NFKC", row.get("規格") or "").strip() == "10mg1カプセル"
            and (row.get("一般名") or "").strip() == "アバコパン"
            and (row.get("製造メーカー") or "").strip() == "キッセイ薬品工業"
            and (row.get("販売メーカー") or "").strip() == "キッセイ薬品工業")


LEAD = """<section class="approval" aria-labelledby="approvalTitle">
<h2 id="approvalTitle">自主回収（クラスⅡ）と製造販売承認の取消し</h2>
<p>キッセイ薬品工業は2026年12月23日、タブネオス（アバコパン）の自主回収を開始しました。</p>
<p><strong>対象</strong>　60カプセル（PTP6カプセル×10）の使用期限内の全ロット。開封済み包装も含みます。</p>
<p><strong>回収期限</strong>　2027年3月31日</p>
<div><a href="https://med.kissei.co.jp/information/info160.pdf" data-dsn-event="official-source-open">自主回収のお知らせ（PDF）</a>
<a href="https://med.kissei.co.jp/information/info160.pdf#page=3" data-dsn-event="official-source-open">対象製造番号の一覧（PDF・3ページ）</a></div>
<p><strong>服用中の方へ</strong>　自己判断で服用を中止したり、用量を変えたりせず、主治医にご相談ください。</p>
<div><a href="https://med.kissei.co.jp/information/info161.pdf" data-dsn-event="official-source-open">キッセイの患者さん向け資料（PDF）</a>
<a href="https://www.pmda.go.jp/files/000283466.pdf#page=8" data-dsn-event="official-source-open">PMDAの患者向け資料（PDF）</a></div>
<p>厚生労働省は2026年12月22日、2027年3月31日付で製造販売承認を取り消すと発表しました。即時出荷停止の発表ではありません。出荷停止日の記載はありません。</p>
<a href="https://www.mhlw.go.jp/stf/newpage_78212.html" data-dsn-event="official-source-open">厚労省の発表</a>
</section>"""

DETAILS = """<section class="approval-details" aria-labelledby="approvalDetailsTitle">
<h2 id="approvalDetailsTitle">医療機関への通知と製品の取扱い</h2>
<p>厚生労働省は2026年12月22日、患者さんごとの病状などを踏まえ、2027年3月31日までに投与の中止または代替治療への切替えを完了できるよう、医療機関に計画的な対応を求めました。</p>
<a href="https://www.pmda.go.jp/files/000284114.pdf" data-dsn-event="official-source-open">医療機関向け通知（PDF）</a>
<h3>医療機関等の返品期限と手順</h3>
<p>医療機関等では、服用中の患者さんへの処方を中止した後、開封済み包装を含め、2027年3月31日までに購入先の特約店に返品してください。患者さんご自身が特約店に返品する手順ではありません。</p>
<a href="https://med.kissei.co.jp/information/info160.pdf#page=2" data-dsn-event="official-source-open">対象包装と回収手順（PDF・2ページ）</a>
<h3>発注・返品の確認先</h3>
<p>取扱いの有無や具体的な発注・返品の方法は、取引卸の担当支店にご確認ください。</p>
<a href="https://ssl4.eir-parts.net/doc/4547/tdnet/2932245/00.pdf#page=2" data-dsn-event="official-source-open">キッセイ薬品工業の12月22日発表（PDF）</a>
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
