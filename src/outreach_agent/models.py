"""Pydantic models and domain schemas for campaigns, prospects, audits, and LLM qualification."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field

Platform = Literal["google", "instagram", "facebook", "threads", "x", "manual"]
LeadStatus = Literal["discovered", "audited", "qualified", "disqualified", "contacted"]


class ProspectCandidate(BaseModel):
    source_platform: Platform
    external_id: str
    business_name: str
    handle: str | None = None
    profile_url: str | None = None
    website_url: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    raw_snippet: str | None = None
    google_rating: float | None = None
    google_reviews_count: int | None = None


class CategoryAudit(BaseModel):
    score: int = Field(ge=0, le=100)
    passed: list[str] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)


class FullSiteAudit(BaseModel):
    url: str
    reachable: bool
    http_status: int | None = None
    final_url: str | None = None
    seo: CategoryAudit
    local_seo: CategoryAudit
    aeo: CategoryAudit
    geo_llm: CategoryAudit
    overall_readiness_score: int = Field(ge=0, le=100)
    opportunity_score: int = Field(ge=0, le=100)
    detected_emails: list[str] = Field(default_factory=list)
    detected_phones: list[str] = Field(default_factory=list)
    error: str | None = None


class MuseQualification(BaseModel):
    is_qualified: bool
    confidence: int = Field(ge=0, le=100)
    priority: Literal["high", "medium", "low"]
    top_gaps: list[str] = Field(default_factory=list)
    recommended_services: list[str] = Field(default_factory=list)
    outreach_message: str
    reasoning: str
    provider_mode: str = "heuristic"


class CampaignCreate(BaseModel):
    name: str
    niche: str
    location: str = ""
    keywords: list[str] = Field(default_factory=list)
    platforms: list[Platform] = Field(
        default_factory=lambda: ["google", "instagram", "facebook", "threads", "x"]
    )
    enabled: bool = True


class Campaign(CampaignCreate):
    id: int
    created_at: str


class ManualAuditRequest(BaseModel):
    business_name: str
    website_url: str
    location: str = ""
    source_platform: Platform = "manual"
    profile_url: str | None = None
