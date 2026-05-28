"""Gambling cases and their weighted drop tables.

Three cases exist (``djet`` / ``envy`` / ``nuqlear``), seeded from
config. A case has a ``price`` and a set of ``skin_case_item`` rows, each
a catalog skin with a relative ``weight``. Opening draws one item with
probability ``weight / sum(weights)``.

Prices and weights live in seed/config data, never hard-coded in
handlers — the open endpoint reads them from these rows at request time.
"""

from __future__ import annotations

from sqlalchemy import BigInteger, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SkinCase(Base):
    __tablename__ = "skin_case"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Stable slug: 'djet' | 'envy' | 'nuqlear'.
    key: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    price: Mapped[int] = mapped_column(BigInteger, nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(512), nullable=True)


class SkinCaseItem(Base):
    __tablename__ = "skin_case_item"
    __table_args__ = (
        UniqueConstraint("case_id", "catalog_id", name="uq_skin_case_item_case_catalog"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("skin_case.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    catalog_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("skin_catalog.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # Relative draw weight (must be > 0).
    weight: Mapped[int] = mapped_column(Integer, nullable=False)
