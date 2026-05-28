"""Model registry.

Importing this package triggers loading of every concrete model module so
Alembic's autogenerate and tests using ``Base.metadata`` see them all.
"""

from __future__ import annotations

from app.models.balance_ledger import BalanceLedger, BalanceReason
from app.models.base import Base
from app.models.case_open import CaseOpen
from app.models.config import ConfigEntry
from app.models.credentials import PlayerCredentials
from app.models.event import (
    Damage,
    Flash,
    Footstep,
    Grenade,
    Inferno,
    Kill,
    Shot,
    Smoke,
)
from app.models.highlight import HighlightCandidate
from app.models.inhouse_award_settlement import InhouseAwardSettlement
from app.models.inhouse_lobby import (
    InhouseLobby,
    InhouseLobbyLaunchStatus,
    InhouseLobbySelectionMode,
    InhouseLobbySelectionStatus,
    InhouseLobbyStatus,
)
from app.models.inhouse_lobby_map_vote import InhouseLobbyMapVote
from app.models.inhouse_match_vote import InhouseMatchVote
from app.models.inhouse_rating_history import InhouseRatingHistory
from app.models.inhouse_season import InhouseSeason
from app.models.match import Match
from app.models.match_player import MatchPlayer
from app.models.player import Player
from app.models.player_balance import PlayerBalance
from app.models.player_inhouse_rating import PlayerInhouseRating
from app.models.player_loadout import PlayerLoadout
from app.models.player_skin import PlayerSkin, SkinAcquiredVia
from app.models.poll_log import PollLog
from app.models.round import Round
from app.models.session import Session as UserSession
from app.models.skin_case import SkinCase, SkinCaseItem
from app.models.skin_catalog import SkinCatalog
from app.models.skin_upgrade_attempt import SkinUpgradeAttempt
from app.models.stats import MatchPlayerStats
from app.models.tick import TickSnapshot

__all__ = [
    "BalanceLedger",
    "BalanceReason",
    "Base",
    "CaseOpen",
    "ConfigEntry",
    "Damage",
    "Flash",
    "Footstep",
    "Grenade",
    "HighlightCandidate",
    "Inferno",
    "InhouseAwardSettlement",
    "InhouseLobby",
    "InhouseLobbyLaunchStatus",
    "InhouseLobbyMapVote",
    "InhouseLobbySelectionMode",
    "InhouseLobbySelectionStatus",
    "InhouseLobbyStatus",
    "InhouseMatchVote",
    "InhouseRatingHistory",
    "InhouseSeason",
    "Kill",
    "Match",
    "MatchPlayer",
    "MatchPlayerStats",
    "Player",
    "PlayerBalance",
    "PlayerCredentials",
    "PlayerInhouseRating",
    "PlayerLoadout",
    "PlayerSkin",
    "PollLog",
    "Round",
    "Shot",
    "SkinAcquiredVia",
    "SkinCase",
    "SkinCaseItem",
    "SkinCatalog",
    "SkinUpgradeAttempt",
    "Smoke",
    "TickSnapshot",
    "UserSession",
]
