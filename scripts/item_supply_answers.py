"""販売中止・出荷調整を調べに来た人向けの、資料照合済みの要点。

本文、検索説明、共有用メタ情報に同じ回答を使う。厚労省の品目区分はCSVから別に表示。
"""
from hashlib import sha256
from html import escape
import json
from typing import NamedTuple
from unicodedata import normalize
from urllib.parse import quote


EDITED = "2026-12-19"
MONILAC = "3999001Q2058"
ECLAR = "2646729M1048"
BREDININ = "3999002F4020"
CLEARAMIN = "1149109F1034"
REMICUT = "4490013M2034"
INSIDE = "2649719S1223"
BETASELEMIN = "2459100F1197"
NALFURAFINE = "1190015F1038"


class Source(NamedTuple):
    label: str
    url: str
    digest: str


class Answer(NamedTuple):
    name: str
    maker: str
    seller: str
    status: str
    deadline: str
    subject: str
    summary: str
    detail: str
    sources: tuple
    # メーカー案内に紐づく場合は先頭の資料と照合する。
    notice_id: str = ""
    packages: tuple = ()
    headline: str = ""
    manual_link: tuple = ()


ANSWERS = {
    BREDININ: Answer(
        "ブレディニンOD錠50", "旭化成セラピューティクス", "旭化成セラピューティクス", "limited", "",
        "販売中止と卸への出荷終了予定",
        "PTP100錠は販売中止の対象です。旭化成セラピューティクスは2027年4月をめどに卸への出荷を終える予定です。",
        "2026年10月14日からの限定出荷は、想定を上回る注文が続いたためです。販売中止の具体的な理由と最終出荷日は未確認です。"
        "経過措置への移行は2027年4月、薬価削除は2028年4月の予定です。",
        (Source("旭化成の販売中止案内（2026年5月）",
                "https://akp-pharma-digital.com/info/products/pdf/bredinin_od_discontinued.pdf",
                "1e14f84aff1abdf96eaf81b31db9ab816c128e8e33c3aa1bc33e9236e756741c"),
         Source("限定出荷の案内（2026年10月）",
                "https://akp-pharma-digital.com/info/products/pdf/bredinin_od_limited_shipment_202610.pdf",
                "e788f3a7d9e3dc904921a2d02ab9c98d4f473307f53aa07472051d6b68382cd7")),
        "asahi-bredinin-od25-50-discontinuation-202605", ("PTP100錠",),
        headline="PTP100錠は販売中止予定。 卸への出荷は2027年4月をめどに終了"),
    CLEARAMIN: Answer(
        "クリアミン配合錠A1.0", "日医工", "日医工", "stopped", "",
        "出荷一時停止の理由と再開見通し",
        "日医工が案内したのはPTP100錠・PTP500錠の出荷一時停止です。製造委託先の設備が老朽化し、製造の継続が難しくなったためです。",
        "日医工の2026年12月17日付一覧でも供給停止で、再開時期は未定です。販売中止の発表は確認できていません。"
        "厚労省の公表理由は「原材料調達上の問題」です。",
        (Source("日医工の出荷一時停止案内（2025年1月）",
                "https://www.nichiiko.co.jp/medicine/file/01850/information/20250129cI1.pdf",
                "82499c87d898acfa8200d54887e08941b1b9f48d1dc0b59288bc8d235a37784c"),
         Source("日医工の供給状況（2026年12月17日・Excel 251行）",
                "https://www.nichiiko.co.jp/medicine/significant/data/20261217.xlsx",
                "ed2615f43db2ce713bd18d27046d34ab93198ea62a76df0595dc3cffa6952826")),
        headline="PTP100錠・PTP500錠　出荷一時停止。再開時期は未定"),
    REMICUT: Answer(
        "レミカットカプセル2mg", "興和", "興和", "stopped", "R9.3.31まで",
        "販売中止の対象包装と経過措置期限",
        "興和はPTP100カプセル・PTP500カプセルを在庫限りで販売中止と案内しました。経過措置期限は2027年3月31日です。",
        "2mgのメーカー在庫終了は2026年11月頃の予定でした。具体的な中止理由と実際の販売終了日は未確認です。"
        "メーカーの案内に製造終了日の記載はありません。",
        (Source("厚労省の薬価リスト（2026年12月・61ページ）",
                "https://www.mhlw.go.jp/topics/2026/04/dl/tp20261215-01_01.pdf#page=61",
                "c6404f1499ddde13f9093a979faefd8ec33145ff6b3ce0e7243fa4b8572cb09d"),),
        headline="PTP100・500カプセル　メーカー在庫限りで販売中止",
        # 検索経由で本文を照合。直接取得時は職種の確認画面となるため、そのHTMLをPDFのハッシュに使わない。
        manual_link=("興和の販売中止案内（2025年7月・職種確認あり）",
                     "https://medical.kowa.co.jp/asset/pdf/info/2507stop_rmc.pdf#page=1")),
    INSIDE: Answer(
        "インサイドパップ70mg", "久光製薬", "久光製薬", "ok", "",
        "販売中止の対象2包装と経過措置期限",
        "久光製薬は280枚（7枚×40袋）と560枚（7枚×80袋）を在庫限りで販売中止と案内しました。経過措置期限は2027年3月31日です。",
        "4月の案内では最終供給は2026年11月の予定でした。具体的な中止理由と実際の販売終了日は未確認です。"
        "厚労省の「通常出荷」は卸や薬局の在庫を示すものではありません。",
        (Source("久光製薬の販売中止案内（2026年4月）",
                "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/260403.pdf",
                "e31f085027aa2ed41bfbbfebce48c5f8d1e81fb80a478b3de8f890ec4327a12b"),
         Source("久光製薬の経過措置満了日のお知らせ（2026年11月）",
                "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/261118.pdf",
                "9543a3620367dfc5034b4ed4cc62193f2aa00b014a5ad168743db15687a33a43")),
        "hisamitsu-topical-discontinued-202604", ("280枚", "560枚"),
        headline="280枚・560枚　メーカー在庫限りで販売中止"),
    BETASELEMIN: Answer(
        "ベタセレミン配合錠", "東和薬品", "東和薬品", "limited", "",
        "販売中止の理由と包装別の在庫終了予定",
        "東和薬品は安定供給の見通しが立たず、在庫限りで販売中止と案内しました。在庫終了はPTP100錠が2027年9月、PTP1,000錠が同年7月の予定です。",
        "バラ1,000錠は2026年10月の案内時点でメーカー在庫なし。実際の販売終了日は未確認です。経過措置の満了は2028年3月末の予定です。",
        (Source("東和薬品の販売中止案内（2026年10月）",
                "https://med.towayakuhin.co.jp/medical/product/fileloader.php?id=83756&t=4&f="
                + quote("20261029_ベタセレミン配合錠_販売中止のお知らせ.pdf"),
                "3b0ac8739ddb6a7b62468f66f6df553d0cfea522080ff42e1504fc0fcc2313b4"),),
        "towa-betaselemin-discontinuation-20261029", ("PTP100錠", "PTP1000錠", "バラ1000錠"),
        headline="販売中止案内　PTP100錠は2027年9月、PTP1,000錠は同年7月に在庫終了予定"),
    NALFURAFINE: Answer(
        "ナルフラフィン塩酸塩OD錠2.5μg「サワイ」", "沢井製薬", "沢井製薬", "limited", "",
        "出荷調整の理由と限定出荷での再開",
        "沢井製薬は2026年12月7日にPTP14錠とPTP140錠の出荷を再開しました。安定供給に必要な在庫が十分に確保できず、限定出荷です。",
        "11月は出荷前の試験で規格を満たさないロットがあり、在庫消尽後の一時停止を案内していました。"
        "出荷量は12月の再開案内では「減少」、厚労省の品目データでは「通常」です。再開案内に限定出荷の解除時期の記載はありません。",
        (Source("沢井製薬の出荷再開案内（2026年12月）",
                "https://med.sawai.co.jp/file/pr27_4623_2.pdf",
                "5ea29ed0592cf25f474591f4c2ff149f1483b59f2cb7e8724cf970d7127b8d13"),
         Source("出荷停止の案内（2026年11月）",
                "https://med.sawai.co.jp/file/pr27_4623_1.pdf",
                "32b568910851d3f61afd35445d5927d334312b3b7e3c78cc615dcfa7a317bfde")),
        headline="PTP14錠・PTP140錠　2026年12月7日に限定出荷で再開"),
    "2189008F1465": Answer(
        "プロブコール錠250mg「サワイ」", "沢井製薬", "沢井製薬", "stopped", "",
        "販売中止の理由と経過措置の予定",
        "沢井製薬は安定供給と生産効率の改善に向けて製品構成を見直し、PTP100錠の販売中止を案内しました。",
        "2026年8月の案内では、在庫消尽は2026年10月、経過措置の満了は2028年3月の予定です。実際の販売終了日は未確認です。",
        (Source("沢井製薬の販売中止案内（2026年8月）", "https://med.sawai.co.jp/file/pr28_198_3.pdf",
                "af1207fca63483f98e9452062322f44580be485f3d232995684d4e8efc92dfce"),),
        "sawai-probucol-202608", ("PTP100錠",)),
    "2669701Q1040": Answer(
        "ウレパールローション10%", "大塚製薬工場", "大塚製薬", "stopped", "R9.3.31まで",
        "販売中止の記録と経過措置期限",
        "病院の資料で20gと50gの販売中止を確認しました。厚労省の薬価リストではローション10%の経過措置期限は2027年3月31日です。",
        "メーカーの販売中止理由と実際の販売終了日は未確認です。クリームは別品目です。",
        (Source("厚労省の薬価リスト（2026年12月・20ページ）",
                "https://www.mhlw.go.jp/topics/2026/04/dl/tp20261204-01_03.pdf#page=20",
                "1cade625a3f7b834ed0ddc0f6bca11a7d997a5bd2a1f7adccd9c36959d9989fb"),
         Source("20g　奈良県立医科大学附属病院（2026年6月・3頁）",
                "https://pha-h.naramed-u.ac.jp/cms/wp-content/themes/tmpl/img/upload/682aa336adb3edb9c676458a3f44bab0.pdf#page=3",
                "c0f5aa1bc4ff1b3cfde98a2f78b991619ef5b23ebf665ff6d27d9d151362699f"),
         Source("50g　岐阜大学医学部附属病院（2025年12月・3頁）",
                "https://www.gifu-upharm.jp/wordpress/wp-content/themes/gifu_u_child/img/"
                + quote("薬薬連携/院外採用薬品/2025年/12.8/院外処方医薬品連絡リスト 20251208.pdf") + "#page=3",
                "c442ddca5526ce0a4eb1ccb3dd465533588c6ae143a2e23139255d440aef5710"))),
    "2649801M1028": Answer(
        "グリメサゾン軟膏", "藤永製薬", "第一三共", "stopped", "",
        "販売中止の対象包装と経過措置期限",
        "販売中止の対象は5g×10本、10g×10本、100g瓶です。第一三共の2026年11月の案内で、経過措置期限は2027年3月31日と確認できます。",
        "5月の案内では2026年10月に販売中止の予定で、在庫状況により前後します。具体的な中止理由と実際の販売終了日は未確認です。",
        (Source("第一三共の案内（2026年11月・藤永製薬掲載）",
                "https://fujinaga-pharm.co.jp/medical/pdf/hanbaisyuryo/ntm_gm_01_20261120.PDF",
                "8787d9a0034d6997352ed6290418b52ba8684c2ebf865125914ff30259d2efb4"),
         Source("販売中止の案内（2026年5月）",
                "https://fujinaga-pharm.co.jp/medical/pdf/hanbaisyuryo/ds_gm_01_20261109.PDF",
                "a87c531dcd0e24df0a5c6f9ce331a3d239cb342927e1bf4899a62a4b4659368f")),
        "fujinaga-glymesason-transitional-measure-202611",
        ("5g×10本（アルミチューブ）", "10g×10本（アルミチューブ）", "100g（瓶）")),
    MONILAC: Answer(
        "モニラック・シロップ65%", "丸石製薬", "丸石製薬", "limited", "",
        "出荷調整後の出荷停止と再開見通し",
        "丸石製薬は2026年12月17日、300mLと10mL分包×84包の出荷停止を公表しました。原薬の一部変更承認申請への対応に時間がかかり、案内時点で再開の見通しは立っていません。",
        "10月に示された12月下旬の再開見込みは変更されました。12月17日は掲載日で、出荷停止の実施日は記載されていません。",
        (Source("丸石製薬の出荷停止案内（2026年12月）",
                "https://www.maruishi-pharm.co.jp/medical/media/monilac-syrup_syukkateisi_20261216.pdf",
                "582d94a1715c74364bcc81a563832bde3433a64f7f05e17c4781f3ec0535dc04"),
         Source("丸石製薬の出荷状況一覧（2026年12月17日・6、7番）",
                "https://www.maruishi-pharm.co.jp/medical/media/syukkajokyo_20261216.pdf",
                "a56275b6ec0c3f942708d62f03dccbef5b912cc33feb32ec987837e024cb34e5")),
        "maruishi-monilac-shipment-stop-202612", ("300mL（プラスチック容器）", "10mL分包×84包（21包×4）")),
    "3179107F1041": Answer(
        "ビタダン配合錠", "メディサ新薬", "沢井製薬", "stopped", "",
        "販売中止と経過措置の延長見込み",
        "沢井製薬の販売中止案内はPTP100錠とPTP1,000錠が対象です。経過措置期限は2027年3月31日。延長は見込みで、確定していません。",
        "2026年1月の案内では在庫消尽は同年12月の見込みです。具体的な中止理由と実際の販売終了日は未確認です。11月の案内では、2027年3月の官報告示で延長される見込みとしています。",
        (Source("沢井製薬の販売中止案内（2026年1月）", "https://med.sawai.co.jp/file/pr28_169_2.pdf",
                "fcbdb73cad2d07604759f004c4539f5e396de9b20f7bf5f01542d5026167cb86"),
         Source("沢井製薬の経過措置案内（2026年11月・表の※）", "https://med.sawai.co.jp/file/keika/open/keika_71.pdf",
                "22eeb66903b8fdee943ae0f0425ff44b3df28954b4de29fbac56644ab7865b81")),
        "verified-discontinuation-36bea97484f84831", ("PTP100錠", "PTP1000錠")),
    "2189017F6024": Answer(
        "ロスバスタチンOD錠10mg「トーワ」", "東和薬品", "東和薬品", "stopped", "R9.3.31まで",
        "販売中止の理由と経過措置期限",
        "東和薬品は安定供給のため2.5mgと5mgに集約し、10mgのPTP100錠を在庫限りで販売中止と案内しました。経過措置期限は2027年3月31日です。",
        "在庫終了は2026年4月の予定でしたが、実際の販売終了日は未確認です。12月の資料では、10mgは延長願を提出しない品目に掲載されています。",
        (Source("東和薬品の経過措置移行案内（2026年3月）",
                "https://med.towayakuhin.co.jp/medical/product/fileloader.php?id=82067&t=4&f="
                + quote("20260306-経過措置移行のお知らせ.pdf"),
                "2b02e88fb88b3a8015ff0c64994e0c2f80b40d1577dc10f47d081bdf274fa6e5"),
         Source("東和薬品の販売中止案内（2025年10月）",
                "https://med.towayakuhin.co.jp/medical/product/fileloader.php?id=81254&t=4",
                "92b6eb3df9f8e84f7ef290bb66e724a636ee59f40998bcd9dbddfc8746cbf930"),
         Source("延長願を提出しない品目（2026年12月・2ページ）",
                "https://med.towayakuhin.co.jp/medical/product/fileloader.php?id=83999&t=4#page=2",
                "b962df9c62b506fdf5ba7d92c1038ccf2f0095af69fa28c2967bf18fc022a316")),
        "discontinuation-reviewed-a97dda39a897e7cc"),
    ECLAR: Answer(
        "エクラー軟膏0.3%", "久光製薬", "鳥居薬品・久光製薬", "limited", "",
        "販売中止の対象3包装と経過措置期限",
        "久光製薬が販売中止を案内したのは5g×10本、10g×10本、500gボトルです。経過措置期限は2027年3月31日です。",
        "9月の案内では2026年11月の最終供給をもって販売中止の予定です。具体的な理由と実際の販売終了日は未確認です。",
        (Source("久光製薬の販売中止案内（2026年4月）", "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/260403.pdf",
                "e31f085027aa2ed41bfbbfebce48c5f8d1e81fb80a478b3de8f890ec4327a12b"),
         Source("最終供給予定（2026年9月）", "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/260901.pdf",
                "cf46e588a4ecd8a7324f6538f8a6547ec77ff5610977a5ac982cdffd3d72afaf"),
         Source("経過措置満了日（2026年11月）", "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/261118.pdf",
                "9543a3620367dfc5034b4ed4cc62193f2aa00b014a5ad168743db15687a33a43")),
        "hisamitsu-topical-discontinued-202604", ("5g×10本", "10g×10本", "500gボトル")),
}


