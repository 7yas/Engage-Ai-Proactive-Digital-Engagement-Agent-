import json
import os
from collections import Counter
from datetime import datetime
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
import time
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.database.db import get_db
from app.models.entities import (
    Customer,
    Signal,
    Engagement,
    Escalation,
    AuditLog,
    Transaction,
    AIDecision,
    GuardrailEvent,
    ChannelDispatch,
    ChatMessageLog,
)
from app.services.pipeline_service import run_pipeline
from app.services.guardrails import GuardrailFlag, log_guardrail_events
from app.services.channel_delivery import record_dispatch_interaction
from app.rules.engine import derive_signals, channel_scores

router = APIRouter(prefix="/api")
PIPELINE_PERFORMANCE = {"runs": 0, "latency_ms_total": 0.0}

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation: list[dict] = Field(default_factory=list)


class PreferenceUpdateRequest(BaseModel):
    preferred_channel: str | None = None
    preferred_contact_hour: int | None = Field(default=None, ge=0, le=23)
    marketing_opt_out: bool | None = None


class DispatchInteractRequest(BaseModel):
    action: str = Field(..., pattern="^(opened|clicked|dismissed)$")


def cdict(c):
    return {
        k: getattr(c, k)
        for k in [
            "customer_id", "age", "city", "occupation", "customer_segment",
            "monthly_income_inr", "preferred_channel", "preferred_contact_hour",
            "app_usage_frequency", "marketing_opt_out", "cooldown_active",
            "existing_products", "approx_account_balance_inr", "record_type",
        ]
    }


def sdict(s):
    return {
        k: getattr(s, k)
        for k in [
            "signal_id", "customer_id", "snapshot_date", "spending_change_pct",
            "savings_contribution_change_pct", "app_login_change_pct",
            "unusual_withdrawal_flag", "detected_signal_summary", "inferred_life_event",
            "inference_confidence", "sensitivity_level", "label_status", "data_status",
        ]
    }


def edict(e):
    return {
        k: getattr(e, k)
        for k in [
            "engagement_id", "customer_id", "created_at", "trigger_type",
            "recommended_next_best_action", "selected_channel", "scheduled_hour",
            "delivery_status", "suppression_reason", "opened", "clicked", "converted",
            "human_escalation_required", "data_status",
        ]
    }


def tdict(t):
    return {
        k: getattr(t, k)
        for k in [
            "transaction_id", "customer_id", "transaction_datetime", "merchant_category",
            "merchant_label", "amount_inr", "transaction_type", "channel", "is_recurring",
        ]
    }


def decision_dict(d):
    return {
        "id": d.id,
        "customer_id": d.customer_id,
        "final_status": d.final_status,
        "priority": d.priority,
        "confidence": d.confidence,
        "action": d.action,
        "channel": d.channel,
        "message": d.message,
        "created_at": d.created_at,
    }


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/customers")
def customers(
    search: str = "",
    risk: str = "",
    segment: str = "",
    limit: int = 100,
    db: Session = Depends(get_db),
):
    q = db.query(Customer)
    if search:
        term = f"%{search}%"
        q = q.filter(
            (Customer.customer_id.ilike(term))
            | (Customer.city.ilike(term))
            | (Customer.occupation.ilike(term))
            | (Customer.customer_segment.ilike(term))
        )
    if segment:
        q = q.filter(Customer.customer_segment == segment)

    rows = q.limit(min(max(limit, 1), 5000)).all()
    result = []
    for customer in rows:
        signal = (
            db.query(Signal)
            .filter_by(customer_id=customer.customer_id)
            .order_by(Signal.snapshot_date.desc())
            .first()
        )
        derived = derive_signals(sdict(signal)) if signal else []
        high = any(x["severity"] == "High" for x in derived)
        medium = any(x["severity"] == "Medium" for x in derived)
        priority = "High" if high else "Medium" if medium else "Low"
        if risk and priority.lower() != risk.lower():
            continue
        result.append(
            {
                **cdict(customer),
                "risk_level": priority,
                "derived_signals": derived,
                "latest_signal": sdict(signal) if signal else None,
            }
        )
    return result


