"""Build the game object graph once per backend lifespan."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass

from avalon_server.application.admin_commands import AdminCommands
from avalon_server.application.adventure_commands import AdventureCommands
from avalon_server.application.catalog_queries import CatalogQueries
from avalon_server.application.economy_commands import EconomyCommands
from avalon_server.application.game import GameApplication
from avalon_server.application.inventory_commands import InventoryCommands
from avalon_server.application.player_commands import PlayerCommands
from avalon_server.application.player_views import PlayerViews
from avalon_server.application.repositories import GameApplicationRepository
from avalon_server.domains.adventure.catalog import AdventureRules
from avalon_server.domains.adventure.dungeon import DungeonService
from avalon_server.domains.adventure.overrides import RuntimeOverrides
from avalon_server.domains.adventure.repositories import (
    TowerServiceRepository,
    WorldBossServiceRepository,
)
from avalon_server.domains.adventure.tower import TowerService
from avalon_server.domains.adventure.world_boss import WorldBossService
from avalon_server.domains.economy.market import MarketService
from avalon_server.domains.economy.repositories import (
    MarketServiceRepository,
    ShopRepository,
    WalletServiceRepository,
)
from avalon_server.domains.economy.shop import ShopService
from avalon_server.domains.economy.wallet import WalletService
from avalon_server.domains.inventory.enhancement import EnhancementService
from avalon_server.domains.inventory.equipment import EquipmentPolicy
from avalon_server.domains.inventory.items import InventoryService
from avalon_server.domains.inventory.props import PropService
from avalon_server.domains.inventory.repositories import (
    EnhancementServiceRepository,
    InventoryServiceRepository,
    PropServiceRepository,
    WarehouseServiceRepository,
)
from avalon_server.domains.inventory.stock import WarehouseService
from avalon_server.domains.players.benefits import BenefitsService
from avalon_server.domains.players.checkin import CheckinService
from avalon_server.domains.players.context import GameContext
from avalon_server.domains.players.panel import PlayerPanelService
from avalon_server.domains.players.repositories import (
    BenefitsServiceRepository,
    CheckinServiceRepository,
    PlayerServiceRepository,
    PlayerStateRepository,
)
from avalon_server.domains.players.service import PlayerService
from avalon_server.domains.players.state import PlayerState
from avalon_server.domains.players.tuning import TuningPolicy
from avalon_server.domains.statistics.ledger import LedgerService
from avalon_server.domains.statistics.queries import StatisticsService
from avalon_server.domains.statistics.repositories import (
    LedgerServiceRepository,
    StatisticsServiceRepository,
)


@dataclass(frozen=True)
class GameServices:
    sponsor: BenefitsService
    overrides: RuntimeOverrides
    dungeon: DungeonService
    equipment: EquipmentPolicy
    props: PropService
    shop: ShopService
    market: MarketService
    stock: WarehouseService
    bag: InventoryService
    wallet: WalletService
    players: PlayerService
    game: GameApplication
    statistics: StatisticsService
    ledger: LedgerService
    world_boss: WorldBossService
    context: GameContext

    async def _settle_loop(self, interval: float = 30) -> None:
        while True:
            try:
                await self.world_boss.world_boss_settle_if_due()
            except Exception:
                logging.getLogger(__name__).exception("世界 BOSS 定时结算失败，下轮重试")
            await asyncio.sleep(interval)

    @asynccontextmanager
    async def background_tasks(self):
        tasks = [
            asyncio.create_task(self._settle_loop(), name="world-boss-settlement"),
            asyncio.create_task(self.ledger.delivery_loop(), name="statistics-delivery"),
        ]
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


def compose_game(*, runtime, uow, rule_editor, item_ids) -> GameServices:
    context = GameContext(runtime=runtime)
    overrides = RuntimeOverrides(context=context, uow=uow)
    state = PlayerState(uow=uow, repository=PlayerStateRepository())
    tuning = TuningPolicy(runtime=runtime)
    catalog = AdventureRules(context=context, overrides=overrides, tuning=tuning)
    equipment = EquipmentPolicy(context=context, tuning=tuning)
    players = PlayerService(
        context=context, state=state, tuning=tuning, uow=uow, repository=PlayerServiceRepository()
    )
    statistics = StatisticsService(
        context=context, uow=uow, repository=StatisticsServiceRepository()
    )
    stock = WarehouseService(context=context, repository=WarehouseServiceRepository())
    wallet = WalletService(state=state, uow=uow, repository=WalletServiceRepository())
    bag = InventoryService(
        catalog=catalog,
        context=context,
        equipment=equipment,
        players=players,
        state=state,
        stock=stock,
        tuning=tuning,
        uow=uow,
        wallet=wallet,
        repository=InventoryServiceRepository(),
    )
    checkin = CheckinService(
        context=context,
        players=players,
        state=state,
        tuning=tuning,
        uow=uow,
        repository=CheckinServiceRepository(),
    )
    ledger = LedgerService(
        context=context, uow=uow, players=players, repository=LedgerServiceRepository()
    )
    panel = PlayerPanelService(context=context, equipment=equipment, state=state)
    market = MarketService(
        bag=bag,
        context=context,
        equipment=equipment,
        state=state,
        tuning=tuning,
        uow=uow,
        wallet=wallet,
        repository=MarketServiceRepository(),
    )
    props = PropService(
        bag=bag,
        catalog=catalog,
        checkin=checkin,
        context=context,
        players=players,
        state=state,
        stock=stock,
        tuning=tuning,
        uow=uow,
        wallet=wallet,
        repository=PropServiceRepository(),
    )
    shop = ShopService(
        market=market, catalog=catalog, context=context, props=props, state=state, stock=stock,
        tuning=tuning, uow=uow, wallet=wallet, repository=ShopRepository(),
    )
    sponsor = BenefitsService(
        bag=bag,
        context=context,
        item_ids=item_ids,
        players=players,
        rule_editor=rule_editor,
        state=state,
        tuning=tuning,
        uow=uow,
        repository=BenefitsServiceRepository(),
    )
    world_boss = WorldBossService(
        context=context,
        ledger=ledger,
        panel=panel,
        players=players,
        runtime=runtime,
        state=state,
        tuning=tuning,
        uow=uow,
        wallet=wallet,
        repository=WorldBossServiceRepository(),
    )
    dungeon = DungeonService(
        bag=bag,
        catalog=catalog,
        context=context,
        overrides=overrides,
        panel=panel,
        players=players,
        props=props,
        sponsor=sponsor,
        state=state,
        tuning=tuning,
        uow=uow,
        wallet=wallet,
    )
    enhance = EnhancementService(
        bag=bag,
        catalog=catalog,
        context=context,
        equipment=equipment,
        players=players,
        props=props,
        state=state,
        tuning=tuning,
        uow=uow,
        wallet=wallet,
        repository=EnhancementServiceRepository(),
    )
    tower = TowerService(
        catalog=catalog,
        context=context,
        dungeon=dungeon,
        panel=panel,
        players=players,
        sponsor=sponsor,
        state=state,
        tuning=tuning,
        uow=uow,
        repository=TowerServiceRepository(),
    )
    repository = GameApplicationRepository()
    views = PlayerViews(
        bag=bag,
        context=context,
        equipment=equipment,
        panel=panel,
        players=players,
        sponsor=sponsor,
        tuning=tuning,
    )
    player_commands = PlayerCommands(
        checkin=checkin,
        context=context,
        players=players,
        repository=repository,
        sponsor=sponsor,
        tower=tower,
        tuning=tuning,
        views=views,
        world_boss=world_boss,
    )
    inventory_commands = InventoryCommands(
        bag=bag,
        context=context,
        dungeon=dungeon,
        enhance=enhance,
        equipment=equipment,
        players=players,
        props=props,
        tuning=tuning,
        views=views,
    )
    economy_commands = EconomyCommands(
        market=market, shop=shop, tuning=tuning, views=views
    )
    adventure_commands = AdventureCommands(
        context=context,
        dungeon=dungeon,
        players=players,
        tower=tower,
        tuning=tuning,
        views=views,
        world_boss=world_boss,
    )
    catalog_queries = CatalogQueries(
        catalog=catalog,
        context=context,
        players=players,
        props=props,
        sponsor=sponsor,
    )
    admin_commands = AdminCommands(
        bag=bag,
        checkin=checkin,
        context=context,
        overrides=overrides,
        players=players,
        props=props,
        sponsor=sponsor,
        tower=tower,
        uow=uow,
        wallet=wallet,
    )
    handlers = {}
    handlers.update(player_commands.handlers())
    handlers.update(inventory_commands.handlers())
    handlers.update(economy_commands.handlers())
    handlers.update(adventure_commands.handlers())
    handlers.update(catalog_queries.handlers())
    handlers.update(admin_commands.handlers())
    game = GameApplication(handlers=handlers, uow=uow, ledger=ledger, repository=repository, players=players)
    return GameServices(
        game=game,
        statistics=statistics,
        ledger=ledger,
        world_boss=world_boss,
        context=context,
        players=players,
        wallet=wallet,
        bag=bag,
        stock=stock,
        props=props,
        shop=shop,
        market=market,
        equipment=equipment,
        dungeon=dungeon,
        overrides=overrides,
        sponsor=sponsor,
    )