# 今回の根拠以外に照合済みの資料。別の案内が加わったら要点を再確認する。
MONILAC_HISTORY = (
    "maruishi-monilac-package-followup-20261116",
    "maruishi-monilac-package-followup-20261102",
    "maruishi-monilac-package-plan-202610",
)
ADDITIONAL_NOTICES = {
    BREDININ: ("asahi-bredinin-od25-50-limited-202610",),
    BETASELEMIN: ("towa-supply-list-20261119",),
    MONILAC: MONILAC_HISTORY,
    "2649801M1028": ("fujinaga-glymesason-discontinued-202605",),
    "2189008F1465": ("sawai-supply-list-20261124",),
}


# 同じPDFでもYJごとに対象包装が異なる。複数品目を含む資料は品目IDも照合する。
REVIEWED_FACTS = {
    (INSIDE, "hisamitsu-topical-discontinued-202604"): "720bc8b4027ba362eb1c59a2b9325ae022dc49686a285915d0882e6429eea519",
    (BREDININ, "asahi-bredinin-od25-50-discontinuation-202605"): "430d56ae55fb5b19232ed2de4d0492d1d2bdd34162708f53420b123244e867ff",
    (BREDININ, "asahi-bredinin-od25-50-limited-202610"): "fea53ae22c7a2991122aac680729b93b95a631cf686bef2f27f9abf2ba67b4cc",
    (BETASELEMIN, "towa-betaselemin-discontinuation-20261029"): "a52d77b4730aa7c7c27bf836c2898e4f7debec4e0cb68f846609bcceb362977f",
    "maruishi-monilac-shipment-stop-202612": "5c776cbd0f9330cc86c0b649e619b03cf648798e08dfc64be7a405b0777337ce",
    "fujinaga-glymesason-transitional-measure-202611": "41d839d7e5425f0ce678db8c6193abdab8f8d2a84f1277bfaef80f5eedcec185",
    "fujinaga-glymesason-discontinued-202605": "e8caa35f8d428e5fe87b291b319ccfa482dfa2cad80a5acc90fb915375e247b3",
    "verified-discontinuation-36bea97484f84831": "ac18034a061c7ed681a25341bc5b98cc6ff6d415c25b1e85fe81f6d18fa46c83",
    "discontinuation-reviewed-a97dda39a897e7cc": "cfbb21b573baff28472bc7d45503c402c9c7410b2de841afe8e7086d732a17b5",
    (ECLAR, "hisamitsu-topical-discontinued-202604"): "09c225938eebfd400bd0687cf3d3b438c4c77995d17d48df92e3d2f58a2a743f",
    "sawai-probucol-202608": "d8d239bb3407f1029effa7fbe211c4c9f5db2bc01119105d6e9b5f2710ea87f3"
}


