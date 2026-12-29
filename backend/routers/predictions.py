"""Stub: Wave 2."""

from fastapi import APIRouter, HTTPException, Query

from backend.schemas import PredictionPage, PredictionRecord, RunAccepted, RunRequest

router = APIRouter(prefix="/api/predictions", tags=["predictions"])


@router.get("")
def list_predictions(limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)) -> PredictionPage:
    raise HTTPException(501, "Not built yet")


@router.get("/{prediction_id}")
def get_prediction(prediction_id: int) -> PredictionRecord:
    raise HTTPException(501, "Not built yet")


@router.post("/run", status_code=202)
def run_prediction(request: RunRequest) -> RunAccepted:
    raise HTTPException(501, "Not built yet")
