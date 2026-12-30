import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class MedicineReview(Base):
    __tablename__ = "medicine_reviews"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    brand_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("brands.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    rating: Mapped[Decimal] = mapped_column(Numeric(2, 1), nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    brand = relationship("Brand")
    user = relationship("User")

    __table_args__ = (
        UniqueConstraint("user_id", "brand_id", name="medicine_reviews_user_brand_uidx"),
        CheckConstraint(
            "rating >= 0.5 AND rating <= 5.0 AND mod((rating * 10)::int, 5) = 0",
            name="medicine_reviews_rating_half_star_check",
        ),
        CheckConstraint(
            "length(trim(comment)) >= 3",
            name="medicine_reviews_comment_min_len_check",
        ),
        Index("medicine_reviews_brand_created_idx", "brand_id", "created_at"),
        Index("medicine_reviews_user_created_idx", "user_id", "created_at"),
    )