@router.get("/customers/{customer_id}")
def customer(customer_id: str, db: Session = Depends(get_db)):
    customer_row = db.query(Customer).filter_by(customer_id=customer_id).first()
    if not customer_row:
        raise HTTPException(404, "Customer not found")

    signals = (
        db.query(Signal)
        .filter_by(customer_id=customer_id)
        .order_by(Signal.snapshot_date.desc())
        .all()
    )
    transactions = (
        db.query(Transaction)
        .filter_by(customer_id=customer_id)
        .order_by(Transaction.transaction_datetime.desc())
        .limit(100)
        .all()
    )
    engagements = (
        db.query(Engagement)
        .filter_by(customer_id=customer_id)
        .order_by(Engagement.created_at.desc())
        .limit(50)
        .all()
    )
    decisions = (
        db.query(AIDecision)
        .filter_by(customer_id=customer_id)
        .order_by(AIDecision.created_at.desc())
        .limit(20)
        .all()
    )

    latest_signal = sdict(signals[0]) if signals else None
    return {
        "customer": cdict(customer_row),
        "signals": [sdict(x) for x in signals],
        "derived_signals": derive_signals(latest_signal) if latest_signal else [],
        "transactions": [tdict(x) for x in transactions],
        "engagements": [edict(x) for x in engagements],
        "decisions": [decision_dict(x) for x in decisions],
        "channel_scores": channel_scores(cdict(customer_row), [edict(x) for x in engagements]),
    }


@router.get("/signals")
def signals(db: Session = Depends(get_db)):
    rows = db.query(Signal).order_by(Signal.snapshot_date.desc()).limit(500).all()
    return [
        {**sdict(row), "derived_signals": derive_signals(sdict(row))}
        for row in rows
    ]


async def run_for_customer(customer_id: str, db: Session):
    started = time.perf_counter()
    customer_row = db.query(Customer).filter_by(customer_id=customer_id).first()
    if not customer_row:
        raise HTTPException(404, "Customer not found")

    signals_rows = (
        db.query(Signal)
        .filter_by(customer_id=customer_id)
        .order_by(Signal.snapshot_date.desc())
        .limit(5)
        .all()
    )
    transaction_rows = (
        db.query(Transaction)
        .filter_by(customer_id=customer_id)
        .order_by(Transaction.transaction_datetime.desc())
        .limit(100)
        .all()
    )
    engagement_rows = (
        db.query(Engagement)
        .filter_by(customer_id=customer_id)
        .order_by(Engagement.created_at.desc())
        .limit(50)
        .all()
    )

    result = await run_pipeline(
        db,
        cdict(customer_row),
        [sdict(x) for x in signals_rows],
        [tdict(x) for x in transaction_rows],
        [edict(x) for x in engagement_rows],
    )
    PIPELINE_PERFORMANCE["runs"] += 1
    PIPELINE_PERFORMANCE["latency_ms_total"] += (time.perf_counter() - started) * 1000
    return result


@router.post("/analyze/{customer_id}")
async def analyze(customer_id: str, db: Session = Depends(get_db)):
    return await run_for_customer(customer_id, db)


@router.post("/run-pipeline/{customer_id}")
async def pipeline(customer_id: str, db: Session = Depends(get_db)):
    return await run_for_customer(customer_id, db)


@router.get("/decisions")
def decisions(db: Session = Depends(get_db)):
    rows = db.query(AIDecision).order_by(AIDecision.created_at.desc()).limit(200).all()
    return [decision_dict(row) for row in rows]


@router.get("/engagements")
def engagements(db: Session = Depends(get_db)):
    rows = db.query(Engagement).order_by(Engagement.created_at.desc()).limit(500).all()
    return [edict(row) for row in rows]


@router.get("/escalations")
def escalations(db: Session = Depends(get_db)):
    rows = db.query(Escalation).order_by(Escalation.id.desc()).limit(200).all()
    return [
        {
            k: getattr(row, k)
            for k in ["case_id", "customer_id", "priority", "reason", "confidence", "assigned_to", "status", "created_at"]
        }
        for row in rows
    ]


