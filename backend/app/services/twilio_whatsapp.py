"""Twilio WhatsApp integration service for Phase 4 - Multi-channel notifications."""

import logging
from typing import Optional
from twilio.rest import Client
from app.config import settings

logger = logging.getLogger(__name__)


class TwilioWhatsAppService:
    """Service for sending WhatsApp messages via Twilio."""

    def _get_client(self):
        """Create a fresh Twilio client from current config every time."""
        account_sid = settings.twilio_account_sid
        auth_token = settings.twilio_auth_token

        if not account_sid or not auth_token:
            logger.error("Twilio credentials missing in config")
            return None

        try:
            return Client(account_sid, auth_token)
        except Exception as e:
            logger.error(f"Failed to create Twilio client: {e}")
            return None

    def send_message(
        self,
        to_number: str,
        message_body: str,
        dispatch_id: Optional[str] = None
    ) -> dict:
        """Send a WhatsApp message via Twilio."""

        client = self._get_client()
        from_number = settings.twilio_whatsapp_number

        logger.info(f"Sending WhatsApp from {from_number} to {to_number} using SID {settings.twilio_account_sid[:10]}...")

        if not client:
            return {
                "status": "failed",
                "error": "Twilio client not initialized",
                "dispatch_id": dispatch_id
            }

        if not to_number or not message_body:
            return {
                "status": "failed",
                "error": "Missing required fields",
                "dispatch_id": dispatch_id
            }

        try:
            message = client.messages.create(
                from_=f"whatsapp:{from_number}",
                body=message_body,
                to=f"whatsapp:{to_number}"
            )

            logger.info(f"WhatsApp sent. SID: {message.sid}")
            return {
                "status": "sent",
                "message_id": message.sid,
                "to": to_number,
                "dispatch_id": dispatch_id,
                "timestamp": str(message.date_sent)
            }

        except Exception as e:
            logger.error(f"Failed to send WhatsApp message: {str(e)}")
            return {
                "status": "failed",
                "error": str(e),
                "dispatch_id": dispatch_id,
                "to": to_number
            }

    def get_message_status(self, message_sid: str) -> dict:
        """Get the delivery status of a sent message."""
        client = self._get_client()
        if not client:
            return {"status": "unknown", "error": "Twilio client not initialized"}

        try:
            message = client.messages(message_sid).fetch()
            return {
                "message_id": message.sid,
                "status": message.status,
                "error_code": message.error_code,
                "error_message": message.error_message
            }
        except Exception as e:
            logger.error(f"Failed to get message status: {str(e)}")
            return {"status": "unknown", "error": str(e)}


# Singleton instance
twilio_service = TwilioWhatsAppService()
