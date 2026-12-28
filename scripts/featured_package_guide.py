"""検索・規格比較の対象製品について、原文の対象包装と既存の販売包装JANとの照合結果を生成。"""
from __future__ import annotations

import calendar
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from generate_item_pages import (
    HILNAMIN_GRANULES_KEY, HILNAMIN_POWDER_KEY, HILNAMIN_TABLETS, JUVELA_KEY, KENACORT_KEYS,
    MOVICOL_LD_KEY, PACKAGE_PLAN_LABELS, manufacturer_notice_needs_review,
    matching_manufacturer_notices, teramuro_strength, valid_package_supply,
)
from product_navigation import STRENGTH_PRODUCTS, strength_rows
from strength_pack_history import item_context
from strength_comparisons import historical_package_matches
from invega_notices import INVEGA_STRENGTHS, SUPPLY_EVENTS, INVEGA_1000_JANS, INSERT_V6, MAKER as INVEGA_MAKER

MOVICOL = {MOVICOL_LD_KEY, "2359110B2025"}
PRODUCTS = {
    **dict.fromkeys(INVEGA_STRENGTHS, "invega"),
    **dict.fromkeys(MOVICOL, "movicol"),
    **dict.fromkeys(HILNAMIN_TABLETS | {HILNAMIN_POWDER_KEY, HILNAMIN_GRANULES_KEY}, "hilnamin"),
    **dict.fromkeys(KENACORT_KEYS, "kenacort-a-injection"),
    JUVELA_KEY: "juvela-ointment",
}
IDENTITY = {"name": "商品名", "spec": "規格", "maker": "製造メーカー", "seller": "販売メーカー"}
STATES = {"normal": "通常出荷", "limited": "限定出荷", "stopped": "出荷停止"}

# 同一YJ・同一統一商品コードの両方を検証した場合にのみ、この書き方の違いを許可する。
PACKAGE_ALIASES = {
    **dict.fromkeys(("2149023F1030", "2149023F2037", "2149023F3033", "2149023F4030"),
                    {"ptp100錠(10錠×10)": "ptp100錠"}),
    "2646730Q1026": {"10g×10本": "10g×10瓶"},
    "6141001R1120": {"100g(瓶)": "100g", "500g(瓶)": "500g", "1g×500包": "1g×500"},
    "6141001R2053": {"100g(瓶)": "100g×1瓶", "500g(瓶)": "500g", "1g×500包": "1g×500"},
    "6141400D1031": {"10バイアル": "10瓶"},
    "3999451G1030": {"1シリンジ": "1筒"},
    "3999001Q6029": {"12g×84包": "84包"},
    "1179008F1022": {"ptp100錠": "10錠×10", "ptp100錠(10錠×10)": "10錠×10"},
    "1179008F2029": {"ptp100錠(10錠×10)": "ptp100錠"},
    **dict.fromkeys(("2399009F1149", "2399009F2030"), {
        "ptp100錠(10錠×10)": "ptp100錠", "ptp500錠(10錠×50)": "ptp500錠",
    }),
    "2399715J1020": {"sp50個": "50個", "sp100個": "100個", "50個(sp10個×5)": "50個", "100個(sp10個×10)": "100個"},
    "2399009D2020": {"500mg分包(0.53g×100包)": "100包", "1,000mg分包(1.06g×100包)": "1.06g×100包",
                     "2,000mg分包(2.12g×100包)": "2.12g×100包"},
    "3999001Q2058": {"300ml(プラスチック容器)": "300ml", "10ml分包×84包(21包×4)": "10ml(分包)x84包(21包×4)"},
    "1172014B1033": {"100g(アルミ袋)": "バラ100g"},
    "1172014D1077": {"100g(アルミ袋)": "バラ100g"},
    "1172014B2048": {"500g(アルミ袋)": "バラ500g"},
    **dict.fromkeys(("1172014F1043", "1172014F2120", "1172014F3070"), {
        "ptp100錠(10錠×10)": "ptp100錠", "ptp1,000錠(10錠×100)": "ptp1000錠",
        "バラ1,000錠(ボトル)": "バラ1000錠",
    }),
    JUVELA_KEY: {"280g[56gチューブ×5]": "56g×5本", "500gボトル": "500g"},
    HILNAMIN_POWDER_KEY: {"瓶500g": "バラ500g"},
    HILNAMIN_GRANULES_KEY: {"アルミ袋500g": "500g×1袋"},
    "2454402A2037": {"5バイアル": "5ml×5バイアル"},
    "2454402A3033": {"10バイアル": "10瓶"},
}


