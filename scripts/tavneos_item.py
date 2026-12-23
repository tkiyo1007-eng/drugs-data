"""タブネオスの承認取消し決定と自主回収。日々の供給区分とは分けて扱う。"""

from unicodedata import normalize

KEY = "3999056M1026"
RECALL_ID = "kissei-tavneos-10mg-recall-20261223"
EDITED = "2026-12-23"
INDEX_NOTE = "自主回収（クラスⅡ）2026年12月23日開始・製造販売承認取消しは2027年3月31日付"
TITLE = "タブネオスカプセル10mgの自主回収｜対象ロット・返品期限・承認取消し｜医薬品供給ナビ"
DESCRIPTION = ("タブネオスカプセル10mg（アバコパン）の自主回収は、開封済みを含む使用期限内の全ロットが対象です。"
               "医療機関等の返品期限は2027年3月31日。製造番号一覧、返品手順、承認取消しの理由と供給状況を確認できます。"
               "服用中の方は自己判断で中止せず主治医にご相談ください。")


def matches(row):
    return (row.get("YJコード") == KEY
            and normalize("NFKC", row.get("商品名") or "").strip() == "タブネオスカプセル10mg"
            and normalize("NFKC", row.get("規格") or "").strip() == "10mg1カプセル"
            and (row.get("一般名") or "").strip() == "アバコパン"
            and (row.get("製造メーカー") or "").strip() == "キッセイ薬品工業"
            and (row.get("販売メーカー") or "").strip() == "キッセイ薬品工業")


LEAD = """<section class="approval" aria-labelledby="approvalTitle">
<div class="recall-heading">
<h2 id="approvalTitle">自主回収<span>（クラスⅡ）</span></h2>
<p><time datetime="2026-12-23">2026年12月23日</time>開始</p>
</div>
<dl class="recall-facts">
<div><dt>回収対象</dt><dd><strong>使用期限内の全ロット</strong><br>60カプセル<span>（PTP6カプセル×10）</span><br>開封済み包装も含みます。</dd></div>
<div><dt>返品期限</dt><dd><strong><time datetime="2027-03-31">2027年3月31日</time></strong><small>医療機関・薬局の回収期限</small></dd></div>
</dl>
<div class="recall-docs">
<a href="https://med.kissei.co.jp/information/info160.pdf#page=3" data-dsn-event="official-source-open">製造番号一覧<span>PDF 3ページ</span></a>
<a href="https://med.kissei.co.jp/information/info160.pdf" data-dsn-event="official-source-open">回収のお知らせ<span>キッセイ・PDF</span></a>
</div>
<p class="recall-decision">製造販売承認の取消しは2027年3月31日付です。即時出荷停止の発表ではありません。</p>
<nav class="recall-nav" aria-label="タブネオスの確認項目">
<a href="#return-steps">返品手順</a>
<a href="#supply-status">供給状況</a>
<a href="#approval-reason">承認取消しの理由</a>
</nav>
</section>
<aside class="patient-note" aria-label="服用中の方へ">
<p><strong>服用中の方へ</strong>　自己判断で服用を中止したり、用量を変えたりせず、主治医にご相談ください。</p>
<a href="https://med.kissei.co.jp/information/info161.pdf" data-dsn-event="official-source-open">患者さん向け資料（PDF）</a>
<a href="https://www.pmda.go.jp/files/000283466.pdf#page=8" data-dsn-event="official-source-open">PMDAの資料（PDF）</a>
</aside>"""

DETAILS = """<section class="approval-details" aria-labelledby="approvalDetailsTitle">
<h2 id="approvalDetailsTitle">タブネオスの返品と承認取消し</h2>
<h3 id="return-steps" tabindex="-1">医療機関・薬局の返品手順</h3>
<p>服用中の患者さんへの処方を中止した後、開封済み包装も含めて2027年3月31日までに購入先の特約店へ返品してください。患者さんご自身が特約店に返品する手順ではありません。</p>
<a href="https://med.kissei.co.jp/information/info160.pdf#page=2" data-dsn-event="official-source-open">対象包装と回収手順（PDF・2ページ）</a>
<h3 id="approval-reason" tabindex="-1">承認取消しの理由</h3>
<p>厚生労働省によると、承認申請時の資料には、臨床試験（ADVOCATE試験）の当初の解析結果と、試験実施計画書に定めのない再判定を行ったことが記載されていませんでした。</p>
<p>厚生労働省は2026年12月22日、2027年3月31日付で製造販売承認を取り消すと発表しました。この発表に出荷停止日の記載はありません。</p>
<a href="https://www.mhlw.go.jp/stf/newpage_78212.html" data-dsn-event="official-source-open">厚労省の発表（2026年12月22日）</a>
<h3>医療機関への通知</h3>
<p>厚生労働省は、患者さんごとの病状などを踏まえ、2027年3月31日までに投与の中止または代替治療への切替えを完了できるよう、医療機関に計画的な対応を求めました。</p>
<a href="https://www.pmda.go.jp/files/000284114.pdf" data-dsn-event="official-source-open">医療機関向け通知（PDF）</a>
<h3>発注・返品の確認先</h3>
<p>取扱いの有無や具体的な発注・返品の方法は、取引卸の担当支店にご確認ください。</p>
<a href="https://ssl4.eir-parts.net/doc/4547/tdnet/2932245/00.pdf#page=2" data-dsn-event="official-source-open">キッセイ薬品工業の12月22日発表（PDF）</a>
<p>キッセイ薬品工業の2022年5月の資料には「アルフレッサ関連会社による一元流通」とあります。現在も取扱いがアルフレッサグループに限られるかは未確認です。</p>
<a href="https://www.kissei.co.jp/investor/library/result/uploaded/57954886e1243e09988301acc4bdf2f4.pdf#page=13" data-dsn-event="official-source-open">キッセイ薬品工業の2022年5月資料（PDF）</a>
</section>"""

