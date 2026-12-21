"""旧包装の資料は現在の出荷案内と別に扱う。"""
from product_navigation import strength_rows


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
