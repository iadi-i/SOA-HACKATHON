from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import agents, database as db, real_data, risk, simulator, weather
from ..config import REAL_DATA

router = APIRouter(prefix="/api/transformers", tags=["transformers"])


class FaultIn(BaseModel):
    fault: Literal["overload", "moisture", "partial_discharge", "arcing"]


class ReadingIn(BaseModel):
    """For real IoT gateways / ML teams: push one reading (all fields optional)."""
    oil_temp: float | None = Field(None, ge=-40, le=200)
    load_current: float | None = Field(None, ge=0, le=5000)
    h2: float | None = Field(None, ge=0, le=20000)
    ch4: float | None = Field(None, ge=0, le=20000)
    c2h4: float | None = Field(None, ge=0, le=20000)
    c2h2: float | None = Field(None, ge=0, le=20000)
    moisture_ppm: float | None = Field(None, ge=0, le=200)
    pd_level: float | None = Field(None, ge=0, le=100000)


def _get(tx_id: str) -> dict:
    tx = db.query_one("SELECT * FROM transformers WHERE id = ?", (tx_id.upper(),))
    if not tx:
        raise HTTPException(404, f"Transformer {tx_id} not found")
    return tx


def _decorate(tx: dict, open_tickets: dict) -> dict:
    ev = risk.evaluate(tx)
    return {**tx, "rated_current": round(risk.rated_current(tx["capacity_kva"]), 1),
            "failure_prob_30d": ev["failure_prob_30d"], "reasons": ev["reasons"], "explanation": ev["explanation"],
            "open_ticket_id": open_tickets.get(tx["id"]),
            "weather": weather.for_transformer(tx["id"]),
            "data_source": real_data.source(tx["id"]) if REAL_DATA and tx["id"] not in simulator._manual_ids else []}


@router.get("")
def list_transformers():
    open_tickets = db.open_ticket_ids_by_transformer()
    return [_decorate(t, open_tickets) for t in db.query_all("SELECT * FROM transformers ORDER BY risk_score DESC, id")]


@router.get("/{tx_id}")
def get_transformer(tx_id: str):
    return _decorate(_get(tx_id), db.open_ticket_ids_by_transformer())


@router.get("/{tx_id}/history")
def get_history(tx_id: str):
    tx = _get(tx_id)
    return list(simulator.HISTORY.get(tx["id"], []))


@router.post("/{tx_id}/inject-fault")
def inject_fault(tx_id: str, body: FaultIn):
    tx = _get(tx_id)
    simulator.inject_fault(tx["id"], body.fault)
    agents.log_step("Simulator", f"Fault '{body.fault}' injected on {tx['id']} ({tx['village']}).",
                    transformer_id=tx["id"])
    return {"ok": True, "transformer_id": tx["id"], "fault": body.fault}


@router.post("/{tx_id}/reset")
def reset(tx_id: str):
    tx = _get(tx_id)
    simulator.reset(tx["id"])
    agents.log_step("Simulator", f"{tx['id']} reset to normal readings.", transformer_id=tx["id"])
    return {"ok": True}


@router.post("/{tx_id}/readings")
def push_reading(tx_id: str, body: ReadingIn):
    """Real-sensor ingestion endpoint. Hands the transformer over from the simulator to live data."""
    tx = _get(tx_id)
    reading = {k: v for k, v in body.model_dump().items() if v is not None}
    if not reading:
        raise HTTPException(422, "Send at least one reading")
    simulator.stop_simulation_for(tx["id"])
    return simulator.ingest_reading(tx["id"], reading)
