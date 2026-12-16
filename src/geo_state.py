"""
US State mapping, timezone cross-check against Gemini's rtQCxc offset,
and lightweight GeoIP sub-region enrichment (auxiliary only; NEVER decides Gemini eligibility).
"""
from typing import Dict, Optional, Set, Tuple

US_STATES: Dict[str, Tuple[str, str, Set[int]]] = {
    "AL": ("Alabama", "阿拉巴马", {360, 300}),
    "AK": ("Alaska", "阿拉斯加", {540, 480}),
    "AZ": ("Arizona", "亚利桑那", {420, 360}),
    "AR": ("Arkansas", "阿肯色", {360, 300}),
    "CA": ("California", "加州", {480, 420}),
    "CO": ("Colorado", "科罗拉多", {420, 360}),
    "CT": ("Connecticut", "康涅狄格", {300, 240}),
    "DE": ("Delaware", "特拉华", {300, 240}),
    "DC": ("District of Columbia", "华盛顿特区", {300, 240}),
    "FL": ("Florida", "佛罗里达", {300, 240, 360}),
    "GA": ("Georgia", "佐治亚", {300, 240}),
    "HI": ("Hawaii", "夏威夷", {600}),
    "ID": ("Idaho", "爱达荷", {420, 360, 480}),
    "IL": ("Illinois", "伊利诺伊", {360, 300}),
    "IN": ("Indiana", "印第安纳", {300, 240, 360}),
    "IA": ("Iowa", "爱荷华", {360, 300}),
    "KS": ("Kansas", "堪萨斯", {360, 300, 420}),
    "KY": ("Kentucky", "肯塔基", {300, 240, 360}),
    "LA": ("Louisiana", "路易斯安那", {360, 300}),
    "ME": ("Maine", "缅因", {300, 240}),
    "MD": ("Maryland", "马里兰", {300, 240}),
    "MA": ("Massachusetts", "马萨诸塞", {300, 240}),
    "MI": ("Michigan", "密歇根", {300, 240, 360}),
    "MN": ("Minnesota", "明尼苏达", {360, 300}),
    "MS": ("Mississippi", "密西西比", {360, 300}),
    "MO": ("Missouri", "密苏里", {360, 300}),
    "MT": ("Montana", "蒙大拿", {420, 360}),
    "NE": ("Nebraska", "内布拉斯加", {360, 300, 420}),
    "NV": ("Nevada", "内华达", {480, 420, 360}),
    "NH": ("New Hampshire", "新罕布什尔", {300, 240}),
    "NJ": ("New Jersey", "新泽西", {300, 240}),
    "NM": ("New Mexico", "新墨西哥", {420, 360}),
    "NY": ("New York", "纽约", {300, 240}),
    "NC": ("North Carolina", "北卡", {300, 240}),
    "ND": ("North Dakota", "北达科他", {360, 300, 420}),
    "OH": ("Ohio", "俄亥俄", {300, 240}),
    "OK": ("Oklahoma", "俄克拉荷马", {360, 300}),
    "OR": ("Oregon", "俄勒冈", {480, 420, 360}),
    "PA": ("Pennsylvania", "宾夕法尼亚", {300, 240}),
    "RI": ("Rhode Island", "罗得岛", {300, 240}),
    "SC": ("South Carolina", "南卡", {300, 240}),
    "SD": ("South Dakota", "南达科他", {360, 300, 420}),
    "TN": ("Tennessee", "田纳西", {360, 300, 240}),
    "TX": ("Texas", "德州", {360, 300, 420}),
    "UT": ("Utah", "犹他", {420, 360}),
    "VT": ("Vermont", "佛蒙特", {300, 240}),
    "VA": ("Virginia", "弗吉尼亚", {300, 240}),
    "WA": ("Washington", "华盛顿州", {480, 420}),
    "WV": ("West Virginia", "西弗吉尼亚", {300, 240}),
    "WI": ("Wisconsin", "威斯康星", {360, 300}),
    "WY": ("Wyoming", "怀俄明", {420, 360}),
}

