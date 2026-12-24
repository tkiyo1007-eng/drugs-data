"""塩野義製薬の2026年12月24日付案内。卸の報告と厚労省の品目区分は別に表示する。"""

from unicodedata import normalize

KEY = "6250047F2029"
EDITED = "2026-12-24"
NOTICE = "https://med.shionogi.co.jp/news/package/2026/261224_pdf.html"
NOTICE_ID = "shionogi-xofluza-20mg-ptp10-20261224"
NOTICE_TITLE = "ゾフルーザ錠20mg PTP10錠 出荷一時停止のお知らせ"
# 公式掲載ページ（HTML）の照合値。医療関係者向けの文書は別途原文で確認。
SHA256 = "52dc8c6f6b2868ba0887c1ad4297619fe235f304218fe491cfc8a2416e5cb2df"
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


def is_reviewed_notice(notice):
    """同じ原典・同じ包装だけを専用の要約で表示する。"""
    if not (notice.get("id") == NOTICE_ID and notice.get("url") == NOTICE
            and notice.get("sha256") == SHA256 and notice.get("listed_at") == EDITED
            and notice.get("announced_at") == "2026-12" and notice.get("title") == NOTICE_TITLE
            and notice.get("maker") == "塩野義製薬" and notice.get("event_type") == "supply"
            and len(notice.get("targets", [])) == 1):
        return False
    target = notice["targets"][0]
    if not (target.get("yj_code") == KEY and target.get("scope") == "package"
            and target.get("maker") == target.get("seller") == "塩野義製薬"
            and normalize("NFKC", target.get("product_name", "")) == "ゾフルーザ錠20mg"):
        return False
    packages = target.get("packages", [])
    if len(packages) != 2 or not all(isinstance(p, dict) for p in packages):
        return False
    by_pack = {p.get("package"): p for p in packages}
    ten, two = by_pack.get("PTP10錠", {}), by_pack.get("PTP2錠", {})
    supply = ten.get("supply", {})
    return (ten.get("unified_product_code") == "087-04272-6" and two.get("unified_product_code") == "087-04338-9"
            and supply.get("status") == "unconfirmed" and two.get("supply", {}).get("status") == "normal"
            and supply.get("plans") == [{"event": "stock_depletion", "timing": "2027年1月上旬見込み"}]
            and "2027年4月上旬まで" in supply.get("note", ""))


# 予定は提供された医療関係者向け文書で確認。日付が過ぎても停止・再開済みとは推定しない。
PANEL = f"""<section id="package-supply" aria-labelledby="packHeading">
<h2 id="packHeading">包装別の出荷状況</h2>
<div class="pack-source" id="manufacturerNoticesTitle">
<span>塩野義製薬</span><time datetime="{EDITED}">2026年12月24日掲載</time>
<a href="{NOTICE}" data-dsn-event="official-source-open">原文：{NOTICE_TITLE}</a>
</div>
<ul>
<li><strong>PTP10錠　出荷一時停止予定</strong><br>当初の想定を上回る需要のため、メーカー在庫がなくなり次第（2027年1月上旬見込み）、2027年4月上旬まで出荷を一時停止する予定です。</li>
<li><strong>PTP2錠　出荷継続</strong><br>同じ20mgの2錠包装は、通常どおり出荷を続けると案内されています。</li>
</ul>
<p>停止・再開の時期は案内時点の見込みです。</p>
<div data-nosnippet><details><summary>卸の取扱情報（12月24日受付）</summary>
<p>「10錠包装は出荷停止、2錠包装のみ取り扱い」との現場報告がありました。卸ごとの対応はメーカー未確認です。発注可否は取引卸にご確認ください。</p></details></div>
<p><a href="{PRODUCT}" data-dsn-event="official-source-open">塩野義製薬の包装・JAN一覧</a></p>
</section>"""

STYLE = """<style>
#package-supply .pack-source{display:flex;align-items:center;flex-wrap:wrap}
#package-supply .pack-source time{white-space:nowrap}
#package-supply .pack-source a{flex-basis:100%;max-width:100%;text-underline-offset:3px}
#package-supply summary{cursor:pointer;line-height:1.6;padding-block:10px;font-weight:700}
#package-supply a[data-dsn-event]{display:inline-flex;align-items:center;min-height:44px}
#package-supply [data-nosnippet]+p{margin:0}
#package-supply summary:focus-visible{outline:3px solid currentColor;outline-offset:2px}
</style>"""
