"""Authentication service for Phase 6 - JWT tokens, OTP verification, role-based access."""

import random
import string
from datetime import datetime, timedelta
from jose import JWTError, jwt
from sqlalchemy.orm import Session
from app.config import settings
from app.models.entities import Customer, AuthSession


def generate_otp(length: int = 6) -> str:
    """Generate a 6-digit OTP."""
    return ''.join(random.choices(string.digits, k=length))


def create_otp_session(db: Session, customer_id: str, phone_number: str) -> dict:
    """
    Create an OTP session for a customer.
    In production, send via SMS or WhatsApp. For now, return for demo purposes.
    """
    otp_code = generate_otp()
    
    # Invalidate previous OTP sessions
    db.query(AuthSession).filter(
        AuthSession.customer_id == customer_id,
        AuthSession.otp_verified == False
    ).delete()
    
    session = AuthSession(
        customer_id=customer_id,
        otp_code=otp_code,
        otp_created_at=datetime.utcnow(),
        otp_attempts=0,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    
    # In production, send OTP via WhatsApp/SMS
    # For demo, return it in response (remove in production!)
    return {
        "session_id": session.id,
        "phone_number": phone_number,
        "otp_code": otp_code,  # DEMO ONLY - Remove in production
        "expires_in_seconds": 300
    }


def verify_otp(db: Session, customer_id: str, otp_code: str) -> dict:
    """Verify OTP and create JWT token."""
    session = db.query(AuthSession).filter(
        AuthSession.customer_id == customer_id,
        AuthSession.otp_verified == False
    ).first()
    
    if not session:
        raise ValueError("No OTP session found")
    
    # Check OTP expiry (5 minutes)
    if datetime.utcnow() - session.otp_created_at > timedelta(minutes=5):
        raise ValueError("OTP expired")
    
    # Check attempts
    if session.otp_attempts >= 3:
        raise ValueError("Too many OTP attempts")
    
    if session.otp_code != otp_code:
        session.otp_attempts += 1
        db.commit()
        raise ValueError("Invalid OTP")
    
    # Mark as verified
    session.otp_verified = True
    
    # Create JWT token
    access_token = create_access_token(customer_id, role="customer")
    session.access_token = access_token
    session.expires_at = datetime.utcnow() + timedelta(minutes=settings.access_token_expire_minutes)
    session.is_active = True
    
    db.commit()
    
    # Update customer as authenticated
    customer = db.query(Customer).filter_by(customer_id=customer_id).first()
    if customer:
        customer.is_authenticated = True
        customer.otp_verified = True
        db.commit()
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": settings.access_token_expire_minutes * 60
    }


def create_access_token(customer_id: str, role: str = "customer", expires_delta: timedelta = None) -> str:
    """Create a JWT access token."""
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.access_token_expire_minutes)
    
    expire = datetime.utcnow() + expires_delta
    to_encode = {
        "sub": customer_id,
        "role": role,
        "exp": expire,
        "iat": datetime.utcnow()
    }
    
    encoded_jwt = jwt.encode(
        to_encode,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm
    )
    return encoded_jwt


def verify_token(token: str) -> dict:
    """Verify JWT token and return payload."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm]
        )
        customer_id: str = payload.get("sub")
        role: str = payload.get("role", "customer")
        
        if customer_id is None:
            raise ValueError("Invalid token")
        
        return {"customer_id": customer_id, "role": role}
    except JWTError as e:
        raise ValueError(f"Invalid token: {str(e)}")


def get_current_user(token: str, db: Session) -> Customer:
    """Get current authenticated user from token."""
    payload = verify_token(token)
    customer_id = payload["customer_id"]
    
    customer = db.query(Customer).filter_by(customer_id=customer_id).first()
    if not customer:
        raise ValueError("Customer not found")
    
    if not customer.is_authenticated or not customer.otp_verified:
        raise ValueError("Customer not authenticated")
    
    return customer


def logout(db: Session, customer_id: str) -> None:
    """Logout customer by invalidating session."""
    session = db.query(AuthSession).filter(
        AuthSession.customer_id == customer_id,
        AuthSession.is_active == True
    ).first()
    
    if session:
        session.is_active = False
        db.commit()
