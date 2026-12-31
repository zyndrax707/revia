"""Routes API pour le tableau de bord de progression et statistiques."""

from __future__ import annotations

from fastapi import APIRouter

from backend.services.stats_service import get_dashboard_stats

router = APIRouter(prefix="/api/stats", tags=["stats"])


@router.get("")
def read_stats():
    return get_dashboard_stats()
