"""新規品目だけに使う、PMDA掲載の販売元を確認した組み合わせ。"""

# 2026-12-14確認。PMDAの「製造販売業者等の氏名又は名称」で販売／販売元を照合。
# 製造販売元・販売名が変わった場合は再確認まで空欄のままにする。
_SELLERS = {
    # https://www.pmda.go.jp/PmdaSearch/rdDetail/iyaku/2149048F1103_1?user=1
    ("2149048F3106", "アジルサルタン錠１０ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ"): "武田薬品工業",
    # https://www.pmda.go.jp/PmdaSearch/rdDetail/iyaku/2149040F1395_1?user=1
    ("2149040F2391", "カンデサルタン錠４ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ"): "武田薬品工業",
    ("2149040F3398", "カンデサルタン錠８ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ"): "武田薬品工業",
    # https://www.pmda.go.jp/PmdaSearch/rdDetail/iyaku/2189011F1319_1?user=1
    ("2189011F1319", "シンバスタチン錠５ｍｇ「ＴＳＰ」", "Ｔ’ｓファーマ"): "武田薬品工業",
    # https://www.pmda.go.jp/PmdaSearch/rdDetail/iyaku/3969014F1040_1?user=1
    ("3969014F1040", "リナグリプチン錠５ｍｇ「杏林」", "キョーリンリメディオ"): "杏林製薬",
}


def reviewed_seller(yj, name, manufacturer):
    return _SELLERS.get((yj, name, manufacturer), "")
