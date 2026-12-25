"""塩野義製薬の2026年12月24日付案内。卸の報告と厚労省の品目区分は別に表示する。"""

from unicodedata import normalize

KEY = "6250047F2029"
EDITED = "2026-12-24"
PAGE_EDITED = "2026-12-25"  # 案内の掲載日・厚労省の基準日とは別
NOTICE = "https://med.shionogi.co.jp/news/package/2026/261224_pdf.html"
NOTICE_ID = "shionogi-xofluza-20mg-ptp10-20261224"
NOTICE_TITLE = "ゾフルーザ錠20mg PTP10錠 出荷一時停止のお知らせ"
# 12/25は公式掲載ページの文書名と日付のみを確認。12/24の包装別説明には転用しない。
STOCK_URL = "https://med.shionogi.co.jp/news/package/2026/261225_pdf.html"
STOCK_LINK = f"""<aside class="xof-stock" aria-label="塩野義製薬の在庫情報">
<time datetime="2026-12-25">12月25日掲載</time>　塩野義製薬
<br><a href="{STOCK_URL}" data-dsn-event="official-source-open">ゾフルーザ錠20mgの在庫状況のお知らせ</a>
<br>当サイトではこの文書の本文は未確認です。入荷状況は取引卸にご確認ください。</aside>"""
STOCK_STYLE = """
.xof-stock{margin-top:12px;border-top:1px solid #9bb9fa;padding:10px 0 4px;font-size:14px;line-height:1.6}
.xof-stock time{font-weight:700}
.xof-stock a{font-weight:700;text-underline-offset:3px;text-wrap:balance}
"""
# 公式掲載ページ（HTML）の照合値。医療関係者向けの文書は別途原文で確認。
SHA256 = "52dc8c6f6b2868ba0887c1ad4297619fe235f304218fe491cfc8a2416e5cb2df"
PRODUCT = "https://med.shionogi.co.jp/products/medicine/xofluza.html"
TITLE = "ゾフルーザ錠20mgの出荷停止はいつまで？10錠の予定と2錠の出荷状況｜医薬品供給ナビ"
DESCRIPTION = ("塩野義製薬の2026年12月24日付案内では、ゾフルーザ錠20mgのPTP10錠はメーカー在庫がなくなり次第"
               "（2027年1月上旬見込み）、同年4月上旬まで出荷一時停止の予定です。PTP2錠は出荷継続。"
               "12月25日の在庫情報へのリンクとバロキサビル マルボキシルの供給状況も掲載。")


def applies_to_summary(status, excel_date):
    """見込みの終了月や品目全体の停止時は、案内当時の予定を現在の見出しにしない。"""
    return status in {"ok", "limited"} and bool(excel_date) and excel_date < "2027-04-01"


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
<h2 id="packHeading">包装別の出荷状況と停止予定期間</h2>
<div class="pack-source" id="manufacturerNoticesTitle">
<span>塩野義製薬</span><time datetime="{EDITED}">2026年12月24日掲載</time>
<a href="{NOTICE}" data-dsn-event="official-source-open"><span>メーカーの原文</span><b>{NOTICE_TITLE}</b></a>
</div>
<ul>
<li><strong>PTP10錠　出荷一時停止予定</strong><br>当初の想定を上回る需要のため、メーカー在庫がなくなり次第（<span>2027年1月上旬</span>見込み）、<span>2027年4月上旬</span>まで出荷を一時停止する予定です。</li>
<li><strong>PTP2錠　出荷継続</strong><br>同じ20mgの2錠包装は、通常どおり出荷を続けるとの案内です。</li>
</ul>
<p>出荷停止日と出荷再開日は、この案内では確定していません。</p>
{STOCK_LINK}
<div data-nosnippet><details><summary>卸の取扱情報（12月24日受付）</summary>
<p>「10錠包装は出荷停止、2錠包装のみ取り扱い」との現場報告がありました。卸ごとの対応はメーカー未確認です。発注可否は取引卸にご確認ください。</p></details></div>
<p><a href="{PRODUCT}" data-dsn-event="official-source-open">塩野義製薬の包装・JAN一覧</a></p>
</section>"""


def questions(status, *, link_ingredient):
    """厚労省の現在区分と、文書の対象・期間を区別する。"""
    category_question = ("厚労省ではなぜ「通常出荷」と表示されるのですか？" if status == "ok"
                         else "厚労省の供給区分と包装別の案内はどう違いますか？")
    ingredient_link = ('<br><a href="../ingredients/6250047.html" data-dsn-event="related-item-open">剤形・規格別の供給状況を見る</a>'
                       if link_ingredient else "")
    return f"""<section id="xofluza-questions" class="quick-answers" aria-labelledby="xofluza-faq-title">
