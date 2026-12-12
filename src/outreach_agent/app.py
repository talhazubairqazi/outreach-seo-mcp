"""FastAPI application + 24/7 APScheduler background worker + static dashboard."""

from __future__ import annotations

import csv
import io
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from outreach_agent.config import Settings, get_settings
from outreach_agent.db import Database
from outreach_agent.discovery import PROVIDERS
from outreach_agent.mcp_server import create_mcp_router
from outreach_agent.models import CampaignCreate, LeadStatus, ManualAuditRequest, ProspectCandidate
from outreach_agent.pipeline import OutreachPipeline

STATIC_DIR = Path(__file__).parent / "static"


class ChatRequest(BaseModel):
    question: str


class StatusUpdate(BaseModel):
    status: LeadStatus


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    db = Database(cfg.database_path)
    pipeline = OutreachPipeline(db, cfg)
    scheduler = AsyncIOScheduler()

    # Seed a default campaign on first launch so the agent can run immediately
    if not db.list_campaigns():
        db.create_campaign(
            CampaignCreate(
                name="Local Service Businesses (Default)",
                niche="dental clinic",
                location="Austin, TX",
                keywords=["dentist", "cosmetic dentistry"],
                platforms=["google", "instagram", "facebook", "threads", "x"],
                enabled=True,
            )
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if cfg.enable_background_scheduler:
            scheduler.add_job(
                pipeline.run_all_enabled_campaigns,
                "interval",
                minutes=max(1, cfg.discovery_interval_minutes),
                id="continuous_discovery",
                replace_existing=True,
            )
            scheduler.start()
        try:
            yield
        finally:
            if scheduler.running:
                scheduler.shutdown(wait=False)

    app = FastAPI(
        title="Outreach SEO/AEO/GEO Agent + Muse Meta AI",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.get("/")
    async def dashboard():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    async def health():
        return {
            "status": "running",
            "scheduler_active": scheduler.running,
            "interval_minutes": cfg.discovery_interval_minutes,
            "muse_llm_configured": pipeline.muse.is_llm_configured,
            "muse_model": cfg.llm_model,
            "muse_webhook_configured": bool(cfg.muse_webhook_url),
            "demo_fallback_enabled": cfg.enable_demo_fallback,
            "platforms_configured": {
                name: provider.is_configured(cfg) for name, provider in PROVIDERS.items()
            },
        }

    @app.get("/api/stats")
    async def stats():
        return db.get_stats()

    @app.get("/api/campaigns")
    async def list_campaigns():
        return db.list_campaigns()

    @app.post("/api/campaigns")
    async def create_campaign(payload: CampaignCreate):
        return db.create_campaign(payload)

    @app.post("/api/campaigns/{campaign_id}/toggle")
    async def toggle_campaign(campaign_id: int, enabled: bool = Query(...)):
        updated = db.toggle_campaign(campaign_id, enabled)
        if not updated:
            raise HTTPException(status_code=404, detail="Campaign not found")
        return updated

    @app.post("/api/run-now")
    async def run_now():
        results = await pipeline.run_all_enabled_campaigns(limit_per_platform=5)
        return {"runs": results}

    @app.get("/api/runs")
    async def list_runs(limit: int = 30):
        return db.list_runs(limit=limit)

    @app.get("/api/leads")
    async def list_leads(
        platform: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ):
        return db.list_leads(platform=platform, status=status, limit=limit)

    @app.get("/api/leads/export.csv")
    async def export_leads_csv(status: str | None = None):
        leads = db.list_leads(status=status, limit=1000)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "id", "business_name", "source_platform", "status", "opportunity_score",
            "seo_score", "local_seo_score", "aeo_score", "geo_llm_score",
            "website_url", "email", "phone", "location", "profile_url", "outreach_message",
        ])
        for l in leads:
            outreach = (l.get("qualification") or {}).get("outreach_message", "")
            writer.writerow([
                l["id"], l["business_name"], l["source_platform"], l["status"],
                l["opportunity_score"], l["seo_score"], l["local_seo_score"],
                l["aeo_score"], l["geo_llm_score"], l["website_url"] or "",
                l["email"] or "", l["phone"] or "", l["location"] or "",
                l["profile_url"] or "", outreach,
            ])
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=qualified_leads.csv"},
        )

    @app.get("/api/leads/{lead_id}")
    async def get_lead(lead_id: int):
        lead = db.get_lead(lead_id)
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")
        return lead

    @app.patch("/api/leads/{lead_id}/status")
    async def update_lead_status(lead_id: int, body: StatusUpdate):
        updated = db.update_lead_status(lead_id, body.status)
        if not updated:
            raise HTTPException(status_code=404, detail="Lead not found")
        return updated

    @app.post("/api/audit")
    async def audit_manual_lead(payload: ManualAuditRequest):
        candidate = ProspectCandidate(
            source_platform=payload.source_platform,
            external_id=payload.website_url.strip().lower(),
            business_name=payload.business_name,
            website_url=payload.website_url,
            location=payload.location,
            profile_url=payload.profile_url,
            raw_snippet="Manual URL audit submission",
        )
        return await pipeline.verify_and_store_candidate(candidate)

    @app.post("/api/muse/chat")
    async def muse_chat(payload: ChatRequest):
        leads = db.list_leads(limit=20)
        return await pipeline.muse.chat_with_muse(payload.question, leads)

    app.include_router(create_mcp_router(db, pipeline, cfg))

    return app


app = create_app()


def main() -> None:
    import uvicorn

    uvicorn.run("outreach_agent.app:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