def text(value):
    return unicodedata.normalize("NFKC", value or "").strip()


def compact(value):
    return "".join(text(value).split()).casefold()


def window(day):
    """年月だけの資料を、実在しない月初の日付で順序付けない。"""
    if len(day) == 10:
        value = date.fromisoformat(day)
        return value, value
    first = date.fromisoformat(day + "-01")
    return first, first.replace(day=calendar.monthrange(first.year, first.month)[1])


def previous_and_latest(records):
    """最大の可能日と重なり得る案内が複数なら順序不明。古い案内へのフォールバックもしない。"""
    latest_start = max(record["start"] for record in records)
    last = [record for record in records if record["end"] >= latest_start]
    if len(last) != 1:
        return None, None
    latest = last[0]
    older = [record for record in records if record["end"] < latest["start"]]
    if not older:
        return None, latest
    previous_start = max(record["start"] for record in older)
    previous = [record for record in older if record["end"] >= previous_start]
    return previous[0] if len(previous) == 1 else None, latest


def change_text(previous, current):
    if not previous or not previous["verified"] or text(previous["notice"]["maker"]) != text(current["notice"]["maker"]):
        return ""
    if previous["notice"].get("source_issuer") != current["notice"].get("source_issuer"):
        return ""
    old, new = previous["supply"], current["supply"]
    parts = []
    if old["status"] in STATES and new["status"] in STATES and old["status"] != new["status"]:
        parts.append(f'{STATES[old["status"]]} → {STATES[new["status"]]}')
    older_plans = {plan["event"]: plan["timing"] for plan in old["plans"]}
    for plan in new["plans"]:
        old_value = older_plans.get(plan["event"])
        if old_value and old_value != plan["timing"]:
            parts.append(f'{PACKAGE_PLAN_LABELS[plan["event"]]}：{old_value} → {plan["timing"]}')
    return "／".join(parts)


def source_fields(notice):
    # 発行元と製造販売元が異なる案内があるため、原文で確認した発行元だけを表示する。
    fields = {"date": notice["announced_at"], "url": notice["url"]}
    if notice.get("source_issuer"):
        fields["sourceIssuer"] = notice["source_issuer"]
    if notice.get("source_kind") == "rolling-list":
        fields["sourceKind"] = "rolling-list"
    return fields


