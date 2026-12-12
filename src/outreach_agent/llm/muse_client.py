"""Muse Meta AI / Meta Llama OpenAI-compatible client for lead verification and outreach."""

from __future__ import annotations

import json
import httpx
from openai import AsyncOpenAI

from outreach_agent.config import Settings
from outreach_agent.models import FullSiteAudit, MuseQualification, ProspectCandidate


class MuseMetaAIClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: AsyncOpenAI | None = None
        if settings.llm_api_key:
            self._client = AsyncOpenAI(
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url,
            )

    @property
    def is_llm_configured(self) -> bool:
        return self._client is not None

    async def qualify_prospect(
        self, candidate: ProspectCandidate, audit: FullSiteAudit
    ) -> MuseQualification:
        if not self._client:
            return self._heuristic_qualify(candidate, audit)

        prompt = self._build_qualification_prompt(candidate, audit)
        try:
            response = await self._client.chat.completions.create(
                model=self.settings.llm_model,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are Muse Meta AI's B2B SEO, Local SEO, AEO, GEO & LLM Visibility Strategist. "
                            "Respond ONLY with valid JSON matching the requested schema."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.2,
                response_format={"type": "json_object"},
            )
            raw = response.choices[0].message.content or "{}"
            data = json.loads(raw)
            return MuseQualification(
                is_qualified=bool(data.get("is_qualified", audit.opportunity_score >= 35)),
                confidence=int(data.get("confidence", 80)),
                priority=data.get("priority", "high" if audit.opportunity_score >= 60 else "medium"),
                top_gaps=list(data.get("top_gaps", []))[:4],
                recommended_services=list(data.get("recommended_services", []))[:4],
                outreach_message=str(data.get("outreach_message", "")),
                reasoning=str(data.get("reasoning", "")),
                provider_mode=f"llm:{self.settings.llm_model}",
            )
        except Exception as exc:
            fallback = self._heuristic_qualify(candidate, audit)
            fallback.reasoning = f"LLM fallback ({exc}): {fallback.reasoning}"
            return fallback

    async def push_webhook(self, lead_payload: dict) -> bool:
        if not self.settings.muse_webhook_url:
            return False
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(self.settings.muse_webhook_url, json=lead_payload)
                return resp.status_code < 400
        except Exception:
            return False

    async def chat_with_muse(self, question: str, leads_context: list[dict]) -> dict[str, str]:
        if not self._client:
            return {
                "mode": "heuristic",
                "reply": (
                    f"Muse Meta AI LLM key is not configured yet (set LLM_API_KEY in .env). "
                    f"Currently tracking {len(leads_context)} leads; top opportunity is "
                    f"{leads_context[0]['business_name']} (score {leads_context[0]['opportunity_score']})."
                    if leads_context
                    else "Muse Meta AI LLM key is not configured yet (set LLM_API_KEY in .env) and no leads are stored yet."
                ),
            }

        summary = [
            {
                "business_name": l["business_name"],
                "platform": l["source_platform"],
                "website": l["website_url"],
                "opportunity_score": l["opportunity_score"],
                "seo": l["seo_score"],
                "local_seo": l["local_seo_score"],
                "aeo": l["aeo_score"],
                "geo_llm": l["geo_llm_score"],
                "status": l["status"],
            }
            for l in leads_context[:15]
        ]
        response = await self._client.chat.completions.create(
            model=self.settings.llm_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are Muse Meta AI, an expert assistant analyzing verified SEO, Local SEO, AEO, GEO, "
                        "and LLM-visibility leads."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Leads context:\n{json.dumps(summary, indent=2)}\n\nUser question: {question}",
                },
            ],
            temperature=0.3,
        )
        return {
            "mode": f"llm:{self.settings.llm_model}",
            "reply": response.choices[0].message.content or "",
        }

    @staticmethod
    def _build_qualification_prompt(candidate: ProspectCandidate, audit: FullSiteAudit) -> str:
        return (
            "Evaluate whether this prospect is a strong customer we can help rank on Google & AI search "
            "(SEO, Local SEO, AEO, GEO, LLM visibility).\n"
            f"Prospect: {candidate.model_dump_json()}\n"
            f"Technical Audit: {audit.model_dump_json()}\n\n"
            "Return JSON with keys:\n"
            '- "is_qualified": boolean\n'
            '- "confidence": integer 0-100\n'
            '- "priority": "high" | "medium" | "low"\n'
            '- "top_gaps": list of up to 3 specific gaps found\n'
            '- "recommended_services": list from ["SEO", "Local SEO", "AEO", "GEO", "LLM Optimization"]\n'
            '- "outreach_message": concise personalized 2-3 sentence outreach message referencing real findings\n'
            '- "reasoning": 1-2 sentence justification\n'
        )

    @staticmethod
    def _heuristic_qualify(candidate: ProspectCandidate, audit: FullSiteAudit) -> MuseQualification:
        gaps = (
            audit.seo.issues[:1]
            + audit.local_seo.issues[:1]
            + audit.aeo.issues[:1]
            + audit.geo_llm.issues[:1]
        )
        services: list[str] = []
        if audit.seo.score < 70:
            services.append("SEO")
        if audit.local_seo.score < 70:
            services.append("Local SEO")
        if audit.aeo.score < 70:
            services.append("AEO")
        if audit.geo_llm.score < 70:
            services.append("GEO / LLM Optimization")
        if not services:
            services.append("GEO / LLM Optimization")

        is_qualified = audit.opportunity_score >= 35
        priority = "high" if audit.opportunity_score >= 65 else ("medium" if audit.opportunity_score >= 35 else "low")
        gap_summary = "; ".join(gaps[:2]) if gaps else "missing AI/LLM citation readiness"

        outreach = (
            f"Hi {candidate.business_name} team — we spotted your profile on {candidate.source_platform.title()} "
            f"and ran a quick Google + AI Search visibility check. "
            f"We noticed key opportunities ({gap_summary}) that are likely costing you local Google and LLM recommendations. "
            f"Happy to share a 1-page SEO/Local/AEO/GEO action plan if you're open to it."
        )

        return MuseQualification(
            is_qualified=is_qualified,
            confidence=78 if audit.reachable else 65,
            priority=priority,
            top_gaps=gaps[:3],
            recommended_services=services,
            outreach_message=outreach,
            reasoning=(
                f"Opportunity score {audit.opportunity_score}/100 "
                f"(SEO {audit.seo.score}, Local {audit.local_seo.score}, AEO {audit.aeo.score}, GEO/LLM {audit.geo_llm.score})."
            ),
            provider_mode="heuristic",
        )
