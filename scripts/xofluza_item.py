"""塩野義製薬の2026年12月24日・25日付案内。卸の報告と厚労省の品目区分は別に表示する。"""

from unicodedata import normalize

KEY = "6250047F2029"
EDITED = "2026-12-24"
PAGE_EDITED = "2026-12-25"  # 案内の掲載日・厚労省の基準日とは別
NOTICE = "https://med.shionogi.co.jp/news/package/2026/261224_pdf.html"
NOTICE_ID = "shionogi-xofluza-20mg-ptp10-20261224"
NOTICE_TITLE = "ゾフルーザ錠20mg PTP10錠 出荷一時停止のお知らせ"
# HTML掲載ページから開いた XFL_20261225.pdf（1ページ）の本文と包装コードを目視確認。
# PDF SHA-256: 8f3df3c678a173f54462deae54a0893f307c229ee71f79ad7e6f836c912eb677
STOCK_URL = "https://med.shionogi.co.jp/news/package/2026/261225_pdf.html"
STOCK_ID = "shionogi-xofluza-20mg-stock-20261225"
STOCK_DATE = "2026-12-25"
STOCK_TITLE = "ゾフルーザ錠20mgの在庫状況のお知らせ"
STOCK_SHA256 = "bb7cf068171cc7729bbe119953c6555865a02418ebd3335edfc94edf6e0577d8"


def stock_panel(*, detail):
    figures = """<div data-nosnippet><details><summary>PTP2錠の在庫数と比較条件を見る</summary>
<p>2026年12月24日時点で、PTP2錠の在庫は塩野義製薬の物流センターと医薬品卸の合計で<strong>約220万人分</strong>です。</p>
<p>塩野義製薬によると、これは2026年12月のゾフルーザ錠20mgの出荷量（10錠・2錠の両包装合計）を基準にすると、<strong>約2か月分</strong>に相当します。</p>
<p>個々の卸の在庫や、今後の入荷を保証するものではありません。納期は取引卸にご確認ください。</p>
</details></div>""" if detail else ""
    return f"""<aside class="xof-stock" id="xof-stock" aria-label="塩野義製薬の在庫情報">
<div class="pack-source"><span>塩野義製薬</span><time datetime="{STOCK_DATE}">2026年12月25日掲載</time>
<a href="{STOCK_URL}" data-dsn-event="official-source-open"><span>メーカーの原文</span><b>{STOCK_TITLE}</b></a></div>
<p>12月24日時点のPTP2錠の在庫について、塩野義製薬は十分な量を確保したと案内しています。PTP10錠の停止予定期間に変更はありません。</p>
{figures}</aside>"""


STOCK_STYLE = """
.xof-stock{margin-top:12px;border-top:1px solid #9bb9fa;padding:10px 0 4px;font-size:14px;line-height:1.6}
.xof-stock .pack-source{display:flex;flex-wrap:wrap;align-items:center;gap:4px 12px;font-weight:700}
.xof-stock .pack-source a{flex-basis:100%;font-weight:700;text-underline-offset:3px;text-wrap:balance;flex-wrap:wrap;gap:6px 10px;padding:8px 0}
.xof-stock .pack-source a span{background:#204fb7;color:white;border-radius:6px;padding:5px 10px}
.xof-stock details p{font-size:15px;line-height:1.7}
.xof-stock details strong{white-space:nowrap;font-variant-numeric:tabular-nums}
"""
# 公式掲載ページ（HTML）の照合値。医療関係者向けの文書は別途原文で確認。
SHA256 = "52dc8c6f6b2868ba0887c1ad4297619fe235f304218fe491cfc8a2416e5cb2df"
PRODUCT = "https://med.shionogi.co.jp/products/medicine/xofluza.html"
TITLE = "ゾフルーザ錠20mgの出荷停止はいつまで？10錠の予定と2錠の出荷状況｜医薬品供給ナビ"
DESCRIPTION = ("塩野義製薬の2026年12月24日付案内では、ゾフルーザ錠20mgのPTP10錠はメーカー在庫がなくなり次第"
               "（2027年1月上旬見込み）、同年4月上旬まで出荷一時停止の予定です。PTP2錠は出荷継続。"
               "バロキサビル マルボキシルの供給状況を掲載。")


def with_stock_description(description):
    return description + "12月25日発表のPTP2錠の在庫状況も確認できます。"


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
    stock = notice.get("url") == STOCK_URL
    expected = ((STOCK_ID, STOCK_URL, STOCK_SHA256, STOCK_DATE, STOCK_DATE, STOCK_TITLE) if stock else
                (NOTICE_ID, NOTICE, SHA256, EDITED, "2026-12", NOTICE_TITLE))
    fields = ("id", "url", "sha256", "listed_at", "announced_at", "title")
    if (tuple(notice.get(k) for k in fields) != expected or notice.get("maker") != "塩野義製薬"
            or notice.get("event_type") != "supply" or len(notice.get("targets", [])) != 1):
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
    if ten.get("unified_product_code") != "087-04272-6" or two.get("unified_product_code") != "087-04338-9":
        return False
    if stock:
        # 在庫の案内を新たな出荷区分の根拠にしない。
        return all("supply" not in p for p in packages)
    supply = ten.get("supply", {})
    return (supply.get("status") == "unconfirmed" and two.get("supply", {}).get("status") == "normal"
            and supply.get("plans") == [{"event": "stock_depletion", "timing": "2027年1月上旬見込み"}]
            and "2027年4月上旬まで" in supply.get("note", ""))


def panel(*, stock):
    """24日の出荷予定と25日に公表された在庫を区別し、停止・再開済みとは推定しない。"""
    return f"""<section id="package-supply" aria-labelledby="packHeading">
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
{stock_panel(detail=True) if stock else ""}
<div data-nosnippet><details><summary>卸の取扱情報（12月24日受付）</summary>
<p>「10錠包装は出荷停止、2錠包装のみ取り扱い」との現場報告がありました。卸ごとの対応はメーカー未確認です。発注可否は取引卸にご確認ください。</p></details></div>
<p><a href="{PRODUCT}" data-dsn-event="official-source-open">塩野義製薬の包装・JAN一覧</a></p>
</section>"""


def questions(status, *, link_ingredient, stock=False):
    """厚労省の現在区分と、文書の対象・期間を区別する。"""
    source_dates = "2026年12月24日・25日" if stock else "2026年12月24日"
    source_label = "12月24日は出荷予定、25日は在庫状況" if stock else "2026年12月24日掲載"
    category_question = ("厚労省ではなぜ「通常出荷」と表示されるのですか？" if status == "ok"
                         else "厚労省の供給区分と包装別の案内はどう違いますか？")
    ingredient_link = ('<br><a href="../ingredients/6250047.html" data-dsn-event="related-item-open">剤形・規格別の供給状況を見る</a>'
                       if link_ingredient else "")
    return f"""<section id="xofluza-questions" class="quick-answers" aria-labelledby="xofluza-faq-title">
<h2 id="xofluza-faq-title">出荷に関するよくある質問</h2>
<p>塩野義製薬の{source_dates}付案内に基づく内容です。</p>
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
<dd><a href="#manufacturerNoticesTitle">塩野義製薬の原文リンクへ</a>（{source_label}）。医療関係者向けの確認画面が表示される場合があります。</dd></div>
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
