"""M10.6 — Deterministic NLU normalization and entity/slot extraction."""

from __future__ import annotations

import re

from urbanpulse.assistant.retrieval import normalize_query
from urbanpulse.assistant.routing_schemas import ContextState, ExtractedSlots, ParsedQuery

_SUPPORTED_CITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("kolkata", re.compile(r"\b(?:kolkata|calcutta|kmc|park street)\b")),
    ("nyc", re.compile(r"\b(?:nyc|new york|mta|brooklyn|manhattan|queens|bronx|staten island)\b")),
    ("la", re.compile(r"\b(?:los angeles|metr[-_\s]?la|pems[-_\s]?bay)\b|\bla\b")),
)

_UNSUPPORTED_CITIES: tuple[str, ...] = (
    "mumbai",
    "delhi",
    "bengaluru",
    "bangalore",
    "chennai",
    "hyderabad",
    "pune",
    "ahmedabad",
    "jaipur",
    "london",
    "paris",
    "tokyo",
    "chicago",
    "boston",
    "san francisco",
    "seattle",
    "miami",
    "berlin",
    "singapore",
)

_DOMAIN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("scenarios", re.compile(r"\b(?:what[-_\s]?if|scenario|scenarios|simulate|simulation|perturbation|counterfactual)\b")),
    ("flood", re.compile(r"\b(?:flood|flooding|waterlogging|inundation|drainage|susceptibility|elevation|slope)\b")),
    ("road_exposure", re.compile(r"\b(?:accident|accidents|crash|crashes|collision|hotspot|hotspots|road exposure|road risk|road network|case_b|case_a)\b")),
    ("air_quality", re.compile(r"\b(?:air quality|aqi|pm2\.?5|pm10|no2|so2|co\b|o3|ozone|pollutant|pollutants|cams|openaq)\b")),
    ("transit", re.compile(r"\b(?:transit|metro|subway|bus|ridership|gtfs|stops|station complex|mta)\b")),
    ("traffic", re.compile(r"\b(?:traffic|congestion|highway|speed|metr[-_\s]?la|pems[-_\s]?bay|loop detector)\b")),
    ("weather", re.compile(r"\b(?:weather|era5|temperature|humidity|rain|rainfall|precipitation|wind|dewpoint|pressure)\b")),
    ("metadata", re.compile(r"\b(?:dataset|datasets|warehouse|coverage|freshness|row count|tables|views|available data|inventory)\b")),
    ("docs", re.compile(r"\b(?:methodology|architecture|specification|spec|audit|checkpoint|report|doc|docs|documentation|dst|text-to-sql|chunking|corpus_sha256|api reference|endpoints|refusal code|epistemic)\b")),
    ("project", re.compile(r"\b(?:urbanpulse|project|roadmap|modules|tech stack|overview of the platform)\b")),
)

_POLLUTANT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("pm25", re.compile(r"\bpm\s*2\.?_?5\b")),
    ("pm10", re.compile(r"\bpm\s*10\b")),
    ("no2", re.compile(r"\b(?:no2|nitrogen dioxide)\b")),
    ("so2", re.compile(r"\b(?:so2|sulphur dioxide|sulfur dioxide)\b")),
    ("co", re.compile(r"\b(?:carbon monoxide)\b|\bco\b")),
    ("o3", re.compile(r"\b(?:o3|ozone)\b")),
)

_WARD_RE = re.compile(r"\bward\s*(?:#|no\.?|id)?\s*(\d{1,3})\b")
_STATION_RE = re.compile(r"\bstation(?:\s+complex)?\s*(?:#|id)?\s*([0-9]{1,5})\b")
_SENSOR_RE = re.compile(r"\bsensor\s*(?:#|id)?\s*([0-9]{4,8})\b")
_HORIZON_H_RE = re.compile(r"\b(\d{1,2})\s*(?:-|\s)?(?:h|hr|hrs|hour|hours)\b")
_HORIZON_M_RE = re.compile(r"\b(15|30|60)\s*(?:-|\s)?(?:m|min|mins|minute|minutes)\b")
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_XAI_RE = re.compile(r"\b(?:explain|explainability|xai|shap|driver|drivers|attribution|feature importance)\b")

_WEATHER_VAR_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("temperature_2m", re.compile(r"\b(?:temperature|temp|heat)\b")),
    ("relative_humidity_2m", re.compile(r"\bhumidity\b")),
    ("precipitation", re.compile(r"\b(?:precipitation|rainfall|rain)\b")),
    ("wind_speed_10m", re.compile(r"\bwind(?:\s+speed)?\b")),
    ("surface_pressure", re.compile(r"\bpressure\b")),
    ("dewpoint_2m", re.compile(r"\bdewpoint\b")),
)

