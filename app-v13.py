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

SIGN_LORDS = [
    "Mars",     # Aries
    "Venus",    # Taurus
    "Mercury",  # Gemini
    "Moon",     # Cancer
    "Sun",      # Leo
    "Mercury",  # Virgo
    "Venus",    # Libra
    "Mars",     # Scorpio
    "Jupiter",  # Sagittarius
    "Saturn",   # Capricorn
    "Saturn",   # Aquarius
    "Jupiter",  # Pisces
]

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
    "Sign Exchange (Parivartana)": 100,
    "Trine (1-5-9)": 75,
    "Opposition (1-7)": 50,
    "Neighbor (2/12)": 25,
}

CLUSTER_MIN_WEIGHT = 50  # Includes Conjunction / Exchange (100%), Trine (75%), Opposition (50%)

# Full orbital periods in years (Jupiter 12y -> 1.0y/sign, Saturn 30y -> 2.5y/sign, Nodes custom default 18y -> 1.5y/sign)
ORBITAL_PERIOD_YEARS = {
    "Jupiter": 12.0,
    "Saturn": 30.0,
    "Rahu": 18.0,
    "Ketu": 18.0,
    "Sun": 12.0,
    "Moon": 12.0,
    "Mars": 12.0,
    "Mercury": 12.0,
    "Venus": 12.0,
}

MAJOR_PLANETS = ["Jupiter", "Saturn", "Rahu", "Ketu"]
FAST_PLANETS_DEFAULT = ["Sun", "Mercury", "Venus", "Mars"]

RELATIVE_HOUSE_THEMES = {
    1: "1st from natal — self-reset, core identity, and direct start of the planet's agenda",
    2: "2nd from natal — money, resources, family support, and next-step buildup",
    3: "3rd from natal — initiative, communication, paperwork, skills, and short trips",
    4: "4th from natal — home, comfort, property, peace of mind, and foundations",
    5: "5th from natal — creativity, planning, children, learning, and trine flow",
    6: "6th from natal — daily grind, problem-solving, service, competition, and health routines",
    7: "7th from natal — partnerships, clients, public dealings, and direct counterweight",
    8: "8th from natal — sudden shifts, deep research, hidden factors, and transformation",
    9: "9th from natal — guidance, mentors, long travel, higher study, and trine support",
    10: "10th from natal — visible action, career milestones, authority, and results",
    11: "11th from natal — gains, networks, friends, fulfillment, and scaling up",
    12: "12th from natal — background prep, foreign links, expenses, release, and rest",
}

PLANET_LIFE_AREAS = {
    "Jupiter": [
        "Self, identity, and overall life direction",
        "Wisdom, mentors, higher learning, and dharma",
        "Children, growth opportunities, and reputation",
        "Legal/advisory judgment and ethical choices",
    ],
    "Saturn": [
        "Career, profession, livelihood, and daily work",
        "Long-term duties, discipline, and karmic obligations",
        "Senior staff, labor, service roles, and delays/tests",
        "Organizational structure and endurance",
    ],
    "Venus": [
        "Wife/spouse harmony, love, and partnerships",
        "Liquid wealth, savings, luxury, and comforts",
        "Vehicles, arts, design, hospitality, and lifestyle",
        "Recovery, diplomacy, and protective grace (Sanjivani)",
    ],
    "Mars": [
        "Husband/partner drive, courage, and stamina",
        "Land, real estate, construction, and fixed property",
        "Brothers, teammates, competition, and engineering",
        "Surgery, tools, conflict, and decisive execution",
    ],
    "Sun": [
        "Father, authority figures, and government dealings",
        "Status, visibility, promotion, and leadership",
        "Vitality, confidence, and core purpose",
        "Public institutions and executive roles",
    ],
    "Moon": [
        "Mother, emotional peace, and mental state",
        "Home environment, relocation, and short travel",
        "Public-facing work, liquids, food, and care",
        "Fluctuations, adaptability, and intuition",
    ],
    "Mercury": [
        "Education, exams, analytical skill, and writing",
        "Business, trade, contracts, and documentation",
        "Speech, communication, media, and friends",
        "Maternal relatives, accounting, and tech systems",
    ],
    "Rahu": [
        "Foreign travel, overseas links, and distant relocation",
        "Sudden breakthroughs, unconventional paths, and scale",
        "Technology, mass media, research, and speculation",
        "Paternal grandfather and cross-cultural networks",
    ],
    "Ketu": [
        "Spirituality, detachment, meditation, and closure",
        "Deep research, coding, occult study, and precision",
        "Breaks, endings, minimalism, and liberation",
        "Maternal grandfather and behind-the-scenes work",
    ],
}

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