@router.get("/audit-logs")
def audit(db: Session = Depends(get_db)):
    rows = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(500).all()
    return [
        {
            k: getattr(row, k)
            for k in ["timestamp", "customer_id", "signal", "agent", "decision", "confidence", "channel", "suppression_reason", "escalation", "final_action"]
        }
        for row in rows
    ]


@router.get("/analytics")
def analytics(db: Session = Depends(get_db)):
    customers_rows = db.query(Customer).all()
    signal_rows = db.query(Signal).all()
    engagement_rows = db.query(Engagement).all()
    decisions_rows = db.query(AIDecision).all()

    signal_distribution = Counter()
    risk_distribution = Counter()
    segment_distribution = Counter()
    decision_status_distribution = Counter()

    for row in signal_rows:
        for item in derive_signals(sdict(row)):
            signal_distribution[item["type"]] += 1

    signal_by_customer = {row.customer_id: row for row in signal_rows}
    for row in customers_rows:
        derived = derive_signals(sdict(signal_by_customer[row.customer_id])) if row.customer_id in signal_by_customer else []
        risk = "High" if any(x["severity"] == "High" for x in derived) else "Medium" if any(x["severity"] == "Medium" for x in derived) else "Low"
        risk_distribution[risk] += 1
        segment_distribution[row.customer_segment] += 1

    for row in decisions_rows:
        decision_status_distribution[row.final_status] += 1

    channels = []
    for channel in ["Mobile App Push", "Email", "SMS", "WhatsApp"]:
        sent = sum(1 for row in engagement_rows if row.selected_channel == channel)
        opened = sum(1 for row in engagement_rows if row.selected_channel == channel and row.opened)
        clicked = sum(1 for row in engagement_rows if row.selected_channel == channel and row.clicked)
        converted = sum(1 for row in engagement_rows if row.selected_channel == channel and row.converted)
        channels.append(
            {
                "channel": channel,
                "sent": sent,
                "opened": opened,
                "clicked": clicked,
                "converted": converted,
                "rate": round(opened / sent * 100, 1) if sent else 0,
            }
        )

    sent = len(engagement_rows)
    opened = sum(bool(row.opened) for row in engagement_rows)
    confidence_values = [float(row.confidence) for row in decisions_rows if row.confidence is not None]

    return {
        "total_customers": len(customers_rows),
        "active_signals": len(signal_rows),
        "total_engagements": len(engagement_rows),
        "escalations": db.query(Escalation).count(),
        "engagement_rate": round(opened / sent * 100, 1) if sent else 0,
        "avg_confidence": round(sum(confidence_values) / len(confidence_values) * 100, 1) if confidence_values else 0,
        "signal_distribution": dict(signal_distribution),
        "risk_distribution": dict(risk_distribution),
        "segment_distribution": dict(segment_distribution),
        "decision_status_distribution": dict(decision_status_distribution),
        "channels": channels,
        "decisions": len(decisions_rows),
    }


@router.get("/dataset-info")
def dataset_info(db: Session = Depends(get_db)):
    return {
        "source": "data/PS22_dataset.xlsx",
        "record_type": "SYNTHETIC",
        "tables": {
            "Customers": db.query(Customer).count(),
            "Transactions": db.query(Transaction).count(),
            "Behavioral_Signals": db.query(Signal).count(),
            "Engagement_History": db.query(Engagement).count(),
        },
        "database": "SQLite",
        "loaded_from_workbook": True,
    }


@router.get("/ai-status")
def ai_status():
    from app.config import settings
    configured = bool(settings.groq_api_key and settings.ai_provider.lower() == "groq")
    return {
        "provider": "Groq",
        "model": settings.model_name,
        "mode": "Groq LLM" if configured else "Rules Fallback",
        "configured": configured,
    }


