from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    # ==========================================
    # AI & LLM Configuration
    # ==========================================
    ai_provider: str = "groq"
    groq_api_key: str = ""
    model_name: str = "openai/gpt-oss-120b"
    
    # ==========================================
    # Database Configuration
    # ==========================================
    database_url: str = "sqlite:///./ps22.db"
    
    # ==========================================
    # MCP Server Configuration
    # ==========================================
    mcp_server_url: str = "http://127.0.0.1:8001/mcp"
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8001
    
    # ==========================================
    # Phase 6: JWT Authentication
    # ==========================================
    jwt_secret_key: str = "your-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440  # 24 hours
    
    # ==========================================
    # Phase 4: Twilio WhatsApp Integration
    # ==========================================
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_number: str = ""
    twilio_phone_to_verify: str = ""
    
    # Legacy WhatsApp Fields (deprecated - keep for compatibility)
    whatsapp_business_account_id: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_access_token: str = ""
    whatsapp_webhook_verify_token: str = ""
    
    # ==========================================
    # Email Configuration
    # ==========================================
    email_from: str = "noreply@digitalbankingai.com"
    sendgrid_api_key: str = ""  # Optional
    
    # ==========================================
    # SMS Configuration (Optional)
    # ==========================================
    twilio_sms_enabled: bool = False
    twilio_sms_from_number: str = ""
    
    # ==========================================
    # Proactive Messaging Configuration
    # ==========================================
    # Default quiet hours (24-hour format)
    quiet_hours_start: int = 22  # 10 PM
    quiet_hours_end: int = 8      # 8 AM
    
    # Default max notifications per day
    max_notifications_per_day: int = 5
    
    # Enable/disable proactive messaging
    proactive_messaging_enabled: bool = True
    
    # Batch run schedule (cron format)
    # 0 * * * * = every hour
    # 0 9 * * * = every day at 9 AM
    proactive_batch_schedule: str = "0 * * * *"
    
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

settings = Settings()