<h2 id="xofluza-faq-title">出荷に関するよくある質問</h2>
<p>塩野義製薬の2026年12月24日付案内に基づく内容です。</p>
<dl>
<div><dt>10錠包装の出荷停止はいつから、いつまでですか？</dt>
<dd>塩野義製薬の在庫がなくなる時点（2027年1月上旬の見込み）から、2027年4月上旬までの予定です。出荷再開の確定日は示されていません。</dd></div>
<div><dt>なぜ10錠包装の出荷を一時停止するのですか？</dt>
<dd>塩野義製薬は、当初の想定を上回る需要があったためと説明しています。</dd></div>
<div><dt>2錠包装の出荷は続きますか？</dt>
<dd>20mgのPTP2錠は通常どおり出荷を続けるとの案内です。実際の在庫や入荷状況は取引卸にご確認ください。</dd></div>
<div><dt>10mg錠や顆粒も対象ですか？</dt>
<dd>ゾフルーザ錠10mgとゾフルーザ顆粒2％分包は、今回の出荷一時停止の対象外です。{ingredient_link}</dd></div>
<div><dt>{category_question}</dt>
<dd>厚労省の区分はゾフルーザ錠20mgという品目全体の情報です。メーカーの一時停止予定は、そのうちPTP10錠に限った案内です。</dd></div>
<div><dt>メーカーの案内文はどこで確認できますか？</dt>
<dd><a href="#manufacturerNoticesTitle">塩野義製薬の原文リンクへ</a>（2026年12月24日掲載）。医療関係者向けの確認画面が表示される場合があります。</dd></div>
</dl></section>"""


STYLE = "<style>" + STOCK_STYLE + """
#package-supply .pack-source{display:flex;align-items:center;flex-wrap:wrap}
#package-supply .pack-source time{white-space:nowrap}
#package-supply .pack-source a{flex-basis:100%;max-width:100%;text-underline-offset:3px;gap:6px 10px;flex-wrap:wrap;padding:8px 0}
#package-supply .pack-source a span{background:#204fb7;color:#fff;border-radius:6px;padding:5px 10px}
#package-supply .pack-source a b,#xofluza-questions h2,#xofluza-questions dt{text-wrap:balance}
#package-supply .pack-source a b{word-break:keep-all;overflow-wrap:anywhere}
#package-supply li span{display:inline-block}
#package-supply .pack-links{display:flex;align-items:center;flex-wrap:wrap;gap:0 20px}
#package-supply .pack-links a{display:inline-flex;align-items:center;min-height:44px;font-size:.9375rem;font-weight:700;text-underline-offset:3px}
#package-supply .pack-source{scroll-margin-top:16px}
#xofluza-questions{scroll-margin-top:16px;overflow-wrap:anywhere}
#xofluza-questions p{font-size:.875rem;margin:0 0 12px}
#xofluza-questions dt{font-size:1rem}
#xofluza-questions dd{font-size:.9375rem;line-height:1.65;color:inherit}
#xofluza-questions a{font-weight:700;text-underline-offset:3px}
#package-supply summary{cursor:pointer;line-height:1.6;padding-block:10px;font-weight:700}
#package-supply a[data-dsn-event]{display:inline-flex;align-items:center;min-height:44px}
#package-supply [data-nosnippet]+p{margin:0}
#package-supply summary:focus-visible{outline:3px solid currentColor;outline-offset:2px}
</style>"""
