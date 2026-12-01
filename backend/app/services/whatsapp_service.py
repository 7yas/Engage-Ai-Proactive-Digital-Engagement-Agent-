"""WhatsApp integration service for Phase 4 - Send proactive notifications via WhatsApp."""

import httpx
import logging
from datetime import datetime
from sqlalchemy.orm import Session
from app.config import settings
from app.models.entities import WhatsAppLog, ChannelDispatch

logger = logging.getLogger(__name__)


class WhatsAppService:
    """WhatsApp Business API integration."""
    
    def __init__(self):
        self.base_url = "https://graph.instagram.com/v18.0"
        self.phone_number_id = settings.whatsapp_phone_number_id
        self.access_token = settings.whatsapp_access_token
        self.business_account_id = settings.whatsapp_business_account_id
    
    def is_configured(self) -> bool:
        """Check if WhatsApp is properly configured."""
        return bool(
            self.access_token and 
            self.phone_number_id and 
            self.business_account_id
        )
    
    async def send_message(
        self,
        db: Session,
        dispatch_id: str,
        customer_id: str,
        phone_number: str,
        message_text: str,
        priority: str = "normal"
    ) -> dict:
        """Send a message via WhatsApp."""
        
        # Log to database (whether sent or simulated)
        wa_log = WhatsAppLog(
            dispatch_id=dispatch_id,
            customer_id=customer_id,
            phone_number=phone_number,
            message=message_text,
            status="Sent",
            created_at=datetime.utcnow()
        )
        db.add(wa_log)
        
        if not self.is_configured():
            logger.warning(f"WhatsApp not configured. Simulating send to {phone_number}")
            db.commit()
            return {
                "status": "simulated",
                "phone_number": phone_number,
                "message": message_text,
                "note": "WhatsApp credentials not configured - message logged but not sent"
            }
        
        # In production, actually send via WhatsApp Business API
        try:
            payload = {
                "messaging_product": "whatsapp",
                "to": phone_number,
                "type": "text",
                "text": {"body": message_text}
            }
            
            headers = {
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json"
            }
            
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{self.base_url}/{self.phone_number_id}/messages",
                    json=payload,
                    headers=headers,
                    timeout=10.0
                )
            
            if response.status_code == 200:
                result = response.json()
                wa_log.message_id = result.get("messages", [{}])[0].get("id")
                wa_log.status = "Delivered"
                db.commit()
                
                logger.info(f"WhatsApp message sent to {phone_number}: {wa_log.message_id}")
                return {
                    "status": "sent",
                    "message_id": wa_log.message_id,
                    "phone_number": phone_number
                }
            else:
                wa_log.status = "Failed"
                db.commit()
                logger.error(f"WhatsApp API error: {response.text}")
                return {
                    "status": "failed",
                    "error": response.json().get("error", {}).get("message", "Unknown error")
                }
        
        except Exception as e:
            wa_log.status = "Failed"
            db.commit()
            logger.error(f"WhatsApp send error: {str(e)}")
            return {"status": "failed", "error": str(e)}
    
    def handle_webhook(self, payload: dict) -> dict:
        """Handle incoming WhatsApp webhook (delivery/read receipts)."""
        # Webhook payload structure:
        # {
        #   "object": "whatsapp_business_account",
        #   "entry": [{"changes": [{"field": "messages", "value": {...}}]}]
        # }
        
        try:
            entry = payload.get("entry", [{}])[0]
            changes = entry.get("changes", [{}])[0]
            field = changes.get("field")
            value = changes.get("value", {})
            
            if field == "messages":
                # Incoming message
                messages = value.get("messages", [])
                statuses = value.get("statuses", [])
                
                return {
                    "event_type": "message_received" if messages else "status_update",
                    "messages": messages,
                    "statuses": statuses
                }
            
            return {"event_type": "unknown"}
        
        except Exception as e:
            logger.error(f"Webhook parsing error: {str(e)}")
            return {"error": str(e)}


async def send_whatsapp_notification(
    db: Session,
    customer_id: str,
    phone_number: str,
    message: str,
    dispatch_id: str,
    priority: str = "normal"
) -> dict:
    """
    Send a proactive WhatsApp notification to customer.
    
    Args:
        db: Database session
        customer_id: Customer ID
        phone_number: WhatsApp phone number (E.164 format: +919876543210)
        message: Message text
        dispatch_id: Unique dispatch ID for tracking
        priority: "normal", "high", or "urgent"
    
    Returns:
        Delivery status dict
    """
    service = WhatsAppService()
    return await service.send_message(
        db=db,
        dispatch_id=dispatch_id,
        customer_id=customer_id,
        phone_number=phone_number,
        message_text=message,
        priority=priority
    )
