"""
Proactive Messaging Service - Phase 4
Sends proactive WhatsApp/Email/SMS messages based on triggers and rules.
Integrates with Twilio for real message delivery.
"""

import logging
import uuid
import asyncio
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import func
from app.models.entities import (
    Customer, Signal, Engagement, ChannelDispatch,
    ChannelPreference, WhatsAppLog, Notification
)
from app.services.twilio_whatsapp import twilio_service
from app.rules.engine import derive_signals

logger = logging.getLogger(__name__)


class ProactiveMessagingService:
    """Service for sending proactive messages based on customer triggers."""
    
    @staticmethod
    def check_quiet_hours(customer_id: str, db: Session) -> bool:
        """
        Check if we should send message during quiet hours.
        
        Returns:
            True if we should send (not in quiet hours)
            False if we should skip (in quiet hours)
        """
        prefs = db.query(ChannelPreference).filter_by(customer_id=customer_id).first()
        if not prefs:
            return True  # No restrictions if no preferences
        
        current_hour = datetime.now().hour
        
        # Handle quiet hours that cross midnight (e.g., 10 PM to 8 AM)
        if prefs.quiet_hours_start > prefs.quiet_hours_end:
            # Crosses midnight
            in_quiet = current_hour >= prefs.quiet_hours_start or current_hour < prefs.quiet_hours_end
        else:
            # Doesn't cross midnight
            in_quiet = prefs.quiet_hours_start <= current_hour < prefs.quiet_hours_end
        
        return not in_quiet  # Return True if NOT in quiet hours
    
    @staticmethod
    def check_daily_limit(customer_id: str, db: Session) -> bool:
        """
        Check if customer has reached daily notification limit.
        
        Returns:
            True if we can send (under limit)
            False if we should skip (at limit)
        """
        prefs = db.query(ChannelPreference).filter_by(customer_id=customer_id).first()
        if not prefs:
            return True  # No limit if no preferences
        
        today = datetime.now().date()
        today_start = datetime.combine(today, datetime.min.time())
        
        # Count messages sent today
        count = db.query(func.count(ChannelDispatch.id)).filter(
            ChannelDispatch.customer_id == customer_id,
            ChannelDispatch.created_at >= today_start
        ).scalar() or 0
        
        return count < prefs.max_notifications_per_day
    
    @staticmethod
    def check_engagement_fatigue(customer_id: str, db: Session, hours: int = 24) -> bool:
        """
        Check if customer has been messaged too recently (fatigue).
        
        Returns:
            True if we can send (hasn't been messaged recently)
            False if we should skip (recently messaged)
        """
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        
        recent_message = db.query(ChannelDispatch).filter(
            ChannelDispatch.customer_id == customer_id,
            ChannelDispatch.created_at >= cutoff
        ).first()
        
        return recent_message is None  # True if no recent messages
    
    @staticmethod
    async def send_proactive_message(
        db: Session,
        customer_id: str,
        message_title: str,
        message_body: str,
        trigger_type: str,
        channel: str = "whatsapp",
        priority: str = "normal",
        force: bool = False
    ) -> dict:
        """
        Send a proactive message to customer with all checks.
        
        Args:
            db: Database session
            customer_id: Target customer ID
            message_title: Message title/subject
            message_body: Message content
            trigger_type: Why the message was triggered (e.g., "HIGH_SPENDING")
            channel: Delivery channel (whatsapp, email, sms, in_app)
            priority: Message priority (low, normal, high, urgent)
        
        Returns:
            Dict with delivery status and details
        """
        
        logger.info(f"Proactive message for {customer_id}: {trigger_type}")
        
        # Get customer
        customer = db.query(Customer).filter_by(customer_id=customer_id).first()
        if not customer:
            logger.error(f"Customer not found: {customer_id}")
            return {"status": "failed", "reason": "Customer not found"}
        
        # Check if customer opted out
        if customer.marketing_opt_out:
            logger.info(f"Customer opted out: {customer_id}")
            return {"status": "skipped", "reason": "Customer opted out"}
        
        # Skip fatigue/quiet/limit checks for manual/forced sends
        if not force:
            # Check quiet hours
            if not ProactiveMessagingService.check_quiet_hours(customer_id, db):
                logger.info(f"Quiet hours: skipping {customer_id}")
                return {"status": "skipped", "reason": "Quiet hours active"}
            
            # Check daily limit
            if not ProactiveMessagingService.check_daily_limit(customer_id, db):
                logger.info(f"Daily limit reached: {customer_id}")
                return {"status": "skipped", "reason": "Daily notification limit reached"}
        
        # Check engagement fatigue (skip for manual/forced sends)
        if not force:
            if not ProactiveMessagingService.check_engagement_fatigue(customer_id, db):
                logger.info(f"Engagement fatigue: skipping {customer_id}")
                return {"status": "skipped", "reason": "Recently messaged"}
        
        # Generate dispatch ID
        dispatch_id = str(uuid.uuid4())
        
        # Send based on channel
        if channel == "whatsapp":
            if not customer.whatsapp_phone_number:
                logger.warning(f"No WhatsApp number for {customer_id}")
                return {"status": "failed", "reason": "No WhatsApp number"}
            
            # Send via Twilio
            result = await asyncio.to_thread(
                twilio_service.send_message,
                to_number=customer.whatsapp_phone_number,
                message_body=message_body,
                dispatch_id=dispatch_id
            )
        
        elif channel == "email":
            if not customer.email:
                return {"status": "failed", "reason": "No email address"}
            result = {"status": "simulated"}  # Email simulation
        
        elif channel == "sms":
            if not customer.phone_number:
                return {"status": "failed", "reason": "No phone number"}
            result = {"status": "simulated"}  # SMS simulation
        
        elif channel == "in_app":
            # Create in-app notification
            notification = Notification(
                customer_id=customer_id,
                title=message_title,
                message=message_body,
                type="recommendation",
                is_read=False,
                created_at=datetime.utcnow()
            )
            db.add(notification)
            db.commit()
            result = {"status": "delivered"}
        
        else:
            return {"status": "failed", "reason": f"Unknown channel: {channel}"}
        
        # Log dispatch
        dispatch = ChannelDispatch(
            dispatch_id=dispatch_id,
            customer_id=customer_id,
            channel=channel,
            title=message_title,
            message=message_body,
            priority=priority,
            status=result.get("status", "pending"),
            created_at=datetime.utcnow()
        )
        db.add(dispatch)
        db.commit()
        
        logger.info(f"Message sent to {customer_id} via {channel}: {result.get('status')}")
        
        return {
            "status": "success",
            "dispatch_id": dispatch_id,
            "channel": channel,
            "delivery": result
        }


