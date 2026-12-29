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
PENTASA_GRANULES = "2399009D2020"
PACK_COMPARISONS = {MONILAC, PENTASA_GRANULES}
PACK_EDITED = "2026-12-24"
ECLAR = "2646729M1048"
PROBUCOL = "2189008F1465"
ECLAR_PATCH = "2646729S2035"
ECLAR_LOTION = "2646729Q1031"
NEOMEDROL = "1319807M1025"
FLUMETA = "2646731Q1020"
DEC22_REVIEWS = {ECLAR_PATCH, ECLAR_LOTION, NEOMEDROL, FLUMETA}
BREDININ = "3999002F4020"
CLEARAMIN = "1149109F1034"
REMICUT = "4490013M2034"
INSIDE = "2649719S1223"
BETASELEMIN = "2459100F1197"
NALFURAFINE = "1190015F1038"
FENLASE = "2339161P1042"
PASTARON_CREAM = "2669701N2040"
SENEGA = "2231001Q1109"
PENTASA = "2399715J1020"
MENTAX = "2659708N1082"
PERIACTIN = "4419005F1047"
PEKIRON = "2659711N1033"
ASTAT = "2655710N1030"
ILUAMIX = "2149118F1119"
MICAMLO = "2149117F2021"
MEDROXY = "2478002F1096"
NABOAL = "1147002N1123"
RINDERON = "2646703M1094"
PASTARON_SOFT = "2669701M2100"
NITRO = "2171701S6040"
MYCOSPOR = "2655708N1261"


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
    ECLAR_PATCH: Answer(
        "エクラープラスター20μg/cm2", "久光製薬", "久光製薬", "limited", "",
        "50枚の出荷状況と解除見込み",
        "久光製薬は50枚包装（1枚入り×50袋）を2026年7月27日から限定出荷と案内しました。解除時期は未定です。",
        "7月の案内に具体的な理由の記載はありません。軟膏・クリーム・ローションの販売中止案内とは対象が異なります。",
        (Source("久光製薬の限定出荷案内（2026年7月）", "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/260727.pdf",
                "0a2c59c77b399900923e918b0f9cc2ecdf66736c0a50b86af687b2dd1a50ce82"),),
        "hisamitsu-eclar50-limited-202607", ("50枚（1枚/1袋×50袋）",),
        headline="50枚は7月27日から限定出荷。解除時期は未定"),
    NEOMEDROL: Answer(
        "ネオメドロールEE軟膏", "ファイザー", "ファイザー", "limited", "",
        "限定出荷の理由と通常出荷の再開予定",
        "ファイザーは3gチューブ×10本の限定出荷を継続し、通常出荷の再開は2027年中頃を予定しています（2026年9月の案内）。",
        "海外の原薬製造の遅れが理由です。出荷量は「減少」から「通常」に変わりましたが、受注の制限は続くとの案内です。再開日は確定していません。",
        (Source("ファイザーの限定出荷継続の案内（2026年9月）",
                "https://www.pfizermedicalinformation.jp/sites/default/files/announcement/NEM27Q002A.pdf",
                "7895e7b2d95f7032ccd5b63b3d40b113c06c4d1c3cb6e28d8a11a579456daab4"),),
        "pfizer-neomedrol-limited-202609", ("3gチューブ×10本",),
        headline="3g×10本は限定出荷継続。通常出荷は2027年中頃の予定"),
    ECLAR_LOTION: Answer(
        "エクラーローション0.3%", "久光製薬", "久光製薬・鳥居薬品", "limited", "",
        "販売中止の対象包装と経過措置期限",
        "久光製薬が販売中止を案内したのは10g×10本です。経過措置期間は2027年3月31日に満了します。",
        "9月の案内では2026年11月が最終供給の予定でした。実際に販売を終了した日と具体的な中止理由は未確認です。",
        (Source("久光製薬の販売中止案内（2026年4月）", "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/260403.pdf",
                "e31f085027aa2ed41bfbbfebce48c5f8d1e81fb80a478b3de8f890ec4327a12b"),
         Source("最終供給予定（2026年9月）", "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/260901.pdf",
                "cf46e588a4ecd8a7324f6538f8a6547ec77ff5610977a5ac982cdffd3d72afaf"),
         Source("経過措置満了日（2026年11月）", "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/261118.pdf",
                "9543a3620367dfc5034b4ed4cc62193f2aa00b014a5ad168743db15687a33a43")),
        "hisamitsu-topical-discontinued-202604", ("10g×10本",),
        headline="10g×10本は販売中止の案内あり。経過措置は2027年3月31日まで"),
    FLUMETA: Answer(
        "フルメタローション", "シオノギファーマ", "塩野義製薬", "limited", "",
        "出荷調整の理由と解除見込み",
        "厚労省の公表理由は需要増で、限定出荷の解除時期は未定です。塩野義製薬は2026年9月1日に限定出荷のお知らせを掲載しました。",
        "出荷量は「出荷量増加」です。受注への対応状況は「限定出荷（他社品の影響）」です。販売中止の有無は未確認です。",
        (Source("塩野義製薬の限定出荷のお知らせ（2026年9月）",
                "https://med.shionogi.co.jp/news/package/2026/260901-1_pdf.html",
                "c371cd089c4f02f0984ace3c5f402b8cc9ff02ee8b44dfd8b6121d4794a0ea35"),),
        "shionogi-flumeta-lotion-limited-202609", ("10g瓶×10本",),
        headline="需要増により限定出荷。解除時期は未定"),
    FENLASE: Answer(
        "フェンラーゼ配合カプセル", "日医工ファーマ", "日医工", "stopped", "R9.3.31まで",
        "販売中止の包装と経過措置期限",
        "日医工はPTP100カプセルとPTP1,000カプセルを在庫限りで販売中止と案内しました。経過措置期限は2027年3月31日です。",
        "在庫消尽の見込みはPTP100カプセルが2026年3月、PTP1,000カプセルが同年2月でした。具体的な中止理由と実際の終了日は未確認です。"
        "バラ1,000カプセルは2024年9月に別途、中止が案内されました。",
        (Source("日医工の販売中止案内（2025年10月）",
                "https://www.nichiiko.co.jp/medicine/file/01730/transitional_measure/HJ01152-01.pdf",
                "3c549291bd4fa17a720a9321e801fcfafc1b8dc8d5c4dbe348c00dfec5da75f3"),
         Source("バラ包装の中止案内（2024年9月・3ページ）",
                "https://www.nichiiko.co.jp/medicine/file/01730/information/GI0412-01.pdf#page=3",
                "a784e953d186bc101500f9a4257f77ab1adbd7425175a6f93b7024bdc9f2eb50")),
        headline="PTP100・1,000カプセルは販売中止"),
    PASTARON_CREAM: Answer(
        "パスタロンクリーム20%", "佐藤製薬", "佐藤製薬", "stopped", "R9.3.31まで",
        "販売中止の包装と経過措置期限",
        "佐藤製薬は25g×10本と500gの販売中止を案内しました。両包装とも案内時には出荷停止中でした。クリームの経過措置期限は2027年3月31日です。",
        "2025年10月の案内を公開転載で確認しました。具体的な中止理由と販売終了日は記載されていません。パスタロンソフト軟膏20%は別品目です。",
        (Source("厚労省の薬価リスト（2026年12月・20ページ）",
                "https://www.mhlw.go.jp/topics/2026/04/dl/tp20261204-01_03.pdf#page=20",
                "1cade625a3f7b834ed0ddc0f6bca11a7d997a5bd2a1f7adccd9c36959d9989fb"),),
        headline="25g×10本・500gともに販売中止",
        manual_link=("佐藤製薬の販売中止案内（2025年10月・職種確認あり）",
                     "https://medinfo-sato.com/update/pdf/251001.pdf")),
    SENEGA: Answer(
        "セネガシロップ", "山善製薬", "山善製薬", "stopped", "",
        "山善製薬の製造販売中止と出荷終了日",
        "山善製薬はセネガシロップ「ヤマゼン」500mLガラス瓶の製造販売中止を案内しました。在庫がなくなり、2025年11月26日付で出荷を終了しました。",
        "具体的な中止理由は記載されていません。案内時点の経過措置満了は2027年3月末の見込みです。他社のセネガシロップはこの案内の対象外です。",
        (Source("山善製薬の製造販売中止のお知らせ（2025年11月26日）",
                "https://www.yamazen-pharm.co.jp/home/wp-content/uploads/2025/12/" + quote("2511セネガシロップ中止.pdf"),
                "5f1e21a88218ef8eceae2823820601c00dbbb957148b2289a2512ceeff2ff2b9"),),
        headline="山善製薬の500mLガラス瓶は製造販売中止"),
    PENTASA_GRANULES: Answer(
        "ペンタサ顆粒94%", "フェリング・ファーマ", "杏林製薬", "limited", "",
        "分包4種類の限定出荷・出荷量と解除見込み",
        "杏林製薬の2026年7月3日付一覧では、分包4種類とも限定出荷です。出荷量は250mg・500mgが通常、1,000mg・2,000mgが減少。解除時期の記載はありません。",
        "2025年12月の案内では、世界的な需要増に海外製造所の造粒工程の増産が追いつかず、既存の医療機関への供給を優先するとしています。当時の通常供給の再開時期は未定です。",
        (Source("杏林製薬の限定出荷製品一覧（2026年7月3日）",
                "https://www.kyorin-medicalbridge.jp/product/information/files/202607_01all_product_apology.pdf",
                "f0d98dad775e0c4b467beb64e968a4a119194841c58f1035d0d8e189061a0dd2"),
         Source("出荷調整の理由と発注のお願い（2025年12月）",
                "https://www.kyorin-medicalbridge.jp/product/information/files/202512pentasa_grapology.pdf",
                "d2ee767b9b6c00200e1fbaecb60daeb8ab7d8cb64cb7b574e91a0246511f33de")),
        "kyorin-pentasa-supply-20260703",
        ("250mg分包（0.265g×100包）", "500mg分包（0.53g×100包）", "1,000mg分包（1.06g×100包）", "2,000mg分包（2.12g×100包）"),
        headline="分包4種類とも限定出荷"),
    PENTASA: Answer(
        "ペンタサ坐剤1g", "フェリング・ファーマ", "杏林製薬", "limited", "",
        "出荷調整の理由と50個・100個の出荷状況",
        "杏林製薬の2026年7月3日付一覧では、SP50個・SP100個とも限定出荷で、出荷量は通常です。厚労省の解除見込みは未定です。",
        "2025年7月の案内によると、一部ロットの品質試験で問題が見つかり、その後の出荷時期が定まらず、出荷調整となりました。同年9月には100個包装を10月3日から限定出荷で再開し、50個包装は限定出荷を続けると案内しました。",
        (Source("杏林製薬の限定出荷製品一覧（2026年7月3日）",
                "https://www.kyorin-medicalbridge.jp/product/information/files/202607_01all_product_apology.pdf",
                "f0d98dad775e0c4b467beb64e968a4a119194841c58f1035d0d8e189061a0dd2"),
         Source("杏林製薬の限定出荷での再開案内（2025年9月）",
                "https://www.kyorin-medicalbridge.jp/product/information/files/202509pentasa_spapology.pdf",
                "028a329926c42ccce1bf71e0aa109b96d2f94c4b5b586fffac8e7ebfce3552c9"),
         Source("限定出荷の理由（2025年7月）",
                "https://www.kyorin-medicalbridge.jp/product/information/files/202507pentasa_spapology.pdf",
                "f2c3c22d4cc88d49d21b3a4ad7fe7e80cbdf1edae17fdcbe05a4e2419a50677f")),
        "kyorin-pentasa-supply-20260703", ("50個（SP10個×5）", "100個（SP10個×10）"),
        headline="50個・100個とも限定出荷（杏林製薬の2026年7月3日付一覧）"),
    MENTAX: Answer(
        "メンタックスクリーム1%", "科研製薬", "科研製薬", "limited", "",
        "出荷調整の理由と10g×50本の販売中止予定",
        "科研製薬は10g×50本を在庫限りで販売中止とし、10g×20本の販売は継続すると案内しました。厚労省の限定出荷の解除見込みは未定です。",
        "他社品の限定出荷などで注文が急増し、2026年7月に両包装の出荷調整が案内されました。10月の案内に50本包装の中止理由や在庫終了日の記載はありません。",
        (Source("科研製薬の包装別の販売中止案内（2026年10月）",
                "https://medical-pro.kaken.co.jp/product/mentax/mentaxcream_chushi_20261019",
                "e7f8a50a74339abb5472292398f62a3bc6dcfe4606be63eeaeab484096d9fd8a"),
         Source("限定出荷の案内（2026年7月）",
                "https://medical-pro.kaken.co.jp/product/mentax/documents/mentax_kyokyu_20260708.pdf",
                "79530557bf1e9fbaf07371b0e2c49041d6c4c710ab5fdff41ba839f7aee16ba0")),
        "kaken-mentax-cream-package-discontinuation-202610", ("10g×50本", "10g×20本"),
        headline="10g×50本は在庫限りで販売中止。10g×20本は販売継続"),
    PERIACTIN: Answer(
        "ペリアクチン錠4mg", "日医工", "日医工", "stopped", "",
        "販売中止の理由と経過措置期限",
        "日医工は富山工場での製造再開を断念し、PTP100錠の販売中止を案内しました。案内時点で在庫は消尽済みです。経過措置期限は2027年3月31日です。",
        "PTP500錠は2023年4月の別の中止案内で出荷停止済みと記載されています。散1%とシロップ0.04%は錠剤の中止対象に含まれません。",
        (Source("日医工の富山工場未再開品の案内（2026年1月）",
                "https://www.nichiiko.co.jp/medicine/file/10500/information/20260121cI3.pdf",
                "a5a197501dcb7e09ab7dff803a28e445e7e9b5014c5366aab15162d43838dc42"),
         Source("錠4mgの販売中止と経過措置（2026年1月）",
                "https://www.nichiiko.co.jp/medicine/file/10500/transitional_measure/IA21081-01.pdf",
                "23e578e47fe267c4deac21b7d72c8db6dccaed30345e472611e173600a82d8e4"),
         Source("PTP500錠の中止案内（2023年4月・2ページ）",
                "https://www.nichiiko.co.jp/medicine/file/10500/information/FD2512-02.pdf#page=2",
                "17cacd7f3d38cbe88de6c97afcb16744afd9014fc0af243a787042fea65bebfc")),
        headline="PTP100錠は販売中止。2026年1月の案内で在庫消尽済み"),
    PEKIRON: Answer(
        "ペキロンクリーム0.5%", "テイカ製薬", "テイカ製薬", "limited", "",
        "出荷調整はいつまで？",
        "解除時期は未定です。テイカ製薬は2026年6月1日から10g×10本と10g×50本を限定出荷としました。",
        "他社の類似薬の供給停止で需要が急増したためです。通常出荷に戻す時期は、他社の供給状況を踏まえて改めて案内する予定です。",
        (Source("テイカ製薬の原文「限定出荷のお知らせ」（2026年6月1日掲載）",
                "https://teika-products.jp/upFiles/1780270645.pdf",
                "24d7796196d1aa0695848e6eaaa0f4bcd94d1b76be2b41051e2bdbf7d81ca91e"),),
        "teika-pequiron-limited-202606", ("10g×10本", "10g×50本")),
    ASTAT: Answer(
        "アスタットクリーム1%", "マルホ", "マルホ", "limited", "",
        "10g×10の出荷調整開始日と理由",
        "マルホは他社品の影響で需要が急増したため、2026年2月18日から10g×10を限定出荷としました。厚労省の解除見込みは未定です。",
        "メーカーがクリームの対象として挙げた包装は10g×10（統一商品コード213109019）です。同じ文書にある軟膏は別品目です。",
        (Source("マルホの限定出荷案内（2026年2月）",
                "https://www.maruho.co.jp/medical/pdf/products/astat/news/2602astat_an.pdf",
                "4d4075db4781e218c35917b9f41b27c8b4c7d7da3709652bc62aff419a3e06b3"),),
        "maruho-astat-cream-ointment-limited-202602", ("10g×10",), headline="10g×10は2026年2月18日から限定出荷"),
    ILUAMIX: Answer(
        "イルアミクス配合錠LD「サワイ」", "沢井製薬", "沢井製薬", "limited", "",
        "限定出荷と在庫消尽後の出荷停止予定",
        "沢井製薬は工場の生産能力が逼迫したため、LDのPTP100錠とバラ100錠は在庫がなくなり次第、出荷を一時停止すると案内しました。在庫消尽までは限定出荷です。",
        "2026年9月時点の在庫消尽見込みはPTP100錠が同年10月、バラ100錠が2027年1月でした。実際の停止日と再開日は未確認です。",
        (Source("沢井製薬の供給案内（2026年9月・LDの行）",
                "https://med.sawai.co.jp/file/pr27_4618_2.pdf",
                "a47284e643f72e2f845a3beeedb675b6e1b77af5006f2d56f8e321be9170b74c"),),
        "sawai-irbe-amlo-202609", ("PTP100錠", "バラ100錠"),
        headline="PTP100錠・バラ100錠は在庫消尽後に出荷一時停止の予定"),
    MICAMLO: Answer(
        "ミカムロ配合錠BP", "日本ベーリンガーインゲルハイム", "日本ベーリンガーインゲルハイム", "limited", "",
        "PTP100錠の出荷調整の理由と解除見込み",
        "他社品の限定出荷で注文が増え、日本ベーリンガーインゲルハイムはBPのPTP100錠を特約店向けに限定出荷としました。厚労省の解除見込みは未定です。",
        "2025年5月の案内では、継続して納入している医療機関への供給を優先しています。同じ案内のPTP500錠はAPの包装です。",
        (Source("日本ベーリンガーインゲルハイムの供給案内（2025年5月）",
                "https://www.bij-kusuri.jp/information/files/mca_t_info_202505.pdf",
                "c2287197b2b325c7ab22a4f261968b8145b2f48f11c498ae95e7fd9848a35ac4"),),
        "bi-micamlo-limited-202505", ("PTP100錠（10錠×10）",),
        headline="BPの出荷調整の対象はPTP100錠"),
    MEDROXY: Answer(
        "メドロキシプロゲステロン酢酸エステル錠2.5mg「トーワ」", "東和薬品", "東和薬品", "stopped", "",
        "販売中止理由と経過措置の延長願",
        "東和薬品は安定供給の見通しが立たず、PTP100錠を在庫限りで販売中止としました。経過措置期限は2027年3月31日で、延長を申請中です。",
        "2026年4月の案内では同年9月に在庫終了の見込みでした。実際の終了日は未確認です。東和薬品は12月に延長願の提出を公表しました。延長は確定していません。",
        (Source("東和薬品の販売中止案内（2026年4月）",
                "https://med.towayakuhin.co.jp/medical/product/fileloader.php?id=82493&t=4&f="
                + quote("20260428_メドロキシプロゲステロン酢酸エステル錠2.5mg「トーワ」_販売中止のお知らせ.pdf"),
                "a44171a78df83ad3f92a654f6b08dec3cc608f03ee47972ff0c75e2ec6907387"),
         Source("東和薬品の延長願提出（2026年12月・1ページ）",
                "https://med.towayakuhin.co.jp/medical/product/fileloader.php?id=83999&t=4&f="
                + quote("20261210_薬価基準経過措置期間の延長願提出について.pdf") + "#page=1",
                "b962df9c62b506fdf5ba7d92c1038ccf2f0095af69fa28c2967bf18fc022a316"),
         Source("厚労省の薬価リスト（2026年12月・42ページ）",
                "https://www.mhlw.go.jp/topics/2026/04/dl/tp20261215-01_01.pdf#page=42",
                "c6404f1499ddde13f9093a979faefd8ec33145ff6b3ce0e7243fa4b8572cb09d")),
        "verified-discontinuation-8ed0ff35ca00fdd6", ("PTP100錠",), headline="PTP100錠は販売中止。経過措置の延長は申請段階"),
    NABOAL: Answer(
        "ナボールSRカプセル37.5", "久光製薬", "久光製薬", "limited", "",
        "販売中止の包装と経過措置期限",
        "久光製薬はPTP100カプセルを在庫限りで販売中止と案内しました。経過措置満了日は2027年3月31日です。",
        "2026年7月の案内では最終供給は同年11月の予定でした。具体的な中止理由と実際の供給終了日は未確認です。経過措置満了日は11月の案内で確認できます。",
        (Source("久光製薬の販売中止案内（2026年7月）",
                "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/260703.pdf",
                "ee6851f2f5d75ee82fccf0d5abb80bee624df5647ee95c08da0b3e2f11cb2a70"),
         Source("久光製薬の経過措置満了日（2026年11月）",
                "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/261118.pdf",
                "9543a3620367dfc5034b4ed4cc62193f2aa00b014a5ad168743db15687a33a43")),
        "hisamitsu-naboor-sr-discontinued-202607", ("PTP100カプセル",), headline="PTP100カプセルは在庫限りで販売中止"),
    RINDERON: Answer(
        "リンデロン-DP軟膏", "シオノギファーマ", "塩野義製薬", "ok", "",
        "販売中止予定の50本包装と継続包装",
        "塩野義製薬は50本包装を在庫限りで販売中止と案内しました。10g×50本は2027年3月、5g×50本は同年6月に在庫消尽の見込みです。",
        "5g×10本と200g瓶は販売継続です。2026年11月の案内によると、包装を集約する目的は生産効率の改善と安定供給です。",
        (Source("塩野義製薬の包装別の販売中止案内（2026年11月）",
                "https://www.shionogi.com/content/dam/hcp/jp/news/package/2026/RDDP-A-0001%28V01%29.pdf",
                "989fafa085df9d790a19fe73377c543c5e9f29ebd35791a012bf84addfb316b4"),),
        "shionogi-rinderon-dp-ointment-package-discontinuation-202611", ("5g（チューブ）×50本", "10g（チューブ）×50本", "5g（チューブ）×10本", "200g（瓶）"),
        headline="50本包装は在庫限りで販売中止。5g×10本と200g瓶は販売継続"),
    PASTARON_SOFT: Answer(
        "パスタロンソフト軟膏20%", "佐藤製薬", "佐藤製薬", "limited", "",
        "500gの販売中止予定と25g×10本の出荷調整",
        "佐藤製薬は500gを在庫限りで販売中止とし、2027年4月に在庫終了の見込みと案内しました。25g×10本は販売継続です。",
        "2026年10月の案内では、500gは10月26日から限定出荷を解除し、在庫の範囲で通常出荷。25g×10本は限定出荷を継続しています。500gの具体的な中止理由は記載されていません。",
        (Source("佐藤製薬の包装別案内（2026年10月・職種確認あり）",
                "https://medinfo-sato.com/update/pdf/261015_pastaron.pdf",
                "09c0c6605bdafa47509254cee7c0917c6af651dbe2c323ef045f0b0e5bc8d072"),),
        "sato-pastaron-soft-500g-package-discontinuation-202610", ("500g", "25g×10本"),
        headline="500gは在庫限りで販売中止。25g×10本は販売継続"),
    NITRO: Answer(
        "ニトログリセリンテープ27mg「トーワ」", "東和薬品", "東和薬品", "stopped", "",
        "140枚包装の販売中止理由と時期",
        "東和薬品は需要状況などを理由に、140枚包装を在庫限りで販売中止と案内しました。メーカーの在庫終了予定は2026年10月で、実際の終了日は未確認です。",
        "2026年10月の案内では、経過措置満了は2028年3月末の見込みです。厚労省の公表理由「品質トラブル」は品目全体の供給停止についての記載です。",
        (Source("東和薬品の販売中止案内（2026年10月）",
                "https://med.towayakuhin.co.jp/medical/product/fileloader.php?id=83706&t=4&f="
                + quote("20261015_ニトログリセリンテープ27mg「トーワ」_販売中止のお知らせ.pdf"),
                "e443ee56dc11728db480f88b98fadcbc06db4e556b4493c6d94cbcfc058a11b5"),),
        "verified-discontinuation-3665a6ac807815fa", ("140枚",), headline="140枚包装は在庫限りで販売中止"),
    MYCOSPOR: Answer(
        "マイコスポールクリーム1%", "バイエル薬品", "バイエル薬品", "limited", "",
        "限定出荷での再開と解除見込み",
        "海外工場の生産遅延で一時出荷停止となり、バイエル薬品は10g×10を限定出荷で再開すると案内しました。厚労省の解除見込みは未定です。",
        "2026年11月9日掲載の案内では、限定出荷の理由は在庫不足で、再開日の記載はありません。メーカー案内の出荷量は「減少」、厚労省の公表では「通常」です。厚労省の限定出荷の理由は他社品の影響による需要増です。",
        (Source("厚労省の供給状況（2026年12月18日・11,373行）",
                "https://www.mhlw.go.jp/content/10800000/261218iyakuhinkyoukyu.xlsx",
                "1264ec71a67c8beb98c7e0946f5279a00de5e6112a44b9efa2999faa97bd0d36"),),
        headline="10g×10は限定出荷での再開を案内",
        manual_link=("バイエル薬品の供給案内（2026年11月9日掲載）",
                     "https://pharma-navi.bayer.jp/sites/g/files/rptbxg576/files/2026-11/myc-c-oth-20261109.pdf")),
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
        (Source("沢井製薬の出荷再開案内（2026年12月8日掲載）",
                "https://med.sawai.co.jp/file/pr27_4623_2.pdf",
                "5ea29ed0592cf25f474591f4c2ff149f1483b59f2cb7e8724cf970d7127b8d13"),
         Source("出荷停止の案内（2026年11月）",
                "https://med.sawai.co.jp/file/pr27_4623_1.pdf",
                "32b568910851d3f61afd35445d5927d334312b3b7e3c78cc615dcfa7a317bfde")),
        "sawai-nalfurafine-od-20261208", ("PTP14錠", "PTP140錠"),
        headline="PTP14錠・PTP140錠　2026年12月7日に限定出荷で再開"),
    PROBUCOL: Answer(
        "プロブコール錠250mg「サワイ」", "沢井製薬", "沢井製薬", "stopped", "",
        "販売中止の理由は？PTP100錠の経過措置は2028年3月満了予定",
        "沢井製薬は安定供給と生産効率の改善に向け、品目構成を見直してPTP100錠の販売中止を案内しました。",
        "在庫消尽は2026年10月の見込みとされていました。実際の販売終了日は未確認です。",
        (Source("沢井製薬の原文（2026年8月・販売中止）", "https://med.sawai.co.jp/file/pr28_198_3.pdf",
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
        "300mL・分包の出荷停止と再開見通し",
        "丸石製薬は2026年12月17日、300mLと10mL分包×84包の出荷停止を公表しました。原薬の一部変更承認申請への対応に時間がかかり、案内時点で再開の見通しは立っていません。",
        "12月17日は案内の掲載日で、出荷停止の実施日は記載されていません。10月の案内で示された再開見込みは変更されています。",
        (Source("丸石製薬の出荷停止案内（2026年12月）",
                "https://www.maruishi-pharm.co.jp/medical/media/monilac-syrup_syukkateisi_20261216.pdf",
                "582d94a1715c74364bcc81a563832bde3433a64f7f05e17c4781f3ec0535dc04"),
         Source("丸石製薬の出荷状況一覧（2026年12月17日・6、7番）",
                "https://www.maruishi-pharm.co.jp/medical/media/syukkajokyo_20261216.pdf",
                "a56275b6ec0c3f942708d62f03dccbef5b912cc33feb32ec987837e024cb34e5")),
        "maruishi-monilac-shipment-stop-202612", ("300mL（プラスチック容器）", "10mL分包×84包（21包×4）"),
        headline="2包装とも出荷停止"),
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
        "販売中止の対象は？軟膏3包装の経過措置は2027年3月31日まで",
        "久光製薬が販売中止を案内した軟膏は5g×10本、10g×10本、500gボトルです。",
        "9月の案内では最終供給は2026年11月の予定でした。実際の販売終了日と具体的な中止理由は未確認です。",
        (Source("久光製薬の原文（2026年4月・販売中止）", "https://www.hisamitsu-pharm.jp/product/whatsnew/pdf/260403.pdf",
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
    PROBUCOL: ("sawai-supply-list-20261124",),
}


# 同じPDFでもYJごとに対象包装が異なる。複数品目を含む資料は品目IDも照合する。
REVIEWED_FACTS = {
    "sawai-nalfurafine-od-20261208": "400a1464fca6b7a18367404e2d9b48b91a1c6c3d2ceb4f190350d3f643d179ee",
    (PENTASA_GRANULES, "kyorin-pentasa-supply-20260703"): "1875dad3c7933c692fbd5faa2f8ff65b9db6518475f3ca323862133a81433f5e",
    (ECLAR_PATCH, "hisamitsu-eclar50-limited-202607"): "3b4157e3eb55fb05c421147f987eb6c45196b066c0685b1892973adb64b05471",
    (NEOMEDROL, "pfizer-neomedrol-limited-202609"): "61511438ed4788b029fc68d1a315cd2fa27623f7b73987c78c390badaf5b11de",
    (ECLAR_LOTION, "hisamitsu-topical-discontinued-202604"): "5b0568e1f84bc49dbce06f884cdd5c72070c22fb1a1d313c9bcacf8b219a73d1",
    (FLUMETA, "shionogi-flumeta-lotion-limited-202609"): "9f786836c2018afe96f917f085af1a37b7dd1c4f75442f671c09c0de0444f353",
    (PENTASA, "kyorin-pentasa-supply-20260703"): "2065685f046cfa2483c406d3633f23b0351a66f1657563d4a7ca1dcb05540374",
    (MENTAX, "kaken-mentax-cream-package-discontinuation-202610"): "d76ee5161364d6f3e8aa6698ce731cd21b4cf0e9e7a2f693ad487fa50dd5f6de",
    (PEKIRON, "teika-pequiron-limited-202606"): "60d791c5ebcff821e9cee216af13c29c6bae42ac4742d5712994e1bccf08af1d",
    (ASTAT, "maruho-astat-cream-ointment-limited-202602"): "2002f8ce1f3ca65960ebf442feca6969a7885fbaff65806799edea3f03ce054c",
    (ILUAMIX, "sawai-irbe-amlo-202609"): "80ffa9fe80e91e3f471ed33bad7169919e6d40e046f5dd8e0d7b0369831f0a72",
    (MICAMLO, "bi-micamlo-limited-202505"): "2b80d1eef6cc93dff898d49bba36b4faf21de280c9115dfa096d07e8f6bdb044",
    (MEDROXY, "verified-discontinuation-8ed0ff35ca00fdd6"): "c311c544638bd7be1686653b83ce51fb0511dd214429fe540a1d5b43c514dda7",
    (NABOAL, "hisamitsu-naboor-sr-discontinued-202607"): "b4cd67ff97d9ff16f9f4f8eeab5e24431bfc3f90de33337a10c2ece75ad868f0",
    (RINDERON, "shionogi-rinderon-dp-ointment-package-discontinuation-202611"): "1da332c75b8195551ec085db6ba84e385ebac2c7c3480ffbeffb738254a2cedb",
    (PASTARON_SOFT, "sato-pastaron-soft-500g-package-discontinuation-202610"): "0d795cd25808cc59dc1b16f56b2760b5c78bcda1fa7130ce9d687a6fc7b3174c",
    (NITRO, "verified-discontinuation-3665a6ac807815fa"): "74e33ab7c0e1673d124fddac14c792a2e691a145e8ce58df3ebbde394df72ad5",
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
    PENTASA_GRANULES: ("８．その他の理由", "B．出荷量減少"),
    ECLAR_PATCH: ("８．その他の理由", "A．出荷量通常"),
    NEOMEDROL: ("３．製造トラブル（製造委託を含む）", "A．出荷量通常"),
    FLUMETA: ("１．需要増", "Aプラス．出荷量増加"),
    PENTASA: ("４．品質トラブル（製造委託を含む）", "A．出荷量通常"),
    MENTAX: ("１．需要増", "Aプラス．出荷量増加"),
    PEKIRON: ("１．需要増", "A．出荷量通常"),
    ASTAT: ("１．需要増", "A．出荷量通常"),
    ILUAMIX: ("８．その他の理由", "A．出荷量通常"),
    MICAMLO: ("１．需要増", "Aプラス．出荷量増加"),
    RINDERON: ("７．－", "A．出荷量通常"),
    PASTARON_SOFT: ("８．その他の理由", "A．出荷量通常"),
    NITRO: ("４．品質トラブル（製造委託を含む）", "C．出荷停止"),
    MYCOSPOR: ("１．需要増", "A．出荷量通常"),
    MONILAC: ("２．原材料調達上の問題", "B．出荷量減少"),
    BREDININ: ("８．その他の理由", "A．出荷量通常"),
    BETASELEMIN: ("３．製造トラブル（製造委託を含む）", "A．出荷量通常"),
    CLEARAMIN: ("２．原材料調達上の問題", "C．出荷停止"),
    NALFURAFINE: ("４．品質トラブル（製造委託を含む）", "A．出荷量通常"),
}
# 予定月の経過や経過措置への移行後は原文を再確認する。
REVIEW_THROUGH = {
    ILUAMIX: "2027-01-31",
    RINDERON: "2027-03-31",
    PROBUCOL: "2028-03-31",
    BREDININ: "2027-03-31",
    BETASELEMIN: "2027-06-30",
    CLEARAMIN: "2027-03-31",
    NALFURAFINE: "2027-03-31",
}


# 限定出荷の内訳が変わった場合も、旧理由を検索結果に残さない。
REVIEWED_HANDLING = {
    PENTASA_GRANULES: "②限定出荷（自社の事情）",
    ECLAR_PATCH: "②限定出荷（自社の事情）",
    NEOMEDROL: "②限定出荷（自社の事情）",
    ECLAR_LOTION: "②限定出荷（自社の事情）",
    FLUMETA: "③限定出荷（他社品の影響）",
    MONILAC: "②限定出荷（自社の事情）",
    FENLASE: "⑤供給停止",
    PASTARON_CREAM: "⑤供給停止",
    SENEGA: "⑤供給停止",
    PENTASA: "②限定出荷（自社の事情）",
    MENTAX: "③限定出荷（他社品の影響）",
    PERIACTIN: "⑤供給停止",
    PEKIRON: "③限定出荷（他社品の影響）",
    ASTAT: "③限定出荷（他社品の影響）",
    ILUAMIX: "②限定出荷（自社の事情）",
    MICAMLO: "③限定出荷（他社品の影響）",
    MEDROXY: "⑤供給停止",
    NABOAL: "②限定出荷（自社の事情）",
    RINDERON: "①通常出荷",
    PASTARON_SOFT: "②限定出荷（自社の事情）",
    NITRO: "⑤供給停止",
    MYCOSPOR: "③限定出荷（他社品の影響）",
}

# 過去の案内と直近の案内では、同じ品目でも対象包装が異なる。
# URL・原文のハッシュ・当該YJの記載内容を、資料単位で照合する。
REVIEWED_HISTORY = {
    PENTASA_GRANULES: {
        "kyorin-ferring-pentasa-granules94-limited-202512": "cf0630a989f12e0f5ff04e9cb2c1b556cc1717ff5d82d0acad7e5cdd3f0a6221",
    },
    PENTASA: {
        "kyorin-ferring-pentasa-suppositories-resumption-202509": "111598e9e02db0978a9f82eea011c4c9015e8ab4c74bc916d8ee55d706019647",
        "kyorin-ferring-pentasa-suppositories-limited-202507": "37bb35c1bcd0bbbc0bc2341e01edc92d3c45fdac345e3e87f69df2c8cd74a8b9",
    },
    MENTAX: {
        "kaken-mentax-cream-demand-limited-202607": "d6b43cfc7939d6105ac4224f8ec75b33a91a698494bddc9f87655b19c81e1f62",
    },
    PASTARON_SOFT: {
        "sato-pastaron-soft-limited-202605": "cf7c1704370373e70b221ecee373dd9b5f65b31da9dae69bc823f6839008b28b",
        "sato-pastaron-soft-package-discontinuation-202410": "1ea0c1a15dc2007ece1f94da3c2ed8a2152a6ca8d46ff1a9c695468609ca7e08",
    },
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
    if key in REVIEWED_HANDLING and row.get("供給状況") != REVIEWED_HANDLING[key]:
        return None
    if key in SUPPLY_FACTS:
        outlook = "ア. あり" if key == NEOMEDROL else "エ. －" if a.status == "ok" else "ウ. 未定"
        reason, volume = SUPPLY_FACTS[key]
        if row.get("理由") != reason or row.get("代替候補") != f"解除/解消見込み: {outlook} / 出荷量状況: {volume}":
            return None
    elif key in REVIEWED_HANDLING:
        if row.get("理由") != "６．薬価削除" or row.get("代替候補") != "解除/解消見込み: エ. － / 出荷量状況: D．薬価削除予定":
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
    history = REVIEWED_HISTORY.get(key, {})
    expected = set(ADDITIONAL_NOTICES.get(key, ())) | set(history)
    if a.notice_id:
        expected.add(a.notice_id)
    if len(matches) != len(expected) or {m["notice"]["id"] for m in matches} != expected:
        return None
    for match in matches:
        notice, target = match["notice"], match["target"]
        if match["source_changed"]:
            return None
        if notice["id"] in history:
            proof = "\n".join((notice.get("url") or "", notice.get("sha256") or "", notice_signature(notice, target)))
            if sha256(proof.encode()).hexdigest() != history[notice["id"]]:
                return None
            continue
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


def content(a, status_label, *, packaging_first=False):
    separator = "の" if "？" in a.subject else "｜"
    title = f"{a.name}{separator}{a.subject}｜医薬品供給ナビ"
    lead = f"{a.name}の{a.subject}" if a in (ANSWERS[PROBUCOL], ANSWERS[ECLAR]) else a.name
    desc = f"{lead}。{a.summary}厚労省の品目全体の区分は「{status_label}」です。"
    references = [(s.label, s.url) for s in a.sources]
    if a.manual_link:
        references.insert(0, a.manual_link)
    links = "".join(f'<a class="source-link" data-dsn-event="official-source-open" href="{escape(url)}">'
                    f'{escape(label)}</a>' for label, url in references)
    panel_id = ' id="package-supply"' if packaging_first else ""
    section = (f'<section{panel_id} class="package-brief supply-answer" aria-labelledby="packageBriefTitle">'
               f'<h2 id="packageBriefTitle">{escape(a.subject)}</h2>'
               f'<p>{escape(a.summary)}</p><p>{escape(a.detail)}</p>'
               f'<div class="answer-sources">{links}</div></section>')
    return title, desc, section


PACKAGE_STYLE = """<style>
.answer-lead,.intro .caution{word-break:normal}
.answer-lead,.supply-answer h2,.supply-answer .answer-sources a,main h1{text-wrap:balance}
</style>"""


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


def package_panel(key, answer, matches):
    """照合済みのメーカー資料の対象行だけを使う。CSVの品目全体の出荷量を転用しない。"""
    match = next(m for m in matches if m["notice"]["id"] == answer.notice_id)
    granules = key == PENTASA_GRANULES
    if granules:
        source = "杏林製薬　2026年7月3日付"
        note = "出荷量が「通常」の分包も、出荷対応は「限定出荷」です。"
    else:
        source = "丸石製薬　2026年12月17日掲載"
        note = "再開の見通しは立っていません。掲載日は停止の実施日を示すものではありません。"
    rows = []
    for pack in match["target"]["packages"]:
        label, _, size = pack["package"].partition("（")
        supply = pack["supply"]
        handling = supply["status_text"].split("（")[0]
        volume = f'<td>{escape(supply["note"].removeprefix("出荷量"))}</td>' if granules else ""
        rows.append(f'<tr><th scope="row">{escape(label)}<small>{escape(size.rstrip("）"))}</small></th>'
                    f'<td><strong class="pack-{escape(supply["status"])}">{escape(handling)}</strong></td>{volume}</tr>')
    volume_head = '<th scope="col">出荷量</th>' if granules else ""
    return (f'<section id="package-supply" aria-labelledby="packHeading">'
            f'<div class="pack-source"><span>{source}</span>'
            f'<a href="{escape(answer.sources[0].url)}" data-dsn-event="official-source-open">原文PDF</a></div>'
            f'<h2 id="packHeading">{escape(answer.headline)}</h2>'
            '<table aria-labelledby="packHeading"><thead><tr><th scope="col">包装</th>'
            f'<th scope="col">出荷対応</th>{volume_head}</tr></thead><tbody>{"".join(rows)}</tbody></table>'
            f'<p>{note}</p></section>')


PACK_COMPARISON_STYLE = """<style>
main .intro{margin:1rem 0 .75rem}
main #package-supply{padding:0 clamp(12px,2.6vw,22px) 12px;scroll-margin-top:12px;border-top:3px solid #4f80f4}
.pack-source{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;color:var(--muted);font-size:.875rem}
.pack-source a{display:inline-flex;align-items:center;min-height:44px;font-weight:700}
#package-supply h2{font-size:1.125rem;line-height:1.45;margin:0 0 .6rem;text-wrap:balance}
#package-supply table{min-width:0;font-variant-numeric:tabular-nums;line-height:1.4}
#package-supply :is(th,td){padding:.4rem .2rem;vertical-align:middle}
#package-supply tbody tr{background:transparent}
#package-supply thead th{background:var(--tint);font-size:.875rem}
#package-supply :is(th,td):not(:first-child){text-align:center}
#package-supply small{display:block;font-size:.825rem}
#package-supply .pack-limited{color:var(--amber)}
#package-supply .pack-stopped{color:#a02525}
#package-supply p{font-size:.9rem;margin:.6rem 0 0}
@media(prefers-color-scheme:dark){#package-supply .pack-stopped{color:#ffaea9}}
</style>"""