def applicable_packages(row, matches, bulletins):
    by_pack = defaultdict(list)
    broad = []
    for match in matches:
        notice, target = match["notice"], match["target"]
        if notice.get("event_type") not in SUPPLY_EVENTS:
            continue
        maker = text(target.get("maker") or notice["maker"])
        if maker not in {text(row.get("製造メーカー")), text(row.get("販売メーカー"))}:
            continue
        seller = text(target.get("seller"))
        if seller and seller not in re.split(r"[・/,、]", text(row.get("販売メーカー"))):
            continue
        start, end = window(notice["announced_at"])
        verified = ((notice.get("collection_mode") == "manual" or bulletins is not None)
                    and not match["source_changed"] and not manufacturer_notice_needs_review(notice, bulletins))
        if target["scope"] in {"product", "seller_route"} and not target["packages"]:
            broad.append((seller, end))
            continue
        # 販売中止表の「販売継続包装」は、中止対象に入れず、照合用の補足としてだけ読む。
        references = [
            {**ref, "supply": {"status": "unconfirmed", "plans": [], "reference_only": True,
                                "note": ref["note"]}}
            for ref in target.get("reference_packages", [])
        ]
        for package in target["packages"] + references:
            if isinstance(package, str):
                package = {"package": package}
            label = package["package"]
            code = text(package.get("unified_product_code")).replace("-", "")
            if code and not re.fullmatch(r"[0-9]{9}", code):
                raise ValueError(f"統一商品コードの形式が不正: {notice['id']}")
            supply = package.get("supply")
            by_pack[seller, code or compact(label)].append({
                "start": start, "end": end, "notice": notice, "label": label, "code": code,
                "supply": supply, "verified": verified and valid_package_supply(supply),
            })
    # 後発の同じ包装にコードがなければ、移管や包装変更の前後を区別できない。
    without_code = [(seller, compact(r["label"]), r["end"])
                    for (seller, _), entries in by_pack.items() for r in entries if not r["code"]]
    packages = []
    for (seller, _), records in by_pack.items():
        prior, last = previous_and_latest(records)
        if not last or not last["verified"]:
            continue
        notice, supply = last["notice"], last["supply"]
        reference = (supply.get("reference_only") is True and supply["status"] == "unconfirmed"
                     and not supply["plans"] and bool(supply.get("note")))
        # 終了を原文で確認した販売履歴と、出荷可否を示さない補足のみ残す。
        # 続報のある限定出荷・停止予定などを過去の資料から復活させない。
        history = (notice["event_type"] == "discontinued" and supply["status"] == "stopped"
                   and supply.get("sales_end_confirmed") is True and not supply["plans"])
        if not (last["code"] and (history or reference)) and any(
                (not route or not seller or route == seller) and end >= last["start"] for route, end in broad):
            continue
        if last["code"] and any((not route or not seller or route == seller)
                                and label == compact(last["label"]) and end >= last["start"]
                                for route, label, end in without_code):
            continue
        change = change_text(prior, last)
        package = {
            "label": last["label"], "seller": seller, "notice": notice["title"],
            **source_fields(notice),
            "status": supply.get("status_text", ""), "note": supply.get("note", ""),
            "shipmentStopped": supply["status"] == "stopped" and notice["event_type"] != "discontinued",
            "plans": [{"label": PACKAGE_PLAN_LABELS[p["event"]], "timing": p["timing"]} for p in supply["plans"]],
            "change": change,
        }
        if reference:
            package["referenceOnly"] = True
        context = item_context(row.get("YJコード", "").strip(), notice, last["code"], last["label"], reference)
        if context:
            package["itemContext"] = context
        # 原文全体の要旨をこの包装にも適用できると確認した場合だけ表示する。
        if supply.get("include_notice_summary") is True and notice.get("summary"):
            package["summary"] = notice["summary"]
        if change:
            previous = prior["notice"]
            package["previous"] = source_fields(previous)
        packages.append((last["code"], package))
    # 同じ案内日は実際に変わった包装を先に、その後は包装名の自然順で表示する。
    def natural_label(entry):
        return [int(part) if i % 2 else part for i, part in enumerate(re.split(r"(\d+)", compact(entry[1]["label"])))]

    packages.sort(key=natural_label)
    return sorted(packages, key=lambda p: (p[1]["date"], bool(p[1]["change"])), reverse=True)


