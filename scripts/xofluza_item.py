"""塩野義製薬の2026年12月24日付案内。卸の報告と厚労省の品目区分は別に表示する。"""

from unicodedata import normalize

KEY = "6250047F2029"
EDITED = "2026-12-24"
NOTICE = "https://med.shionogi.co.jp/news/package/2026/261224_pdf.html"
PRODUCT = "https://med.shionogi.co.jp/products/medicine/xofluza.html"
TITLE = "ゾフルーザ錠20mg｜10錠の出荷一時停止予定・2錠の出荷継続｜医薬品供給ナビ"
DESCRIPTION = ("ゾフルーザ錠20mg（バロキサビル マルボキシル）のPTP10錠は、メーカー在庫がなくなり次第"
               "（2027年1月上旬見込み）、同年4月上旬まで出荷一時停止の予定です。PTP2錠は出荷継続。"
               "塩野義製薬の2026年12月24日付案内と厚労省の供給区分を確認できます。")


def matches(row):
    if row.get("YJコード") != KEY:
        return False
    def field(key):
        return "".join(normalize("NFKC", row.get(key) or "").split())
    return (field("商品名") == "ゾフルーザ錠20mg" and field("規格") == "20mg1錠"
            and field("一般名") == "バロキサビルマルボキシル"
            and field("製造メーカー") == field("販売メーカー") == "塩野義製薬")


# 予定は提供された医療関係者向け文書で確認。日付が過ぎても停止・再開済みとは推定しない。
PANEL = f"""<section id="package-supply" aria-labelledby="packHeading">
<div class="pack-source"><a href="{NOTICE}" data-dsn-event="official-source-open">塩野義製薬の案内</a><time datetime="{EDITED}">2026年12月24日</time></div>
<h2 id="packHeading">包装別の出荷状況</h2>
<ul>
<li><strong>PTP10錠　出荷一時停止予定</strong><br>メーカー在庫がなくなり次第（2027年1月上旬見込み）、同年4月上旬まで出荷を一時停止する予定です。</li>
<li><strong>PTP2錠　出荷継続</strong><br>同じ20mgの2錠包装への切替えが案内されています。</li>
</ul>
<p>停止・再開の時期は案内時点の見込みです。</p>
<div data-nosnippet><details><summary>卸の取扱情報（12月24日受付）</summary>
<p>「10錠包装は出荷停止、2錠包装のみ取り扱い」との現場報告がありました。卸ごとの対応はメーカー未確認です。発注可否は取引卸にご確認ください。</p></details></div>
<p><a href="{PRODUCT}" data-dsn-event="official-source-open">塩野義製薬の包装・JAN一覧</a></p>
</section>"""

STYLE = """<style>
#package-supply .pack-source{display:flex;align-items:center;flex-wrap:wrap}
#package-supply .pack-source time{white-space:nowrap}
#package-supply summary{cursor:pointer;line-height:1.6;padding-block:10px;font-weight:700}
#package-supply a[data-dsn-event]{display:inline-flex;align-items:center;min-height:44px}
#package-supply [data-nosnippet]+p{margin:0}
#package-supply summary:focus-visible{outline:3px solid currentColor;outline-offset:2px}
</style>"""
