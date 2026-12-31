import csv
import io
import re
from datetime import datetime, time, date, timedelta
from zoneinfo import ZoneInfo
from geopy.geocoders import Nominatim
from timezonefinder import TimezoneFinder
import swisseph as swe
import streamlit as st

st.set_page_config(page_title="BNN Astrology Analyzer", layout="wide")

SIGNS = [
    "Aries", "Taurus", "Gemini", "Cancer",
    "Leo", "Virgo", "Libra", "Scorpio",
    "Sagittarius", "Capricorn", "Aquarius", "Pisces",
]

# Standard sidereal bodies used in BNN (Ketu = Rahu + 180 deg)
PLANET_IDS = {
    "Sun": swe.SUN,
    "Moon": swe.MOON,
    "Mars": swe.MARS,
    "Mercury": swe.MERCURY,
    "Jupiter": swe.JUPITER,
    "Venus": swe.VENUS,
    "Saturn": swe.SATURN,
    "Rahu": swe.MEAN_NODE,
}

# Selectable BNN Karaka presets (each maps to a focal planet)
KARAKA_OPTIONS = {
    "Native / Self / Wisdom (Jupiter)": "Jupiter",
    "Career / Karma / Profession (Saturn)": "Saturn",
    "Wife / Wealth / Luxury / Conveyance (Venus)": "Venus",
    "Husband / Courage / Brother / Property (Mars)": "Mars",
    "Father / Authority / Fame / Soul (Sun)": "Sun",
    "Mother / Mind / Travel / Change (Moon)": "Moon",
    "Education / Business / Speech / Friends (Mercury)": "Mercury",
    "Foreign / Sudden Events / Paternal Grandfather (Rahu)": "Rahu",
    "Spirituality / Liberation / Maternal Grandfather (Ketu)": "Ketu",
}

LINK_WEIGHTS = {
    "Conjunction": 100,
    "Trine (1-5-9)": 75,
    "Opposition (1-7)": 50,
    "Neighbor (2/12)": 25,
}

CLUSTER_MIN_WEIGHT = 50  # Includes Conjunction (100%), Trine (75%), Opposition (50%)

PROGRESSION_YEARS_PER_SIGN = {
    "Jupiter": 1.0,
    "Saturn": 2.5,
    "Rahu": 1.5,
    "Ketu": 1.5,
    "Sun": 1.0,
    "Moon": 1.0,
    "Mars": 1.0,
    "Mercury": 1.0,
    "Venus": 1.0,
}

FAST_PLANETS_DEFAULT = ["Sun", "Mercury", "Venus", "Mars"]

PLANET_PLAIN_THEMES = {
    "Jupiter": "wisdom, guidance, growth, and the native's core direction",
    "Saturn": "work, duties, steady effort, and career structure",
    "Venus": "comforts, wealth, relationships, and vehicles",
    "Mars": "drive, courage, property, brothers, and decisive action",
    "Sun": "authority, recognition, leadership, and father figures",
    "Moon": "mindset, travel, home shifts, and mother figures",
    "Mercury": "learning, speech, trade, documents, and friends",
    "Rahu": "foreign links, sudden turns, and unconventional paths",
    "Ketu": "detachment, inner focus, research, and sudden closure",
}

SIGN_FLAVOR = {
    "Aries": ("Fire", "Movable", "fast starts, bold initiative, and direct action"),
    "Taurus": ("Earth", "Fixed", "steady building, comfort, and material stability"),
    "Gemini": ("Air", "Dual", "curiosity, quick talks, trade, and flexible plans"),
    "Cancer": ("Water", "Movable", "emotional care, home shifts, and protective instincts"),
    "Leo": ("Fire", "Fixed", "visibility, pride, creative authority, and lasting presence"),
    "Virgo": ("Earth", "Dual", "practical problem-solving, service, and fine-tuning details"),
    "Libra": ("Air", "Movable", "new partnerships, negotiation, balance, and social reach"),
    "Scorpio": ("Water", "Fixed", "deep focus, private strategy, and lasting transformation"),
    "Sagittarius": ("Fire", "Dual", "big-picture learning, travel, teaching, and shifting horizons"),
    "Capricorn": ("Earth", "Movable", "ambitious launches, structure, and measurable responsibility"),
    "Aquarius": ("Air", "Fixed", "networks, systems, collective goals, and steady innovation"),
    "Pisces": ("Water", "Dual", "imagination, empathy, quiet reflection, and adaptable transitions"),
}


@st.cache_resource
def get_timezone_finder() -> TimezoneFinder:
    return TimezoneFinder()


