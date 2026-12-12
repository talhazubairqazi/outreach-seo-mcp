"""Real-time website auditor evaluating SEO, Local SEO, AEO, GEO, and LLM readiness."""

from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from outreach_agent.models import CategoryAudit, FullSiteAudit

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}")
QUESTION_PREFIXES = ("what ", "how ", "why ", "when ", "where ", "who ", "can ", "does ", "is ", "are ", "should ")
LOCAL_SCHEMA_TYPES = {
    "localbusiness",
    "organization",
    "store",
    "restaurant",
    "medicalbusiness",
    "legalservice",
    "dentist",
    "plumber",
    "hvacbusiness",
    "automotivebusiness",
    "professionalservice",
    "postaladdress",
    "geocoordinates",
}
AI_BOTS = ("gptbot", "claudebot", "perplexitybot", "google-extended", "meta-externalagent", "oai-searchbot")


def _normalize_url(url: str) -> str:
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        return f"https://{url}"
    return url


def _extract_json_ld_types(soup: BeautifulSoup) -> tuple[set[str], bool]:
    types: set[str] = set()
    has_same_as = False
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue

        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                t = node.get("@type")
                if isinstance(t, str):
                    types.add(t.lower())
                elif isinstance(t, list):
                    types.update(str(item).lower() for item in t)
                if node.get("sameAs"):
                    has_same_as = True
                for val in node.values():
                    if isinstance(val, (dict, list)):
                        stack.append(val)
    return types, has_same_as


def _check_score(checks: list[tuple[bool, int, str, str]]) -> CategoryAudit:
    score = 0
    passed: list[str] = []
    issues: list[str] = []
    for ok, weight, ok_msg, fail_msg in checks:
        if ok:
            score += weight
            passed.append(ok_msg)
        else:
            issues.append(fail_msg)
    return CategoryAudit(score=min(100, score), passed=passed, issues=issues)


