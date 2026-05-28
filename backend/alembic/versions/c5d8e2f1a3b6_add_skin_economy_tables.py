"""add_skin_economy_tables

Adds the skin-economy tables (virtual currency + skins + gambling):

* ``player_balance`` — materialized all-time balance per player, CHECK
  ``balance >= 0``.
* ``balance_ledger`` — append-only signed-amount ledger; UNIQUE
  ``idempotency_key`` is the dedupe anchor for earns/spends.
* ``skin_catalog`` — real CS2 paint kits; UNIQUE ``(weapon_defindex,
  paint_kit_id)``.
* ``player_skin`` — owned skin instances (rolled wear/seed), soft-deleted
  via ``consumed_at`` when staked in an upgrade.
* ``player_loadout`` — equipped skin per weapon; composite PK
  ``(player_steam_id, weapon_defindex)``.
* ``skin_case`` / ``skin_case_item`` — three cases + weighted drop tables.
* ``case_open`` / ``skin_upgrade_attempt`` — gambling audit logs with RNG
  inputs.
* ``inhouse_award_settlement`` — frozen crown/clown per match for
  idempotent payout.

All additive — no existing column is touched.

Revision ID: c5d8e2f1a3b6
Revises: d3f9a1c0b7e2
Create Date: 2026-05-27 12:00:00.000000+00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "c5d8e2f1a3b6"
down_revision: Union[str, None] = "d3f9a1c0b7e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- currency ---
    op.create_table(
        "player_balance",
        sa.Column("steam_id", sa.BigInteger(), nullable=False),
        sa.Column("balance", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["steam_id"], ["players.steam_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("steam_id"),
        sa.CheckConstraint("balance >= 0", name="ck_player_balance_non_negative"),
    )

    op.create_table(
        "balance_ledger",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("reason", sa.String(length=16), nullable=False),
        sa.Column("match_id", sa.BigInteger(), nullable=True),
        sa.Column("ref_type", sa.String(length=32), nullable=True),
        sa.Column("ref_id", sa.BigInteger(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["player_steam_id"], ["players.steam_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["match_id"], ["matches.steam_match_id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_balance_ledger_idempotency_key"),
        sa.CheckConstraint(
            "reason IN ('win', 'draw', 'crown', 'clown', 'vote', 'starter', "
            "'sell', 'admin', 'case_open', 'upgrade_fee')",
            name="ck_balance_ledger_reason",
        ),
    )
    op.create_index(
        "ix_balance_ledger_player_steam_id", "balance_ledger", ["player_steam_id"]
    )

    # --- skins ---
    op.create_table(
        "skin_catalog",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("weapon_defindex", sa.Integer(), nullable=False),
        sa.Column("weapon_name", sa.String(length=64), nullable=False),
        sa.Column("paint_kit_id", sa.Integer(), nullable=False),
        sa.Column("display_name", sa.String(length=128), nullable=False),
        sa.Column("rarity", sa.String(length=32), nullable=False),
        sa.Column("tier", sa.Integer(), nullable=False),
        sa.Column("price", sa.BigInteger(), nullable=False),
        sa.Column("wear_prices", postgresql.JSONB(), nullable=False),
        sa.Column("image_url", sa.String(length=512), nullable=True),
        sa.Column("min_float", sa.Float(), nullable=False),
        sa.Column("max_float", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "weapon_defindex", "paint_kit_id", name="uq_skin_catalog_weapon_paintkit"
        ),
    )
    op.create_index("ix_skin_catalog_tier", "skin_catalog", ["tier"])

    op.create_table(
        "player_skin",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("catalog_id", sa.Integer(), nullable=False),
        sa.Column("wear", sa.Float(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=False),
        sa.Column("stattrak", sa.Boolean(), nullable=False),
        sa.Column("price", sa.BigInteger(), nullable=False),
        sa.Column("acquired_via", sa.String(length=16), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["player_steam_id"], ["players.steam_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["catalog_id"], ["skin_catalog.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("wear >= 0.0 AND wear <= 1.0", name="ck_player_skin_wear_range"),
        sa.CheckConstraint(
            "acquired_via IN ('case', 'upgrade', 'grant', 'starter')",
            name="ck_player_skin_acquired_via",
        ),
    )
    op.create_index("ix_player_skin_player_steam_id", "player_skin", ["player_steam_id"])

    op.create_table(
        "player_loadout",
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("weapon_defindex", sa.Integer(), nullable=False),
        sa.Column("player_skin_id", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["player_steam_id"], ["players.steam_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["player_skin_id"], ["player_skin.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("player_steam_id", "weapon_defindex"),
    )

    # --- gambling ---
    op.create_table(
        "skin_case",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("key", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("price", sa.BigInteger(), nullable=False),
        sa.Column("image_url", sa.String(length=512), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key", name="uq_skin_case_key"),
    )

    op.create_table(
        "skin_case_item",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("catalog_id", sa.Integer(), nullable=False),
        sa.Column("weight", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["skin_case.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["catalog_id"], ["skin_catalog.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "catalog_id", name="uq_skin_case_item_case_catalog"),
    )
    op.create_index("ix_skin_case_item_case_id", "skin_case_item", ["case_id"])

    op.create_table(
        "case_open",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("cost", sa.BigInteger(), nullable=False),
        sa.Column("granted_player_skin_id", sa.BigInteger(), nullable=True),
        sa.Column("server_seed", sa.String(length=64), nullable=False),
        sa.Column("nonce", sa.Integer(), nullable=False),
        sa.Column("seed_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["player_steam_id"], ["players.steam_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["case_id"], ["skin_case.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["granted_player_skin_id"], ["player_skin.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_case_open_player_steam_id", "case_open", ["player_steam_id"])

    op.create_table(
        "skin_upgrade_attempt",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("player_steam_id", sa.BigInteger(), nullable=False),
        sa.Column("stake_player_skin_id", sa.BigInteger(), nullable=True),
        sa.Column("target_catalog_id", sa.Integer(), nullable=False),
        sa.Column("fee", sa.BigInteger(), nullable=False),
        sa.Column("success_probability", sa.Float(), nullable=False),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("granted_player_skin_id", sa.BigInteger(), nullable=True),
        sa.Column("server_seed", sa.String(length=64), nullable=False),
        sa.Column("nonce", sa.Integer(), nullable=False),
        sa.Column("seed_hash", sa.String(length=64), nullable=False),
        sa.Column("roll", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["player_steam_id"], ["players.steam_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["stake_player_skin_id"], ["player_skin.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["target_catalog_id"], ["skin_catalog.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["granted_player_skin_id"], ["player_skin.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_skin_upgrade_attempt_player_steam_id",
        "skin_upgrade_attempt",
        ["player_steam_id"],
    )

    # --- award settlement ---
    op.create_table(
        "inhouse_award_settlement",
        sa.Column("match_id", sa.BigInteger(), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("crown_steam_id", sa.BigInteger(), nullable=True),
        sa.Column("clown_steam_id", sa.BigInteger(), nullable=True),
        sa.ForeignKeyConstraint(
            ["match_id"], ["matches.steam_match_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["crown_steam_id"], ["players.steam_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["clown_steam_id"], ["players.steam_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("match_id"),
    )


def downgrade() -> None:
    op.drop_table("inhouse_award_settlement")
    op.drop_index("ix_skin_upgrade_attempt_player_steam_id", table_name="skin_upgrade_attempt")
    op.drop_table("skin_upgrade_attempt")
    op.drop_index("ix_case_open_player_steam_id", table_name="case_open")
    op.drop_table("case_open")
    op.drop_index("ix_skin_case_item_case_id", table_name="skin_case_item")
    op.drop_table("skin_case_item")
    op.drop_table("skin_case")
    op.drop_table("player_loadout")
    op.drop_index("ix_player_skin_player_steam_id", table_name="player_skin")
    op.drop_table("player_skin")
    op.drop_index("ix_skin_catalog_tier", table_name="skin_catalog")
    op.drop_table("skin_catalog")
    op.drop_index("ix_balance_ledger_player_steam_id", table_name="balance_ledger")
    op.drop_table("balance_ledger")
    op.drop_table("player_balance")