STYLE = """<style>
.wrap main .card>h1:first-child{font-size:clamp(1.22rem,6.5vw,1.8rem);overflow-wrap:anywhere}
.card>h1+.maker{margin:0}
.tavneos-ingredient{display:flex;align-items:center;gap:4px 12px;flex-wrap:wrap;color:var(--winter-sub,#445777);font-size:.875rem}
.card .tavneos-ingredient .tag{margin:0}
.card :is(.approval,.approval-details,.patient-note,.stbox){
  color:var(--winter-ink,#162e54);background:var(--winter-paper,#fff);border:1px solid var(--winter-edge,#cad9f1);border-radius:12px;
  margin:12px 0;padding:14px 18px;font-size:.9375rem;line-height:1.6;overflow-wrap:anywhere
}
.card :is(.approval,.approval-details,.patient-note) a{
  display:inline-flex;align-items:center;min-height:44px;font-size:.875rem;
  color:var(--winter-link,#174da6);text-decoration:underline;text-underline-offset:3px;font-weight:700
}
.card :is(.approval,.approval-details,.patient-note) a:focus-visible,
.card :is(#supply-status,#return-steps,#approval-reason):focus-visible{outline:3px solid var(--winter-link,#265dd8);outline-offset:3px}
.card :is(#supply-status,#return-steps,#approval-reason):target{border-left:3px solid var(--winter-link,#265dd8);padding-left:10px}
.card .approval{padding-bottom:0;border-top:3px solid #2f63e8}
.card .approval h2,.card .approval-details h2{color:inherit;font-size:1.125rem;line-height:1.45;margin:0}
.recall-heading{display:flex;align-items:baseline;justify-content:space-between;gap:4px 10px;flex-wrap:wrap}
.recall-heading h2 span{font-size:.85em}
.recall-heading p{color:var(--winter-sub,#475f80);font-size:.8125rem;font-variant-numeric:tabular-nums}
.recall-facts{display:grid;grid-template-columns:1.25fr 1fr;margin:10px 0 12px;gap:8px 16px}
.recall-facts div{display:grid;grid-template-columns:auto 1fr;align-items:baseline;gap:12px}
.recall-facts div+div{padding-left:16px;border-left:1px solid var(--winter-edge,#dae5f7)}
.recall-facts dt,.recall-facts dd{font-size:.875rem;margin:0}
.recall-facts dd span{display:inline-block;max-width:100%}
.recall-facts dt{font-weight:700;color:var(--winter-sub,#4d6080)}
.recall-facts small{display:block;font-size:.8125rem}
.recall-facts strong{font-size:1rem;font-variant-numeric:tabular-nums}
.recall-facts time{color:#933d0c}
html.season-winter:is([data-color-scheme="dark"],[data-winter-appearance="dark"]) .recall-facts time{color:#ffca96}
.recall-docs{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.card .recall-docs a{
  justify-content:center;gap:2px 8px;flex-wrap:wrap;text-decoration:none;text-align:center;
  line-height:1.4;border-radius:9px;background:var(--winter-ground,#f1f6ff);border:1px solid var(--winter-edge,#b6cef8);padding:7px 6px
}
.card .recall-docs a:first-child{color:white;background:#2456cc;border-color:#2456cc}
.recall-docs span{font-size:.75rem;font-weight:600}
.recall-docs a:hover,.recall-nav a:hover{filter:brightness(.92)}
.recall-decision{font-size:.875rem;margin:10px 0}
.recall-nav{display:flex;justify-content:space-around;align-items:stretch;border-top:1px solid var(--winter-edge,#d8e5fa)}
.card .recall-nav a{justify-content:center;flex:1 1 auto;text-align:center;text-decoration:none;padding:4px;line-height:1.45}
.recall-nav a::after{content:"";width:6px;height:6px;transform:rotate(45deg);border:solid currentColor;border-width:0 1.5px 1.5px 0;margin:-3px 0 0 8px;flex:none}
.card .patient-note{background:var(--winter-frost,#f4f7ff);padding-block:10px 0;font-size:.875rem}
.card .patient-note a{font-size:.8125rem;margin-right:.65em}
.card #supply-status{padding-block:10px;font-size:.875rem}
#supply-status p:first-child{font-weight:700;color:var(--winter-sub,#435b80)}
#supply-status .supply-class{display:flex;gap:2px 12px;align-items:baseline;flex-wrap:wrap}
#supply-status .supply-class strong{font-size:1rem}
#supply-status small{display:block;color:var(--winter-sub,#475f80);font-size:.8125rem}
.card .approval-details h3{color:inherit;font-size:1rem;padding-top:12px;margin:10px 0 6px;border-top:1px solid var(--winter-edge,#d8e5fa)}
.approval-details p+p{margin-top:8px}
@media(max-width:710px){
  .card :is(.approval,.approval-details,.patient-note,.stbox){padding-inline:12px}
  .recall-facts{grid-template-columns:1fr}
  .recall-facts div+div{padding:0;border:0}
  .card .recall-docs a{flex-flow:column nowrap;gap:0;padding:6px 4px}
}
@media(max-width:370px){
  .recall-facts div{gap:7px}
  .card .recall-nav a{font-size:.8125rem;padding:3px}
  .recall-nav a::after{display:none}
}
</style>"""
