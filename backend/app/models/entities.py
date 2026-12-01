from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text
from app.database.db import Base

class Customer(Base):
    __tablename__ = "customers"
    id = Column(Integer, primary_key=True)
    customer_id = Column(String, unique=True, index=True)
    age = Column(Integer)
    city = Column(String)
    occupation = Column(String)
    customer_segment = Column(String)
    monthly_income_inr = Column(Float)
    preferred_channel = Column(String)
    preferred_contact_hour = Column(Integer)
    app_usage_frequency = Column(String)
    marketing_opt_out = Column(Boolean, default=False)
    cooldown_active = Column(Boolean, default=False)
    existing_products = Column(Text)
    approx_account_balance_inr = Column(Float)
    record_type = Column(String, default="SYNTHETIC")
    # Phase 6: Authentication & Channel Integration
    phone_number = Column(String, nullable=True)
    email = Column(String, nullable=True)
    whatsapp_phone_number = Column(String, nullable=True)
    is_authenticated = Column(Boolean, default=False)
    otp_verified = Column(Boolean, default=False)
    created_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, nullable=True)

class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True)
    transaction_id = Column(String, index=True)
    customer_id = Column(String, index=True)
    transaction_datetime = Column(String)
    merchant_category = Column(String)
    merchant_label = Column(String)
    amount_inr = Column(Float)
    transaction_type = Column(String)
    channel = Column(String)
    is_recurring = Column(Boolean)
    data_status = Column(String)

class Signal(Base):
    __tablename__ = "signals"
    id = Column(Integer, primary_key=True)
    signal_id = Column(String, index=True)
    customer_id = Column(String, index=True)
    snapshot_date = Column(String)
    spending_change_pct = Column(Float)
    savings_contribution_change_pct = Column(Float)
    app_login_change_pct = Column(Float)
    unusual_withdrawal_flag = Column(Boolean)
    detected_signal_summary = Column(Text)
    inferred_life_event = Column(Text)
    inference_confidence = Column(Float)
    sensitivity_level = Column(String)
    label_status = Column(Text)
    data_status = Column(String)

class Engagement(Base):
    __tablename__ = "engagement_history"
    id = Column(Integer, primary_key=True)
    engagement_id = Column(String, index=True)
    customer_id = Column(String, index=True)
    created_at = Column(String)
    trigger_type = Column(String)
    recommended_next_best_action = Column(Text)
    selected_channel = Column(String)
    scheduled_hour = Column(Integer)
    delivery_status = Column(String)
    suppression_reason = Column(Text)
    opened = Column(Boolean)
    clicked = Column(Boolean)
    converted = Column(Boolean)
    human_escalation_required = Column(Boolean)
    data_status = Column(String)

class AIDecision(Base):
    __tablename__ = "ai_decisions"
    id = Column(Integer, primary_key=True)
    customer_id = Column(String, index=True)
    final_status = Column(String)
    priority = Column(String)
    confidence = Column(Float)
    action = Column(String)
    channel = Column(String)
    message = Column(Text)
    created_at = Column(DateTime)

class Escalation(Base):
    __tablename__ = "escalations"
    id = Column(Integer, primary_key=True)
    case_id = Column(String, unique=True)
    customer_id = Column(String)
    priority = Column(String)
    reason = Column(Text)
    confidence = Column(Float)
    assigned_to = Column(String)
    status = Column(String, default="Open")
    created_at = Column(DateTime)

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime)
    customer_id = Column(String)
    signal = Column(String)
    agent = Column(String)
    decision = Column(String)
    confidence = Column(Float)
    channel = Column(String)
    suppression_reason = Column(Text)
    escalation = Column(Boolean)
    final_action = Column(String)


class GuardrailEvent(Base):
    __tablename__ = "guardrail_events"
    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime)
    customer_id = Column(String, index=True)
    direction = Column(String)  # "input" or "output"
    rule_name = Column(String)
    severity = Column(String)   # "low", "medium", "high"
    action_taken = Column(String)  # "masked", "blocked", "disclaimer_added", "redacted"
    details = Column(Text)