NATURAL_BENEFICS = {"Jupiter", "Venus", "Mercury", "Moon"}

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


def ordinal(n: int) -> str:
    if 10 <= (n % 100) <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


@st.cache_resource
def get_timezone_finder() -> TimezoneFinder:
    return TimezoneFinder()


@st.cache_data(show_spinner=False, ttl=86400)
def resolve_city(city_query: str) -> dict | None:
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
) -> dict:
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


def format_position_rows(positions: dict) -> list[dict]:
    return [
        {
            "Planet": name,
            "Sign": data["sign"],
            "Sign Lord": SIGN_LORDS[data["sign_idx"]],
            "Degree in Sign": f"{data['degree']:.2f}°",
            "Sidereal Longitude": f"{data['longitude']:.2f}°",
            "Retrograde": "R" if data["retro"] else "D",
        }
        for name, data in positions.items()
    ]


def is_parivartana_exchange(positions: dict, planet_a: str, planet_b: str) -> bool:
    if planet_a in ("Rahu", "Ketu") or planet_b in ("Rahu", "Ketu"):
        return False
    sign_a = positions[planet_a]["sign_idx"]
    sign_b = positions[planet_b]["sign_idx"]
    if sign_a == sign_b:
        return False
    return SIGN_LORDS[sign_a] == planet_b and SIGN_LORDS[sign_b] == planet_a


def should_apply_retro_shift(
    planet_name: str,
    pdata: dict,
    enable_retro_shift: bool,
    shift_nodes: bool,
) -> bool:
    if not enable_retro_shift or not pdata["retro"]:
        return False
    if planet_name in ("Rahu", "Ketu") and not shift_nodes:
        return False
    return True


def classify_sign_link(anchor_sign: int, target_sign: int) -> tuple[str, int] | None:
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
    shift_nodes: bool = False,
    enable_parivartana: bool = True,
) -> dict:
    anchor = positions[karaka_planet]
    anchor_signs = [(anchor["sign_idx"], "Direct sign")]
    if should_apply_retro_shift(karaka_planet, anchor, enable_retro_shift, shift_nodes):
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
            "Support / Buffer": "Focal planet",
            "Basis": "Focal planet",
        }
    ]
    twelfth_wing = []
    second_wing = []

    for planet, pdata in positions.items():
        if planet == karaka_planet:
            continue

        best = None
        if enable_parivartana and is_parivartana_exchange(positions, karaka_planet, planet):
            best = {
                "_deg_sort": pdata["degree"],
                "Zone": "Center Cluster",
                "Planet": planet,
                "Degree (°)": round(pdata["degree"], 2),
                "Planet Sign": pdata["sign"],
                "Retro": "Yes" if pdata["retro"] else "No",
                "Link Type": "Sign Exchange (Parivartana)",
                "Weight (%)": LINK_WEIGHTS["Sign Exchange (Parivartana)"],
                "Support / Buffer": (
                    "Venus buffer (Sanjivani)"
                    if planet == "Venus"
                    else ("Benefic support" if planet in NATURAL_BENEFICS else "Karmic / intense")
                ),
                "Basis": (
                    f"{karaka_planet} in {anchor['sign']} (lord {planet}) <-> "
                    f"{planet} in {pdata['sign']} (lord {karaka_planet})"
                ),
            }
        else:
            target_signs = [(pdata["sign_idx"], "Natal sign")]
            if should_apply_retro_shift(planet, pdata, enable_retro_shift, shift_nodes):
                target_signs.append(((pdata["sign_idx"] - 1) % 12, "Retrograde previous sign"))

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
                            "Support / Buffer": (
                                "Venus buffer (Sanjivani)"
                                if planet == "Venus"
                                else (
                                    "Benefic support"
                                    if planet in NATURAL_BENEFICS
                                    else "Karmic / intense"
                                )
                            ),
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
        ex_tag = " Exch" if item["Link Type"] == "Sign Exchange (Parivartana)" else ""
        return f"{item['Planet']}{r_tag} {item['Degree (°)']:.2f}° ({item['Weight (%)']}%{ex_tag})"

    left_str = " → ".join(fmt_node(x) for x in twelfth_wing)
    center_str = "[ " + " + ".join(fmt_node(x) for x in cluster) + " ]"
    right_str = " → ".join(fmt_node(x) for x in second_wing)

    parts = [p for p in (left_str, center_str, right_str) if p]
    return {
        "formula": "  ⇒  ".join(parts),
        "rows": rows,
    }


