"""ダイフェン配合錠・配合顆粒の電子添文第22項。包装は出荷可否やJANの根拠にしない。"""

from unicodedata import normalize

EDITED = "2026-12-24"
SOURCE = "https://www.pmda.go.jp/PmdaSearch/iyakuDetail/ResultDataSetPDF/460028_6290100D1070_1_20#page=4"
# 同一の電子添文に記載された2剤形をYJ別に照合する。顆粒の600包もJANの有無によらず掲載。
PRESENTATIONS = {
    "6290100F2107": ("ダイフェン配合錠", "1錠", (
        ("PTP100錠", "10錠×10"),
        ("PTP600錠", "10錠×60"),
    )),
    "6290100D1070": ("ダイフェン配合顆粒", "1g", (
        ("バラ100g", "缶"),
        ("1g×100包", "分包"),
        ("1g×600包", "分包・乾燥剤入り"),
    )),
}


def matches(row):
    presentation = PRESENTATIONS.get(row.get("YJコード"))
    if not presentation:
        return False
    name, spec, _ = presentation
    return (normalize("NFKC", row.get("商品名") or "").strip() == name
            and normalize("NFKC", row.get("規格") or "").strip() == spec
            and (row.get("一般名") or "").strip() == "スルファメトキサゾール・トリメトプリム"
            and (row.get("製造メーカー") or "").strip() == "鶴原製薬"
            and (row.get("販売メーカー") or "").strip() == "鶴原製薬")


def panel(row):
    if not matches(row):
        return ""
    _, _, packages = PRESENTATIONS[row["YJコード"]]
    lines = "".join(f'<tr><th scope="row">{label}<small>{detail}</small></th><td>未確認</td></tr>'
                    for label, detail in packages)
    return (f'<section id="package-supply" aria-labelledby="packHeading">'
            f'<div class="pack-source"><span>鶴原製薬　2026年6月改訂</span>'
            f'<a href="{SOURCE}" data-dsn-event="official-source-open">電子添文（第22項）</a></div>'
            '<h2 id="packHeading">包装別の出荷状況</h2>'
            '<table aria-labelledby="packHeading"><thead><tr><th scope="col">包装</th>'
            f'<th scope="col">出荷対応</th></tr></thead><tbody>{lines}</tbody></table>'
            '<p>電子添文で包装を確認しました。各包装の受注可否は取引先の卸にご確認ください。</p></section>')


def metadata(row):
    """供給区分と出荷量は品目全体の公表値だけを読み、包装への転用を避ける。"""
    if not matches(row):
        return "", ""
    from generate_item_pages import STATUSES, STRENGTH_STATUS, supply_metadata_values

    name, _, packages = PRESENTATIONS[row["YJコード"]]
    labels = "・".join(label for label, _ in packages)
    title = f"{name}の供給状況と出荷量｜{labels}｜医薬品供給ナビ"
    status = STRENGTH_STATUS.get((row.get("供給状況") or "").strip())
    volume = normalize("NFKC", supply_metadata_values(row).get("出荷量状況", ""))
    facts = [STATUSES[status]["label"]] if status else []
    if volume in {"A.出荷量通常", "Aプラス.出荷量増加", "B.出荷量減少", "C.出荷停止", "D.薬価削除予定"}:
        facts.append(volume.split(".", 1)[1])
    official = f'厚労省の品目全体の公表情報は「{"・".join(facts)}」です。' if facts else ""
    return title, f"{name}（鶴原製薬）。{official}電子添文記載の{labels}について、包装別の出荷状況は未確認です。"