def box_matches(yj, box, record_seller, code, package):
    jan = box["jan"]
    if not re.fullmatch(r"(?:45|49)[0-9]{11}", jan) or sum(
            int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(jan)) % 10:
        return False
    # 既存JANと原文の統一商品コードの照合。GS1等からJANを生成しない。
    if not code or not jan.startswith("4987") or jan[4:] != code:
        return False
    box_label, notice_label = compact(box["package"]), compact(package["label"])
    seller = package["seller"]
    if seller and text(record_seller) != seller:
        # 共同販売製品では同一の包装量でもJANは販売経路によって異なる。
        suffix = f"({compact(seller)}取扱分)"
        if not box_label.endswith(suffix):
            return False
        box_label = box_label.removesuffix(suffix)
    if box_label == notice_label:
        return True
    if yj in MOVICOL and seller == "EAファーマ":
        strength = "ld" if yj == MOVICOL_LD_KEY else "hd"
        if notice_label == f"{strength}100包(eaファーマ販売)":
            return box_label == "100包"
    if yj in HILNAMIN_TABLETS and notice_label.startswith("瓶・バラ"):
        return box_label == notice_label.removeprefix("瓶・")
    # 書式を入れ替えるだけ。PTPとバラ、100錠と1000錠は別のまま保持する。
    match = re.fullmatch(r"([0-9]+錠)\((ptp|バラ)\)", box_label)
    if match and notice_label == match[2] + match[1]:
        return True
    return PACKAGE_ALIASES.get(yj, {}).get(notice_label) == box_label


def match_jans(key, item, packages, index_record):
    if not index_record or any(index_record.get(k) != item[k] or (not item[k] and k != "seller")
                               for k in IDENTITY):
        return {}
    candidates = defaultdict(list)
    for box in index_record["boxes"]:
        for i, (code, package) in enumerate(packages):
            if box_matches(key, box, item["seller"], code, package):
                candidates[box["jan"]].append(i)
    reverse_counts = Counter(i for matches in candidates.values() for i in matches)
    return {jan: ix[0] for jan, ix in candidates.items() if len(ix) == 1 and reverse_counts[ix[0]] == 1}


def add_insert_reference(key, item, matches, packages, index_record):
    """同じ包装の供給案内がないときだけ、旧添付文書の記載の変化を補足する。"""
    jan = INVEGA_1000_JANS.get(key)
    if not jan:
        return
    strength = INVEGA_STRENGTHS[key]
    if item != dict(name="インヴェガ錠" + strength, spec=strength + "1錠",
                    maker=INVEGA_MAKER, seller=INVEGA_MAKER):
        return
    label = "PTP1000錠"
    # 既存JANを照合キーに使う。文書からの発番や、数量だけによるひも付けはしない。
    code = jan[4:]
    for match in matches:
        target = match["target"]
        for raw in target.get("packages", []) + target.get("reference_packages", []):
            p = raw if isinstance(raw, dict) else {"package": raw}
            if (compact(p.get("package")).replace(",", "") in {"ptp1000錠", "1000錠(ptp)", "1000錠"}
                    or text(p.get("unified_product_code")).replace("-", "") == code):
                return  # 新しい案内が要再確認の場合も旧資料で上書きしない。
    reference = {
        "label": label, "seller": "", "date": "2017-11", "url": INSERT_V6,
        "sourceKind": "archived-insert", "notice": "インヴェガ錠　旧添付文書の包装欄",
        "referenceOnly": True, "shipmentStopped": False, "plans": [], "status": "", "change": "",
        "note": "2013年11月の添付文書には1,000錠の記載があり、2017年11月版は100錠のみです。"
                "1,000錠の販売終了時期と現在の出荷状況は未確認です。",
    }
    candidate = (code, reference)
    if match_jans(key, item, packages + [candidate], index_record).get(jan) == len(packages):
        packages.append(candidate)


