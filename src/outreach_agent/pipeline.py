"""End-to-end discovery -> SEO/Local/AEO/GEO/LLM audit -> Muse Meta AI qualification pipeline."""

from __future__ import annotations

from typing import Any

from outreach_agent.auditor import audit_website
from outreach_agent.config import Settings
from outreach_agent.db import Database, utc_now_iso
from outreach_agent.discovery import PROVIDERS
from outreach_agent.discovery.demo_provider import generate_demo_candidates
from outreach_agent.llm import MuseMetaAIClient
from outreach_agent.models import Campaign, ProspectCandidate


class OutreachPipeline:
    def __init__(self, db: Database, settings: Settings) -> None:
        self.db = db
        self.settings = settings
        self.muse = MuseMetaAIClient(settings)

    async def verify_and_store_candidate(
        self, candidate: ProspectCandidate, campaign_id: int | None = None
    ) -> dict[str, Any]:
        audit = await audit_website(
            candidate.website_url,
            google_rating=candidate.google_rating,
            google_reviews_count=candidate.google_reviews_count,
        )
        qualification = await self.muse.qualify_prospect(candidate, audit)
        lead = self.db.upsert_lead(
            candidate=candidate,
            audit=audit,
            qualification=qualification,
            campaign_id=campaign_id,
        )
        if qualification.is_qualified:
            await self.muse.push_webhook(lead)
        return lead

    async def run_campaign_cycle(self, campaign: Campaign, limit_per_platform: int = 5) -> dict[str, Any]:
        total_found = 0
        total_qualified = 0

        for platform in campaign.platforms:
            started_at = utc_now_iso()
            provider = PROVIDERS.get(platform)
            if not provider:
                continue

            try:
                if provider.is_configured(self.settings):
                    candidates = await provider.discover(campaign, self.settings, limit=limit_per_platform)
                    status = "ok"
                elif self.settings.enable_demo_fallback:
                    candidates = generate_demo_candidates(campaign, platform)
                    status = "demo"
                else:
                    self.db.record_run(
                        campaign_id=campaign.id,
                        platform=platform,
                        status="skipped_unconfigured",
                        started_at=started_at,
                    )
                    continue

                qualified_here = 0
                for candidate in candidates:
                    lead = await self.verify_and_store_candidate(candidate, campaign_id=campaign.id)
                    if lead.get("status") == "qualified":
                        qualified_here += 1

                total_found += len(candidates)
                total_qualified += qualified_here
                self.db.record_run(
                    campaign_id=campaign.id,
                    platform=platform,
                    status=status,
                    found_count=len(candidates),
                    qualified_count=qualified_here,
                    started_at=started_at,
                )
            except Exception as exc:
                self.db.record_run(
                    campaign_id=campaign.id,
                    platform=platform,
                    status="error",
                    error_message=str(exc),
                    started_at=started_at,
                )

        return {
            "campaign_id": campaign.id,
            "campaign_name": campaign.name,
            "found": total_found,
            "qualified": total_qualified,
        }

    async def run_all_enabled_campaigns(self, limit_per_platform: int = 5) -> list[dict[str, Any]]:
        campaigns = self.db.list_campaigns(only_enabled=True)
        summaries: list[dict[str, Any]] = []
        for campaign in campaigns:
            summaries.append(await self.run_campaign_cycle(campaign, limit_per_platform=limit_per_platform))
        return summaries
