# Outreach Agent (24/7 SEO / Local SEO / AEO / GEO / LLM + Muse Meta AI MCP)

An autonomous 24/7 lead-discovery and technical verification agent that monitors **Google, Instagram, Facebook, Threads, and X**, audits each prospect's website for **SEO, Local SEO, AEO, GEO, and LLM readiness**, qualifies customers with **Muse Meta AI**, and exposes a **Remote Streamable HTTP MCP server at `/mcp`** so you can connect it directly inside `muse.ai`.

## Quick Start (Local)

```powershell
Copy-Item .env.example .env
uv sync --extra dev
uv run uvicorn outreach_agent.app:app --host 127.0.0.1 --port 8000
```

- Dashboard: `http://127.0.0.1:8000`
- Remote MCP endpoint: `http://127.0.0.1:8000/mcp`

## Push to GitHub & Connect to Muse AI (`muse.ai`)

1. **Push this repo to GitHub** (`.gitignore` already excludes `.env` and `*.db`).
2. **Deploy the GitHub repo** to any Docker/Python host (**Render**, **Railway**, **Fly.io**, or **Google Cloud Run**) and set your environment variables from `.env.example` (including `MCP_AUTH_TOKEN` for security).
3. **Connect in `muse.ai`**:
   - Open `muse.ai` → **Settings → Connectors → Add custom connector**
   - URL: `https://<your-deployed-domain>/mcp`
   - Transport: **Streamable HTTP**
   - Auth: Bearer token (`MCP_AUTH_TOKEN`)

## Available MCP Tools
- `run_discovery_now`: Scan Google, Instagram, Facebook, Threads, and X for all active campaigns.
- `audit_website`: Audit any business URL for SEO, Local SEO, AEO, GEO, and LLM readiness.
- `list_qualified_leads`: Return top verified leads ranked by Opportunity Score.
- `create_campaign`: Add a new 24/7 niche/location discovery campaign.
- `mark_lead_contacted`: Update lead status (`contacted`, `qualified`, `disqualified`).
