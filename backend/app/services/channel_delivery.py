"""Channel delivery service for Phase 4 - Multi-channel notification management."""

import uuid
import logging
from datetime import datetime
from sqlalchemy.orm import Session
from app.models.entities import (
    ChannelDispatch, EmailLog, SMSLog, Notification,
    ChannelPreference, Customer
)
from app.services.whatsapp_service import send_whatsapp_notification

logger = logging.getLogger(__name__)


async def dispatch_to_channel(
    db: Session,
    customer_id: str,
    channel: str,
    message: str,
    title: str = "",
    priority: str = "normal"
) -> dict:
    """
    Dispatch a message to the specified channel.
    
    Args:
        db: Database session
        customer_id: Customer ID
        channel: "whatsapp", "email", "sms", or "in_app"
        message: Message content
        title: Message title/subject
        priority: "low", "normal", "high", "urgent"
    
    Returns:
        Dispatch result dict
    """
    
    dispatch_id = str(uuid.uuid4())
    customer = db.query(Customer).filter_by(customer_id=customer_id).first()
    
    if not customer:
        logger.error(f"Customer not found: {customer_id}")
        return {"status": "failed", "error": "Customer not found"}
    
    # Check channel preferences
    pref = db.query(ChannelPreference).filter_by(customer_id=customer_id).first()
    
    if channel == "whatsapp":
        if pref and not pref.whatsapp_enabled:
            logger.info(f"WhatsApp disabled for {customer_id}")
            return {"status": "skipped", "reason": "WhatsApp disabled"}
        
        if not customer.whatsapp_phone_number:
            logger.warning(f"No WhatsApp number for {customer_id}")
            return {"status": "failed", "error": "No WhatsApp number"}
        
        result = await send_whatsapp_notification(
            db=db,
            customer_id=customer_id,
            phone_number=customer.whatsapp_phone_number,
            message=message,
            dispatch_id=dispatch_id,
            priority=priority
        )
        
        # Log dispatch
        dispatch = ChannelDispatch(
            dispatch_id=dispatch_id,
            customer_id=customer_id,
            channel="whatsapp",
            title=title,
            message=message,
            priority=priority,
            status=result.get("status", "pending"),
            created_at=datetime.utcnow()
        )
        db.add(dispatch)
        db.commit()
        
        return {**result, "dispatch_id": dispatch_id}
    
    elif channel == "email":
        if pref and not pref.email_enabled:
            return {"status": "skipped", "reason": "Email disabled"}
        
        if not customer.email:
            return {"status": "failed", "error": "No email address"}
        
        # Simulate email sending
        email_log = EmailLog(
            dispatch_id=dispatch_id,
            customer_id=customer_id,
            recipient_email=customer.email,
            subject=title or "Banking Notification",
            message=message,
            status="Sent",
            created_at=datetime.utcnow()
        )
        db.add(email_log)
        
        dispatch = ChannelDispatch(
            dispatch_id=dispatch_id,
            customer_id=customer_id,
            channel="email",
            title=title,
            message=message,
            priority=priority,
            status="Delivered",
            created_at=datetime.utcnow()
        )
        db.add(dispatch)
        db.commit()
        
        logger.info(f"Email sent to {customer.email} for {customer_id}")
        return {
            "status": "sent",
            "dispatch_id": dispatch_id,
            "channel": "email",
            "recipient": customer.email
        }
    
    elif channel == "sms":
        if pref and not pref.sms_enabled:
            return {"status": "skipped", "reason": "SMS disabled"}
        
        if not customer.phone_number:
            return {"status": "failed", "error": "No phone number"}
        
        # Simulate SMS sending
        sms_log = SMSLog(
            dispatch_id=dispatch_id,
            customer_id=customer_id,
            phone_number=customer.phone_number,
            message=message,
            status="Sent",
            created_at=datetime.utcnow()
        )
        db.add(sms_log)
        
        dispatch = ChannelDispatch(
            dispatch_id=dispatch_id,
            customer_id=customer_id,
            channel="sms",
            title=title,
            message=message,
            priority=priority,
            status="Delivered",
            created_at=datetime.utcnow()
        )
        db.add(dispatch)
        db.commit()
        
        logger.info(f"SMS sent to {customer.phone_number} for {customer_id}")
        return {
            "status": "sent",
            "dispatch_id": dispatch_id,
            "channel": "sms",
            "recipient": customer.phone_number
        }
    
    elif channel == "in_app":
        if pref and not pref.push_enabled:
            return {"status": "skipped", "reason": "In-app notifications disabled"}
        
        # Create in-app notification
        notification = Notification(
            customer_id=customer_id,
            title=title,
            message=message,
            type="recommendation" if "recommend" in message.lower() else "alert",
            is_read=False,
            created_at=datetime.utcnow()
        )
        db.add(notification)
        
        dispatch = ChannelDispatch(
            dispatch_id=dispatch_id,
            customer_id=customer_id,
            channel="in_app",
            title=title,
            message=message,
            priority=priority,
            status="Delivered",
            created_at=datetime.utcnow()
        )
        db.add(dispatch)
        db.commit()
        
        logger.info(f"In-app notification created for {customer_id}")
        return {
            "status": "delivered",
            "dispatch_id": dispatch_id,
            "channel": "in_app"
        }
    
    else:
        return {"status": "failed", "error": f"Unknown channel: {channel}"}


