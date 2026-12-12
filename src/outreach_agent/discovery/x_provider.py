"""Official X (Twitter) API v2 recent search provider."""

from __future__ import annotations

import httpx

from outreach_agent.config import Settings
from outreach_agent.discovery.meta_provider import _extract_first_url
from outreach_agent.models import Campaign, Platform, ProspectCandidate


class XDiscoveryProvider:
    platform: Platform = "x"

    def is_configured(self, settings: Settings) -> bool:
        return bool(settings.x_bearer_token)

    async def discover(self, campaign: Campaign, settings: Settings, limit: int = 10) -> list[ProspectCandidate]:
        if not self.is_configured(settings):
            return []

        terms = [campaign.niche] + campaign.keywords[:2]
        query = " ".join(f'"{t}"' if " " in t else t for t in terms if t)
        if campaign.location:
            query += f" {campaign.location}"
        query += " -is:retweet"

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                "https://api.x.com/2/tweets/search/recent",
                headers={"Authorization": f"Bearer {settings.x_bearer_token}"},
                params={
                    "query": query,
                    "max_results": max(10, min(limit, 100)),
                    "tweet.fields": "author_id,created_at,entities,text",
                    "expansions": "author_id",
                    "user.fields": "name,username,url,description,location",
                },
            )
            resp.raise_for_status()
            payload = resp.json()

        users = {u["id"]: u for u in payload.get("includes", {}).get("users", [])}
        results: list[ProspectCandidate] = []
        for tweet in payload.get("data", [])[:limit]:
            author = users.get(tweet.get("author_id"), {})
            username = author.get("username")
            urls = [u.get("expanded_url") for u in tweet.get("entities", {}).get("urls", []) if u.get("expanded_url")]
            website = author.get("url") or (urls[0] if urls else _extract_first_url(tweet.get("text")))
            results.append(
                ProspectCandidate(
                    source_platform="x",
                    external_id=str(tweet["id"]),
                    business_name=author.get("name") or (f"@{username}" if username else "X Prospect"),
                    handle=username,
                    profile_url=f"https://x.com/{username}" if username else None,
                    website_url=website,
                    location=author.get("location") or campaign.location,
                    raw_snippet=tweet.get("text"),
                )
            )
        return results