def analyze_html_document(
    url: str,
    html: str,
    http_status: int = 200,
    final_url: str | None = None,
    has_robots: bool = False,
    robots_text: str = "",
    has_sitemap: bool = False,
    has_llms_txt: bool = False,
    google_rating: float | None = None,
    google_reviews_count: int | None = None,
) -> FullSiteAudit:
    """Pure HTML + auxiliary signal analyzer (unit-testable without network)."""
    soup = BeautifulSoup(html, "lxml")
    parsed_url = urlparse(final_url or url)

    title_text = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    meta_desc_tag = soup.find("meta", attrs={"name": re.compile(r"^description$", re.I)})
    meta_desc = (meta_desc_tag.get("content") or "").strip() if meta_desc_tag else ""
    h1_tags = [h.get_text(strip=True) for h in soup.find_all("h1") if h.get_text(strip=True)]
    canonical_tag = soup.find("link", attrs={"rel": lambda v: v and "canonical" in [x.lower() for x in (v if isinstance(v, list) else [v])]})
    viewport_tag = soup.find("meta", attrs={"name": re.compile(r"^viewport$", re.I)})
    og_title = soup.find("meta", attrs={"property": "og:title"})

    imgs = soup.find_all("img")
    imgs_with_alt = [img for img in imgs if (img.get("alt") or "").strip()]
    alt_ok = True if not imgs else (len(imgs_with_alt) / len(imgs)) >= 0.7

    schema_types, has_same_as = _extract_json_ld_types(soup)
    body_text = soup.get_text(" ", strip=True)
    word_count = len(body_text.split())

    emails = sorted(set(EMAIL_RE.findall(body_text)))[:5]
    phones = sorted(set(PHONE_RE.findall(body_text)))[:5]

    # 1. Traditional SEO
    seo_audit = _check_score([
        (parsed_url.scheme == "https", 15, "Uses HTTPS", "Not using HTTPS"),
        (15 <= len(title_text) <= 70, 15, f"Title tag present ({len(title_text)} chars)", "Missing or poorly sized <title> tag"),
        (50 <= len(meta_desc) <= 170, 15, "Meta description optimized", "Missing or unoptimized meta description"),
        (len(h1_tags) == 1, 10, "Single H1 heading found", f"Expected 1 H1 heading, found {len(h1_tags)}"),
        (canonical_tag is not None, 10, "Canonical URL tag present", "Missing rel=canonical tag"),
        (viewport_tag is not None, 10, "Mobile viewport meta configured", "Missing mobile viewport meta tag"),
        (og_title is not None, 5, "OpenGraph tags present", "Missing OpenGraph metadata"),
        (alt_ok, 5, "Image alt attributes healthy", "Many images missing alt text"),
        (has_robots, 7, "robots.txt accessible", "Missing robots.txt"),
        (has_sitemap, 8, "sitemap.xml accessible", "Missing sitemap.xml"),
    ])

    # 2. Local SEO
    has_local_schema = bool(schema_types & LOCAL_SCHEMA_TYPES)
    has_tel_link = soup.find("a", href=re.compile(r"^tel:", re.I)) is not None or bool(phones)
    has_address_or_map = (
        soup.find("address") is not None
        or "maps.google" in html.lower()
        or "google.com/maps" in html.lower()
        or "postaladdress" in schema_types
    )
    gbp_reviews_healthy = (google_reviews_count or 0) >= 25
    gbp_rating_healthy = (google_rating or 0.0) >= 4.2

    local_audit = _check_score([
        (has_local_schema, 30, "LocalBusiness/Organization JSON-LD schema found", "Missing LocalBusiness/PostalAddress JSON-LD schema"),
        (has_tel_link, 20, "Click-to-call phone / NAP signal detected", "No clickable phone number or NAP phone signal found"),
        (has_address_or_map, 20, "Address or Google Map embed detected", "Missing <address> tag or embedded Google Map"),
        (bool(emails) or soup.find("a", href=re.compile(r"^mailto:", re.I)) is not None, 10, "Contact email visible", "No visible contact email"),
        (gbp_reviews_healthy, 10, "Strong Google review volume (25+)", "Low or unverified Google review count (<25)"),
        (gbp_rating_healthy, 10, "Strong Google rating (4.2+)", "Google rating below 4.2 or unverified"),
    ])

    # 3. AEO (Answer Engine Optimization)
    has_faq_schema = bool(schema_types & {"faqpage", "qapage", "howto"})
    headings = [h.get_text(" ", strip=True).lower() for h in soup.find_all(["h2", "h3"])]
    question_headings = [h for h in headings if h.endswith("?") or h.startswith(QUESTION_PREFIXES)]
    has_lists_or_tables = bool(soup.find(["ul", "ol", "table"]))
    paragraphs = [p.get_text(" ", strip=True) for p in soup.find_all("p")]
    concise_answer_paras = [p for p in paragraphs if 25 <= len(p.split()) <= 75]

    aeo_audit = _check_score([
        (has_faq_schema, 35, "FAQPage / HowTo / QAPage schema detected", "Missing FAQPage / HowTo / QAPage JSON-LD schema"),
        (len(question_headings) >= 2, 25, f"Found {len(question_headings)} question-style headings", "Few or no question-style headings for answer extraction"),
        (has_lists_or_tables, 20, "Structured lists/tables for featured snippets", "No structured lists or tables for answer snippets"),
        (len(concise_answer_paras) >= 2, 20, "Concise answer-length paragraphs present", "Lacks concise 25-75 word answer paragraphs"),
    ])

    # 4. GEO & LLM Readiness
    robots_lower = robots_text.lower()
    blocked_ai_bots = [
        bot for bot in AI_BOTS
        if re.search(rf"user-agent:\s*{re.escape(bot)}[\s\S]{{0,120}}disallow:\s*/\s*$", robots_lower, re.MULTILINE)
    ]
    ai_bots_allowed = len(blocked_ai_bots) == 0
    has_semantic_layout = soup.find("main") is not None or soup.find("article") is not None
    has_authority_schema = has_same_as or bool(schema_types & {"person", "author", "organization"})

    geo_audit = _check_score([
        (has_llms_txt, 30, "/llms.txt present for AI agents & LLMs", "Missing /llms.txt file for LLM discovery"),
        (ai_bots_allowed, 25, "AI crawlers (GPTBot, ClaudeBot, Perplexity, Meta) allowed", f"AI bots blocked in robots.txt: {', '.join(blocked_ai_bots)}"),
        (has_authority_schema, 20, "Entity & sameAs authority schema present", "Missing entity/sameAs authority schema for AI citations"),
        (has_semantic_layout, 15, "Clean semantic <main>/<article> structure", "Missing semantic <main> or <article> landmarks"),
        (word_count >= 250, 10, f"Substantial indexable content ({word_count} words)", f"Thin page content ({word_count} words < 250)"),
    ])

    overall_readiness = round(
        seo_audit.score * 0.30
        + local_audit.score * 0.25
        + aeo_audit.score * 0.20
        + geo_audit.score * 0.25
    )
    opportunity_score = max(0, min(100, 100 - overall_readiness))

    return FullSiteAudit(
        url=url,
        reachable=True,
        http_status=http_status,
        final_url=final_url or url,
        seo=seo_audit,
        local_seo=local_audit,
        aeo=aeo_audit,
        geo_llm=geo_audit,
        overall_readiness_score=overall_readiness,
        opportunity_score=opportunity_score,
        detected_emails=emails,
        detected_phones=phones,
    )


