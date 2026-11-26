from __future__ import annotations

from avalon_server.domains.repository import ModelRepository
from avalon_server.infrastructure.models.game import (
    Account,
    CommandReceipt,
    GameAudit,
    MarketListing,
)


class GameApplicationRepository:
    """Persistence access required by GameApplication."""

    def __init__(self) -> None:
        self.account: ModelRepository[Account] = ModelRepository(Account)
        self.command_receipt: ModelRepository[CommandReceipt] = ModelRepository(CommandReceipt)
        self.game_audit: ModelRepository[GameAudit] = ModelRepository(GameAudit)
        self.market_listing: ModelRepository[MarketListing] = ModelRepository(MarketListing)
