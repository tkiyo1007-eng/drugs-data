#!/usr/bin/env python3
"""drugs_app_ready.csv から品目別の静的ページを生成するSEO用スクリプト。

「(薬品名) 出荷調整」「(薬品名) 供給」のような検索に1品目=1ページで応えるための
ランディングページ群を作る。GitHub Actions(generate-item-pages.yml)が毎晩、
データ更新後に drugs-data リポジトリ内で実行し、items/ 配下へ出力する。

生成対象:
  - 供給に問題がある品目(限定出荷・供給停止・販売中止)と薬価削除予定の品目
  - 過去に生成済みでCSVにまだ存在する品目(通常出荷に戻ってもURLを404にしないため
    最新状態で再生成し続ける。CSVから消えた品目の旧ページは誤表示防止のため削除)

出力:
  items/<キー>.html   品目ページ(キーはYJコード。無い品目は商品名+規格のハッシュ)
  items/index.html    品目一覧(クローラーの巡回起点)
  items/<状態>.html   限定出荷・供給停止・メーカー補足・出荷再開の状態別一覧
  sitemap-items.xml   品目ページのサイトマップ(robots.txt から参照される)

使い方:
  Web正本: python3 tools/generate_item_pages.py --csv drugs_app_ready.csv --site /tmp/drugs-data
  公開側:   python3 scripts/generate_item_pages.py --csv drugs_app_ready.csv --site .
"""

import argparse
import csv
import hashlib
import html
import json
import re
import sys
import unicodedata
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

import item_share_cards
import item_search_focus as focus
import item_supply_answers as answers
import limited_item_page
import tavneos_item
import xofluza_item
import daiphen_packages
import item_package_overview as pack_view
import inquiry_item
import levomepromazine_comparison as levo_pair
from comparison_watch import WATCH_SCOPE
from inquiry_products import is_inquiry_row
from mhlw_supply_source import ptp_stop_note, release_outlook_is_expected, workbook_url
from invega_item_summary import invega_item_content, is_invega_item, manual_invega_confirmation_note
from product_navigation import (comparison_edit_date, NAVIGATION_CSS, NAVIGATION_EDIT_DATE, STRENGTH_PRODUCTS,
                                STRENGTH_SLUGS, matching_product, navigation_html, product_link,
                                strength_rows)
from source_specification import load_comparison

SITE_ROOT = "https://kyokyu-navi.jp/"
APP_STORE = "https://apps.apple.com/jp/app/%E5%8C%BB%E8%96%AC%E5%93%81%E4%BE%9B%E7%B5%A6%E3%83%8A%E3%83%93/id6777696446"
APP_ID = "6777696446"
OFFICIAL_SUPPLY_URL = "https://iyakuhin-kyokyu.mhlw.go.jp/public/supply-status-list"
MHLW_PRICE_LIST_URL = "https://www.mhlw.go.jp/topics/2026/04/tp20260401-01.html"
# 全品目へ一次情報・状態別ハブ・運営方針の導線を追加した実質的な改訂日。
# 日次生成日ではなく固定値にし、内容が変わらない日にlastmodを進めない。
ITEM_PAGE_TEMPLATE_LASTMOD = "2026-11-24"  # 供給状況とメーカー原文を読む順番の見直し
# 状態別5一覧の実質的な改訂日。個別品目のlastmodは進めない。
HUB_TEMPLATE_LASTMOD = "2026-10-19"
# ページ内検索の対象は、テンプレートの改訂日とは別に維持する。
FILTERABLE_HUB_SLUGS = frozenset({"limited", "stopped", "supplemental"})
DISCONTINUATION_GUIDE = "../guides/how-to-check-discontinuation-and-delisting.html"
SUPPLEMENTAL_TEMPLATE_LASTMOD = "2026-10-11"
MANUFACTURER_NOTICE_TEMPLATE_LASTMOD = "2026-10-14"
PACKAGE_LANDING_UPDATED_AT = "2026-11-13"
PACKAGE_LANDING_KEYS = frozenset({
    "1139003C1044", "1139003C2040", "2325401A1020", "2325401A2027", "2649805M1026",
})
JUVELA_KEY = "2649805M1026"
DUPHASTON_KEY = "2478003F1031"
HILNAMIN_TABLETS = frozenset({"1172014F1027", "1172014F2139", "1172014F3038"})
HILNAMIN_POWDER_KEY = "1172014B2056"
HILNAMIN_GRANULES_KEY = "1172014C1055"
VITAMEDIN_B50_KEY = "3179110M1034"
NEUROVITAN_KEY = "3179106F1039"
NEUROVITAN_LTL_LIST = "https://www.ltl-pharma.com/wp-content/uploads/resource/distribution_info/distribution_info.pdf"
BIPERIDEN_TABLET_KEY = "1162001F1082"
MYZER_CREAM_KEY = "2646725N1150"
TANABE_P20575_KEYS = frozenset({
    "2119004F1020", "2119004C1032", "2144008F3024", "2135001F1128",
    "2149023F1030", "2149023F2037", "2149023F3033", "2149023F4030",
    MYZER_CREAM_KEY, "1149031F1022", "4490022F3022", "6221001D1036",
})
TANABE_P20597_KEYS = frozenset({
    "2171020F1020", "2171020F2026", "6241401G1046", "6241401G2042", "6241401G3030",
    "1179020C1299", "1172014F1043", "1172014F2120", "1172014F3070",
    "1172014B1033", "1172014B2048", "1172014D1077",
})
PRODUCT_DISCONTINUATION_OVERVIEW_KEYS = TANABE_P20575_KEYS | TANABE_P20597_KEYS | {
    VITAMEDIN_B50_KEY, HILNAMIN_POWDER_KEY,
    "6428001F1039",  # スパトニン錠50mg
    "3929003C1067",  # クレメジン細粒分包2g
    "2332001X1084",  # 乾燥酵母エビオス
}
SAWAI_RELEASES = {
    "sawai-six-packages-released-20261208": {
        "2259701G1071", "1129008F1055", "2499011M1094",
        "2149113F1043", "2149113F2040", "4490022F1097",
    },
    "sawai-vardenafil10-released-20261109": {"259000BF2033"},
}
SAWAI_RELEASE_KEYS = frozenset().union(*SAWAI_RELEASES.values())
PACKAGE_UPDATE_EVENTS = {
    **dict.fromkeys(SAWAI_RELEASE_KEYS, "resumed"),
    **dict.fromkeys(PRODUCT_DISCONTINUATION_OVERVIEW_KEYS, "discontinued"),
    BIPERIDEN_TABLET_KEY: "discontinued",
    "1162001B1048": "stopped",         # ビペリデン散1％「ヨシトミ」
    "3179109M1074": "discontinued",   # ビタメジンB25の缶包装
    "1214701R1050": "resumed",         # キシロカインポンプスプレー8％
    "6290005F1130": "limited",         # テルビナフィン125mg「サンド」
    "2190024F1040": "resumed",         # 沈降炭酸カルシウム「三和」
    "2190103F1038": "discontinued",   # アマルエット3番「DSEP」
    "3999016M1080": "discontinued",   # メトトレキサート2mg「サンド」
    "6290002M1151": "discontinued",   # フルコナゾール50mg「サンド」
    "6290002M2158": "discontinued",   # フルコナゾール100mg「サンド」
}
PACKAGE_OVERVIEW_KEYS = frozenset({JUVELA_KEY, NEUROVITAN_KEY, *PACKAGE_UPDATE_EVENTS}) | HILNAMIN_TABLETS
GENTACIN_KEY = "2634710M1077"
ZESTAC_KEY = "2649865N1023"
TAGAMET_KEY = "2325001F1211"
TAGAMET_INJECTION_KEY = "2325400A1077"
TAGAMET_KEYS = {TAGAMET_KEY, TAGAMET_INJECTION_KEY}
MOVICOL_LD_KEY = "2359110B1037"
PACKAGE_OVERVIEW_SELLERS = {
    focus.ACT: "マルホ",
    MOVICOL_LD_KEY: "EAファーマ",
    "1214701R1050": "サンド",
    "6290005F1130": "サンド",
}
LAGNOS_NF_KEY = "3999001Q6029"
ANTEBATE_LOTION_KEY = "2646730Q1026"
KENACORT_KEYS = frozenset({"2454402A2037", "2454402A3033"})
LIMITED_REASON_KEYS = frozenset({
    LAGNOS_NF_KEY, ANTEBATE_LOTION_KEY, GENTACIN_KEY,
    MOVICOL_LD_KEY, "2149117F1076", "2149117F2072", HILNAMIN_GRANULES_KEY,
}) | KENACORT_KEYS
BONZOL_STRENGTHS = {"2499007F1021": "100mg", "2499007F2028": "200mg"}
BONZOL_KEYS = frozenset(BONZOL_STRENGTHS)
BOXED_PACKAGE_BRIEF_KEYS = BONZOL_KEYS | {ZESTAC_KEY} | TAGAMET_KEYS | PACKAGE_UPDATE_EVENTS.keys()
ZICTOR_KEY = "1147700S1028"
PRODUCT_SUPPLY_LINKS = {
    **dict.fromkeys((MOVICOL_LD_KEY, "2359110B2025"),
                    ("movicol", "モビコールLD・HDの供給状況を比較")),
    JUVELA_KEY: ("juvela-ointment", "ユベラ軟膏の包装別案内"),
    ZICTOR_KEY: ("zictor-tape-75mg", "ジクトルテープの1枚・7枚包装を比較"),
    **dict.fromkeys(KENACORT_KEYS, ("kenacort-a-injection", "ケナコルトの40mg・50mgを比較")),
    **dict.fromkeys(HILNAMIN_TABLETS | {HILNAMIN_POWDER_KEY, HILNAMIN_GRANULES_KEY},
                    ("hilnamin", "ヒルナミンの散・細粒・錠剤を比較")),
}
OKAYAMA_OUTPATIENT_LIST = "https://pharm.hospital.okayama-u.ac.jp/iryou/pdf/saiyouyaku_ingai_ya.pdf"
OKAYAMA_DISCONTINUATION_NOTE = (
    "岡山大学病院の院外採用薬一覧に、この規格の「販売中止」の記載があります。"
    "包装別の販売終了日は、この資料では確認できません。"
)
OKAYAMA_DISCONTINUATION_SOURCES = (
    (OKAYAMA_OUTPATIENT_LIST, "岡山大学病院 薬剤部「院外限定採用医薬品一覧」"),
)
HOSPITAL_DISCONTINUATION_REFERENCES = {
    "4490025F3050": (
        "オロパタジン塩酸塩OD錠2.5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠の販売中止が記載されています。埼玉協同病院のDIニュースにも、販売中止・供給停止に伴う採用の切り替えと、この規格の採用削除が掲載されています。",
        (
            ("https://drugshortage.jp/list-sub.php?sort=mfd&sub=4490025F3050",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
            ("https://kyoudou-hp.com/DInews/2025/677.pdf",
             "埼玉協同病院 薬剤科「DIニュース」4ページ"),
        ),
    ),
    "1179039F1150": (
        "フルボキサミンマレイン酸塩錠25mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "PTP100錠は在庫がなくなり次第販売中止で、在庫消尽の見込みは2026年9月です。"
        "九州大学病院の2026年3月の資料には、供給停止に伴い院内で同規格の「アメル」へ切り替えると記載されています。",
        (
            ("https://drugshortage.jp/drugdata.php?drugid=409240",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
            ("https://www.m-p-a.jp/pdf/広域病院からのお知らせ/20260303　九州大学病院　採用薬情報.pdf",
             "九州大学病院の採用薬情報 2ページ（宗像薬剤師会掲載）"),
        ),
    ),
    "1179039F2156": (
        "フルボキサミンマレイン酸塩錠50mg「タカタ」",
        "SCUELの公開記録では、対象規格に販売中止の記載があります。"
        "九州大学病院の2026年3月の資料では、供給停止に伴い院内で同規格の「アメル」へ切り替えるとしています。"
        "厚労省の医薬品マスターに記載された経過措置期限は2027年3月31日です。包装ごとの販売終了日は確認できていません。",
        (
            ("https://scueldata.me/supply-monitor/?q=フルボキサミンマレイン酸塩",
             "SCUEL「医薬品供給モニター」"),
            ("https://www.m-p-a.jp/pdf/広域病院からのお知らせ/20260303　九州大学病院　採用薬情報.pdf",
             "九州大学病院の採用薬情報 2ページ（宗像薬剤師会掲載）"),
            ("https://shinryohoshu.mhlw.go.jp/shinryohoshu/file/info/ymente261112.pdf",
             "厚生労働省「医薬品マスター変更内容」10ページ"),
        ),
    ),
    "3929407D1136": (
        "レボホリナート点滴静注用25mg「ヤクルト」",
        "医療用医薬品供給状況データベース（DSJP）の2026年10月14日付記録では、"
        "25mg×10瓶は在庫がなくなり次第販売中止、在庫消尽は2027年1月の見込みです。"
        "兵庫中央病院の2026年9月の資料では、25mg規格の院内採用切り替えについて、"
        "新規採用欄に「販売中止」、削除欄に「供給停止」と記載されています。",
        (
            (
                "https://drugshortage.jp/drugdata.php?drugid=429623",
                "一般社団法人asTas 医療用医薬品供給状況データベース（DSJP）",
            ),
            (
                "https://hyogochuo.hosp.go.jp/section/pdf/yakuzai/yakuzai_R809.pdf",
                "国立病院機構 兵庫中央病院「2026年9月 薬剤委員会結果」1ページ",
            ),
        ),
    ),
    "2329021D1071": (
        "レバミピド顆粒20%「タカタ」",
        "信州大学医学部附属病院の2026年9月16日付資料に、製造販売中止に伴う採用中止が記載されています。"
        "同資料では、供給停止時期を2026年9月、経過措置の満了予定を2027年3月としています。",
        (
            (
                "https://www.shinshu-u.ac.jp/faculty/medicine/department/master/i-pharm/"
                "information/6d4a1afd669be4457e12042c43ca1192.pdf",
                "信州大学医学部附属病院「第253回 薬事委員会 審議結果報告」9ページ",
            ),
        ),
    ),
    "1179042C1139": (
        "クエチアピン細粒50%「タカタ」",
        "信州大学医学部附属病院の2026年9月16日付資料に、製造販売中止に伴う採用品の切り替えが記載されています。"
        "同資料では、出荷停止は2026年10月、経過措置の満了は2027年3月の予定とされています。",
        (
            (
                "https://www.shinshu-u.ac.jp/faculty/medicine/department/master/i-pharm/"
                "information/6d4a1afd669be4457e12042c43ca1192.pdf",
                "信州大学医学部附属病院「第253回 薬事委員会 審議結果報告」8ページ",
            ),
        ),
    ),
    "3929407D2060": (
        "レボホリナート点滴静注用100mg「ヤクルト」",
        "兵庫中央病院の2026年9月の薬剤委員会資料に、100mg規格の販売中止に伴う院内採用の切り替えが記載されています。"
        "この資料に販売終了日の記載はありません。",
        (
            (
                "https://hyogochuo.hosp.go.jp/section/pdf/yakuzai/yakuzai_R809.pdf",
                "国立病院機構 兵庫中央病院「2026年9月 薬剤委員会結果」1ページ",
            ),
        ),
    ),
    "1179044F6080": (
        "オランザピンOD錠2.5mg「タカタ」",
        "東邦大学医療センター大橋病院の2026年10月20日付資料に、販売中止に伴う院内採用の切り替えが記載されています。"
        "切り替えは同院の在庫がなくなり次第とされていました。",
        (
            (
                "https://www.lab.toho-u.ac.jp/med/ohashi/yakuzai/medical_agency/"
                "ularb100000003q8-att/kyoukyuushougai20261027.pdf",
                "東邦大学医療センター大橋病院 薬事委員会「採用薬品の切り替えのお知らせ」",
            ),
        ),
    ),
    "4291011F1060": (
        "イマチニブ錠100mg「ヤクルト」",
        OKAYAMA_DISCONTINUATION_NOTE,
        OKAYAMA_DISCONTINUATION_SOURCES,
    ),
    "4490025F4057": (
        "オロパタジン塩酸塩OD錠5mg「タカタ」",
        OKAYAMA_DISCONTINUATION_NOTE,
        OKAYAMA_DISCONTINUATION_SOURCES,
    ),
    "2259002R1118": (
        "ツロブテロール塩酸塩DS小児用0.1%「タカタ」",
        "福岡大学病院と公立陶生病院の薬事委員会資料に、販売中止に伴う採用の切り替えが記載されています。"
        "福岡大学病院の2025年10月の資料では、在庫消尽は2026年1月の見込みとされていました。",
        (
            (
                "https://www.m-p-a.jp/pdf/"
                "%E5%BA%83%E5%9F%9F%E7%97%85%E9%99%A2%E3%81%8B%E3%82%89%E3%81%AE"
                "%E3%81%8A%E7%9F%A5%E3%82%89%E3%81%9B/"
                "20251107%E3%80%80%E7%A6%8F%E5%B2%A1%E5%A4%A7%E5%AD%A6%E7%97%85%E9%99%A2"
                "%E3%80%80%E6%8E%A1%E7%94%A8%E8%96%AC%E6%83%85%E5%A0%B1.pdf",
                "福岡大学病院「第312回薬事委員会報告」2ページ（宗像薬剤師会掲載）",
            ),
            (
                "https://www.tosei.or.jp/app/wp-content/uploads/2026/01/DI242-2.pdf",
                "公立陶生病院「Drug Information 242」2ページ",
            ),
        ),
    ),
    "2339004C1036": (
        "ミルラクト細粒50%",
        "横浜旭中央総合病院の2025年9月の資料では、販売中止を理由に院外採用を終了しています。"
        "包装別の販売終了日は、この資料では確認できません。",
        (
            (
                "https://imsgroup.jp/yokohama-asahi/wp-content/uploads/2025/09/pharmacy_yakuzai_202509.pdf",
                "横浜旭中央総合病院「新規採用・採用変更・採用中止医薬品のお知らせ」4ページ",
            ),
        ),
    ),
    "1179038S1064": (
        "リスペリドン内用液1mg/mL「タカタ」",
        "福岡大学病院の2026年10月の薬事委員会資料に、販売中止に伴う採用の切り替えが記載されています。"
        "同資料では販売中止の予定時期を2027年3月としています。",
        (
            (
                "https://www.m-p-a.jp/pdf/%E5%BA%83%E5%9F%9F%E7%97%85%E9%99%A2%E3%81%8B%E3%82%89%E3%81%AE%E3%8"
                "1%8A%E7%9F%A5%E3%82%89%E3%81%9B/20261112%E3%80%80%E7%A6%8F%E5%B2%A1%E5%A4%A7%E5%AD%A6%E7%97%8"
                "5%E9%99%A2%EF%BC%881007%E4%BB%98%E7%AC%AC318%E5%9B%9E%E8%96%AC%E4%BA%8B%E5%A7%94%E5%93%A1%E4%"
                "BC%9A%E5%A0%B1%E5%91%8A%EF%BC%89.pdf",
                "福岡大学病院「第318回薬事委員会報告」2ページ（宗像薬剤師会掲載）",
            ),
        ),
    ),
}
PUBLIC_SUPPLY_END_REFERENCES = {
    "2252006R2057": (
        "フェノテロール臭化水素酸塩DS小児用0.5%「タカタ」",
        "2026年11月6日の中医協資料で、メーカーが供給停止と薬価削除を希望し、"
        "厚労省が薬価基準からの削除を認めた対象品目に掲載されています。"
        "薬価の経過措置期限は2027年3月31日です。包装別の販売終了日と在庫消尽時期は公開資料で確認できていません。",
        (
            ("https://www.mhlw.go.jp/content/10808000/001766365.pdf",
             "中医協「薬価基準から削除する品目について」"),
            ("https://www.mhlw.go.jp/content/10808000/001766366.pdf",
             "中医協の別添一覧 9ページ・品目番号501"),
            ("https://shinryohoshu.mhlw.go.jp/shinryohoshu/file/info/ymente261112.pdf",
             "厚労省「医薬品マスター変更内容」7ページ"),
        ),
        "供給終了予定・薬価の経過措置",
    ),
}
# 販売中止と対象包装の両方が出典に明記されている補足資料。
PUBLIC_DISCONTINUATION_REFERENCES = {
    "1169001F1245": (
        "トリヘキシフェニジル塩酸塩錠2mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付記録では、"
        "バラ1000錠は2026年2月1日、PTP100錠は2026年3月1日を実施日とする販売中止が記載されています。"
        "SP1000錠にも、2021年の販売中止の記録があります。",
        (
            ("https://drugshortage.jp/list-all.php?keyword=%E5%A1%A9%E9%85%B8&page=19",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "3399006F2260": (
        "サルポグレラート塩酸塩錠100mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/updatehistory.php?date=2025-07-16",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "3399006F1263": (
        "サルポグレラート塩酸塩錠50mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）では、PTP100錠に販売中止の記載があります。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=3399006F1263",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1141007R1060": (
        "アセトアミノフェンDS小児用20%「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、バラ100gは在庫がなくなり次第販売中止となり、在庫消尽は2027年3月の見込みとあります。",
        (
            ("https://drugshortage.jp/drugdata.php?drugid=379833",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2171022F5199": (
        "アムロジピン錠10mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）では、バラ500錠とPTP100錠に販売中止の記載があります。",
        (
            ("https://www.drugshortage.jp/itemdata.php?itemid=4987120217821",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179045S4063": (
        "アリピプラゾール内用液12mg分包「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、28包入りの販売中止が記載されています。",
        (
            ("https://drugshortage.jp/updatehistory.php?date=2025-07-16",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179045S2060": (
        "アリピプラゾール内用液3mg分包「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、28包入りの販売中止が記載されています。",
        (
            ("https://drugshortage.jp/updatehistory.php?date=2025-07-16",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179045S3067": (
        "アリピプラゾール内用液6mg分包「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、28包入りの販売中止が記載されています。",
        (
            ("https://drugshortage.jp/updatehistory.php?date=2025-07-16",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179045C1027": (
        "アリピプラゾール細粒1%「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、バラ100gは2027年3月1日に販売中止予定とあります。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "3943001F1560": (
        "アロプリノール錠100mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/updatehistory.php?date=2025-07-16",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "3943001F2221": (
        "アロプリノール錠50mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/updatehistory.php?date=2025-07-16",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "4291011F2040": (
        "イマチニブ錠200mg「ヤクルト」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP20錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=4291011F2040",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1190401G1050": (
        "エダラボン点滴静注30mgバッグ「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、100mL入りのソフトバッグ10キットは2027年3月1日に販売中止予定とあります。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179044F5083": (
        "オランザピンOD錠10mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付の記録に、PTP100錠は2027年3月1日に販売中止予定とあります。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=1179044F5164",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179044F4087": (
        "オランザピンOD錠5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付の記録に、PTP100錠は2027年3月1日に販売中止予定とあります。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=1179044F4036",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "4490025F1210": (
        "オロパタジン塩酸塩錠2.5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）では、バラ500錠に販売中止の記載があります。",
        (
            ("https://drugshortage.jp/list-all.php?keyword=オロパタジン",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "4490025F2216": (
        "オロパタジン塩酸塩錠5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠は在庫がなくなり次第販売中止とあります。",
        (
            ("https://drugshortage.jp/drugdata.php?drugid=278700",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2160003S1020": (
        "スマトリプタン内用液50mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、14包入りの販売中止が記載されています。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179024C1106": (
        "ゾテピン細粒10%「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、バラ500gの販売中止が記載されています。",
        (
            ("https://drugshortage.jp/updatehistory.php?date=2025-07-16",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179024F3083": (
        "ゾテピン錠100mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=1179024F3075",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179024F1099": (
        "ゾテピン錠25mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/updatehistory.php?date=2025-07-16",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179024F2095": (
        "ゾテピン錠50mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠は在庫がなくなり次第販売中止とあります。",
        (
            ("https://drugshortage.jp/drugdata.php?drugid=278694",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1129009S2020": (
        "ゾルピデム酒石酸塩内用液10mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、70包入りは2027年3月1日に販売中止予定とあります。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1129009S1023": (
        "ゾルピデム酒石酸塩内用液5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、70包入りは2027年3月1日に販売中止予定とあります。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2160004F2058": (
        "ゾルミトリプタンOD錠2.5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）では、PTP12錠に販売中止の記載があります。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=2160004F2058",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2259707S1195": (
        "ツロブテロールテープ0.5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、70枚と350枚の包装の販売中止が記載されています。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2259707S2191": (
        "ツロブテロールテープ1mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、70枚と350枚の包装の販売中止が記載されています。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2259707S3198": (
        "ツロブテロールテープ2mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、70枚と350枚の包装の販売中止が記載されています。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1190012F6214": (
        "ドネペジル塩酸塩OD錠10mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付の記録に、PTP28錠は2027年3月1日に販売中止予定とあります。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=1190012F6141",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1190012F3185": (
        "ドネペジル塩酸塩OD錠3mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付の記録に、PTP28錠は2027年3月1日に販売中止予定とあります。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=1190012F3126",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1190012F4181": (
        "ドネペジル塩酸塩OD錠5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付の記録に、PTP56錠とPTP140錠は2027年3月1日に販売中止予定とあります。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=1190012F4025",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179041F1238": (
        "パロキセチン錠10mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の告知履歴に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/drugdata.php?drugid=318234",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179041F2234": (
        "パロキセチン錠20mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、PTP100錠は2027年3月1日に販売中止予定とあります。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179041F3176": (
        "パロキセチン錠5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年5月1日付の記録に、PTP100錠は2027年3月1日に販売中止予定とあります。",
        (
            ("https://www.drugshortage.jp/updatehistory.php?date=2026-05-02",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2189016F2164": (
        "ピタバスタチンCa錠2mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=2189016F2156",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2189016F3098": (
        "ピタバスタチンCa錠4mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年7月15日付の記録に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=2189016F3098",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "6250031F1099": (
        "ファムシクロビル錠250mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付の告知履歴に、PTP42錠は2026年12月に販売中止予定とあります。",
        (
            ("https://drugshortage.jp/drugdata.php?drugid=325481",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "2325401D1108": (
        "ファモチジン注射用20mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）では、20mgの10管と50管の包装に販売中止の記載があります。",
        (
            ("https://drugshortage.jp/drugdata.php?drugid=441126",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "4229401D1070": (
        "ペメトレキセド点滴静注用500mg「ヤクルト」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付の記録に、500mgの1瓶包装は販売中止で、在庫は消尽済みとあります。",
        (
            ("https://drugshortage.jp/drugdata.php?drugid=409269",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1190018F6173": (
        "メマンチン塩酸塩OD錠20mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付の記録に、PTP56錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/list-sub.php?sort=std&sub=1190018F6033",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1329710Q1060": (
        "モメタゾン点鼻液50μg「タカタ」56噴霧用",
        "医療用医薬品供給状況データベース（DSJP）では、56噴霧用の5瓶包装に販売中止の記載があります。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=1329710Q1035",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "4490023F2284": (
        "フェキソフェナジン塩酸塩錠30mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2025年6月25日付の記録に、PTP100錠の販売中止が記載されています。",
        (
            ("https://drugshortage.jp/list-sub.php?sub=4490023F2039",
             "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),
        ),
    ),
    "1179050F1032": (
        "アトモキセチン錠5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "PTP140錠は販売中止で、在庫は消尽済みとされています。",
        (("https://drugshortage.jp/drugdata.php?drugid=409247",
          "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),),
    ),
    "1179050F2039": (
        "アトモキセチン錠10mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "PTP140錠は販売中止で、在庫は消尽済みとされています。",
        (("https://drugshortage.jp/drugdata.php?drugid=409248",
          "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),),
    ),
    "1179050F3035": (
        "アトモキセチン錠25mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "PTP140錠は販売中止で、在庫は消尽済みとされています。",
        (("https://drugshortage.jp/drugdata.php?drugid=409249",
          "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),),
    ),
    "1179050F4031": (
        "アトモキセチン錠40mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "PTP140錠は販売中止で、在庫は消尽済みとされています。",
        (("https://drugshortage.jp/drugdata.php?drugid=409250",
          "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),),
    ),
    "1190018F4170": (
        "メマンチン塩酸塩OD錠5mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "PTP56錠は販売中止で、在庫は消尽済みとされています。バラ100錠にも販売中止の記載があります。",
        (("https://drugshortage.jp/drugdata.php?drugid=409260",
          "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),),
    ),
    "1190018F5177": (
        "メマンチン塩酸塩OD錠10mg「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "PTP56錠は在庫がなくなり次第販売中止で、在庫消尽の見込みは2026年11月です。バラ100錠にも販売中止の記載があります。",
        (("https://drugshortage.jp/drugdata.php?drugid=409261",
          "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),),
    ),
    "1319742Q1179": (
        "レボフロキサシン点眼液0.5%「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "5mL×5瓶は在庫がなくなり次第販売中止で、在庫消尽の見込みは2027年2月です。5mL×10瓶にも販売中止の記載があります。",
        (("https://drugshortage.jp/drugdata.php?drugid=409257",
          "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),),
    ),
    "1319742Q2116": (
        "レボフロキサシン点眼液1.5%「タカタ」",
        "医療用医薬品供給状況データベース（DSJP）の2026年8月4日付記録では、"
        "5mL×10瓶は在庫がなくなり次第販売中止で、在庫消尽の見込みは2027年2月です。",
        (("https://drugshortage.jp/drugdata.php?drugid=409259",
          "一般社団法人asTas「医療用医薬品供給状況データベース（DSJP）」"),),
    ),
}
# drugs-data の generate_curated_pages.py（CATEGORY_MIN_ROWS）と同じ基準。
# 分類ページが生成される分類だけにリンクし、404を出さない。
CATEGORY_MIN_ROWS = 3
# drugs-data の generate_curated_pages.py（INGREDIENT_MIN_ROWS 等・ingredient_groups）と同じ基準・slug。
# 成分ページが生成される一般名だけにリンクし、404を出さない。
INGREDIENT_MIN_ROWS = 3
INGREDIENT_MIN_ROWS_WITH_RESTRICTION = 2
FORMAL_YJ_RE = re.compile(r"^[0-9][0-9A-Z]{11}$")
INTERNAL_ITEM_ID_RE = re.compile(r"^X[0-9]{5}$")

# LP(index.html)の mapStatus / STATUS と同じ判定・配色
# color は淡い bg の上に載る文字色。淡色地の上では元のステータス色のままだと
# コントラストが 2.5〜4.5:1 にしかならず WCAG AA(4.5:1) を満たさなかったため、
# 色相は保ったまま暗くしてある（供給状況はこのページの中心情報なので読めることを優先）。
# 括弧内は bg に対する実測コントラスト比。
STATUSES = {
    "ok":      {"label": "通常出荷", "color": "#227D4F", "bg": "#E7F6EE"},  # 4.56:1 (旧#2FAE6E は2.54:1)
    "limited": {"label": "限定出荷", "color": "#9F5E11", "bg": "#FCF0DF"},  # 4.58:1 (旧#B96D14 は3.55:1)
    "stopped": {"label": "供給停止", "color": "#B03434", "bg": "#FBE7E7"},  # 4.99:1 (旧#C23A3A は4.47:1)
    "ended":   {"label": "販売中止", "color": "#7A5E49", "bg": "#F2EBE4"},  # 4.87:1 (旧#8A6A52 は4.17:1)
}
STATUS_NOTES = {
    "ok":      "厚生労働省公表データ上、通常出荷として収録されています。メーカー案内や実際の流通状況と異なる場合があります。",
    "limited": "厚生労働省公表データ上、限定出荷として収録されています。実際の受注可否は卸・メーカーにご確認ください。",
    "stopped": "厚生労働省公表データ上、供給停止として収録されています。出荷再開の見込みはメーカーの案内もご確認ください。",
    "ended":   "厚生労働省公表データ上、販売中止として収録されています。今後の対応はメーカー・卸の最新情報も確認し、医師・薬剤師等の専門職でご判断ください。",
}
ITEM_HUBS = {
    "limited": {
        "label": "限定出荷（出荷調整）",
        "h1": "医薬品の出荷調整・限定出荷一覧",
        "description": ("厚生労働省公表データ上で限定出荷（一般に出荷調整とも呼ばれる状態）となっている医療用医薬品を、"
                        "商品名・規格・メーカー・更新日とともに確認できます。"),
        "intro": ("厚生労働省公表データ上の供給区分が「限定出荷」の品目を掲載しています。"
                  "実際の受注可否や在庫を示す一覧ではありません。"),
    },
    "stopped": {
        "label": "供給停止",
        "h1": "供給停止の医薬品一覧",
        "description": ("厚生労働省公表データ上で供給停止となっている医療用医薬品を、"
                        "商品名・規格・メーカー・更新日とともに確認できます。"),
        "intro": ("厚生労働省公表データ上の供給区分が「供給停止」の品目を掲載しています。"
                  "出荷再開見込みはメーカーの最新案内もご確認ください。"),
    },
    "supplemental": {
        "label": "販売中止・メーカー補足",
        "h1": "販売中止案内・薬価削除予定・メーカー補足の医薬品一覧",
        "description": ("販売中止、薬価削除予定、検証済みメーカー公式案内など、"
                        "厚生労働省の供給区分と分けて確認すべき補足情報がある医療用医薬品の一覧です。"),
        "intro": ("販売中止・薬価削除予定、またはメーカー公式の補足情報を収録した品目を掲載しています。"
                  "厚生労働省の現在の供給区分とメーカーの今後の予定は別の情報です。"),
    },
    "resumed": {
        "label": "通常出荷へ回復",
        "h1": "最近、通常出荷へ戻った医薬品一覧",
        "description": ("直近30日以内に厚生労働省公表データ上で限定出荷・供給停止から"
                        "通常出荷へ戻った医療用医薬品を確認できます。"),
        "intro": ("直近30日以内の公表区分変更で、限定出荷・供給停止から「通常出荷」へ戻り、"
                  "現在も通常出荷の品目を掲載しています。検知日はサイトが変更を確認した日です。"
                  "包装別の出荷再開日や卸の在庫はメーカー・卸にご確認ください。"),
    },
    "recent-restrictions": {
        "label": "最近の限定出荷・供給停止",
        "h1": "最近、限定出荷・供給停止になった医薬品一覧",
        "description": ("直近30日以内に厚生労働省公表データ上で限定出荷または供給停止へ変更され、"
                        "現在もその区分にある医療用医薬品を確認できます。"),
        "intro": ("公表データ上で新たに確認された区分変更を掲載しています。検知日はサイトが変更を確認した日です。"
                  "実際の制限開始日、受注可否、流通在庫を示す一覧ではありません。"),
    },
}
ITEM_HUB_SLUGS = frozenset(ITEM_HUBS)
# 詳細表で優先的に上へ並べる列(LPの DETAIL_ORDER と同じ考え方)
DETAIL_ORDER = ["規格", "供給状況", "理由", "解除・解消見込み", "出荷量状況", "代替候補", "一般名", "製造メーカー",
                "販売メーカー", "薬効分類", "薬価", "経過措置期限",
                "ステータス更新日", "更新日", "YJコード"]
SKIP_COLS = {"商品名", "今回更新"}
SUPPLY_METADATA_RE = re.compile(
    r"^解除/解消見込み:\s*(.*?)\s*/\s*出荷量状況:\s*(.*)$")


def split_supply_metadata(label: str, value: str) -> list[tuple[str, str]]:
    """CSVの誤解を招く列名を、収録内容に即した表示項目へ分ける。"""
    if label != "代替候補":
        if label == "出荷量状況" and value.strip() in {"－", "-"}:
            return [(label, "区分の記載なし")]
        return [(label, value)]
    match = SUPPLY_METADATA_RE.match(value)
    if not match:
        return [(label, value)]
    return [("解除・解消見込み", match.group(1).strip()),
            ("出荷量状況", "区分の記載なし" if match.group(2).strip() in {"－", "-"} else match.group(2).strip())]


def ld_json(value: object) -> str:
    """HTMLのscript要素を閉じられない形でJSON-LDを埋め込む。"""
    return (json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            .replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"))


def supply_metadata_values(row: dict) -> dict[str, str]:
    """供給CSVの直接列と、旧互換の複合列から公表値を取り出す。"""
    values = {}
    for field in ("解除・解消見込み", "出荷量状況"):
        value = str(row.get(field) or "").strip()
        if field == "出荷量状況" and value in {"－", "-"}:
            value = "区分の記載なし"
        if value:
            values[field] = value
    legacy = str(row.get("代替候補") or "").strip()
    if legacy:
        for field, value in split_supply_metadata("代替候補", legacy):
            if field in {"解除・解消見込み", "出荷量状況"} and value:
                values.setdefault(field, value)
    return values


def official_status_meaning(row: dict, status: str) -> str:
    """厚労省が公開している出荷対応区分の意味を、推測せず短く示す。"""
    raw = str(row.get("供給状況") or "")
    if status == "ok":
        return "この公表区分は、個別包装の実在庫や卸での受注可否を示すものではありません。"
    if status == "limited":
        if "自社の事情" in raw:
            return "自社の事情により、全ての受注に対応できない区分です。"
        if "他社品の影響" in raw:
            return "他社品の影響等により、全ての受注に対応できない区分です。"
        return "その他の理由により、全ての受注に対応できない区分です。"
    if status == "stopped":
        return "市場への供給を停止している区分です。"
    return "販売中止として収録されている品目です。"


def quick_answers_html(row: dict, status: str, display_name: str, *,
                       has_manufacturer_notices: bool = False) -> str:
    """検索者の「なぜ・解除見込み」に、公表値だけで答える要点欄。"""
    raw_status = str(row.get("供給状況") or STATUSES[status]["label"]).strip()
    reason = str(row.get("理由") or "").strip() or "記載なし"
    metadata = supply_metadata_values(row)
    release = metadata.get("解除・解消見込み", "記載なし")
    shipment = metadata.get("出荷量状況", "記載なし")
    shipment_summary = ("出荷量の区分は公表データに記載されていません。"
                        if shipment in {"区分の記載なし", "記載なし"}
                        else f'出荷量状況の記載は「<strong>{esc(shipment)}</strong>」です。')
    updated = official_row_date(row) or "確認できません"
    if status == "limited":
        question = f"{display_name}はなぜ限定出荷（出荷調整）？"
    elif status == "stopped":
        question = f"{display_name}はなぜ供給停止？"
    elif status == "ended":
        question = f"{display_name}の販売中止・供給状況は？"
    else:
        question = "厚労省の公表上の出荷区分は？"
    reason_part = (f'、理由欄は「<strong>{esc(reason)}</strong>」'
                   if status != "ok" else "")
    followup = "公表されていない個別事情は推測していません。"
    if status == "ok" and has_manufacturer_notices:
        followup = '包装・販売経路ごとの情報は、<a href="#manufacturerNoticesTitle">メーカー案内（原文リンク・日付）</a>をご確認ください。'
    return f'''<section class="quick-answers" aria-labelledby="quickAnswerTitle">
      <h2 id="quickAnswerTitle">公表情報の要点</h2>
      <dl>
        <div><dt>{esc(question)}</dt><dd>厚生労働省公表データの出荷対応は「<strong>{esc(raw_status)}</strong>」{reason_part}です。{esc(official_status_meaning(row, status))}{followup}</dd></div>
        <div><dt>解除・解消見込みの公表区分は？</dt><dd>公表欄の記載は「<strong>{esc(release)}</strong>」です。この欄は見込みの有無を示す区分です。具体的な時期は厚生労働省の公式システムとメーカー案内の原文もご確認ください。</dd></div>
        <div><dt>公表上の出荷量は？</dt><dd>{shipment_summary}実際の在庫や受注可否は卸・メーカーにもご確認ください。</dd></div>
        <div><dt>この品目情報はいつ更新？</dt><dd>品目行で確認できる最新日は「<strong>{esc(updated)}</strong>」です。サイト全体の基準日は、このページ上部で別に表示します。</dd></div>
      </dl>
    </section>'''


def supply_answer_html(row, status, notices=(), lifecycle=None, bulletins=None, *, has_brief=False, compact=False):
    """現在区分・公表理由とメーカーの説明を分離し、終了理由を推測しない。"""
    reason = str(row.get("理由") or "").strip() or "記載なし"
    label = STATUSES[status]["label"]
    heading = (f'<p class="supply-class">供給区分（品目全体）<strong>{label}</strong></p><p>' if compact else
               f'<p>厚生労働省公表データ上の供給区分は「<strong>{label}</strong>」です。')
    parts = [heading
             + (f'公表理由は「<strong>{esc(reason)}</strong>」です。' if status != "ok" else "")
             + f'品目行の更新日：{esc(official_row_date(row) or "確認できません")}。</p>']
    if status == "ended":
        parts.append(f'<p>{esc(STATUS_NOTES[status])}</p>')
    matches = matching_manufacturer_notices(row, notices, bulletins)
    # 包装限定・原典変更検出済みの理由を品目全体の回答へ転用しない。
    reasons = [m for m in matches if not has_brief and not m["source_changed"]
               and m["notice"].get("id") != TELMISARTAN_DOCS[TELMISARTAN_80][0]  # 一覧の掲載範囲は供給理由ではない。
               and m["target"]["scope"] == "product" and m["notice"].get("reason")]
    for match in reasons:
        notice = match["notice"]
        parts.append(f'<p>メーカー説明の理由（{esc(notice["title"])}）：{esc(notice["reason"])}'
                     f' <a href="#manufacturerNoticesTitle">メーカー原文・公表年月日・確認日を見る</a></p>')
    if any(not match["source_changed"] and not is_mixed_sawai_notice(match) and any(
        group.get("source_url") == match["notice"]["url"] and item_key(row) in group.get("target_yj_codes", ())
        for group in match["notice"].get("alternatives", ())
    ) for match in matches):
        parts.append('<p><a href="#manufacturerNoticesTitle">メーカーが案内した原因・代替候補を見る</a></p>')
    # 終了理由の確認案内は検索改善の対象品目だけに限定する。
    # 薬価削除予定や通常出荷の他品目へ、終了理由不明の文言を一律に加えない。
    if item_key(row) in REVOTOMIN_VARIANTS | {"2242001B2335", "3339950R1142"}:
        has_end_notice = any(not m["source_changed"] and m["notice"].get("event_type") == "discontinued"
                             for m in matches)
        if not has_end_notice:
            parts.append('<p>このページに収録した情報だけでは、メーカーが説明する具体的な販売終了理由は確認できません。'
                         '理由は推測せず、メーカー原文での確認が必要です。</p>')
        parts.append(f'<p>供給停止・販売中止・製造中止・薬価削除は別の情報です。'
                     f'<a href="{DISCONTINUATION_GUIDE}">終了案内と薬価の確認手順</a>で確認先を分けて説明しています。</p>')
    if item_key(row) == JUVELA_KEY and status == "limited":
        parts.append('<p>この公表区分は限定出荷です。販売中止を示す区分ではありません。</p>')
    return "".join(parts)


# ブランドと規格の対応を推測せず、確認対象の正式YJを明示する。
REVOTOMIN_VARIANTS = frozenset({"1172014F1043", "1172014F2120", "1172014F3070",
                              "1172014B1033", "1172014B2048", "1172014D1077"})


MOVICOL_STRENGTHS = {MOVICOL_LD_KEY: "LD", "2359110B2025": "HD"}


# 単位、剤形、引用符内の屋号などを残し、規格を表す部分だけを切り出す。
STRENGTH_NUMBER = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?"
STRENGTH_TOKEN = re.compile(
    rf"(?<![0-9.,])({STRENGTH_NUMBER})(mg|μg|mcg|ng|g|mL|L|w/v%|%|mEq|IU|万単位|千単位|単位|国際単位|μL|kBq|MBq)"
)
STRENGTH_CODES = {"LD": "LD/HD", "HD": "LD/HD", "AP": "AP/BP", "BP": "AP/BP",
                  "MD": "MD/EX", "EX": "MD/EX"}
STRENGTH_STATUS = {
    "①通常出荷": "ok", "②限定出荷（自社の事情）": "limited",
    "③限定出荷（他社品の影響）": "limited", "④限定出荷（その他）": "limited",
    "⑤供給停止": "stopped",
}


def strength_identity(row):
    """同じ製品の規格違いを探すキーと、原表から表示する規格名。"""
    code = row.get("YJコード", "")
    fields = tuple(normalized_text(row.get(k)) for k in ("一般名", "製造メーカー", "販売メーカー"))
    name = unicodedata.normalize("NFKC", row.get("商品名") or "").strip()
    spec = unicodedata.normalize("NFKC", row.get("規格") or "").strip()
    if not (re.fullmatch(r"[0-9]{6}[A-Z0-9][A-Z][0-9]{4}", code) and name and spec and all(fields)):
        return None
    if any(v in {"不明", "未確認", "未収載", "-", "ー"} for v in fields):
        return None
    # 屋号そのものは比較条件として残す。屋号の後に容量・噴霧回数が続く販売名にも対応。
    tail = re.fullmatch(r"(.+「[^」]+」-?)(" + STRENGTH_NUMBER + r")(mg|mL|噴霧用)", name)
    if tail:
        return (code[:8], fields, "tail", tail[1], tail[3]), tail[2] + tail[3]
    base, sep, seller = name.partition("「")
    key = (code[:8], fields, sep + seller)
    tokens = list(STRENGTH_TOKEN.finditer(base))
    if tokens:
        pattern = STRENGTH_TOKEN.sub(r"#\2", base)
        # 分母や濃度を省略しない（例 200単位/mLシリンジ20mL）。
        label = base[tokens[0].start():tokens[-1].end()]
        denominator = re.match(r"/(?:mL|L|g|時間|日)", base[tokens[-1].end():])
        if denominator:
            label += denominator.group()
        return (key, "dose", pattern), label
    special = re.fullmatch(r"(オーグメンチン配合錠)(125SS|250RS)|(フリウェル配合錠)(ULD|LD)|"
                           r"(エスエーワン配合カプセル)(T20|T25)|(メネシット配合錠)(100|250)|"
                           r"(トロンビン経口・外用剤)(5千|1万)", base)
    if special:
        family, strength = [part for part in special.groups() if part]
        return (key, "code", family), strength
    suffix = base[-2:]
    if suffix in STRENGTH_CODES and base[:-2].endswith(("配合錠", "配合内用剤", "配合OD錠", "配合カプセル")):
        return (key, "code", base[:-2], STRENGTH_CODES[suffix]), suffix
    # 単位なしの販売名は規格欄の先頭の数値とも一致する場合だけ扱う。
    bare = re.search(rf"(錠|カプセル|細粒|静注用|注射用|注射液|坐剤|F)({STRENGTH_NUMBER})(注)?$", base)
    if bare and re.match(re.escape(bare[2]) + r"(?:mg|μg|g|mL|単位|国際単位|万単位)", spec.lstrip("(").replace(",", "")):
        return (key, "bare", base[:bare.start(2)], bare[3]), spec
    # 同じ販売名の輸液など。品名から容量を推定せず規格欄をそのまま使う。
    return (key, "spec", base), spec


def strength_groups(rows, generated_keys):
    from collections import Counter, defaultdict
    frequencies = Counter(item_key(row) for row in rows)
    groups = defaultdict(list)
    specs = {}
    for row in rows:
        code = item_key(row)
        if code not in generated_keys:
            continue
        identity = strength_identity(row)
        if identity:
            family, label = identity
            specs[code] = unicodedata.normalize("NFKC", row["規格"]).strip()
            groups[family].append((code, label, STRENGTH_STATUS.get(row.get("供給状況"))))
    result = {}
    for choices in groups.values():
        if len(choices) < 2 or any(frequencies[k] != 1 or not st for k, _, st in choices):
            continue
        if len({normalized_text(label) for _, label, _ in choices}) != len(choices):
            if not all("mL" in specs[k] for k, _, _ in choices):
                continue
            # 注射液など同じ濃度でも容量が異なる場合は、全規格を原表の規格欄で表示。
            if len({normalized_text(specs[k]) for k, _, _ in choices}) != len(choices):
                continue
            choices = [(k, specs[k], st) for k, _, st in choices]
        def order(choice):
            numbers = re.findall(STRENGTH_NUMBER, choice[1])
            return tuple(float(n.replace(",", "")) for n in numbers), choice[0]
        ordered = sorted(choices, key=order)
        for key, _, _ in ordered:
            result[key] = ordered
    return result


def strength_switch(current, choices, excel_date):
    if not choices or not excel_date:
        return ""
    buttons = []
    for key, dose, status in choices:
        selected = key == current
        tag = "div" if selected else "a"
        attrs = 'aria-current="page"' if selected else f'href="{key}.html" data-dsn-event="related-item-open"'
        marker = '<small>表示中</small>' if selected else '<span aria-hidden="true">›</span>'
        info = STATUSES[status]
        dose = re.sub(r"(%|mL|mg|単位|\))(?=[0-9])", r"\1 ", dose)
        buttons.append(f'<{tag} {attrs}><b>{esc(dose)}</b>{marker}'
                       f'<strong class="strength-{status}">{info["label"]}</strong></{tag}>')
    compare = ('<a class="strength-compare" href="../products/movicol.html" '
               'data-dsn-event="related-item-open">モビコールLD・HDの供給状況を比較</a>'
               if current in MOVICOL_STRENGTHS else "")
    size = "three" if len(choices) == 3 else ("many" if len(choices) > 3 else "two")
    return (f'<nav class="strength-switch" data-layout="{size}" aria-label="公開中の規格を切り替える">'
            f'<p>規格を選ぶ<span>厚労省 {esc(excel_date)} 基準</span></p>'
            '<small>同じ剤形の供給区分（個別ページのある規格のみ表示）</small>'
            + "".join(buttons) + compare + '</nav>')


def other_strength_links(choices, generated_keys):
    """同じ製品・剤形で個別URLのない規格だけ、YJ指定で検索画面内の詳細に移動。"""
    links = [
        f'<a href="../#item={key}" data-dsn-event="related-item-open">{esc(label)}を開く</a>'
        for key, label, _ in choices if key not in generated_keys and FORMAL_YJ_RE.fullmatch(key)
    ]
    if not links:
        return ""
    return ('<nav class="other-strengths" aria-label="同じ剤形のほかの規格">'
            '<span>サイト内検索でほかの規格を確認</span>' + "".join(links) + '</nav>')


OTHER_STRENGTH_STYLE = """<style>
.other-strengths{display:flex;align-items:center;flex-wrap:wrap;gap:0 12px;font-size:.9rem;line-height:1.5;margin:.4rem 0;overflow-wrap:anywhere}
.other-strengths>span{flex-basis:100%}
.other-strengths a{display:inline-flex;align-items:center;min-height:44px;max-width:100%;font-weight:700;color:inherit;text-decoration:underline;text-underline-offset:3px}
.other-strengths a:focus-visible{outline:3px solid currentColor;outline-offset:2px}
</style>"""


STRENGTH_SWITCH_CSS = "<style>" + "".join(
    f'.strength-switch .strength-{key}{{color:{info["color"]};background:{info["bg"]}}}'
    for key, info in STATUSES.items()
) + """
.strength-switch{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;max-width:34rem;margin:14px 0;color:var(--winter-ink,var(--ink,#132f5a));line-height:1.4}
.strength-switch>small{grid-column:1/-1;color:var(--winter-sub,var(--muted,#455e7f));margin-top:-4px}
.strength-switch>[aria-current="page"] small{color:#264675}
.strength-switch{overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.strength-switch[data-layout=three]{grid-template-columns:repeat(3,minmax(0,1fr))}
@media(min-width:600px){.strength-switch[data-layout=many]{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:540px){
.strength-switch[data-layout=three]{gap:5px}
.strength-switch[data-layout=three]>:is(div,a:not(.strength-compare)){display:flex;flex-direction:column;justify-content:space-between;align-items:center;padding:6px 2px;text-align:center}
.strength-switch[data-layout=three] a span{display:none}
.strength-switch[data-layout=three] a b{text-decoration:underline;text-underline-offset:3px}
.strength-switch[data-layout=three] strong{font-size:.81rem;padding:3px 4px}
.strength-switch[data-layout=three] b{font-size:1rem}
.strength-switch>:is(div,a:not(.strength-compare)) b{line-height:1.22}
}
.strength-switch[data-layout=many]>:is(div,a),.strength-switch[data-layout=two]>:is(div,a:not(.strength-compare)){display:flex;flex-wrap:wrap;align-content:space-between;justify-content:space-between}
.strength-switch[data-layout=many] strong,.strength-switch[data-layout=two] strong{margin-right:auto}
.strength-switch b{max-width:100%}
.strength-switch>p{grid-column:1/-1;display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 8px;margin:0;font-size:.875rem;font-weight:700}
.strength-switch>p span{font-weight:500;color:var(--winter-sub,var(--muted,#455e7f));font-variant-numeric:tabular-nums}
.strength-switch>:is(div,a:not(.strength-compare)){box-sizing:border-box;display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:4px;padding:8px 10px;border:1px solid #a7bee5;border-radius:12px;background:#fff;color:#163d8e;text-decoration:none}
.strength-switch>div[aria-current="page"]{background:#edf4ff;box-shadow:inset 0 0 0 2px #2f63e8}
.strength-switch b{font-size:1.125rem}
.strength-switch small{font-size:.8rem;font-weight:700}
.strength-switch strong{grid-column:1/-1;justify-self:start;font-size:.9rem;padding:3px 8px;border-radius:6px}
.strength-switch a span{font-size:1.45rem;line-height:1}
.strength-switch a:hover{box-shadow:inset 0 0 0 1px #2f63e8}
.strength-switch a:focus-visible{outline:3px solid #1744bc;outline-offset:2px}
.strength-switch .strength-compare{grid-column:1/-1;display:block;align-content:center;text-wrap:balance;min-height:44px;color:#1b50bc;font-size:.9rem;text-underline-offset:3px;font-weight:700}
</style>"""


# Only the reviewed third edition covers these two packs. Later notices must
# be reviewed before the compact presentation is enabled again.
MOVICOL_PDF_SHA = "65a547f995712a71111486050eed9f77ee846ceb5bce350e825159b05e0f4624"


def movicol_pack(row, matches, bulletins):
    key = row.get("YJコード")
    dose = MOVICOL_STRENGTHS.get(key)
    if not dose or bulletins is None or not matches:
        return None
    ld = dose == "LD"
    expected = "limited" if ld else "stopped"
    if (strict_status(row.get("供給状況")) != expected
            or row.get("販売メーカー") != "EAファーマ"
            or row.get("製造メーカー") != "EAファーマ"
            or normalized_text(row.get("規格")) != ("6.8523g1包" if ld else "13.7046g1包")
            or normalized_text(row.get("商品名")) != normalized_text("モビコール配合内用剤" + dose)):
        return None
    candidates = [m for m in matches if m["notice"].get("id") != "eapharma-movicol-ld-hd-supply-second-202610"]
    if len(candidates) != 1:
        return None
    match, = candidates
    notice, target = match["notice"], match["target"]
    if (match["source_changed"] or manufacturer_notice_needs_review(notice, bulletins)
            or notice.get("id") != f"eapharma-movicol-{dose.lower()}-supply-third-202612"
            or notice.get("sha256") != MOVICOL_PDF_SHA
            or notice.get("url") != "https://www.eapharma.co.jp/hubfs/medical/news/2026/MVC-info_3.pdf"
            or notice.get("announced_at") != "2026-12" or notice.get("source_issuer") != "EAファーマ"
            or target.get("seller") != "EAファーマ" or target.get("yj_code") != key
            or len(target.get("packages", [])) != 1):
        return None
    pack = target["packages"][0]
    if (pack.get("package") != dose + " 100包（EAファーマ販売）"
            or pack.get("unified_product_code") != ("699059402" if ld else "699059426")
            or pack.get("supply", {}).get("status") != expected):
        return None
    return notice, pack


def movicol_intro(row, dose, switch, jan, reviewed, official, inquiry=""):
    notice, pack = reviewed
    supply = pack["supply"]
    label = "小児患者に限定して出荷を継続" if dose == "LD" else supply["status_text"]
    volume = "B（出荷量減少）" if dose == "LD" else "C（出荷停止）"
    spec = unicodedata.normalize("NFKC", row["規格"])
    return f'''<div class="mvc">
<div class="mvc-hero"><p>EAファーマ</p><h1>モビコール配合内用剤 <span>{dose}</span></h1>
<p class="spec"><b>{esc(spec)}</b>　YJ {esc(row["YJコード"])}</p></div>
{switch}{inquiry}
<section class="mvc-pack"><div><h2>{dose}　100包</h2><small>EAファーマ ｜ 2026年12月の案内</small>
<p>{esc(label)}</p></div>{jan}</section>
<div class="mvc-pair"><section class="mvc-maker"><h2>メーカーの説明・対象包装</h2>
<p>{esc(notice["reason"])}</p><p><b>{esc(supply["note"])}</b></p>
<p>案内時点の出荷量　{volume}</p>
<a href="{esc(notice["url"])}" data-dsn-event="official-source-open">EAファーマの原文（第3版・PDF）↗</a></section>
{official}</div></div>'''


MOVICOL_STYLE = """<style>
body:has(.mvc){background:linear-gradient(135deg,#e2ecff,transparent 70%) no-repeat 0 0/100% 720px,#f4f8ff}
.wrap:has(.mvc) .site{padding:12px 0}
.wrap:has(.mvc) .site a:first-child{font-size:17px;color:#132f5a}
.wrap:has(.mvc):has(.site){max-width:992px;margin:auto;padding:0 16px 36px}
.card:has(>.mvc){background:transparent;border:0;box-shadow:none;padding:0}
.mvc{font:16px/1.6 -apple-system,"Hiragino Sans",sans-serif;color:#142e55;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.mvc .mvc-hero{background:linear-gradient(90deg,#f6fbff 18%,#eef6ffed 45%,transparent 72%),url(../winter/crystal-corridor-wide.webp) right 52%/70% auto no-repeat;border:1px solid white;border-radius:16px;padding:20px 24px;margin:12px 0}
.mvc h1{font-size:clamp(18px,4.8vw,32px);line-height:1.45;letter-spacing:-.035em;margin:2px 0}
.mvc h1 span,.mvc a{color:#174db6}
.mvc .mvc-hero p,.mvc small{font-size:14px;color:#455b7b;margin:0}
.mvc .strength-switch{max-width:none;margin:14px 0 0}
.mvc .strength-switch[data-layout=two] strong{margin:0 0 0 auto}
.mvc .strength-switch>:is(div,a:not(.strength-compare)){padding:10px;min-height:48px}
.mvc .strength-switch .strength-compare{font-size:14px;min-height:40px}
.mvc .mvc-pack,.mvc .mvc-pair>section,.mvc .mvc-pair>.stbox{background:#fff;border:1px solid #cad9f1;border-radius:14px;padding:18px;color:#142e55;margin:0;min-width:0}
.mvc .mvc-pack{border-top:3px solid #2f63e8;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px}
.mvc h2{font-size:17px;margin:0 0 8px;color:inherit}
.mvc-pack h2{display:inline-block;margin:0 14px 0 0}
.mvc-pack p{font-size:18px;font-weight:700;margin:5px 0 0}
.mvc .mvc-pack dsn-package-jans:not(:empty){margin:0;padding:0;border:none;min-width:0}
.mvc .package-jan-controls{gap:8px;font-size:16px}
.mvc .package-jan-controls button{background:#2155cb;color:white;padding:5px 14px;font-weight:700}
.mvc .package-jan-line{display:flex;flex-wrap:wrap;gap:0 12px}
.mvc .mvc-pack dsn-box-notice summary{color:#184ebd}
.mvc .mvc-pack dsn-package-jans:not(:empty){max-width:100%;border-bottom:0}
.mvc-logo{display:inline-grid;place-items:center;width:31px;height:31px;border-radius:9px;background:linear-gradient(150deg,#5396fa,#285fd9);color:white}
@media(min-width:960px){.mvc .mvc-pack dsn-package-jans:not(:empty){width:44%;border:0;border-left:1px solid #cad9f1;padding:0 0 0 22px;margin:0}}
.mvc .package-jan-line>span:first-child{font-size:14px}
.mvc .mvc-pair{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:12px 0;--winter-sub:#455b7b}
.mvc .mvc-pair h2{border-left:4px solid #4f80f4;padding-left:9px}
.mvc .mvc-pair p{margin:6px 0;font-size:15px}
.mvc .mvc-pair a{font-size:14px;font-weight:650;text-decoration:underline;text-underline-offset:3px}
.mvc .mvc-pair .facts{grid-template-columns:1fr;margin:8px 0;gap:6px}
.mvc .mvc-pair :is(dt,small,.statusline span){color:#455b7b}
@media(max-width:740px){
.mvc .mvc-pair{grid-template-columns:1fr}
.mvc .mvc-hero{padding:12px 9px;background-size:100% 100%,auto 100%;background-image:linear-gradient(90deg,#f4f9ff 32%,#edf6ffef 65%,transparent 86%),url(../winter/crystal-corridor-wide.webp)}
.mvc .mvc-hero p{font-size:12px}
.mvc .mvc-pack,.mvc .mvc-pair>section,.mvc .mvc-pair>.stbox{padding:13px}
.mvc .strength-switch>:is(div,a:not(.strength-compare)){padding:7px 6px}
.mvc .strength-switch strong{font-size:13px;padding:3px 5px}
.mvc .mvc-pack dsn-package-jans:not(:empty){width:100%;border-top:1px solid #dbe6f7;padding-top:8px}
.mvc .package-jan-controls{flex:1;justify-content:space-between}
.mvc .package-jan-controls button{font-size:14px;padding:5px 9px}
.mvc .mvc-pack p{font-size:16px}
.mvc .mvc-pack small{font-size:12px}
}
@media(prefers-color-scheme:dark){
body:has(.mvc):has(.summary){background:var(--ground)}
.mvc .strength-switch>p,.mvc .strength-switch>small,.mvc .strength-switch>p span,.mvc .strength-switch .strength-compare{color:var(--ink)}
}
.mvc .mvc-pair .facts dd,.mvc .mvc-pair summary{color:#142e55}
html.season-winter[data-winter-appearance="dark"] .wrap:has(.mvc) header.site.site-with-top a:first-child{color:#dceaff}
html.season-winter[data-winter-appearance="dark"] .mvc .strength-switch>:is(small,.strength-compare){color:var(--winter-ink)}
</style>"""


def bonzol_strength_selector(row, candidates, generated_keys):
    current = row.get("YJコード")
    if current not in BONZOL_KEYS or not BONZOL_KEYS.issubset(generated_keys):
        return ""
    found = set()
    for candidate in [row, *candidates]:
        code = candidate.get("YJコード")
        if code not in BONZOL_KEYS:
            continue
        if (normalized_text(candidate.get("商品名")) != "ボンゾール錠" + BONZOL_STRENGTHS[code]
                or normalized_text(candidate.get("販売メーカー")) != "田辺ファーマ"
                or normalized_text(candidate.get("一般名")) != "ダナゾール"):
            return ""
        found.add(code)
    if found != BONZOL_KEYS:
        return ""
    choices = [
        f'<strong aria-current="page">{strength}<small>（表示中）</small></strong>' if code == current
        else f'<a href="{code}.html" data-dsn-event="related-item-open">{strength}</a>'
        for code, strength in BONZOL_STRENGTHS.items()
    ]
    return '<nav class="bonzol-strengths" aria-label="ボンゾールの規格"><span>規格</span>' + ''.join(choices) + '</nav>'


def product_variants_html(row, candidates, generated_keys):
    if item_key(row) not in REVOTOMIN_VARIANTS:
        return ""
    variants = [x for x in candidates if item_key(x) in REVOTOMIN_VARIANTS
                and normalized_text(x.get("一般名")) == normalized_text(row.get("一般名"))
                and maker_tokens(x.get("製造メーカー")) == maker_tokens(row.get("製造メーカー"))]
    if len(variants) < 2:
        return ""
    links = []
    for variant in sorted(variants, key=item_key):
        key = item_key(variant)
        href = f"{key}.html" if key in generated_keys else SITE_ROOT + "#item=" + quote(key, safe="")
        label = STATUSES[map_status(variant.get("供給状況") or "")]["label"]
        links.append(f'<li><a href="{esc(href)}">{esc(variant["商品名"])}</a>：厚労省 {label}</li>')
    return ('<section aria-labelledby="productVariantsTitle"><h2 id="productVariantsTitle">レボトミンの規格別供給状況</h2>'
            '<p>規格・剤形ごとに公表区分を確認してください。販売予定や対象包装は各品目のメーカー原文で確認が必要です。代替や規格間の互換性を示す一覧ではありません。</p>'
            '<ul>' + "".join(links) + '</ul></section>')


def is_delist(row: dict) -> bool:
    """薬価削除予定の区分または経過措置期限が収録されているか。

    LP(index.html)およびiOSアプリ版と同じ判定にすること。片方だけ変えると、
    LPが「薬価削除予定」として品目ページへリンクしているのにページが生成されず
    404になる、といった食い違いが起きる。
      - 出荷量状況の区分に「薬価削除予定」が含まれる
      - 経過措置期限が設定済み(＝薬価基準からの削除が決定済み)
    """
    return ("薬価削除予定" in (row.get("代替候補") or "")
            or bool((row.get("経過措置期限") or "").strip()))


# --- 関連品目（同成分の他社品）の絞り込み。LP(index.html)と同じ判定にすること ---
# 一般名の一致だけで並べると、注射剤に対して軟膏・貼付剤など投与経路の違う品目まで
# 「他社品」として並んでしまう（例: ケナコルト-A注に対するレダコート軟膏）。
# 同成分・同剤形の関連品目を確認する人が直接たどり着くページなので、LPと同じ精度で絞り込む。
SEV = {"ok": 0, "limited": 1, "stopped": 2, "ended": 3}

# 温感タイプはYJコードでは非温感と区別できず（先頭9桁まで同一）、商品名にも
# 「温感」の表記がない品目があるため、既知のYJコードと商品名の両方で判定する
WARM_PATCH_YJ = {
    "2649735S2237", "2649735S3233",  # ロキソプロフェンナトリウムテープ50/100mg「タイホウ」（温感）
    "2649735S2261", "2649735S3268",  # ロキソプロフェンNaテープ50/100mg「三友」（温感）
}


def is_warm_patch(row: dict) -> bool:
    name = (row.get("商品名") or "") + (row.get("規格") or "")
    yj = re.sub(r"[^0-9A-Za-z]", "", row.get("YJコード", "") or "")
    return (yj in WARM_PATCH_YJ
            or bool(re.search(r"温感|温シップ|温湿布", name))
            or bool(re.search(r"ロキソプロフェン.*テープ.*(三友|タイホウ)", row.get("商品名") or "")))


def patch_kind(row: dict) -> str:
    """貼付剤はYJの剤形コードが全て「S」でテープ/パップを区別できないため商品名で判定。
    判定できない商品名は "" を返し、除外の対象にしない。"""
    name = row.get("商品名") or ""
    if re.search(r"テープ|プラスター", name):
        return "tape"
    if re.search(r"パップ|シップ", name):
        return "pap"
    return ""


def eff_sev(row: dict) -> int:
    """厚労省公表区分の並び順用。薬価削除予定は通常出荷より後ろに置く。"""
    base = SEV[map_status(row.get("供給状況") or "")]
    return max(SEV["ended"], base) if is_delist(row) else base


def lactulose_form(row):
    # ラクツロースではゼリーとシロップが同じYJ先頭8文字になる。
    if (normalized_text(row.get("一般名")) != "ラクツロース"
            or not re.fullmatch(r"3999001Q[0-9]{4}", (row.get("YJコード") or "").strip())):
        return ""
    name = normalized_text(row.get("商品名")).split("「")[0]
    forms = [form for form in ("経口ゼリー", "シロップ") if form in name]
    return forms[0] if len(forms) == 1 else ""


def pick_siblings(row: dict, candidates: list, *, other_forms=False) -> list:
    """同成分・同剤形を優先。別剤形の欄には両者の剤形を確認できたものだけを返す。"""
    yj8 = re.sub(r"[^0-9A-Za-z]", "", row.get("YJコード", "") or "")[:8]
    warm = is_warm_patch(row)
    kind = patch_kind(row)
    form = lactulose_form(row) if yj8 == "3999001Q" else ""
    if not form and (other_forms or yj8 == "3999001Q"):
        return []
    out = []
    for x in candidates:
        if x is row or (x.get("商品名") or "") == (row.get("商品名") or ""):
            continue
        x_yj8 = re.sub(r"[^0-9A-Za-z]", "", x.get("YJコード", "") or "")[:8]
        if yj8 and x_yj8 != yj8:
            continue                       # 薬効細分類・成分・剤形まで一致するものだけ
        if form:
            candidate_form = lactulose_form(x)
            if not candidate_form or (form != candidate_form) != other_forms or item_key(row) == item_key(x):
                continue
        if is_warm_patch(x) != warm:
            continue                       # 温感品には温感のみ（逆も同様）
        x_kind = patch_kind(x)
        if kind and x_kind and x_kind != kind:
            continue                       # テープとパップを混ぜない
        out.append(x)
    target_spec = normalized_text(row.get("規格"))
    out.sort(key=lambda x: (
        0 if target_spec and normalized_text(x.get("規格")) == target_spec else 1,
        eff_sev(x), x.get("商品名") or ""))
    return out


def map_status(s: str) -> str:
    if "停止" in s:
        return "stopped"
    if "限定" in s:
        return "limited"
    if "中止" in s:
        return "ended"
    return "ok"


def strict_status(value) -> str:
    """変更履歴用の厳格な区分判定。未知値を通常出荷として扱わない。"""
    text = str(value or "").strip()
    if "供給停止" in text:
        return "stopped"
    if "限定出荷" in text:
        return "limited"
    if "販売中止" in text:
        return "ended"
    if "通常出荷" in text:
        return "ok"
    return ""


def esc(s: str) -> str:
    return html.escape(str(s or ""), quote=True)


def item_key(row: dict) -> str:
    """URLに使う安定キー。YJコード優先、無ければ商品名+規格のハッシュ。"""
    yj = re.sub(r"[^0-9A-Za-z]", "", row.get("YJコード", "") or "")
    if yj:
        return yj
    seed = (row.get("商品名", "") + "|" + row.get("規格", "")).encode("utf-8")
    return "x" + hashlib.sha1(seed).hexdigest()[:12]


def smart_app_banner_content(row: dict) -> str:
    """品目ページから、正式YJコードに限って同じ品目のアプリ検索へ渡す。"""
    content = f"app-id={APP_ID}"
    yj = (row.get("YJコード") or "").strip()
    # X+5桁の内部IDはiOSのYJコード検索対象ではない。結果0件へ遷移させず、
    # 従来どおりアプリの通常入口を開く。
    if not FORMAL_YJ_RE.fullmatch(yj):
        return content
    app_url = "drugsupplynavi://search?q=" + quote(yj, safe="")
    return f"{content}, app-argument={app_url}"


def load_csv(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(text.splitlines()))
    return [r for r in rows if (r.get("商品名") or "").strip()]


def load_required_json(path: Path, label: str) -> dict:
    """安全表示に必要なJSONを読み、欠落・破損時は公開生成を止める。"""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{label}を読み込めません: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label}のルートがオブジェクトではありません: {path}")
    return value


def load_status_changes(path: Path) -> list:
    """状態別ハブに使う直近の区分変更を、公開に耐える形だけで読み込む。"""
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"供給区分変更履歴を読み込めません: {path}") from exc
    if not isinstance(value, list):
        raise ValueError("供給区分変更履歴のルートが配列ではありません")
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"供給区分変更履歴の{index + 1}件目がオブジェクトではありません")
        if not all(str(item.get(field) or "").strip()
                   for field in ("date", "yj", "name", "from", "to")):
            raise ValueError(f"供給区分変更履歴の{index + 1}件目に必須項目がありません")
        publication_date = iso_publication_date(item.get("date"))
        try:
            date.fromisoformat(publication_date)
        except ValueError:
            raise ValueError(f"供給区分変更履歴の{index + 1}件目の日付が不正です")
        identifier = str(item.get("yj") or "").strip()
        if not (FORMAL_YJ_RE.fullmatch(identifier)
                or INTERNAL_ITEM_ID_RE.fullmatch(identifier)):
            raise ValueError(f"供給区分変更履歴の{index + 1}件目の品目IDが不正です")
        if not strict_status(item.get("from")) or not strict_status(item.get("to")):
            raise ValueError(f"供給区分変更履歴の{index + 1}件目の供給区分が不正です")
    return value


def validated_product_map(document: dict, label: str) -> dict:
    products = document.get("products")
    if document.get("schema_version") != 1 or not isinstance(products, dict):
        raise ValueError(f"{label}のschema_versionまたはproductsが不正です")
    return products


def version_date(version: dict) -> str:
    """version.jsonからデータセット全体の基準日をYYYY-MM-DDで返す。"""
    if not isinstance(version, dict):
        return ""
    note = version.get("note")
    identifier = version.get("version")
    note = note if isinstance(note, str) else ""
    identifier = (identifier if isinstance(identifier, (str, int, float))
                  and not isinstance(identifier, bool) else "")
    text = f"{note} {identifier}"
    match = (re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
             or re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", text)
             or re.search(r"\b(\d{4})(\d{2})(\d{2})\d*\b", text))
    if not match:
        return ""
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3))).isoformat()
    except ValueError:
        return ""


def mhlw_excel_date(version, dataset_date: str) -> str:
    """同じversionの取込日と整合する原Excel基準日だけを表示する。"""
    if not isinstance(version, dict) or version_date(version) != dataset_date:
        return ""
    value = version.get("mhlw_excel_date")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return ""
    try:
        source_day = date.fromisoformat(value)
        imported_day = date.fromisoformat(dataset_date)
    except ValueError:
        return ""
    return value if source_day <= imported_day else ""


def item_workbook_url(excel_date, mhlw_source):
    if not excel_date or not isinstance(mhlw_source, dict) or mhlw_source.get("excel_date") != excel_date:
        return ""
    try:
        return workbook_url(mhlw_source.get("url"))
    except ValueError:
        return ""


def official_package_note(row, key, excel_date, mhlw_source):
    notes = mhlw_source.get("package_supply_notes") if isinstance(mhlw_source, dict) else None
    if (not isinstance(notes, dict) or key not in notes or (row.get("供給状況") or "").strip() != "①通常出荷"
            or not item_workbook_url(excel_date, mhlw_source)):
        return ""
    return ptp_stop_note(notes[key])


def official_package_brief(row, key, note, excel_date, url):
    # 電子添文に掲載された両包装に対応するときだけ、もう一方の通常出荷も表示する。
    if (key == DUPHASTON_KEY and normalized_text(row.get("商品名")) == "デュファストン錠5mg"
            and normalized_text(note).rstrip("。") == "100錠(ptp)包装のみ出荷停止"):
        hint = "PTP100錠は出荷停止・140錠は通常出荷"
        details = ('<dl class="package-status-list">'
                   '<div><dt>PTP100錠（10錠×10）</dt><dd>出荷停止</dd></div>'
                   '<div><dt>PTP140錠（14錠×10）</dt><dd>通常出荷</dd></div></dl>'
                   '<p>厚労省の品目区分と「100錠（PTP）包装のみ出荷停止」の注記を、電子添文の2包装と照合しています。</p>')
        pmda = ('　<a href="https://www.pmda.go.jp/PmdaSearch/iyakuDetail/ResultDataSetPDF/671450_2478003F1031_4_03#page=2" '
                'data-dsn-event="official-source-open">電子添文「22. 包装」（PMDA）</a>')
    else:
        hint = note
        details = f'<p>{esc(note)}</p>'
        pmda = ""
    section = (f'<section class="stbox official-packages" aria-labelledby="officialPackagesTitle">'
               f'<h2 id="officialPackagesTitle">包装別の出荷状況</h2>{details}'
               f'<p><small>厚労省原表 <time>{esc(excel_date)}</time> 時点　'
               f'<a href="{esc(url)}" data-dsn-event="official-source-open">厚労省原表（Excel）</a>'
               f'{pmda}</small></p></section>')
    return hint, section


def official_item_outlook(row, key, release, excel_date, mhlw_source):
    if (strict_status(row.get("供給状況")) not in {"limited", "stopped"}
            or not release_outlook_is_expected(release)):
        return None
    url = item_workbook_url(excel_date, mhlw_source)
    if not url:
        return None
    outlooks = mhlw_source.get("release_outlooks")
    period = outlooks.get(key) if isinstance(outlooks, dict) else None
    if not isinstance(period, str) or not period.strip():
        return None
    return period.strip(), url


def dataset_dates_html(dataset_date: str, version_metadata=None) -> str:
    """取込日・原典日・品目日を分け、JavaScriptなしでも生成時点を示す。"""
    source_date = mhlw_excel_date(version_metadata, dataset_date)
    return ('<p class="dataset-context">厚労省原Excelの基準日：'
            f'<span class="mhlw-excel-date" aria-live="polite">{esc(source_date or "確認できません")}</span><br>'
            'サイト全体の公開データ基準日（サイト取込日）：'
            f'<span class="dataset-date" aria-live="polite">{esc(dataset_date or "確認できません")}</span><br>'
            '<span class="dataset-date-context">HTML生成時の確認情報です。</span>'
            '品目行の更新日やメーカー補足の確認日とは別の情報です。</p>')


def normalized_text(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(value or ""))).casefold()


def teramuro_strength(name: str) -> str:
    match = re.fullmatch(r"テラムロ配合錠(ap|bp)(?:「[^「」]+」)?", normalized_text(name))
    return match[1].upper() if match else ""


SUPPLEMENTAL_MAKER_ALIASES = {
    # 日本ジェネリックの公式案内には、製造販売元の長生堂製薬品も掲載される。
    "日本ジェネリック": {"長生堂製薬"},
}
COLLECTION_SOURCE_LABELS = {
    "parse_sawai": "沢井製薬", "parse_nichiiko": "日医工",
    "parse_nichiiko_excel": "日医工（供給状況一覧）", "parse_nihon_generic": "日本ジェネリック",
    "parse_kyorin": "キョーリンリメディオ", "parse_dsep": "第一三共エスファ",
    "parse_kemifa": "日本ケミファ", "parse_towa": "東和薬品", "parse_takata": "高田製薬",
    "parse_hisamitsu": "久光製薬", "parse_nipro": "ニプロ", "parse_pfizer": "ファイザー",
    "parse_sandoz": "サンド", "parse_sanwa": "三和化学研究所", "parse_npi": "日本薬品工業",
    "parse_daiichisankyo": "第一三共",
}


def maker_tokens(value: str) -> set:
    normalized = unicodedata.normalize("NFKC", str(value or "")).strip()
    return {token for token in re.split(r"[・／/,、;；\s]+", normalized) if token}


def supplemental_maker(item: dict) -> str:
    manufacturer = item.get("manufacturer")
    return str(item.get("maker") or (manufacturer.get("maker") if isinstance(manufacturer, dict) else "") or "")


def row_maker_matches(row: dict, maker: str) -> bool:
    source_makers = maker_tokens(maker)
    for source_maker in list(source_makers):
        source_makers.update(SUPPLEMENTAL_MAKER_ALIASES.get(source_maker, set()))
    row_makers = maker_tokens(row.get("販売メーカー")) | maker_tokens(row.get("製造メーカー"))
    return bool(source_makers and row_makers and source_makers.intersection(row_makers))


PACKAGE_PLAN_LABELS = {
    "stock_depletion": "在庫消尽予定", "shipment_resumption": "出荷再開予定",
    "normal_shipment": "通常出荷への移行予定", "discontinuation": "販売中止予定",
}


def valid_package_supply(value) -> bool:
    """包装に明示された案内のみ受理し、品目区分や経過した予定から補完しない。"""
    if (not isinstance(value, dict) or not isinstance(value.get("status"), str)
            or value["status"] not in {"normal", "limited", "stopped", "unconfirmed"}):
        return False
    if value["status"] == "unconfirmed":
        if "status_text" in value:
            return False
    elif not isinstance(value.get("status_text"), str) or not value["status_text"].strip():
        return False
    if "note" in value and (not isinstance(value["note"], str) or not value["note"].strip()):
        return False
    plans = value.get("plans")
    return (isinstance(plans, list)
            and all(isinstance(plan, dict) and isinstance(plan.get("event"), str)
                    and plan["event"] in PACKAGE_PLAN_LABELS
                    and isinstance(plan.get("timing"), str) and bool(plan["timing"].strip())
                    for plan in plans))


def package_supply_html(target: dict, *, plan_labels=PACKAGE_PLAN_LABELS) -> str:
    packages = target.get("packages", [])
    if not any(isinstance(p, dict) and valid_package_supply(p.get("supply")) for p in packages):
        return ""
    rows = []
    for package in packages:
        supply = package.get("supply") if isinstance(package, dict) else None
        if not valid_package_supply(supply):
            supply = {"status": "unconfirmed", "plans": []}
        name = package.get("package", "") if isinstance(package, dict) else package
        status = supply.get("status_text")
        status_html = '<p><strong>案内時点の出荷対応：</strong>' + esc(status or "未確認") + '</p>'
        plans = [f'<li>{esc(plan_labels[p["event"]])}：{esc(p["timing"])}</li>' for p in supply["plans"]]
        note = f'<p><strong>案内の補足：</strong>{esc(supply["note"])}</p>' if supply.get("note") else ""
        plan_html = ('<ul>' + "".join(plans) + '</ul>' if plans
                     else '' if note else '<p>この包装の予定情報は未確認です。</p>')
        details_html = plan_html + note
        row_body = details_html + status_html if not status and (plans or note) else status_html + details_html
        rows.append('<div class="package-supply-row"><dt>' + esc(name) + '</dt>'
                    + '<dd>' + row_body + '</dd></div>')
    return ('<div class="package-supply"><h4>包装別のメーカー情報</h4>'
            '<p>この案内に記載された包装の情報です。厚労省区分・卸の在庫や受注可否とは別です。'
            '予定時期を過ぎても、停止・再開の実施を確認した意味ではありません。</p>'
            '<dl class="package-supply-list">' + "".join(rows) + '</dl>'
            '<p>掲載のない包装の出荷対応は未確認です。上記の文書年月日・原文確認日と、原典をご確認ください。</p></div>')


def load_manufacturer_notices(path: Path) -> list:
    """手動で原典確認した案内は任意。存在する不正ファイルは公開生成を止める。"""
    if not path.exists():
        return []
    document = load_required_json(path, "確認済みメーカー案内")
    notices = document.get("notices")
    if document.get("schema_version") != 1 or not isinstance(notices, list):
        raise ValueError("確認済みメーカー案内のschema_versionまたはnoticesが不正です")
    identities = set()
    for notice in notices:
        if not isinstance(notice, dict):
            raise ValueError("確認済みメーカー案内にオブジェクトでない案内があります")
        if not all(isinstance(notice.get(field), str) and notice[field].strip()
                   for field in ("id", "maker", "title", "url", "announced_at", "verified_at", "sha256")):
            raise ValueError("確認済みメーカー案内に必須項目がありません")
        if notice["id"] in identities:
            raise ValueError("確認済みメーカー案内のidが重複しています")
        identities.add(notice["id"])
        for field in ("reason", "summary", "recall_class", "recall_scope", "recall_started_at", "effective_at"):
            if notice.get(field) is not None and not isinstance(notice[field], str):
                raise ValueError("確認済みメーカー案内の説明欄が不正です")
        if (not notice["url"].startswith("https://")
                or not re.fullmatch(r"[0-9a-f]{64}", notice["sha256"])):
            raise ValueError("確認済みメーカー案内の原典URLまたはSHA256が不正です")
        if "companion_document" in notice:
            companion = notice["companion_document"]
            if (not isinstance(companion, dict) or companion.get("audience") != "特約店向け"
                    or not isinstance(companion.get("url"), str)
                    or not isinstance(companion.get("sha256"), str)
                    or companion["sha256"] == notice["sha256"]
                    or not re.fullmatch(r"[0-9a-f]{64}", companion["sha256"])):
                raise ValueError("確認済みメーカー案内の特約店向け原典が不正です")
            secondary = urlsplit(companion["url"])
            if (secondary.scheme != "https" or not secondary.hostname
                    or secondary.netloc != urlsplit(notice["url"]).netloc
                    or secondary.username is not None or secondary.password is not None
                    or secondary.fragment or companion["url"] == notice["url"]):
                raise ValueError("特約店向けの原典URLが不正です")
        if "observed_source_sha256" in notice and not re.fullmatch(
                r"[0-9a-f]{64}", str(notice["observed_source_sha256"])):
            raise ValueError("再照合したメーカー原典のSHA256が不正です")
        for field in ("announced_at", "listed_at", "verified_at", "content_updated_at"):
            value = notice.get(field)
            if value is None and field not in {"announced_at", "verified_at"}:
                continue
            if field in {"verified_at", "content_updated_at"} and isinstance(value, str) and "T" in value:
                try:
                    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
                    if parsed.tzinfo is None:
                        raise ValueError("タイムゾーン不明")
                except ValueError as exc:
                    raise ValueError("確認済みメーカー案内の原文確認日時が不正です") from exc
                continue
            if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", value):
                raise ValueError("確認済みメーカー案内の日付が不正です")
            try:
                date.fromisoformat(value + "-01" if len(value) == 7 else value)
            except ValueError as exc:
                raise ValueError("確認済みメーカー案内の日付が不正です") from exc
        if len(notice["verified_at"]) == 7:
            raise ValueError("確認済みメーカー案内の原文確認日は年月日が必要です")
        targets = notice.get("targets")
        if not isinstance(targets, list):
            raise ValueError("確認済みメーカー案内のtargetsが不正です")
        for target in targets:
            if (not isinstance(target, dict)
                    or not isinstance(target.get("product_name"), str)
                    or not target["product_name"].strip()
                    or not FORMAL_YJ_RE.fullmatch(str(target.get("yj_code") or ""))
                    or target.get("scope") not in {"product", "package", "seller_route", "seller_route_and_package"}):
                raise ValueError("確認済みメーカー案内の対象品目が不正です")
            packages = target.get("packages", [])
            if (not isinstance(packages, list)
                    or any(not isinstance(package, (str, dict))
                           or (isinstance(package, str) and not package.strip())
                           or (isinstance(package, dict) and
                               (not isinstance(package.get("package"), str) or not package["package"].strip()))
                           for package in packages)):
                raise ValueError("確認済みメーカー案内の対象包装が不正です")
            if target["scope"] in {"package", "seller_route_and_package"} and not packages:
                raise ValueError("包装限定のメーカー案内に対象包装がありません")
            if any(isinstance(package, dict) and "supply" in package
                   and not valid_package_supply(package["supply"]) for package in packages):
                raise ValueError("メーカー案内の包装別出荷情報が不正です")
            if target["scope"] in {"seller_route", "seller_route_and_package"} and not target.get("seller"):
                raise ValueError("販売経路限定のメーカー案内に販売元がありません")
            if "display_title" in target and (not isinstance(target["display_title"], str)
                                              or not target["display_title"].strip()):
                raise ValueError("確認済みメーカー案内の品目別見出しが不正です")
            for field in ("maker", "seller", "summary", "planned_timing"):
                if target.get(field) is not None and not isinstance(target[field], str):
                    raise ValueError("確認済みメーカー案内の対象範囲説明が不正です")
        for field in ("cautions", "alternatives"):
            if not isinstance(notice.get(field, []), list):
                raise ValueError("確認済みメーカー案内の候補・注意欄が不正です")
        if any(not isinstance(value, str) for value in notice.get("cautions", [])):
            raise ValueError("確認済みメーカー案内の注意欄が不正です")
        for group in notice.get("alternatives", []):
            if not isinstance(group, dict) or not isinstance(group.get("products"), list):
                raise ValueError("確認済みメーカー案内の候補品群が不正です")
            if "source_url" in group and (group["source_url"] != notice["url"]
                    or not group["products"] or not group.get("target_yj_codes")):
                raise ValueError("候補品の対象または原典URLが確認済みメーカー案内と一致しません")
            for product in group["products"]:
                if (not isinstance(product, dict) or not isinstance(product.get("name"), str)
                        or not product["name"].strip()
                        or (product.get("yj_code") and not FORMAL_YJ_RE.fullmatch(str(product["yj_code"])))):
                    raise ValueError("確認済みメーカー案内の候補品が不正です")
                for field in ("scope", "manufacturer_candidate_scope", "source_class", "product_kind"):
                    if product.get(field) is not None and not isinstance(product[field], str):
                        raise ValueError("確認済みメーカー案内の候補品範囲が不正です")
            for field in ("indication", "type", "no_alternative_statement"):
                if group.get(field) is not None and not isinstance(group[field], str):
                    raise ValueError("確認済みメーカー案内の候補条件が不正です")
            if (not isinstance(group.get("cautions", []), list)
                    or any(not isinstance(value, str) for value in group.get("cautions", []))
                    or not isinstance(group.get("target_yj_codes", []), list)
                    or any(not FORMAL_YJ_RE.fullmatch(str(value)) for value in group.get("target_yj_codes", []))):
                raise ValueError("確認済みメーカー案内の候補品条件が不正です")
        for field in ("maker_supply_status", "expected_resumption", "independent_pmda_source"):
            if notice.get(field) is not None and not isinstance(notice[field], dict):
                raise ValueError("確認済みメーカー案内の供給・原典欄が不正です")
        if any(key in (notice.get("maker_supply_status") or {}) and
               (not isinstance(notice["maker_supply_status"][key], str) or not notice["maker_supply_status"][key].strip())
               for key in ("handling", "volume")):
            raise ValueError("確認済みメーカー案内の出荷区分が不正です")
        if (not isinstance(notice.get("lots", []), list)
                or any(not isinstance(lot, dict)
                       or not all(isinstance(lot.get(field), str) and lot[field].strip()
                                  for field in ("strength", "package", "lot"))
                       for lot in notice.get("lots", []))):
            raise ValueError("確認済みメーカー案内の回収対象ロットが不正です")
    return notices


def manufacturer_notice_index(notices: list) -> dict:
    index = {}
    for notice in notices:
        for target in notice.get("targets", []):
            key = target["yj_code"]
            if notice not in index.setdefault(key, []):
                index[key].append(notice)
    return index


def load_manufacturer_bulletins(path: Path):
    """任意の原典更新検知。欠落は未確認、存在する形式不正は生成を止める。"""
    if not path.exists():
        return None
    document = load_required_json(path, "メーカー原典更新検知")
    items = document.get("items")
    if document.get("schema_version") != 1 or not isinstance(items, list):
        raise ValueError("メーカー原典更新検知のschema_versionまたはitemsが不正です")
    for item in items:
        if (not isinstance(item, dict) or not isinstance(item.get("url"), str)
                or not item["url"].startswith("https://")
                or (item.get("sha256") is not None and not re.fullmatch(r"[0-9a-f]{64}", str(item["sha256"])))):
            raise ValueError("メーカー原典更新検知のURLまたはSHA256が不正です")
    return document


def manufacturer_notice_changed(notice: dict, bulletins=None) -> bool:
    observed = notice.get("observed_source_sha256")
    if observed and observed != notice.get("sha256"):
        return True
    companion = notice.get("companion_document")
    if companion and bulletins and any(
            check.get("url") == companion["url"] and check.get("status") == "ok"
            and check.get("sha256") != companion["sha256"]
            for check in bulletins.get("document_checks", [])):
        return True
    return bool(bulletins and any(item.get("url") == notice.get("url")
                                and item.get("sha256") and item["sha256"] != notice.get("sha256")
                                for item in bulletins.get("items", [])))


def manufacturer_notice_needs_review(notice: dict, bulletins=None) -> bool:
    if bulletins and notice.get("companion_document"):
        expected = {doc["url"]: doc["sha256"] for doc in (notice, notice["companion_document"])}
        if any(c.get("url") in expected and (c.get("status") != "ok" or c.get("sha256") != expected[c["url"]])
               for c in bulletins.get("document_checks", [])):
            return True
    return bool(bulletins and any(item.get("url") == notice.get("url")
                                and item.get("review_status") == "needs_review"
                                and item.get("review_reason") == "原典hashの今回確認が未完了。前回内容は保持"
                                for item in bulletins.get("items", [])))


def reviewed_xofluza(notice, bulletins):
    """同じURLでも原典差し替え・再確認待ちの際は専用の要約を表示しない。"""
    return (xofluza_item.is_reviewed_notice(notice)
            and not manufacturer_notice_changed(notice, bulletins)
            and not manufacturer_notice_needs_review(notice, bulletins)
            and not any(check.get("url") == notice["url"] and
                        (check.get("status") != "ok" or check.get("sha256") != notice["sha256"])
                        for check in (bulletins or {}).get("document_checks", [])))


def reviewed_xofluza_set(notices, bulletins):
    """出荷案内だけ、または出荷案内と在庫補足が各1件。未確認の新着や重複は覆わない。"""
    urls = {n.get("url") for n in notices}
    return (len(urls) == len(notices) and xofluza_item.NOTICE in urls
            and all(reviewed_xofluza(n, bulletins) for n in notices))


def manufacturer_auto_check_text(notice: dict, bulletins=None) -> str:
    """手動の原文確認日と、監視によるPDF照合日を混同しない。"""
    if notice.get("collection_mode") == "manual":
        return "原典の自動再確認：対象外"
    if bulletins is None:
        return ""
    for item in bulletins.get("items", []):
        if (item.get("url") != notice.get("url") or item.get("review_status") != "confirmed"
                or item.get("hash_status") != "ok" or item.get("sha256") != notice.get("sha256")):
            continue
        value = str(item.get("document_checked_at") or "")[:10]
        try:
            day = datetime.fromisoformat(value).date()
        except ValueError:
            continue
        if day <= datetime.now(timezone(timedelta(hours=9))).date():
            return f"原典の自動再確認日：{day.isoformat()}"
    return "原典の自動再確認：未確認"


def lifecycle_for_display(lifecycle, notices=(), bulletins=None):
    """元の履歴を保ち、既知の原典変更だけを表示用の再確認待ち状態にする。"""
    if not lifecycle:
        return lifecycle
    sources = {lifecycle.get("source_url"), lifecycle.get("supply_end_source_url")}
    if any(notice.get("url") in sources and manufacturer_notice_changed(notice, bulletins)
           for notice in notices):
        return dict(lifecycle, source_changed=True)
    return lifecycle


def matching_manufacturer_notices(row: dict, notices=(), bulletins=None) -> list:
    """正式YJ・商品名・確認済み対象メーカーが全て一致した案内だけを返す。"""
    matched = []
    yj = str(row.get("YJコード") or "").strip()
    for notice in notices:
        for target in notice.get("targets", []):
            if (target.get("yj_code") == yj
                    and normalized_text(target.get("product_name")) == normalized_text(row.get("商品名"))
                    and row_maker_matches(row, target.get("maker") or notice.get("maker"))):
                matched.append({"notice": notice, "target": target,
                                "source_changed": manufacturer_notice_changed(notice, bulletins)})
    return matched


def manufacturer_notice_label(row: dict, notices=(), bulletins=None) -> str:
    matches = matching_manufacturer_notices(row, notices, bulletins)
    if not matches:
        return ""
    return ("メーカー原典更新・再確認待ち" if all(match["source_changed"] for match in matches)
            else "確認済みメーカー案内")


def notice_package_names(target: dict) -> list:
    packages = (p["package"] if isinstance(p, dict) else p for p in target["packages"])
    return list(dict.fromkeys(name.strip() for name in packages if name.strip()))


SAWAI_ROSUVA_OD5 = "2189017F4145"
SAWAI_PARTIAL_END_ID = "sawai-rosuva-limited-package-discontinuation-202305"
SAWAI_PARTIAL_END_URL = "https://med.sawai.co.jp/file/pr28_4616_1.pdf"
SAWAI_PARTIAL_END_LABEL = "PTP140錠のみ販売中止（2023年5月案内）"
SAWAI_PARTIAL_END_SCOPE = "販売中止はPTP140錠のみ（在庫消尽済み）。PTP100錠・PTP500錠・バラ200錠は当時販売継続"


def is_sawai_partial_end(match):
    """同じ原文の旧レコードと、販売継続包装を参考欄に分離した確認済みレコード。"""
    notice, target = match.get("notice", {}), match.get("target", {})
    if (match.get("source_changed") is not False or manufacturer_notice_changed(notice)
            or notice.get("id") != SAWAI_PARTIAL_END_ID or notice.get("url") != SAWAI_PARTIAL_END_URL
            or notice.get("sha256") != "c06fb7925d902beddabfe570b8fc14f1ce0e19281627df1873cec440dee0f470"
            or target.get("yj_code") != SAWAI_ROSUVA_OD5 or notice.get("targets") != [target]):
        return False
    # 継続包装の内訳は alternatives にある。原文と照合した読取内容も固定する。
    facts = {k: v for k, v in notice.items() if k not in ("verified_at", "content_updated_at", "observed_source_sha256")}
    digest = hashlib.sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    return digest in {
        "0f9688292f89325a4c067fb7a049cf397773dc192f097de850a98496194f4fba",
        "7fd29b4a359ac8a262fb67a3bf9ed49e6152a8f5c053aa0a7c50120e8b3e12f1",
    }


TOWA_STRENGTH_LIST = "towa-candesartan-packages-20261217"
SAWAI_OD_RELEASE = "sawai-rosuvastatin-od-released-202612"
STRENGTH_PACKAGE_SOURCES = {TOWA_STRENGTH_LIST, SAWAI_OD_RELEASE, "sawai-rosuvastatin5-limited-202609"}


def confirmed_end_label(target, notice):
    """在庫消尽済みの包装だけを列挙し、文書の年月を終了日と扱わない。"""
    packages = target.get("packages")
    if (not notice.get("id", "").startswith(("sawai-rosuvastatin-", "towa-candesartan-"))
            or notice.get("event_type") != "discontinued" or target.get("scope") != "package"
            or not packages or not all(isinstance(p, dict) and (p.get("supply") or {}).get("sales_end_confirmed") is True
                                       for p in packages)):
        return ""
    names = "・".join(notice_package_names(target))
    only = "のみ" if target.get("reference_packages") else ""
    return f'{names}{only}販売中止（{notice_date_label(notice["announced_at"])}案内）'


def towa_od_end(notice):
    return (notice.get("event_type") == "discontinued"
            and notice.get("sha256") == "8ff67894c63c570b49884256c081fe6e8331cfef99c4ad3264173b8eaba2061f"
            and notice.get("announced_at") == "2026-10"
            and notice.get("maker") == "東和薬品")


def society_listing(notice):
    return urlsplit(notice.get("source_index_url") or "").hostname in {"www.js-adhd.org", "www.jrs.or.jp", "www.jsmo.or.jp"}


def is_mixed_sawai_notice(match):
    """照合に失敗しても、中止・継続の両包装を一括で中止扱いしない。"""
    notice = match["notice"]
    return (notice.get("id") == SAWAI_PARTIAL_END_ID or notice.get("url") == SAWAI_PARTIAL_END_URL
            or (match["target"].get("yj_code") == SAWAI_ROSUVA_OD5 and notice.get("event_type") == "discontinued"
                and len(match["target"].get("packages", [])) > 1))


def manufacturer_discontinuation_labels(row, notices=(), bulletins=None):
    labels = {}
    for match in matching_manufacturer_notices(row, notices, bulletins):
        notice, target = match["notice"], match["target"]
        if notice.get("event_type") != "discontinued":
            continue
        kind = re.search(r"(製造販売中止|製造中止|販売中止|販売終了|包装中止|取扱い?中止)(?:の)?(予定)?",
                         unicodedata.normalize("NFKC", notice["title"]))
        if not kind:
            continue
        if match["source_changed"] or manufacturer_notice_needs_review(notice, bulletins):
            labels["メーカー：中止案内（要原文確認）"] = None
            continue
        if is_mixed_sawai_notice(match):
            labels["メーカー：" + SAWAI_PARTIAL_END_LABEL
                   if is_sawai_partial_end(match) else "メーカー：中止案内（要原文確認）"] = None
            continue
        end_label = confirmed_end_label(target, notice)
        if end_label or towa_od_end(notice):
            labels["メーカー：" + (end_label or "在庫限りで販売中止（2026年10月案内）")] = None
            continue
        scope = notice_package_names(inquiry_item.action_target(notice, target))
        if target.get("scope", "").startswith("seller_route"):
            scope.insert(0, target.get("seller") or "販売経路限定")
        action = kind[1] + ("予定" if kind[2] else "の案内")
        suffix = f'（{"・".join(scope)}）' if scope else ""
        labels[f"メーカー：{action}{suffix}"] = None
    return list(labels)


TELMISARTAN_40 = "2149042F2137"
TELMISARTAN_80 = "2149042F3133"
TELMISARTAN_DOCS = {
    TELMISARTAN_40: ("chemiphar-telmisartan-40-supply-202612",),
    TELMISARTAN_80: ("chemiphar-telmisartan-80-list-202612", "chemiphar-telmisartan-80-limited-202611",
                     "chemiphar-sartans-release-20261201"),
}


def telmisartan_brief(row, notices, bulletins, today):
    """包装への注意、代替包装、品目全体の一覧をそれぞれの原文に結び付ける。"""
    key = item_key(row)
    expected = TELMISARTAN_DOCS.get(key)
    if not expected or not bulletins or bulletins.get("status") not in ("ok", "partial"):
        return ""
    matches = matching_manufacturer_notices(row, notices, bulletins)
    sources = {m["notice"]["id"]: m for m in matches}
    if len(matches) != len(expected) or set(sources) != set(expected):
        return ""
    for match in matches:
        n = match["notice"]
        if (n["maker"] != "日本ケミファ" or not n.get("listed_at")
                or not n["listed_at"] <= n["verified_at"] <= today or match["source_changed"]
                or manufacturer_notice_needs_review(n, bulletins)
                or any(c.get("url") == n["url"] and (c.get("status") != "ok" or c.get("sha256") != n["sha256"])
                       for c in bulletins.get("document_checks", []))):
            return ""

    def link(match, label, fragment=""):
        n = match["notice"]
        return (f'<a class="source-link" href="{esc(n["url"])}{fragment}" data-dsn-event="official-source-open">'
                f'{esc(notice_date_label(n["listed_at"]))}掲載　{label}</a>')

    latest = sources[expected[0]]
    target = latest["target"]
    if latest["notice"]["event_type"] != "supply" or latest["notice"]["listed_at"] != "2026-12-22":
        return ""
    if key == TELMISARTAN_40:
        boxes = target["packages"]
        if (target["scope"] != "package" or len(boxes) != 2
                or [(p["package"], p.get("unified_product_code")) for p in boxes]
                != [("PTP100錠", "171246108"), ("PTP140錠（代替包装）", "171246146")]
                or not all(valid_package_supply(p.get("supply")) and p["supply"]["status"] == "unconfirmed"
                           and p["supply"].get("note") for p in boxes)
                or boxes[0]["supply"].get("reference_only") or not boxes[1]["supply"].get("reference_only")):
            return ""
        body = "".join(f'<p><strong>{esc(p["package"])}</strong>　{esc(p["supply"]["note"])}</p>' for p in boxes)
        body += link(latest, "日本ケミファの原文（100錠の供給について）")
    else:
        previous = sources[expected[1]]
        packs = previous["target"]["packages"]
        release = sources[expected[2]]
        lifted = release["target"]["packages"]
        if (target["scope"] != "product" or target["packages"] or not target.get("summary")
                or release["notice"]["event_type"] != "resumed" or release["target"]["scope"] != "package"
                or release["notice"].get("effective_at") != "2026-12-01" or release["notice"]["listed_at"] != "2026-12-01"
                or len(lifted) != 1 or lifted[0].get("unified_product_code") != "171247105"
                or lifted[0]["package"] != "PTP100錠" or not valid_package_supply(lifted[0].get("supply"))
                or lifted[0]["supply"]["status"] != "normal"
                or previous["notice"]["listed_at"] != "2026-11-18" or previous["notice"]["event_type"] != "limited"
                or previous["target"]["scope"] != "package" or len(packs) != 1
                or packs[0].get("unified_product_code") != "171247105"
                or not valid_package_supply(packs[0].get("supply")) or packs[0]["supply"]["status"] != "limited"):
            return ""
        body = (f'<p><strong>PTP100錠</strong>　{esc(lifted[0]["supply"]["status_text"])}</p>'
                + link(release, "日本ケミファの原文（出荷調整解除）")
                + f'<p>{esc(target["summary"])}</p>' + link(latest, "日本ケミファの供給状況一覧（2ページ）", "#page=2")
                + f'<p><strong>PTP100錠</strong>　{esc(packs[0]["supply"]["status_text"])}</p>'
                + link(previous, "日本ケミファの原文（100錠の供給について）"))
    return ('<section class="official-packages package-brief" aria-labelledby="packageBriefTitle">'
            f'<h2 id="packageBriefTitle">日本ケミファの包装別案内</h2>{body}</section>')


# 確認した原文だけを先頭に出す。後続文書がある場合は標準の案内欄に戻す。
REVIEWED_PACK_DOCUMENTS = frozenset({
    "jg-cefaclor-pediatric-granules-release-20261224",
    "jg-irbesartan-discontinuation-20261224",
    "jg-iluamix-discontinuation-20261224",
    "sawai-canrenoate-100-20261222",
    "jg-memantine-od-limited-20261217",
    "jg-telmisartan-limited-20261217",
    "jg-pramipexole-limited-20261217",
    "jg-metformin-mt-limited-20261217",
    "chemiphar-mesalazine500-depletion-202612",
    "dsep-valaciclovir-voriconazole-release-20261214",
    "nipro-ceftazidime-20261211",
    "sawai-nalfurafine-od-20261208",
    "sawai-bazedoxifene-20-20261208",
    "sanwa-ebrantil30-end-20261207",
    "nipro-levofolinate-20261207",
    "nipro-ambroxol-15-20261207",
    "sawai-timepidium-30-20261204",
    "chemiphar-sartans-release-20261201",
    "nipro-sesden-30-20261201",
    "sawai-famotidine-injection-20261201",
    "sawai-omeprazole-20-20261201",
    "sawai-dalteparin-5000-20261201",
    "nichiiko-alendronate-nig-35-limited-202612",
    "nichiiko-tocopherol-200-limited-202612",
    "towa-celecoxib-200-package-end-202612",
})


# 既存の確認分と今回の続報を区別し、後続の資料があれば通常の案内欄に戻す。
DECEMBER_FOLLOWUPS = frozenset({
    "nichiiko-rosuvastatin-25-stop-202612",
    "nichiiko-rosuvastatin-5-delay-202612",
    "nichiiko-famotidine-delay-202612",
    "msd-recarbrio-resume-20261221",
    "kaigen-glucagon-limited-20261211",
    "sandoz-valaciclovir-end-20261204",
    "sandoz-memantine-od-20261204",
    "pfizer-mtx-liquid-202612",
    "novartis-tykerb-resume-202612",
})
PACKAGE_LEAD_IDS = REVIEWED_PACK_DOCUMENTS | DECEMBER_FOLLOWUPS


def reviewed_package_lead(row, notices, bulletins, today):
    if not bulletins or bulletins.get("status") not in ("ok", "partial") or item_key(row) in TELMISARTAN_DOCS:
        return ""
    matches = matching_manufacturer_notices(row, notices, bulletins)
    primary = [m for m in matches if m["notice"]["id"] in PACKAGE_LEAD_IDS]
    if len(primary) != 1:
        return ""
    entry = primary[0]
    doc, target = entry["notice"], entry["target"]
    day = doc.get("listed_at") or doc["announced_at"]
    if (entry["source_changed"] or manufacturer_notice_needs_review(doc, bulletins)
            or not day <= doc["verified_at"] <= today
            or not (doc.get("collection_mode") == "manual"
                    or (doc["id"] in DECEMBER_FOLLOWUPS and doc.get("maker") == "サンド"
                        and doc.get("companion_document")))
            or any(c.get("url") == doc["url"] and (c.get("status") != "ok" or c.get("sha256") != doc["sha256"])
                   for c in bulletins.get("document_checks", []))):
        return ""
    for other in matches:
        if other is entry:
            continue
        prior = other["notice"].get("listed_at") or other["notice"]["announced_at"]
        if prior >= day[:len(prior)]:
            return ""
    groups = {}
    for box in target["packages"]:
        info = box.get("supply")
        if not valid_package_supply(info):
            return ""
        status = info.get("status_text") or info.get("note")
        if not status:
            return ""
        if info.get("status_text") and info.get("note"):
            status += "。" + info["note"]
        if doc["event_type"] == "discontinued" and "中止" not in status and "終了" not in status:
            status += "・販売中止予定"
        for plan in info["plans"]:
            timing = plan["timing"]
            if timing.split("（")[0] in status:
                continue
            # 「2027年2月頃（予定）」など、補足文ですでに示した時期は繰り返さない。
            month = re.search(r"(?:(\d{4})年)?(\d{1,2}月)", timing)
            if month and (month[0] in status or (month[1] and month[1] + "年" in status and "同年" + month[2] in status)):
                continue
            status += f'　{PACKAGE_PLAN_LABELS[plan["event"]]}：{timing}'
        groups.setdefault(status, []).append(box["package"])
    if not groups:
        return ""
    lines = f'<p>{esc(target["seller"])}販売分</p>' if target.get("seller") else ""
    lines += "".join(f'<p><strong>{esc("・".join(labels))}</strong>　{esc(status)}</p>'
                     for status, labels in groups.items())
    for ref in target.get("reference_packages", []):
        lines += f'<p><strong>{esc(ref["package"])}</strong>　{esc(ref["note"])}</p>'
    origin = notice_date_label(day) + ("掲載" if doc.get("listed_at") else "の資料")
    fmt = "（Excel）" if doc["url"].endswith(".xlsx") else ""
    return ('<section class="official-packages package-brief" aria-labelledby="packageBriefTitle">'
            f'<h2 id="packageBriefTitle">{esc(doc["maker"])}の包装別案内</h2>{lines}'
            f'<a class="source-link" href="{esc(doc["url"])}" data-dsn-event="official-source-open">'
            f'{esc(origin)}　メーカーの原文{fmt}</a></section>')


def manufacturer_notice_scope_text(target: dict) -> str:
    scope = {"product": "品目", "package": "一部包装", "seller_route": "販売経路",
             "seller_route_and_package": "販売経路・一部包装"}[target["scope"]]
    packages = [str(package.get("package") or "") if isinstance(package, dict) else package
                for package in target.get("packages", [])]
    if (target.get("yj_code") == answers.PEKIRON and target["scope"] == "package"
            and tuple(packages) == answers.ANSWERS[answers.PEKIRON].packages):
        scope = "案内記載の2包装"
    if target.get("yj_code") == TELMISARTAN_40 and target["scope"] == "package":
        selected, references = [], []
        for box, name in zip(target["packages"], packages):
            if isinstance(box, dict) and (box.get("supply") or {}).get("reference_only"):
                references.append(name.removesuffix("（代替包装）"))
            else:
                selected.append(name)
        if selected and references:
            return f'対象範囲：{scope}｜対象包装：{"／".join(selected)}｜代替包装：{"／".join(references)}'
    return (f'対象範囲：{scope}'
            + (f'｜販売元：{target["seller"]}' if target.get("seller") else "")
            + (f'｜対象包装：{"／".join(packages)}' if packages else '｜包装別の内訳は未確認' if target["scope"] == "product" else ""))


def limited_manufacturer_overview(matches, bulletins, trusted):
    """Show dated supply notices while preserving the scope of source and packaging."""
    supply_kinds = {"limited", "stopped", "supply", "resumed", "resumption_planned"}
    candidates = [match for match in matches if match["notice"]["event_type"] in supply_kinds]
    if not candidates:
        if any(m["notice"]["event_type"] == "discontinued" for m in matches):
            return "", "販売中止に関する資料は下のメーカー案内でご確認ください。"
        return "", "確認済みのメーカー供給案内は未掲載です。"
    latest = max(match["notice"]["announced_at"] for match in candidates)
    entries = []
    if trusted and bulletins is not None:
        for match in candidates:
            notice = match["notice"]
            if not latest.startswith(notice["announced_at"]) or match["source_changed"]:
                continue
            if manufacturer_notice_needs_review(notice, bulletins):
                continue
            entries.append(limited_manufacturer_notice_card(notice, match["target"]))
    if not entries:
        return "", "メーカーの供給案内は原典の再確認待ちです。"
    return ('<section class="package-brief" aria-labelledby="limitedManufacturerTitle">'
            '<h2 id="limitedManufacturerTitle">メーカーの供給案内</h2>'
            + "".join(entries) + "</section>", "")


def package_reference_only(target):
    packages = target.get("packages", [])
    return bool(packages) and all(
        isinstance(p, dict) and valid_package_supply(p.get("supply"))
        and p["supply"].get("reference_only") is True and p["supply"]["status"] == "unconfirmed"
        for p in packages)


def limited_manufacturer_notice_card(notice, target):
    day = notice_date_label(notice["announced_at"])
    if package_reference_only(target):
        lines = "".join(f'<li>{esc(p["package"])}　{esc(p["supply"]["note"])}</li>'
                        for p in target["packages"])
        return (f'<article><h3>包装の補足（{esc(day)}の資料）</h3><ul>{lines}</ul>'
                f'<a class="source-link" href="{esc(notice["url"])}" data-dsn-event="official-source-open">'
                f'{esc(notice["maker"])}の案内原文</a></article>')
    reason = notice.get("reason")
    reason_label = "掲載資料" if notice.get("id") == TOWA_STRENGTH_LIST else "メーカーが示した理由"
    reason_html = f'<p><strong>{reason_label}</strong>　{esc(reason)}</p>' if reason else ""
    is_supply_snapshot = notice["event_type"] == "supply"
    summary = target.get("summary") if is_supply_snapshot else ""
    summary_html = f'<p>{esc(summary)}</p>' if summary and summary != reason else ""
    seller = f'<p>対象の販売元　{esc(target["seller"])}</p>' if target.get("seller") else ""
    names = "・".join(notice_package_names(inquiry_item.action_target(notice, target)))
    packages = (f'<p><strong>対象包装</strong>　{esc(names)}</p>' if names
                else '<p>対象包装の内訳は収録されていません。</p>')
    expected = notice.get("expected_resumption") or {}
    timing = expected.get("display") or notice.get("resumption")
    if notice["event_type"] in {"resumed", "resumption_planned"}:
        timing = target.get("planned_timing") or timing or notice.get("effective_at")
    if isinstance(timing, dict):
        timing = timing.get("text")
    projected = f'<p><strong>案内の再開・解除情報</strong>　{esc(timing)}</p>' if timing else ""
    package_plans = []
    package_statuses = []
    for package in target.get("packages", []):
        supply = package.get("supply") if isinstance(package, dict) else None
        if not valid_package_supply(supply):
            continue
        if is_supply_snapshot and supply.get("status_text"):
            package_statuses.append(f'<li>{esc(package["package"])}　{esc(supply["status_text"])}</li>')
        for plan in supply["plans"]:
            if plan["event"] in {"shipment_resumption", "normal_shipment"}:
                package_plans.append(f'<li>{esc(package["package"])}　{PACKAGE_PLAN_LABELS[plan["event"]]}　{esc(plan["timing"])}</li>')
    plans = f'<ul>{"".join(package_plans)}</ul>' if package_plans else ""
    if package_statuses:
        packages = f'<p><strong>対象包装</strong></p><ul>{"".join(package_statuses)}</ul>'
        if len(package_statuses) != len(target.get("packages", [])):
            packages += f'<p>案内の対象　{esc(names)}</p>'
    if not projected and not plans:
        projected = '<p>解除時期の記載は確認できていません。</p>'
    return (f'<article><h3>{esc(day)}の{esc(notice["maker"])}の案内</h3>'
            f'{seller}{summary_html}{reason_html}{packages}{projected}{plans}'
            f'<a class="source-link" href="{esc(notice["url"])}" data-dsn-event="official-source-open">'
            'メーカー原文を確認</a></article>')


def discontinuation_heading_scope(target: dict) -> str:
    scope = target["scope"]
    if scope == "product":
        return "対象品目全体"
    seller = target.get("seller")
    seller_scope = f"{seller}の取扱分" if seller else "対象の販売経路"
    if scope == "seller_route":
        return seller_scope
    packages = "／".join(notice_package_names(target))
    package_scope = f"一部包装（{packages}）" if packages else "一部包装"
    return f"{seller_scope}・{package_scope}" if scope == "seller_route_and_package" else package_scope


def dated_pdf_unchanged_before_daily_limit(notice, bulletins):
    """Only reuse the dated original when the last attempted check succeeded and the listing still matches."""
    records = [item for item in bulletins["items"] if item.get("url") == notice["url"]]
    if len(records) != 1:
        return False
    item = records[0]
    if item.get("hash_status") != "daily_limit" or item.get("sha256") != notice["sha256"]:
        return False
    try:
        change, success, attempt, seen, batch = [datetime.fromisoformat(value) for value in
            (item.get("last_changed_at"), item.get("last_hash_success_at"),
             item.get("last_document_attempt_at"), item.get("last_seen"), bulletins.get("checked_at"))]
        verified = date.fromisoformat(iso_publication_date(notice["verified_at"]))
        now = datetime.now(timezone(timedelta(hours=9)))
        return (change <= success == attempt <= seen <= batch <= now
                and change.astimezone(now.tzinfo).date() < verified <= now.date())
    except (TypeError, ValueError):
        return False


def package_overview_notice(key, matches, bulletins):
    """Only promote a single, dated package notice. Never fall back past a newer notice."""
    if key in TAGAMET_KEYS:
        # 限定出荷の解除と、後日の販売中止予定は同じ包装に併存する。
        matches = [match for match in matches if match["notice"]["event_type"] != "resumed"]
    if key == BIPERIDEN_TABLET_KEY:
        discontinued_packages = {
            name for match in matches if match["notice"]["event_type"] == "discontinued"
            for name in notice_package_names(match["target"])
        }
        if discontinued_packages:
            # 別包装の再開案内と同月でも、中止対象の案内を表示する。
            matches = [match for match in matches
                       if match["notice"]["event_type"] != "resumed"
                       or match["target"]["scope"] == "product"
                       or discontinued_packages.intersection(notice_package_names(match["target"]))]
    if not matches or bulletins is None:
        return None
    latest_date = max(match["notice"]["announced_at"] for match in matches)
    # A month-only and a day-specific notice in the same month cannot be ordered.
    latest = [match for match in matches if latest_date.startswith(match["notice"]["announced_at"])]
    if len(latest) != 1:
        return None
    match = latest[0]
    notice, target = match["notice"], match["target"]
    package_scope = target["scope"] == "package" and not target.get("seller")
    seller_scope = (key in PACKAGE_OVERVIEW_SELLERS and target["scope"] == "seller_route_and_package"
                    and target.get("seller") == PACKAGE_OVERVIEW_SELLERS[key])
    product_scope = (key in PRODUCT_DISCONTINUATION_OVERVIEW_KEYS
                     and target["scope"] == "product" and not target.get("seller"))
    if match["source_changed"] or not (package_scope or seller_scope or product_scope):
        return None
    pending = manufacturer_notice_needs_review(notice, bulletins)
    if pending and not (key in LIMITED_REASON_KEYS and dated_pdf_unchanged_before_daily_limit(notice, bulletins)):
        return None
    packages = target["packages"]
    if not packages or not all(isinstance(p, dict) and p.get("package") for p in packages):
        return None
    if key in LIMITED_REASON_KEYS:
        # Scope and documented reason do not require a stock status for each package.
        return dict(match, daily_limit=pending) if notice.get("event_type") == "limited" and notice.get("reason") else None
    if not all(valid_package_supply(p.get("supply")) for p in packages):
        return None
    if key == HILNAMIN_POWDER_KEY:
        return match if (notice["event_type"] == "discontinued"
                         and all(p["supply"].get("status_text") for p in packages)) else None
    if key in PACKAGE_UPDATE_EVENTS:
        if key in PACKAGE_OVERVIEW_SELLERS and not seller_scope:
            return None
        if key in SAWAI_RELEASE_KEYS and (
                key not in SAWAI_RELEASES.get(notice["id"], ())
                or notice["maker"] != "沢井製薬" or not package_scope
                or not notice.get("listed_at") or not notice.get("effective_at")
                or not all(p["supply"]["status"] == "normal" for p in packages)):
            return None
        return match if notice["event_type"] == PACKAGE_UPDATE_EVENTS[key] and target.get("summary") else None
    if key in BONZOL_KEYS:
        return match if (notice.get("event_type") == "discontinued" and "販売中止" in notice["title"]
                         and notice.get("summary")) else None
    if key == focus.CAF:
        return match if notice["event_type"] == "supply" else None
    if key in {ZESTAC_KEY, focus.ACT} | TAGAMET_KEYS:
        return match if (notice.get("event_type") == "discontinued" and "販売中止" in notice["title"]
                         and notice.get("reason")) else None
    if key in HILNAMIN_TABLETS:
        return match if (notice.get("event_type") in {"supply", "limited", "stopped", "resumed"}
                         and any(p["supply"].get("status_text") for p in packages)) else None
    return match if notice.get("event_type") in {"limited", "stopped", "resumed"} else None


def notice_date_label(value):
    date_parts = [int(part) for part in value.split("-")]
    day = f"{date_parts[0]}年{date_parts[1]}月"
    if len(date_parts) == 3:
        day += f"{date_parts[2]}日"
    return day


def fresh_manual_neurovitan_snapshot(match, today):
    """A separate, recently hand-checked source, not the aggregate collection status."""
    notice, target = match["notice"], match["target"]
    if (match["source_changed"] or notice["url"] != NEUROVITAN_LTL_LIST
            or notice.get("collection_mode") != "manual" or notice.get("maker") != "LTLファーマ"
            or notice.get("event_type") != "limited" or target.get("scope") != "package"
            or target.get("yj_code") != NEUROVITAN_KEY):
        return False
    try:
        published = date.fromisoformat(notice["announced_at"])
        verified = date.fromisoformat(iso_publication_date(notice["verified_at"]))
        day = date.fromisoformat(today)
    except (TypeError, ValueError):
        return False
    return published <= verified <= day <= verified + timedelta(days=7)


def package_overview_content(key, match, display_name, status_label, official_reason=""):
    notice, target = match["notice"], match["target"]
    packages = list(dict.fromkeys(p["package"] for p in target["packages"]))
    scope = "・".join(packages)
    day = notice_date_label(notice["announced_at"])
    source = (f'<a class="source-link" data-dsn-event="official-source-open" href="{esc(notice["url"])}">'
              f'{esc(day)}の{esc(notice["maker"])}の原文</a>')
    heading = "包装別のメーカー案内"
    body = f'<p><strong>{esc(" ／ ".join(packages))}</strong></p>{source}'
    hint = scope + "のメーカー案内"
    description = f'{day}の{notice["maker"]}の案内には、{scope}の出荷対応が記載されています。'
    if key == HILNAMIN_POWDER_KEY:
        hint = scope + "の販売中止案内"
        heading = "メーカー案内　" + esc(hint)
        lines = [f'{p["package"]}：{p["supply"]["status_text"]}' for p in target["packages"]]
        description = f'{day}の{notice["maker"]}の案内。{"、".join(lines)}。'
        body = ("".join(f"<p><strong>{esc(line)}</strong></p>" for line in lines) + source)
    elif key in PACKAGE_UPDATE_EVENTS:
        description = target["summary"]
        body = f'<p>{esc(description)}</p>'
        if key in SAWAI_RELEASE_KEYS:
            hint = scope + "の限定出荷解除"
            label = f'{notice["maker"]}の原文（{notice["listed_at"]}掲載・PDF）'
        elif target.get("seller"):
            action = "通常出荷への移行" if notice["event_type"] == "resumed" else "限定出荷"
            hint = f'{target["seller"]}販売分の{action}'
            label = f'{notice["maker"]}の{action}に関する案内（PDF）'
        elif notice["event_type"] == "resumed":
            hint = scope + "の出荷再開"
            label = f'{notice["maker"]}の出荷再開案内（PDF）'
        elif notice["event_type"] == "stopped":
            hint = scope + "の出荷停止"
            label = f'{notice["maker"]}の案内原文（PDF）'
        elif key == "2190103F1038":
            hint = "包装別の販売終了時期（予定）"
            label = "メーカーの販売終了品目一覧"
            dates = {p["package"]: plan["timing"] for p in target["packages"]
                     for plan in p["supply"]["plans"] if plan["event"] == "discontinuation"}
            if all(name in dates for name in packages):
                rows = (f'<li><strong>{esc(name)}</strong>　{esc(dates[name])}</li>' for name in packages)
                body = '<ul>' + "".join(rows) + '</ul>'
        else:
            hint = "販売中止と対象包装"
            label = f'{notice["maker"]}の販売中止案内（PDF）'
            if "製造販売中止予定" in notice["title"]:
                hint = "製造販売中止予定と対象包装"
                label = f'{notice["maker"]}の案内原文（PDF）'
            if key in TANABE_P20597_KEYS:
                if len(packages) > 1:
                    rows = []
                    for package in target["packages"]:
                        supply = package["supply"]
                        timing = next((plan["timing"] for plan in supply["plans"]
                                       if plan["event"] == "stock_depletion"), supply.get("note", ""))
                        if timing:
                            rows.append(f'<li><strong>{esc(package["package"])}</strong>　'
                                        f'<span class="package-timing">{esc(timing)}</span></li>')
                    if rows:
                        body += '<ul>' + "".join(rows) + '</ul>'
            if key == MYZER_CREAM_KEY:
                rows = [
                    f'<li><strong>{esc(p["package"])}</strong>　'
                    f'<span class="package-timing">{esc(plan["timing"])}</span></li>'
                    for p in target["packages"] for plan in p["supply"]["plans"]
                    if plan["event"] == "stock_depletion"
                ]
                if rows:
                    body += '<ul>' + "".join(rows) + '</ul>'
        heading = "メーカー案内　" + esc(hint)
        body += (f'<a class="source-link" data-dsn-event="official-source-open" '
                 f'href="{esc(notice["url"])}">{esc(label)}</a>')
    elif (key == NEUROVITAN_KEY and notice["event_type"] == "limited" and notice.get("reason")
          and notice.get("resumption") and (notice.get("maker_supply_status") or {}).get("volume")
          and all(p["supply"]["status"] == "limited" for p in target["packages"])):
        heading = "LTLファーマの限定出荷案内"
        hint = "出荷調整の理由・対象包装"
        maker_status = notice["maker_supply_status"]
        description = f'{day}の{notice["maker"]}の案内。{notice["reason"]}対象は{scope}。{notice["resumption"]}'
        lines = [
            ("対象包装（案内時点で限定出荷）", " ／ ".join(packages)),
            ("メーカーが示した理由", notice["reason"]),
            ("解除時期", notice["resumption"]),
        ]
        if maker_status.get("handling"):
            lines.append(("生産の状況", maker_status["handling"]))
        lines.append(("出荷量の見通し（解除日ではありません）", maker_status["volume"]))
        body = source + "".join(f'<p><strong>{label}</strong>　{esc(value)}</p>' for label, value in lines)
        verified = iso_publication_date(notice["verified_at"])
        body += (f'<small>原文確認日 {esc(verified)}。メーカー資料の時点の情報です。'
                 '現在の受注可否・卸在庫は確認できません。</small>')
    elif key in LIMITED_REASON_KEYS:
        heading = "メーカーが案内した限定出荷の理由"
        hint = "メーカーが示した理由・対象包装"
        description = f'{day}の{notice["maker"]}の案内（{scope}）。{notice["reason"]}'
        body = f'{source}<p><strong>対象包装　{esc(" ／ ".join(packages))}</strong></p>'
        if key in KENACORT_KEYS and notice.get("summary"):
            heading = "ケナコルトの出荷量と供給状況"
            hint = "メーカー発表の出荷量"
            description = f'{day}の{notice["maker"]}の案内（{scope}）。{notice["summary"]}'
            body += f'<p>{esc(notice["summary"])}</p>'
        if key == LAGNOS_NF_KEY:
            heading = "三和化学研究所の包装別案内"
        if key == ANTEBATE_LOTION_KEY:
            heading = "鳥居薬品の限定出荷案内"
            scope_rows = []
            for package in target["packages"]:
                code = package.get("unified_product_code")
                code_html = f'　<small>統一商品コード {esc(code)}</small>' if code else ""
                scope_rows.append(f'<li>{esc(package["package"])}{code_html}</li>')
            body = f'{source}<p><strong>対象包装</strong></p><ul>{"".join(scope_rows)}</ul>'
            volume = (notice.get("maker_supply_status") or {}).get("volume")
            if volume:
                body += f'<p>案内時点の出荷量　{esc(volume)}</p>'
        body += f'<p>{esc(notice["reason"])}</p>'
        if key == MOVICOL_LD_KEY and target.get("seller"):
            body += f'<p>対象の販売元　{esc(target["seller"])}</p>'
            shipment = [p["supply"]["status_text"] for p in target["packages"]
                        if valid_package_supply(p.get("supply")) and p["supply"].get("status_text")]
            if shipment:
                body += f'<p>対象包装の案内　{esc("／".join(dict.fromkeys(shipment)))}</p>'
        resumption = notice.get("resumption")
        if isinstance(resumption, str) and resumption.strip():
            body += f'<p><strong>案内時点の解除見通し　</strong>{esc(resumption)}</p>'
        if key == LAGNOS_NF_KEY:
            if focus.lagnos_december(match):
                body += ('<p>メーカーの包装別報告　<strong>限定出荷（他社品の影響）・出荷量増加</strong></p>'
                         '<p>出荷予定数量を前年度の卸向け月平均と比較したものです。'
                         '厚労省の品目全体の出荷量とは集計の時点が異なります。</p>')
            body += '<details><summary>出荷量・統一商品コードなど</summary>'
            codes = [p["unified_product_code"] for p in target["packages"] if p.get("unified_product_code")]
            if codes:
                body += f'<p>統一商品コード　{esc("・".join(codes))}</p>'
            if notice.get("listed_at"):
                body += f'<p><small>メーカー掲載日 {esc(notice_date_label(notice["listed_at"]))}</small></p>'
            if notice.get("manufacturer_status"):
                body += f'<p><strong>出荷対応　{esc(notice["manufacturer_status"])}</strong></p>'
            if notice.get("manufacturer_volume"):
                body += f'<p>出荷量　{esc(notice["manufacturer_volume"])}</p>'
            if notice.get("summary"):
                body += f'<p><small>{esc(notice["summary"])}</small></p>'
            body += '</details>'
        if match.get("daily_limit"):
            body += f'<small>原文確認日 {esc(iso_publication_date(notice["verified_at"]))}。直近の自動照合は未実施です。</small>'
        if notice["url"].startswith("https://www.torii.co.jp/iyakuDB/"):
            body += '<small>原文は鳥居薬品の医療関係者向けサイトで開きます。</small>'
        if key == GENTACIN_KEY:
            hint = "限定出荷の理由・対象包装"
            body += '<small>原文は高田製薬の医療関係者向けサイトで開きます。</small>'
    elif key == JUVELA_KEY:
        heading = f'{notice["maker"]}の包装別案内'
        pack_status = [
            (package["package"], package["supply"]["status"], package["supply"].get("status_text") or "出荷対応の記載なし")
            for package in target["packages"]
        ]
        rows = "".join(f'<div data-package-status="{esc(code)}"><dt>{esc(name)}</dt><dd>{esc(status)}</dd></div>'
                       for name, code, status in pack_status)
        body = ('<p><strong>現在の包装別の出荷状況は未確認です。</strong></p>'
                f'<p>{esc(day)}の案内時点の出荷対応</p>'
                f'<dl class="package-brief-lines">{rows}</dl>' + source)
        description = (f'{day}の{notice["maker"]}の案内時点では、'
                       + "、".join(f"{name}：{status}" for name, _, status in pack_status) + "。")
    elif key in BONZOL_KEYS:
        heading = "メーカーの販売中止予定" if "販売中止予定" in notice["title"] else "メーカーの販売中止案内"
        hint = heading
        package_rows = []
        estimates = []
        for package in target["packages"]:
            package_name = package["package"]
            code = package.get("unified_product_code")
            code_html = f'<br><small>統一商品コード {esc(code)}</small>' if code else ""
            package_rows.append(f'<p><strong>対象包装　{esc(package_name)}</strong>{code_html}</p>')
            for plan in package["supply"]["plans"]:
                if plan["event"] == "stock_depletion":
                    timing = plan["timing"]
                    estimates.append(f'{package_name}の在庫消尽見込みは{timing}です。')
                    package_rows.append(f'<p><strong>在庫消尽見込み　{esc(timing)}</strong></p>')
        description = f'{day}の{notice["maker"]}の販売中止案内。{"".join(estimates) or notice["summary"]}'
        body = ("".join(package_rows)
                + (f'<p>{esc(notice["summary"])}</p>' if not estimates else '<p>在庫がなくなり次第、販売を終了する予定です。</p>')
                + source)
    elif key in HILNAMIN_TABLETS:
        heading = "ヒルナミン錠の包装別出荷状況"
        hint = "包装別の出荷状況"
        labels = {"normal": "通常出荷", "limited": "限定出荷", "stopped": "出荷停止"}
        pack_status = [
            f'{package["package"]}：{labels[package["supply"]["status"]]}'
            for package in target["packages"] if package["supply"]["status"] in labels
        ]
        stopped = [p["package"] for p in target["packages"] if p["supply"]["status"] == "stopped"]
        if stopped:
            hint = "・".join(stopped) + "の出荷停止"
        description = f'{day}の{notice["maker"]}の案内（{"、".join(pack_status)}）。'
        lines = []
        for package in target["packages"]:
            supply = package["supply"]
            line = f'{esc(package["package"])}：{esc(supply.get("status_text") or "未確認")}'
            for plan in supply["plans"]:
                line += f'<br>{PACKAGE_PLAN_LABELS[plan["event"]]}　{esc(plan["timing"])}'
            lines.append(f'<li>{line}</li>')
        body = (f'<p>{esc(day)}の{esc(notice["maker"])}の案内時点の区分です。</p>'
                f'<ul>{"".join(lines)}</ul>{source}')
    elif key in TAGAMET_KEYS:
        heading = ("タガメット錠200mgの販売中止予定" if key == TAGAMET_KEY
                   else "タガメット注射液200mgの販売中止予定")
        hint = "販売中止予定（包装別）"
        timings = [
            f'{package["package"]}の出荷終了見込みは{plan["timing"]}です。'
            for package in target["packages"] for plan in package["supply"]["plans"]
            if plan["event"] == "stock_depletion"
        ]
        description = f'{day}の{notice["maker"]}の販売中止案内。対象は{scope}。{"".join(timings)}'
        body = (f'<p><strong>対象包装　{esc(scope)}</strong></p>'
                + "".join(f'<p>{esc(timing)}</p>' for timing in timings)
                + '<p>メーカーの案内時点の見込みです。実際の販売終了日は未確認です。</p>'
                + source)
    elif key == ZESTAC_KEY:
        heading = "販売中止の理由と対象包装"
        hint = "販売中止の理由・対象包装"
        description = f'{day}の{notice["maker"]}の案内。{notice["reason"]}'
        body = f'<p>{esc(notice["reason"])}</p>'
        if notice.get("cautions") and "経過措置期限" in notice["cautions"][0]:
            body += f'<p>{esc(notice["cautions"][0])}</p>'
        body += source
        plans = [
            f'<li><strong>{esc(package["package"])}</strong>　{esc(plan["timing"])}</li>'
            for package in target["packages"] for plan in package["supply"]["plans"]
            if plan["event"] == "discontinuation"
        ]
        if plans:
            body += ('<details><summary>包装別の販売中止予定を見る</summary>'
                     f'<ul>{"".join(plans)}</ul>'
                     '<p>案内時点の予定です。実際の販売終了日は未確認です。</p></details>')
        alternatives = dict.fromkeys(
            product["name"] for group in notice.get("alternatives", ())
            if group.get("source_url") == notice["url"] and key in group.get("target_yj_codes", ())
            for product in group["products"]
        )
        if alternatives:
            body += ('<details><summary>メーカーが示した代替候補</summary>'
                     f'<p>{esc("、".join(alternatives))}。切り替えの可否は医師・薬剤師にご確認ください。</p></details>')
    css_class = "package-brief stbox supp-notice" if key in BOXED_PACKAGE_BRIEF_KEYS else "package-brief"
    section = (f'<section class="{css_class}" aria-labelledby="packageBriefTitle">'
               f'<h2 id="packageBriefTitle">{heading}</h2>{body}</section>')
    if key in TAGAMET_KEYS | BONZOL_KEYS:
        return hint, description, section
    if key == JUVELA_KEY and official_reason:
        hint = "公表理由・包装別案内"
    return hint, f'{display_name}の厚労省公表区分は「{status_label}」{official_reason}。{description}', section


def load_zictor_listing(site):
    """Latest indexed manufacturer notice for this formal product name."""
    try:
        document = json.loads((site / "maker_announcements.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return document.get("ジクトルテープ７５ｍｇ") if isinstance(document, dict) else None


def zictor_package_overview(row, notices, bulletins, *, trusted, latest_listing):
    """Return the same dated package comparison for the product and YJ pages."""
    empty = ("", "", "")
    if not trusted or item_key(row) != ZICTOR_KEY or not isinstance(latest_listing, dict):
        return empty
    matches = matching_manufacturer_notices(row, notices, bulletins)
    match = package_overview_notice(ZICTOR_KEY, matches, bulletins)
    if not match:
        return empty
    notice, target = match["notice"], match["target"]
    if (notice["maker"] != "久光製薬" or latest_listing.get("maker") != notice["maker"]
            or latest_listing.get("url") != notice["url"] or not notice.get("listed_at")
            or latest_listing.get("announced_at") != notice["listed_at"]):
        return empty
    # Stable package codes distinguish two boxes that each contain 70 patches.
    codes = ("188-48801-0", "188-48802-7")
    packages = {p.get("unified_product_code"): p for p in target["packages"]}
    if len(target["packages"]) != len(codes) or set(packages) != set(codes):
        return empty
    rows, notes = [], []
    for code in codes:
        package = packages[code]
        supply = package["supply"]
        note = supply.get("note") or supply.get("status_text")
        if not note:
            return empty
        plans = [f'{PACKAGE_PLAN_LABELS[p["event"]]}：{p["timing"]}' for p in supply["plans"]]
        detail = " ".join([note, *plans])
        rows.append(f'<div><dt>{esc(package["package"])}</dt><dd>{esc(detail)}</dd></div>')
        notes.append(detail)
    day = notice_date_label(notice["announced_at"])
    posted = notice_date_label(notice["listed_at"]) + "掲載"
    source_label = (f"メーカー原文（{posted}）" if notice["listed_at"].startswith(notice["announced_at"])
                    else f"{day}のメーカー原文（{posted}）")
    period = notice.get("resumption")
    period = period.strip() if isinstance(period, str) else ""
    period_html = (f'<p><strong>限定出荷の期間</strong>　{esc(period)}</p>' if period else "")
    section = (f'<section class="package-brief" aria-labelledby="packageBriefTitle">'
               f'<h2 id="packageBriefTitle">久光製薬の包装別案内</h2>'
               f'<a class="source-link" href="{esc(notice["url"])}" data-dsn-event="official-source-open">'
               f'{esc(source_label)}</a>'
               f'{period_html}'
               f'<dl class="package-brief-lines">{"".join(rows)}</dl>'
               f'<small>原文確認日 {esc(iso_publication_date(notice["verified_at"]))}。卸の在庫や受注状況は取引先にご確認ください。</small></section>')
    dated_notice = f'{day}の久光製薬の案内。{period} ' if period else f'{day}の久光製薬の案内では、'
    description = f'{row["商品名"]}の厚労省公表区分は「{row["供給状況"]}」。{dated_notice}' + " ".join(notes)
    return "1枚包装・7枚包装の出荷案内", description, section


def manufacturer_notices_html(row: dict, notices=(), warning="", catalog_yj_codes=None, bulletins=None,
                              *, link_first_alternatives=False, reviewed_history=()) -> str:
    matches = matching_manufacturer_notices(row, notices, bulletins)
    if matches and tavneos_item.matches(row):
        # この原文は冒頭と返品手順で案内済み。「一部包装」とする汎用カードには重ねない。
        matches = [m for m in matches if m["notice"]["id"] != tavneos_item.RECALL_ID or m["source_changed"]]
    if not matches:
        return ""
    if (item_key(row) in HILNAMIN_TABLETS | {HILNAMIN_POWDER_KEY, HILNAMIN_GRANULES_KEY}
            or any(m["notice"].get("id") in STRENGTH_PACKAGE_SOURCES for m in matches)):
        matches.sort(key=lambda match: match["notice"]["announced_at"], reverse=True)
    previous_ids = {m["target"]["previous_notice_id"] for m in matches
                    if m["target"].get("previous_notice_id") and bulletins is not None
                    and not m["source_changed"] and not manufacturer_notice_needs_review(m["notice"], bulletins)}
    if reviewed_history:
        matches.sort(key=lambda m: m["notice"]["announced_at"], reverse=True)
        previous_ids.update(reviewed_history)
    if item_key(row) == answers.MONILAC:
        matches.sort(key=lambda m: m["notice"]["announced_at"], reverse=True)
        if any(m["notice"]["id"] == answers.ANSWERS[answers.MONILAC].notice_id for m in matches):
            previous_ids.update(answers.MONILAC_HISTORY)
    if item_key(row) == focus.CAF:
        matches.sort(key=lambda m: m["notice"]["announced_at"], reverse=True)
        current = package_overview_notice(focus.CAF, matches, bulletins)
        if focus.reviewed(focus.CAF, current, row.get("販売メーカー"), strict_status(row.get("供給状況"))):
            previous_ids.update({"viatris-cafcode-1000-stopped-202508", "viatris-cafcode-100-limited-202401"})
    if item_key(row) in {MOVICOL_LD_KEY, "2359110B2025"}:
        matches.sort(key=lambda match: match["notice"]["id"] in previous_ids)
    cards = []
    for match in matches:
        notice, target = match["notice"], match["target"]
        title = target.get("display_title") or notice["title"]
        if match["source_changed"]:
            cards.append(f'<article class="supp supp-notice"><h3>原典更新を検出・再確認待ち</h3>'
                         f'<p>前回登録の案内：{esc(title)}（文書年月日 {esc(notice["announced_at"])}）</p>'
                         f'<p>前回の原文確認日：{esc(iso_publication_date(notice["verified_at"]))}</p>'
                         '<p>原典PDFの内容変更を検出しました。以前の理由説明・参考候補は現在の案内として表示していません。対象・予定・条件を原文で再確認してください。</p>'
                         f'<p><a href="{esc(notice["url"])}" target="_blank" rel="noopener" '
                         'data-dsn-event="official-source-open">更新されたメーカー原典を確認</a></p></article>')
            continue
        sawai = is_mixed_sawai_notice(match)
        if sawai and (not is_sawai_partial_end(match) or manufacturer_notice_needs_review(notice, bulletins)):
            cards.append(f'<article class="supp supp-notice"><h3>{esc(title)}</h3>'
                         '<p>販売中止・販売継続の包装は再確認待ちです。</p>'
                         f'<p><a href="{esc(notice["url"])}" data-dsn-event="official-source-open">'
                         'メーカー公式案内の原文を確認</a></p></article>')
            continue
        scope_text = SAWAI_PARTIAL_END_SCOPE + "。" if sawai else manufacturer_notice_scope_text(inquiry_item.action_target(notice, target))
        if item_key(row) in answers.ANSWERS and target["scope"] == "product" and not target["packages"]:
            scope_text = "対象範囲：品目｜この資料に包装別の記載はありません"
        parts = [f'<p>{esc(scope_text)}</p>']
        listing_label = "学会サイト掲載日" if society_listing(notice) else "メーカー一覧掲載日"
        parts.append(f'<p>原典の案内年月日：{esc(notice["announced_at"])}'
                     + (f'｜{listing_label}：{esc(notice["listed_at"])}' if notice.get("listed_at") else "")
                     + f'｜原文確認日：{esc(iso_publication_date(notice["verified_at"]))}</p>')
        auto_check = manufacturer_auto_check_text(notice, bulletins)
        if auto_check:
            parts.append(f'<p>{esc(auto_check)}</p>')
        if bulletins is None:
            parts.append('<p><strong>原典の再確認状況を取得できませんでした。</strong>以下は前回確認した案内です。現在の状況は原文やメーカーにご確認ください。</p>')
        elif (item_key(row) == answers.BETASELEMIN and manufacturer_notice_needs_review(notice, bulletins)
              and dated_pdf_unchanged_before_daily_limit(notice, bulletins)):
            parts.append('<p>自動照合は日次上限のため未実施です。上記の原文確認日時点の案内です。</p>')
        elif manufacturer_notice_needs_review(notice, bulletins):
            parts.append('<p><strong>最新の原典は再確認待ちです。</strong>以下は前回確認した案内です。現在の状況は原文やメーカーにご確認ください。</p>')
        reason_label = ("案内の要点" if notice.get("event_type") == "transitional_measure"
                        or package_reference_only(target) else "メーカー説明の理由")
        if notice.get("id") in {TOWA_STRENGTH_LIST, TELMISARTAN_DOCS[TELMISARTAN_80][0]}:
            reason_label = "掲載資料"
        for label, value in (("案内の要点", notice.get("summary")), ("対象品目の案内", target.get("summary")),
                             (reason_label, notice.get("reason"))):
            if value:
                parts.append(f'<p>{esc(label)}：{esc(value)}</p>')
        timing_label = "メーカーの再開・解除に関する案内"
        timing = target.get("planned_timing") or notice.get("resumption")
        if target.get("planned_timing") and notice.get("event_type") == "discontinued":
            timing_label = ("メーカーが案内した状況" if "出荷停止中" in target["planned_timing"]
                            else "販売中止予定時期")
        expected_resumption = notice.get("expected_resumption")
        if isinstance(expected_resumption, dict) and expected_resumption.get("display"):
            timing, timing_label = expected_resumption["display"], "出荷再開見込み（メーカー予定）"
        if notice.get("event_type") == "resumed" and notice.get("effective_at"):
            timing, timing_label = notice["effective_at"], "メーカーが案内した通常出荷再開日"
        if isinstance(timing, dict):
            timing = timing.get("text")
        if timing:
            parts.append(f'<p>{esc(timing_label)}：{esc(timing)}</p>')
        if notice.get("event_type") == "resumption_planned":
            parts.append('<p>メーカーの再開予定の案内です。再開の実施日は確認できていません。</p>')
        # 在庫限りの販売中止でも、メーカーが日付を明示したのが最終供給だけの場合がある。
        timing_kind = {
            (answers.NABOAL, "hisamitsu-naboor-sr-discontinued-202607"): "最終供給予定",
            (answers.INSIDE, "hisamitsu-topical-discontinued-202604"): "最終供給予定",
            (answers.BREDININ, "asahi-bredinin-od25-50-discontinuation-202605"): "卸への出荷予定",
        }.get((item_key(row), notice["id"]))
        if sawai:
            timing_kind = "メーカー在庫"
        labels = dict(PACKAGE_PLAN_LABELS, stock_depletion=timing_kind) if timing_kind else PACKAGE_PLAN_LABELS
        parts.append(package_supply_html(target, plan_labels=labels))
        supply = notice.get("maker_supply_status") or {}
        handling = notice.get("manufacturer_status") or supply.get("handling")
        volume = notice.get("manufacturer_volume") or supply.get("volume")
        if handling:
            parts.append(f'<p>メーカー案内の出荷対応：{esc(handling)}</p>')
        if volume:
            parts.append(f'<p>メーカー案内の出荷量：{esc(volume)}</p>')
        if notice.get("recall_class"):
            parts.append(f'<p>自主回収区分：クラス{esc(notice["recall_class"])}'
                         + (f'｜回収開始日：{esc(notice["recall_started_at"])}' if notice.get("recall_started_at") else "") + '</p>')
            if notice.get("recall_scope"):
                parts.append(f'<p>回収対象範囲：{esc(notice["recall_scope"])}</p>')
            lots = []
            identity_text = normalized_text(target.get("product_name")) + normalized_text(target.get("spec"))
            for lot in notice.get("lots", []):
                strength = normalized_text(lot.get("strength"))
                if strength and strength not in identity_text:
                    continue
                lots.append(f'<li>{esc(lot.get("strength"))}｜{esc(lot.get("package"))}｜対象ロット：{esc(lot.get("lot"))}</li>')
            if lots:
                parts.append('<p>この規格の回収対象包装・ロット</p><ul>' + "".join(lots) + '</ul>')
            pmda_source = notice.get("independent_pmda_source") or {}
            if str(pmda_source.get("url") or "").startswith("https://"):
                parts.append(f'<p><a href="{esc(pmda_source["url"])}" target="_blank" rel="noopener" '
                             'data-dsn-event="official-source-open">PMDAの回収情報を確認</a></p>')
        companion = notice.get("companion_document")
        audience = "（医療関係者向け）" if companion else ""
        parts.append(f'<p><a href="{esc(notice["url"])}" target="_blank" rel="noopener" '
                     f'data-dsn-event="official-source-open">メーカー公式案内の原文を確認{audience}</a></p>')
        if companion:
            parts.append(f'<p><a href="{esc(companion["url"])}" target="_blank" rel="noopener" '
                         f'data-companion-sha256="{esc(companion["sha256"])}" data-dsn-event="official-source-open">'
                         f'メーカー公式案内の原文を確認（{esc(companion["audience"])}）</a></p>')
        groups = []
        sourced_groups = []
        # 沢井の当該資料の継続包装は上で表示済み。代替薬としては案内しない。
        for group in (() if sawai else notice.get("alternatives", [])):
            selected = group.get("target_yj_codes", [])
            if selected and row.get("YJコード") not in selected:
                continue
            products = []
            for product in group["products"]:
                label = esc(product["name"])
                identifier = product.get("yj_code")
                if identifier and catalog_yj_codes is not None and identifier in catalog_yj_codes:
                    label = (f'<a href="{SITE_ROOT}#item={quote(identifier, safe="")}" '
                             f'data-dsn-event="item-web-open">{label}</a>')
                elif identifier:
                    label += ('<span>（現在のCSVに収録なし・原典記載の過去候補）</span>'
                              if catalog_yj_codes is not None
                              else '<span>（現在の収録状況は未確認）</span>')
                product_scope = product.get("scope") or product.get("manufacturer_candidate_scope")
                if product_scope:
                    label += f'<span>｜対象規格・包装：{esc(product_scope)}</span>'
                if product.get("product_kind") == "medical_device":
                    label += ('<span>｜医療機器'
                              + (f'（{esc(product["source_class"])}）' if product.get("source_class") else "") + '</span>')
                products.append(f'<li>{label}</li>')
            caution = "".join(f'<li>{esc(value)}</li>' for value in group.get("cautions", []))
            candidate_group = ('<div class="notice-alternatives">'
                          + (f'<p>対象の適応：{esc(group["indication"])}</p>' if group.get("indication") else "")
                          + (f'<p>{esc(group["type"])}</p>' if group.get("type") else "")
                          + (f'<ul>{"".join(products)}</ul>' if products else "")
                          + (f'<p>メーカーの候補案内：{esc(group["no_alternative_statement"])}</p>' if group.get("no_alternative_statement") else "")
                          + (f'<ul>{caution}</ul>' if caution else "") + '</div>')
            if group.get("source_url") == notice["url"]:
                sourced_groups.append(candidate_group)
            else:
                groups.append(candidate_group)
        if sourced_groups:
            anchor = ""
            if link_first_alternatives and not warning and bulletins is not None and not manufacturer_notice_needs_review(notice, bulletins):
                anchor = ' id="trialAlternatives"'
                link_first_alternatives = False
            parts.append(f'<h4{anchor}>代替候補（メーカー資料）</h4>'
                         '<p><strong>この情報だけでは切替可否を判断できません。</strong> '
                         f'<a href="{esc(notice["url"])}" target="_blank" rel="noopener" '
                         'data-dsn-event="official-source-open">代替候補の原典を確認</a></p>'
                         + "".join(sourced_groups))
        if groups:
            parts.append('<h4>メーカーが示す参考候補</h4>' + "".join(groups)
                         + '<p>候補の在庫・納入可否は未確認です。医薬品の使用・変更は医師・薬剤師が処方元と確認してください。</p>')
        notes = notice.get("cautions", [])
        if sawai:
            notes = ["販売継続は2023年5月の案内時点の情報です。現在の包装別の出荷状況はこの資料では確認できません。"]
        if timing_kind:
            notes = [value.replace("在庫消尽時期は資料発表時点", "記載の時期は資料発表時点") for value in notes]
        cautions = "".join(f'<li>{esc(value)}</li>' for value in notes)
        if cautions:
            parts.append(f'<ul>{cautions}</ul>')
        if notice.get("collection_mode") == "manual" and notice.get("source_index_url"):
            index_url = urlsplit(notice["source_index_url"])
            if (index_url.scheme == "https" and index_url.hostname == urlsplit(notice["url"]).hostname
                    and not index_url.username and not index_url.password):
                listing = "学会の掲載ページを開く" if society_listing(notice) else "メーカー公式一覧からこの案内を開く"
                parts.append(f'<p><a href="{esc(notice["source_index_url"])}" target="_blank" rel="noopener" '
                             f'data-dsn-event="official-source-open">{listing}</a></p>')
        heading_scope = ""
        if (notice.get("event_type") == "discontinued" and bulletins is not None
                and not manufacturer_notice_needs_review(notice, bulletins)):
            scope = SAWAI_PARTIAL_END_LABEL if sawai else discontinuation_heading_scope(inquiry_item.action_target(notice, target))
            heading_scope = f'<span class="notice-heading-scope">{esc(scope)}</span>'
        card = (f'<article class="supp supp-notice" data-notice-id="{esc(notice["id"])}" '
                f'data-source-sha256="{esc(notice["sha256"])}"><h3>{esc(title)}{heading_scope}</h3>'
                + "".join(parts) + '</article>')
        if notice["id"] in previous_ids:
            if notice["id"] in answers.MONILAC_HISTORY or notice["id"] in reviewed_history:
                card = f'<div data-nosnippet>{card}</div>'
            card = (f'<details><summary>過去の案内（{esc(notice_date_label(notice["announced_at"]))}）'
                    f'　{esc(title)}</summary>{card}</details>')
        cards.append(card)
    caution = (f'<p class="supp-warning">自動収集の確認注意：{esc(warning)}。原文を再確認してください。</p>'
               if warning else "")
    heading = ("確認済みメーカー案内" if any(not match["source_changed"] and (
        not is_inquiry_row(row) or not manufacturer_notice_needs_review(match["notice"], bulletins)) for match in matches)
               else "メーカー案内の原典再確認")
    return ('<section class="manufacturer-notices" aria-labelledby="manufacturerNoticesTitle">'
            f'<h2 id="manufacturerNoticesTitle">{heading}</h2>'
            '<p>厚生労働省の現在の供給区分と分けて掲載しています。対象包装・販売経路・予定時期は原文でご確認ください。</p>'
            + caution + "".join(cards) + '</section>')


def supplemental_matches(row: dict, item: dict = None) -> bool:
    """YJキーに加え商品名・メーカーも一致した補足情報だけを表示する。"""
    if not item or normalized_text(item.get("product_name")) != normalized_text(row.get("商品名")):
        return False
    return row_maker_matches(row, supplemental_maker(item))


def discrepancy_matches(row: dict, item: dict = None) -> bool:
    if (not item
            or normalized_text(item.get("product_name")) != normalized_text(row.get("商品名"))):
        return False
    official = item.get("official")
    manufacturer = item.get("manufacturer")
    if (not isinstance(official, dict) or not isinstance(manufacturer, dict)
            or not row_maker_matches(row, manufacturer.get("maker"))):
        return False
    expected_status = map_status(row.get("供給状況") or "")
    expected_label = STATUSES[expected_status]["label"]
    expected_date = official_row_date(row)
    official_date = iso_publication_date(official.get("updated_at"))
    label = str(official.get("label") or "")
    label_matches = label == expected_label or (
        expected_status == "limited" and label.startswith("限定出荷"))
    return (official.get("status") == expected_status
            and label_matches
            and bool(expected_date and official_date == expected_date))


def should_generate(row: dict, key: str, existing: set[str],
                    lifecycle_products: dict, discrepancy_products: dict,
                    recent_recovery_keys: set = frozenset(), manufacturer_notices=(), package_note="") -> bool:
    return (map_status(row.get("供給状況") or "") != "ok"
            or is_delist(row)
            or supplemental_matches(row, lifecycle_products.get(key))
            or discrepancy_matches(row, discrepancy_products.get(key))
            or bool(matching_manufacturer_notices(row, manufacturer_notices))
            or (key == row.get("YJコード") and daiphen_packages.matches(row))
            or key in recent_recovery_keys
            or bool(package_note)
            or (key == tavneos_item.KEY and tavneos_item.matches(row))
            or (key == xofluza_item.KEY and xofluza_item.matches(row))
            or key in existing)


def lifecycle_verification_is_recent(lifecycle: dict, reference_date: str) -> bool:
    if (lifecycle or {}).get("source_changed"):
        return False
    verified = iso_publication_date((lifecycle or {}).get("verified_at"))
    reference = iso_publication_date(reference_date)
    if not verified or not reference:
        return False
    age = (date.fromisoformat(reference) - date.fromisoformat(verified)).days
    return 0 <= age < 7


def lifecycle_discontinuation_label(lifecycle: dict, current: bool) -> str:
    source_title = unicodedata.normalize("NFKC", str(lifecycle.get("source_title") or ""))
    manufacturing = re.search(r"製造販売中止|製造中止", source_title)
    kind = manufacturing[0] if manufacturing else "販売中止"
    return f"{kind}の案内あり" if current else f"{kind}案内あり（要原文確認）"


def reviewed_scope_rows(row, discrepancy, notices, bulletins):
    """確認済みの同じ原文がある場合は、見出しの自動判定を包装別の記載に置き換える。"""
    if not discrepancy or (discrepancy.get("evidence") or {}).get("verified_target_source") != "manufacturer_notices":
        return []
    linked = discrepancy.get("manufacturer") or {}
    if linked.get("scope") != "package" or not bulletins or bulletins.get("status") not in ("ok", "partial"):
        return []
    matches = matching_manufacturer_notices(row, notices, bulletins)
    if len(matches) != 1:
        return []
    match = matches[0]
    n, target = match["notice"], match["target"]
    if (not n.get("url") or n["url"] != linked.get("url") or n.get("maker") != linked.get("maker")
            or n.get("listed_at") != linked.get("announced_at") or not iso_publication_date(n.get("listed_at"))
            or match["source_changed"] or manufacturer_notice_needs_review(n, bulletins)
            or target.get("scope") not in {"package", "seller_route_and_package"}
            or (target.get("seller") and target["seller"] != row.get("販売メーカー"))):
        return []
    packs = target.get("packages", [])
    if not all(p.get("package") and valid_package_supply(p.get("supply")) and p["supply"].get("status_text")
               for p in packs):
        return []
    return [(p["package"], p["supply"]["status_text"]) for p in packs]


def supplemental_labels(row: dict, lifecycle=None, discrepancy=None,
                        reference_date="", trusted=True) -> list:
    """検索・共有・一覧にも出す、検証済みメーカー補足ラベルを返す。"""
    labels = []
    if supplemental_matches(row, lifecycle):
        lifecycle_current = trusted and lifecycle_verification_is_recent(
            lifecycle, reference_date)
        labels.append("メーカー原典更新・再確認待ち" if lifecycle.get("source_changed")
                      else f"メーカー：{lifecycle_discontinuation_label(lifecycle, lifecycle_current)}")
    if discrepancy_matches(row, discrepancy):
        manufacturer = discrepancy.get("manufacturer") or {}
        high = (trusted and discrepancy.get("confidence") == "high"
                and manufacturer.get("scope") == "product")
        label = (manufacturer.get("label") or "").strip()
        labels.append(f"メーカー：{label}" if high and label
                      else "メーカー案内あり（要原文確認）")
    return list(dict.fromkeys(labels))


def lifecycle_end_details(lifecycle: dict) -> str:
    """終了予定を現在の案内と結びつけ、日付・条件・確認日を分けて示す。"""
    if lifecycle.get("source_changed"):
        return ""
    source = lifecycle.get("supply_end_source_url")
    matches = not source or source == lifecycle.get("source_url")
    expected = lifecycle.get("supply_end_expected") if matches else None
    note = lifecycle.get("supply_end_note") if matches else None
    packages = lifecycle.get("supply_end_packages") if matches else None
    checked = lifecycle.get("supply_end_verified_at") if matches else None
    parts = [f'<span>終了予定時期：{esc(expected) if expected else "日付の収録なし（メーカー原文で確認）"}</span>']
    if note:
        parts.append(f'<span>原典の条件・表現：{esc(note)}</span>')
    if isinstance(packages, list) and packages:
        parts.append(f'<span>対象包装（原典）：{esc("／".join(str(value) for value in packages))}</span>')
    if checked:
        parts.append(f'<span>終了予定の原文確認日：{esc(checked)}</span>')
    return '<div class="end-details">' + "".join(parts) + '</div>'


def supplemental_bucket(entry: dict) -> str:
    """同じ品目を重複掲載せず、他の掲載理由は品目内に併記する。"""
    if (entry.get("lifecycle") and not entry["lifecycle"].get("source_changed")) or entry.get("status") == "ended":
        return "sales-notices"
    if entry.get("delist"):
        return "delisting"
    return "maker-notices"


def supplemental_entry_html(entry: dict) -> str:
    parts = []
    lifecycle = entry.get("lifecycle") or {}
    if lifecycle.get("source_changed"):
        parts.append('<span class="reason-tag">メーカー原典更新・再確認待ち</span>')
        parts.append('<span>原典の内容変更を検出しました。以前の販売中止予定・終了日・条件・対象包装は再確認待ちです。</span>')
        source_url = str(lifecycle.get("source_url") or "")
        if source_url.startswith("https://"):
            parts.append(f'<span><a href="{esc(source_url)}" target="_blank" rel="noopener" '
                         f'data-dsn-event="official-source-open">更新されたメーカー原典を確認</a></span>')
        parts.append(f'<span>前回収録の案内：{esc(lifecycle.get("source_title") or "メーカー案内")}｜'
                     f'前回の公表年月日：{esc(lifecycle.get("announced_at") or "確認できません")}｜'
                     f'前回の原文確認日：{esc(lifecycle.get("verified_at") or "確認できません")}</span>')
    elif lifecycle:
        parts.append('<span class="reason-tag">メーカーの販売中止案内</span>')
        parts.append(lifecycle_end_details(lifecycle))
        source_url = str(lifecycle.get("source_url") or "")
        source_title = lifecycle.get("source_title") or "メーカーの中止案内"
        if source_url.startswith("https://"):
            parts.append(f'<span><a href="{esc(source_url)}" target="_blank" rel="noopener" '
                         f'data-dsn-event="official-source-open">{esc(source_title)}（メーカー原文）</a></span>')
        parts.append(f'<span>案内公表：{esc(lifecycle.get("announced_at") or "確認できません")}｜'
                     f'案内の最終確認：{esc(lifecycle.get("verified_at") or "確認できません")}</span>')
        if not entry.get("lifecycle_current"):
            parts.append('<span>案内の確認状態が完全でない、確認日が古い、または確認日を取得できません。現在の扱いは必ず原文で再確認してください。</span>')
    elif entry.get("status") == "ended":
        parts.append('<span class="reason-tag">厚労省の公表区分：販売中止</span>')
    if entry.get("delist_volume"):
        parts.append('<span class="reason-tag">厚労省：薬価削除予定</span>')
    elif entry.get("delist") and not entry.get("transition_deadline"):
        parts.append('<span class="reason-tag">薬価削除予定・経過措置の収録あり</span>')
    if entry.get("transition_deadline"):
        parts.append(f'<span>経過措置期限（厚労省）：{esc(entry["transition_deadline"])}</span>')
    if entry.get("delist"):
        parts.append('<span>薬価に関する情報は、販売・製造の終了や終了日を示すものではありません。</span>')
    discrepancy = entry.get("discrepancy") or {}
    if discrepancy:
        maker = discrepancy.get("manufacturer") or {}
        parts.append(f'<span class="reason-tag">メーカー補足：{esc(maker.get("label") or "案内あり")}</span>')
        source_url = str(maker.get("source_url") or maker.get("url") or "")
        if source_url.startswith("https://"):
            parts.append(f'<span><a href="{esc(source_url)}" target="_blank" rel="noopener" '
                         f'data-dsn-event="official-source-open">メーカー補足の原文</a></span>')
        parts.append(f'<span>案内公表：{esc(maker.get("announced_at") or "確認できません")}｜'
                     f'メーカー補足の確認：{esc(entry.get("supplemental_checked") or "確認できません")}</span>')
        if entry.get("supplemental_warning"):
            parts.append(f'<span>確認注意：{esc(entry["supplemental_warning"])}</span>')
    for match in entry.get("manufacturer_notices", []):
        notice, target = match["notice"], match["target"]
        title = target.get("display_title") or notice["title"]
        if match.get("source_changed"):
            parts.append('<span class="reason-tag">メーカー原典更新・再確認待ち</span>')
            parts.append(f'<span>前回登録：{esc(title)}｜原文確認日：{esc(iso_publication_date(notice["verified_at"]))}</span>')
            parts.append('<span>原典の内容変更を検出しました。以前の理由・参考候補は再確認待ちです。</span>')
            parts.append(f'<span><a href="{esc(notice["url"])}" target="_blank" rel="noopener" '
                         'data-dsn-event="official-source-open">更新されたメーカー原典を確認</a></span>')
            continue
        parts.append('<span class="reason-tag">確認済みメーカー案内</span>')
        scope = manufacturer_notice_scope_text(target)
        if notice.get("id") == tavneos_item.RECALL_ID:
            scope = f'回収対象：{target["packages"][0]["package"]}｜{notice["recall_scope"]}'
        if is_mixed_sawai_notice(match):
            scope = SAWAI_PARTIAL_END_SCOPE if is_sawai_partial_end(match) else "対象包装は再確認待ち"
        parts.append(f'<span>{esc(scope)}</span>')
        parts.append(f'<span><a href="{esc(notice["url"])}" target="_blank" rel="noopener" '
                     f'data-dsn-event="official-source-open">{esc(title)}（メーカー原文）</a></span>')
        parts.append(f'<span>原典の案内年月日：{esc(notice["announced_at"])}｜'
                     f'原文確認日：{esc(iso_publication_date(notice["verified_at"]))}</span>')
        if notice.get("id") == tavneos_item.RECALL_ID:
            parts.append('<span>回収期限と医療機関等の返品手順は品目ページとメーカー原文でご確認ください。</span>')
            continue
        if notice.get("event_type") == "resumption_planned":
            parts.append('<span>再開予定の案内です。再開の実施日は確認できていません。</span>')
        parts.append('<span>理由・参考候補の対象適応と条件は品目ページとメーカー原文を確認してください。</span>')
    return "".join(parts)


def iso_publication_date(value: str) -> str:
    match = re.search(r"(\d{4})[年/.-](\d{1,2})[月/.-](\d{1,2})日?", str(value or ""))
    if not match:
        return ""
    return f"{match.group(1)}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"


def official_row_date(row: dict) -> str:
    """厚労省の品目行で確認できる最新日を返す。

    供給差異builderと同じく、一般更新日とステータス更新日の新しい方を使う。
    """
    dates = [iso_publication_date(row.get(field))
             for field in ("更新日", "ステータス更新日")]
    valid = [value for value in dates if value]
    return max(valid) if valid else ""


def latest_publication_date(row: dict, lifecycle=None, discrepancy=None) -> str:
    """品目行または検証済みメーカー案内のうち、最も新しい公表日を返す。"""
    dates = [official_row_date(row)]
    if supplemental_matches(row, lifecycle):
        dates.append(iso_publication_date(lifecycle.get("announced_at")))
    if discrepancy_matches(row, discrepancy):
        dates.append(iso_publication_date((discrepancy.get("manufacturer") or {}).get("announced_at")))
    valid = [date for date in dates if date]
    return max(valid) if valid else ""


def exact_target_topic_index(site: Path) -> dict:
    """記事に明記した完全一致YJのみ。名称検索や代替候補は対象にしない。"""
    try:
        doc = json.loads((site / "industry_topics.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict) or not isinstance(doc.get("topics"), list):
        return {}
    result = {}
    for topic in doc["topics"]:
        if not isinstance(topic, dict):
            continue
        slug, title = topic.get("slug"), topic.get("title")
        targets = topic.get("target_queries")
        if (not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug)
                or not isinstance(title, str) or not title.strip() or not isinstance(targets, list)
                or not (site / "topics" / f"{slug}.html").is_file()):
            continue
        for target in set(x for x in targets if isinstance(x, str) and FORMAL_YJ_RE.fullmatch(x)):
            result.setdefault(target, []).append({"slug": slug, "title": title.strip(),
                                                   "date": iso_publication_date(topic.get("date"))})
    return result


def related_topics_html(topics) -> str:
    if not topics:
        return ""
    links = "".join(f'<li><a href="../topics/{esc(t["slug"])}.html">{esc(t["title"])}</a>'
                    f'（サイト掲載日：{esc(t["date"] or "確認できません")}）</li>' for t in topics)
    return ('<section aria-labelledby="relatedTopicTitle"><h2 id="relatedTopicTitle">この品目に関する過去の案内</h2>'
            '<p class="sib-note">記事は掲載時点の情報です。現在の供給区分や包装別の在庫は別途ご確認ください。</p>'
            f'<ul>{links}</ul></section>')


def featured_item_links(site, rows, generated_keys):
    """公開品目のうち、比較ページの対象として一意に照合できた品目に限る。"""
    path = site / "featured_products.json"
    products = load_required_json(path, "注目製品").get("products", []) if path.is_file() else []
    products = [p for p in products if p["slug"] not in STRENGTH_SLUGS]
    dedicated = {slug for slug, _ in PRODUCT_SUPPLY_LINKS.values()} | {"invega", "teramuro", "caduet"}
    indexed = [(unicodedata.normalize("NFKC", row.get("商品名") or "").lower(), row) for row in rows]
    links = {}
    ambiguous = set()
    seen = set()
    for row in rows:
        key = item_key(row)
        if key in seen:
            ambiguous.add(key)
        seen.add(key)
    for product in [*products, *STRENGTH_PRODUCTS]:
        slug = product["slug"]
        if slug in dedicated or not re.fullmatch(r"[a-z0-9-]+", slug):
            continue
        if slug in STRENGTH_SLUGS:
            # 規格別ページは品目ページに続いて同じ照合条件で生成される。
            matched = strength_rows(product, rows)
        else:
            terms = unicodedata.normalize("NFKC", product.get("query") or "").lower().split()
            if not terms or not (site / "products" / f"{slug}.html").is_file():
                continue
            matched = [row for name, row in indexed if all(term in name for term in terms)]
        if not matching_product(product, matched):
            continue
        link = product_link(product, matched)
        for row in matched:
            key = (row.get("YJコード") or "").strip()
            if key not in generated_keys or not FORMAL_YJ_RE.fullmatch(key) or key in PRODUCT_SUPPLY_LINKS:
                continue
            if key in links:
                ambiguous.add(key)
            links[key] = link
    return {key: link for key, link in links.items() if key not in ambiguous}


def item_page_lastmod(row: dict, lifecycle=None, discrepancy=None, manufacturer_notices=(), manufacturer_bulletins=None, related_topics=(), *, comparison_link=None, package_review=False, pair_edited="") -> str:
    """品目データまたは静的ページテンプレートの実質改訂日の新しい方。"""
    lifecycle = lifecycle_for_display(lifecycle, manufacturer_notices, manufacturer_bulletins)
    dates = [ITEM_PAGE_TEMPLATE_LASTMOD,
             latest_publication_date(row, lifecycle, discrepancy)]
    if tavneos_item.matches(row):
        dates.append(tavneos_item.EDITED)
    if xofluza_item.matches(row):
        dates.append(xofluza_item.PAGE_EDITED)
    if package_review:
        dates.append(pack_view.EDITED)
    if is_inquiry_row(row):
        dates.append(inquiry_item.EDITED)
    if pair_edited and item_key(row) in levo_pair.KEYS:
        dates.append(pair_edited)
    if item_key(row) in {LAGNOS_NF_KEY, answers.MONILAC}:
        dates.append("2026-12-28")  # ゼリーとシロップの比較を分離
    if daiphen_packages.matches(row):
        dates.append(daiphen_packages.EDITED)
    if item_key(row) in focus.PACKAGE_KEYS:
        dates.append(focus.PACKAGE_EDITED)
    if item_key(row) in focus.REVIEWS:
        dates.append(focus.EDITED)
    if item_key(row) in answers.ANSWERS:
        dates.append("2026-12-22" if item_key(row) in answers.DEC22_REVIEWS else answers.EDITED)
    if item_key(row) == answers.PEKIRON:
        dates.append("2026-12-26")  # ページの改訂日。6月の案内の掲載日とは区別。
    if item_key(row) in answers.PACK_COMPARISONS:
        dates.append(answers.PACK_EDITED)
    if comparison_link:
        dates.append(comparison_edit_date(comparison_link[0]) if comparison_link[0] in STRENGTH_SLUGS else NAVIGATION_EDIT_DATE)
    if strict_status(row.get("供給状況")) == "limited":
        if is_invega_item(row):
            dates.append("2026-12-19")  # 品目の出荷量・成分ページと包装別の停止予定を明示
        dates.append("2026-11-18")  # 限定出荷の正式ページに供給概要・原文・規格比較を導入
    if related_topics:
        dates.append("2026-11-04")  # 品目別の関連記事導線を追加した日
        dates.extend(topic["date"] for topic in related_topics if topic.get("date"))
    if item_key(row) in PACKAGE_LANDING_KEYS:
        dates.append(PACKAGE_LANDING_UPDATED_AT)
    if item_key(row) == DUPHASTON_KEY:
        dates.append("2026-12-01")  # 原表の包装別注記と電子添文を照合して個別ページを公開
    if item_key(row) in PACKAGE_OVERVIEW_KEYS:
        dates.append("2026-11-21")  # 包装別の案内を品目ページの冒頭へ
    if item_key(row) in LIMITED_REASON_KEYS | BONZOL_KEYS | {ZICTOR_KEY, ZESTAC_KEY}:
        dates.append("2026-11-22")
    if is_delist(row) or supplemental_matches(row, lifecycle):
        dates.append(SUPPLEMENTAL_TEMPLATE_LASTMOD)
    if (supplemental_matches(row, lifecycle) and not lifecycle.get("source_changed")
            and lifecycle.get("supply_end_source_url") == lifecycle.get("source_url")):
        dates.append(iso_publication_date(lifecycle.get("supply_end_verified_at")))
    for match in matching_manufacturer_notices(row, manufacturer_notices):
        notice = match["notice"]
        dates.append(MANUFACTURER_NOTICE_TEMPLATE_LASTMOD)
        # 原典が月単位なら架空の発表日を作らない。手動確認済み内容の改訂日を使う。
        # 日次の自動取得日は含めないため、同じ原典を取得し直しただけでは進まない。
        dates.append(iso_publication_date(notice.get("announced_at")))
        dates.append(iso_publication_date(notice.get("content_updated_at") or notice.get("verified_at")))
    return max(value for value in dates if value)


def supplemental_context(health: dict, discrepancy_document: dict,
                         dataset_date: str) -> dict:
    """メーカー補足の確認状態を返す。

    補足元の一時障害や確認日の古さで厚労省CSVの更新まで止めない。補足の
    断定表示だけを止め、静的ページは公式区分を最新に保ったまま生成する。
    JSON自体の欠落・破損はload_required_json側で引き続き生成失敗にする。
    """
    sources = health.get("sources")
    checked = iso_publication_date(health.get("checked"))
    source = discrepancy_document.get("source")
    warnings = []
    last_attempt = health.get("last_attempt")
    if isinstance(last_attempt, dict) and last_attempt.get("status") != "success":
        attempted = iso_publication_date(last_attempt.get("checked")) or "日付不明"
        attempted_sources = last_attempt.get("sources")
        failed_sources = [str(item.get("maker") or COLLECTION_SOURCE_LABELS.get(item.get("source")) or "名称未確認の収集元")
                          for item in (attempted_sources if isinstance(attempted_sources, list) else [])
                          if isinstance(item, dict) and item.get("ok") is not True]
        warnings.append(f"最新のメーカー自動収集（{attempted}）は全収集元の確認が完了していません"
                        + ("：" + "／".join(failed_sources) if failed_sources else ""))
    if (not isinstance(sources, list) or not sources
            or any(not isinstance(item, dict) or item.get("ok") is not True
                   for item in sources)):
        warnings.append("メーカー収集元の健全性確認が完了していません")
    if not checked:
        warnings.append("メーカー補足情報の確認日を取得できません")
    if not isinstance(source, dict):
        warnings.append("供給差異データの参照情報を取得できません")
        source = {}
    mhlw_date = version_date({
        "note": source.get("mhlw_note", ""),
        "version": source.get("mhlw_version", ""),
    })
    manufacturer_date = iso_publication_date(source.get("manufacturer_checked_through"))
    if mhlw_date != dataset_date:
        warnings.append("供給差異データの厚労省参照日が公開データ基準日と一致しません")
    if not checked or manufacturer_date != checked:
        warnings.append("供給差異データとメーカー収集健全性の確認日が一致しません")
    if checked:
        age = (date.fromisoformat(dataset_date) - date.fromisoformat(checked)).days
        if age < 0 or age >= 7:
            warnings.append("メーカー補足情報の確認日が7日以上前です")
    return {
        "checked": checked,
        "trusted": not warnings,
        "warning": "。".join(dict.fromkeys(warnings)),
    }


def reconcile_existing_pages(out: Path, current_keys: set) -> tuple:
    """CSVから消えた旧ページを削除し、古い供給区分を現行情報に見せない。"""
    reserved = {"index"} | ITEM_HUB_SLUGS
    existing = {path.stem for path in out.glob("*.html") if path.stem not in reserved}
    stale = existing - current_keys
    for key in sorted(stale):
        (out / f"{key}.html").unlink()
    return existing - stale, stale


def build_item_identities(targets: dict, catalog: dict = None) -> dict:
    """全収載品の同名関係を基準に、title・H1・関連リンクを一意にする。"""
    rows = (catalog if catalog is not None
            else {key: row for key, (row, _) in targets.items()})
    groups = {}
    for key, row in rows.items():
        groups.setdefault(normalized_text(row.get("商品名")), []).append((key, row))

    identities = {}
    for group in groups.values():
        if len(group) == 1:
            key, row = group[0]
            identities[key] = {
                "display_name": (row.get("商品名") or "").strip(),
                "title_qualifier": "",
            }
            continue

        first_pass = {}
        for key, row in group:
            spec = (row.get("規格") or "").strip()
            maker = (row.get("販売メーカー") or row.get("製造メーカー") or "").strip()
            first_pass[key] = spec or maker or key

        counts = {}
        for value in first_pass.values():
            counts[normalized_text(value)] = counts.get(normalized_text(value), 0) + 1

        second_pass = {}
        for key, row in group:
            qualifier = first_pass[key]
            if counts[normalized_text(qualifier)] > 1:
                parts = list(dict.fromkeys(filter(None, [
                    (row.get("規格") or "").strip(),
                    (row.get("販売メーカー") or row.get("製造メーカー") or "").strip(),
                ])))
                qualifier = "／".join(parts) or key
            second_pass[key] = qualifier

        second_counts = {}
        for value in second_pass.values():
            second_counts[normalized_text(value)] = second_counts.get(normalized_text(value), 0) + 1
        for key, row in group:
            qualifier = second_pass[key]
            if second_counts[normalized_text(qualifier)] > 1:
                qualifier = f"{qualifier}／YJ {key}"
            name = (row.get("商品名") or "").strip()
            identities[key] = {
                "display_name": f"{name}（{qualifier}）",
                "title_qualifier": qualifier,
            }
    return identities


def latest_changes_by_key(events: list, by_key: dict) -> dict:
    """変更履歴をYJ優先で現行CSVへ安全に照合し、品目ごとの最新変更だけを返す。"""
    exact = {}
    for key, row in by_key.items():
        yj = str(row.get("YJコード") or "").strip()
        name = str(row.get("商品名") or "").strip()
        if FORMAL_YJ_RE.fullmatch(yj):
            exact[(yj, name)] = key
    latest = {}
    conflicted = set()
    for event in events:
        event_yj = str(event.get("yj") or "").strip()
        event_name = str(event.get("name") or "").strip()
        key = exact.get((event_yj, event_name), "")
        if not key:
            continue
        event_date = iso_publication_date(event.get("date"))
        if key in latest and event_date == latest[key]["iso_date"]:
            if (event.get("from"), event.get("to")) != (
                    latest[key].get("from"), latest[key].get("to")):
                conflicted.add(key)
            continue
        if key not in latest or event_date > latest[key]["iso_date"]:
            latest[key] = {**event, "iso_date": event_date}
    for key in conflicted:
        latest.pop(key, None)
    return latest


def recent_recovery_keys(latest_changes: dict, by_key: dict,
                         dataset_date: str, days: int = 30) -> set:
    """限定出荷・供給停止から通常出荷へ戻り、現在も通常出荷の品目。"""
    reference = date.fromisoformat(dataset_date)
    recovered = set()
    for key, change in latest_changes.items():
        change_date = date.fromisoformat(change["iso_date"])
        age = (reference - change_date).days
        if (0 <= age <= days
                and strict_status(change.get("from")) in {"limited", "stopped"}
                and strict_status(change.get("to")) == "ok"
                and strict_status((by_key.get(key) or {}).get("供給状況")) == "ok"):
            recovered.add(key)
    return recovered


def recent_restriction_keys(latest_changes: dict, by_key: dict,
                            dataset_date: str, days: int = 30) -> set:
    """直近に限定出荷・供給停止へ変わり、現在も同じ公表区分にある品目。"""
    reference = date.fromisoformat(dataset_date)
    restricted = set()
    for key, change in latest_changes.items():
        change_date = date.fromisoformat(change["iso_date"])
        age = (reference - change_date).days
        changed_to = strict_status(change.get("to"))
        current = strict_status((by_key.get(key) or {}).get("供給状況"))
        if (0 <= age <= days
                and changed_to in {"limited", "stopped"}
                and current == changed_to
                and strict_status(change.get("from")) != changed_to):
            restricted.add(key)
    return restricted


def verified_transitions(rows, latest_changes, dataset_date):
    """原表の品目区分と一致した直近の変更。実施日や包装別の状況には転用しない。"""
    from collections import Counter
    counts = Counter(item_key(row) for row in rows)
    reference = date.fromisoformat(dataset_date)
    result = {}
    for row in rows:
        key = item_key(row)
        event = latest_changes.get(key)
        if not event or counts[key] != 1 or event["to"] != row.get("供給状況"):
            continue
        before, after = (STRENGTH_STATUS.get(event[k]) for k in ("from", "to"))
        day = event["iso_date"]
        if not before or not after or before == after or not 0 <= (reference - date.fromisoformat(day)).days <= 30:
            continue
        result[key] = (day, STATUSES[before]["label"], STATUSES[after]["label"])
    return result


def transition_html(change):
    if not change:
        return ""
    day, previous, current = change
    return (f'<span class="recent-transition"><strong>{esc(previous)} → {esc(current)}</strong> '
            f'<span><time datetime="{esc(day)}">{esc(day)}</time> 検知</span></span>')


def item_hub_slugs(entry: dict, dataset_date: str) -> list:
    """現在区分と検証済み履歴だけから、品目が属する状態別ハブを返す。"""
    slugs = []
    if entry.get("status") == "limited":
        slugs.append("limited")
    if entry.get("status") == "stopped":
        slugs.append("stopped")
    if (entry.get("status") == "ended" or entry.get("delist")
            or entry.get("supplements")):
        slugs.append("supplemental")

    if entry.get("status") == "ok" and entry.get("recent_recovery"):
        slugs.append("resumed")
    if (entry.get("status") in {"limited", "stopped"}
            and entry.get("recent_restriction")):
        slugs.append("recent-restrictions")
    return slugs


def page_title(name: str, status_label: str, supplements: list,
               qualifier: str = "", manufacturer_hint: str = "", priority_notice: str = "") -> str:
    """検索結果で意味を保ちつつ、HTMLの推奨70文字以内へ収める。"""
    suffix = "｜医薬品供給ナビ"
    search_status_label = ("限定出荷（出荷調整）"
                           if status_label == "限定出荷" else status_label)
    qualified_name = f"{name}（{qualifier}）" if qualifier else name
    notice_hint = manufacturer_hint or ("メーカー補足あり" if supplements else "")
    candidates = [
        (f"{qualified_name}の供給状況｜厚労省：{search_status_label}"
         + ("｜" + notice_hint if notice_hint else "") + suffix),
        f"{qualified_name}の供給状況｜{search_status_label}{suffix}",
        f"{qualified_name}｜供給状況{suffix}",
    ]
    if priority_notice:
        candidates[:0] = [
            f"{qualified_name}｜{priority_notice}｜厚労省：{search_status_label}{suffix}",
            f"{qualified_name}｜{priority_notice}｜{search_status_label}{suffix}",
            f"{qualified_name}｜{priority_notice}｜{search_status_label}",
            f"{qualified_name}｜{priority_notice}{suffix}",
            f"{qualified_name}｜{priority_notice}",
        ]
    for candidate in candidates:
        if len(candidate) <= 70:
            return candidate
    compact_qualifier = qualifier
    if len(compact_qualifier) > 24:
        digest = hashlib.sha1(normalized_text(qualifier).encode("utf-8")).hexdigest()[:8]
        compact_qualifier = f"{compact_qualifier[:14]}…{digest}"
    tail = (f"…（{compact_qualifier}）｜供給状況{suffix}" if compact_qualifier
            else f"…｜供給状況{suffix}")
    return name[:max(1, 70 - len(tail))] + tail


def packaged_discontinuation_metadata(row, notices, bulletins, lifecycle, trusted):
    """確認済みの対象包装に限り、検索用のタイトルと説明に中止案内を出す。"""
    if not trusted:
        return "", ""
    matches = sorted(matching_manufacturer_notices(row, notices, bulletins),
                     key=lambda match: match["notice"]["announced_at"], reverse=True)
    for match in matches:
        notice, target = match["notice"], match["target"]
        if (notice["event_type"] != "discontinued" or match["source_changed"]
                or manufacturer_notice_needs_review(notice, bulletins)):
            continue
        kind = re.search(r"(製造販売中止|製造中止|販売中止|販売終了)(?:の)?(予定)?",
                         unicodedata.normalize("NFKC", notice["title"]))
        if is_mixed_sawai_notice(match):
            if not is_sawai_partial_end(match) or bulletins is None:
                continue
            packages = ["PTP140錠"]
        else:
            packages = notice_package_names(inquiry_item.action_target(notice, target))
        if not kind or not packages:
            continue
        resumed = any(
            other["notice"]["event_type"] == "resumed"
            and other["notice"]["announced_at"] >= notice["announced_at"]
            and (not other["target"].get("seller") or other["target"].get("seller") == target.get("seller"))
            and (other["target"]["scope"] == "product"
                 or set(packages) & set(notice_package_names(other["target"])))
            for other in matches
        )
        if resumed:
            continue
        if is_mixed_sawai_notice(match):
            return SAWAI_PARTIAL_END_LABEL, "沢井製薬の2023年5月の案内で、" + SAWAI_PARTIAL_END_SCOPE
        if bulletins is not None:
            label = confirmed_end_label(target, notice)
            if label:
                return label, f'{notice["maker"]}の案内では{"・".join(packages)}は販売中止（在庫消尽済み）。他の包装はこの中止案内の対象外です'
            if towa_od_end(notice):
                return "在庫限りで販売中止（2026年10月案内）", "東和薬品の2026年10月の案内では在庫限りで販売中止。対象は" + "・".join(packages)
        action = kind[1] + (kind[2] or "の案内")
        route = (target.get("seller") or "指定の販売経路"
                 if target["scope"].startswith("seller_route") else "")
        scope = "・".join(dict.fromkeys(packages))
        if route:
            scope = f"{route}の{scope}"
        qualifier = "販売経路・包装別" if route else "包装別"
        day = notice_date_label(notice["announced_at"])
        return f"{action}（{qualifier}）", f"{day}付の{notice['maker']}の{action}。対象は{scope}"
    if (lifecycle and not lifecycle.get("source_changed") and lifecycle.get("supply_end_verified_at")
            and lifecycle.get("supply_end_source_url") == lifecycle.get("source_url")
            and lifecycle.get("supply_end_packages")):
        action = lifecycle_discontinuation_label(lifecycle, True).removesuffix("あり")
        scope = "・".join(lifecycle["supply_end_packages"])
        return f"{action}（包装別）", f"{lifecycle['maker']}の{action}。対象は{scope}"
    return "", ""


def category_pages(rows: list) -> dict:
    """薬効分類名→YJ先頭3桁。drugs-data の薬効分類別ページがある分類だけを返す。"""
    name_to_code, counts = {}, {}
    for row in rows:
        code, name = (row.get("YJコード") or "")[:3], (row.get("薬効分類") or "").strip()
        if code.isdigit() and name:
            name_to_code.setdefault(name, code)
    for row in rows:
        name = (row.get("薬効分類") or "").strip()
        if name in name_to_code:
            counts[name] = counts.get(name, 0) + 1
    return {name: code for name, code in name_to_code.items() if counts.get(name, 0) >= CATEGORY_MIN_ROWS}


def ingredient_pages(rows: list) -> dict:
    """一般名→成分別ページのslug。drugs-data の ingredient_groups と同じ条件・同じslugを返す。"""
    by_name = {}
    for row in rows:
        name = (row.get("一般名") or "").strip()
        if name:
            by_name.setdefault(name, []).append(row)
    slugs, used = {}, set()
    for name in sorted(by_name):
        group_rows = by_name[name]
        restricted = sum(map_status(row.get("供給状況") or "") in ("limited", "stopped") for row in group_rows)
        if not (len(group_rows) >= INGREDIENT_MIN_ROWS
                or (restricted and len(group_rows) >= INGREDIENT_MIN_ROWS_WITH_RESTRICTION)):
            continue
        codes = sorted((row.get("YJコード") or "").strip()[:7].lower() for row in group_rows
                       if re.fullmatch(r"[0-9a-z]{7}", (row.get("YJコード") or "").strip()[:7].lower()))
        base = codes[0] if codes else "x" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:6]
        slug = base if base not in used else f"{base}-{hashlib.sha1(name.encode('utf-8')).hexdigest()[:6]}"
        used.add(slug)
        slugs[name] = slug
    return slugs


def package_jan_markup(row, key):
    fields = {
        "yj": key,
        "name": row.get("商品名", ""),
        "maker": row.get("製造メーカー", ""),
        "seller": row.get("販売メーカー", ""),
        "spec": row.get("規格", ""),
    }
    attrs = "".join(f' data-{name}="{esc(value or "")}"' for name, value in fields.items())
    assets = ('<link rel="stylesheet" href="../package-jans.css">\n'
              '<script defer src="../package-jans.js"></script>')
    return assets, f'<dsn-package-jans{attrs} data-detail></dsn-package-jans>'


# 掲示板は全品目共通。リンクは入口の種類だけにし、品名・YJ・検索条件を渡さない。
BOARD_ENTRY_STYLE = """<style>
a[data-board-entry]{display:flex;align-items:center;flex-wrap:wrap;justify-content:space-between;gap:5px 12px;margin:16px 0;padding:11px 14px;border:1px solid #abc4fc;border-radius:10px;background:#eff5ff;color:#1747ab;font-size:15px;line-height:1.55;text-decoration:none;overflow-wrap:anywhere}
a[data-board-entry] strong{display:flex;align-items:center;gap:7px;color:inherit}
a[data-board-entry] svg{flex:none}
a[data-board-entry] small{display:block;color:#3f5579;font-size:13px;margin-top:3px}
a[data-board-entry]>b{font-size:14px;text-decoration:underline;text-underline-offset:3px}
a[data-board-entry]:focus-visible{outline:3px solid #2f63e8;outline-offset:3px}
a[data-board-entry]:hover{box-shadow:inset 0 0 0 1px currentColor}
@media(prefers-color-scheme:dark){a[data-board-entry]{background:#162f54;color:#c5dcff;border-color:#587db6}a[data-board-entry] small{color:#c9d8ed}}
@media print{a[data-board-entry]{display:none}}
</style>"""
BOARD_ENTRY = """<a href="../#board-{entry}" data-board-entry="{entry}">
<span><strong><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="M6 18H5a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3h14a3 3 0 0 1 3 3v9a3 3 0 0 1-3 3h-8l-5 4zM7 8h10M7 13h6"/></svg>医療従事者向け掲示板</strong>
<small>利用者の投稿<wbr>（公式情報ではありません）</small></span>
<b>欠品・出荷調整速報を開く <span aria-hidden="true">›</span></b>
</a>"""


WATCH_CONTROL = """<div class="watch-quick" hidden>
<button id="watchQuick" type="button" aria-pressed="false" aria-describedby="watchScope">☆ 監視に追加</button>
<a id="watchQuickLink" href="../#watchDashboard" hidden>監視リストへ</a>
</div><p id="watchQuickStatus" role="status" aria-atomic="true"></p>"""

WATCH_STYLE = """<style>
.watch-heading,.watch-quick:not([hidden]){display:flex;align-items:center;flex-wrap:wrap;gap:4px 10px}
.watch-heading{justify-content:space-between;margin-bottom:8px;overflow-wrap:anywhere}
.watch-heading .maker,.watch-heading h2{margin:0}
.watch-heading details.watch-purpose{flex-basis:100%;min-width:0;margin:0;padding:0;border:0;background:transparent;font-size:.875rem;line-height:1.55}
.watch-heading .watch-purpose summary{color:var(--winter-link,var(--blue));min-height:44px;align-content:center;cursor:pointer;font-weight:700;line-height:1.55}
.watch-heading .watch-purpose small{display:block;color:var(--winter-ink,var(--ink));font-size:inherit;text-wrap:pretty;border-left:3px solid #4f80f4;padding-inline-start:9px}
.watch-heading .watch-purpose summary:focus-visible{outline:3px solid currentColor;outline-offset:2px}
.watch-heading:has(.watch-quick[hidden],#watchQuick[aria-pressed=true]) .watch-purpose{display:none}
.mvc .watch-heading{--winter-ink:#142e55;--blue:#174db6;--ink:#142e55;--paper:#fff;--winter-edge:#a2b9e6;--tint:#edf3ff}
.watch-quick:not([hidden]){gap:4px 8px}
#watchQuick,.watch-quick a:not([hidden]),.watch-card a{display:inline-flex;align-items:center;min-height:44px;font:inherit;font-size:.875rem;font-weight:700;color:var(--blue);text-underline-offset:3px}
#watchQuick{cursor:pointer;line-height:1.4;border:1px solid var(--winter-search-edge,#7292d6);border-radius:999px;background:var(--tint,#edf3ff);padding:6px 12px}
#watchQuick[aria-pressed=true]{background:#2454bd;color:#fff;border-color:#2454bd}
#watchQuickStatus:empty{position:absolute}
#watchQuickStatus:not(:empty){flex-basis:100%;font-size:.875rem;color:var(--ink);margin:0}
.watch-quick:has(#watchQuick[aria-pressed=true])+#watchQuickStatus{color:var(--blue);font-weight:700}
:is(.watch-heading,.watch-card) :is(button,a):focus-visible{outline:3px solid var(--blue);outline-offset:3px}
</style>"""


def page_html(row, key, status, jst_today, siblings, generated_keys,
              lifecycle=None, discrepancy=None, dataset_date="", supplemental_checked_date="",
              supplemental_trusted=True, supplemental_warning="", title_qualifier="",
              hub_slugs=(), display_names=None, category_codes=None,
              ingredient_slugs=None, manufacturer_notices=(), catalog_yj_codes=None,
              manufacturer_bulletins=None, version_metadata=None, product_variants=(), related_topics=(),
              specification_comparison=None, share_card=item_share_cards.DEFAULT, zictor_listing=None,
              mhlw_source=None, has_package_jan=False, strength_choices=(), comparison_link=None,
              other_strengths=(), transition=None, package_item=None, comparison_25mg="", pair_edited=""):
    image_path, image_alt = share_card
    limited_layout = strict_status(row.get("供給状況")) == "limited"
    name = row["商品名"].strip()
    display_name = f"{name}（{title_qualifier}）" if title_qualifier else name
    tavneos = key == tavneos_item.KEY and tavneos_item.matches(row)
    xofluza = key == xofluza_item.KEY and xofluza_item.matches(row)
    if tavneos or xofluza:
        display_name = unicodedata.normalize("NFKC", display_name)
    maker = (row.get("販売メーカー") or row.get("製造メーカー") or "").strip()
    gen = (row.get("一般名") or "").strip()
    spec = (row.get("規格") or "").strip()
    search_qualifier = title_qualifier or spec
    if not title_qualifier and normalized_text(spec) in normalized_text(name):
        search_qualifier = ""
    search_name = f"{name}（{search_qualifier}）" if search_qualifier else name
    gas_spec_note = ('<p>表示の規格は厚労省の原表と異なる場合があり、容器の容量や充填量を示すとは限りません。'
                     '実際の容器・内容量は製造販売業者や納入先にご確認ください。</p>'
                     if gen in {"酸素", "液体酸素", "窒素", "液体窒素", "二酸化炭素"} else "")
    spec_difference = (specification_comparison or {}).get('differences', {}).get(key)
    spec_difference_html = ''
    if spec_difference and spec_difference.get('retained') == spec:
        source_value = spec_difference.get('source') or '原表に記載なし'
        source_date = specification_comparison['source_date']
        spec_difference_html = (f'<p>厚労省原表の規格単位（{esc(source_date)}）：{esc(source_value)}。'
                                'サイトの保持値と原表の記載が異なります。単位や容器の意味を確認してください。</p>')
    updated = (row.get("更新日") or "").replace("/", "-").strip()
    st = STATUSES[status]
    # 薬価削除予定は供給状況欄が「通常出荷」でも表示する。
    # LP側は同じ品目にバッジと注意書きを出しているので、ここで出さないと表示が食い違う
    delist = is_delist(row)
    delist_tag = ('<span class="tag delist">薬価削除予定</span>' if delist else "")
    delist_box = ('<div class="stbox delist-box">この品目は厚生労働省の公表データ上、'
                  '<strong>薬価削除予定の区分または経過措置期限</strong>が収録されています。'
                  '販売・製造の終了や終了日とは別の情報です。薬価の扱い・期限は厚生労働省、'
                  '販売予定はメーカー原文でそれぞれ確認してください。'
                  f'<a href="{DISCONTINUATION_GUIDE}">販売中止・製造中止・薬価削除の確認方法</a></div>' if delist else "")
    lifecycle = lifecycle_for_display(lifecycle, manufacturer_notices, manufacturer_bulletins)
    lifecycle_match = lifecycle if supplemental_matches(row, lifecycle) else None
    discrepancy_match = discrepancy if discrepancy_matches(row, discrepancy) else None
    scoped = reviewed_scope_rows(row, discrepancy_match, manufacturer_notices, manufacturer_bulletins) if supplemental_trusted else []
    discontinuation_labels = manufacturer_discontinuation_labels(
        row, manufacturer_notices, manufacturer_bulletins)
    if (key in BONZOL_KEYS or key == SAWAI_ROSUVA_OD5
            or any(n.get("id", "").startswith(("sawai-rosuvastatin-", "towa-candesartan-"))
                   for n in manufacturer_notices)) and discontinuation_labels and (
            not supplemental_trusted or manufacturer_bulletins is None):
        discontinuation_labels = ["メーカー：中止案内（要原文確認）"]
    shown_lifecycle = (lifecycle_match if not discontinuation_labels
                       or (lifecycle_match or {}).get("source_changed") else None)
    supplements = discontinuation_labels + supplemental_labels(
        row, shown_lifecycle, None if scoped else discrepancy_match, supplemental_checked_date, supplemental_trusted)
    if not discontinuation_labels:
        notice_label = manufacturer_notice_label(row, manufacturer_notices, manufacturer_bulletins)
        if notice_label:
            if is_inquiry_row(row) and all(m["source_changed"] or manufacturer_notice_needs_review(
                    m["notice"], manufacturer_bulletins) for m in matching_manufacturer_notices(
                        row, manufacturer_notices, manufacturer_bulletins)):
                notice_label = "メーカー原文の再確認待ち"
            supplements.append(notice_label)
    lifecycle_current = bool(supplemental_trusted and lifecycle_match
                             and lifecycle_verification_is_recent(
                                 lifecycle_match, supplemental_checked_date))
    supplemental_tags = "".join(
        f'<span class="tag supplemental{" discontinuation" if label in discontinuation_labels else ""}">{esc(label)}</span>'
        for label in supplements)
    discontinuation_style = ('.tag.discontinuation{white-space:normal;overflow-wrap:anywhere;'
                             'max-width:100%;margin-left:0}\n' if discontinuation_labels else "")
    if any("要原文確認" in label for label in supplements):
        discontinuation_style += ('@media(max-width:420px){.tag.supplemental{white-space:normal;'
                                  'overflow-wrap:anywhere;max-width:calc(100% - 8px)}}\n')
    supplemental_checked = ""
    if supplements:
        supplemental_checked = (f'<p class="supp-checked">メーカー補足情報の確認日：'
                                f'{esc(supplemental_checked_date or "確認できません")}</p>')
        if supplemental_warning:
            supplemental_checked += (f'<p class="supp-warning" role="status">'
                                     f'補足情報の確認注意：{esc(supplemental_warning)}。'
                                     'メーカー原文を再確認してください。</p>')
    # ページ内に「生成日」を書かない。書くと供給状況が何も変わっていない日でも
    # 全ページのHTMLが差し替わり、drugs-data に毎日2,000件規模の無意味なコミットが
    # 積まれてしまう（履歴から「実際に何が変わったか」が読めなくなる）
    # noJSでも原典日と取込日を区別できるよう、生成時に渡されたversionだけを表示する。
    # 原典日・取込日の変化だけを品目のdateModified/lastmodへ混ぜない。
    # 表示構造・照合処理の実質改訂日は、固定のテンプレート日で別に管理する。
    dataset_context = dataset_dates_html(dataset_date, version_metadata)
    reference_metadata = version_metadata if isinstance(version_metadata, dict) else {}
    reference_version = reference_metadata.get("version")
    reference_version = (str(reference_version).strip()
                         if isinstance(reference_version, (str, int))
                         and not isinstance(reference_version, bool) else "")
    reference_import = version_date(reference_metadata)
    if reference_import != dataset_date:
        reference_import = ""
    if (not re.fullmatch(r"[0-9]{8,14}", reference_version)
            or reference_version[:8] != reference_import.replace("-", "")):
        reference_version = ""
    dataset_reference = ld_json({
        "version": reference_version,
        "imported": reference_import,
        "source": mhlw_excel_date(version_metadata, dataset_date),
    })
    hospital_reference = HOSPITAL_DISCONTINUATION_REFERENCES.get(key)
    packaged_reference = PUBLIC_DISCONTINUATION_REFERENCES.get(key)
    discontinuation_reference = hospital_reference or packaged_reference or PUBLIC_SUPPLY_END_REFERENCES.get(key)
    reference_matches = (discontinuation_reference
                         and normalized_text(name) == normalized_text(discontinuation_reference[0])
                         and row_maker_matches(row, "高田製薬"))
    priority, priority_description = packaged_discontinuation_metadata(
        row, manufacturer_notices, manufacturer_bulletins, lifecycle_match, supplemental_trusted)
    if packaged_reference and reference_matches:
        priority = priority or "包装別の販売中止情報"
        priority_description = packaged_reference[1].rstrip("。")
    hint = ""
    public_metadata = supply_metadata_values(row)
    reason_description = (f"。公表理由は「{(row.get('理由') or '記載なし').strip()}」"
                          if status in {"limited", "stopped", "ended"} else "")
    release_description = (f"。解除・解消見込みは「{public_metadata.get('解除・解消見込み', '記載なし')}」（公表区分）"
                           if status in {"limited", "stopped", "ended"} else "")
    desc = (f"{search_name}{f'（{maker}）' if maker else ''}の厚生労働省公表データ上の供給区分は「{st['label']}」"
            + ("（薬価削除予定）" if delist else "")
            + reason_description
            + release_description
            + (f"。メーカー公式補足は「{'／'.join(supplements)}」" if supplements else "")
            + "。原Excelの基準日・品目行の更新日はページ内で分けて確認できます。")
    package_jump = ""
    package_headline = ""
    package_overview = ""
    if key == ZICTOR_KEY:
        hint, comparison_desc, package_overview = zictor_package_overview(
            row, manufacturer_notices, manufacturer_bulletins, trusted=supplemental_trusted,
            latest_listing=zictor_listing)
        if package_overview:
            desc = search_name + comparison_desc.removeprefix(row["商品名"])
    elif key in PACKAGE_OVERVIEW_KEYS | LIMITED_REASON_KEYS | BONZOL_KEYS | {ZESTAC_KEY} | TAGAMET_KEYS:
        matches = matching_manufacturer_notices(row, manufacturer_notices, manufacturer_bulletins)
        overview = package_overview_notice(key, matches, manufacturer_bulletins) if (
            supplemental_trusted or key == NEUROVITAN_KEY) else None
        if overview and not supplemental_trusted and not fresh_manual_neurovitan_snapshot(overview, jst_today):
            overview = None
        if overview:
            official_reason = reason_description if key == JUVELA_KEY and status == "limited" else ""
            hint, desc, package_overview = package_overview_content(
                key, overview, search_name, st["label"], official_reason=official_reason)
            if key in HILNAMIN_TABLETS and any(
                p["supply"]["status"] == "stopped" for p in overview["target"]["packages"]
            ):
                package_headline = f'メーカー案内（{notice_date_label(overview["notice"]["announced_at"])}）　{hint}'
            if key == ZESTAC_KEY and priority:
                priority = hint
            if key in TAGAMET_KEYS:
                priority = hint
                priority_description = desc.rstrip("。")
            elif key in BONZOL_KEYS:
                priority = priority or hint
                priority_description = desc.rstrip("。")
    elif key in PACKAGE_LANDING_KEYS:
        matches = matching_manufacturer_notices(row, manufacturer_notices, manufacturer_bulletins)
        packages = dict.fromkeys(
            package["package"] for match in matches if not match["source_changed"]
            for package in match["target"]["packages"]
            if isinstance(package, dict) and valid_package_supply(package.get("supply"))
        )
        if packages:
            desc = (f"{search_name}（{maker}）の供給状況。厚労省の公表区分は「{st['label']}」。"
                    f"メーカー案内で{'・'.join(packages)}の出荷対応と予定を確認できます。"
                    "案内日・原文確認日と、厚労省原表の基準日を掲載。")
            package_jump = ('<p><a href="#manufacturerNoticesTitle">'
                            '包装別の出荷対応・予定とメーカー原文を見る</a></p>')
    excel_date = mhlw_excel_date(version_metadata, dataset_date)
    mhlw_package = official_package_note(row, key, excel_date, mhlw_source)
    official_package_section = ""
    if mhlw_package:
        package_hint, official_package_section = official_package_brief(
            row, key, mhlw_package, excel_date, item_workbook_url(excel_date, mhlw_source))
        hint = package_hint
        desc = f"{search_name}。{package_hint}。品目全体は厚労省の「通常出荷」。厚労省原表の基準日：{excel_date}。"
    title = page_title(name, st["label"], supplements, search_qualifier, hint, priority or (hint if package_headline else ""))
    if priority:
        desc = (f"{search_name}。{priority_description}。厚労省の公表区分は「{st['label']}」。"
                "対象包装・出典と供給状況を確認できます。")
    # 原文が新しくなった場合・同月の資料が複数ある場合は標準の表示に戻す。
    early_packages = ""
    if (key in TELMISARTAN_DOCS and status == "ok" and supplemental_trusted
            and not (mhlw_package or title_qualifier or delist or lifecycle_match or discrepancy_match)):
        early_packages = telmisartan_brief(row, manufacturer_notices, manufacturer_bulletins, jst_today)
        if early_packages:
            topic = ("100錠の供給逼迫の見込みと代替包装の140錠" if key == TELMISARTAN_40
                     else "100錠包装の12月1日の出荷調整解除と12月22日掲載の品目全体の供給状況")
            desc = f"{search_name}の品目全体は厚労省公表で「{st['label']}」。{topic}を日本ケミファの原文で確認できます。"
    if scoped:
        source = discrepancy_match["manufacturer"]
        lines = "".join(f'<p><strong>{esc(pack)}</strong>　{esc(label)}</p>' for pack, label in scoped)
        early_packages = (f'<section class="official-packages"><h2>{esc(source["maker"])}の包装別案内</h2>'
                          f'{lines}<p>記載のない包装は未確認です。</p>'
                          f'<a href="{esc(source["url"])}" target="_blank" rel="noopener" '
                          f'data-dsn-event="official-source-open">メーカー原文（{esc(source["announced_at"])} 掲載）</a></section>')
        scope_text = "、".join(f'{pack}は{label}' for pack, label in scoped)
        desc = (f'{search_name}の厚労省公表区分は品目全体で「{st["label"]}」。'
                f'{source["maker"]}の{source["announced_at"]}掲載分では{scope_text}。')
    if key in {"2189017F3149", SAWAI_ROSUVA_OD5} and status == "ok" and supplemental_trusted:
        release = package_overview_notice(
            key, matching_manufacturer_notices(row, manufacturer_notices, manufacturer_bulletins),
            manufacturer_bulletins)
        if release and release["notice"].get("id") == SAWAI_OD_RELEASE:
            notice = release["notice"]
            packs = release["target"]["packages"]
            if (notice.get("sha256") == "4bbcb1e881b1f1944d0ab4062600e7e36eae759fe18ffbb9329b2a54295c1224"
                    and notice.get("effective_at") == "2026-12-08" and notice["event_type"] == "resumed"
                    and len(packs) == 3 and {p["package"] for p in packs} == {"PTP100錠", "PTP500錠", "バラ200錠"}
                    and all(p["supply"]["status"] == "normal" for p in packs)):
                release_text = "PTP100錠・PTP500錠・バラ200錠は2026年12月8日に限定出荷解除"
                old = ("PTP140錠のみ販売中止（2023年5月案内）。" if priority == SAWAI_PARTIAL_END_LABEL else "")
                title = page_title(name, st["label"], supplements, search_qualifier, hint, "3包装の限定出荷解除（12月8日）")
                desc = f"{search_name}。沢井製薬の案内では{release_text}。{old}厚労省の品目区分は「{st['label']}」。"
                early_packages = ('<section class="official-packages"><h2>沢井製薬の包装別案内</h2>'
                                  f'<p>{release_text}。</p>'
                                  f'<a href="{esc(notice["url"])}" data-dsn-event="official-source-open">'
                                  '限定出荷解除のお知らせ（PDF）</a>'
                                  + (f'<p>{old}<a href="{SAWAI_PARTIAL_END_URL}" data-dsn-event="official-source-open">'
                                     '一部包装販売中止のお知らせ（PDF）</a></p>' if old else "") + '</section>')
    if not early_packages and key == SAWAI_ROSUVA_OD5 and priority == SAWAI_PARTIAL_END_LABEL:
        early_packages = ('<section class="official-packages"><h2>沢井製薬の包装別案内（2023年5月）</h2>'
                          f'<p>{SAWAI_PARTIAL_END_SCOPE}。現在の出荷状況はこの資料では確認できません。</p>'
                          f'<a href="{SAWAI_PARTIAL_END_URL}" data-dsn-event="official-source-open">'
                          '沢井製薬の一部包装販売中止のお知らせ（PDF）</a></section>')
    # 更新・照合待ちや区分変更時は12月版の回答を検索見出しに残さない。
    # 自動収集の警告は保持し、別途手動で照合した版だけを当時の情報として表示。
    lagnos_lead = ""
    if (key == LAGNOS_NF_KEY and limited_layout and is_inquiry_row(row)
            and gen == "ラクツロース" and public_metadata.get("解除・解消見込み") == "ウ. 未定"
            and not (mhlw_package or title_qualifier or delist or lifecycle_match or discrepancy_match)
            and not (row.get("経過措置期限") or "").strip()):
        manual = package_overview_notice(key, matching_manufacturer_notices(
            row, manufacturer_notices, manufacturer_bulletins), manufacturer_bulletins)
        if focus.reviewed(key, manual, row.get("販売メーカー"), status):
            lagnos_lead = focus.lagnos_lead(manual, manufacturer_bulletins, jst_today, manufacturer_notices)
        if lagnos_lead:
            title, desc = focus.metadata(key, name, st["label"])
            display_name = unicodedata.normalize("NFKC", name)
    package_guide = False
    if (key in focus.SOURCES and supplemental_trusted and not (mhlw_package or title_qualifier or discrepancy_match)
            and not (lifecycle_match or {}).get("source_changed")
            and delist == (key in {focus.ACT, ZESTAC_KEY}) and not (row.get("経過措置期限") or "").strip()):
        candidate = package_overview_notice(
            key, matching_manufacturer_notices(row, manufacturer_notices, manufacturer_bulletins),
            manufacturer_bulletins)
        if focus.reviewed(key, candidate, row.get("販売メーカー"), status):
            title, desc = focus.metadata(key, name, st["label"])
            package_guide = True
            display_name = unicodedata.normalize("NFKC", name)
            if key == focus.CAF:
                early_packages = focus.overview(key, candidate)
            elif key == focus.ACT:
                package_overview = focus.overview(key, candidate)
    answer = None
    top_packages = lagnos_lead
    checked = answers.ANSWERS.get(key)
    if (checked and supplemental_trusted and not (mhlw_package or title_qualifier or discrepancy_match)
            and status == checked.status and delist == (key not in answers.SUPPLY_FACTS)):
        matches = matching_manufacturer_notices(row, manufacturer_notices, manufacturer_bulletins)
        answer = answers.reviewed_answer(row, matches, manufacturer_bulletins, lifecycle_match, jst_today,
                                         dated_pdf_check=dated_pdf_unchanged_before_daily_limit)
        if answer:
            package_guide = key in focus.PACKAGE_KEYS
            if package_guide:
                display_name = answer.name
            first = key == answers.PEKIRON
            title, desc, brief = answers.content(answer, st["label"], packaging_first=first)
            if first:
                display_name = answer.name
                top_packages = brief
            elif limited_layout:
                package_overview = brief
            else:
                early_packages = brief
    invega_product = is_invega_item(row)
    maker_lead = invega_history = ""
    invega = invega_item_content(row, manufacturer_notices, manufacturer_bulletins,
                                 limited_source_date=excel_date if limited_layout else "")
    if invega:
        title, desc, maker_lead, invega_history = invega
    if tavneos:
        title, desc, maker_lead = tavneos_item.TITLE, tavneos_item.DESCRIPTION, tavneos_item.LEAD
        tags = "" if limited_layout else supplemental_tags
        maker_lead = (f'<div class="tavneos-ingredient"><span>一般名　{esc(gen)}</span>{tags}</div>'
                      + maker_lead)
    daiphen = key == row.get("YJコード") and daiphen_packages.matches(row)
    # 登録済みの同じ資料は冒頭だけに表示。別の案内や原典の変更があれば通常の確認欄に戻す。
    xofluza_panel = (xofluza and not (mhlw_package or title_qualifier or delist or lifecycle_match or discrepancy_match)
                     and (not manufacturer_notices or reviewed_xofluza_set(manufacturer_notices, manufacturer_bulletins)))
    xofluza_questions = ""
    if xofluza_panel:
        stock = len(manufacturer_notices or ()) == 2
        top_packages = xofluza_item.panel(stock=stock)
        # 品目全体の停止や新しい包装案内があれば最新データの見出しを優先。
        if xofluza_item.applies_to_summary(strict_status(row.get("供給状況")), excel_date):
            title, desc = xofluza_item.TITLE, xofluza_item.DESCRIPTION
            if stock:
                desc = xofluza_item.with_stock_description(desc)
            xofluza_questions = xofluza_item.questions(
                status, stock=stock, link_ingredient=(ingredient_slugs or {}).get(gen) == "6250047")
    elif daiphen and not (mhlw_package or manufacturer_notices or title_qualifier or delist):
        title, desc = daiphen_packages.metadata(row)
        top_packages = daiphen_packages.panel(row)
    elif package_item and supplemental_trusted and not mhlw_package:
        top_packages = pack_view.panel(package_item, package_overview)
    if (not (top_packages or early_packages or package_overview or mhlw_package) and supplemental_trusted
            and any(n["id"] in PACKAGE_LEAD_IDS for n in manufacturer_notices)):
        brief = reviewed_package_lead(row, manufacturer_notices, manufacturer_bulletins, jst_today)
        if limited_layout:
            package_overview = brief
        else:
            early_packages = brief
    # 既存の案内を上に移す。未照合時には通常の品目表示／確認待ちの案内を維持する。
    if package_guide:
        top_packages = package_overview if limited_layout else early_packages
        early_packages = ""
    if top_packages and (limited_layout or xofluza or package_guide):
        links = '<a class="pack-jan-link" href="#item-jans">包装別のJAN・コピーへ ↓</a>' if has_package_jan else ""
        if xofluza_questions:
            links = f'<div class="pack-links">{links}<a href="#xofluza-questions">出荷に関するよくある質問へ ↓</a></div>'
        if links:
            top_packages = top_packages.removesuffix("</section>") + links + "</section>"
    url = f"{SITE_ROOT}items/{key}.html"
    # 商品名は同名品目があるため、LPの詳細リンクも一意な品目キーを使う。
    lp_link = SITE_ROOT + "#item=" + quote(key, safe="")
    pmda = "https://www.pmda.go.jp/PmdaSearch/iyakuSearch/?nameWord=" + quote(name, safe="")
    smart_app_banner = esc(smart_app_banner_content(row))
    # 現在も限定出荷の品目だけ、既存の一覧リンクを要点の直後へ移す。
    early_hub_link = ('<nav class="hub-links" aria-label="限定出荷の一覧へ">'
                      '<a href="limited.html">限定出荷（出荷調整）の一覧</a></nav>'
                      if status == "limited" and "limited" in hub_slugs else "")
    hub_links = ""
    if hub_slugs:
        links = "".join(
            f'<a href="{esc(slug)}.html">{esc(ITEM_HUBS[slug]["label"])}の一覧</a>'
            for slug in hub_slugs if slug in ITEM_HUBS
            and not (early_hub_link and slug == "limited"))
        if links:
            hub_links = f'<nav class="hub-links" aria-label="この品目の状態別一覧">{links}</nav>'

    lifecycle_box = ""
    if lifecycle_match:
        lifecycle_url = lifecycle_match.get("source_url") or ""
        lifecycle_link = (f'<a href="{esc(lifecycle_url)}" target="_blank" rel="noopener" '
                          'data-dsn-event="official-source-open">'
                          'メーカー公式案内の原文を確認</a>'
                          if lifecycle_url.startswith("https://") else "")
        if lifecycle_match.get("source_changed"):
            lifecycle_box = (f'<div class="supp supp-life"><strong>メーカー公式：原典更新・再確認待ち</strong>'
                             '<p>原典の内容変更を検出しました。以前の販売中止予定・終了日・条件・対象包装は現在の案内として表示していません。メーカー原文で再確認してください。</p>'
                             f'<p>前回収録の案内：{esc(lifecycle_match.get("source_title") or "メーカー案内")}｜'
                             f'前回の公表年月日：{esc(lifecycle_match.get("announced_at") or "確認できません")}｜'
                             f'前回の原文確認日：{esc(lifecycle_match.get("verified_at") or "確認日不明")}</p>'
                             f'{lifecycle_link}</div>')
        else:
            lifecycle_box = f'''<div class="supp supp-life">
      <strong>メーカー公式：{esc(lifecycle_discontinuation_label(lifecycle_match, lifecycle_current))}</strong>
      <p>{esc(lifecycle_match.get("source_title") or "販売中止の案内")}'''
            if lifecycle_match.get("announced_at"):
                lifecycle_box += f'（公表 {esc(lifecycle_match.get("announced_at"))}）'
            verified_at = esc(lifecycle_match.get("verified_at") or "確認日不明")
            end_details = lifecycle_end_details(lifecycle_match)
            if answer and key == answers.NABOAL:
                end_details = '<p><a href="#packageBriefTitle">最終供給予定と経過措置期限を確認</a></p>'
            elif answer and key in {answers.BETASELEMIN, answers.MEDROXY, answers.NITRO}:
                end_details = '<p><a href="#packageBriefTitle">包装ごとの在庫終了予定を確認</a></p>'
            lifecycle_box += (f'''</p>{end_details}<p>案内の最終確認日：{verified_at}。{"案内の確認状態が完全でない、確認日が古い、または確認日を取得できません。現在の扱いは必ず原文で再確認してください。" if not lifecycle_current else "厚労省の現在の供給区分と、メーカーの販売中止案内は別の情報として併記しています。"}</p>{lifecycle_link}<p><a href="{DISCONTINUATION_GUIDE}">販売中止・製造中止・薬価削除の確認方法</a></p></div>''')

    discrepancy_box = ""
    if discrepancy_match and not scoped:
        official = discrepancy_match.get("official") or {}
        manufacturer = discrepancy_match.get("manufacturer") or {}
        high = (supplemental_trusted and discrepancy_match.get("confidence") == "high"
                and manufacturer.get("scope") == "product")
        source_url = manufacturer.get("url") or ""
        source_link = (f'<a href="{esc(source_url)}" target="_blank" rel="noopener" '
                       'data-dsn-event="official-source-open">'
                       'メーカー公式案内の原文を確認</a>'
                       if source_url.startswith("https://") else "")
        discrepancy_box = f'''<div class="supp supp-diff">
      <strong>{"情報差異あり" if high else "メーカー案内あり・対象規格を原文確認"}</strong>
      <p>厚労省公表：{esc(official.get("label") or "—")}（{esc(official.get("updated_at") or "更新日不明")}）<br>
      {"メーカー公式" if supplemental_trusted else "収録済みメーカー案内（要原文確認）"}：{esc(manufacturer.get("label") or "—")}（{esc(manufacturer.get("announced_at") or "公表日不明")}）</p>
      <p>厚労省区分は上書きせず、より新しいメーカー案内を併記しています。実際の受注可否は卸・メーカーにもご確認ください。</p>{source_link}</div>'''

    manufacturer_box = "" if xofluza_panel else manufacturer_notices_html(
        row, manufacturer_notices, supplemental_warning, catalog_yj_codes, manufacturer_bulletins,
        link_first_alternatives=limited_layout,
        reviewed_history=answers.REVIEWED_HISTORY.get(key, ()) if answer else ())
    hospital_box = ""
    if reference_matches:
        _, discontinuation_note, discontinuation_sources, *reference_heading = discontinuation_reference
        heading = "病院資料による補足" if hospital_reference else "公開資料による販売中止の補足"
        if reference_heading:
            heading, = reference_heading
        source_links = "".join(
            f'<p><a href="{esc(url)}" target="_blank" rel="noopener" '
            f'data-dsn-event="official-source-open">出典：{esc(label)}'
            f'{"（PDF）" if url.endswith(".pdf") else ""}</a></p>'
            for url, label in discontinuation_sources
        )
        hospital_box = (
            '<section class="supp supp-notice hospital-discontinuation" '
            'aria-labelledby="hospital-discontinuation-title">'
            f'<h3 id="hospital-discontinuation-title">{esc(heading)}</h3>'
            f'<p>{esc(discontinuation_note)}</p>{source_links}'
            '</section>')
    # 包装情報を載せる品目だけに適用し、無関係な全品目のHTMLを変更しない。
    package_styles = """
.package-supply{margin:14px 0;padding:12px;border:1px solid #CCDDF7;border-radius:12px;overflow-wrap:anywhere}
.package-supply .package-supply-list{margin:10px 0;display:grid;gap:10px}
.package-supply-row{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,2fr);gap:12px;padding:12px;border:1px solid #CCDDF7;border-radius:10px}
.package-supply-row dt{font-weight:700;min-width:0}
.package-supply-row dd{margin:0;min-width:0}
.package-supply-row dd strong{font-size:12px}
@media(max-width:520px){.package-supply-row{grid-template-columns:minmax(0,1fr)}}
""" if 'class="package-supply"' in manufacturer_box else ""
    if key in BOXED_PACKAGE_BRIEF_KEYS and package_overview and not limited_layout:
        package_styles += (".package-brief h2{margin:0 0 4px}.package-brief p+p{margin-top:5px}"
                           ".package-brief .source-link{display:inline-flex;align-items:center;"
                           "min-height:44px;font-weight:700;color:inherit}")

    # 詳細表: 既知の列を定義順に、その他の列は後ろに(空欄と重複情報はスキップ)
    detail_rows = []
    seen = set(SKIP_COLS)
    for col in DETAIL_ORDER + [c for c in row.keys() if c not in DETAIL_ORDER]:
        if col in seen or col not in row:
            continue
        seen.add(col)
        v = (row.get(col) or "").strip()
        if not v:
            continue
        for shown_col, shown_value in split_supply_metadata(col, v):
            if shown_value:
                detail_rows.append(
                    f'<tr><th scope="row">{esc(shown_col)}</th><td>{esc(shown_value)}</td></tr>')

    # 同成分(一般名が同じ)の他社品。生成済みページがあれば内部リンク、なければLPの詳細へ
    different_forms = pick_siblings(row, product_variants or siblings, other_forms=True)
    if lactulose_form(row):
        # 呼び出し元が共通の成分一覧を渡した場合も別剤形を比較表に重ねない。
        siblings = pick_siblings(row, siblings)
    related_heading = (f"同成分・同剤形（{esc(gen)}）のほかの品目の供給状況"
                       if gen else "同成分・同剤形のほかの品目の供給状況")
    if siblings:
        warm_note = ("この品目は温感タイプのため、温感タイプの品目のみを表示しています。"
                     if is_warm_patch(row) else "")
        if limited_layout:
            comparison = []
            for candidate in [row, *siblings[:12]]:
                candidate_key = item_key(candidate)
                href = (f"{candidate_key}.html" if candidate_key in generated_keys
                        else SITE_ROOT + "#item=" + quote(candidate_key, safe=""))
                handling = candidate.get("供給状況") or "記載なし"
                if is_delist(candidate):
                    handling += "（薬価削除予定）"
                comparison.append(((display_names or {}).get(candidate_key, candidate["商品名"]), href,
                                   candidate.get("規格") or "", candidate.get("販売メーカー") or candidate.get("製造メーカー") or "",
                                   handling, candidate.get("理由") or "記載なし",
                                   supply_metadata_values(candidate).get("解除・解消見込み", "記載なし")))
            note = ("同じ規格を優先し、その中で現在の厚生労働省公表区分と薬価削除予定を考慮して表示しています。"
                    "代替適否や実在庫を示す順位ではありません。" + warm_note)
            sib_html = limited_item_page.comparison_html(comparison, note)
        else:
            lis = []
            for s in siblings[:12]:
                s_key = item_key(s)
                s_status = map_status(s.get("供給状況") or "")
                s_st = STATUSES[s_status]
                href = (f"{s_key}.html" if s_key in generated_keys
                        else SITE_ROOT + "#item=" + quote(s_key, safe=""))
                lis.append(
                    f'<li><a href="{href}" data-dsn-event="related-item-open">'
                    f'{esc((display_names or {}).get(s_key, s["商品名"]))}</a>'
                    f'<span class="tag status-{s_status}">{"厚労省：" if maker_lead else ""}{s_st["label"]}</span>'
                    f'<span class="mk">{esc("｜".join(filter(None, [(s.get("規格") or "").strip(), (s.get("販売メーカー") or s.get("製造メーカー") or "").strip()])))}</span></li>')
            sib_html = f"""
<section>
  <h2>{related_heading}</h2>
  <p class="sib-note">同じ規格を優先し、その中で現在の厚生労働省公表区分と薬価削除予定を考慮して表示しています。代替適否や実在庫を示す順位ではありません。{esc(warm_note)}適応・規格・剤形の互換性は必ず添付文書と医師・薬剤師の判断でご確認ください。</p>
  <ul class="sib">{''.join(lis)}</ul>
</section>"""
    else:
        sib_html = f"""
<section>
  <h2>{related_heading}</h2>
  <p class="sib-note">現在の公開データから、同成分・同剤形の確認候補は見つかりませんでした。候補がないことは、代替品が存在しないことや実在庫がないことを意味しません。メーカー・卸の最新情報もご確認ください。</p>
</section>"""
    if different_forms:
        others = []
        for candidate in different_forms:
            other_key = item_key(candidate)
            href = (f"{other_key}.html" if other_key in generated_keys
                    else "../#item=" + quote(other_key, safe=""))
            handling = candidate.get("供給状況") or "記載なし"
            if is_delist(candidate):
                handling += "（薬価削除予定）"
            others.append(((display_names or {}).get(other_key, candidate["商品名"]), href,
                           candidate.get("規格"), candidate.get("販売メーカー") or candidate.get("製造メーカー"),
                           handling, candidate.get("理由") or "記載なし",
                           supply_metadata_values(candidate).get("解除・解消見込み", "記載なし")))
        if not siblings:
            sib_html = ('<section id="compare"><h2>同じ成分の供給状況</h2>'
                        '<p>掲載中の品目に、同じ成分・剤形で比較できる他の製品はありません。</p></section>')
        sib_html += limited_item_page.other_forms_html(gen, lactulose_form(different_forms[0]), others, excel_date)
    ingredient_slug = (ingredient_slugs or {}).get(gen)
    ingredient_html = (f"""
<section>
  <h2>成分（{esc(gen)}）の供給状況</h2>
  <p class="sib-note">同じ一般名の全規格・全剤形の品目について、厚生労働省公表データの現在の供給区分を一覧にしています。規格・剤形・適応は品目ごとに異なり、代替の候補を示すものではありません。</p>
  <p><a href="../ingredients/{esc(ingredient_slug)}.html" data-dsn-event="related-item-open">{esc(gen)}の全品目の供給状況を見る</a></p>
</section>""" if ingredient_slug else "")
    category_name = (row.get("薬効分類") or "").strip()
    category_code = (category_codes or {}).get(category_name)
    category_html = (f"""
<section>
  <h2>同じ薬効分類（{esc(category_name)}）の供給状況</h2>
  <p class="sib-note">薬効分類が同じでも、適応・用量・投与経路・製剤特性は品目ごとに異なります。代替の候補を示すものではありません。</p>
  <p><a href="../categories/{esc(category_code)}.html" data-dsn-event="related-item-open">{esc(category_name)}の限定出荷・供給停止の一覧を見る</a></p>
</section>""" if category_code else "")

    breadcrumb_ld = ld_json({
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
            {"@type": "ListItem", "position": 2, "name": "品目別の供給状況", "item": SITE_ROOT + "items/index.html"},
            {"@type": "ListItem", "position": 3, "name": display_name, "item": url},
        ]})
    webpage_ld = ld_json({
        "@context": "https://schema.org", "@type": "WebPage",
        "name": title, "description": desc, "url": url, "inLanguage": "ja",
        "dateModified": item_page_lastmod(row, lifecycle_match, discrepancy_match, manufacturer_notices, manufacturer_bulletins, related_topics,
                                          comparison_link=comparison_link, package_review=bool(package_item),
                                          pair_edited=pair_edited),
        "isPartOf": {"@type": "WebSite", "name": "医薬品供給ナビ", "url": SITE_ROOT},
    })
    quick_answers = quick_answers_html(row, status, display_name,
                                       has_manufacturer_notices=bool(manufacturer_box or xofluza_panel))
    release = public_metadata.get("解除・解消見込み")
    item_release_outlook = official_item_outlook(row, key, release, excel_date, mhlw_source)
    supply_answer = supply_answer_html(row, status, manufacturer_notices, lifecycle_match, manufacturer_bulletins,
                                       has_brief=bool(answer), compact=tavneos)
    if (daiphen or xofluza) and top_packages and not limited_layout:
        volume = public_metadata.get("出荷量状況") or "記載なし"
        if status == "ok":
            supply_answer = (f'<p>厚労省・品目全体　<strong>{esc(st["label"])}</strong></p>'
                             f'<p>出荷量　<strong>{esc(volume)}</strong></p>'
                             f'<small>品目行の更新日　{esc(official_row_date(row) or "確認できません")}</small>')
        else:
            supply_answer += f'<p>出荷量（品目全体）　<strong>{esc(volume)}</strong></p>'
    if not limited_layout or tavneos:
        supply_answer = f'<p>厚労省基準日　<time>{esc(excel_date or "確認できません")}</time></p>' + supply_answer
    if status == "stopped" and item_release_outlook:
        period, source_url = item_release_outlook
        supply_answer += (
            '<div class="official-resolution-outlook">'
            f'<p><strong>解消見込み（品目全体）</strong>　{esc(period)}</p>'
            f'<p><small>厚労省基準日 <time>{esc(excel_date)}</time>　'
            f'<a href="{esc(source_url)}" data-dsn-event="official-source-open">厚労省原表（Excel）</a><br>'
            '包装ごとの再開時期はメーカー案内をご確認ください。</small></p>'
            '<p><a href="stopped.html?outlook=1">解消見込みのある供給停止品を見る</a></p></div>'
        )
    elif status == "stopped":
        supply_answer += (f'<p><strong>解消見込み（厚労省の公表区分）</strong>　'
                          f'{esc(release or "記載なし")}</p>')
    variants_html = product_variants_html(row, product_variants, generated_keys)
    tagamet_links = ""
    if key in TAGAMET_KEYS:
        other = TAGAMET_INJECTION_KEY if key == TAGAMET_KEY else TAGAMET_KEY
        if other in generated_keys:
            label = "タガメット注射液200mg" if key == TAGAMET_KEY else "タガメット錠200mg"
            tagamet_links = (f'<nav class="hub-links" aria-label="タガメットの別剤形">'
                             f'<a href="{other}.html" data-dsn-event="related-item-open">{label}を見る</a></nav>')
    pricing_notice = ""
    if key in BONZOL_KEYS or key == TAGAMET_KEY:
        extension = (
            '<p>住友ファーマは11月16日、2028年3月31日までの延長を申請する予定と案内しました。</p>'
            '<a href="https://sumitomo-pharma.jp/hubfs/product/package_notification/2026/tag_cet_pyl_gas_keikasochi_20261116.pdf" '
            'data-dsn-event="official-source-open">住友ファーマの延長予定の案内</a>'
            if key == TAGAMET_KEY else ""
        )
        pricing_notice = (
            '<section class="stbox" aria-labelledby="pricingTransitionTitle">'
            '<h2 id="pricingTransitionTitle">薬価の経過措置</h2>'
            '<p>厚労省の2026年11月公表資料では、経過措置期限は<strong>2027年3月31日</strong>です。</p>'
            '<p><a href="https://shinryohoshu.mhlw.go.jp/shinryohoshu/file/info/ymente261112.pdf#page=3" '
            'data-dsn-event="official-source-open">厚労省の公表資料</a></p>'
            f'{extension}</section>'
        )
    product_supply_link = ""
    comparison_nav = ""
    comparison_style = ""
    watch_control = WATCH_CONTROL
    if transition:
        if not limited_layout:
            watch_control += '<span class="change-label">厚労省の品目区分</span>'
        watch_control += transition_html(transition)
        comparison_style = """<style>
.watch-heading .change-label{flex-basis:100%;font-size:.85rem}
.watch-heading .recent-transition{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 12px;flex-basis:100%;border-inline-start:3px solid #4f80f4;padding-inline-start:10px;margin-bottom:4px}
.recent-transition span{font-size:.875rem;font-variant-numeric:tabular-nums}
</style>"""
    watch_control += ('<details class="watch-purpose"><summary>次回「監視」で供給区分の変更を確認</summary>'
                      f'<small id="watchScope">{WATCH_SCOPE}</small></details>')
    if teramuro_strength(name):
        comparison_nav = (
            '<nav class="hub-links" aria-label="テラムロの供給状況">'
            f'<a href="../products/teramuro.html#comparison-{esc(key)}" data-dsn-event="related-item-open">'
            'テラムロの供給状況を販売元別に比較</a></nav>'
        )
    # 25mg比較欄があるときは両製品の全規格リンクを欄内にまとめる。
    elif comparison_link and key not in PRODUCT_SUPPLY_LINKS and not invega and not comparison_25mg:
        comparison_nav = navigation_html("products", [comparison_link], use_classes=True)
        comparison_style += f"<style>{NAVIGATION_CSS}</style>"
    if key in PRODUCT_SUPPLY_LINKS and not comparison_25mg:
        slug, text = PRODUCT_SUPPLY_LINKS[key]
        product_supply_link = (f'<nav class="hub-links" aria-label="製品の供給状況">'
                               f'<a href="../products/{slug}.html" data-dsn-event="related-item-open">{text}</a></nav>')
    # 限定出荷のページでは長いメーカー案内より前に規格比較を案内する。
    switch = strength_switch(key, strength_choices, excel_date)
    if comparison_25mg:
        other_name = "ヒルナミン" if key == levo_pair.LEVO else "レボトミン"
        jan_jump = '<a href="#item-jans">JAN・コピー</a>' if has_package_jan else ""
        switch = (f'<nav class="lp-jumps" aria-label="25mgの包装と供給状況">'
                  f'<a href="#comparison-25mg">{other_name}錠25mgと比較 ↓</a>{jan_jump}</nav>' + switch)
    overview_link = comparison_nav
    if switch and key in MOVICOL_STRENGTHS:
        product_supply_link = ""
    elif limited_layout and key in MOVICOL_STRENGTHS:
        overview_link, product_supply_link = product_supply_link, ""
    strength_selector = "" if switch else bonzol_strength_selector(row, product_variants, generated_keys)
    search_links = other_strength_links(other_strengths, generated_keys)
    if search_links:
        comparison_style += OTHER_STRENGTH_STYLE

    topic_box = related_topics_html(related_topics)
    status_panel = f"""    <div class="stbox status-{status}">
      {supply_answer}{package_jump}
    </div>"""
    if tavneos:
        status_panel = (f'<section class="stbox status-{status}" id="supply-status" tabindex="-1" '
                        f'aria-label="品目全体の供給状況">{supply_answer}{package_jump}'
                        '<small>在庫や受注可否は取引卸にご確認ください。</small></section>')
    inquiry = ""
    inquiry_docs = ""
    inquiry_row = key == (row.get("YJコード") or "").strip() and is_inquiry_row(row)
    if inquiry_row and not lagnos_lead:
        # 既存の専用案内（モビコールのJAN一体表示など）はそのまま使う。
        if not (top_packages or maker_lead or key in MOVICOL_STRENGTHS or (answer and key in answers.PACK_COMPARISONS)):
            inquiry_docs = inquiry_item.sources(
                row, matching_manufacturer_notices(row, manufacturer_notices, manufacturer_bulletins),
                supplemental_trusted and manufacturer_bulletins is not None,
                lambda n: manufacturer_notice_needs_review(n, manufacturer_bulletins),
                valid_package_supply, PACKAGE_PLAN_LABELS)
        inquiry = inquiry_item.summary(
            row, strict_status(row.get("供給状況")), excel_date, release, item_release_outlook,
            documents=inquiry_docs, has_jan=has_package_jan and not (
                (top_packages and (limited_layout or xofluza)) or key in MOVICOL_STRENGTHS))
    main_attr = ""
    promoted_sections = ""
    if limited_layout:
        main_attr = ' id="main"'
        styles = ('<link rel="icon" href="../icon-192.png"><link rel="stylesheet" href="trial/trial.css">'
                  '<link rel="stylesheet" href="limited-detail.css"><script defer src="trial/trial.js"></script>')
        header = ('<a class="skip" href="#main">本文へ</a><header><div class="bar">'
                  '<a class="brand" href="../"><span aria-hidden="true">✚</span>医薬品供給ナビ</a>'
                  '<a href="../#top">トップへ</a></div></header>\n')
        shortcuts = []
        matched_notices = matching_manufacturer_notices(row, manufacturer_notices, manufacturer_bulletins)
        notice_status = ""
        if top_packages:
            package_overview = top_packages
        elif not package_overview:
            package_overview, notice_status = limited_manufacturer_overview(
                matched_notices, manufacturer_bulletins, supplemental_trusted)
        if (notice_status == "メーカーの供給案内は原典の再確認待ちです。"
                and not supplemental_trusted and invega_product):
            notice_status = (manual_invega_confirmation_note(
                row, manufacturer_notices, manufacturer_bulletins, jst_today) or notice_status)
        # 再開と一時停止の両資料を並べた冒頭に直接案内する。
        if answer and key == answers.NALFURAFINE and package_overview:
            shortcuts.append(("packageBriefTitle", "出荷再開と一時停止の原文"))
        elif manufacturer_box and not package_overview:
            shortcuts.append(("manufacturerNoticesTitle", "メーカー案内"))
        elif package_overview and manufacturer_box:
            label = "メーカー案内の詳細" if 'id="limitedManufacturerTitle"' in package_overview else "包装別の出荷対応"
            shortcuts.append(("manufacturerNoticesTitle", "メーカー案内の詳細" if answer else label))
        if 'id="trialAlternatives"' in manufacturer_box:
            label = "10月の案内の代替候補" if answer and key == answers.MONILAC else "原文の代替候補"
            shortcuts.append(("trialAlternatives", label))
        if topic_box:
            shortcuts.append(("relatedTopicTitle", "過去の記録"))
        if siblings:
            shortcuts.append(("compare", "同じ剤形を比較" if different_forms else "規格を比較"))
        if different_forms:
            shortcuts.append(("other-forms", "別の剤形の供給状況"))
        headline_labels = discontinuation_labels or [
            label for label in supplements if label.startswith("メーカー：製造")
        ]
        if package_headline:
            headline_labels = [package_headline, *headline_labels]
        if answer and key in answers.PACK_COMPARISONS:
            maker_lead = answers.package_panel(key, answer, matched_notices)
            styles += answers.PACK_COMPARISON_STYLE
            display_name = answer.name
        elif answer and answer.headline:
            headline_labels = [answer.headline]
        elif answer and key == answers.ECLAR:
            headline_labels = ["久光製薬から3包装の販売中止案内"]
        if package_guide:
            headline_labels = []  # 販売中止の時期・範囲は直下に一度だけ表示
        elif key == ZESTAC_KEY and package_overview:
            headline_labels = ["メーカー：販売中止の案内"]
        comparison_item = key == answers.MONILAC or bool(comparison_link and comparison_link[0] in STRENGTH_SLUGS)
        if comparison_item and not item_release_outlook:
            styles += '<style>.workbook-listing .source-link{display:inline-flex;align-items:center;min-height:44px}</style>'
        intro = ('<nav class="trail" aria-label="パンくず"><a href="index.html">品目別の供給状況</a> / 品目詳細</nav>'
                 + limited_item_page.overview_html(
                     row, display_name, maker, release, excel_date, reference_import, reference_version,
                     official_row_date(row), delist, matched_notices,
                     shortcuts, spec_difference_html + gas_spec_note, headline_labels, package_overview,
                     (strength_selector or switch) + search_links, product_supply_link=overview_link,
                     item_release_outlook=item_release_outlook,
                     shipment_volume=public_metadata.get("出荷量状況", "")
                     if key in {LAGNOS_NF_KEY, ANTEBATE_LOTION_KEY} or invega_product or comparison_item or top_packages else "",
                     ingredient_link=(f'<a href="../ingredients/{esc(ingredient_slug)}.html" '
                                      f'data-dsn-event="related-item-open">{esc(gen)}</a> '
                                      if ingredient_slug and invega_product else ""),
                     source_workbook=item_workbook_url(excel_date, mhlw_source), link_to_listing=comparison_item,
                     notice_status=notice_status, maker_lead=inquiry + maker_lead, watch_control=watch_control,
                     packaging_first=bool(top_packages),
                     group_od_name=key in {answers.BREDININ, answers.NALFURAFINE, answers.ILUAMIX} or comparison_item or bool(search_links)))
        # Keep warnings beside the source they qualify. Render each full notice and topic only once.
        promoted_sections = (delist_box + lifecycle_box + discrepancy_box + supplemental_checked
                             + manufacturer_box + hospital_box + topic_box + '<h2 id="itemDetails">品目の詳細</h2>')
        delist_box = lifecycle_box = discrepancy_box = supplemental_checked = manufacturer_box = topic_box = ""
        hospital_box = ""
        spec_difference_html = gas_spec_note = legacy_share = ""
    else:
        styles = f"""<style>
:root{{--blue:#2F63E8;--ink:#1C2A44;--sub:#5A6B8C;--line:#E3EAF6}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:"Hiragino Sans","Hiragino Kaku Gothic ProN","Yu Gothic",Meiryo,sans-serif;color:var(--ink);background:#F6F9FE;line-height:1.75}}
.wrap{{max-width:760px;margin:0 auto;padding:20px 18px 56px}}
.site{{display:flex;align-items:center;gap:8px;padding:14px 0;font-weight:700}}
.site a{{color:var(--blue);text-decoration:none;font-size:15px}}
.crumb{{font-size:12px;color:var(--sub);margin-bottom:14px}}
.crumb a{{color:var(--sub)}}
.card{{background:#fff;border:1px solid var(--line);border-radius:16px;padding:26px 22px;box-shadow:0 8px 28px rgba(47,99,232,.06)}}
.tag{{display:inline-block;font-size:12.5px;font-weight:700;border-radius:999px;padding:3px 12px;margin-left:8px;vertical-align:2px;white-space:nowrap}}
h1{{font-size:22px;line-height:1.45;margin-bottom:6px}}
.maker{{color:var(--sub);font-size:14px;margin-bottom:18px}}
.stbox{{border-radius:12px;padding:14px 16px;font-size:14px;margin-bottom:20px}}
.status-ok{{color:#227D4F;background:#E7F6EE}}
.status-limited{{color:#9F5E11;background:#FCF0DF}}
.status-stopped{{color:#B03434;background:#FBE7E7}}
.status-ended{{color:#7A5E49;background:#F2EBE4}}
.tag.delist{{color:#7A5E49;background:#F2EBE4}}      /* 5.04:1 */
.tag.supplemental{{color:#6B4310;background:#FFF3D8;border:1px solid #E4B662}}
{discontinuation_style}.delist-box{{color:#7A5E49;background:#F7F1EA;border:1px solid #E3D5C6}} /* 5.31:1 */
.supp{{border-radius:12px;padding:14px 16px;font-size:13px;margin:0 0 14px;line-height:1.7}}
.supp strong{{display:block;margin-bottom:4px}}
.supp p{{margin:3px 0}}
.end-details span{{display:block;margin:3px 0;overflow-wrap:anywhere}}
.supp a{{display:inline-block;margin-top:5px;color:inherit;font-weight:700}}
.supp-life{{color:#6B4310;background:#FFF3D8;border:1px solid #E4B662}}
.supp-diff{{color:#5B4100;background:#FFF0B8;border:1px solid #D69B00}}
.supp-notice{{color:#244F91;background:#EDF3FF;border:1px solid #CCDDF7;overflow-wrap:anywhere}}
.supp-notice h3{{font-size:15px;line-height:1.6;margin:0 0 8px}}
.supp-notice h4{{font-size:14px;margin:10px 0 5px}}
.supp-notice ul{{padding-left:20px;margin:5px 0 10px}}{package_styles}
.supp-checked{{color:var(--amber,#704700);font-size:12px;font-weight:700;margin:0 0 10px}}
.supp-warning{{color:#8A3B12;background:#FFF4E8;border:1px solid #F1C69E;border-radius:8px;padding:8px 10px;font-size:12px;font-weight:700;margin:0 0 12px}}
.dataset-context{{color:var(--sub);font-size:12px;line-height:1.7;margin:-8px 0 14px}}
.dataset-warning{{color:#704700;background:#FFF3CF;border:1px solid #E4B662;border-radius:10px;padding:9px 12px;font-size:12px;margin:0 0 14px}}
.dataset-warning[hidden]{{display:none}}
.item-freshness{{margin:14px 0 20px;padding:14px;border:1px solid #CFDBF2;border-radius:12px;background:#F8FAFF}}
.item-freshness h2{{font-size:15px;margin:0 0 8px}}
.item-freshness .dataset-context{{margin:0 0 10px;overflow-wrap:anywhere}}
.current-dataset-context{{font-size:12px;color:var(--sub);line-height:1.7;overflow-wrap:anywhere}}
.item-freshness .dataset-warning{{margin:10px 0 0}}
.dataset-warning a{{display:inline-block;margin-top:5px;color:inherit;font-weight:700}}
.quick-answers{{margin:18px 0 16px;background:#F8FAFF;border:1px solid #CFDBF2;border-radius:14px;padding:16px}}
.quick-answers h2{{margin:0 0 10px;font-size:17px}}
.quick-answers dl>div{{padding:10px 0;border-top:1px solid var(--line)}}
.quick-answers dl>div:first-child{{border-top:0;padding-top:0}}
.quick-answers dt{{font-weight:800;font-size:14px;margin-bottom:3px}}
.quick-answers dd{{font-size:13px;color:var(--sub)}}
.watch-card{{--blue:var(--winter-link,#214da7);display:flex;flex-wrap:wrap;gap:4px 12px;align-items:center;margin:16px 0;padding:12px 14px;border-radius:12px;background:#EEF3FF;border:1px solid #C8D6F3;overflow-wrap:anywhere}}
.watch-button{{min-height:44px;max-width:100%;border:1px solid #2454bd;border-radius:999px;background:var(--paper,#fff);color:var(--blue);font:inherit;font-size:14px;font-weight:700;padding:6px 12px;cursor:pointer}}
.watch-button.on{{color:white;background:#2454bd}}
.watch-note,.watch-status{{flex-basis:100%;font-size:.875rem;color:var(--ink);line-height:1.6;margin:0}}
.watch-status{{font-weight:700}}
.watch-status:empty{{position:absolute}}
.watch-button.on~.watch-note{{display:none}}
.watch-card a{{display:inline-flex;align-items:center;min-height:44px;font-size:.875rem;color:var(--blue);font-weight:700}}
.item-search{{margin:18px 0;padding:16px;border-radius:14px;background:#F8FAFF;border:1px solid #CFDBF2}}
.item-search h2{{margin:0 0 5px;font-size:17px}}
.item-search label{{display:block;font-size:12px;font-weight:700;color:var(--sub);margin-bottom:8px}}
.item-search-row{{display:flex;gap:8px}}
.item-search input{{min-width:0;flex:1;min-height:46px;border:1px solid #B9C9EA;border-radius:12px;padding:9px 12px;font:inherit;font-size:14px;color:var(--ink);background:#fff}}
.item-search button{{min-height:46px;border:0;border-radius:12px;padding:9px 18px;background:var(--blue);color:#fff;font:inherit;font-size:14px;font-weight:800;cursor:pointer}}
.item-search-note{{font-size:11.5px;color:var(--sub);line-height:1.65;margin-top:7px}}
@media(max-width:520px){{.item-search-row{{display:grid}}.item-search button{{width:100%}}}}
table{{width:100%;border-collapse:collapse;font-size:14px;margin-bottom:8px}}
th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{white-space:nowrap;color:var(--sub);font-weight:600;width:8.5em}}
section{{margin-top:30px}}
h2{{font-size:16.5px;margin-bottom:12px}}
.sib{{list-style:none}}
.sib li{{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin-bottom:8px;font-size:14px}}
.sib a{{color:var(--blue);text-decoration:none;font-weight:600}}
.sib .mk{{display:block;font-size:12px;color:var(--sub);margin-top:2px}}
.sib-note{{font-size:12px;color:var(--sub);margin-bottom:10px;line-height:1.7}}
.links a{{display:inline-block;margin:4px 12px 4px 0;color:var(--blue);font-size:14px}}
.hub-links{{display:flex;flex-wrap:wrap;gap:8px;margin:22px 0 0}}
.hub-links a{{display:inline-block;color:#174db6;background:#EEF3FF;border-radius:999px;padding:6px 12px;font-size:12.5px;font-weight:700;text-decoration:none}}
.share{{min-height:44px;border:1px solid #B9C9EA;border-radius:999px;background:#fff;color:#174db6;font:inherit;font-weight:700;padding:8px 16px;cursor:pointer}}
.share-status{{font-size:12px;color:var(--sub);min-height:1.6em;margin-top:5px}}
.cta{{margin-top:30px;background:linear-gradient(135deg,#2F63E8,#4F80F4);border-radius:16px;padding:24px 22px;color:#fff}}
.cta h2{{color:#fff}}
.cta p{{font-size:14px;opacity:.92;margin-bottom:14px}}
.cta a{{display:inline-block;background:#fff;color:var(--blue);font-weight:700;text-decoration:none;border-radius:999px;padding:10px 22px;font-size:14px;margin-right:10px;margin-bottom:6px}}
.cta a.ghost{{background:transparent;color:#fff;border:1px solid rgba(255,255,255,.6)}}
.note{{font-size:12px;color:var(--sub);margin-top:26px}}
footer{{font-size:12px;color:var(--sub);margin-top:34px;text-align:center}}
footer a{{color:var(--sub)}}
</style>
<link rel="stylesheet" href="../top-navigation.css">"""
        header = f"""  <header class="site site-with-top"><a href="{SITE_ROOT}">💊 医薬品供給ナビ</a><a class="top-link" href="../#top">トップへ</a></header>
  <nav class="crumb" aria-label="パンくず"><a href="{SITE_ROOT}">トップ</a> › <a href="index.html">品目別の供給状況</a> › {esc(display_name)}</nav>
"""
        identity = esc(maker) + ("｜" + esc(spec) if spec else "")
        maker_line = (f'<div class="maker bonzol-meta"><span>{identity}</span>{strength_selector}</div>'
                      if strength_selector else f'<p class="maker">{identity}</p>')
        # このレイアウトでは品目全体の区分の直下、監視登録よりも前にメーカー案内を置く。
        before_watch = ""
        if package_guide:
            before_watch, top_packages = top_packages, ""
        status_tags = ("" if maker_lead else f'<span class="tag status-{status}">厚労省：{st["label"]}</span>' + supplemental_tags)
        if xofluza and top_packages:
            intro = (f'<h1>{esc(display_name)}</h1><p class="maker">一般名　{esc(gen)}　／　{esc(maker)}</p>'
                     f'{top_packages}{inquiry}{status_panel}<div class="watch-heading">{watch_control}</div>{switch}{search_links}{comparison_nav}')
            status_panel = ""
        elif tavneos:
            intro = (f'<h1>{esc(display_name)}{delist_tag}</h1>'
                     f'{maker_line}{maker_lead}{status_panel}<div class="watch-heading">{watch_control}</div>'
                     f'{switch}{search_links}{comparison_nav}')
            status_panel = ""
        elif answer:
            # 包装名は直下の要点にまとめ、見出しでは規格の途中で改行させない。
            heading = re.sub(r"[０-９0-9]+(?:[．.][０-９0-9]+)?(?:[％%]|[ｍm][ｇg])",
                             r'<span class="answer-strength">\g<0></span>', esc(display_name))
            if key in {answers.MEDROXY, answers.NITRO}:
                heading = heading.replace("「トーワ」", '<span class="answer-strength">「トーワ」</span>')
            lead = f'<p class="answer-lead">{esc(answer.headline)}</p>' if answer.headline else ""
            intro = (f'<h1>{heading}</h1>{lead}{inquiry}<div class="answer-status">'
                     f'<span class="tag status-{status}">厚労省：{st["label"]}</span>{delist_tag}'
                     f'<span>基準日 <time>{esc(excel_date or "確認できません")}</time></span></div>'
                     f'{before_watch}<div class="watch-heading">{maker_line}{watch_control}</div>{switch}{search_links}{comparison_nav}')
        else:
            heading = esc(display_name)
            if search_links or (comparison_link and comparison_link[0] in STRENGTH_SLUGS):
                # 同じ規格で普通錠とOD錠が並ぶ場合も、剤形や小数点・単位を途中で切らない。
                heading = re.sub(r"(?:(?:ＯＤ|OD)?錠|顆粒|散|坐剤|注腸)?[０-９0-9]+(?:[．.][０-９0-9]+)?(?:[％%]|[ｍm]?[ｇg])|「[^」]+」",
                                 r'<span class="sc-unit">\g<0></span>', heading)
                styles += """<style>
.wrap .card h1 .sc-unit{display:inline-block;max-width:100%}
.wrap .card h1:has(.sc-unit){font-size:clamp(1.3rem,5.7vw,1.8rem);line-height:1.5}
.wrap .card h1 .tag{margin:4px 6px 0 0;max-width:100%;white-space:normal;overflow-wrap:anywhere}
.wrap .card h1 .tag.discontinuation{border-radius:8px;text-wrap:balance}
</style>"""
            intro = f"""    <h1>{heading}{status_tags}{delist_tag}</h1>{inquiry}
    {before_watch}<div class="watch-heading">{maker_line}{watch_control}</div>{switch}{search_links}{maker_lead}{comparison_nav}
"""
        legacy_share = """    <button class="share" id="shareButton" type="button">この品目ページを共有</button>
    <p class="share-status" id="shareStatus" role="status" aria-live="polite"></p>
"""

    if comparison_25mg:
        styles += levo_pair.STYLE + """<style>
main .card #package-supply.package-brief{margin-inline:0}
.lp-jumps{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:0 12px;
margin:10px 0;border-block:1px solid var(--winter-search-edge,#9bb9fa)}
.lp-jumps a{display:inline-flex;align-items:center;min-height:44px;font-size:.9rem;
color:var(--winter-link,#164bae);font-weight:700;text-decoration:underline;text-underline-offset:3px}
.lp-jumps a:focus-visible{outline:3px solid currentColor;outline-offset:2px}
@media(prefers-color-scheme:dark){.lp-jumps a{color:var(--winter-link,#aed0ff)}}
</style>"""
    if inquiry:
        styles += inquiry_item.STYLE
    if top_packages:
        styles += answers.PACK_COMPARISON_STYLE + pack_view.STYLE
        if xofluza:
            styles += xofluza_item.STYLE
        if not limited_layout:
            if daiphen:
                intro += status_panel
                status_panel = ""
            if not xofluza:
                intro += top_packages
            package_overview = ""
    styles += comparison_style
    if lagnos_lead:
        styles += """<style>
main .intro h1{text-wrap:balance}
main .card .lagnos-answer{border-top:3px solid #4f80f4}
main .card .lagnos-answer h2{font-size:1.05rem;line-height:1.5}
main .card .lagnos-answer :is(summary,a){display:flex;align-items:center;min-height:44px;line-height:1.55}
main .card .lagnos-answer summary{display:list-item;align-content:center;text-wrap:balance}
main .card .lagnos-answer .source-link{flex-wrap:wrap;align-content:center;gap:0 .4em}
main .card .lagnos-answer .source-link span{display:inline-block}
main .card .lagnos-answer .source-link{font-weight:700;text-underline-offset:3px}
</style>"""
    if different_forms:
        styles += limited_item_page.OTHER_FORMS_STYLE
    if tavneos:
        styles += tavneos_item.STYLE
    if key == answers.MONILAC:
        styles += """<style>
.wrap .intro h1{word-break:keep-all;overflow-wrap:anywhere}
.wrap .intro h1 .strength{white-space:nowrap}
.wrap .intro h1:first-of-type{font-size:clamp(1.32rem,5.65vw,1.8rem)}
</style>"""
    if invega and invega_product and limited_layout:
        styles += """<style>
.intro{margin:1rem 0 .75rem}
.stbox[aria-label="メーカーの出荷案内"] a{display:inline-flex;min-height:44px;align-items:center;font-weight:650;font-size:.9rem}
.stbox[aria-label="メーカーの出荷案内"] p:has(a){margin:0}
.stbox[aria-label="メーカーの出荷案内"] strong{display:inline-block}
</style>"""
    if switch:
        styles += STRENGTH_SWITCH_CSS
    if answer:
        styles += answers.STYLE
        if answer.headline:
            styles += answers.LEAD_STYLE
        if key in answers.REVIEWED_HANDLING:
            styles += answers.PACKAGE_STYLE
    if official_package_section or ((early_packages or package_guide) and not answer) or 'class="package-status-list"' in package_overview:
        styles += """<style>
.official-packages h2{font-size:1.1rem;margin:0 0 .6rem}.official-packages p{margin:.5rem 0}
.official-packages a{display:inline-block;padding:.45em 0;min-height:44px;font-weight:700;color:inherit}.package-status-list{margin:0}
.package-status-list div{display:flex;flex-wrap:wrap;gap:.2em 1em;padding:.4em 0;border-bottom:1px solid var(--line)}
.package-status-list dt,.package-status-list dd{margin:0}.package-status-list dd{font-weight:700}
.package-brief .package-status-list dt{min-width:6.4em;font-variant-numeric:tabular-nums}
.package-brief .package-status-list dd{border-radius:5px;padding:0 6px}
</style>"""
    if package_guide:
        styles += focus.PACKAGE_STYLE
    if strength_selector:
        styles += """<style>
.bonzol-meta,.bonzol-strengths{display:flex;flex-wrap:wrap;align-items:center;gap:0 10px}
.bonzol-meta{margin-bottom:6px}.bonzol-strengths{font-size:14px}
.bonzol-strengths strong{color:var(--ink)}.bonzol-strengths small{font-size:12px}
.bonzol-strengths a{display:inline-flex;align-items:center;min-height:44px;color:var(--blue);font-weight:700;text-underline-offset:3px}
</style>"""
    if 'class="notice-heading-scope"' in promoted_sections or 'class="notice-heading-scope"' in manufacturer_box:
        styles += '<style>.notice-heading-scope{display:block;margin-top:3px;font-size:.9em;overflow-wrap:anywhere}</style>'
    if 'class="package-timing"' in package_overview:
        styles += '<style>.package-timing{white-space:nowrap}</style>'
    jan_assets, jan_component = package_jan_markup(row, key) if has_package_jan else ("", "")
    if jan_component and (comparison_25mg or inquiry or package_guide or (top_packages and (limited_layout or xofluza))):
        jan_component = jan_component.replace("<dsn-package-jans ", '<dsn-package-jans id="item-jans" ', 1)
    if (key in MOVICOL_STRENGTHS and switch and jan_component and supplemental_trusted
            and not (delist or delist_box or lifecycle_box or discrepancy_box or spec_difference_html or maker_lead)):
        reviewed = movicol_pack(row, matching_manufacturer_notices(
            row, manufacturer_notices, manufacturer_bulletins), manufacturer_bulletins)
        if reviewed and (not limited_layout or (
                '<div class="intro">' in intro and '<section class="summary"' in intro
                and '</section>' in intro.partition('<section class="summary"')[2])):
            if limited_layout:
                # Reuse the original summary and its freshness/share hooks.
                summary_start = intro.index('<section class="summary"')
                summary_end = intro.index('</section>', summary_start) + len('</section>')
                official = intro[summary_start:summary_end]
                tail = intro[summary_end:].removeprefix(package_overview)
                intro = intro[:intro.index('<div class="intro">')]
            else:
                official = ('<section><div class="watch-heading"><h2>厚労省の供給状況</h2>'
                            + watch_control + '</div>' + supply_answer + package_jump + '</section>')
                status_panel = intro = tail = ""
                header = header.replace("💊", '<span class="mvc-logo" aria-hidden="true">✚</span>')
            intro += movicol_intro(row, MOVICOL_STRENGTHS[key], switch, jan_component, reviewed, official, inquiry) + tail
            jan_component = ""
            styles += MOVICOL_STYLE

    watch_name = unicodedata.normalize("NFKC", display_name)
    # 公式案内が後段にあればそちらを優先。なければFAQの前から掲示板へ進める。
    board = BOARD_ENTRY.format(entry="item")
    board_after_notice = bool(lifecycle_box or discrepancy_box or manufacturer_box or hospital_box or delist_box)
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE_ROOT}{esc(image_path)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esc(image_alt)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{SITE_ROOT}{esc(image_path)}">
<meta name="twitter:image:alt" content="{esc(image_alt)}">
<meta name="apple-itunes-app" content="{smart_app_banner}">
<script type="application/ld+json">{breadcrumb_ld}</script>
<script type="application/ld+json">{webpage_ld}</script>
<script src="../analytics.js"></script>
{styles}{jan_assets}{WATCH_STYLE}{BOARD_ENTRY_STYLE}
</head>
<body>
<div class="wrap">
{header}  <main{main_attr}>
  <div class="card">
{intro}{early_packages}{comparison_25mg}{jan_component}{package_overview if key == HILNAMIN_POWDER_KEY and not limited_layout else ""}{official_package_section}{promoted_sections}{status_panel}{tavneos_item.DETAILS if tavneos else ""}{package_overview if not limited_layout and key != HILNAMIN_POWDER_KEY else ""}
{board if not board_after_notice else ""}
{xofluza_questions}{pricing_notice}{tagamet_links}{early_hub_link}{product_supply_link}{variants_html}
    <section class="item-freshness" aria-labelledby="itemFreshnessTitle">
      <h2 id="itemFreshnessTitle">このページが参照したデータ</h2>
      {dataset_context}
      <p class="current-dataset-context">現在のサイト全体の確認：<span class="current-dataset-status">取得前・未確認</span><br>
        現在の厚労省原Excel基準日：<span class="current-mhlw-excel-date">確認できません</span><br>
        現在のサイト取込日：<span class="current-dataset-date">確認できません</span>
      </p>
      <div class="dataset-warning" id="datasetWarning" role="status">
        <p id="datasetWarningText">このページの情報と現在のデータの一致は未確認です。</p>
        <a href="{lp_link}" data-dsn-event="item-web-open">Web版で同じ品目の現在の表示を確認</a>
      </div>
    </section>
{invega_history}{delist_box}{supplemental_checked}{lifecycle_box}{discrepancy_box}{manufacturer_box}{hospital_box}
{board if board_after_notice else ""}
    <div class="watch-card">
      <button class="watch-button" id="watchButton" type="button" aria-pressed="false" aria-describedby="watchNote" data-watch-name="{esc(watch_name)}" hidden>☆ 監視に追加</button>
      <a href="../#watchDashboard">監視リストへ</a>
      <p class="watch-note" id="watchNote">{WATCH_SCOPE}</p>
      <p class="watch-status" id="watchStatus" role="status" aria-atomic="true"></p>
    </div>
    {quick_answers}{topic_box}
    <form class="item-search" id="itemSearchForm" role="search">
      <h2>別の薬も検索</h2>
      <label for="itemSearchInput">薬品名・成分名・メーカー名・YJコード</label>
      <div class="item-search-row">
        <input id="itemSearchInput" type="search" required maxlength="100" autocomplete="off" aria-describedby="itemSearchNote">
        <button type="submit">供給状況を検索</button>
      </div>
      <p class="item-search-note" id="itemSearchNote">検索語はURLの#以降に保持し、アクセス解析には送りません。</p>
    </form>
    <table><tbody>{''.join(detail_rows)}</tbody></table>{spec_difference_html}{gas_spec_note}
    <p class="links">
      <a href="{lp_link}" data-dsn-event="item-web-open">Web版でこの品目を開く{'（同成分・同剤形の一覧つき）' if siblings else ''}</a>
      <a href="{OFFICIAL_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公式システムで品目名・YJコードを再確認</a>
      <a href="{pmda}" target="_blank" rel="noopener" data-dsn-event="official-source-open">PMDAで添付文書を探す</a>
    </p>
{hub_links}
{legacy_share}  </div>
{sib_html}
{ingredient_html}
{category_html}
  <div class="cta">
    <h2>供給状況の変化を、毎日自動でチェック。</h2>
    <p>医薬品供給ナビは厚労省の医薬品供給状況データ約16,000品目を毎日自動更新。Web版は次回アクセス時に監視品目の変化をまとめて確認でき、iOSアプリはプッシュ通知にも対応しています。無料です。</p>
    <a href="{APP_STORE}" data-dsn-event="item-app-store-open">App Storeで入手</a>
    <a class="ghost" href="{lp_link}" data-dsn-event="item-web-open">Web版でこの品目を開く</a>
    <p>開いた品目は、★を押すとこのブラウザの監視リストへ保存できます。</p>
  </div>
  </main>
  <footer>
    <p class="note">本ページは厚生労働省「医療用医薬品供給状況」の公表データをもとに毎日自動生成される非公式の情報であり、厚生労働省および各製薬企業とは関係ありません。公表と実際の流通状況にタイムラグが生じる場合があります。医薬品の使用・変更は必ず医師・薬剤師にご相談ください。</p>
    <p>サイト全体の公開データ基準日（サイト取込日） <span class="dataset-date" aria-live="polite">{esc(dataset_date or "確認できません")}</span>｜<a href="{SITE_ROOT}">医薬品供給ナビ</a></p>
    <p><a href="../guides/how-to-check-drug-supply.html">データの見方・確認手順</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></p>
  </footer>
</div>
<script>
(function(){{
  const watchButton = document.getElementById("watchButton");
  const watchStatus = document.getElementById("watchStatus");
  const watchQuick = document.getElementById("watchQuick");
  const watchQuickStatus = document.getElementById("watchQuickStatus");
  const watchQuickLink = document.getElementById("watchQuickLink");
  const watchName = watchButton?.dataset.watchName;
  const watchKey = {json.dumps(key, ensure_ascii=True)};
  function readWatchKeys(){{
    try{{
      const raw = localStorage.getItem("favDrugKeysV2");
      if(raw === null) return new Set();
      const saved = JSON.parse(raw);
      if(Array.isArray(saved) && saved.every(k => typeof k === "string" && k.trim())) return new Set(saved);
    }}catch(error){{ /* 読み込み失敗時は空のリストで上書きしない。 */ }}
    return null;
  }}
  let watchKeys = readWatchKeys();
  function syncWatchButton(message = "", quick = false){{
    if(!watchButton) return;
    const watching = watchKeys !== null && watchKeys.has(watchKey);
    for(const control of [watchButton, watchQuick]){{
      control.classList.toggle("on", watching);
      if(watchKeys === null){{
        control.removeAttribute("aria-pressed");
        control.textContent = "監視状態を再確認";
      }}else{{
        control.setAttribute("aria-pressed", String(watching));
        control.textContent = watching ? "★ 監視中（解除）" : "☆ 監視に追加";
      }}
      control.setAttribute("aria-label", control.textContent + "　" + watchName);
    }}
    watchQuickLink.hidden = !watching;
    const error = watchKeys === null ? "監視リストを読み込めません。保存設定をご確認ください。" : "";
    const summary = error || (watching ? "監視対象　" + watchName : "");
    // 同じ品目の上下両方を更新し、操作した側だけで結果を読み上げる。
    watchStatus.setAttribute("aria-live", quick ? "off" : "polite");
    watchQuickStatus.setAttribute("aria-live", quick ? "polite" : "off");
    watchStatus.textContent = (!quick && message) || summary;
    watchQuickStatus.textContent = (quick && message) || summary;
  }}
  function toggleItemWatch(event){{
    const quick = event.currentTarget === watchQuick;
    const previous = watchKeys;
    watchKeys = readWatchKeys();
    if(watchKeys === null || previous === null) return syncWatchButton("", quick);
    // 他のタブで同じ品目が変更済みなら、逆の操作をせずに表示を追従させる。
    if(previous.has(watchKey) !== watchKeys.has(watchKey)){{
      return syncWatchButton("別の画面で監視状態が変更されました。", quick);
    }}
    const adding = !watchKeys.has(watchKey);
    const next = new Set(watchKeys);
    adding ? next.add(watchKey) : next.delete(watchKey);
    try{{
      localStorage.setItem("favDrugKeysV2", JSON.stringify(Array.from(next)));
    }}catch(error){{
      return syncWatchButton("保存できませんでした。ブラウザの設定や空き容量をご確認ください。", quick);
    }}
    watchKeys = next;
    syncWatchButton(watchName + (adding ? "を監視に追加しました。" : "の監視を解除しました。"), quick);
    if(adding && window.dsnTrack) window.dsnTrack("item-watchlist-add");
  }}
  if(watchButton && watchQuick){{
    syncWatchButton();
    watchQuick.parentElement.hidden = watchButton.hidden = false;
    watchButton.addEventListener("click", toggleItemWatch);
    watchQuick.addEventListener("click", toggleItemWatch);
  }}
  function refreshWatch(){{
    watchKeys = readWatchKeys();
    syncWatchButton();
  }}
  addEventListener("pageshow", function(event){{
    if(event.persisted) refreshWatch();
  }});
  addEventListener("storage", function(event){{
    if(event.key === "favDrugKeysV2" || event.key === null) refreshWatch();
  }});
  const itemSearchForm = document.getElementById("itemSearchForm");
  const itemSearchInput = document.getElementById("itemSearchInput");
  if(itemSearchInput) itemSearchInput.addEventListener("input", function(){{
    itemSearchInput.setCustomValidity("");
  }});
  if(itemSearchForm) itemSearchForm.addEventListener("submit", function(event){{
    event.preventDefault();
    const query = itemSearchInput ? itemSearchInput.value.trim() : "";
    if(!query){{
      if(itemSearchInput){{
        itemSearchInput.setCustomValidity("検索する薬品名などを入力してください。");
        itemSearchInput.reportValidity();
      }}
      return;
    }}
    if(window.dsnTrack) window.dsnTrack("search-cta-open");
    location.href = {json.dumps(SITE_ROOT)} + "#q=" + encodeURIComponent(query);
  }});
  const button = document.getElementById("shareButton");
  const status = document.getElementById("shareStatus");
  if(button) button.addEventListener("click", async function(){{
    const url = new URL(location.href);
    url.searchParams.set("src", "share");
    try{{
      if(navigator.share) await navigator.share({{title:document.title, url:url.href}});
      else await navigator.clipboard.writeText(url.href);
      status.textContent = navigator.share ? "共有しました。" : "共有用リンクをコピーしました。";
      if(window.dsnTrack) window.dsnTrack("item-share-success");
    }}catch(error){{
      if(error && error.name !== "AbortError") status.textContent = "共有できませんでした。URL欄からリンクをコピーしてください。";
    }}
  }});
  const datasetWarning = document.getElementById("datasetWarning");
  const datasetWarningText = document.getElementById("datasetWarningText");
  const pageDatasetReference = {dataset_reference};
  const datasetController = new AbortController();
  const DATASET_CHECK_TIMEOUT_MS = 30000;
  let datasetTimer;
  function validIsoDay(value){{
    if(typeof value !== "string" || !/^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$/.test(value) || value.startsWith("0000-")) return false;
    const timestamp = Date.parse(value + "T00:00:00Z");
    return Number.isFinite(timestamp) && new Date(timestamp).toISOString().slice(0, 10) === value;
  }}
  function readDatasetReference(version){{
    if(!version || typeof version !== "object" || Array.isArray(version)) return null;
    const raw = version.version;
    const identifier = typeof raw === "string" ? raw.trim()
      : typeof raw === "number" && Number.isSafeInteger(raw) ? String(raw) : "";
    if(!/^[0-9]{{8,14}}$/.test(identifier)) return null;
    const note = typeof version.note === "string" ? version.note : "";
    const text = note + " " + identifier;
    const match = text.match(/(\\d{{4}})年(\\d{{1,2}})月(\\d{{1,2}})日/) || text.match(/(\\d{{4}})-(\\d{{1,2}})-(\\d{{1,2}})/) || text.match(/\\b(\\d{{4}})(\\d{{2}})(\\d{{2}})\\d*\\b/);
    const imported = match ? match[1] + "-" + String(match[2]).padStart(2,"0") + "-" + String(match[3]).padStart(2,"0") : "";
    const source = version.mhlw_excel_date;
    if(!validIsoDay(imported) || !validIsoDay(source) || source > imported
      || identifier.slice(0,8) !== imported.replaceAll("-", "")) return null;
    return {{version:identifier, imported:imported, source:source}};
  }}
  function showCurrentDataset(imported, source, status){{
    document.querySelectorAll(".current-dataset-date").forEach(function(node){{ node.textContent = imported; }});
    document.querySelectorAll(".current-mhlw-excel-date").forEach(function(node){{ node.textContent = source; }});
    document.querySelectorAll(".current-dataset-status").forEach(function(node){{ node.textContent = status; }});
  }}
  function warnDataset(message){{
    datasetWarningText.textContent = message;
    datasetWarning.hidden = false;
  }}
  // ヘッダーとJSON本文の完了をひとつの期限で囲む。取得中は静的な参照日を変更しない。
  const datasetRequest = (async function(){{
    const response = await fetch("../version.json", {{cache:"no-cache", signal:datasetController.signal}});
    if(!response.ok) throw new Error("version");
    const cached = response.headers.get("X-DSN-Source") === "cache";
    const reference = readDatasetReference(await response.json());
    if(!reference) throw new Error("invalid version");
    return {{reference:reference, cached:cached}};
  }})();
  const datasetDeadline = new Promise(function(resolve, reject){{
    datasetTimer = setTimeout(function(){{
      datasetController.abort();
      reject(new Error("version timeout"));
    }}, DATASET_CHECK_TIMEOUT_MS);
  }});
  // 遅着した取得処理はDOMに触れず、先に確定した結果だけを表示する。
  Promise.race([datasetRequest, datasetDeadline])
    .then(function(result){{
      if(result.cached){{
        showCurrentDataset("確認できません", "確認できません", "前回取得分のため現在の情報は未確認です。");
        warnDataset("オフライン等で前回取得分が返されたため、このページの情報と現在のデータの一致は未確認です。接続後に再読み込みしてください。");
        return;
      }}
      const current = result.reference;
      const same = validIsoDay(pageDatasetReference.imported) && validIsoDay(pageDatasetReference.source)
        && pageDatasetReference.version && current.version === pageDatasetReference.version
        && current.imported === pageDatasetReference.imported && current.source === pageDatasetReference.source;
      showCurrentDataset(current.imported, current.source, same
        ? "参照したデータ識別子・日付が一致しました。品目の供給内容は再取得していません。"
        : "全体情報は取得しましたが、表示中の品目情報との一致は未確認です。");
      const ageDays = Math.floor((Date.now() - Date.parse(current.imported + "T00:00:00+09:00")) / 86400000);
      if(!same){{
        warnDataset("このページの情報と現在のデータの一致は未確認です。Web版で同じ品目の現在の表示を再確認してください。");
      }}else if(ageDays < 0){{
        warnDataset("取得した基準日と端末日時の整合を確認できません。このページの情報と現在のデータの一致は未確認です。");
      }}else if(ageDays >= 7){{
        warnDataset("公開データ基準日が7日以上更新されていません。現在の供給状況はWeb版・厚生労働省公式・メーカー案内で再確認してください。");
      }}else{{
        datasetWarning.hidden = true;
      }}
    }})
    .catch(function(){{
      showCurrentDataset("確認できません", "確認できません", "現在の全体データの確認情報を取得できません。");
      warnDataset("現在の全体データを確認できません。このページの情報と現在のデータの一致は未確認です。");
    }})
    .finally(function(){{ clearTimeout(datasetTimer); }});
}})();
</script>
<script data-goatcounter="https://kt1007.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body>
</html>
"""


def index_html(entries, dataset_date, version_metadata=None):
    """items/index.html — ステータス別の全ページ一覧(クローラーの巡回起点)。"""
    sections = []
    order = ["limited", "stopped", "ended", "ok"]
    heads = {
        "limited": "厚労省公表区分が限定出荷の品目",
        "stopped": "厚労省公表区分が供給停止の品目",
        "ended": "厚労省公表区分が販売中止の品目",
        "ok": "厚労省公表区分が通常出荷の品目",
    }
    for stk in order:
        group = sorted([e for e in entries if e["status"] == stk],
                       key=lambda e: e.get("display_name", e["name"]))
        if not group:
            continue
        lis = "".join(
            f'<li><a href="{e["key"]}.html">{esc(e.get("display_name", e["name"]))}</a>'
            f'<span class="mk">{esc(e["maker"])}｜厚労省：{esc(STATUSES[e["status"]]["label"])}'
            f'{("／" + esc("／".join(e.get("supplements", [])))) if e.get("supplements") else ""}'
            f'{("／" + esc(e["regulatory_note"])) if e.get("regulatory_note") else ""}</span></li>'
            for e in group)
        sections.append(
            f'<section><h2>{heads[stk]}（{len(group):,}品目）</h2><ul>{lis}</ul></section>')
    hub_cards = "".join(
        f'<a class="hub-card" href="{slug}.html"><strong>{esc(config["label"])}</strong>'
        f'<span>{sum(slug in e.get("hubs", []) for e in entries):,}品目</span></a>'
        for slug, config in ITEM_HUBS.items())
    title = "品目別の供給状況一覧｜医薬品供給ナビ"
    desc = ("厚生労働省公表の供給区分と、検証済みメーカー公式案内を分けて確認できる医療用医薬品一覧。"
            "供給停止・限定出荷・販売中止予定などを毎日自動更新しています。")
    # 個別ページ側と同じ階層を示す。item のURLは canonical と揃えること
    breadcrumb_ld = ld_json({
        "@context": "https://schema.org", "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ", "item": SITE_ROOT},
            {"@type": "ListItem", "position": 2, "name": "品目別の供給状況",
             "item": SITE_ROOT + "items/index.html"},
        ]})
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{SITE_ROOT}items/index.html">
<meta name="apple-itunes-app" content="app-id=6777696446">
<script type="application/ld+json">{breadcrumb_ld}</script>
<script src="../analytics.js"></script>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:"Hiragino Sans","Hiragino Kaku Gothic ProN","Yu Gothic",Meiryo,sans-serif;color:#1C2A44;background:#F6F9FE;line-height:1.7}}
.wrap{{max-width:860px;margin:0 auto;padding:24px 18px 56px}}
h1{{font-size:22px;margin:14px 0 6px}}
.lede{{font-size:14px;color:#5A6B8C;margin-bottom:26px}}
.dataset-context{{font-size:13px;color:#5A6B8C;margin:-14px 0 26px}}
.guide{{font-size:13px;margin:-16px 0 26px}}.guide a{{color:#2F63E8;font-weight:700}}
.site a{{color:#2F63E8;text-decoration:none;font-weight:700;font-size:15px}}
.hub-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px;margin:0 0 30px}}
.hub-card{{display:flex;justify-content:space-between;gap:8px;align-items:center;background:#fff;border:1px solid #CFDBF2;border-radius:12px;padding:12px 14px;color:#2F63E8;text-decoration:none}}
.hub-card span{{color:#5A6B8C;font-size:12px;white-space:nowrap}}
section{{margin-bottom:30px}}
h2{{font-size:16px;margin-bottom:10px}}
ul{{list-style:none;display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px}}
li{{background:#fff;border:1px solid #E3EAF6;border-radius:10px;padding:9px 12px;font-size:13.5px}}
li a{{color:#2F63E8;text-decoration:none;font-weight:600}}
.mk{{display:block;font-size:11.5px;color:#5A6B8C}}
footer{{font-size:12px;color:#5A6B8C;text-align:center;margin-top:30px}}
</style>
</head>
<body>
<div class="wrap">
  <header class="site"><a href="{SITE_ROOT}">💊 医薬品供給ナビ</a></header>
  <main>
    <h1>品目別の供給状況一覧</h1>
    <p class="lede">{esc(desc)}</p>
    {dataset_dates_html(dataset_date, version_metadata)}
    <p class="guide"><a href="../guides/how-to-check-drug-supply.html">出荷調整の理由・代替検討・PMDA情報の確認手順</a></p>
    <nav class="hub-grid" aria-label="状態別の品目一覧">{hub_cards}</nav>
    {''.join(sections)}
  </main>
  <footer>出典: 厚生労働省「医療用医薬品供給状況」｜<a href="{SITE_ROOT}">医薬品供給ナビ</a>｜<a href="../about.html">運営情報・編集方針</a></footer>
</div>
<script data-goatcounter="https://kt1007.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body>
</html>
"""


HUB_FILTER_STYLE = """
.hub-filter{background:rgba(255,255,255,.88);border:1px solid #CFDBF2;border-radius:16px;padding:18px;margin:0 0 22px;box-shadow:0 8px 24px rgba(47,99,232,.05)}
.hub-filter label{display:block;font-size:15px;font-weight:700;margin-bottom:6px}
.filter-hint,.filter-count{font-size:12.5px;color:#5A6B8C}
.filter-controls{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}
.filter-controls input{flex:1 1 230px;min-width:0;min-height:44px;padding:10px 12px;border:1px solid #B6C8EB;border-radius:10px;font:inherit;background:#fff;color:#1C2A44}
.filter-controls button{min-height:44px;padding:10px 16px;border:1px solid #B6C8EB;border-radius:10px;font:inherit;font-weight:700;color:#2F63E8;background:#fff;cursor:pointer}
.filter-controls button:disabled{color:#5A6B8C;cursor:default}
.filter-controls input:focus-visible,.filter-controls button:focus-visible{outline:3px solid #2F63E8;outline-offset:2px}
.hub-filter :is(.price-filter,.outlook-filter){display:flex;align-items:center;gap:10px;min-height:44px;font-size:14px;cursor:pointer}
:is(.price-filter,.outlook-filter) input{flex:none;width:20px;height:20px;margin:0;accent-color:#2F63E8}
:is(.price-filter,.outlook-filter) input:focus-visible{outline:3px solid #2F63E8;outline-offset:3px}
.price-note{font-size:13px;color:#5A6B8C;margin:14px 0}
.filter-empty{margin-top:10px;font-size:13px;color:#5A6B8C}
.filter-reset{margin-top:6px;min-height:44px;padding:8px 12px;border:1px solid #B6C8EB;border-radius:10px;color:#264d93;background:#fff;font:inherit;font-size:14px;font-weight:700;cursor:pointer}
.filter-reset:focus-visible{outline:3px solid #2F63E8;outline-offset:2px}
#hubItems li[hidden]{display:none}
.supplemental-group[hidden]{display:none}
"""

HUB_FILTER_SCRIPT = r"""<script>
(function(){
  "use strict";
  const panel = document.getElementById("hubFilter");
  const list = document.getElementById("hubItems");
  const input = document.getElementById("hubFilterInput");
  const clear = document.getElementById("hubFilterClear");
  const count = document.getElementById("hubFilterCount");
  const empty = document.getElementById("hubFilterEmpty");
  const priceOnly = document.getElementById("hubFilterPriceOnly");
  const priceLabel = document.getElementById("hubPriceLabel");
  const outlookOnly = document.getElementById("hubFilterOutlookOnly");
  const resetButton = document.getElementById("hubFilterOutlookReset") ?? document.getElementById("hubFilterPriceReset");
  const resetFilter = outlookOnly ?? priceOnly;
  const outlookLabel = document.getElementById("hubOutlookLabel");
  const outlookPeer = document.getElementById("hubOutlookPeer");
  const outlookPeerHref = outlookPeer?.getAttribute("href");
  const outlookSiteSearch = document.getElementById("hubOutlookSiteSearch");
  if(!panel || !list || !input || !clear || !count || !empty) return;
  function syncSearchLinks(query = ""){
    if(!outlookPeerHref && !outlookSiteSearch) return;
    const checked = outlookOnly?.checked;
    const params = new URLSearchParams();
    if(query) params.set("q", query);
    if(outlookPeerHref){
      outlookPeer.href = outlookPeerHref + (checked ? "?outlook=1" : "") + (query ? "#" + params : "");
    }
    if(outlookSiteSearch){
      if(checked) params.set("f", "outlook");
      outlookSiteSearch.href = "../#" + (params.toString() || "demo");
    }
  }
  function showAll(){
    Array.from(list.querySelectorAll("li")).forEach(function(row){ row.hidden = false; });
    Array.from(list.querySelectorAll(".supplemental-group")).forEach(function(group){ group.hidden = false; });
    panel.hidden = true;
    empty.hidden = true;
    if(priceOnly) priceOnly.checked = false;
    if(outlookOnly) outlookOnly.checked = false;
    syncSearchLinks();
  }
  function normalize(value){
    return String(value || "").normalize("NFKC").toLowerCase()
      .replace(/[ぁ-ゖ]/g, function(c){ return String.fromCharCode(c.charCodeAt(0) + 0x60); });
  }
  try{
    const entries = Array.from(list.querySelectorAll("li")).map(function(row){
      return {row:row, text:normalize(row.getAttribute("data-search") || row.textContent),
        priceInfo:row.getAttribute("data-price-info") === "1",
        outlook:row.getAttribute("data-outlook") === "1"};
    });
    let appliedValue = null;
    function applyFilter(){
      const terms = normalize(input.value).trim().split(/\s+/).filter(Boolean);
      let shown = 0;
      let matchingRows = 0;
      let matchingOutlooks = 0;
      let matchingPrices = 0;
      entries.forEach(function(entry){
        const matchesSearch = terms.every(function(term){ return entry.text.includes(term); });
        if(matchesSearch) matchingRows += 1;
        if(matchesSearch && entry.outlook) matchingOutlooks += 1;
        if(matchesSearch && entry.priceInfo) matchingPrices += 1;
        const visible = matchesSearch && (!outlookOnly?.checked || entry.outlook)
          && (!priceOnly?.checked || entry.priceInfo);
        entry.row.hidden = !visible;
        if(visible) shown += 1;
      });
      if(outlookLabel){
        outlookLabel.textContent = "見込み時期あり（" + matchingOutlooks.toLocaleString("ja-JP") + "品目）";
      }
      if(priceLabel){
        priceLabel.textContent = "厚労省の薬価削除予定・経過措置期限あり（"
          + matchingPrices.toLocaleString("ja-JP") + "品目）";
      }
      Array.from(list.querySelectorAll(".supplemental-group")).forEach(function(group){
        group.hidden = !Array.from(group.querySelectorAll("li")).some(function(row){ return !row.hidden; });
      });
      count.textContent = shown.toLocaleString("ja-JP") + " / "
        + entries.length.toLocaleString("ja-JP") + "品目を表示";
      empty.hidden = shown !== 0;
      if(resetButton){
        const canExpand = shown === 0 && resetFilter?.checked && matchingRows > 0;
        const filterName = outlookOnly ? "見込み時期の条件" : "薬価の条件";
        empty.textContent = canExpand ? filterName + "に該当する品目はありません。" : "この一覧に該当する品目はありません。";
        resetButton.hidden = !canExpand;
        if(canExpand) resetButton.textContent = "絞り込みを外して" + matchingRows.toLocaleString("ja-JP") + "品目を表示";
      }
      clear.disabled = input.value.length === 0 && !priceOnly?.checked && !outlookOnly?.checked;
      syncSearchLinks(input.value.trim());
      appliedValue = input.value;
    }
    function safelyApplyFilter(){
      try{ applyFilter(); }catch(error){ showAll(); }
    }
    function syncOutlookUrl(){
      if(!outlookOnly || typeof window === "undefined") return;
      try{
        const url = new URL(window.location.href);
        if(outlookOnly.checked){
          if(url.searchParams.get("outlook") === "1") return;
          url.searchParams.set("outlook", "1");
        }else{
          if(!url.searchParams.has("outlook")) return;
          url.searchParams.delete("outlook");
        }
        window.history.replaceState(window.history.state, "", url);
      }catch(error){ /* The filter still works if the URL cannot be changed. */ }
    }
    input.addEventListener("input", safelyApplyFilter);
    input.addEventListener("compositionend", function(){
      setTimeout(function(){
        if(input.value !== appliedValue) safelyApplyFilter();
      }, 0);
    });
    function applyFilterAndUrl(){
      safelyApplyFilter();
      syncOutlookUrl();
    }
    if(priceOnly) priceOnly.addEventListener("change", safelyApplyFilter);
    if(outlookOnly && typeof window !== "undefined"){
      const url = new URL(window.location.href);
      outlookOnly.checked = url.searchParams.get("outlook") === "1";
      const transferred = new URLSearchParams(url.hash.slice(1));
      if(transferred.has("q")){
        input.value = transferred.get("q");
        // 検索語は切替時だけ引き継ぎ、以後はこの一覧内で編集する。
        transferred.delete("q");
        url.hash = transferred.toString();
        try{ window.history.replaceState(window.history.state, "", url); }
        catch(error){ /* A blocked history change must not prevent search. */ }
      }
      outlookOnly.addEventListener("change", applyFilterAndUrl);
    }
    resetButton?.addEventListener("click", function(){
      resetFilter.checked = false;
      applyFilterAndUrl();
      if(!panel.hidden) resetFilter.focus({preventScroll:true});
    });
    clear.addEventListener("click", function(){
      input.value = "";
      if(priceOnly) priceOnly.checked = false;
      if(outlookOnly) outlookOnly.checked = false;
      safelyApplyFilter();
      syncOutlookUrl();
      input.focus();
    });
    function applyPriceEntry(){
      if(priceOnly && typeof window !== "undefined" && window.location.hash === "#price-info"){
        priceOnly.checked = true;
        safelyApplyFilter();
      }
    }
    applyFilter();
    panel.hidden = false;
    applyPriceEntry();
    if(priceOnly && typeof window !== "undefined") window.addEventListener("hashchange", applyPriceEntry);
  }catch(error){ showAll(); }
})();
</script>"""


def hub_supply_evidence(entry):
    """出荷対応・理由・解除見込みの公表欄を、区分や日付へ推定せず表示する。"""
    label = "解除見込み" if entry["status"] == "limited" else "解消見込み"
    outlook = ((f"{label}（品目全体）", "release_period") if entry.get("release_period")
               else ("解除・解消見込み（公表区分）", "release"))
    fields = (("出荷対応（厚労省原文）", "supply_raw"), ("理由（公表欄）", "reason"), outlook)
    missing = "公表欄の記載なし（詳細・原典で確認）"
    return '<dl class="hub-evidence">' + "".join(
        f'<div><dt>{label}</dt><dd>{esc(entry.get(field) or missing)}</dd></div>'
        for label, field in fields) + '</dl>'


def hub_identity_html(entry):
    """規格と正式YJの原値だけを短く示し、URLキーをコードとして推定しない。"""
    parts = []
    spec = str(entry.get("spec") or "").strip()
    if spec:
        parts.append(f'規格：{esc(spec)}')
    yj = str(entry.get("yj_raw") or "").strip()
    if FORMAL_YJ_RE.fullmatch(yj):
        parts.append(f'YJコード：{esc(yj)}')
    return '<span class="hub-identity">' + '｜'.join(parts) + '</span>' if parts else ""


def limited_search_aliases(entry):
    """実際の販売名から、剤形を省いた規格付き呼称だけを検索用に作る。"""
    name = unicodedata.normalize("NFKC", entry["name"]).lower().split("「", 1)[0]
    compact = re.sub(r"(?:配合内用剤|配合錠|配合顆粒|塩酸塩)(?=(?:ld|hd|od|ap|bp)(?![a-z]))", "", name)
    compact = re.sub(r"(?<![0-9.])(?:錠|カプセル|細粒|顆粒|テープ)(?=[0-9])", "", compact)
    aliases = [compact] if name != compact else []
    if any("東和薬品" in (entry.get(field) or "") for field in ("maker", "manufacturer")):
        aliases.append("トウワ")
    return aliases


def hub_html(slug, entries, dataset_date, version_metadata=None):
    """検索者とクローラーの両方に文脈を示す状態別の静的一覧。"""
    config = ITEM_HUBS[slug]
    group = [entry for entry in entries if slug in entry.get("hubs", [])]
    if slug in {"resumed", "recent-restrictions"}:
        group.sort(key=lambda entry: (
            (entry.get("latest_change") or {}).get("iso_date", ""),
            entry.get("display_name", entry["name"]),
        ), reverse=True)
    else:
        group.sort(key=lambda entry: entry.get("display_name", entry["name"]))

    searchable = slug in FILTERABLE_HUB_SLUGS
    items = []
    item_markup = {}
    for entry in group:
        change = entry.get("latest_change") or {}
        change_note = ""
        if slug in {"resumed", "recent-restrictions"} and entry.get("transition"):
            day, previous, current = entry["transition"]
            change_note = (f'｜{esc(previous)}から{esc(current)}へ変更 '
                           f'<time datetime="{esc(day)}">{esc(day)}</time> 検知')
        elif slug == "resumed" and change.get("iso_date"):
            change_note = f'｜通常出荷へ変更 {esc(change["iso_date"])}'
        elif slug == "recent-restrictions" and change.get("iso_date"):
            change_note = (f'｜{esc(STATUSES[entry["status"]]["label"])}へ変更 '
                           f'{esc(change["iso_date"])}')
        update_note = f'｜品目行更新 {esc(entry["updated"])}' if entry.get("updated") else ""
        search_attr = ""
        if searchable:
            search_text = " ".join(dict.fromkeys(
                str(entry.get(field) or "") for field in (
                    "key", "name", "display_name", "ingredient", "spec", "maker", "manufacturer")))
            if slug == "limited":
                search_text = " ".join([search_text, *limited_search_aliases(entry)])
            if slug == "supplemental":
                search_text += " " + " ".join(entry.get("supplements") or [])
                if entry.get("delist"):
                    search_text += " 薬価削除予定 経過措置 " + str(entry.get("transition_deadline") or "")
                lifecycle = entry.get("lifecycle") or {}
                search_text += " " + str(lifecycle.get("source_title") or "")
                if not lifecycle.get("source_changed") and (not lifecycle.get("supply_end_source_url") or lifecycle.get("supply_end_source_url") == lifecycle.get("source_url")):
                    search_text += " " + " ".join(str(lifecycle.get(field) or "") for field in (
                        "supply_end_expected", "supply_end_note"))
            search_attr = f' data-search="{esc(search_text)}"'
            if slug in {"limited", "stopped"} and entry.get("release_period"):
                search_attr += ' data-outlook="1"'
            if slug == "supplemental":
                search_attr += f' data-price-info="{1 if entry.get("delist") else 0}"'
        rendered = (
            f'<li{search_attr}><a href="{entry["key"]}.html">'
            f'{esc(entry.get("display_name", entry["name"]))}</a>'
            f'{hub_identity_html(entry)}'
            f'<span>{esc(entry["maker"])}｜現在の厚労省区分：'
            f'{esc(STATUSES[entry["status"]]["label"])}{change_note}{update_note}</span>'
            f'{hub_supply_evidence(entry) if slug in {"limited", "stopped"} else ""}'
            f'{supplemental_entry_html(entry) if slug == "supplemental" else ""}</li>')
        items.append(rendered)
        item_markup[entry["key"]] = rendered

    title = f'{config["h1"]}｜医薬品供給ナビ'
    url = f'{SITE_ROOT}items/{slug}.html'
    outlook_peer_slug = {"limited": "stopped", "stopped": "limited"}.get(slug)
    outlook_hub = outlook_peer_slug is not None
    other_hub_links = []
    for other_slug, other in ITEM_HUBS.items():
        if other_slug == outlook_peer_slug:
            continue
        current = ' aria-current="page"' if other_slug == slug else ""
        count = sum(other_slug in entry.get("hubs", []) for entry in entries)
        other_hub_links.append(
            f'<a href="{other_slug}.html"{current}>'
            f'{esc(other["label"])}（{count:,}）</a>')
    other_hubs = "".join(other_hub_links)
    structured = ld_json({
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "医薬品供給ナビ",
                     "item": SITE_ROOT},
                    {"@type": "ListItem", "position": 2, "name": "品目別の供給状況",
                     "item": SITE_ROOT + "items/index.html"},
                    {"@type": "ListItem", "position": 3, "name": config["label"],
                     "item": url},
                ],
            },
            {
                "@type": "CollectionPage", "name": config["h1"], "url": url,
                "description": config["description"],
                "dateModified": max(dataset_date, HUB_TEMPLATE_LASTMOD),
            },
        ],
    })
    filter_markup = ""
    price_filter_markup = ""
    outlook_filter_markup = ""
    if outlook_hub:
        outlook_count = sum(bool(entry.get("release_period")) for entry in group)
        outlook_filter_markup = f'''
      <label class="outlook-filter">
        <input id="hubFilterOutlookOnly" type="checkbox" aria-controls="hubItems">
        <span id="hubOutlookLabel">見込み時期あり（{outlook_count:,}品目）</span>
      </label>'''
    price_note = ""
    if slug == "supplemental":
        price_count = sum(bool(entry.get("delist")) for entry in group)
        sales_price_count = sum(bool(entry.get("delist"))
                                and supplemental_bucket(entry) == "sales-notices"
                                for entry in group)
        price_note = (f'\n      <p class="price-note">厚労省データの薬価削除予定・経過措置期限は、全体で{price_count:,}品目に収録しています。'
                      f'そのうち{sales_price_count:,}品目は「販売中止の案内・公表区分がある品目」欄に掲載しています。'
                      '薬価削除済み、製造・販売の終了や終了日を示すものではありません。</p>'
                      '\n      <p class="filter-hint" id="hubFilterPriceHint">検索語とこの条件の両方を満たす品目を、すべての掲載欄から表示します。'
                      'メーカー案内だけの経過措置情報は、原文も別に確認してください。</p>')
        price_filter_markup = f'''
      <label class="price-filter">
        <input id="hubFilterPriceOnly" type="checkbox" aria-describedby="hubFilterPriceHint" aria-controls="hubItems">
        <span id="hubPriceLabel">厚労省の薬価削除予定・経過措置期限あり（{price_count:,}品目）</span>
      </label>'''
    if searchable:
        example = "例：モビコールLD" if slug == "limited" else "例：薬品名 メーカー"
        reset_id = "hubFilterOutlookReset" if outlook_hub else "hubFilterPriceReset"
        filter_markup = f'''
    <section class="hub-filter" id="hubFilter" hidden aria-label="この一覧内の検索">
      <label for="hubFilterInput">この一覧内を検索</label>
      <p class="filter-hint" id="hubFilterHint">薬品名・成分名・メーカー名・YJコード</p>
      <div class="filter-controls">
        <input id="hubFilterInput" type="search" placeholder="{example}" autocomplete="off" aria-describedby="hubFilterHint" aria-controls="hubItems">
        <button id="hubFilterClear" type="button" disabled>クリア</button>
      </div>{price_filter_markup}{outlook_filter_markup}
      <p class="filter-count" id="hubFilterCount" role="status" aria-live="polite" aria-atomic="true">{len(group):,} / {len(group):,}品目を表示</p>
      <p class="filter-empty" id="hubFilterEmpty" hidden>この一覧に該当する品目はありません。</p>
      <button class="filter-reset" id="{reset_id}" type="button" aria-controls="hubItems" hidden>絞り込みを外す</button>
    </section>'''
    list_id = ' id="hubItems"' if searchable else ""
    list_markup = f'<ul{list_id}>{"".join(items)}</ul>'
    supplemental_navigation = ""
    if slug == "supplemental":
        buckets = [
            ("sales-notices", "販売中止の案内・公表区分がある品目", "メーカーの全製品中止案内、または厚労省の販売中止区分を収録した品目です。出典は各品目で区別しています。一部包装だけの中止・販売移管は全製品の中止と分けて扱います。薬価削除予定がある場合は同じ品目に併記しています。"),
            ("delisting", "薬価削除予定・経過措置期限がある品目", "厚労省の薬価削除予定区分または経過措置期限が収録され、上のメーカー中止案内には掲載していない品目です。販売・製造の終了日を推定する一覧ではありません。"),
            ("maker-notices", "その他のメーカー補足がある品目", "メーカーの供給案内などを厚労省の現在区分と分けて確認する品目です。販売・製造の中止とは限りません。"),
        ]
        sections, links = [], []
        for bucket, heading, explanation in buckets:
            members = [entry for entry in group if supplemental_bucket(entry) == bucket]
            if not members:
                continue
            links.append(f'<a href="#{bucket}">{esc(heading)}（{len(members):,}）</a>')
            sections.append(f'<section class="supplemental-group" id="{bucket}" aria-labelledby="{bucket}-title">'
                            f'<h2 id="{bucket}-title">{esc(heading)}（収録 {len(members):,}品目）</h2>'
                            f'<p class="group-note">{esc(explanation)}</p><ul>'
                            + "".join(item_markup[entry["key"]] for entry in members) + '</ul></section>')
        supplemental_navigation = '<nav class="entry-nav" aria-label="補足情報の種類から探す">' + "".join(links) + '</nav>'
        list_markup = '<div id="hubItems">' + "".join(sections) + '</div>'
    discontinuation_link = (f'      <a href="{DISCONTINUATION_GUIDE}">販売中止・製造中止・薬価削除の確認方法</a>\n'
                           if slug == "supplemental" else "")
    price_source_link = (f'      <a href="{MHLW_PRICE_LIST_URL}" target="_blank" rel="noopener" '
                         'data-dsn-event="official-source-open">厚労省の薬価基準・経過措置資料</a>\n'
                         if slug == "supplemental" else "")
    evidence_note = ('''<p class="evidence-note">理由と解除・解消見込みは公表欄の記載です。「あり」だけでは具体的な解除日を示しません。
<a href="../guides/how-to-check-drug-supply.html#resumption">解除見込みとメーカー案内を確認する方法</a></p>'''
                     if slug in {"limited", "stopped"} else "")
    outlook_links = ""
    if outlook_hub:
        outlook_links = f'''
    <nav class="entry-nav outlook-list-links" aria-label="一覧の切り替えとサイト内検索">
      <span class="hub-nav"><a href="{outlook_peer_slug}.html" id="hubOutlookPeer">{STATUSES[outlook_peer_slug]["label"]}一覧</a></span>
      <a href="../#demo" id="hubOutlookSiteSearch" data-dsn-event="search-cta-open">サイト全体を検索</a>
    </nav>'''
    search_in_navigation = ('' if outlook_hub else
                            '      <a href="../#demo" data-dsn-event="search-cta-open">薬品名・メーカー名で検索</a>\n')
    hub_navigation = f'''    <nav class="entry-nav" aria-label="医薬品の探し方と確認方法">
{search_in_navigation}      <a href="../ingredients/index.html">成分別に確認</a>
      <a href="../categories/index.html">薬効分類別に確認</a>
      <a href="../guides/how-to-check-drug-supply.html">出荷調整の意味・確認方法</a>
{discontinuation_link}      <a href="{OFFICIAL_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚労省の公式システムで供給区分を確認</a>
{price_source_link}    </nav>
    <nav class="hub-nav" aria-label="状態別の品目一覧">{other_hubs}</nav>'''
    notice = (f'<p class="notice">{esc(config["intro"])} '
              '医薬品の使用・変更は、公式情報を確認したうえで医師・薬剤師等の専門職が判断してください。</p>')
    if searchable:
        source_date = mhlw_excel_date(version_metadata, dataset_date) or "確認できません"
        heading = {
            "limited": "限定出荷一覧",
            "supplemental": "販売中止・薬価削除予定・メーカー補足",
        }.get(slug, config["h1"])
        guide_notice = f'\n      {notice}' if slug != "limited" else ""
        guide_evidence = f'\n      {evidence_note}' if evidence_note else ""
        stock_note = '\n    <p class="stock-note">各施設の在庫・受注可否は示しません。</p>' if outlook_hub else ""
        price_anchor = ' id="price-info"' if slug == "supplemental" else ""
        header = f'''    <h1>{esc(heading)} <small>{len(group):,}品目</small></h1>
    <p class="lede"{price_anchor}>厚労省データの基準日：{esc(source_date)}</p>{filter_markup}{outlook_links}{stock_note}
    <details class="list-guide">
      <summary>この一覧の見方</summary>
      {dataset_dates_html(dataset_date, version_metadata)}{guide_notice}{guide_evidence}{price_note}
      {hub_navigation}
    </details>{supplemental_navigation}'''
    else:
        header = f'''    <h1>{esc(config["h1"])}</h1>
    <p class="lede">{esc(config["description"])}（{len(group):,}品目）</p>
    {dataset_dates_html(dataset_date, version_metadata)}
    {notice}
{hub_navigation}'''
    compact_list_style = """
h1 small{display:inline-block;vertical-align:middle;padding:2px 9px;border-radius:12px;background:#e7eefb;color:#354e72;font-size:14px;white-space:nowrap}
.hub-filter{margin:14px 0 8px;padding:12px 14px}
.filter-controls{flex-wrap:nowrap;margin:6px 0}
.filter-controls input{flex:1 1 auto;width:0;font-size:16px}
.stock-note{font-size:13px;color:#465b77}
.list-guide{margin:2px 0 10px}
.list-guide summary{color:#264d93;cursor:pointer;padding:9px 0;min-height:44px;font-weight:700;font-size:14px}
.list-guide summary:focus-visible{outline:3px solid #2f63e8;outline-offset:2px}
""" if searchable else ""
    outlook_style = """
.outlook-list-links,.outlook-list-links .hub-nav{margin:0;gap:0 18px}
.outlook-list-links a{color:#264d93;font-size:14px;font-weight:700}
.outlook-list-links .hub-nav a{background:none;border:0;padding:0;text-decoration:underline}
""" if outlook_hub else ""
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(config["description"])}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{url}">
<meta property="og:type" content="website">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(config["description"])}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE_ROOT}og_image.png">
<meta name="twitter:card" content="summary_large_image">
<meta name="apple-itunes-app" content="app-id={APP_ID}">
<script type="application/ld+json">{structured}</script>
<script src="../analytics.js"></script>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:"Hiragino Sans","Hiragino Kaku Gothic ProN","Yu Gothic",Meiryo,sans-serif;color:#1C2A44;background:#F6F9FE;line-height:1.7}}
.wrap{{max-width:900px;margin:0 auto;padding:24px 18px 56px}}
.site a,.crumb a,.hub-nav a,.entry-nav a,li a,.official a,.evidence-note a{{color:#2F63E8}}
.site a{{text-decoration:none;font-weight:700;font-size:15px}}
.crumb{{font-size:12px;color:#5A6B8C;margin:16px 0}}
h1{{font-size:24px;line-height:1.45;margin-bottom:8px}}
.lede{{font-size:14px;color:#5A6B8C}}
.dataset-context{{font-size:13px;color:#5A6B8C;margin-top:12px}}
.notice{{background:#FFF9E8;border:1px solid #E8CE84;border-radius:12px;padding:13px 15px;font-size:13px;margin:18px 0}}
.entry-nav{{display:flex;flex-wrap:wrap;gap:8px 18px;margin:18px 0;font-size:13px}}
.entry-nav a{{display:inline-flex;align-items:center;min-height:44px;text-underline-offset:3px}}
.hub-nav{{display:flex;flex-wrap:wrap;gap:8px;margin:20px 0 28px}}
.hub-nav a{{background:#fff;border:1px solid #CFDBF2;border-radius:999px;padding:7px 12px;text-decoration:none;font-size:12.5px;font-weight:700}}
.hub-nav a[aria-current="page"]{{background:#2F63E8;color:#fff;border-color:#2F63E8}}
ul{{list-style:none;display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:9px}}
li{{background:#fff;border:1px solid #E3EAF6;border-radius:10px;padding:10px 12px;font-size:13.5px;overflow-wrap:anywhere}}
li a{{text-decoration:none;font-weight:700}}
li span{{display:block;color:#5A6B8C;font-size:11.5px;margin-top:2px}}
.hub-evidence{{margin-top:9px;border-top:1px solid #E3EAF6;padding-top:7px;font-size:12px}}
.hub-evidence div+div{{margin-top:5px}}.hub-evidence dt{{color:#5A6B8C}}.hub-evidence dd{{margin:0;color:#1C2A44}}
.evidence-note{{font-size:13px;margin:14px 0;color:#5A6B8C}}
.supplemental-group{{margin:24px 0 32px;scroll-margin-top:20px}}
.supplemental-group h2{{font-size:18px;line-height:1.5}}
.group-note{{font-size:13px;color:#5A6B8C;margin:8px 0 14px}}
li .reason-tag{{display:inline-block;background:#ECF2FD;color:#284C8C;border-radius:6px;padding:2px 6px;margin-top:7px;font-weight:700}}
.official{{font-size:13px;margin:22px 0}}
footer{{font-size:12px;color:#5A6B8C;text-align:center;margin-top:34px}}
footer a{{color:#5A6B8C}}{HUB_FILTER_STYLE if searchable else ""}{compact_list_style}{outlook_style}
</style>
</head>
<body>
<div class="wrap">
  <header class="site"><a href="{SITE_ROOT}">💊 医薬品供給ナビ</a></header>
  <nav class="crumb" aria-label="パンくず"><a href="{SITE_ROOT}">トップ</a> › <a href="index.html">品目別の供給状況</a> › {esc(config["label"])}</nav>
  <main>
{header}
    {list_markup}
    <p class="official"><a href="{OFFICIAL_SUPPLY_URL}" target="_blank" rel="noopener" data-dsn-event="official-source-open">厚生労働省の公式システムで品目名・YJコードを再確認</a></p>
  </main>
  <footer><a href="index.html">品目別一覧</a>｜<a href="../guides/how-to-check-drug-supply.html">データの見方・確認手順</a>｜<a href="../about.html">運営情報・編集方針</a>｜<a href="../privacy.html">プライバシー</a></footer>
</div>{chr(10) + HUB_FILTER_SCRIPT if searchable else ""}
<script data-goatcounter="https://kt1007.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body>
</html>
"""


def sitemap_xml(key_dates, jst_today, hub_slugs=()):
    """lastmod には各品目の実際の更新日を入れる。

    全URLに生成日を入れると「毎日2,000ページ全部が更新された」と申告することになり、
    lastmod が信頼できない値として扱われる。一覧ページだけは毎日作り直すので生成日でよい。
    """
    body = (f"  <url><loc>{SITE_ROOT}items/index.html</loc><lastmod>{jst_today}</lastmod>"
            f"<changefreq>daily</changefreq></url>\n")
    for slug in sorted(hub_slugs):
        hub_lastmod = max(jst_today, HUB_TEMPLATE_LASTMOD)
        body += (f"  <url><loc>{SITE_ROOT}items/{slug}.html</loc>"
                 f"<lastmod>{hub_lastmod}</lastmod><changefreq>daily</changefreq></url>\n")
    for k in sorted(key_dates):
        body += (f"  <url><loc>{SITE_ROOT}items/{k}.html</loc>"
                 f"<lastmod>{key_dates[k] or jst_today}</lastmod>"
                 f"<changefreq>daily</changefreq></url>\n")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{body}</urlset>\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True, help="drugs_app_ready.csv のパス")
    ap.add_argument("--site", required=True, help="出力先サイトルート(drugs-dataのクローン)")
    ap.add_argument("--max-pages", type=int, default=20000, help="生成ページ数の上限(安全弁)")
    args = ap.parse_args()

    site = Path(args.site)
    jan_manifest = site / "barcode-index" / "manifest.json"
    jan_keys = (set(json.loads(jan_manifest.read_text(encoding="utf-8"))["yj_codes"])
                if jan_manifest.is_file() else set())
    out = site / "items"
    out.mkdir(parents=True, exist_ok=True)  # ローカル検証で出力先が空でも動くように
    jst_today = datetime.now(timezone(timedelta(hours=9))).date().isoformat()

    rows = load_csv(Path(args.csv))
    print(f"CSV: {len(rows):,}行")
    try:
        mhlw_source = json.loads((site / "mhlw_source.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        mhlw_source = None

    try:
        lifecycle_doc = load_required_json(site / "product_lifecycle.json", "販売中止補足データ")
        discrepancy_doc = load_required_json(site / "supply_discrepancies.json", "供給差異データ")
        version_doc = load_required_json(site / "version.json", "データ基準日")
        health_doc = load_required_json(site / "maker_collection_health.json", "メーカー収集健全性")
        status_events = load_status_changes(site / "status_changes.json")
        verified_notices = load_manufacturer_notices(site / "manufacturer_notices.json")
        notice_index = manufacturer_notice_index(verified_notices)
        manufacturer_bulletins = load_manufacturer_bulletins(site / "manufacturer_bulletins.json")
        lifecycle_products = validated_product_map(lifecycle_doc, "販売中止補足データ")
        lifecycle_products = {key: lifecycle_for_display(value, verified_notices, manufacturer_bulletins)
                              for key, value in lifecycle_products.items()}
        discrepancy_products = validated_product_map(discrepancy_doc, "供給差異データ")
        dataset_date = version_date(version_doc)
        if not dataset_date:
            raise ValueError("version.jsonからデータ基準日を確認できません")
        supplemental_state = supplemental_context(
            health_doc, discrepancy_doc, dataset_date)
        specification_comparison = load_comparison(site, args.csv, version_doc)
    except ValueError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    if not supplemental_state["trusted"]:
        print(f'::warning::メーカー補足を要原文確認表示へ降格します: '
              f'{supplemental_state["warning"]}', file=sys.stderr)

    by_key = {}
    for r in rows:
        by_key.setdefault(item_key(r), r)  # キー重複は先勝ち(YJコード重複はまれ)
    latest_changes = latest_changes_by_key(status_events, by_key)
    recovery_keys = recent_recovery_keys(latest_changes, by_key, dataset_date)
    restriction_keys = recent_restriction_keys(
        latest_changes, by_key, dataset_date)

    topic_index = exact_target_topic_index(site)
    zictor_listing = load_zictor_listing(site)
    category_codes = category_pages(rows)
    ingredient_slugs = ingredient_pages(rows)

    # 同成分リンク用: 一般名→行のインデックス
    by_gen = {}
    for r in rows:
        g = (r.get("一般名") or "").strip()
        if g:
            by_gen.setdefault(g, []).append(r)

    # 生成対象 = 供給に問題がある品目 + 薬価削除予定 + メーカー補足情報 +
    # 既存ページでCSVに残っている品目。厚労省区分が通常出荷でも、
    # 販売中止予定やより新しいメーカー限定出荷がある品目は静的ページを作る。
    existing, removed_stale = reconcile_existing_pages(out, set(by_key))
    targets = {}
    excel_date = mhlw_excel_date(version_doc, dataset_date)
    for k, r in by_key.items():
        s = map_status(r.get("供給状況") or "")
        if should_generate(
                r, k, existing, lifecycle_products, discrepancy_products,
                recovery_keys, notice_index.get(k, []), official_package_note(r, k, excel_date, mhlw_source)):
            targets[k] = (r, s)
    if len(targets) > args.max_pages:
        print(f"::warning::対象{len(targets):,}件が上限{args.max_pages:,}を超えたため、"
              "問題ステータスの品目を優先して切り詰めます")
        problem = {k: v for k, v in targets.items() if v[1] != "ok"}
        targets = dict(list(problem.items())[:args.max_pages])

    generated_keys = set(targets)
    switches = strength_groups(rows, generated_keys)
    # 同じ判定で全原表を照合した上で、未掲載の規格は検索画面への導線だけを作る。
    all_strengths = strength_groups(rows, set(by_key))
    transitions = verified_transitions(rows, latest_changes, dataset_date) if excel_date else {}
    comparison_links = featured_item_links(site, rows, generated_keys)
    catalog_yj_codes = set(by_key)
    identities = build_item_identities(targets, by_key)
    display_names = {
        key: identity["display_name"] for key, identity in identities.items()
    }
    entries = []
    for k, (r, s) in targets.items():
        lifecycle = lifecycle_products.get(k)
        discrepancy = discrepancy_products.get(k)
        entry = {
            "key": k,
            "name": r["商品名"].strip(),
            "display_name": identities[k]["display_name"],
            "status": s,
            "maker": (r.get("販売メーカー") or r.get("製造メーカー") or "").strip(),
            "manufacturer": (r.get("製造メーカー") or "").strip(),
            "ingredient": (r.get("一般名") or "").strip(),
            "spec": (r.get("規格") or "").strip(),
            "yj_raw": (r.get("YJコード") or "").strip(),
            "updated": official_row_date(r),
            "supply_raw": (r.get("供給状況") or "").strip(),
            "reason": (r.get("理由") or "").strip(),
            "release": supply_metadata_values(r).get("解除・解消見込み", ""),
            "delist": is_delist(r),
            "delist_volume": "薬価削除予定" in supply_metadata_values(r).get("出荷量状況", ""),
            "transition_deadline": (r.get("経過措置期限") or "").strip(),
            "lifecycle": lifecycle if supplemental_matches(r, lifecycle) and lifecycle.get("state") != "active" else None,
            "lifecycle_current": bool(supplemental_state["trusted"] and lifecycle
                                      and lifecycle_verification_is_recent(lifecycle, supplemental_state["checked"])),
            "discrepancy": discrepancy if discrepancy_matches(r, discrepancy) else None,
            "supplemental_checked": supplemental_state["checked"],
            "supplemental_warning": supplemental_state["warning"],
            "supplements": supplemental_labels(
                r, lifecycle, discrepancy, supplemental_state["checked"],
                supplemental_state["trusted"]),
            "latest_change": latest_changes.get(k),
            "transition": transitions.get(k),
            "recent_recovery": k in recovery_keys,
            "recent_restriction": k in restriction_keys,
            "manufacturer_notices": matching_manufacturer_notices(r, notice_index.get(k, []), manufacturer_bulletins),
        }
        if (supplemental_state["trusted"] and reviewed_scope_rows(
                r, entry["discrepancy"], notice_index.get(k, []), manufacturer_bulletins)):
            entry["supplements"] = supplemental_labels(
                r, lifecycle, None, supplemental_state["checked"], supplemental_state["trusted"])
        if entry["manufacturer_notices"]:
            entry["supplements"].append(manufacturer_notice_label(r, notice_index.get(k, []), manufacturer_bulletins))
        outlook = official_item_outlook(r, k, entry["release"], excel_date, mhlw_source)
        if outlook:
            entry["release_period"] = outlook[0]
        # 承認に関する行政判断を販売中止・メーカー補足のハブへ分類しない。
        if tavneos_item.matches(r):
            entry["regulatory_note"] = tavneos_item.INDEX_NOTE
        entry["hubs"] = item_hub_slugs(entry, dataset_date)
        entries.append(entry)

    page_packages = pack_view.for_pages(site, rows, notice_index, manufacturer_bulletins)
    paired = levo_pair.build(rows, generated_keys, notice_index, manufacturer_bulletins,
                             trusted=supplemental_state["trusted"], excel_date=excel_date,
                             jan_keys=jan_keys)
    # 相手の供給区分が変わった場合も両ページの比較に反映される。
    pair_edited = max([levo_pair.EDITED, *(official_row_date(targets[k][0]) or "" for k in paired)])
    share_cards = item_share_cards.prepare(site, targets, excel_date)
    for entry in entries:
        k = entry["key"]
        r, s = targets[k]
        g = (r.get("一般名") or "").strip()
        sibs = pick_siblings(r, by_gen.get(g, []))
        (out / f"{k}.html").write_text(
            page_html(
                r, k, s, jst_today, sibs, generated_keys,
                lifecycle=lifecycle_products.get(k),
                discrepancy=discrepancy_products.get(k),
                dataset_date=dataset_date,
                supplemental_checked_date=supplemental_state["checked"],
                supplemental_trusted=supplemental_state["trusted"],
                supplemental_warning=supplemental_state["warning"],
                title_qualifier=identities[k]["title_qualifier"],
                hub_slugs=entry["hubs"],
                display_names=display_names,
                category_codes=category_codes,
                ingredient_slugs=ingredient_slugs,
                manufacturer_notices=notice_index.get(k, []),
                catalog_yj_codes=catalog_yj_codes,
                manufacturer_bulletins=manufacturer_bulletins,
                version_metadata=version_doc,
                product_variants=by_gen.get(g, []),
                strength_choices=switches.get(k, ()),
                other_strengths=all_strengths.get(k, ()),
                transition=transitions.get(k),
                comparison_link=comparison_links.get(k),
                related_topics=topic_index.get(k, []),
                specification_comparison=specification_comparison,
                share_card=share_cards.get(k, item_share_cards.DEFAULT),
                zictor_listing=zictor_listing,
                mhlw_source=mhlw_source,
                has_package_jan=k in jan_keys, package_item=page_packages.get(k),
                comparison_25mg=paired.get(k, ""), pair_edited=pair_edited if k in paired else "",
            ), encoding="utf-8")

    limited_item_page.prepare_assets(site)
    limited_item_page.write_pilot_links(out / "trial", entries)
    (out / "index.html").write_text(index_html(entries, dataset_date, version_doc), encoding="utf-8")
    for slug in ITEM_HUBS:
        (out / f"{slug}.html").write_text(
            hub_html(slug, entries, dataset_date, version_doc), encoding="utf-8")
    key_dates = {
        k: item_page_lastmod(r, lifecycle_products.get(k), discrepancy_products.get(k), notice_index.get(k, []), manufacturer_bulletins, topic_index.get(k, []),
                             comparison_link=comparison_links.get(k), package_review=k in page_packages,
                             pair_edited=pair_edited if k in paired else "")
        for k, (r, _) in targets.items()
    }
    (site / "sitemap-items.xml").write_text(
        sitemap_xml(key_dates, jst_today, ITEM_HUBS), encoding="utf-8")

    # 生成済みページのキー一覧。LPの詳細モーダルはこれを読み、実在するページにだけ
    # リンクする。判定ロジックの推測でリンクすると、定義のずれや生成タイミングの
    # ずれ(データ更新23:50 / 生成1:30)で404になるため、実在するキーを事実として渡す
    (out / "keys.json").write_text(
        json.dumps(sorted(generated_keys), ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")

    counts = {}
    for e in entries:
        counts[e["status"]] = counts.get(e["status"], 0) + 1
    print(f"生成: {len(entries):,}品目ページ + 状態別{len(ITEM_HUBS)}ページ + "
          "index.html + sitemap-items.xml")
    if removed_stale:
        print(f"削除: 現行CSVに存在しない旧ページ {len(removed_stale):,}件")
    print("内訳:", ", ".join(f"{STATUSES[k]['label']} {v:,}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
