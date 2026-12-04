"""Live severe-weather alerts (see app/weather.py)."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from .. import agents, weather

router = APIRouter(prefix="/api/weather", tags=["weather"])


class TestIn(BaseModel):
    on: bool = True
    hours: float = Field(1.0, gt=0, le=6)


@router.get("")
def get_weather():
    """Current alerts, worst first, with the linemen who were warned."""
    s = weather.state
    real = [c.get("real", c) if c.get("is_test") else c for c in s["conditions"].values()]
    outlook = {"max_gust": max((c["max_gust"] for c in real), default=None),
               "rain_24h": max((c["rain_24h"] for c in real), default=None),
               "thunder": any(c["thunder"] for c in real)} if real else None
    return {k: s[k] for k in ("enabled", "source", "source_url", "checked_at", "error", "alerts", "district")} | {
        "test": bool(s["test"]), "transformers_checked": len(s["conditions"]), "outlook": outlook}


@router.post("/check")
def check_now():
    """Fetch the live forecast now instead of waiting for the next 15-minute check."""
    weather.check(force=False)   # at most one fetch a minute, so clicks don't burn the free quota
    return get_weather()


@router.post("/test")
def test_alert(body: TestIn):
    """Demo: put a TEST cyclone on the forecast (or clear it). Linemen get a message marked TEST."""
    if body.on:
        weather.start_test(body.hours)
        agents.log_step("Weather Agent", "TEST cyclone alert started for the demo.")
    else:
        weather.stop_test()
        agents.log_step("Weather Agent", "TEST cyclone alert cleared.")
    return get_weather()
