"""SQLite persistence layer for campaigns, leads, and discovery runs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from outreach_agent.models import Campaign, CampaignCreate, FullSiteAudit, MuseQualification, ProspectCandidate


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, db_path: str = "outreach.db") -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS campaigns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    niche TEXT NOT NULL,
                    location TEXT NOT NULL DEFAULT '',
                    keywords_json TEXT NOT NULL DEFAULT '[]',
                    platforms_json TEXT NOT NULL DEFAULT '[]',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS leads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id INTEGER,
                    source_platform TEXT NOT NULL,
                    external_id TEXT NOT NULL,
                    business_name TEXT NOT NULL,
                    handle TEXT,
                    profile_url TEXT,
                    website_url TEXT,
                    email TEXT,
                    phone TEXT,
                    location TEXT,
                    raw_snippet TEXT,
                    status TEXT NOT NULL DEFAULT 'discovered',
                    opportunity_score INTEGER NOT NULL DEFAULT 0,
                    overall_readiness_score INTEGER NOT NULL DEFAULT 0,
                    seo_score INTEGER NOT NULL DEFAULT 0,
                    local_seo_score INTEGER NOT NULL DEFAULT 0,
                    aeo_score INTEGER NOT NULL DEFAULT 0,
                    geo_llm_score INTEGER NOT NULL DEFAULT 0,
                    audit_json TEXT,
                    llm_qualification_json TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(source_platform, external_id)
                );

                CREATE TABLE IF NOT EXISTS discovery_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id INTEGER,
                    platform TEXT NOT NULL,
                    status TEXT NOT NULL,
                    found_count INTEGER NOT NULL DEFAULT 0,
                    qualified_count INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT
                );
                """
            )

    # --- Campaigns ---

    def create_campaign(self, data: CampaignCreate) -> Campaign:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO campaigns (name, niche, location, keywords_json, platforms_json, enabled, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.name,
                    data.niche,
                    data.location,
                    json.dumps(data.keywords),
                    json.dumps(data.platforms),
                    1 if data.enabled else 0,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM campaigns WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._row_to_campaign(row)

    def list_campaigns(self, only_enabled: bool = False) -> list[Campaign]:
        query = "SELECT * FROM campaigns"
        if only_enabled:
            query += " WHERE enabled = 1"
        query += " ORDER BY id DESC"
        with self.connect() as conn:
            rows = conn.execute(query).fetchall()
        return [self._row_to_campaign(r) for r in rows]

    def toggle_campaign(self, campaign_id: int, enabled: bool) -> Campaign | None:
        with self.connect() as conn:
            conn.execute("UPDATE campaigns SET enabled = ? WHERE id = ?", (1 if enabled else 0, campaign_id))
            row = conn.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
        return self._row_to_campaign(row) if row else None

    @staticmethod
    def _row_to_campaign(row: sqlite3.Row) -> Campaign:
        return Campaign(
            id=row["id"],
            name=row["name"],
            niche=row["niche"],
            location=row["location"],
            keywords=json.loads(row["keywords_json"]),
            platforms=json.loads(row["platforms_json"]),
            enabled=bool(row["enabled"]),
            created_at=row["created_at"],
        )

    # --- Leads ---

    def upsert_lead(
        self,
        candidate: ProspectCandidate,
        audit: FullSiteAudit | None = None,
        qualification: MuseQualification | None = None,
        campaign_id: int | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        status = "discovered"
        if audit is not None:
            status = "audited"
        if qualification is not None:
            status = "qualified" if qualification.is_qualified else "disqualified"

        email = candidate.email or (audit.detected_emails[0] if audit and audit.detected_emails else None)
        phone = candidate.phone or (audit.detected_phones[0] if audit and audit.detected_phones else None)

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO leads (
                    campaign_id, source_platform, external_id, business_name, handle,
                    profile_url, website_url, email, phone, location, raw_snippet,
                    status, opportunity_score, overall_readiness_score,
                    seo_score, local_seo_score, aeo_score, geo_llm_score,
                    audit_json, llm_qualification_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_platform, external_id) DO UPDATE SET
                    business_name = excluded.business_name,
                    website_url = COALESCE(excluded.website_url, leads.website_url),
                    email = COALESCE(excluded.email, leads.email),
                    phone = COALESCE(excluded.phone, leads.phone),
                    status = excluded.status,
                    opportunity_score = excluded.opportunity_score,
                    overall_readiness_score = excluded.overall_readiness_score,
                    seo_score = excluded.seo_score,
                    local_seo_score = excluded.local_seo_score,
                    aeo_score = excluded.aeo_score,
                    geo_llm_score = excluded.geo_llm_score,
                    audit_json = excluded.audit_json,
                    llm_qualification_json = excluded.llm_qualification_json,
                    updated_at = excluded.updated_at
                """,
                (
                    campaign_id,
                    candidate.source_platform,
                    candidate.external_id,
                    candidate.business_name,
                    candidate.handle,
                    candidate.profile_url,
                    candidate.website_url,
                    email,
                    phone,
                    candidate.location,
                    candidate.raw_snippet,
                    status,
                    audit.opportunity_score if audit else 0,
                    audit.overall_readiness_score if audit else 0,
                    audit.seo.score if audit else 0,
                    audit.local_seo.score if audit else 0,
                    audit.aeo.score if audit else 0,
                    audit.geo_llm.score if audit else 0,
                    audit.model_dump_json() if audit else None,
                    qualification.model_dump_json() if qualification else None,
                    now,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM leads WHERE source_platform = ? AND external_id = ?",
                (candidate.source_platform, candidate.external_id),
            ).fetchone()
        return self._row_to_lead(row)

    def list_leads(
        self,
        platform: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if platform:
            clauses.append("source_platform = ?")
            params.append(platform)
        if status:
            clauses.append("status = ?")
            params.append(status)

        sql = "SELECT * FROM leads"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY opportunity_score DESC, updated_at DESC LIMIT ?"
        params.append(limit)

        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_lead(r) for r in rows]

    def get_lead(self, lead_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return self._row_to_lead(row) if row else None

    def update_lead_status(self, lead_id: int, status: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE leads SET status = ?, updated_at = ? WHERE id = ?",
                (status, utc_now_iso(), lead_id),
            )
            row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        return self._row_to_lead(row) if row else None

    def get_stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0]
            qualified = conn.execute("SELECT COUNT(*) FROM leads WHERE status = 'qualified'").fetchone()[0]
            contacted = conn.execute("SELECT COUNT(*) FROM leads WHERE status = 'contacted'").fetchone()[0]
            avg_opp = conn.execute("SELECT COALESCE(AVG(opportunity_score), 0) FROM leads").fetchone()[0]
            by_platform_rows = conn.execute(
                "SELECT source_platform, COUNT(*) as cnt FROM leads GROUP BY source_platform"
            ).fetchall()
        return {
            "total_leads": total,
            "qualified_leads": qualified,
            "contacted_leads": contacted,
            "avg_opportunity_score": round(float(avg_opp), 1),
            "by_platform": {r["source_platform"]: r["cnt"] for r in by_platform_rows},
        }

    @staticmethod
    def _row_to_lead(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["audit"] = json.loads(data.pop("audit_json")) if data.get("audit_json") else None
        data["qualification"] = (
            json.loads(data.pop("llm_qualification_json"))
            if data.get("llm_qualification_json")
            else None
        )
        return data

    # --- Discovery Runs ---

    def record_run(
        self,
        campaign_id: int | None,
        platform: str,
        status: str,
        found_count: int = 0,
        qualified_count: int = 0,
        error_message: str | None = None,
        started_at: str | None = None,
    ) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO discovery_runs (
                    campaign_id, platform, status, found_count, qualified_count,
                    error_message, started_at, finished_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    campaign_id,
                    platform,
                    status,
                    found_count,
                    qualified_count,
                    error_message,
                    started_at or now,
                    now,
                ),
            )

    def list_runs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM discovery_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