class ProactiveTriggerEvaluator:
    """Evaluates customer signals and triggers proactive messages."""
    
    @staticmethod
    async def evaluate_customer_signals(customer_id: str, db: Session) -> list:
        """
        Evaluate all triggers for a customer based on their signals.
        
        Returns:
            List of triggered messages (ready to send)
        """
        
        messages_to_send = []
        
        # Get latest signal
        signal = db.query(Signal).filter_by(
            customer_id=customer_id
        ).order_by(Signal.snapshot_date.desc()).first()
        
        if not signal:
            logger.warning(f"No signals found for {customer_id}")
            return messages_to_send
        
        # Derive signals (uses your existing rules)
        signal_dict = {
            "spending_change_pct": signal.spending_change_pct,
            "savings_contribution_change_pct": signal.savings_contribution_change_pct,
            "app_login_change_pct": signal.app_login_change_pct,
            "unusual_withdrawal_flag": signal.unusual_withdrawal_flag,
        }
        
        derived_signals = derive_signals(signal_dict)
        
        # Trigger Rule 1: High Spending Detected
        if any(s["name"] == "High Spending Detected" for s in derived_signals):
            messages_to_send.append({
                "trigger": "HIGH_SPENDING",
                "title": "💰 Smart Spending Alert",
                "message": f"Hi! We noticed your spending increased by {signal.spending_change_pct}%. "
                          f"Would you like to set a budget limit or get savings recommendations?",
                "priority": "normal"
            })
        
        # Trigger Rule 2: Low App Activity
        if any(s["name"] == "Low App Activity" for s in derived_signals):
            messages_to_send.append({
                "trigger": "LOW_ACTIVITY",
                "title": "👋 We Miss You!",
                "message": "It's been a while! Check out your latest account summary and new features we've added.",
                "priority": "low"
            })
        
        # Trigger Rule 3: Unusual Withdrawal
        if signal.unusual_withdrawal_flag:
            messages_to_send.append({
                "trigger": "UNUSUAL_WITHDRAWAL",
                "title": "🔒 Security Alert",
                "message": "We detected an unusual withdrawal from your account. "
                          "Is this you? Reply YES to confirm or contact support immediately.",
                "priority": "high"
            })
        
        # Trigger Rule 4: Savings Opportunity
        if any(s["name"] == "Savings Opportunity" for s in derived_signals):
            messages_to_send.append({
                "trigger": "SAVINGS_OPPORTUNITY",
                "title": "📈 Grow Your Savings",
                "message": "Based on your spending patterns, we found a savings account that could earn "
                          f"you extra interest. Click to learn more!",
                "priority": "normal"
            })
        
        # Trigger Rule 5: Product Recommendation
        customer = db.query(Customer).filter_by(customer_id=customer_id).first()
        if customer and customer.customer_segment == "Premium":
            messages_to_send.append({
                "trigger": "PRODUCT_RECOMMENDATION",
                "title": "✨ Exclusive Offer for Premium Members",
                "message": "As a valued premium member, we're offering you 0% balance transfer "
                          "for 12 months. Limited time offer!",
                "priority": "high"
            })
        
        logger.info(f"Found {len(messages_to_send)} triggers for {customer_id}")
        return messages_to_send
    
    @staticmethod
    async def send_all_triggered_messages(
        customer_id: str,
        db: Session,
        channel: str = "whatsapp"
    ) -> dict:
        """
        Evaluate and send all triggered proactive messages to a customer.
        """
        
        # Evaluate triggers
        triggered_messages = await ProactiveTriggerEvaluator.evaluate_customer_signals(
            customer_id, db
        )
        
        results = []
        
        # Send each triggered message
        for msg in triggered_messages:
            result = await ProactiveMessagingService.send_proactive_message(
                db=db,
                customer_id=customer_id,
                message_title=msg["title"],
                message_body=msg["message"],
                trigger_type=msg["trigger"],
                channel=channel,
                priority=msg["priority"]
            )
            results.append({
                "trigger": msg["trigger"],
                "result": result
            })
        
        # Summary
        successful = sum(1 for r in results if r["result"]["status"] == "success")
        skipped = sum(1 for r in results if r["result"]["status"] == "skipped")
        failed = sum(1 for r in results if r["result"]["status"] == "failed")
        
        return {
            "customer_id": customer_id,
            "total_triggers": len(triggered_messages),
            "successful": successful,
            "skipped": skipped,
            "failed": failed,
            "details": results
        }


