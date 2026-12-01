"""Authentication routes for Phase 6 - Customer and Admin login via OTP."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session
from app.database.db import get_db
from app.models.entities import Customer, AuthSession
from app.services.auth import (
    create_otp_session, verify_otp, get_current_user,
    logout, verify_token
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    """Customer login request with phone number."""
    customer_id: str = Field(..., min_length=1, max_length=50)
    phone_number: str = Field(..., min_length=10, max_length=15)


class OTPVerifyRequest(BaseModel):
    """OTP verification request."""
    customer_id: str
    otp_code: str = Field(..., min_length=6, max_length=6, pattern="^[0-9]{6}$")


class PhoneLinkerRequest(BaseModel):
    """Link phone number to customer account."""
    phone_number: str = Field(..., min_length=10, max_length=15)
    email: Optional[str] = None
    whatsapp_enabled: bool = False


class ChannelPreferenceRequest(BaseModel):
    """Update channel preferences."""
    email_enabled: Optional[bool] = None
    sms_enabled: Optional[bool] = None
    whatsapp_enabled: Optional[bool] = None
    push_enabled: Optional[bool] = None
    quiet_hours_start: Optional[int] = Field(None, ge=0, le=23)
    quiet_hours_end: Optional[int] = Field(None, ge=0, le=23)
    max_notifications_per_day: Optional[int] = Field(None, ge=1, le=100)


@router.post("/request-otp")
def request_otp(
    request: LoginRequest,
    db: Session = Depends(get_db)
):
    """
    Request OTP for customer login.
    In production, OTP is sent via WhatsApp or SMS.
    For demo, it's returned in response.
    """
    customer = db.query(Customer).filter_by(customer_id=request.customer_id).first()
    
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    
    # Update customer's phone number if provided
    if request.phone_number:
        customer.phone_number = request.phone_number
        db.commit()
    
    try:
        otp_data = create_otp_session(db, request.customer_id, request.phone_number)
        return {
            "status": "otp_sent",
            "phone_number": otp_data["phone_number"],
            "expires_in_seconds": otp_data["expires_in_seconds"],
            "otp_code": otp_data["otp_code"],  # DEMO ONLY - Remove in production!
            "demo_note": "In production, OTP would be sent via WhatsApp/SMS only"
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/verify-otp")
def verify_otp_endpoint(
    request: OTPVerifyRequest,
    db: Session = Depends(get_db)
):
    """
    Verify OTP and create JWT access token.
    """
    try:
        result = verify_otp(db, request.customer_id, request.otp_code)
        return {
            "status": "authenticated",
            "access_token": result["access_token"],
            "token_type": result["token_type"],
            "expires_in": result["expires_in"]
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail="Authentication failed")


@router.post("/link-phone")
def link_phone_number(
    request: PhoneLinkerRequest,
    authorization: str = Header(None),
    db: Session = Depends(get_db)
):
    """
    Link phone number to authenticated customer for WhatsApp integration.
    Requires JWT token in Authorization header.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid token")
    
    token = authorization.split(" ")[1]
    
    try:
        payload = verify_token(token)
        customer_id = payload["customer_id"]
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    
    customer = db.query(Customer).filter_by(customer_id=customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    
    # Update customer contact information
    customer.phone_number = request.phone_number
    if request.email:
        customer.email = request.email
    if request.whatsapp_enabled:
        customer.whatsapp_phone_number = request.phone_number
    
    db.commit()
    
    # Update channel preferences
    from app.services.channel_delivery import create_or_update_channel_preferences
    pref = create_or_update_channel_preferences(
        db,
        customer_id,
        whatsapp_enabled=request.whatsapp_enabled
    )
    
    return {
        "status": "linked",
        "customer_id": customer_id,
        "phone_number": request.phone_number,
        "whatsapp_enabled": request.whatsapp_enabled,
        "preferences": pref
    }


@router.get("/me")
def get_current_customer(
    authorization: str = Header(None),
    db: Session = Depends(get_db)
):
    """Get current authenticated customer profile."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    
    token = authorization.split(" ")[1]
    
    try:
        customer = get_current_user(token, db)
        return {
            "customer_id": customer.customer_id,
            "age": customer.age,
            "city": customer.city,
            "occupation": customer.occupation,
            "segment": customer.customer_segment,
            "phone_number": customer.phone_number,
            "email": customer.email,
            "is_authenticated": customer.is_authenticated
        }
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))


@router.post("/channel-preferences")
def update_channel_preferences(
    request: ChannelPreferenceRequest,
    authorization: str = Header(None),
    db: Session = Depends(get_db)
):
    """Update channel preferences for authenticated customer."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    
    token = authorization.split(" ")[1]
    
    try:
        payload = verify_token(token)
        customer_id = payload["customer_id"]
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    
    from app.services.channel_delivery import create_or_update_channel_preferences
    
    pref = create_or_update_channel_preferences(
        db,
        customer_id,
        email_enabled=request.email_enabled,
        sms_enabled=request.sms_enabled,
        whatsapp_enabled=request.whatsapp_enabled,
        push_enabled=request.push_enabled,
        quiet_hours_start=request.quiet_hours_start,
        quiet_hours_end=request.quiet_hours_end,
        max_notifications_per_day=request.max_notifications_per_day
    )
    
    return {
        "status": "updated",
        "preferences": pref
    }


@router.get("/channel-preferences")
def get_channel_preferences(
    authorization: str = Header(None),
    db: Session = Depends(get_db)
):
    """Get channel preferences for authenticated customer."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    
    token = authorization.split(" ")[1]
    
    try:
        payload = verify_token(token)
        customer_id = payload["customer_id"]
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    
    from app.services.channel_delivery import get_channel_preferences
    
    pref = get_channel_preferences(db, customer_id)
    return pref


@router.post("/logout")
def logout_endpoint(
    authorization: str = Header(None),
    db: Session = Depends(get_db)
):
    """Logout customer."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")
    
    token = authorization.split(" ")[1]
    
    try:
        payload = verify_token(token)
        customer_id = payload["customer_id"]
        logout(db, customer_id)
        return {"status": "logged_out"}
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
