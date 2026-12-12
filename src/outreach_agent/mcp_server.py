"""Streamable HTTP MCP server endpoint (/mcp) for Muse AI & external MCP clients."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from outreach_agent.config import Settings
from outreach_agent.db import Database
from outreach_agent.models import CampaignCreate, ProspectCandidate
from outreach_agent.pipeline import OutreachPipeline

MCP_PROTOCOL_VERSION = "2025-03-26"

MCP_TOOLS: list[dict[str, Any]] = [
    {
        "name": "run_discovery_now",
        "description": (
            "Run a discovery cycle across Google, Instagram, Facebook, Threads, and X "
            "for all enabled campaigns, audit websites for SEO/Local/AEO/GEO/LLM readiness, "
            "and store verified leads."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit_per_platform": {
                    "type": "integer",
                    "description": "Max prospects to fetch per platform (default 5).",
                    "default": 5,
                }
            },
        },
    },
    {
        "name": "audit_website",
        "description": (
            "Audit and verify a specific business website for SEO, Local SEO, AEO, GEO, "
            "and LLM readiness, and save it as a lead."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "business_name": {"type": "string", "description": "Business name"},
                "website_url": {"type": "string", "description": "Full website URL"},
                "location": {"type": "string", "description": "City/State or region", "default": ""},
            },
            "required": ["business_name", "website_url"],
        },
    },
    {
        "name": "list_qualified_leads",
        "description": "List discovered and verified leads sorted by highest opportunity score.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "platform": {
                    "type": "string",
                    "description": "Optional filter: google, instagram, facebook, threads, x, manual",
                },
                "status": {
                    "type": "string",
                    "description": "Optional filter: qualified, contacted, disqualified, discovered",
                    "default": "qualified",
                },
                "limit": {"type": "integer", "default": 20},
            },
        },
    },
    {
        "name": "create_campaign",
        "description": "Create a new 24/7 recurring discovery campaign for a niche and location.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "niche": {"type": "string", "description": "Target industry, e.g. dental clinic, plumber"},
                "location": {"type": "string", "description": "Target city/region, e.g. Austin, TX", "default": ""},
                "keywords": {"type": "array", "items": {"type": "string"}, "default": []},
                "platforms": {
                    "type": "array",
                    "items": {"type": "string"},
                    "default": ["google", "instagram", "facebook", "threads", "x"],
                },
            },
            "required": ["name", "niche"],
        },
    },
    {
        "name": "mark_lead_contacted",
        "description": "Update a lead's status (e.g. contacted, qualified, disqualified).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "lead_id": {"type": "integer"},
                "status": {
                    "type": "string",
                    "enum": ["discovered", "audited", "qualified", "disqualified", "contacted"],
                    "default": "contacted",
                },
            },
            "required": ["lead_id"],
        },
    },
]


def create_mcp_router(db: Database, pipeline: OutreachPipeline, settings: Settings) -> APIRouter:
    router = APIRouter()

    def _verify_auth(authorization: str | None) -> None:
        if not settings.mcp_auth_token:
            return
        expected = f"Bearer {settings.mcp_auth_token}"
        if authorization != expected:
            raise HTTPException(status_code=401, detail="Unauthorized MCP client")

    async def _call_tool(name: str, args: dict[str, Any]) -> Any:
        if name == "run_discovery_now":
            limit = int(args.get("limit_per_platform", 5))
            return await pipeline.run_all_enabled_campaigns(limit_per_platform=limit)

        if name == "audit_website":
            candidate = ProspectCandidate(
                source_platform="manual",
                external_id=str(args["website_url"]).strip().lower(),
                business_name=str(args["business_name"]),
                website_url=str(args["website_url"]),
                location=str(args.get("location", "")),
                raw_snippet="MCP audit request",
            )
            return await pipeline.verify_and_store_candidate(candidate)

        if name == "list_qualified_leads":
            return db.list_leads(
                platform=args.get("platform"),
                status=args.get("status", "qualified"),
                limit=int(args.get("limit", 20)),
            )

        if name == "create_campaign":
            campaign = db.create_campaign(
                CampaignCreate(
                    name=str(args["name"]),
                    niche=str(args["niche"]),
                    location=str(args.get("location", "")),
                    keywords=list(args.get("keywords", [])),
                    platforms=list(
                        args.get("platforms", ["google", "instagram", "facebook", "threads", "x"])
                    ),
                    enabled=True,
                )
            )
            return campaign.model_dump()

        if name == "mark_lead_contacted":
            updated = db.update_lead_status(
                lead_id=int(args["lead_id"]),
                status=str(args.get("status", "contacted")),
            )
            if not updated:
                raise ValueError(f"Lead {args['lead_id']} not found")
            return updated

        raise ValueError(f"Unknown tool: {name}")

    @router.get("/mcp")
    async def mcp_info(authorization: str | None = Header(default=None)):
        _verify_auth(authorization)
        return {
            "name": "outreach-seo-aeo-geo-mcp",
            "version": "0.1.0",
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "transport": "streamable-http",
            "tools": [t["name"] for t in MCP_TOOLS],
        }

    @router.post("/mcp")
    async def mcp_endpoint(request: Request, authorization: str | None = Header(default=None)):
        _verify_auth(authorization)
        body = await request.json()
        req_id = body.get("id")
        method = body.get("method")
        params = body.get("params") or {}

        # Notifications have no id and expect 202 Accepted
        if req_id is None:
            return Response(status_code=202)

        if method == "initialize":
            result = {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "outreach-seo-aeo-geo-mcp", "version": "0.1.0"},
            }
            return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})

        if method == "ping":
            return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {}})

        if method == "tools/list":
            return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}})

        if method == "tools/call":
            tool_name = params.get("name", "")
            tool_args = params.get("arguments") or {}
            try:
                data = await _call_tool(tool_name, tool_args)
                return JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": json.dumps(data, indent=2)}],
                            "isError": False,
                        },
                    }
                )
            except Exception as exc:
                return JSONResponse(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {
                            "content": [{"type": "text", "text": f"Error: {exc}"}],
                            "isError": True,
                        },
                    }
                )

        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            },
            status_code=400,
        )

    return router