async def run_proactive_messaging_batch(db: Session, channel: str = "whatsapp") -> dict:
    """
    Run proactive messaging for ALL customers.
    Call this periodically (e.g., every hour or every day).
    """
    
    logger.info("Starting proactive messaging batch run")
    
    # Get all active customers
    customers = db.query(Customer).filter(
        Customer.is_authenticated == True
    ).all()
    
    batch_results = []
    
    for customer in customers:
        result = await ProactiveTriggerEvaluator.send_all_triggered_messages(
            customer.customer_id,
            db,
            channel=channel
        )
        batch_results.append(result)
    
    # Aggregate stats
    total_sent = sum(r["successful"] for r in batch_results)
    total_skipped = sum(r["skipped"] for r in batch_results)
    total_failed = sum(r["failed"] for r in batch_results)
    
    summary = {
        "timestamp": datetime.utcnow().isoformat(),
        "total_customers": len(customers),
        "total_triggers_evaluated": sum(r["total_triggers"] for r in batch_results),
        "total_messages_sent": total_sent,
        "total_messages_skipped": total_skipped,
        "total_messages_failed": total_failed,
        "details": batch_results
    }
    
    logger.info(f"Batch run complete: {total_sent} sent, {total_skipped} skipped, {total_failed} failed")
    
    return summary
