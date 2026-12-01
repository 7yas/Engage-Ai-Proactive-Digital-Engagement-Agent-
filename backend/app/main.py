from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.database.init_db import init_db
from app.api.routes import router as main_router
from app.api.channel_routes import router as channel_router
from app.api.admin_routes import router as admin_router
from app.api.proactive_routes import router as proactive_router
from app.services.ai import close_http_client

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield
    await close_http_client()

app = FastAPI(
    title="PS-22 Proactive Digital Engagement Agent",
    version="3.1.0",
    description="Production-grade customer engagement platform with Twilio WhatsApp, proactive messaging, authentication, and admin dashboard.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(main_router)
app.include_router(channel_router)
app.include_router(admin_router)
app.include_router(proactive_router)

