from __future__ import annotations

from avalon_server.domains.repository import ModelRepository, RecordWriter
from avalon_server.infrastructure.models.game import (
    Account,
    BagExpand,
    Checkin,
    CheckinDaily,
    Equipped,
    InventoryItem,
    KnownGroup,
    Pity,
    Player,
    SponsorCard,
    SponsorGem,
    TowerDaily,
    Wallet,
)


class PlayerStateRepository(RecordWriter):
    """Persistence access required by PlayerState."""

    def __init__(self) -> None:
        self.checkin: ModelRepository[Checkin] = ModelRepository(Checkin)
        self.equipped: ModelRepository[Equipped] = ModelRepository(Equipped)
        self.pity: ModelRepository[Pity] = ModelRepository(Pity)
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.wallet: ModelRepository[Wallet] = ModelRepository(Wallet)


class PlayerServiceRepository(RecordWriter):
    """Persistence access required by PlayerService."""

    def __init__(self) -> None:
        self.account: ModelRepository[Account] = ModelRepository(Account)
        self.bag_expand: ModelRepository[BagExpand] = ModelRepository(BagExpand)
        self.checkin: ModelRepository[Checkin] = ModelRepository(Checkin)
        self.known_group: ModelRepository[KnownGroup] = ModelRepository(KnownGroup)
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.sponsor_card: ModelRepository[SponsorCard] = ModelRepository(SponsorCard)
        self.wallet: ModelRepository[Wallet] = ModelRepository(Wallet)


class CheckinServiceRepository(RecordWriter):
    """Persistence access required by CheckinService."""

    def __init__(self) -> None:
        self.checkin: ModelRepository[Checkin] = ModelRepository(Checkin)
        self.checkin_daily: ModelRepository[CheckinDaily] = ModelRepository(CheckinDaily)
        self.player: ModelRepository[Player] = ModelRepository(Player)


class BenefitsServiceRepository(RecordWriter):
    """Persistence access required by BenefitsService."""

    def __init__(self) -> None:
        self.equipped: ModelRepository[Equipped] = ModelRepository(Equipped)
        self.inventory_item: ModelRepository[InventoryItem] = ModelRepository(InventoryItem)
        self.player: ModelRepository[Player] = ModelRepository(Player)
        self.sponsor_gem: ModelRepository[SponsorGem] = ModelRepository(SponsorGem)
        self.tower_daily: ModelRepository[TowerDaily] = ModelRepository(TowerDaily)
