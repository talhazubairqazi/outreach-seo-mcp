"""Automated tests for the SEO/Local/AEO/GEO/LLM auditor, pipeline, and FastAPI app."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from outreach_agent.app import create_app
from outreach_agent.auditor import analyze_html_document
from outreach_agent.config import Settings


POOR_HTML = """
<html>
<head><title>Hi</title></head>
<body>
  <p>Welcome to our page.</p>
  <img src="/a.jpg" />
</body>
</html>
"""

RICH_HTML = """
<!DOCTYPE html>
<html>
<head>
  <title>Austin Smile Studio | Cosmetic & Family Dentistry</title>
  <meta name="description" content="Trusted family and cosmetic dentist in Austin, TX offering implants, whitening, and emergency dental care." />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta property="og:title" content="Austin Smile Studio" />
  <link rel="canonical" href="https://austinsmile.example.com/" />
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@graph": [
      {
        "@type": "Dentist",
        "name": "Austin Smile Studio",
        "sameAs": ["https://instagram.com/austinsmile"]
      },
      {
        "@type": "FAQPage",
        "mainEntity": []
      }
    ]
  }
  </script>
</head>
<body>
  <main>
    <h1>Austin Smile Studio</h1>
    <address>123 Congress Ave, Austin, TX</address>
    <a href="tel:+15125550199">(512) 555-0199</a>
    <a href="mailto:hello@austinsmile.example.com">Email us</a>
    <h2>How much does teeth whitening cost in Austin?</h2>
    <p>Professional in-office teeth whitening typically takes about sixty minutes and includes a custom take-home tray so patients can maintain bright results safely over several months without sensitivity.</p>
    <h2>What should I do in a dental emergency?</h2>
    <p>Call our emergency line immediately so our on-call dental team can assess pain, swelling, or chipped teeth and reserve a same-day appointment at our downtown Austin clinic.</p>
    <ul><li>Same-day crowns</li><li>Digital X-rays</li></ul>
    <p>""" + (" dental care expertise " * 120) + """</p>
  </main>
</body>
</html>
"""


def test_auditor_scores_poor_vs_rich_sites():
    poor = analyze_html_document(
        url="http://poor.example.com",
        html=POOR_HTML,
        has_robots=True,
        robots_text="User-agent: GPTBot\nDisallow: /\n",
        has_sitemap=False,
        has_llms_txt=False,
    )
    rich = analyze_html_document(
        url="https://austinsmile.example.com",
        html=RICH_HTML,
        has_robots=True,
        robots_text="User-agent: *\nAllow: /\n",
        has_sitemap=True,
        has_llms_txt=True,
        google_rating=4.9,
        google_reviews_count=140,
    )

    assert poor.overall_readiness_score < 25
    assert poor.opportunity_score >= 75
    assert "gptbot" in " ".join(poor.geo_llm.issues).lower()

    assert rich.seo.score >= 90
    assert rich.local_seo.score >= 90
    assert rich.aeo.score >= 90
    assert rich.geo_llm.score >= 90
    assert rich.overall_readiness_score >= 90
    assert rich.opportunity_score <= 10


def test_api_end_to_end_discovery_and_export(tmp_path: Path):
    db_file = tmp_path / "test_outreach.db"
    settings = Settings(
        database_path=str(db_file),
        enable_background_scheduler=False,
        enable_demo_fallback=True,
    )
    app = create_app(settings)

    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "running"

        campaigns = client.get("/api/campaigns")
        assert campaigns.status_code == 200
        assert len(campaigns.json()) >= 1

        run_resp = client.post("/api/run-now")
        assert run_resp.status_code == 200
        runs = run_resp.json()["runs"]
        assert len(runs) >= 1
        assert runs[0]["found"] == 5  # google, instagram, facebook, threads, x

        leads_resp = client.get("/api/leads")
        assert leads_resp.status_code == 200
        leads = leads_resp.json()
        assert len(leads) == 5
        platforms = {l["source_platform"] for l in leads}
        assert platforms == {"google", "instagram", "facebook", "threads", "x"}

        csv_resp = client.get("/api/leads/export.csv")
        assert csv_resp.status_code == 200
        assert "business_name" in csv_resp.text

        muse_resp = client.post("/api/muse/chat", json={"question": "Which lead should we pitch first?"})
        assert muse_resp.status_code == 200
        assert "reply" in muse_resp.json()


def test_mcp_streamable_http_endpoint(tmp_path: Path):
    db_file = tmp_path / "test_mcp.db"
    settings = Settings(
        database_path=str(db_file),
        enable_background_scheduler=False,
        enable_demo_fallback=True,
        mcp_auth_token="secret-muse-token",
    )
    app = create_app(settings)
    headers = {"Authorization": "Bearer secret-muse-token"}

    with TestClient(app) as client:
        # Unauthorized request must be rejected
        assert client.get("/mcp").status_code == 401

        info = client.get("/mcp", headers=headers)
        assert info.status_code == 200
        assert "run_discovery_now" in info.json()["tools"]

        init = client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        )
        assert init.status_code == 200
        assert init.json()["result"]["serverInfo"]["name"] == "outreach-seo-aeo-geo-mcp"

        tools = client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        )
        assert tools.status_code == 200
        names = {t["name"] for t in tools.json()["result"]["tools"]}
        assert {"run_discovery_now", "audit_website", "list_qualified_leads", "create_campaign", "mark_lead_contacted"} == names

        call_run = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "run_discovery_now", "arguments": {"limit_per_platform": 1}},
            },
        )
        assert call_run.status_code == 200
        assert call_run.json()["result"]["isError"] is False

        call_leads = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "list_qualified_leads", "arguments": {"status": "qualified", "limit": 10}},
            },
        )
        assert call_leads.status_code == 200
        assert call_leads.json()["result"]["isError"] is False