def record_dispatch_interaction(
    db: Session,
    dispatch_id: str,
    action: str  # "opened", "clicked", "dismissed"
) -> None:
    """Record user interaction with a dispatch."""
    dispatch = db.query(ChannelDispatch).filter_by(dispatch_id=dispatch_id).first()
    
    if dispatch:
        if action == "opened":
            dispatch.status = "Opened"
            dispatch.interacted_at = datetime.utcnow()
        elif action == "clicked":
            dispatch.status = "Clicked"
            dispatch.interacted_at = datetime.utcnow()
        elif action == "dismissed":
            dispatch.status = "Dismissed"
            dispatch.interacted_at = datetime.utcnow()
        
        db.commit()
        logger.info(f"Dispatch {dispatch_id} marked as {action}")


def create_or_update_channel_preferences(
    db: Session,
    customer_id: str,
    email_enabled: bool = None,
    sms_enabled: bool = None,
    whatsapp_enabled: bool = None,
    push_enabled: bool = None,
    quiet_hours_start: int = None,
    quiet_hours_end: int = None,
    max_notifications_per_day: int = None
) -> dict:
    """Create or update channel preferences for a customer."""
    
    pref = db.query(ChannelPreference).filter_by(customer_id=customer_id).first()
    
    if not pref:
        pref = ChannelPreference(
            customer_id=customer_id,
            email_enabled=email_enabled if email_enabled is not None else True,
            sms_enabled=sms_enabled if sms_enabled is not None else True,
            whatsapp_enabled=whatsapp_enabled if whatsapp_enabled is not None else False,
            push_enabled=push_enabled if push_enabled is not None else True,
            quiet_hours_start=quiet_hours_start or 22,
            quiet_hours_end=quiet_hours_end or 8,
            max_notifications_per_day=max_notifications_per_day or 5,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.add(pref)
    else:
        if email_enabled is not None:
            pref.email_enabled = email_enabled
        if sms_enabled is not None:
            pref.sms_enabled = sms_enabled
        if whatsapp_enabled is not None:
            pref.whatsapp_enabled = whatsapp_enabled
        if push_enabled is not None:
            pref.push_enabled = push_enabled
        if quiet_hours_start is not None:
            pref.quiet_hours_start = quiet_hours_start
        if quiet_hours_end is not None:
            pref.quiet_hours_end = quiet_hours_end
        if max_notifications_per_day is not None:
            pref.max_notifications_per_day = max_notifications_per_day
        
        pref.updated_at = datetime.utcnow()
    
    db.commit()
    db.refresh(pref)
    
    return {
        "customer_id": customer_id,
        "email_enabled": pref.email_enabled,
        "sms_enabled": pref.sms_enabled,
        "whatsapp_enabled": pref.whatsapp_enabled,
        "push_enabled": pref.push_enabled,
        "quiet_hours_start": pref.quiet_hours_start,
        "quiet_hours_end": pref.quiet_hours_end,
        "max_notifications_per_day": pref.max_notifications_per_day
    }


def get_channel_preferences(db: Session, customer_id: str) -> dict:
    """Get channel preferences for a customer."""
    pref = db.query(ChannelPreference).filter_by(customer_id=customer_id).first()
    
    if not pref:
        # Create default preferences
        return create_or_update_channel_preferences(db, customer_id)
    
    return {
        "customer_id": customer_id,
        "email_enabled": pref.email_enabled,
        "sms_enabled": pref.sms_enabled,
        "whatsapp_enabled": pref.whatsapp_enabled,
        "push_enabled": pref.push_enabled,
        "quiet_hours_start": pref.quiet_hours_start,
        "quiet_hours_end": pref.quiet_hours_end,
        "max_notifications_per_day": pref.max_notifications_per_day
    }


async def dispatch_proactive_message(
    db: Session,
    customer_id: str,
    channel: str,
    message: str,
    title: str = "",
    priority: str = "normal"
) -> dict:
    """
    Wrapper for dispatching proactive messages (used by pipeline service).
    Calls dispatch_to_channel internally.
    """
    return await dispatch_to_channel(
        db=db,
        customer_id=customer_id,
        channel=channel,
        message=message,
        title=title,
        priority=priority
    )