def notice_signature(notice, target):
    """PDFが同じでも包装、計画、再開見込みなどの読取内容を訂正した場合は要点を再確認。"""
    facts = {k: notice.get(k) for k in ("announced_at", "listed_at", "event_type", "maker",
                                       "reason", "maker_supply_status", "resumption", "cautions")}
    facts["target"] = target
    return sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# 薬価削除予定以外の資料は、公表理由・見込み・出荷量も確認時と一致する場合だけ併記。
SUPPLY_FACTS = {
    MONILAC: ("２．原材料調達上の問題", "B．出荷量減少"),
    BREDININ: ("８．その他の理由", "A．出荷量通常"),
    BETASELEMIN: ("３．製造トラブル（製造委託を含む）", "A．出荷量通常"),
    CLEARAMIN: ("２．原材料調達上の問題", "C．出荷停止"),
    NALFURAFINE: ("４．品質トラブル（製造委託を含む）", "A．出荷量通常"),
}
# 予定月の経過や経過措置への移行後は原文を再確認する。
REVIEW_THROUGH = {
    "2189008F1465": "2028-03-31",
    BREDININ: "2027-03-31",
    BETASELEMIN: "2027-06-30",
    CLEARAMIN: "2027-03-31",
    NALFURAFINE: "2027-03-31",
}