@router.post("/customers/{customer_id}/chat")
async def customer_chat(customer_id: str, payload: ChatRequest, db: Session = Depends(get_db)):
    # Validate the selected customer before opening an MCP session.
    exists = db.query(Customer.customer_id).filter_by(customer_id=customer_id).first()
    if not exists:
        raise HTTPException(404, "Customer not found")
    latest_dec = (
        db.query(AIDecision)
        .filter_by(customer_id=customer_id)
        .order_by(AIDecision.created_at.desc())
        .first()
    )
    try:
        from app.services.customer_chat import answer_customer
        result = await answer_customer(
            customer_id,
            payload.message,
            payload.conversation,
            latest_decision=decision_dict(latest_dec) if latest_dec else None,
        )
    except Exception as exc:
        # Do not leak credentials, prompts, or database internals to the browser.
        raise HTTPException(502, f"Customer assistant unavailable: {type(exc).__name__}")

    # Persist guardrail audit events if any rule fired.
    if result.get("guardrail_flags"):
        log_guardrail_events(
            db,
            customer_id,
            [GuardrailFlag(**f) for f in result["guardrail_flags"]],
        )

    # Persist conversation turns in SQLite (skip saving raw blocked injection payloads).
    now = datetime.utcnow()
    if not result.get("blocked"):
        db.add(
            ChatMessageLog(
                customer_id=customer_id,
                role="user",
                content=payload.message[:2000],
                mcp_tools_used="[]",
                guardrail_status=result.get("guardrail_status", "safe"),
                needs_human=False,
                latency_ms=0.0,
                created_at=now,
            )
        )
        db.add(
            ChatMessageLog(
                customer_id=customer_id,
                role="assistant",
                content=result.get("reply", ""),
                mcp_tools_used=json.dumps(result.get("mcp_tools_used") or []),
                guardrail_status=result.get("guardrail_status", "safe"),
                needs_human=bool(result.get("needs_human")),
                latency_ms=float(result.get("latency_ms") or 0.0),
                created_at=now,
            )
        )
        db.commit()

    # Attach active proactive notifications dispatched to this customer.
    dispatches = (
        db.query(ChannelDispatch)
        .filter_by(customer_id=customer_id)
        .order_by(ChannelDispatch.id.desc())
        .limit(5)
        .all()
    )
    result["proactive_notifications"] = [
        {
            "dispatch_id": d.dispatch_id,
            "channel": d.channel,
            "title": d.title,
            "message": d.message,
            "priority": d.priority,
            "status": d.status,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in dispatches
        if d.status != "Dismissed"
    ]
    return result


@router.get("/customers/{customer_id}/chat-history")
def get_chat_history(customer_id: str, limit: int = 50, db: Session = Depends(get_db)):
    exists = db.query(Customer.customer_id).filter_by(customer_id=customer_id).first()
    if not exists:
        raise HTTPException(404, "Customer not found")
    rows = (
        db.query(ChatMessageLog)
        .filter_by(customer_id=customer_id)
        .order_by(ChatMessageLog.id.asc())
        .limit(min(max(limit, 1), 200))
        .all()
    )
    return [
        {
            "role": r.role,
            "content": r.content,
            "mcp_tools_used": json.loads(r.mcp_tools_used or "[]"),
            "guardrail_status": r.guardrail_status,
            "needs_human": bool(r.needs_human),
            "latency_ms": r.latency_ms,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.delete("/customers/{customer_id}/chat-history")
def clear_chat_history(customer_id: str, db: Session = Depends(get_db)):
    exists = db.query(Customer.customer_id).filter_by(customer_id=customer_id).first()
    if not exists:
        raise HTTPException(404, "Customer not found")
    deleted = db.query(ChatMessageLog).filter_by(customer_id=customer_id).delete()
    db.commit()
    return {"cleared": deleted}


@router.get("/customers/{customer_id}/notifications")
def customer_notifications(customer_id: str, db: Session = Depends(get_db)):
    rows = (
        db.query(ChannelDispatch)
        .filter_by(customer_id=customer_id)
        .order_by(ChannelDispatch.id.desc())
        .limit(20)
        .all()
    )
    return [
        {
            "dispatch_id": r.dispatch_id,
            "customer_id": r.customer_id,
            "channel": r.channel,
            "title": r.title,
            "message": r.message,
            "priority": r.priority,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "interacted_at": r.interacted_at.isoformat() if r.interacted_at else None,
        }
        for r in rows
    ]


@router.post("/notifications/{dispatch_id}/interact")
def interact_notification(dispatch_id: str, payload: DispatchInteractRequest, db: Session = Depends(get_db)):
    updated = record_dispatch_interaction(db, dispatch_id, payload.action)
    if not updated:
        raise HTTPException(404, "Notification not found")
    return updated


@router.patch("/customers/{customer_id}/preferences")
def update_preferences(customer_id: str, payload: PreferenceUpdateRequest, db: Session = Depends(get_db)):
    customer_row = db.query(Customer).filter_by(customer_id=customer_id).first()
    if not customer_row:
        raise HTTPException(404, "Customer not found")
    if payload.preferred_channel is not None:
        customer_row.preferred_channel = payload.preferred_channel
    if payload.preferred_contact_hour is not None:
        customer_row.preferred_contact_hour = payload.preferred_contact_hour
    if payload.marketing_opt_out is not None:
        customer_row.marketing_opt_out = payload.marketing_opt_out
    db.commit()
    return cdict(customer_row)


@router.get("/guardrails")
def guardrail_events(db: Session = Depends(get_db)):
    rows = db.query(GuardrailEvent).order_by(GuardrailEvent.id.desc()).limit(200).all()
    by_rule = Counter(r.rule_name for r in rows)
    by_action = Counter(r.action_taken for r in rows)
    return {
        "total_events": len(rows),
        "by_rule": dict(by_rule),
        "by_action": dict(by_action),
        "events": [
            {
                "id": r.id,
                "timestamp": r.timestamp.isoformat() if r.timestamp else None,
                "customer_id": r.customer_id,
                "direction": r.direction,
                "rule_name": r.rule_name,
                "severity": r.severity,
                "action_taken": r.action_taken,
                "details": r.details,
            }
            for r in rows
        ],
    }


@router.get("/dispatches")
def list_dispatches(db: Session = Depends(get_db)):
    rows = db.query(ChannelDispatch).order_by(ChannelDispatch.id.desc()).limit(200).all()
    return [
        {
            "dispatch_id": r.dispatch_id,
            "customer_id": r.customer_id,
            "channel": r.channel,
            "title": r.title,
            "message": r.message,
            "priority": r.priority,
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "interacted_at": r.interacted_at.isoformat() if r.interacted_at else None,
        }
        for r in rows
    ]


@router.get("/performance")
def performance_metrics():
    from app.services.ai import PERFORMANCE
    from app.services.customer_chat import CHAT_PERFORMANCE
    return {
        "pipeline": {
            "runs": PIPELINE_PERFORMANCE["runs"],
            "average_latency_ms": round(PIPELINE_PERFORMANCE["latency_ms_total"] / PIPELINE_PERFORMANCE["runs"], 1) if PIPELINE_PERFORMANCE["runs"] else 0,
        },
        "groq": {
            **PERFORMANCE,
            "average_latency_ms": round(PERFORMANCE["groq_latency_ms_total"] / PERFORMANCE["groq_requests"], 1) if PERFORMANCE["groq_requests"] else 0,
        },
        "mcp_chat": {
            **CHAT_PERFORMANCE,
            "average_turn_latency_ms": round(CHAT_PERFORMANCE["turn_latency_ms_total"] / CHAT_PERFORMANCE["requests"], 1) if CHAT_PERFORMANCE["requests"] else 0,
        },
        "optimization_features": [
            "Reusable asynchronous HTTP connection pool",
            "Bounded customer context and recent-history prompt trimming",
            "Compact JSON prompts",
            "Short-lived customer-scoped MCP read cache",
            "MCP session reuse within each chatbot turn",
            "Execution and token-usage metrics",
        ],
    }


@router.get("/mcp-status")
async def mcp_status():
    try:
        from app.mcp_client.client import discover_tools
        tools = await discover_tools()
        return {"connected": True, "transport": "Streamable HTTP", "server": "PS-22 Customer Intelligence MCP Server", "tools": [tool.name for tool in tools]}
    except Exception as exc:
        return {"connected": False, "transport": "Streamable HTTP", "error": type(exc).__name__, "hint": "Start the MCP server with: python -m app.mcp_server.server"}