_NAME_TO_CODE: Dict[str, str] = {v[0].lower(): k for k, v in US_STATES.items()}
_NAME_TO_CODE["washington, d.c."] = "DC"
_NAME_TO_CODE["washington dc"] = "DC"


def normalize_us_state(region_code: Optional[str], region_name: Optional[str]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    if region_code:
        rc = region_code.strip().upper()
        if rc in US_STATES:
            en, zh, _ = US_STATES[rc]
            return rc, en, zh
    if region_name:
        rn = region_name.strip().lower()
        if rn in _NAME_TO_CODE:
            code = _NAME_TO_CODE[rn]
            en, zh, _ = US_STATES[code]
            return code, en, zh
    return None, None, None


def describe_google_us_tz(tz_offset: Optional[int]) -> Optional[str]:
    if tz_offset is None:
        return None
    mapping = {
        240: "美东夏令(UTC-4)",
        300: "美东(UTC-5)",
        360: "美中(UTC-6)",
        420: "美山(UTC-7)",
        480: "美西(UTC-8)",
        540: "阿拉斯加(UTC-9)",
        600: "夏威夷(UTC-10)",
    }
    if tz_offset in mapping:
        return mapping[tz_offset]
    hours = -tz_offset / 60.0
    sign = "+" if hours >= 0 else ""
    if hours.is_integer():
        return f"UTC{sign}{int(hours)}"
    return f"UTC{sign}{hours:.1f}"


def build_sub_region_info(
    google_is_us: bool,
    gemini_tz_offset: Optional[int],
    geo_country: Optional[str],
    geo_region_code: Optional[str],
    geo_region_name: Optional[str],
    geo_city: Optional[str],
    geo_org: Optional[str],
) -> Dict[str, Optional[object]]:
    tz_label = describe_google_us_tz(gemini_tz_offset)

    if google_is_us:
        code, en, zh = (None, None, None)
        if (geo_country or "").upper() == "US":
            code, en, zh = normalize_us_state(geo_region_code, geo_region_name)

        if code and zh:
            state_key = f"{zh} ({code})"
            valid_offsets = US_STATES[code][2]
            tz_ok: Optional[bool] = None
            tz_tag = ""
            if gemini_tz_offset is not None:
                tz_ok = gemini_tz_offset in valid_offsets
                short_tz = (tz_label or "").split("(")[0]
                tz_tag = f" [{short_tz}✓]" if tz_ok else f" [⚠Google:{short_tz}]"
            city_part = f" · {geo_city}" if geo_city else ""
            return {
                "sub_region_label": f"{state_key}{city_part}{tz_tag}",
                "us_state_key": state_key,
                "us_state_code": code,
                "us_state_name": en,
                "city": geo_city,
                "ip_org": geo_org,
                "google_tz_label": tz_label,
                "tz_consistent": tz_ok,
            }

        fallback = f"美国 · {tz_label}" if tz_label else "美国 (未定位到州)"
        return {
            "sub_region_label": fallback,
            "us_state_key": None,
            "us_state_code": None,
            "us_state_name": None,
            "city": geo_city,
            "ip_org": geo_org,
            "google_tz_label": tz_label,
            "tz_consistent": None,
        }

    parts = [p for p in (geo_region_name, geo_city) if p and p != geo_country]
    dedup_parts = []
    for p in parts:
        if not dedup_parts or dedup_parts[-1].lower() != p.lower():
            dedup_parts.append(p)
    label = " · ".join(dedup_parts) if dedup_parts else None
    return {
        "sub_region_label": label,
        "us_state_key": None,
        "us_state_code": None,
        "us_state_name": None,
        "city": geo_city,
        "ip_org": geo_org,
        "google_tz_label": tz_label,
        "tz_consistent": None,
    }