def reviewed_answer(row, matches, bulletins, lifecycle, day, *, dated_pdf_check=None):
    """変更を検知したときは過去の説明を検索見出しに残さない。"""
    key = row.get("YJコード")
    a = ANSWERS.get(key)
    if not a or (bulletins or {}).get("status") not in {"ok", "partial"} or (lifecycle or {}).get("source_changed"):
        return None
    if (normalize("NFKC", row["商品名"].strip()) != a.name or row.get("製造メーカー") != a.maker
            or row.get("販売メーカー") != a.seller or (row.get("経過措置期限") or "").strip() != a.deadline):
        return None
    if key in SUPPLY_FACTS:
        reason, volume = SUPPLY_FACTS[key]
        if row.get("理由") != reason or row.get("代替候補") != f"解除/解消見込み: ウ. 未定 / 出荷量状況: {volume}":
            return None
    elif key == INSIDE:
        if row.get("理由") != "７．－" or row.get("代替候補") != "解除/解消見込み: エ. － / 出荷量状況: D．薬価削除予定":
            return None
    elif row.get("理由") != "６．薬価削除" or "薬価削除予定" not in (row.get("代替候補") or ""):
        return None
    if key != MONILAC and day > REVIEW_THROUGH.get(key, "2027-03-31"):
        return None
    documents = {s.url.split("#")[0]: s.digest for s in a.sources}
    if lifecycle and (lifecycle.get("source_url") not in documents
                      or lifecycle.get("state") != "discontinuation_announced"):
        return None
    # 未登録という一覧上の注記は、手動照合したPDFの変更・再取得失敗と区別。
    for field in ("items", "document_checks"):
        for check in bulletins.get(field, ()):
            if a.manual_link and check.get("url") == a.manual_link[1].split("#")[0]:
                return None  # 自動照合でこの資料の版が新たに取得された場合も再確認
            digest = documents.get(check.get("url"))
            if not digest:
                continue
            if check.get("sha256") and check["sha256"] != digest:
                return None
            if (check.get("review_status") == "needs_review"
                    and check.get("review_reason") != "検証済み原典registryへの登録がない"):
                # 掲載先・内容・最終照合結果を既存の照合手順で確認。日次上限と取得失敗は別扱い。
                if (key == BETASELEMIN and field == "items" and dated_pdf_check
                        and check.get("review_reason") == "原典hashの今回確認が未完了。前回内容は保持"
                        and any(m["notice"]["id"] == a.notice_id and dated_pdf_check(m["notice"], bulletins)
                                for m in matches)):
                    continue
                return None
            if field == "document_checks" and check.get("status") != "ok":
                return None
    expected = set(ADDITIONAL_NOTICES.get(key, ()))
    if a.notice_id:
        expected.add(a.notice_id)
    if len(matches) != len(expected) or {m["notice"]["id"] for m in matches} != expected:
        return None
    for match in matches:
        notice, target = match["notice"], match["target"]
        if match["source_changed"]:
            return None
        primary = notice["id"] == a.notice_id
        if not primary and notice["id"] not in {"fujinaga-glymesason-discontinued-202605", "asahi-bredinin-od25-50-limited-202610"}:
            continue
        source = a.sources[0 if primary else 1]
        packages = target["packages"]
        if (notice["url"] != source.url or notice["sha256"] != source.digest
                or target.get("maker") != a.maker or target.get("seller", a.seller) != a.seller
                or tuple(p["package"] for p in packages) != a.packages):
            return None
        expected_digest = REVIEWED_FACTS.get((key, notice["id"]), REVIEWED_FACTS.get(notice["id"]))
        if notice_signature(notice, target) != expected_digest:
            return None
    return a


