from typing import Any

from sqlalchemy import JSON, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class InningsSummary(Base):
    __tablename__ = "innings_summaries"

    match_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("matches.id", ondelete="CASCADE"),
        primary_key=True,
    )
    cycle: Mapped[int] = mapped_column(Integer, primary_key=True)
    innings: Mapped[int] = mapped_column(Integer, primary_key=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    highlights: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
