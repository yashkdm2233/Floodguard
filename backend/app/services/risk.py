from app.schemas.locality import RiskCategory

RISK_COLORS: dict[RiskCategory, str] = {
    "Low": "#22c55e",
    "Moderate": "#eab308",
    "High": "#f97316",
    "Critical": "#ef4444",
}

RISK_ORDER: dict[RiskCategory, int] = {
    "Critical": 4,
    "High": 3,
    "Moderate": 2,
    "Low": 1,
}


def classify_risk(score: float) -> RiskCategory:
    """Map a 0-100 risk score into one of the four plan-defined categories."""
    clamped = max(0.0, min(100.0, score))
    if clamped >= 75.0:
        return "Critical"
    if clamped >= 50.0:
        return "High"
    if clamped >= 25.0:
        return "Moderate"
    return "Low"


def get_risk_color(category: RiskCategory | None) -> str:
    if category is None:
        return "#64748b"
    return RISK_COLORS.get(category, "#64748b")


def get_response_guidance(
    category: RiskCategory,
    locality_name: str,
) -> tuple[str, list[str]]:
    """Return suggested response priority and operational actions (prototype demo)."""
    if category == "Critical":
        return (
            "Priority 1 — Immediate Response",
            [
                f"Dispatch dewatering pumps and field crew to {locality_name}.",
                "Restrict traffic through known low-lying underpasses and junctions.",
                "Issue high-visibility advisory and monitor incoming citizen reports closely.",
                "Prepare alternative route guidance for emergency vehicles.",
            ],
        )
    if category == "High":
        return (
            "Priority 2 — Rapid Preparedness",
            [
                f"Pre-position portable water pumps near drains in {locality_name}.",
                "Clear storm-water drain inlets and monitor rising water depth.",
                "Review and verify incoming citizen reports for rapid confirmation.",
                "Alert traffic personnel about potential slow-moving corridors.",
            ],
        )
    if category == "Moderate":
        return (
            "Priority 3 — Watch & Monitor",
            [
                f"Keep {locality_name} under routine rainfall and drainage monitoring.",
                "Inspect known chokepoints if rainfall intensity trends upward.",
                "Keep citizens informed with precautionary travel advisories.",
            ],
        )
    return (
        "Priority 4 — Routine Monitoring",
        [
            f"No immediate intervention required for {locality_name}.",
            "Continue standard weather and sensor tracking.",
        ],
    )


def estimate_risk_score_fallback(
    *,
    rainfall_mm: float,
    elevation_m: float,
    drainage_capacity: float,
    historical_flood_count: int = 0,
    verified_incidents_count: int = 0,
    soil_permeability: float = 0.35,
) -> float:
    """
    Transparent prototype heuristic estimator (NOT a trained ML model).

    Used only when the external ML prediction API is disabled or unreachable.
    Produces a bounded 0-100 demo risk score so the dashboard, map, and
    What-If simulation work end-to-end.
    """
    # Normalize each indicator to [0, 1]
    rainfall_factor = min(max(rainfall_mm, 0.0) / 100.0, 1.0)
    # Lower elevation increases waterlogging susceptibility (0m -> 1.0, >=25m -> 0.0)
    elevation_factor = 1.0 - min(max(elevation_m, 0.0) / 25.0, 1.0)
    # Lower drainage capacity increases risk (0 -> 1.0, 100 -> 0.0)
    drainage_risk = 1.0 - min(max(drainage_capacity, 0.0) / 100.0, 1.0)
    # Historical + verified incidents (adaptive locality learning input)
    total_incidents = max(historical_flood_count, 0) + max(verified_incidents_count, 0) * 1.5
    history_factor = min(total_incidents / 15.0, 1.0)
    # Lower soil permeability increases surface runoff
    runoff_factor = 1.0 - min(max(soil_permeability, 0.0), 1.0)

    weighted = (
        0.38 * rainfall_factor
        + 0.25 * drainage_risk
        + 0.16 * elevation_factor
        + 0.14 * history_factor
        + 0.07 * runoff_factor
    )
    score = round(min(max(weighted * 100.0, 0.0), 100.0), 2)
    return score
