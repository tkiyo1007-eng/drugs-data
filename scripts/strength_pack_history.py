"""旧包装の資料と、包装を特定しない品目別の記録を区別する。"""
from product_navigation import strength_rows


MHLW_SUPPLY_GUIDANCE_URL = "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/kenkou_iryou/iryou/kouhatu-iyaku/04_00003.html"

# 2026-12-22 照合。どちらも品目の記載であり、包装の status や停止日は補わない。
# 沢井の一覧 p.14（SHA256 f7ab0725e84542530f15ab4a3301d2388665cf9251139a12a31b6d527e41e10e）。
_SAWAI = dict(issuer="沢井製薬", date="2026-12-08", finding="通常出荷・出荷量減少",
              historyNote="当時は販売継続と案内されました。",
              url="https://med.sawai.co.jp/pdf/announce/announce20.pdf#page=14",
              link="沢井製薬の供給一覧（随時更新）")
# 厚労省 261221iyakuhinkyoukyu.xlsx 9123・9124行 ⑫⑯。改版でExcelが撤去されるため掲載元へ。
_TANABE = dict(issuer="厚労省", date="2026-12-21", finding="供給停止・在庫消尽済み",
               historyNote="この包装の実際の在庫消尽日は未確認です。",
               url=MHLW_SUPPLY_GUIDANCE_URL, link="厚労省の供給状況報告（随時更新）")
_SAWAI_HISTORY = ("sawai-rosuvastatin-4613-ptp140-202305", "2023-05",
                  "10eb39ca618cc315adfaa59229a6b3c33fba18c33ab2b451cccc649529312d70", True)
_TANABE_HISTORY = ("tanabe-levotomin-p20615-202607", "2026-07",
                   "b0a6025caac737866fa8e1008546dc4ccb9c852b5df0707de995a5a122cd7f41", False)
_REVIEWED = {
    "2189017F1154": (_SAWAI_HISTORY, _SAWAI, {
        "080359111": "PTP100錠", "080359128": "PTP500錠", "080359142": "バラ200錠"}),
    "1172014F2120": (_TANABE_HISTORY, _TANABE, {
        "128012312": "バラ1,000錠（ボトル）"}),
    "1172014F3070": (_TANABE_HISTORY, _TANABE, {
        "128012350": "バラ1,000錠（ボトル）"}),
}


def item_context(key, notice, code, label, reference):
    """確認した旧案内の該当包装だけに添える。続報には引き継がない。"""
    reviewed = _REVIEWED.get(key)
    if not reviewed:
        return None
    history, context, labels = reviewed
    if (history == (notice.get("id"), notice.get("announced_at"), notice.get("sha256"), reference)
            and code in labels and labels[code] == label):
        return context
    return None


def levotomin_history(product, rows):
    if product.get("slug") != "levotomin":
        return ""
    keys = {row["YJコード"].strip() for row in strength_rows(product, rows)}
    items = []
    if "1172014B1033" in keys:
        items.append(
            "<li><strong>レボトミン散10％　500g</strong><br>"
            "田辺三菱製薬は2016年5月、在庫限りでの販売中止を案内しました（No.P20017）。在庫消尽予定は2016年10月でした。"
            "実際の販売終了日は未確認です。当時のPDFは現在開けません。</li>")
    if "1172014D1077" in keys:
        items.append(
            "<li><strong>レボトミン顆粒10％　500g</strong><br>"
            "販売中止の有無と現在の出荷状況は未確認です。</li>")
    if not items:
        return ""
    return f"""<section class="intent sc-reference" id="levotomin-500g" tabindex="-1">
<h2>レボトミンの包装記録（500g）</h2>
<ul>{''.join(items)}</ul>
<p>上記の規格について、2016年3月保存の包装一覧には500gの記載があり、2019年7月保存の製品ページには100gのみが掲載されています。100gの在庫消尽情報は500gには適用できません。</p>
<a href="https://web.archive.org/web/20160302064529id_/http://medical.mt-pharma.co.jp/di/Code/JA/" rel="noreferrer" data-dsn-event="official-source-open">田辺三菱製薬の包装一覧（2016年3月保存）</a>
<a href="https://web.archive.org/web/20190724065600id_/https://medical.mt-pharma.co.jp/di/product/lev/" rel="noreferrer" data-dsn-event="official-source-open">田辺三菱製薬の製品ページ（2019年7月保存）</a></section>"""
