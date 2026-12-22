"""原文と販売経路を照合した品目だけ、検索見出しと本文冒頭を一緒に編集する。"""
from html import escape
from typing import NamedTuple
from unicodedata import normalize


CAF = "2229114F2039"
ACT = "2699703M1039"
ZES = "2649865N1023"
LAG = "3999001Q6029"
EDITED = "2026-12-19"


class Review(NamedTuple):
    notice_id: str
    digest: str
    month: str
    seller: str
    status: str
    packages: tuple
    subject: str
    answer: str


# 異なる文書・対象包装・品目区分に、確認済みの見出しを使い回さない。
REVIEWS = {
    CAF: Review(
        "viatris-cafcode-ptp-202612", "adeeb8714b5ffe39a3137de52a3f6764025c05b3aedfeffea3b08edaa4b07bb1",
        "2026-12", "ヴィアトリス製薬合同会社", "ok", (("PTP100錠", "normal"), ("PTP1,000錠", "stopped")),
        "PTP100錠は通常出荷再開、PTP1,000錠は供給停止継続",
        "ヴィアトリス製薬の2026年12月案内では、PTP100錠は12月4日から特約店の通常受注を再開。PTP1,000錠は供給停止が続いています。"),
    ACT: Review(
        "nipro-pharma-actosin-maruho-discontinued-202609", "588a9248855fee2853143847678012ac4bab5dafbe88b717a4f68aa7316cd61b",
        "2026-09", "マルホ", "limited", tuple((p, "limited") for p in ("30g×1", "30g×10", "200g×1", "200g（瓶）")),
        "マルホ取扱分の販売中止予定と経過措置期限",
        "マルホは2026年9月、取扱4包装を在庫がなくなり次第販売中止と案内。出荷終了は2027年8月予定、経過措置期限は2028年3月31日です。"),
    ZES: Review(
        "mikasa-zestac-discontinuation-202601", "705ed60e483162bb817f4762b8a1ada141e9496425e67d9199e58a3a3e299248",
        "2026-01", "三笠製薬", "limited", tuple((p, "unconfirmed") for p in ("25g×10本", "25g×50本", "50g×10本", "50g×50本")),
        "販売中止の理由と4包装の予定・経過措置期限",
        "三笠製薬は2026年1月、原薬の安定調達が難しいため4包装を在庫消尽後に販売中止と案内。経過措置期限は2027年3月末予定。実際の販売終了日は未確認です。"),
    LAG: Review(
        "sanwa-lagnos-nf-202612", "7be0984f90812c9ee2fc4e5fd94b1f065e204b53b5705de7c9cf7230eae76395",
        "2026-12", "三和化学研究所", "limited", (("12g×84包", "limited"),),
        "出荷調整の理由と解除見込み",
        "三和化学研究所は2026年12月、他社品の限定出荷などで増産後も注文に応じきれず、12g×84包の限定出荷を継続と案内。解除日は未定です。"),
}


def lagnos_december(match):
    notice = match["notice"]
    return (notice.get("collection_mode") == "manual"
            and notice.get("id") == REVIEWS[LAG].notice_id and notice.get("sha256") == REVIEWS[LAG].digest
            and notice.get("url") == "https://med.skk-net.com/significant/item/LAGNF2612i.pdf"
            and notice.get("listed_at") == "2026-12-01" and notice.get("verified_at") == "2026-12-22"
            and notice.get("manufacturer_status") == "③限定出荷（他社品の影響）"
            and notice.get("manufacturer_volume") == "Aプラス 出荷量増加"
            and [(p.get("package"), p.get("unified_product_code")) for p in match["target"]["packages"]]
                == [("12g×84包", "086220569")])


def reviewed(key, match, seller, status):
    review = REVIEWS.get(key)
    if not review or not match or match.get("daily_limit") or match.get("source_changed"):
        return False
    notice, target = match["notice"], match["target"]
    packages = tuple((p["package"], (p.get("supply") or {}).get("status")) for p in target["packages"])
    return (review.notice_id == notice.get("id") and review.digest == notice.get("sha256")
            and review.month == notice.get("announced_at") and review.seller == seller
            and review.status == status and review.packages == packages
            and (key != ACT or target.get("seller") == seller)
            and (key != LAG or notice.get("resumption") == "限定出荷解除日 未定"))


def metadata(key, name, status_label):
    review = REVIEWS[key]
    name = normalize("NFKC", name)
    official = "" if key == CAF else f"｜厚労省：{status_label}"
    return (f"{name}｜{review.subject}{official}｜医薬品供給ナビ",
            f"{name}。{review.answer}厚労省の品目全体の区分は「{status_label}」。メーカー原文を掲載。")


def overview(key, match):
    """販売元・包装別の結論。品目全体の公表区分は別に表示。"""
    url = escape(match["notice"]["url"])
    if key == CAF:
        heading = "包装で異なる出荷状況"
        body = ('<dl class="package-status-list"><div data-package-status="normal"><dt>PTP100錠</dt><dd>通常出荷再開</dd></div>'
                '<div data-package-status="stopped"><dt>PTP1,000錠</dt><dd>供給停止継続</dd></div></dl>'
                '<p>100錠は2026年12月4日から特約店の通常受注を再開。バラ1,000錠については記載がありません。</p>')
        label = "ヴィアトリス製薬の原文（2026年12月・日本感染症学会掲載）"
    elif key == ACT:
        heading = "マルホ取扱分の販売中止予定"
        scope = "、".join(escape(p["package"]) for p in match["target"]["packages"])
        body = ('<p>在庫がなくなり次第、次の4包装を販売中止。</p>'
                f'<p>{scope}</p><dl class="package-status-list">'
                '<div><dt>出荷終了</dt><dd>2027年8月予定</dd></div>'
                '<div><dt>経過措置期限</dt><dd>2028年3月31日</dd></div></dl>')
        label = "マルホの原文（2026年9月）"
    else:
        return ""
    return ('<section class="package-brief stbox supp-notice official-packages" aria-labelledby="packageBriefTitle">'
            f'<h2 id="packageBriefTitle">{heading}</h2>{body}'
            f'<a class="source-link" data-dsn-event="official-source-open" href="{url}">{label}</a></section>')
