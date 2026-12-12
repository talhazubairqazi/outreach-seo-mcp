"""Google discovery provider using Places API, Serper.dev, or Custom Search JSON API."""

from __future__ import annotations

import httpx

from outreach_agent.config import Settings
from outreach_agent.models import Campaign, Platform, ProspectCandidate


class GoogleDiscoveryProvider:
    platform: Platform = "google"

    def is_configured(self, settings: Settings) -> bool:
        return bool(
            settings.google_places_api_key
            or settings.serper_api_key
            or (settings.google_cse_api_key and settings.google_cse_cx)
        )

    async def discover(self, campaign: Campaign, settings: Settings, limit: int = 10) -> list[ProspectCandidate]:
        query = " ".join(part for part in [campaign.niche, campaign.location, *campaign.keywords[:2]] if part).strip()
        if not query:
            return []

        async with httpx.AsyncClient(timeout=20.0) as client:
            if settings.google_places_api_key:
                return await self._search_places(client, query, campaign.location, settings.google_places_api_key, limit)
            if settings.serper_api_key:
                return await self._search_serper(client, query, campaign.location, settings.serper_api_key, limit)
            if settings.google_cse_api_key and settings.google_cse_cx:
                return await self._search_cse(
                    client, query, campaign.location, settings.google_cse_api_key, settings.google_cse_cx, limit
                )
        return []

    async def _search_places(
        self, client: httpx.AsyncClient, query: str, location: str, api_key: str, limit: int
    ) -> list[ProspectCandidate]:
        resp = await client.post(
            "https://places.googleapis.com/v1/places:searchText",
            headers={
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": (
                    "places.id,places.displayName,places.formattedAddress,"
                    "places.websiteUri,places.nationalPhoneNumber,places.rating,"
                    "places.userRatingCount,places.googleMapsUri"
                ),
            },
            json={"textQuery": query, "maxResultCount": min(limit, 20)},
        )
        resp.raise_for_status()
        places = resp.json().get("places", [])
        results: list[ProspectCandidate] = []
        for p in places[:limit]:
            name = (p.get("displayName") or {}).get("text") or "Unknown Business"
            results.append(
                ProspectCandidate(
                    source_platform="google",
                    external_id=p.get("id", name),
                    business_name=name,
                    profile_url=p.get("googleMapsUri"),
                    website_url=p.get("websiteUri"),
                    phone=p.get("nationalPhoneNumber"),
                    location=p.get("formattedAddress") or location,
                    google_rating=p.get("rating"),
                    google_reviews_count=p.get("userRatingCount"),
                    raw_snippet=f"Google Places match for '{query}'",
                )
            )
        return results

    async def _search_serper(
        self, client: httpx.AsyncClient, query: str, location: str, api_key: str, limit: int
    ) -> list[ProspectCandidate]:
        resp = await client.post(
            "https://google.serper.dev/places",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": min(limit, 20)},
        )
        resp.raise_for_status()
        places = resp.json().get("places", [])
        return [
            ProspectCandidate(
                source_platform="google",
                external_id=str(p.get("cid") or p.get("placeId") or p.get("title")),
                business_name=p.get("title", "Unknown Business"),
                website_url=p.get("website"),
                phone=p.get("phoneNumber"),
                location=p.get("address") or location,
                google_rating=p.get("rating"),
                google_reviews_count=p.get("ratingCount"),
                raw_snippet=p.get("category") or f"Serper Places result for '{query}'",
            )
            for p in places[:limit]
        ]

    async def _search_cse(
        self, client: httpx.AsyncClient, query: str, location: str, api_key: str, cx: str, limit: int
    ) -> list[ProspectCandidate]:
        resp = await client.get(
            "https://www.googleapis.com/customsearch/v1",
            params={"key": api_key, "cx": cx, "q": query, "num": min(limit, 10)},
        )
        resp.raise_for_status()
        items = resp.json().get("items", [])
        return [
            ProspectCandidate(
                source_platform="google",
                external_id=item.get("link", item.get("title", "")),
                business_name=item.get("title", "Unknown Business"),
                website_url=item.get("link"),
                location=location,
                raw_snippet=item.get("snippet"),
            )
            for item in items[:limit]
        ]
