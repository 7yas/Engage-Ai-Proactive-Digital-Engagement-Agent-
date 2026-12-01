"""
Proactive Messaging API Routes - Phase 4
No authentication required.
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import desc
from datetime import datetime, timedelta

from app.database.db import get_db
from app.models.entities import ChannelDispatch, Engagement, Signal
from app.services.proactive_messaging import (
    ProactiveMessagingService,
    ProactiveTriggerEvaluator,
    run_proactive_messaging_batch
)

router = APIRouter(prefix="/api/proactive", tags=["proactive"])


class SendProactiveMessageRequest(BaseModel):
    customer_id: str
    message_title: str
    message_body: str
    trigger_type: str = "MANUAL"
    channel: str = "whatsapp"
    priority: str = "normal"


@router.post("/send-manual")
async def send_manual_proactive_message(
    request: SendProactiveMessageRequest,
    db: Session = Depends(get_db)
):
    """Send a manual proactive message to a customer."""
    result = await ProactiveMessagingService.send_proactive_message(
        db=db,
        customer_id=request.customer_id,
        message_title=request.message_title,
        message_body=request.message_body,
        trigger_type=request.trigger_type,
        channel=request.channel,
        priority=request.priority,
        force=True
    )
    return result


@router.post("/evaluate-triggers/{customer_id}")
async def evaluate_customer_triggers(
    customer_id: str,
    channel: str = Query("whatsapp"),
    db: Session = Depends(get_db)
):
    """Evaluate all triggers for a customer - shows what WOULD be sent (dry run)."""
    triggers = await ProactiveTriggerEvaluator.evaluate_customer_signals(
        customer_id, db
    )
    return {
        "customer_id": customer_id,
        "triggered_messages": triggers,
        "count": len(triggers)
    }


@router.post("/send-triggered/{customer_id}")
async def send_all_triggered_messages(
    customer_id: str,
    channel: str = Query("whatsapp"),
    db: Session = Depends(get_db)
):
    """Evaluate triggers and send all triggered messages to a customer."""
    result = await ProactiveTriggerEvaluator.send_all_triggered_messages(
        customer_id, db, channel=channel
    )
    return result


@router.post("/batch-run")
async def run_batch_proactive_messaging(
    channel: str = Query("whatsapp"),
    db: Session = Depends(get_db)
):
    """Run proactive messaging for ALL customers in the dataset."""
    result = await run_proactive_messaging_batch(db, channel=channel)
    return result


@router.get("/dispatch-history/{customer_id}")
def get_customer_dispatch_history(
    customer_id: str,
    limit: int = Query(50, ge=1, le=100),
    channel: str = Query(None),
    db: Session = Depends(get_db)
):
    """Get proactive message dispatch history for a customer."""
    q = db.query(ChannelDispatch).filter_by(customer_id=customer_id)
    if channel:
        q = q.filter_by(channel=channel)
    dispatches = q.order_by(desc(ChannelDispatch.created_at)).limit(limit).all()
    return {
        "customer_id": customer_id,
        "total": len(dispatches),
        "dispatches": [
            {
                "dispatch_id": d.dispatch_id,
                "channel": d.channel,
                "title": d.title,
                "message": d.message,
                "priority": d.priority,
                "status": d.status,
                "created_at": d.created_at,
                "interacted_at": d.interacted_at
            }
            for d in dispatches
        ]
    }


@router.get("/metrics")
def get_proactive_messaging_metrics(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db)
):
    """Get proactive messaging metrics and statistics."""
    cutoff = datetime.utcnow() - timedelta(days=days)
    all_dispatches = db.query(ChannelDispatch).filter(
        ChannelDispatch.created_at >= cutoff
    ).all()

    by_channel = {}
    for d in all_dispatches:
        if d.channel not in by_channel:
            by_channel[d.channel] = {"total": 0, "sent": 0, "opened": 0, "clicked": 0, "skipped": 0}
        by_channel[d.channel]["total"] += 1
        status = (d.status or "").lower()
        if status in ("sent", "delivered"):
            by_channel[d.channel]["sent"] += 1
        elif status == "opened":
            by_channel[d.channel]["opened"] += 1
        elif status == "clicked":
            by_channel[d.channel]["clicked"] += 1
        elif status == "skipped":
            by_channel[d.channel]["skipped"] += 1

    for stats in by_channel.values():
        total = stats["total"]
        if total > 0:
            stats["delivery_rate"] = f"{stats['sent'] / total * 100:.1f}%"
            stats["open_rate"] = f"{stats['opened'] / total * 100:.1f}%"
            stats["click_rate"] = f"{stats['clicked'] / total * 100:.1f}%"

    return {
        "period_days": days,
        "total_dispatches": len(all_dispatches),
        "by_channel": by_channel,
        "timestamp": datetime.utcnow().isoformat()
    }


@router.get("/customer-signals/{customer_id}")
def get_customer_signals(
    customer_id: str,
    db: Session = Depends(get_db)
):
    """Get latest signals for a customer."""
    signal = db.query(Signal).filter_by(
        customer_id=customer_id
    ).order_by(desc(Signal.snapshot_date)).first()

    if not signal:
        return {"customer_id": customer_id, "error": "No signals found"}

    return {
        "customer_id": customer_id,
        "signal_id": signal.signal_id,
        "snapshot_date": signal.snapshot_date,
        "spending_change_pct": signal.spending_change_pct,
        "savings_change_pct": signal.savings_contribution_change_pct,
        "app_login_change_pct": signal.app_login_change_pct,
        "unusual_withdrawal": signal.unusual_withdrawal_flag,
        "inferred_life_event": signal.inferred_life_event,
        "confidence": signal.inference_confidence
    }


@router.get("/engagement-history/{customer_id}")
def get_customer_engagement_history(
    customer_id: str,
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """Get engagement history for a customer."""
    engagements = db.query(Engagement).filter_by(
        customer_id=customer_id
    ).order_by(desc(Engagement.created_at)).limit(limit).all()

    return {
        "customer_id": customer_id,
        "total": len(engagements),
        "engagements": [
            {
                "engagement_id": e.engagement_id,
                "trigger": e.trigger_type,
                "channel": e.selected_channel,
                "action": e.recommended_next_best_action,
                "status": e.delivery_status,
                "opened": e.opened,
                "clicked": e.clicked,
                "converted": e.converted,
                "created_at": e.created_at,
                "escalated": e.human_escalation_required
            }
            for e in engagements
        ]
    }
