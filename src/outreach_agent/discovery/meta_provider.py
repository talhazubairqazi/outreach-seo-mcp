"""Official Meta Graph API discovery providers for Facebook, Instagram, and Threads."""

from __future__ import annotations

import re
import httpx

from outreach_agent.config import Settings
from outreach_agent.models import Campaign, Platform, ProspectCandidate

URL_REGEX = re.compile(r"https?://[^\s<>\"')]+", re.IGNORECASE)


def _extract_first_url(text: str | None) -> str | None:
    if not text:
        return None
    match = URL_REGEX.search(text)
    return match.group(0).rstrip(".,;") if match else None


class FacebookDiscoveryProvider:
    platform: Platform = "facebook"

    def is_configured(self, settings: Settings) -> bool:
        return bool(settings.meta_access_token)

    async def discover(self, campaign: Campaign, settings: Settings, limit: int = 10) -> list[ProspectCandidate]:
        query = " ".join(part for part in [campaign.niche, campaign.location] if part).strip()
        if not query or not settings.meta_access_token:
            return []

        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                "https://graph.facebook.com/v21.0/pages/search",
                params={
                    "q": query,
                    "fields": "id,name,website,link,location,about,phone",
                    "limit": min(limit, 25),
                    "access_token": settings.meta_access_token,
                },
            )
            resp.raise_for_status()
            pages = resp.json().get("data", [])

        results: list[ProspectCandidate] = []
        for page in pages[:limit]:
            loc_obj = page.get("location") or {}
            loc_str = ", ".join(filter(None, [loc_obj.get("city"), loc_obj.get("state"), loc_obj.get("country")]))
            results.append(
                ProspectCandidate(
                    source_platform="facebook",
                    external_id=str(page.get("id", page.get("name"))),
                    business_name=page.get("name", "Facebook Business"),
                    profile_url=page.get("link"),
                    website_url=page.get("website") or _extract_first_url(page.get("about")),
                    phone=page.get("phone"),
                    location=loc_str or campaign.location,
                    raw_snippet=page.get("about"),
                )
            )
        return results


class InstagramDiscoveryProvider:
    """Uses Meta Graph API Hashtag Search + Business Discovery for public IG accounts."""

    platform: Platform = "instagram"

    def is_configured(self, settings: Settings) -> bool:
        return bool(settings.meta_access_token and settings.meta_ig_business_id)

    async def discover(self, campaign: Campaign, settings: Settings, limit: int = 10) -> list[ProspectCandidate]:
        if not self.is_configured(settings):
            return []

        hashtag = re.sub(r"[^a-zA-Z0-9]", "", (campaign.keywords[0] if campaign.keywords else campaign.niche)).lower()
        if not hashtag:
            return []

        async with httpx.AsyncClient(timeout=20.0) as client:
            tag_resp = await client.get(
                "https://graph.facebook.com/v21.0/ig_hashtag_search",
                params={
                    "user_id": settings.meta_ig_business_id,
                    "q": hashtag,
                    "access_token": settings.meta_access_token,
                },
            )
            tag_resp.raise_for_status()
            tag_data = tag_resp.json().get("data", [])
            if not tag_data:
                return []

            hashtag_id = tag_data[0]["id"]
            media_resp = await client.get(
                f"https://graph.facebook.com/v21.0/{hashtag_id}/recent_media",
                params={
                    "user_id": settings.meta_ig_business_id,
                    "fields": "id,caption,permalink,timestamp",
                    "limit": min(limit, 25),
                    "access_token": settings.meta_access_token,
                },
            )
            media_resp.raise_for_status()
            posts = media_resp.json().get("data", [])

        results: list[ProspectCandidate] = []
        for post in posts[:limit]:
            caption = post.get("caption") or ""
            url = _extract_first_url(caption)
            results.append(
                ProspectCandidate(
                    source_platform="instagram",
                    external_id=str(post["id"]),
                    business_name=f"IG Prospect #{post['id'][-6:]}",
                    profile_url=post.get("permalink"),
                    website_url=url,
                    location=campaign.location,
                    raw_snippet=caption[:350],
                )
            )
        return results


class ThreadsDiscoveryProvider:
    """Uses official Threads Graph API keyword search."""

    platform: Platform = "threads"

    def is_configured(self, settings: Settings) -> bool:
        return bool(settings.threads_access_token)

    async def discover(self, campaign: Campaign, settings: Settings, limit: int = 10) -> list[ProspectCandidate]:
        if not self.is_configured(settings):
            return []

        query = " ".join(part for part in [campaign.niche, *campaign.keywords[:1]] if part).strip()
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(
                "https://graph.threads.net/v1.0/keyword_search",
                params={
                    "q": query,
                    "fields": "id,text,username,permalink,timestamp",
                    "limit": min(limit, 25),
                    "access_token": settings.threads_access_token,
                },
            )
            resp.raise_for_status()
            posts = resp.json().get("data", [])

        results: list[ProspectCandidate] = []
        for post in posts[:limit]:
            text = post.get("text") or ""
            username = post.get("username")
            results.append(
                ProspectCandidate(
                    source_platform="threads",
                    external_id=str(post["id"]),
                    business_name=f"@{username}" if username else f"Threads #{post['id'][-6:]}",
                    handle=username,
                    profile_url=post.get("permalink"),
                    website_url=_extract_first_url(text),
                    location=campaign.location,
                    raw_snippet=text[:350],
                )
            )
        return results
