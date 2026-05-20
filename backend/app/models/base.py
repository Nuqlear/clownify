"""SQLAlchemy declarative base.

Lives in its own module so individual model files can do
``from app.models.base import Base`` without circular-importing through
``app/models/__init__.py`` (which itself imports every model file).
"""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass
