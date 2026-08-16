"""Analytics endpoints (Module 16). Admin-only — aggregate/operational data, per
BACKEND_ARCHITECTURE.md §5's permission matrix note on Analytics/Reports."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1.deps import get_analytics_service, require_admin
from app.schemas.analytics import AnalyticsSummary
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["analytics"], dependencies=[Depends(require_admin)])


@router.get("/summary", response_model=AnalyticsSummary)
def get_summary(days: int = 30, service: AnalyticsService = Depends(get_analytics_service)) -> AnalyticsSummary:
    return service.get_summary(days=days)
