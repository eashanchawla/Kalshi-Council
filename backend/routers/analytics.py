"""Stub: Wave 1, feature 6."""

from fastapi import APIRouter, HTTPException

from backend.schemas import AnalyticsSummary, CalibrationBucket, ModelAccuracy, TimelinePoint

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary")
def summary() -> AnalyticsSummary:
    raise HTTPException(501, "Not built yet")


@router.get("/model-accuracy")
def model_accuracy() -> list[ModelAccuracy]:
    raise HTTPException(501, "Not built yet")


@router.get("/calibration")
def calibration() -> list[CalibrationBucket]:
    raise HTTPException(501, "Not built yet")


@router.get("/timeline")
def timeline() -> list[TimelinePoint]:
    raise HTTPException(501, "Not built yet")
