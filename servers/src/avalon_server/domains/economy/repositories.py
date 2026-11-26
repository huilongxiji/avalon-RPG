from __future__ import annotations

from avalon_server.domains.repository import ModelRepository, RecordWriter
from avalon_server.infrastructure.models.game import MarketListing, MarketWeekly, Player, SponsorGem


class WalletServiceRepository(RecordWriter):
    """Persistence access required by WalletService."""

    def __init__(self) -> None:
        self.player: ModelRepository[Player] = ModelRepository(Player)


class MarketServiceRepository(RecordWriter):
    """Persistence access required by MarketService."""

    def __init__(self) -> None:
        self.market_listing: ModelRepository[MarketListing] = ModelRepository(MarketListing)
        self.market_weekly: ModelRepository[MarketWeekly] = ModelRepository(MarketWeekly)
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.sponsor_gem: ModelRepository[SponsorGem] = ModelRepository(SponsorGem)
