import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.dependencies import get_current_user
from app.models import User
from app.services import analytics_service as svc
from app.utils.timezones import resolve_range, resolve_tz

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


class Range:
    """Common date-range parameters. All optional, so existing calls (start/end only) are unchanged.
    `preset` wins over start/end; `tz` is an IANA name (default Asia/Kolkata)."""

    def __init__(self, start: date | None = None, end: date | None = None,
                 preset: str | None = Query(None, description="today, last_7_days, last_30_days, last_90_days, this_month, previous_month"),
                 tz: str | None = Query(None, description="IANA time zone, e.g. Asia/Kolkata")):
        self.tz = resolve_tz(tz)
        self.start, self.end = resolve_range(preset, start, end, self.tz)

    @property
    def args(self):
        return self.start, self.end, self.tz


@router.get("/summary")
def summary(r: Range = Depends(), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.summary(db, user.id, *r.args)


@router.get("/risk-distribution")
def risk_distribution(r: Range = Depends(), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    s = svc.summary(db, user.id, *r.args)
    return {"risk": s["risk"], "classes": {"default": s["predicted_default"], "no_default": s["predicted_non_default"]},
            "probability_histogram": svc.probability_histogram(db, user.id, *r.args)}


@router.get("/trends")
def trends(r: Range = Depends(), granularity: str = Query("day", pattern="^(day|week|month)$"),
           user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.trends(db, user.id, *r.args, granularity=granularity)


@router.get("/financial-behaviour")
def financial_behaviour(r: Range = Depends(), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return svc.financial_behaviour(db, user.id, *r.args)


@router.get("/period-comparison")
def period_comparison(r: Range = Depends(), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """New: totals and default/no-default rates for the range and the previous equivalent range."""
    return svc.period_comparison(db, user.id, *r.args)


@router.get("/input-statistics")
def input_statistics(r: Range = Depends(), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """New: mean/median/min/max of stored customer inputs for the range."""
    return {"source": "application_predictions", "fields": svc.input_statistics(db, user.id, *r.args)}


@router.get("/historical")
def historical(user: User = Depends(get_current_user)):
    s = get_settings()
    path = s.resolve(s.DATASET_SUMMARY_PATH)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Dataset summary not built. Run scripts/build_artifacts.py.")
    data = json.loads(path.read_text())
    metrics_path = s.resolve(s.METRICS_PATH)
    if metrics_path.exists():  # historical evaluation metrics, labelled with their own source
        m = json.loads(metrics_path.read_text())
        data["evaluation_metrics"] = {"source": m["source"], "metrics": m["metrics"], "threshold": m["threshold"]}
    data["data_source"] = "historical_dataset"
    return data
