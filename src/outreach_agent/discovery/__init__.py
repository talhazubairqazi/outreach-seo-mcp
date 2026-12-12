"""Provider registry for all supported discovery platforms."""

from __future__ import annotations

from outreach_agent.discovery.base import DiscoveryProvider
from outreach_agent.discovery.google_provider import GoogleDiscoveryProvider
from outreach_agent.discovery.meta_provider import (
    FacebookDiscoveryProvider,
    InstagramDiscoveryProvider,
    ThreadsDiscoveryProvider,
)
from outreach_agent.discovery.x_provider import XDiscoveryProvider
from outreach_agent.models import Platform

PROVIDERS: dict[Platform, DiscoveryProvider] = {
    "google": GoogleDiscoveryProvider(),
    "facebook": FacebookDiscoveryProvider(),
    "instagram": InstagramDiscoveryProvider(),
    "threads": ThreadsDiscoveryProvider(),
    "x": XDiscoveryProvider(),
}