_SCENARIO_DELTA_RE = re.compile(
    r"([+-]\s*\d+(?:\.\d+)?)\s*(?:°\s*c|deg(?:rees?)?\s*c|\bc\b|mm|%|km/h)?"
)


def parse_query(query: str, context_state: ContextState | None = None) -> ParsedQuery:
    """Deterministically normalize query text and extract typed domain/entity slots."""
    ctx = context_state or ContextState()
    norm = normalize_query(query)

    # 1. Detect supported and unsupported cities
    cities: list[str] = []
    for city_id, pat in _SUPPORTED_CITY_PATTERNS:
        if pat.search(norm):
            cities.append(city_id)

    unsupported_cities = [
        name for name in _UNSUPPORTED_CITIES if re.search(rf"\b{re.escape(name)}\b", norm)
    ]

    # 2. Detect domains in priority order
    domains: list[str] = []
    for dom, pat in _DOMAIN_PATTERNS:
        if pat.search(norm):
            domains.append(dom)

    # 3. Extract explicit entity & parameter slots
    ward_match = _WARD_RE.search(norm)
    ward_id = ward_match.group(1) if ward_match else None

    station_match = _STATION_RE.search(norm)
    station_id = station_match.group(1) if station_match else None

    sensor_match = _SENSOR_RE.search(norm)
    sensor_id = sensor_match.group(1) if sensor_match else None

    pollutant: str | None = None
    for p_key, pat in _POLLUTANT_PATTERNS:
        if pat.search(norm):
            pollutant = p_key
            break

    horizon_hours: int | None = None
    h_match = _HORIZON_H_RE.search(norm)
    if h_match:
        h_val = int(h_match.group(1))
        if h_val in {1, 3, 6, 12, 24}:
            horizon_hours = h_val

    horizon_minutes: int | None = None
    m_match = _HORIZON_M_RE.search(norm)
    if m_match:
        horizon_minutes = int(m_match.group(1))

    dates = _ISO_DATE_RE.findall(norm)
    start_date = dates[0] if len(dates) >= 1 else None
    end_date = dates[1] if len(dates) >= 2 else None
    if start_date and end_date and start_date > end_date:
        start_date, end_date = end_date, start_date

    weather_var: str | None = None
    for var_name, pat in _WEATHER_VAR_PATTERNS:
        if pat.search(norm):
            weather_var = var_name
            break

    scenario_variable: str | None = None
    scenario_op: str | None = None
    scenario_value: float | None = None
    if "scenarios" in domains:
        delta_match = _SCENARIO_DELTA_RE.search(norm)
        if delta_match:
            scenario_value = float(delta_match.group(1).replace(" ", ""))
            scenario_op = "delta"
            scenario_variable = weather_var or "temperature_2m"

    include_xai = bool(_XAI_RE.search(norm))

    # 4. City-switch detection & safe context carry-over (never crosses cities silently)
    city_switched = False
    if cities and ctx.active_city and ctx.active_city not in cities:
        city_switched = True
        effective_ctx = ContextState(active_city=cities[0])
    else:
        effective_ctx = ctx.model_copy()

    # Carry forward compatible slots ONLY when not explicitly provided
    if not cities and not unsupported_cities and effective_ctx.active_city:
        # Infer only for follow-up style queries, leaving ambiguous naked commands alone
        if domains or ward_id or station_id or sensor_id or pollutant or horizon_hours or horizon_minutes:
            cities = [effective_ctx.active_city]

    if ward_id is None and not city_switched and effective_ctx.active_ward_id and (
        "flood" in domains or "road_exposure" in domains or "factor" in norm or "that score" in norm
    ):
        ward_id = effective_ctx.active_ward_id

    if station_id is None and not city_switched and cities == ["nyc"]:
        station_id = effective_ctx.active_station_complex_id

    if sensor_id is None and not city_switched and cities == ["la"]:
        sensor_id = effective_ctx.active_sensor_id

    if pollutant is None and "air_quality" in domains and not city_switched:
        pollutant = effective_ctx.active_pollutant

    slots = ExtractedSlots(
        cities=cities,
        unsupported_cities=unsupported_cities,
        domains=domains,
        ward_id=ward_id,
        station_complex_id=station_id,
        sensor_id=sensor_id,
        pollutant=pollutant,
        horizon_hours=horizon_hours,
        horizon_minutes=horizon_minutes,
        weather_variable=weather_var,
        scenario_variable=scenario_variable,
        scenario_op=scenario_op,
        scenario_value=scenario_value,
        start_date=start_date,
        end_date=end_date,
        include_xai=include_xai,
        city_switched=city_switched,
    )
    return ParsedQuery(
        raw_query=query,
        normalized_query=norm,
        slots=slots,
        applied_context=effective_ctx,
    )
