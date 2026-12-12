"""Demo fallback provider used when platform API keys are not yet configured."""

from __future__ import annotations

from outreach_agent.models import Campaign, Platform, ProspectCandidate


def generate_demo_candidates(campaign: Campaign, platform: Platform) -> list[ProspectCandidate]:
    slug = campaign.niche.lower().replace(" ", "") or "localbiz"
    city = campaign.location or "Austin, TX"
    samples: dict[Platform, ProspectCandidate] = {
        "google": ProspectCandidate(
            source_platform="google",
            external_id=f"demo-google-{campaign.id}-{slug}",
            business_name=f"{campaign.niche.title()} Pros of {city}",
            profile_url="https://maps.google.com/?q=example",
            website_url="https://example.com",
            phone="+1-512-555-0142",
            location=city,
            google_rating=4.3,
            google_reviews_count=28,
            raw_snippet=f"Demo Google Business prospect in {city} for {campaign.niche}.",
        ),
        "instagram": ProspectCandidate(
            source_platform="instagram",
            external_id=f"demo-ig-{campaign.id}-{slug}",
            business_name=f"{campaign.niche.title()} Studio",
            handle=f"{slug}_studio",
            profile_url=f"https://instagram.com/{slug}_studio",
            website_url="https://example.org",
            location=city,
            raw_snippet=f"Active on Instagram promoting {campaign.niche} in {city}, bio link points to basic site.",
        ),
        "facebook": ProspectCandidate(
            source_platform="facebook",
            external_id=f"demo-fb-{campaign.id}-{slug}",
            business_name=f"{city.split(',')[0]} {campaign.niche.title()} Co",
            profile_url=f"https://facebook.com/{slug}co",
            website_url="https://example.net",
            location=city,
            raw_snippet=f"Facebook business page with local posts for {campaign.niche}.",
        ),
        "threads": ProspectCandidate(
            source_platform="threads",
            external_id=f"demo-threads-{campaign.id}-{slug}",
            business_name=f"@{slug}hq",
            handle=f"{slug}hq",
            profile_url=f"https://threads.net/@{slug}hq",
            website_url="https://example.com",
            location=city,
            raw_snippet=f"Posting on Threads about {campaign.niche} services — needs AEO/GEO & LLM visibility.",
        ),
        "x": ProspectCandidate(
            source_platform="x",
            external_id=f"demo-x-{campaign.id}-{slug}",
            business_name=f"{campaign.niche.title()} Founder",
            handle=f"{slug}_founder",
            profile_url=f"https://x.com/{slug}_founder",
            website_url="https://example.com",
            location=city,
            raw_snippet=f"Looking to grow organic Google & AI search leads for our {campaign.niche} business.",
        ),
        "manual": ProspectCandidate(
            source_platform="manual",
            external_id=f"demo-manual-{campaign.id}-{slug}",
            business_name=f"{campaign.niche.title()} Direct",
            website_url="https://example.com",
            location=city,
            raw_snippet="Manual sample prospect.",
        ),
    }
    return [samples[platform]]