def public_box(box):
    """配信互換用の共通項目を検査し、照合にはJANと包装だけを渡す。"""
    if (not isinstance(box, dict) or set(box) != {"jan", "package", "source", "version", "checked"}
            or box["source"] != "https://kyokyu-navi.jp/" or box["version"] != "配信形式1（索引検査日）"
            or not isinstance(box["checked"], str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", box["checked"])
            or not isinstance(box["jan"], str) or not isinstance(box["package"], str)
            or not box["package"].strip() or "://" in box["package"]):
        raise ValueError("販売包装JAN索引の包装項目が不正です")
    try:
        date.fromisoformat(box["checked"])
    except ValueError:
        raise ValueError("販売包装JAN索引の検査日が不正です") from None
    return {"jan": box["jan"], "package": box["package"]}


def read_boxes(site, keys):
    directory = site / "barcode-index"
    if not (directory / "manifest.json").is_file():
        return {}
    manifest = json.loads((directory / "manifest.json").read_bytes())
    if type(manifest["schema"]) is not int or manifest["schema"] != 1:
        raise ValueError("JAN索引の版が不明です")
    boxes = {}
    for bucket, filename in manifest["items"].items():
        if not re.fullmatch(r"[0-9]{2}", bucket) or not re.fullmatch(rf"yj-{bucket}-[0-9a-f]{{64}}\.json", filename):
            raise ValueError("販売包装JAN索引ファイル名が不正です")
        payload = (directory / filename).read_bytes()
        if filename != f"yj-{bucket}-{hashlib.sha256(payload).hexdigest()}.json":
            raise ValueError("販売包装JAN索引の内容が一致しません")
        for key, item in json.loads(payload).items():
            if key in keys:
                if key in boxes:
                    raise ValueError("販売包装JAN索引に同一YJの複数行があります")
                if (not isinstance(item, dict) or set(item) != {*IDENTITY, "boxes"}
                        or not isinstance(item["boxes"], list) or not item["boxes"]):
                    raise ValueError("販売包装JAN索引の項目が不正です")
                boxes[key] = {**item, "boxes": [public_box(b) for b in item["boxes"]]}
    return boxes


# 掲載がない包装の補足。出荷区分は補わず、別包装の実績も引き継がない。
_LEVO = "https://kyokyu-navi.jp/products/levotomin.html#levotomin-500g"
_TOWA = "https://www.pmda.go.jp/PmdaSearch/iyakuDetail/ResultDataSetPDF/480235_2149040F1301_1_13#page=7"
_TOWA_NOTE = "この規格の普通錠は、電子添文の包装欄にPTP100錠のみ記載されています。バラ300錠の販売終了と出荷状況は未確認です。"
_REFERENCES = {
    "1172014B1033": ("128002641", "バラ500g", "2016-05", _LEVO,
                      "2016年5月に在庫限りで販売中止と案内。実際の販売終了日と現在の出荷状況は未確認です。"),
    "1172014D1077": ("128301263", "500g", "2019-07", _LEVO,
                      "2016年の包装一覧に500gの記載があります。2019年7月保存の製品ページは100gのみ。販売中止の有無と出荷状況は未確認です。"),
    "2149040F1301": ("155221091", "バラ300錠", "2026-05", _TOWA, _TOWA_NOTE),
    "2149040F4300": ("155224115", "バラ300錠", "2026-05", _TOWA, _TOWA_NOTE),
}


def comparison_keys(rows):
    slugs = {}
    for product in STRENGTH_PRODUCTS:
        if product["slug"] not in {"levotomin", "bonzol", "pentasa", "ludiomil",
                                   "rosuvastatin-sawai", "candesartan-towa", "concerta-tablets",
                                   "erythrocin", "etanercept-nichiiko", "vasomet", "antebate"}:
            continue
        for row in strength_rows(product, rows):
            key = row["YJコード"].strip()
            if key != "2399715X1023":  # 注腸の移管は供給案内とは別に扱う
                slugs[key] = product["slug"]
    for row in rows:
        if (row.get("YJコード") == "3999001Q2058" and
                [text(row.get(f)) for f in IDENTITY.values()] == ["モニラック・シロップ65%", "65%1mL", "丸石製薬", "丸石製薬"]):
            slugs["3999001Q2058"] = "monilac"
        if (row.get("YJコード") == "3999001Q6029" and text(row.get("一般名")) == "ラクツロース"
                and [text(row.get(f)) for f in IDENTITY.values()] ==
                ["ラグノスNF経口ゼリー分包12g", "54.167%12g1包", "三和化学研究所", "三和化学研究所"]):
            slugs["3999001Q6029"] = "lagnos-nf"
    return slugs


def supplement_comparison(key, packages, matches):
    """発表当時の予定・旧包装の記載を、現在の出荷可否と取り違えないようにする。"""
    for code, pack in packages:
        # 旧クライアントで itemContext を読めない場合も、未確認の表示を残す。
        if (key, code) in {("1172014F2120", "128012312"), ("1172014F3070", "128012350")} and pack["date"] == "2026-07":
            pack["note"] = "当時の予定です。10月末頃の在庫消尽予定後、この包装の出荷状況は未確認です。"
        if key == "2189017F1154" and pack.get("referenceOnly") and pack["date"] == "2023-05":
            pack["note"] = "2023年5月の資料では販売継続。現在の出荷状況は未確認です。"
        if key in {"2499007F1021", "2499007F2028"} and not pack["status"] and pack["date"] == "2026-11":
            pack["note"] = "在庫消尽後に販売中止の予定です。実際の終了日と現在の出荷状況は未確認です。"
    if key not in _REFERENCES:
        return
    code, label, day, url, note = _REFERENCES[key]
    # 未審査の案内や競合する包装があれば、古い資料も表示しない。
    for match in matches:
        target = match["target"]
        for raw in target.get("packages", []) + target.get("reference_packages", []):
            box = {"package": raw} if isinstance(raw, str) else raw
            if (text(box.get("unified_product_code")).replace("-", "") == code or
                    compact(box.get("package")) == compact(label)):
                return
    packages.append((code, dict(label=label, seller="", date=day, url=url, notice="包装欄の記載",
                                sourceKind="package-reference", referenceOnly=True, shipmentStopped=False,
                                status="", plans=[], change="", note=note)))


def build_items(site: Path, rows, notice_index, bulletins):
    groups = defaultdict(list)
    comparisons = comparison_keys(rows)
    for row in rows:
        key = row.get("YJコード", "").strip()
        slug = comparisons.get(key) or PRODUCTS.get(key) or ("teramuro" if teramuro_strength(row.get("商品名")) else "")
        if slug and re.fullmatch(r"[0-9A-Z]{12}", key):
            groups[key].append((slug, row))
    boxes = read_boxes(site, groups.keys())
    items = {}
    for key, entries in groups.items():
        if len(entries) != 1:
            continue
        slug, row = entries[0]
        item = {k: text(row.get(field)) for k, field in IDENTITY.items()}
        if slug in {"vasomet", "antebate"}:
            # 比較表と同じ検証済み原文だけを使う。別包装や再確認中の改訂には適用しない。
            matches = list(historical_package_matches(slug, [row], notice_index, bulletins).values())
        else:
            matches = matching_manufacturer_notices(row, notice_index.get(key, ()), bulletins)
        packages = applicable_packages(row, matches, bulletins)
        for _, pack in packages:
            if slug == "vasomet":
                pack["note"] = "田辺ファーマは在庫消尽後に販売中止と案内。実際の終了日と現在の包装別の出荷状況は未確認です。"
            elif slug == "antebate":
                pack["note"] = "鳥居薬品の案内当時の情報です。現在の包装別の出荷状況は未確認です。"
        add_insert_reference(key, item, matches, packages, boxes.get(key))
        if key in comparisons:
            supplement_comparison(key, packages, matches)
        jans = match_jans(key, item, packages, boxes.get(key))
        if key in comparisons and jans:
            for box in boxes[key]["boxes"]:
                if box["jan"] in jans:
                    package = packages[jans[box["jan"]]][1]
                    package["boxLabel"] = box["package"]
                    if key == "2399009D2020" or (key == "1179008F1022" and "PTP" in package["label"]):
                        package["displayLabel"] = package["label"]
        items[key] = dict(slug=slug, **item, packages=[p for _, p in packages], jans=jans)
    return items


def write_guide(site: Path, rows, notice_index, bulletins, source_date):
    items = build_items(site, rows, notice_index, bulletins)
    document = {"schema": 1, "sourceDate": source_date, "items": items}
    (site / "featured-package-guide.json").write_text(
        json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
