from dataclasses import dataclass


@dataclass
class RiskResult:
    score: int
    level: str
    factors: list[dict]
    precautions: list[str]

    def as_dict(self) -> dict:
        return {
            "score": self.score,
            "level": self.level,
            "factors": self.factors,
            "precautions": self.precautions,
            "method": "Explainable weighted rule assessment — not a trained ML prediction",
        }


WEATHER_POINTS = {
    "clear": 0,
    "cloudy": 4,
    "rain": 9,
    "heavy_rain": 15,
    "thunderstorm": 15,
}


def calculate_risk(
    rainfall_mm: float,
    weather_condition: str,
    terrain_risk: float,
    drainage_saturation: float,
    historical_incidents: int,
) -> RiskResult:
    rainfall = min(max(rainfall_mm, 0) / 150 * 35, 35)
    weather = WEATHER_POINTS.get(weather_condition, 4)
    terrain = min(max(terrain_risk, 0), 1) * 20
    drainage = min(max(drainage_saturation, 0), 1) * 15
    history = min(max(historical_incidents, 0) / 10 * 15, 15)
    contributions = {
        "rainfall": round(rainfall),
        "weather": round(weather),
        "terrain": round(terrain),
        "drainage": round(drainage),
        "history": round(history),
    }
    score = max(0, min(sum(contributions.values()), 100))

    if score >= 80:
        level = "Critical"
        precautions = ["Move to a verified safe location if authorities advise evacuation.", "Avoid floodwater, slopes and damaged electrical infrastructure.", "Keep essential medicines, identity documents and drinking water ready."]
    elif score >= 60:
        level = "High"
        precautions = ["Monitor verified local authority updates frequently.", "Prepare a go-bag and identify the nearest verified shelter.", "Avoid low-lying roads, riverbanks and unstable slopes."]
    elif score >= 35:
        level = "Moderate"
        precautions = ["Keep phones charged and emergency supplies accessible.", "Review household evacuation routes.", "Use caution near drains, streams and steep terrain."]
    else:
        level = "Low"
        precautions = ["Remain weather-aware.", "Keep basic emergency supplies ready.", "Report unusual flooding or slope movement promptly."]

    factors = [
        {"name": "Rainfall intensity", "contribution": contributions["rainfall"], "maximum": 35, "input": f"{rainfall_mm:.1f} mm/24h"},
        {"name": "Weather condition", "contribution": contributions["weather"], "maximum": 15, "input": weather_condition.replace("_", " ").title()},
        {"name": "Terrain exposure", "contribution": contributions["terrain"], "maximum": 20, "input": f"{terrain_risk * 100:.0f}%"},
        {"name": "Drainage saturation", "contribution": contributions["drainage"], "maximum": 15, "input": f"{drainage_saturation * 100:.0f}%"},
        {"name": "Historical incident frequency", "contribution": contributions["history"], "maximum": 15, "input": str(historical_incidents)},
    ]
    return RiskResult(score=score, level=level, factors=factors, precautions=precautions)