def content(a, status_label):
    title = f"{a.name}｜{a.subject}｜医薬品供給ナビ"
    desc = f"{a.name}。{a.summary}厚労省の品目全体の区分は「{status_label}」です。"
    references = [(s.label, s.url) for s in a.sources]
    if a.manual_link:
        references.insert(0, a.manual_link)
    links = "".join(f'<a class="source-link" data-dsn-event="official-source-open" href="{escape(url)}">'
                    f'{escape(label)}</a>' for label, url in references)
    section = ('<section class="package-brief supply-answer" aria-labelledby="packageBriefTitle">'
               f'<h2 id="packageBriefTitle">{escape(a.subject)}</h2>'
               f'<p>{escape(a.summary)}</p><p>{escape(a.detail)}</p>'
               f'<div class="answer-sources">{links}</div></section>')
    return title, desc, section


STYLE = """<style>
.answer-strength{display:inline-block;white-space:nowrap}
.answer-status{display:flex;flex-wrap:wrap;align-items:center;gap:5px 10px;font-size:.85rem;margin-bottom:6px}
.answer-status .tag{margin:0}
.supply-answer{border:1px solid #c4d6fa;border-left:4px solid #3563c7;padding:14px 16px;
 background:#f4f8ff;color:#192f54;border-radius:12px;margin:14px 0;overflow-wrap:anywhere}
.supply-answer h2{font-size:1.08rem;line-height:1.55;margin:0 0 6px;color:inherit}
.supply-answer p{font-size:.96rem;line-height:1.7;margin:0;color:inherit}
.supply-answer p+p{margin-top:6px;font-size:.9rem}
.answer-sources{display:flex;flex-wrap:wrap;gap:0 16px;margin-top:9px;border-top:1px solid #cfddf6}
.supply-answer .answer-sources a{display:flex;align-items:center;min-height:44px;margin:0;padding:4px 0;
 font-size:.88rem;line-height:1.5;font-weight:600;color:#214eba;text-underline-offset:3px;text-decoration:underline}
@media(prefers-color-scheme:dark){
 .supply-answer{background:#162b49;border-color:#45648c;border-left-color:#84b4ff;color:#eef5ff}
 .supply-answer .answer-sources a{color:#bcd6ff}.answer-sources{border-color:#45648c}}
</style>"""


LEAD_STYLE = """<style>
.answer-lead,.intro .caution{word-break:keep-all;overflow-wrap:anywhere}
.answer-lead,.intro p:has(> .caution),.intro h1{text-wrap:balance}
.answer-lead{font-size:1rem;color:#783c07;background:#fff3d7;padding:6px 10px;margin:8px 0;
 border-left:3px solid #c67a0b;line-height:1.55;font-weight:700;overflow-wrap:anywhere}
@media(prefers-color-scheme:dark){.answer-lead{color:#ffe6b8;background:#403322;border-color:#f8bf54}}
</style>"""
