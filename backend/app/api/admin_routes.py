"""Admin dashboard routes for Phase 5 - No authentication required."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func, desc
from datetime import datetime, timedelta
from app.database.db import get_db
from app.models.entities import (
    Customer, Signal, Engagement, AIDecision, Escalation,
    ChannelDispatch, ChatMessageLog, Notification, GuardrailEvent,
    WhatsAppLog, EmailLog, SMSLog, AuditLog
)
from app.rules.engine import derive_signals

router = APIRouter(prefix="/api/admin", tags=["admin"])


# ==================== CUSTOMER MANAGEMENT ====================

@router.get("/customers")
def admin_customers(
    search: str = Query("", min_length=0),
    segment: str = Query("", min_length=0),
    risk_level: str = Query("", min_length=0),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    """Get all customers with filtering for admin dashboard."""
    q = db.query(Customer)

    if search:
        term = f"%{search}%"
        q = q.filter(
            (Customer.customer_id.ilike(term)) |
            (Customer.city.ilike(term)) |
            (Customer.occupation.ilike(term))
        )

    if segment:
        q = q.filter(Customer.customer_segment == segment)

    total = q.count()
    customers = q.offset(offset).limit(limit).all()

    result = []
    for c in customers:
        latest_signal = db.query(Signal).filter_by(
            customer_id=c.customer_id
        ).order_by(desc(Signal.snapshot_date)).first()

        derived = derive_signals({
            k: getattr(latest_signal, k)
            for k in ["spending_change_pct", "savings_contribution_change_pct",
                      "app_login_change_pct", "unusual_withdrawal_flag"]
        }) if latest_signal else []

        is_high_risk = any(s["severity"] == "High" for s in derived)
        is_medium_risk = any(s["severity"] == "Medium" for s in derived)
        risk = "High" if is_high_risk else "Medium" if is_medium_risk else "Low"

        if risk_level and risk != risk_level:
            continue

        result.append({
            "customer_id": c.customer_id,
            "age": c.age,
            "segment": c.customer_segment,
            "city": c.city,
            "phone_number": c.phone_number,
            "risk_level": risk,
            "account_balance": c.approx_account_balance_inr,
        })

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "count": len(result),
        "customers": result
    }


@router.get("/customers/{customer_id}/details")
def admin_customer_details(
    customer_id: str,
    db: Session = Depends(get_db)
):
    """Get detailed customer profile."""
    customer = db.query(Customer).filter_by(customer_id=customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    signals = db.query(Signal).filter_by(customer_id=customer_id).order_by(
        desc(Signal.snapshot_date)
    ).limit(10).all()

    decisions = db.query(AIDecision).filter_by(customer_id=customer_id).order_by(
        desc(AIDecision.created_at)
    ).limit(10).all()

    return {
        "customer_id": customer_id,
        "profile": {
            "age": customer.age,
            "segment": customer.customer_segment,
            "city": customer.city,
            "occupation": customer.occupation,
            "income": customer.monthly_income_inr,
            "account_balance": customer.approx_account_balance_inr,
            "phone_number": customer.phone_number,
            "email": customer.email,
        },
        "signals_count": len(signals),
        "decisions_count": len(decisions)
    }


# ==================== PIPELINE MONITOR ====================

@router.get("/pipeline/status")
def pipeline_status(
    customer_id: str = Query(None),
    hours: int = Query(24, ge=1, le=168),
    db: Session = Depends(get_db)
):
    """Real-time engagement pipeline status."""
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    q = db.query(ChannelDispatch).filter(ChannelDispatch.created_at >= cutoff)

    if customer_id:
        q = q.filter_by(customer_id=customer_id)

    dispatches = q.all()
    by_channel = {}
    by_status = {}

    for d in dispatches:
        by_channel[d.channel] = by_channel.get(d.channel, 0) + 1
        by_status[d.status] = by_status.get(d.status, 0) + 1

    return {
        "time_range_hours": hours,
        "total_dispatches": len(dispatches),
        "by_channel": by_channel,
        "by_status": by_status,
        "recent_dispatches": [
            {
                "dispatch_id": d.dispatch_id,
                "customer_id": d.customer_id,
                "channel": d.channel,
                "status": d.status,
                "priority": d.priority,
                "created_at": d.created_at
            }
            for d in dispatches[-20:]
        ]
    }


# ==================== GUARDRAILS ====================

@router.get("/guardrails/events")
def guardrail_events(
    severity: str = Query(None),
    hours: int = Query(24, ge=1, le=168),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db)
):
    """View blocked/flagged interactions."""
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    q = db.query(GuardrailEvent).filter(GuardrailEvent.timestamp >= cutoff)

    if severity:
        q = q.filter_by(severity=severity)

    events = q.order_by(desc(GuardrailEvent.timestamp)).limit(limit).all()
    by_rule = {}
    by_severity = {}

    for e in events:
        by_rule[e.rule_name] = by_rule.get(e.rule_name, 0) + 1
        by_severity[e.severity] = by_severity.get(e.severity, 0) + 1

    return {
        "time_range_hours": hours,
        "total_events": len(events),
        "by_rule": by_rule,
        "by_severity": by_severity,
        "events": [
            {
                "id": e.id,
                "timestamp": e.timestamp,
                "customer_id": e.customer_id,
                "rule_name": e.rule_name,
                "severity": e.severity,
                "action_taken": e.action_taken,
                "details": e.details
            }
            for e in events
        ]
    }


# ==================== CHANNEL ANALYTICS ====================

@router.get("/analytics/channels")
def channel_analytics(
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db)
):
    """Channel effectiveness analytics."""
    cutoff = datetime.utcnow() - timedelta(days=days)

    wa_total = db.query(func.count(WhatsAppLog.id)).filter(WhatsAppLog.created_at >= cutoff).scalar() or 0
    wa_delivered = db.query(func.count(WhatsAppLog.id)).filter(
        WhatsAppLog.created_at >= cutoff,
        WhatsAppLog.status.in_(["Delivered", "Read"])
    ).scalar() or 0

    email_total = db.query(func.count(EmailLog.id)).filter(EmailLog.created_at >= cutoff).scalar() or 0
    sms_total = db.query(func.count(SMSLog.id)).filter(SMSLog.created_at >= cutoff).scalar() or 0

    return {
        "days": days,
        "whatsapp": {
            "total_sent": wa_total,
            "delivered": wa_delivered,
            "delivery_rate": f"{(wa_delivered / wa_total * 100) if wa_total else 0:.1f}%"
        },
        "email": {"total_sent": email_total},
        "sms": {"total_sent": sms_total}
    }


# ==================== ESCALATIONS ====================

@router.get("/escalations")
def admin_escalations(
    status: str = Query("Open"),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """View escalation cases."""
    escalations = db.query(Escalation).filter_by(
        status=status
    ).order_by(desc(Escalation.created_at)).limit(limit).all()

    return {
        "status": status,
        "total": len(escalations),
        "escalations": [
            {
                "case_id": e.case_id,
                "customer_id": e.customer_id,
                "priority": e.priority,
                "reason": e.reason,
                "confidence": e.confidence,
                "assigned_to": e.assigned_to,
                "created_at": e.created_at
            }
            for e in escalations
        ]
    }


# ==================== AUDIT LOGS ====================

@router.get("/audit-logs")
def admin_audit_logs(
    customer_id: str = Query(None),
    days: int = Query(7, ge=1, le=90),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db)
):
    """View audit logs for compliance."""
    cutoff = datetime.utcnow() - timedelta(days=days)
    q = db.query(AuditLog).filter(AuditLog.timestamp >= cutoff)

    if customer_id:
        q = q.filter_by(customer_id=customer_id)

    logs = q.order_by(desc(AuditLog.timestamp)).limit(limit).all()

    return {
        "days": days,
        "total": len(logs),
        "audit_logs": [
            {
                "id": l.id,
                "timestamp": l.timestamp,
                "customer_id": l.customer_id,
                "agent": l.agent,
                "decision": l.decision,
                "confidence": l.confidence,
                "channel": l.channel,
                "escalation": l.escalation
            }
            for l in logs
        ]
    }


# ==================== SYSTEM HEALTH ====================

@router.get("/health")
def admin_health(db: Session = Depends(get_db)):
    """System health and metrics."""
    total_customers = db.query(func.count(Customer.id)).scalar()
    today_cutoff = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    todays_dispatches = db.query(func.count(ChannelDispatch.id)).filter(
        ChannelDispatch.created_at >= today_cutoff
    ).scalar()

    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "customers": {"total": total_customers},
        "today": {"dispatches": todays_dispatches}
    }