def compute_progressed_sign(
    natal_data: dict,
    planet_name: str,
    age_years: float,
    use_degree_adjusted: bool = False,
    nodal_cycle_years: float = 18.0,
) -> tuple[int, str, str]:
    natal_sign = natal_data["sign_idx"]
    natal_deg = natal_data["degree"]
    if planet_name in ("Rahu", "Ketu"):
        period = float(nodal_cycle_years)
    else:
        period = ORBITAL_PERIOD_YEARS.get(planet_name, 12.0)
    years_per_sign = period / 12.0

    if not use_degree_adjusted:
        start_sign = natal_sign
        start_note = ""
        if planet_name == "Jupiter" and natal_data["retro"]:
            start_sign = (natal_sign - 1) % 12
            start_note = ", R start 12th"
        steps = int(age_years // years_per_sign)
        idx = (start_sign + steps) % 12
        dir_label = "Forward (12th start, R)" if start_note else "Forward (whole-sign)"
        note = (
            f"Whole-sign progression active "
            f"({period:g}y cycle, {years_per_sign:.2f}y/sign, forward{start_note}, age {age_years:.1f}y)"
        )
        return idx, note, dir_label

    is_retro_dir = planet_name in ("Rahu", "Ketu") or natal_data["retro"]
    step_dir = -1 if is_retro_dir else 1
    dir_label = "Backward (R/Node)" if step_dir == -1 else "Forward (D)"
    deg_per_year = 360.0 / period
    rem_deg_in_natal = natal_deg if step_dir == -1 else (30.0 - natal_deg)
    years_to_leave_natal = rem_deg_in_natal / deg_per_year

    if age_years < years_to_leave_natal:
        idx = natal_sign
        note = (
            f"Degree-adjusted progression in natal sign "
            f"({period:g}y cycle, {years_per_sign:.2f}y/sign, {dir_label})"
        )
    else:
        after_natal = age_years - years_to_leave_natal
        signs_moved = 1 + int(after_natal // years_per_sign)
        idx = (natal_sign + step_dir * signs_moved) % 12
        note = (
            f"Degree-adjusted progression active "
            f"({period:g}y cycle, {years_per_sign:.2f}y/sign, {dir_label})"
        )
    return idx, note, dir_label


def build_progression_overview(
    natal_chart: dict,
    birth_date: date,
    event_date: date,
    use_degree_adjusted: bool = False,
    nodal_cycle_years: float = 18.0,
) -> list[dict]:
    age_years = max(0.0, (event_date - birth_date).days / 365.2425)
    jup_sign_idx = natal_chart["Jupiter"]["sign_idx"]
    rows = []

    for planet, pdata in natal_chart.items():
        natal_idx = pdata["sign_idx"]
        prog_idx, _, direction = compute_progressed_sign(
            pdata,
            planet,
            age_years,
            use_degree_adjusted=use_degree_adjusted,
            nodal_cycle_years=nodal_cycle_years,
        )
        rel_self_house = ((prog_idx - natal_idx) % 12) + 1
        rel_jup_house = ((prog_idx - jup_sign_idx) % 12) + 1
        rows.append(
            {
                "Planet": planet,
                "_prog_sign_idx": prog_idx,
                "Natal Sign": f"{pdata['sign']} ({pdata['degree']:.2f}°)",
                "Direction": direction,
                "Progressed Sign": SIGNS[prog_idx],
                "Active House (from Own Natal)": f"{ordinal(rel_self_house)} house",
                "House from Natal Jupiter": f"{ordinal(rel_jup_house)} house",
                "Active House Meaning": RELATIVE_HOUSE_THEMES[rel_self_house],
            }
        )

    return rows


def build_sign_readiness_table(
    natal_chart: dict,
    transit_chart: dict,
    progression_rows: list[dict],
    include_moon: bool = False,
) -> list[dict]:
    fast_list = (
        ["Moon"] + FAST_PLANETS_DEFAULT if include_moon else list(FAST_PLANETS_DEFAULT)
    )

    prog_by_sign: dict[int, list[str]] = {idx: [] for idx in range(12)}
    for prow in progression_rows:
        prog_by_sign[prow["_prog_sign_idx"]].append(prow["Planet"])

    rows = []
    for s_idx, sign_name in enumerate(SIGNS):
        major_hits = []
        for mp in MAJOR_PLANETS:
            mp_sign = transit_chart[mp]["sign_idx"]
            diff = (s_idx - mp_sign) % 12
            if diff == 0:
                major_hits.append(f"{mp} (in sign)")
            elif diff in (4, 8):
                rel = "5th" if diff == 4 else "9th"
                major_hits.append(f"{mp} ({rel} trine)")

        prog_hits = prog_by_sign[s_idx]

        fast_occupants = []
        for fp in fast_list:
            if transit_chart[fp]["sign_idx"] == s_idx:
                fast_occupants.append((transit_chart[fp]["degree"], fp))
        fast_occupants.sort(key=lambda item: item[0])
        fast_hits = [f"{fp} ({deg:.2f}°)" for deg, fp in fast_occupants]

        natal_occupants = []
        for np_name, np_data in natal_chart.items():
            if np_data["sign_idx"] == s_idx:
                natal_occupants.append((np_data["degree"], np_name))
        natal_occupants.sort(key=lambda item: item[0])
        degree_sequence = " → ".join(
            f"{np_name} ({deg:.2f}°: {PLANET_PLAIN_THEMES[np_name].split(',')[0]})"
            for deg, np_name in natal_occupants
        )

        score = (
            (1 if major_hits else 0)
            + (1 if prog_hits else 0)
            + (1 if fast_hits else 0)
            + (1 if natal_occupants else 0)
        )
        lead_deg = natal_occupants[0][0] if natal_occupants else 99.0

        rows.append(
            {
                "_score": score,
                "_major_count": len(major_hits),
                "_lead_deg": lead_deg,
                "Status": "HIGH (>2/4)" if score > 2 else "Watch",
                "Sign": sign_name,
                "Readiness": f"{score}/4",
                "Major Trines / Transit (1-5-9)": (
                    ", ".join(major_hits) if major_hits else "—"
                ),
                "Progressed Planets": ", ".join(prog_hits) if prog_hits else "—",
                "Fast Planets in Sign": ", ".join(fast_hits) if fast_hits else "—",
                "Natal Degree-Wise Event Order (0° → 30°)": (
                    degree_sequence if degree_sequence else "Empty sign"
                ),
            }
        )

    rows.sort(
        key=lambda r: (
            -r["_score"],
            -r["_major_count"],
            r["_lead_deg"],
            SIGNS.index(r["Sign"]),
        )
    )
    return [
        {k: v for k, v in r.items() if not k.startswith("_")}
        for r in rows
    ]


def compute_impacted_signs(
    natal_chart: dict,
    transit_chart: dict,
    target_planet: str,
    birth_date: date,
    event_date: date,
    close_orb_deg: float = 3.0,
    use_degree_adjusted: bool = False,
    nodal_cycle_years: float = 18.0,
) -> list[dict]:
    age_years = max(0.0, (event_date - birth_date).days / 365.2425)
    prog_sign_idx, prog_note, _ = compute_progressed_sign(
        natal_chart[target_planet],
        target_planet,
        age_years,
        use_degree_adjusted=use_degree_adjusted,
        nodal_cycle_years=nodal_cycle_years,
    )

    t_data = transit_chart[target_planet]
    t_sign_idx = t_data["sign_idx"]
    t_deg = t_data["degree"]
    t_trines = {(t_sign_idx + 4) % 12, (t_sign_idx + 8) % 12}

    j_sign = transit_chart["Jupiter"]["sign_idx"]
    s_sign = transit_chart["Saturn"]["sign_idx"]
    j_zone = {j_sign, (j_sign + 4) % 12, (j_sign + 8) % 12}
    s_zone = {s_sign, (s_sign + 4) % 12, (s_sign + 8) % 12}
    double_transit_signs = j_zone & s_zone

    natal_anchor_idx = natal_chart[target_planet]["sign_idx"]
    impacted = []
    for s_idx, sign_name in enumerate(SIGNS):
        triggers = []

        if s_idx == prog_sign_idx:
            triggers.append(prog_note)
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
            occupants.append((p_data["degree"], f"{p_name} ({p_data['degree']:.2f}°)"))
            deg_gap = abs(p_data["degree"] - t_deg)
            if deg_gap <= close_orb_deg:
                close_hits.append((p_data["degree"], f"{p_name} (Δ {deg_gap:.2f}°)"))

        occupants.sort(key=lambda item: item[0])
        close_hits.sort(key=lambda item: item[0])

        if close_hits:
            triggers.append(
                f"Close to transit {target_planet} {t_deg:.2f}° (≤ {close_orb_deg:.1f}°): "
                + ", ".join(label for _, label in close_hits)
            )

        if triggers:
            rel_house = ((s_idx - natal_anchor_idx) % 12) + 1
            double_flag = "Yes (Jupiter + Saturn)" if s_idx in double_transit_signs else "No"
            impacted.append(
                {
                    "Sign": sign_name,
                    f"House from Natal {target_planet}": f"{ordinal(rel_house)} house",
                    "Trigger Count": len(triggers),
                    "Double Transit": double_flag,
                    "Activation Reasons": " | ".join(triggers),
                    "Natal Planets (Ascending °)": (
                        " → ".join(label for _, label in occupants)
                        if occupants
                        else "Empty"
                    ),
                }
            )

    impacted.sort(
        key=lambda r: (
            -r["Trigger Count"],
            0 if r["Double Transit"].startswith("Yes") else 1,
            SIGNS.index(r["Sign"]),
        )
    )
    return impacted


def scan_fast_planet_triggers(
    natal_chart: dict,
    target_sign_name: str,
    start_date: date,
    tz_name: str,
    lookahead_days: int = 90,
    include_moon: bool = False,
    close_orb_deg: float = 3.0,
) -> dict:
    target_idx = SIGNS.index(target_sign_name)
    fast_list = (
        ["Moon"] + FAST_PLANETS_DEFAULT if include_moon else list(FAST_PLANETS_DEFAULT)
    )
    natal_occupants = sorted(
        (
            (p_data["degree"], p_name)
            for p_name, p_data in natal_chart.items()
            if p_data["sign_idx"] == target_idx
        ),
        key=lambda item: item[0],
    )

    hits_by_key: dict[tuple[str, str], list[date]] = {}
    daily_active: dict[date, dict[str, list[str]]] = {}
    sample_time = time(12, 0)

    for offset in range(lookahead_days + 1):
        d = start_date + timedelta(days=offset)
        day_tz_offset = get_historical_utc_offset(d, sample_time, tz_name)
        day_chart = compute_chart(d, sample_time, day_tz_offset)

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
                for n_deg, n_planet in natal_occupants:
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
    element, modality, style = SIGN_FLAVOR[sign_name]
    return f"**{element} · {modality}** energy favoring {style}"


def build_plain_english_summary(
    selected_label: str,
    focal_planet: str,
    focal_data: dict,
    prog_row: dict,
    cluster_result: dict,
    impacted_row: dict,
    fast_scan: dict,
    lookahead_days: int,
) -> str:
    rows = cluster_result["rows"]
    behind_names = [r["Planet"] for r in rows if r["Zone"].startswith("12th House")]
    center_rows = [
        r
        for r in rows
        if r["Zone"] == "Center Cluster" and r["Planet"] != focal_planet
    ]
    ahead_names = [r["Planet"] for r in rows if r["Zone"].startswith("2nd House")]

    karaka_topic = selected_label.split(" (")[0].lower()
    retro_note = " (retrograde)" if focal_data["retro"] else ""
    natal_sign = focal_data["sign"]

    lines = [
        f"**Focus ({karaka_topic}):** `{focal_planet}`{retro_note} sits in "
        f"**{natal_sign}** at **{focal_data['degree']:.2f}°**, pointing to "
        f"{PLANET_PLAIN_THEMES[focal_planet]}. That sign carries {describe_sign(natal_sign)}.",
        f"**Progressed position & active house:** `{focal_planet}` has progressed to "
        f"**{prog_row['Progressed Sign']}**, activating the "
        f"**{prog_row['Active House (from Own Natal)']}** from its own natal sign "
        f"(and the **{prog_row['House from Natal Jupiter']}** from natal Jupiter) — "
        f"{prog_row['Active House Meaning']}.",
    ]

    if center_rows:
        themes = "; ".join(
            f"**{r['Planet']}** ({'Sign Exchange · ' if r['Link Type'] == 'Sign Exchange (Parivartana)' else ''}"
            f"{PLANET_PLAIN_THEMES[r['Planet']]})"
            for r in center_rows
        )
        lines.append(
            f"**Core cluster (100% Conjunction/Exchange · 75% Trine · 50% Opposition, ascending degree):** "
            f"`{focal_planet}` works directly with {themes}."
        )
    else:
        lines.append(
            f"**Core cluster:** `{focal_planet}` has no conjunction, sign exchange, trine, or 1/7 "
            f"opposition partners under the current settings."
        )

    wing_notes = []
    if behind_names:
        wing_notes.append(
            f"background support or past buildup from **{' and '.join(behind_names)}** (12th house behind)"
        )
    if ahead_names:
        wing_notes.append(
            f"next-step developments linked to **{' and '.join(ahead_names)}** (2nd house ahead)"
        )
    if wing_notes:
        lines.append("**Surrounding 12th/2nd house influences:** " + ", plus ".join(wing_notes) + ".")

    sign_name = impacted_row["Sign"]
    dt_note = (
        " **Jupiter + Saturn double transit** also confirms this sign."
        if impacted_row["Double Transit"].startswith("Yes")
        else ""
    )
    lines.append(
        f"**Why {sign_name} is active now:** {impacted_row['Activation Reasons']}.{dt_note} "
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
    high_readiness_rows: list[dict],
) -> str:
    clean_body = re.sub(r"[*`]", "", summary_md)
    areas = PLANET_LIFE_AREAS.get(focal_planet, [])
    lines = [
        f"BNN Astrology Event Summary — {selected_label}",
        f"Target Planet: {focal_planet} | Impacted Sign: {selected_sign}",
        f"Combination: {formula}",
        "-" * 64,
        "High-Readiness Signs (>2/4 across the 4-Layer BNN Funnel):",
    ]
    if high_readiness_rows:
        for hr in high_readiness_rows:
            lines.append(
                f"  * {hr['Sign']} ({hr['Readiness']}) | "
                f"Major: {hr['Major Trines / Transit (1-5-9)']} | "
                f"Progressed: {hr['Progressed Planets']} | "
                f"Fast: {hr['Fast Planets in Sign']} | "
                f"Degree Order (0° -> 30°): {hr['Natal Degree-Wise Event Order (0° → 30°)']}"
            )
    else:
        lines.append("  * None above 2/4 on the selected transit date.")

    lines.extend(
        [
            "",
            f"Key Life Areas Affected ({focal_planet}):",
            *[f"  * {item}" for item in areas],
            "",
            clean_body,
        ]
    )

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
st.caption(
    "Sidereal Lahiri Ayanamsha | 12th ⇒ [ Conjunction & Exchange 100% + Trine 75% + Opposition 50% ] ⇒ 2nd"
)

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

    st.divider()
    st.header("Transit Date")
    event_date = st.date_input(
        "Transit / Event Date",
        value=date(2027, 1, 1),
        min_value=date(1900, 1, 1),
        max_value=date(2100, 12, 31),
    )
    event_time = st.time_input("Transit Time (24h)", value=time(12, 0))

    with st.expander("Rule & Scan Settings", expanded=False):
        enable_parivartana = st.checkbox(
            "Include Sign Exchange (Parivartana) at 100%",
            value=True,
        )
        enable_retro = st.checkbox(
            "Retrograde previous-sign shift (Mars–Saturn)",
            value=True,
        )
        shift_nodes = st.checkbox(
            "Also shift Rahu & Ketu back one sign",
            value=False,
            disabled=not enable_retro,
        )
        close_orb = st.slider("Close transit degree orb (°)", 0.5, 10.0, 3.0, 0.5)
        use_degree_adjusted = st.checkbox(
            "Use degree-adjusted macro progression (optional)",
            value=False,
            help=(
                "Unchecked (default): standard BNN whole-sign progression moving forward "
                "(Jupiter 1y/sign, Saturn 2.5y/sign, Nodes custom; retrograde Jupiter starts in 12th)."
            ),
        )
        nodal_cycle_years = st.number_input(
            "Rahu & Ketu full cycle (years)",
            min_value=12.0,
            max_value=24.0,
            value=18.0,
            step=0.05,
            format="%.2f",
            help="18.00 years = 1.50 years per sign (default). Adjust to 18.55 or 18.60 if preferred.",
        )
        lookahead_days = st.slider("Fast-planet scan window (days)", 15, 365, 90, 15)
        include_moon = st.checkbox(
            "Include Moon (pinpoints 2–3 day triggers)", value=False
        )

transit_tz_offset = get_historical_utc_offset(event_date, event_time, resolved_tz)
chart = compute_chart(b_date, b_time, tz_offset)
transit_chart = compute_chart(event_date, event_time, transit_tz_offset)
progression_rows = build_progression_overview(
    chart,
    b_date,
    event_date,
    use_degree_adjusted=use_degree_adjusted,
    nodal_cycle_years=nodal_cycle_years,
)
prog_by_planet = {row["Planet"]: row for row in progression_rows}
display_prog_rows = [
    {k: v for k, v in row.items() if not k.startswith("_")}
    for row in progression_rows
]
readiness_rows = build_sign_readiness_table(
    natal_chart=chart,
    transit_chart=transit_chart,
    progression_rows=progression_rows,
    include_moon=include_moon,
)
high_ready = [r for r in readiness_rows if r["Status"] == "HIGH (>2/4)"]
jup_prog = prog_by_planet["Jupiter"]
sat_prog = prog_by_planet["Saturn"]
top_ready = high_ready[0] if high_ready else readiness_rows[0]

top_ready_scan = scan_fast_planet_triggers(
    natal_chart=chart,
    target_sign_name=top_ready["Sign"],
    start_date=event_date,
    tz_name=resolved_tz,
    lookahead_days=lookahead_days,
    include_moon=include_moon,
    close_orb_deg=close_orb,
)
top_overlap = top_ready_scan["overlaps"][0] if top_ready_scan["overlaps"] else None

st.caption(
    f"Birth chart: **{b_date.isoformat()} {b_time.strftime('%H:%M:%S')}** "
    f"(`UTC{tz_offset:+.2f}`, `{lat:.4f}°, {lon:.4f}°`, `{resolved_tz}`) | "
    f"Transit: **{event_date.isoformat()}**"
)

# 1. Core Readout: Key Highlights at a Glance
with st.container(border=True):
    st.markdown("### Key Highlights at a Glance")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "Top Ready Sign",
        top_ready["Sign"],
        f"{top_ready['Readiness']} ({'HIGH' if high_ready else 'Top available'})",
    )
    m2.metric(
        "Signs Above 2/4",
        str(len(high_ready)),
        ", ".join(r["Sign"] for r in high_ready) if high_ready else "None",
    )
    m3.metric(
        "Jupiter Progressed",
        jup_prog["Progressed Sign"],
        jup_prog["Active House (from Own Natal)"],
    )
    m4.metric(
        "Saturn Progressed",
        sat_prog["Progressed Sign"],
        sat_prog["Active House (from Own Natal)"],
    )

    if high_ready:
        st.success(
            "**Priority Signs (>2/4 Readiness):** "
            + " · ".join(
                f"**{r['Sign']}** ({r['Readiness']} — {r['Natal Degree-Wise Event Order (0° → 30°)']})"
                for r in high_ready
            )
        )
    else:
        st.info(
            f"No sign exceeds **2/4** on **{event_date.isoformat()}**. "
            f"Highest-scoring sign is **{top_ready['Sign']} ({top_ready['Readiness']})**."
        )

    if top_overlap:
        st.warning(
            f"**Top 2+ Fast-Planet Overlap on {top_ready['Sign']}:** "
            f"**{top_overlap['Start Date']}** to **{top_overlap['End Date']}** "
            f"({top_overlap['Days']} day(s)) — **{top_overlap['Overlap Count']} planets** "
            f"({top_overlap['Overlapping Planets']})"
        )
    else:
        st.caption(
            f"No 2+ fast-planet overlap on **{top_ready['Sign']}** within the next "
            f"{lookahead_days} days."
        )

    st.markdown(
        f"- **Jupiter (Jiva / Direction):** {jup_prog['Active House Meaning']}\n"
        f"- **Saturn (Karma / Career):** {sat_prog['Active House Meaning']}"
    )

# 2. Core Readout: Karaka Selection & Plain-English Event Summary
st.subheader("Karaka Reading & Event Timing")
num_slots = st.slider("Number of Karaka dropdowns to compare", min_value=1, max_value=5, value=1)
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
    prog_row = prog_by_planet[focal_planet]
    retro_tag = " (R)" if focal_data["retro"] else ""
    st.markdown(
        f"**{selected_label}** — `{focal_planet}{retro_tag}` in **{focal_data['sign']}** at **{focal_data['degree']:.2f}°**"
    )

    result = analyze_karaka_links(
        chart,
        focal_planet,
        enable_retro_shift=enable_retro,
        shift_nodes=shift_nodes,
        enable_parivartana=enable_parivartana,
    )
    st.markdown(f"**Combination:** `{result['formula']}`")

    impacted_signs = compute_impacted_signs(
        natal_chart=chart,
        transit_chart=transit_chart,
        target_planet=focal_planet,
        birth_date=b_date,
        event_date=event_date,
        close_orb_deg=close_orb,
        use_degree_adjusted=use_degree_adjusted,
        nodal_cycle_years=nodal_cycle_years,
    )
    if impacted_signs:
        selected_sign = st.selectbox(
            f"Active sign to inspect ({focal_planet})",
            options=[row["Sign"] for row in impacted_signs],
            key=f"trigger_sign_{i}_{focal_planet}",
        )
        fast_scan = scan_fast_planet_triggers(
            natal_chart=chart,
            target_sign_name=selected_sign,
            start_date=event_date,
            tz_name=resolved_tz,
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
            prog_row=prog_row,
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
                high_readiness_rows=high_ready,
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

        with st.expander(f"Detailed breakdown for {focal_planet} & {selected_sign}", expanded=False):
            partner_planets = [
                r["Planet"] for r in result["rows"] if r["Planet"] != focal_planet
            ]
            st.markdown(
                f"**Active Progressed House for `{focal_planet}`:** "
                f"**{prog_row['Progressed Sign']}** — **{prog_row['Active House (from Own Natal)']}** "
                f"(and **{prog_row['House from Natal Jupiter']}** from natal Jupiter)"
            )
            st.caption(prog_row["Active House Meaning"])
            st.markdown(f"**Life Areas Affected by `{focal_planet}`**")
            for area in PLANET_LIFE_AREAS[focal_planet]:
                st.markdown(f"- {area}")
            if partner_planets:
                blended = ", ".join(
                    f"**{p}** ({PLANET_PLAIN_THEMES[p]})" for p in partner_planets
                )
                st.caption(f"Modified by linked planets: {blended}")

            st.markdown("**Cluster Linkage Table**")
            st.dataframe(result["rows"], use_container_width=True, hide_index=True)

            st.markdown(f"**Impacted Signs for `{focal_planet}`**")
            st.dataframe(impacted_signs, use_container_width=True, hide_index=True)

            if fast_scan["overlaps"]:
                st.markdown("**2+ Fast-Planet Overlap Windows**")
                st.dataframe(fast_scan["overlaps"], use_container_width=True, hide_index=True)

            if fast_scan["windows"]:
                st.markdown(
                    f"**Individual Fast-Planet Triggers for `{selected_sign}`** "
                    f"({event_date.isoformat()} → {(event_date + timedelta(days=lookahead_days)).isoformat()})"
                )
                st.dataframe(fast_scan["windows"], use_container_width=True, hide_index=True)
    else:
        st.info(f"No signs triggered for {focal_planet} on {event_date}.")

# 3. Secondary Reference Tables (collapsed by default)
st.divider()
st.caption("Reference Tables (click to expand)")

with st.expander("Sign Readiness & Event Ranking (all 12 signs, 4-Layer BNN Funnel)", expanded=False):
    st.dataframe(readiness_rows, use_container_width=True, hide_index=True)

with st.expander("Progressed Planets & Active Whole-Sign Houses", expanded=False):
    st.dataframe(display_prog_rows, use_container_width=True, hide_index=True)

with st.expander("Natal Planetary Positions (Lahiri Sidereal, Geocentric)", expanded=False):
    st.dataframe(format_position_rows(chart), use_container_width=True, hide_index=True)

with st.expander("Transit Planetary Positions (Lahiri Sidereal, Geocentric)", expanded=False):
    st.caption(
        f"Transit snapshot: **{event_date.isoformat()} {event_time.strftime('%H:%M:%S')}** "
        f"(`UTC{transit_tz_offset:+.2f}`, `{resolved_tz}`, Mean Node)"
    )
    st.dataframe(format_position_rows(transit_chart), use_container_width=True, hide_index=True)
