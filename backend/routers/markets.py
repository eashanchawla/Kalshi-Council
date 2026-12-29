"""Stub: Wave 1, feature 1."""

from fastapi import APIRouter, HTTPException

from backend.schemas import MarketEvent

router = APIRouter(prefix="/api/markets", tags=["markets"])


@router.get("/categories")
def categories() -> list[str]:
    raise HTTPException(501, "Not built yet")


@router.get("/random")
def random_market(category: str | None = None) -> MarketEvent:
    raise HTTPException(501, "Not built yet")