async def audit_website(
    url: str | None,
    google_rating: float | None = None,
    google_reviews_count: int | None = None,
) -> FullSiteAudit:
    """Fetch a website + robots.txt + sitemap.xml + llms.txt and compute full audit."""
    if not url or not url.strip():
        empty_cat = CategoryAudit(score=0, passed=[], issues=["No website URL found"])
        return FullSiteAudit(
            url="",
            reachable=False,
            seo=empty_cat,
            local_seo=empty_cat,
            aeo=empty_cat,
            geo_llm=empty_cat,
            overall_readiness_score=0,
            opportunity_score=95,
            error="Prospect has no website URL listed — high-value web + SEO/AEO/GEO opportunity.",
        )

    target = _normalize_url(url)
    headers = {"User-Agent": "OutreachSEOAuditBot/1.0 (+https://example.com/bot)"}

    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=headers) as client:
            resp = await client.get(target)
            base_root = f"{resp.url.scheme}://{resp.url.host}"

            robots_resp, sitemap_resp, llms_resp = await _fetch_aux_files(client, base_root)
            has_robots = robots_resp is not None and robots_resp.status_code == 200
            robots_text = robots_resp.text if has_robots else ""
            has_sitemap = sitemap_resp is not None and sitemap_resp.status_code == 200
            has_llms = llms_resp is not None and llms_resp.status_code == 200

            return analyze_html_document(
                url=target,
                html=resp.text,
                http_status=resp.status_code,
                final_url=str(resp.url),
                has_robots=has_robots,
                robots_text=robots_text,
                has_sitemap=has_sitemap,
                has_llms_txt=has_llms,
                google_rating=google_rating,
                google_reviews_count=google_reviews_count,
            )
    except Exception as exc:
        err_cat = CategoryAudit(score=0, passed=[], issues=[f"Site unreachable: {exc}"])
        return FullSiteAudit(
            url=target,
            reachable=False,
            seo=err_cat,
            local_seo=err_cat,
            aeo=err_cat,
            geo_llm=err_cat,
            overall_readiness_score=0,
            opportunity_score=80,
            error=str(exc),
        )


async def _fetch_aux_files(
    client: httpx.AsyncClient, base_root: str
) -> tuple[httpx.Response | None, httpx.Response | None, httpx.Response | None]:
    async def safe_get(path: str) -> httpx.Response | None:
        try:
            return await client.get(urljoin(base_root, path), timeout=6.0)
        except Exception:
            return None

    robots = await safe_get("/robots.txt")
    sitemap = await safe_get("/sitemap.xml")
    llms = await safe_get("/llms.txt")
    return robots, sitemap, llms
