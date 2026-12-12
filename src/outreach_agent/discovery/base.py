"""Base protocol and registry for multi-platform prospect discovery providers."""

from __future__ import annotations

from typing import Protocol

from outreach_agent.config import Settings
from outreach_agent.models import Campaign, Platform, ProspectCandidate


class DiscoveryProvider(Protocol):
    platform: Platform

    def is_configured(self, settings: Settings) -> bool:
        ...

    async def discover(self, campaign: Campaign, settings: Settings, limit: int = 10) -> list[ProspectCandidate]:
        ...