class ChannelDispatch(Base):
    __tablename__ = "channel_dispatches"
    id = Column(Integer, primary_key=True)
    dispatch_id = Column(String, unique=True, index=True)
    customer_id = Column(String, index=True)
    channel = Column(String)
    title = Column(String)
    message = Column(Text)
    priority = Column(String)
    status = Column(String, default="Delivered")  # Delivered, Opened, Clicked, Dismissed
    created_at = Column(DateTime)
    interacted_at = Column(DateTime, nullable=True)


class ChatMessageLog(Base):
    __tablename__ = "chat_message_logs"
    id = Column(Integer, primary_key=True)
    customer_id = Column(String, index=True)
    role = Column(String)  # "user" or "assistant"
    content = Column(Text)
    mcp_tools_used = Column(Text, default="[]")
    guardrail_status = Column(String, default="safe")
    needs_human = Column(Boolean, default=False)
    latency_ms = Column(Float, default=0.0)
    created_at = Column(DateTime)


# Phase 4: Channel Preference Management
class ChannelPreference(Base):
    __tablename__ = "channel_preferences"
    id = Column(Integer, primary_key=True)
    customer_id = Column(String, index=True, unique=True)
    email_enabled = Column(Boolean, default=True)
    sms_enabled = Column(Boolean, default=True)
    whatsapp_enabled = Column(Boolean, default=False)
    push_enabled = Column(Boolean, default=True)
    quiet_hours_start = Column(Integer, default=22)  # 10 PM
    quiet_hours_end = Column(Integer, default=8)     # 8 AM
    max_notifications_per_day = Column(Integer, default=5)
    created_at = Column(DateTime)
    updated_at = Column(DateTime)


# Phase 4: Channel Logs
class EmailLog(Base):
    __tablename__ = "email_logs"
    id = Column(Integer, primary_key=True)
    dispatch_id = Column(String, index=True)
    customer_id = Column(String, index=True)
    recipient_email = Column(String)
    subject = Column(String)
    message = Column(Text)
    status = Column(String, default="Sent")
    opened = Column(Boolean, default=False)
    clicked = Column(Boolean, default=False)
    created_at = Column(DateTime)
    opened_at = Column(DateTime, nullable=True)


class SMSLog(Base):
    __tablename__ = "sms_logs"
    id = Column(Integer, primary_key=True)
    dispatch_id = Column(String, index=True)
    customer_id = Column(String, index=True)
    phone_number = Column(String)
    message = Column(String)
    status = Column(String, default="Sent")
    created_at = Column(DateTime)


class WhatsAppLog(Base):
    __tablename__ = "whatsapp_logs"
    id = Column(Integer, primary_key=True)
    dispatch_id = Column(String, index=True)
    customer_id = Column(String, index=True)
    phone_number = Column(String)
    message = Column(Text)
    message_id = Column(String, nullable=True)
    status = Column(String, default="Sent")  # Sent, Delivered, Read, Failed
    created_at = Column(DateTime)
    delivered_at = Column(DateTime, nullable=True)
    read_at = Column(DateTime, nullable=True)


# Phase 6: Authentication
class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id = Column(Integer, primary_key=True)
    customer_id = Column(String, index=True)
    otp_code = Column(String)
    otp_attempts = Column(Integer, default=0)
    otp_created_at = Column(DateTime)
    otp_verified = Column(Boolean, default=False)
    access_token = Column(String)
    role = Column(String, default="customer")  # "customer" or "admin"
    created_at = Column(DateTime)
    expires_at = Column(DateTime)
    is_active = Column(Boolean, default=True)


# Phase 5: Notifications Table
class Notification(Base):
    __tablename__ = "notifications"
    id = Column(Integer, primary_key=True)
    customer_id = Column(String, index=True)
    title = Column(String)
    message = Column(Text)
    type = Column(String)  # "recommendation", "alert", "offer", "update"
    is_read = Column(Boolean, default=False)
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime)
    action_url = Column(String, nullable=True)

