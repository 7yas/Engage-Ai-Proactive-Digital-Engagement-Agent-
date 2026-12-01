"""Channel integration routes for Phase 4 - No authentication required."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import desc
from datetime import datetime
from app.database.db import get_db
from app.models.entities import (
    Customer, ChannelDispatch, Notification,
    WhatsAppLog, EmailLog, SMSLog
)
from app.services.channel_delivery import (
    dispatch_to_channel, record_dispatch_interaction,
    get_channel_preferences, create_or_update_channel_preferences
)

router = APIRouter(prefix="/api/channels", tags=["channels"])


class SendNotificationRequest(BaseModel):
    channel: str  # "whatsapp", "email", "sms", "in_app"
    message: str
    title: str = ""
    priority: str = "normal"


class DispatchInteractionRequest(BaseModel):
    action: str  # "opened", "clicked", "dismissed"


@router.post("/send/{customer_id}")
async def send_notification(
    customer_id: str,
    request: SendNotificationRequest,
    db: Session = Depends(get_db)
):
    """Send a notification to a customer."""
    customer = db.query(Customer).filter_by(customer_id=customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    result = await dispatch_to_channel(
        db=db,
        customer_id=customer_id,
        channel=request.channel,
        message=request.message,
        title=request.title,
        priority=request.priority
    )
    return result


@router.get("/notifications/{customer_id}")
def get_notifications(
    customer_id: str,
    limit: int = Query(50, ge=1, le=100),
    unread_only: bool = Query(False),
    db: Session = Depends(get_db)
):
    """Get in-app notifications for a customer."""
    q = db.query(Notification).filter_by(customer_id=customer_id)
    if unread_only:
        q = q.filter_by(is_read=False)
    notifications = q.order_by(desc(Notification.created_at)).limit(limit).all()

    unread_count = db.query(Notification).filter_by(
        customer_id=customer_id, is_read=False
    ).count()

    return {
        "customer_id": customer_id,
        "unread_count": unread_count,
        "total": len(notifications),
        "notifications": [
            {
                "id": n.id,
                "title": n.title,
                "message": n.message,
                "type": n.type,
                "is_read": n.is_read,
                "created_at": n.created_at
            }
            for n in notifications
        ]
    }


@router.post("/notifications/{notification_id}/mark-read")
def mark_notification_read(
    notification_id: int,
    db: Session = Depends(get_db)
):
    """Mark notification as read."""
    notification = db.query(Notification).filter_by(id=notification_id).first()
    if not notification:
        raise HTTPException(status_code=404, detail="Notification not found")
    notification.is_read = True
    notification.read_at = datetime.utcnow()
    db.commit()
    return {"status": "marked_read"}


@router.get("/dispatches/{customer_id}")
def get_dispatches(
    customer_id: str,
    channel: str = Query(None),
    status: str = Query(None),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """Get dispatch history for a customer."""
    q = db.query(ChannelDispatch).filter_by(customer_id=customer_id)
    if channel:
        q = q.filter_by(channel=channel)
    if status:
        q = q.filter_by(status=status)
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


@router.get("/preferences/{customer_id}")
def get_preferences(
    customer_id: str,
    db: Session = Depends(get_db)
):
    """Get channel preferences for a customer."""
    return get_channel_preferences(db, customer_id)


@router.put("/preferences/{customer_id}")
def update_preferences(
    customer_id: str,
    whatsapp_enabled: bool = None,
    email_enabled: bool = None,
    sms_enabled: bool = None,
    push_enabled: bool = None,
    quiet_hours_start: int = None,
    quiet_hours_end: int = None,
    max_notifications_per_day: int = None,
    db: Session = Depends(get_db)
):
    """Update channel preferences for a customer."""
    pref = create_or_update_channel_preferences(
        db, customer_id,
        whatsapp_enabled=whatsapp_enabled,
        email_enabled=email_enabled,
        sms_enabled=sms_enabled,
        push_enabled=push_enabled,
        quiet_hours_start=quiet_hours_start,
        quiet_hours_end=quiet_hours_end,
        max_notifications_per_day=max_notifications_per_day
    )
    return {"status": "updated", "preferences": pref}