@st.cache_data(show_spinner=False, ttl=86400)
def resolve_city(city_query: str) -> dict | None:
    """Resolve any city name worldwide to coordinates and IANA timezone."""
    cleaned = city_query.strip()
    if not cleaned:
        return None
    try:
        geolocator = Nominatim(user_agent="bnn_astrology_analyzer_app", timeout=10)
        place = geolocator.geocode(cleaned, exactly_one=True)
        if not place:
            return None
        lat = float(place.latitude)
        lon = float(place.longitude)
        tz_name = get_timezone_finder().timezone_at(lng=lon, lat=lat) or "UTC"
        return {
            "label": place.address,
            "lat": lat,
            "lon": lon,
            "tz_name": tz_name,
        }
    except Exception:
        return None


def get_historical_utc_offset(
    target_date: date,
    target_time: time,
    tz_name: str,
) -> float:
    """Return the exact UTC offset in hours (including historical DST) for a date/time."""
    try:
        tz = ZoneInfo(tz_name)
        dt_local = datetime.combine(target_date, target_time, tzinfo=tz)
        offset = dt_local.utcoffset()
        if offset is not None:
            return offset.total_seconds() / 3600.0
    except Exception:
        pass
    return 0.0


def compute_chart(
    birth_date: date,
    birth_time: time,
    tz_offset_hours: float,
    lat: float,
    lon: float,
) -> dict:
    """Compute sidereal planet positions using Lahiri ayanamsha."""
    swe.set_sid_mode(swe.SIDM_LAHIRI, 0, 0)


    local_dt = datetime.combine(birth_date, birth_time)
    ut_hour = (
        local_dt.hour
        + local_dt.minute / 60.0
        + local_dt.second / 3600.0
        - tz_offset_hours
    )
    jd_ut = swe.julday(local_dt.year, local_dt.month, local_dt.day, ut_hour)

    flags = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED
    positions = {}

    for name, pid in PLANET_IDS.items():
        res, _ = swe.calc_ut(jd_ut, pid, flags)
        longitude = res[0] % 360.0
        speed = res[3]
        # Rahu/Ketu are always treated as retrograde in Nadi rules
        is_retro = True if name == "Rahu" else (speed < 0)
        sign_idx = int(longitude // 30)
        deg_in_sign = longitude % 30.0
        positions[name] = {
            "longitude": longitude,
            "sign_idx": sign_idx,
            "sign": SIGNS[sign_idx],
            "degree": deg_in_sign,
            "retro": is_retro,
        }

    rahu = positions["Rahu"]
    ketu_lon = (rahu["longitude"] + 180.0) % 360.0
    ketu_sign_idx = int(ketu_lon // 30)
    positions["Ketu"] = {
        "longitude": ketu_lon,
        "sign_idx": ketu_sign_idx,
        "sign": SIGNS[ketu_sign_idx],
        "degree": ketu_lon % 30.0,
        "retro": True,
    }

    return positions


def classify_sign_link(anchor_sign: int, target_sign: int) -> tuple[str, int] | None:
    """Return (link_label, weight_pct) from anchor_sign to target_sign."""
    diff = (target_sign - anchor_sign) % 12
    if diff == 0:
        return "Conjunction", LINK_WEIGHTS["Conjunction"]
    if diff in (4, 8):
        return "Trine (1-5-9)", LINK_WEIGHTS["Trine (1-5-9)"]
    if diff == 6:
        return "Opposition (1-7)", LINK_WEIGHTS["Opposition (1-7)"]
    if diff == 11:
        return "12th House (Behind)", LINK_WEIGHTS["Neighbor (2/12)"]
    if diff == 1:
        return "2nd House (Ahead)", LINK_WEIGHTS["Neighbor (2/12)"]
    return None

def analyze_karaka_links(
    positions: dict,
    karaka_planet: str,
    enable_retro_shift: bool = True,
) -> dict:
    """
    Order planets strictly as:
      1. 12th sign from target planet (ascending degree)
      2. Center cluster: target karaka + Conjunction (100%) + Trine (75%) + Opposition (50%)
         (ascending degree)
      3. 2nd sign from target planet (ascending degree)
    """
    anchor = positions[karaka_planet]
    anchor_signs = [(anchor["sign_idx"], "Direct sign")]
    if enable_retro_shift and anchor["retro"]:
        anchor_signs.append(((anchor["sign_idx"] - 1) % 12, "Retrograde previous sign"))

    cluster = [
        {
            "_deg_sort": anchor["degree"],
            "Zone": "Center Cluster",
            "Planet": karaka_planet,
            "Degree (°)": round(anchor["degree"], 2),
            "Planet Sign": anchor["sign"],
            "Retro": "Yes" if anchor["retro"] else "No",
            "Link Type": "Target Karaka",
            "Weight (%)": 100,
            "Basis": "Focal planet",
        }
    ]
    twelfth_wing = []
    second_wing = []

    for planet, pdata in positions.items():
        if planet == karaka_planet:
            continue

        target_signs = [(pdata["sign_idx"], "Natal sign")]
        if enable_retro_shift and pdata["retro"]:
            target_signs.append(((pdata["sign_idx"] - 1) % 12, "Retrograde previous sign"))

        best = None
        for a_sign, a_mode in anchor_signs:
            for t_sign, t_mode in target_signs:
                match = classify_sign_link(a_sign, t_sign)
                if match is None:
                    continue
                link_type, weight = match
                if best is None or weight > best["Weight (%)"]:
                    best = {
                        "_deg_sort": pdata["degree"],
                        "Zone": "",
                        "Planet": planet,
                        "Degree (°)": round(pdata["degree"], 2),
                        "Planet Sign": pdata["sign"],
                        "Retro": "Yes" if pdata["retro"] else "No",
                        "Link Type": link_type,
                        "Weight (%)": weight,
                        "Basis": f"{a_mode} -> {t_mode}",
                    }

        if best is None:
            continue

        if best["Weight (%)"] >= CLUSTER_MIN_WEIGHT:
            best["Zone"] = "Center Cluster"
            cluster.append(best)
        elif best["Link Type"] == "12th House (Behind)":
            best["Zone"] = "12th House (Before Cluster)"
            twelfth_wing.append(best)
        else:
            best["Zone"] = "2nd House (After Cluster)"
            second_wing.append(best)

    twelfth_wing.sort(key=lambda r: r["_deg_sort"])
    cluster.sort(
        key=lambda r: (
            r["_deg_sort"],
            -r["Weight (%)"],
            0 if r["Planet"] == karaka_planet else 1,
        )
    )
    second_wing.sort(key=lambda r: r["_deg_sort"])

    ordered_all = twelfth_wing + cluster + second_wing
    rows = []
    for seq, item in enumerate(ordered_all, start=1):
        clean = {"Seq": seq}
        clean.update({k: v for k, v in item.items() if k != "_deg_sort"})
        rows.append(clean)

    def fmt_node(item: dict) -> str:
        r_tag = " (R)" if item["Retro"] == "Yes" else ""
        if item["Link Type"] == "Target Karaka":
            return f"[{item['Planet']}{r_tag} {item['Degree (°)']:.2f}°]"
        return f"{item['Planet']}{r_tag} {item['Degree (°)']:.2f}° ({item['Weight (%)']}%)"

    left_str = " → ".join(fmt_node(x) for x in twelfth_wing)
    center_str = "[ " + " + ".join(fmt_node(x) for x in cluster) + " ]"
    right_str = " → ".join(fmt_node(x) for x in second_wing)

    parts = [p for p in (left_str, center_str, right_str) if p]
    return {
        "formula": "  ⇒  ".join(parts),
        "rows": rows,
    }
    def fmt_node(item: dict) -> str:
        r_tag = " (R)" if item["Retro"] == "Yes" else ""
        if item["Link Type"] == "Target Karaka":
            return f"[{item['Planet']}{r_tag} {item['Degree (°)']:.2f}°]"
        return f"{item['Planet']}{r_tag} {item['Degree (°)']:.2f}° ({item['Weight (%)']}%)"

    left_str = " → ".join(fmt_node(x) for x in behind)
    center_str = "[ " + " + ".join(fmt_node(x) for x in cluster) + " ]"
    right_str = " → ".join(fmt_node(x) for x in ahead)

    parts = [p for p in (left_str, center_str, right_str) if p]
    return {
        "formula": "  ⇒  ".join(parts),
        "rows": rows,
    }


def compute_impacted_signs(
    natal_chart: dict,
    transit_chart: dict,
    target_planet: str,
    birth_date: date,
    event_date: date,
    close_orb_deg: float = 3.0,
    use_custom_bnn_cycles: bool = False,
) -> list[dict]:
    """
    Identify and highlight signs impacted by the selected target planet via:
      1. Progression activation (1 sign/year default, or planet-specific BNN cycle)
      2. Direct transit (target planet currently transiting the sign)
      3. Transit trine (5th or 9th sign from the transiting target planet)
      4. Close transit orb to natal planets occupying that sign
    """
    age_years = max(0.0, (event_date - birth_date).days / 365.2425)
    years_per_sign = (
        PROGRESSION_YEARS_PER_SIGN.get(target_planet, 1.0)
        if use_custom_bnn_cycles
        else 1.0
    )
    prog_steps = int(age_years // years_per_sign)
    natal_sign_idx = natal_chart[target_planet]["sign_idx"]
    prog_sign_idx = (natal_sign_idx + prog_steps) % 12

    t_data = transit_chart[target_planet]
    t_sign_idx = t_data["sign_idx"]
    t_deg = t_data["degree"]
    t_trines = {(t_sign_idx + 4) % 12, (t_sign_idx + 8) % 12}

    impacted = []
    for s_idx, sign_name in enumerate(SIGNS):
        triggers = []

        if s_idx == prog_sign_idx:
            triggers.append(
                f"Progression active (age {age_years:.1f}y, {years_per_sign:g}y/sign)"
            )
        if s_idx == t_sign_idx:
            triggers.append(f"Transit occupying sign ({t_deg:.2f}°)")
        if s_idx in t_trines:
            rel = "5th" if (s_idx - t_sign_idx) % 12 == 4 else "9th"
            triggers.append(f"Transit {rel} trine (from {SIGNS[t_sign_idx]})")

        close_hits = []
        occupants = []
        for p_name, p_data in natal_chart.items():
            if p_data["sign_idx"] != s_idx:
                continue
            occupants.append(f"{p_name} ({p_data['degree']:.2f}°)")
            deg_gap = abs(p_data["degree"] - t_deg)
            if deg_gap <= close_orb_deg:
                close_hits.append(f"{p_name} (Δ {deg_gap:.2f}°)")

        if close_hits:
            triggers.append(
                f"Close to transit {target_planet} {t_deg:.2f}° (≤ {close_orb_deg:.1f}°): "
                + ", ".join(close_hits)
            )

        if triggers:
            impacted.append(
                {
                    "Sign": sign_name,
                    "Trigger Count": len(triggers),
                    "Activation Reasons": " | ".join(triggers),
                    "Natal Planets in Sign": ", ".join(occupants) if occupants else "Empty",
                }
            )

    impacted.sort(key=lambda r: (-r["Trigger Count"], SIGNS.index(r["Sign"])))
    return impacted


def scan_fast_planet_triggers(
    natal_chart: dict,
    target_sign_name: str,
    start_date: date,
    tz_name: str,
    lat: float,
    lon: float,
    lookahead_days: int = 90,
    include_moon: bool = False,
    close_orb_deg: float = 3.0,
) -> dict:
    """
    Scan forward day-by-day (12:00 local time) to return:
      - windows: individual fast-planet trigger date windows
      - overlaps: date windows where 2+ distinct fast planets simultaneously
        trigger target_sign_name (transit, 5th/9th trine, or close natal degree)
    """
    target_idx = SIGNS.index(target_sign_name)
    fast_list = (
        ["Moon"] + FAST_PLANETS_DEFAULT if include_moon else list(FAST_PLANETS_DEFAULT)
    )
    natal_occupants = [
        (p_name, p_data["degree"])
        for p_name, p_data in natal_chart.items()
        if p_data["sign_idx"] == target_idx
    ]

    hits_by_key: dict[tuple[str, str], list[date]] = {}
    daily_active: dict[date, dict[str, list[str]]] = {}
    sample_time = time(12, 0)

    for offset in range(lookahead_days + 1):
        d = start_date + timedelta(days=offset)
        day_tz_offset = get_historical_utc_offset(d, sample_time, tz_name)
        day_chart = compute_chart(d, sample_time, day_tz_offset, lat, lon)

        for fp in fast_list:
            fp_data = day_chart[fp]
            fp_sign = fp_data["sign_idx"]
            fp_deg = fp_data["degree"]
            diff = (target_idx - fp_sign) % 12

            day_reasons = []
            if diff == 0:
                day_reasons.append(f"Transiting {target_sign_name}")
            elif diff in (4, 8):
                rel = "5th" if diff == 4 else "9th"
                day_reasons.append(f"{rel} trine from {SIGNS[fp_sign]}")

            if diff in (0, 4, 8):
                for n_planet, n_deg in natal_occupants:
                    if abs(fp_deg - n_deg) <= close_orb_deg:
                        day_reasons.append(
                            f"Close degree to natal {n_planet} ({n_deg:.2f}°)"
                        )

            if day_reasons:
                daily_active.setdefault(d, {})[fp] = day_reasons
                for reason in day_reasons:
                    hits_by_key.setdefault((fp, reason), []).append(d)

    windows = []
    for (fp, reason), active_dates in hits_by_key.items():
        active_dates.sort()
        win_start = active_dates[0]
        win_prev = active_dates[0]

        for cur in active_dates[1:]:
            if (cur - win_prev).days == 1:
                win_prev = cur
            else:
                windows.append(
                    {
                        "Fast Planet": fp,
                        "Trigger": reason,
                        "Start Date": win_start.isoformat(),
                        "End Date": win_prev.isoformat(),
                        "Days": (win_prev - win_start).days + 1,
                    }
                )
                win_start = cur
                win_prev = cur

        windows.append(
            {
                "Fast Planet": fp,
                "Trigger": reason,
                "Start Date": win_start.isoformat(),
                "End Date": win_prev.isoformat(),
                "Days": (win_prev - win_start).days + 1,
            }
        )

    windows.sort(key=lambda r: (r["Start Date"], r["Fast Planet"], r["Trigger"]))

    overlaps = []
    overlap_dates = sorted(
        d for d, pmap in daily_active.items() if len(pmap) >= 2
    )
    if overlap_dates:
        def signature(d: date) -> tuple[str, ...]:
            return tuple(sorted(daily_active[d].keys()))

        def format_details(d: date, planets: tuple[str, ...]) -> str:
            return " | ".join(
                f"{p}: {', '.join(daily_active[d][p])}" for p in planets
            )

        run_start = overlap_dates[0]
        run_prev = overlap_dates[0]
        run_planets = signature(run_start)

        for cur in overlap_dates[1:]:
            cur_planets = signature(cur)
            if (cur - run_prev).days == 1 and cur_planets == run_planets:
                run_prev = cur
            else:
                overlaps.append(
                    {
                        "Overlap Count": len(run_planets),
                        "Overlapping Planets": ", ".join(run_planets),
                        "Start Date": run_start.isoformat(),
                        "End Date": run_prev.isoformat(),
                        "Days": (run_prev - run_start).days + 1,
                        "Active Triggers": format_details(run_start, run_planets),
                    }
                )
                run_start = cur
                run_prev = cur
                run_planets = cur_planets

        overlaps.append(
            {
                "Overlap Count": len(run_planets),
                "Overlapping Planets": ", ".join(run_planets),
                "Start Date": run_start.isoformat(),
                "End Date": run_prev.isoformat(),
                "Days": (run_prev - run_start).days + 1,
                "Active Triggers": format_details(run_start, run_planets),
            }
        )

    overlaps.sort(key=lambda r: (-r["Overlap Count"], r["Start Date"]))
    return {"windows": windows, "overlaps": overlaps}


def describe_sign(sign_name: str) -> str:
    """Return a concise element + modality phrase for a zodiac sign."""
    element, modality, style = SIGN_FLAVOR[sign_name]
    return f"**{element} · {modality}** energy favoring {style}"


def build_plain_english_summary(
    selected_label: str,
    focal_planet: str,
    focal_data: dict,
    cluster_result: dict,
    impacted_row: dict,
    fast_scan: dict,
    lookahead_days: int,
) -> str:
    """Generate a plain-English BNN reading with sign element and modality flavor."""
    rows = cluster_result["rows"]
    behind_names = [r["Planet"] for r in rows if r["Zone"].startswith("Behind")]
    center_names = [
        r["Planet"]
        for r in rows
        if r["Zone"] == "Center Cluster" and r["Planet"] != focal_planet
    ]
    ahead_names = [r["Planet"] for r in rows if r["Zone"].startswith("Ahead")]

    karaka_topic = selected_label.split(" (")[0].lower()
    retro_note = " (retrograde)" if focal_data["retro"] else ""
    natal_sign = focal_data["sign"]

    lines = [
        f"**Focus ({karaka_topic}):** `{focal_planet}`{retro_note} sits in "
        f"**{natal_sign}** at **{focal_data['degree']:.2f}°**, pointing to "
        f"{PLANET_PLAIN_THEMES[focal_planet]}. That sign carries {describe_sign(natal_sign)}."
    ]

    if center_names:
        themes = "; ".join(
            f"**{p}** ({PLANET_PLAIN_THEMES[p]})" for p in center_names
        )
        lines.append(
            f"**Core cluster (100% / 75% / 50%, ascending degree):** `{focal_planet}` "
            f"works directly with {themes}."
        )
    else:
        lines.append(
            f"**Core cluster:** `{focal_planet}` has no conjunction, trine, or 1/7 "
            f"opposition partners under the current settings."
        )

    wing_notes = []
    if behind_names:
        wing_notes.append(
            f"background support or past buildup from **{' and '.join(behind_names)}** (2/12 behind)"
        )
    if ahead_names:
        wing_notes.append(
            f"next-step developments linked to **{' and '.join(ahead_names)}** (2/12 ahead)"
        )
    if wing_notes:
        lines.append("**Surrounding 2/12 influences:** " + ", plus ".join(wing_notes) + ".")

    sign_name = impacted_row["Sign"]
    lines.append(
        f"**Why {sign_name} is active now:** {impacted_row['Activation Reasons']}. "
        f"Events playing out through **{sign_name}** express {describe_sign(sign_name)}."
    )

    if fast_scan["overlaps"]:
        top = fast_scan["overlaps"][0]
        fast_themes = ", ".join(
            f"**{p}** ({PLANET_PLAIN_THEMES[p]})"
            for p in top["Overlapping Planets"].split(", ")
        )
        lines.append(
            f"**Peak event window:** **{top['Start Date']}** to **{top['End Date']}** "
            f"({top['Days']} day(s)), when **{top['Overlap Count']} fast planets** overlap "
            f"on **{sign_name}** — bringing together {fast_themes}."
        )
    elif fast_scan["windows"]:
        first_win = fast_scan["windows"][0]
        lines.append(
            f"**Next single-planet trigger:** No 2+ fast-planet overlap appears in the "
            f"next {lookahead_days} days; the earliest individual trigger is "
            f"**{first_win['Fast Planet']}** ({first_win['Trigger']}) from "
            f"**{first_win['Start Date']}** to **{first_win['End Date']}**."
        )
    else:
        lines.append(
            f"**Timing note:** No fast-planet triggers hit **{sign_name}** within the "
            f"next {lookahead_days} days."
        )

    return "\n\n".join(lines)


def format_summary_txt(
    selected_label: str,
    focal_planet: str,
    selected_sign: str,
    formula: str,
    summary_md: str,
    fast_scan: dict,
) -> str:
    """Build a clean plain-text (.txt) reading with markdown markers removed."""
    clean_body = re.sub(r"[*`]", "", summary_md)
    lines = [
        f"BNN Astrology Event Summary — {selected_label}",
        f"Target Planet: {focal_planet} | Impacted Sign: {selected_sign}",
        f"Combination: {formula}",
        "-" * 64,
        clean_body,
    ]

    if fast_scan["overlaps"]:
        lines.extend(["", "Flagged 2+ Fast-Planet Overlap Windows:"])
        for row in fast_scan["overlaps"]:
            lines.append(
                f"  - {row['Start Date']} to {row['End Date']} ({row['Days']} day(s)): "
                f"{row['Overlap Count']} planets [{row['Overlapping Planets']}] | "
                f"{row['Active Triggers']}"
            )
    elif fast_scan["windows"]:
        lines.extend(["", "Individual Fast-Planet Trigger Windows:"])
        for row in fast_scan["windows"]:
            lines.append(
                f"  - {row['Start Date']} to {row['End Date']} ({row['Days']} day(s)): "
                f"{row['Fast Planet']} — {row['Trigger']}"
            )

    return "\n".join(lines) + "\n"


def format_windows_csv(
    focal_planet: str,
    selected_sign: str,
    fast_scan: dict,
) -> str:
    """Serialize overlap windows (or individual windows if none overlap) to CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Target Planet",
            "Impacted Sign",
            "Window Type",
            "Planet Count",
            "Planets",
            "Start Date",
            "End Date",
            "Days",
            "Active Triggers",
        ]
    )

    if fast_scan["overlaps"]:
        for row in fast_scan["overlaps"]:
            writer.writerow(
                [
                    focal_planet,
                    selected_sign,
                    "Overlap (2+)",
                    row["Overlap Count"],
                    row["Overlapping Planets"],
                    row["Start Date"],
                    row["End Date"],
                    row["Days"],
                    row["Active Triggers"],
                ]
            )
    else:
        for row in fast_scan["windows"]:
            writer.writerow(
                [
                    focal_planet,
                    selected_sign,
                    "Single Planet",
                    1,
                    row["Fast Planet"],
                    row["Start Date"],
                    row["End Date"],
                    row["Days"],
                    row["Trigger"],
                ]
            )

    return buf.getvalue()


st.title("Bhrigu Nandi Nadi (BNN) Analyzer")
st.caption("Sidereal Lahiri Ayanamsha | Conjunction 100% | Trine 75% | 1/7 Opposition 50% | 2/12 Neighbor 25%")

with st.sidebar:
    st.header("Birth Details")
    b_date = st.date_input(
        "Date of Birth",
        value=date(1995, 5, 15),
        min_value=date(1900, 1, 1),
        max_value=date(2100, 12, 31),
    )
    b_time = st.time_input(
        "Time of Birth (24h, exact to the second)",
        value=time(10, 30, 0),
        step=timedelta(minutes=1),
    )
    city_input = st.text_input(
        "Birth City (any city worldwide)",
        value="Mumbai, India",
        help="Type any city and country, e.g. 'Pune, India', 'London, UK', or 'New York, USA'.",
    )

    city_match = resolve_city(city_input)
    if city_match:
        default_lat = city_match["lat"]
        default_lon = city_match["lon"]
        resolved_tz = city_match["tz_name"]
        st.caption(f"Matched: {city_match['label']} (`{resolved_tz}`)")
    else:
        default_lat = 19.0760
        default_lon = 72.8777
        resolved_tz = "Asia/Kolkata"
        if city_input.strip():
            st.warning("City lookup unavailable right now — using manual coordinates below.")

    auto_tz_offset = get_historical_utc_offset(b_date, b_time, resolved_tz)
    with st.expander("Coordinates & timezone override", expanded=False):
        lat = st.number_input("Latitude", value=float(default_lat), format="%.4f")
        lon = st.number_input("Longitude", value=float(default_lon), format="%.4f")
        tz_offset = st.number_input(
            f"Birth UTC Offset (hours, auto from {resolved_tz})",
            value=float(auto_tz_offset),
            step=0.25,
            format="%.2f",
        )

    enable_retro = st.checkbox("Enable retrograde previous-sign shift", value=True)

    st.divider()
    st.header("Transit & Progression")
    event_date = st.date_input(
        "Transit / Event Date",
        value=date(2026, 12, 31),
        min_value=date(1900, 1, 1),
        max_value=date(2100, 12, 31),
    )
    event_time = st.time_input("Transit Time (24h)", value=time(12, 0))
    close_orb = st.slider("Close transit degree orb (°)", 0.5, 10.0, 3.0, 0.5)
    use_bnn_cycles = st.checkbox(
        "Use planet-specific BNN progression cycles (Saturn 2.5y, Nodes 1.5y)",
        value=False,
    )
    lookahead_days = st.slider("Fast-planet scan window (days)", 15, 365, 90, 15)
    include_moon = st.checkbox(
        "Include Moon (pinpoints 2–3 day triggers)", value=False
    )

transit_tz_offset = get_historical_utc_offset(event_date, event_time, resolved_tz)
chart = compute_chart(b_date, b_time, tz_offset, lat, lon)
transit_chart = compute_chart(event_date, event_time, transit_tz_offset, lat, lon)

st.caption(
    f"Birth chart: **{b_date.isoformat()} {b_time.strftime('%H:%M:%S')}** "
    f"(`UTC{tz_offset:+.2f}`, `{lat:.4f}°, {lon:.4f}°`, `{resolved_tz}`)"
)

def format_position_rows(positions: dict) -> list[dict]:
    return [
        {
            "Planet": name,
            "Sign": data["sign"],
            "Degree in Sign": f"{data['degree']:.2f}°",
            "Sidereal Longitude": f"{data['longitude']:.2f}°",
            "Retrograde": "R" if data["retro"] else "D",
        }
        for name, data in positions.items()
    ]


st.subheader("1. Natal Planetary Positions (Lahiri Sidereal, Geocentric)")
st.dataframe(format_position_rows(chart), use_container_width=True, hide_index=True)

st.subheader("2. Transit Planetary Positions (Lahiri Sidereal, Geocentric)")
st.caption(
    f"Transit snapshot: **{event_date.isoformat()} {event_time.strftime('%H:%M:%S')}** "
    f"(`UTC{transit_tz_offset:+.2f}`, `{resolved_tz}`, Mean Node)"
)
st.dataframe(format_position_rows(transit_chart), use_container_width=True, hide_index=True)

st.subheader("3. Dynamic Karaka Selection & Clustered Degree Order")
num_slots = st.slider("Number of Karaka dropdowns to compare", min_value=1, max_value=5, value=2)
default_labels = list(KARAKA_OPTIONS.keys())

for i in range(num_slots):
    selected_label = st.selectbox(
        f"Karaka #{i + 1}",
        options=default_labels,
        index=i % len(default_labels),
        key=f"karaka_slot_{i}",
    )
    focal_planet = KARAKA_OPTIONS[selected_label]
    focal_data = chart[focal_planet]
    retro_tag = " (R)" if focal_data["retro"] else ""
    st.markdown(
        f"**{selected_label}** — `{focal_planet}{retro_tag}` in **{focal_data['sign']}** at **{focal_data['degree']:.2f}°**"
    )

    result = analyze_karaka_links(chart, focal_planet, enable_retro_shift=enable_retro)
    st.markdown(f"**Combination:** `{result['formula']}`")
    st.dataframe(result["rows"], use_container_width=True, hide_index=True)

    impacted_signs = compute_impacted_signs(
        natal_chart=chart,
        transit_chart=transit_chart,
        target_planet=focal_planet,
        birth_date=b_date,
        event_date=event_date,
        close_orb_deg=close_orb,
        use_custom_bnn_cycles=use_bnn_cycles,
    )
    if impacted_signs:
        badges = " ".join(
            f":orange-badge[**{row['Sign']}** ({row['Trigger Count']})]"
            for row in impacted_signs
        )
        st.markdown(f"**Impacted Signs for `{focal_planet}`:** {badges}")
        st.dataframe(impacted_signs, use_container_width=True, hide_index=True)

        selected_sign = st.selectbox(
            f"Inspect fast-planet triggers for sign ({focal_planet})",
            options=[row["Sign"] for row in impacted_signs],
            key=f"trigger_sign_{i}_{focal_planet}",
        )
        fast_scan = scan_fast_planet_triggers(
            natal_chart=chart,
            target_sign_name=selected_sign,
            start_date=event_date,
            tz_name=resolved_tz,
            lat=lat,
            lon=lon,
            lookahead_days=lookahead_days,
            include_moon=include_moon,
            close_orb_deg=close_orb,
        )

        selected_impact_row = next(
            row for row in impacted_signs if row["Sign"] == selected_sign
        )
        summary_md = build_plain_english_summary(
            selected_label=selected_label,
            focal_planet=focal_planet,
            focal_data=focal_data,
            cluster_result=result,
            impacted_row=selected_impact_row,
            fast_scan=fast_scan,
            lookahead_days=lookahead_days,
        )
        with st.container(border=True):
            st.markdown("#### Plain-English Event Summary")
            st.markdown(summary_md)

            txt_payload = format_summary_txt(
                selected_label=selected_label,
                focal_planet=focal_planet,
                selected_sign=selected_sign,
                formula=result["formula"],
                summary_md=summary_md,
                fast_scan=fast_scan,
            )
            csv_payload = format_windows_csv(
                focal_planet=focal_planet,
                selected_sign=selected_sign,
                fast_scan=fast_scan,
            )
            file_slug = f"bnn_{focal_planet.lower()}_{selected_sign.lower()}_{event_date.isoformat()}"
            col_txt, col_csv = st.columns(2)
            with col_txt:
                st.download_button(
                    label="Download Summary (.txt)",
                    data=txt_payload.encode("utf-8"),
                    file_name=f"{file_slug}.txt",
                    mime="text/plain",
                    key=f"dl_txt_{i}_{focal_planet}_{selected_sign}",
                    use_container_width=True,
                )
            with col_csv:
                st.download_button(
                    label="Download Overlap Windows (.csv)",
                    data=csv_payload.encode("utf-8"),
                    file_name=f"{file_slug}_windows.csv",
                    mime="text/csv",
                    key=f"dl_csv_{i}_{focal_planet}_{selected_sign}",
                    use_container_width=True,
                )

        if fast_scan["overlaps"]:
            top_hit = fast_scan["overlaps"][0]
            st.warning(
                f"Flagged overlap on **{selected_sign}**: "
                f"**{top_hit['Overlap Count']} fast planets** "
                f"({top_hit['Overlapping Planets']}) overlap from "
                f"**{top_hit['Start Date']}** to **{top_hit['End Date']}** "
                f"({top_hit['Days']} day(s))."
            )
            st.dataframe(fast_scan["overlaps"], use_container_width=True, hide_index=True)
        else:
            st.info(
                f"No 2+ fast-planet overlaps on {selected_sign} in the next {lookahead_days} days."
            )

        if fast_scan["windows"]:
            st.markdown(
                f"**Individual Fast-Planet Event Triggers for `{selected_sign}`** "
                f"({event_date.isoformat()} → {(event_date + timedelta(days=lookahead_days)).isoformat()})"
            )
            st.dataframe(fast_scan["windows"], use_container_width=True, hide_index=True)
    else:
        st.info(f"No signs triggered for {focal_planet} on {event_date}.")
