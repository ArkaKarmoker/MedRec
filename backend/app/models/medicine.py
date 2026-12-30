from datetime import datetime
from decimal import Decimal
from typing import Any

from pgvector.sqlalchemy import HALFVEC
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Manufacturer(Base):
    __tablename__ = "manufacturers"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    brands: Mapped[list["Brand"]] = relationship("Brand", back_populates="manufacturer")

    __table_args__ = (
        Index(
            "manufacturers_name_trgm_idx",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
    )


class Generic(Base):
    __tablename__ = "generics"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    therapeutic_class: Mapped[str] = mapped_column(Text, nullable=False, default="")
    indications: Mapped[str] = mapped_column(Text, nullable=False, default="")
    pharmacology: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dosage_administration: Mapped[str] = mapped_column(Text, nullable=False, default="")
    side_effects: Mapped[str] = mapped_column(Text, nullable=False, default="")
    interaction: Mapped[str] = mapped_column(Text, nullable=False, default="")
    contraindications: Mapped[str] = mapped_column(Text, nullable=False, default="")
    pregnancy_lactation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    precautions_warnings: Mapped[str] = mapped_column(Text, nullable=False, default="")
    special_populations: Mapped[str] = mapped_column(Text, nullable=False, default="")
    overdose_effects: Mapped[str] = mapped_column(Text, nullable=False, default="")
    storage_conditions: Mapped[str] = mapped_column(Text, nullable=False, default="")
    chemical_structure: Mapped[str] = mapped_column(Text, nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reconstitution: Mapped[str] = mapped_column(Text, nullable=False, default="")
    common_questions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    innovators_monograph: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, server_default="[]"
    )
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(therapeutic_class, '')), 'B') || "
            "setweight(to_tsvector('english', coalesce(indications, '')), 'C') || "
            "setweight(to_tsvector('english', coalesce(side_effects, '') || ' ' || coalesce(interaction, '')), 'D')",
            persisted=True,
        ),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    brands: Mapped[list["Brand"]] = relationship("Brand", back_populates="generic")
    chunks: Mapped[list["ClinicalChunk"]] = relationship(
        "ClinicalChunk", back_populates="generic", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("generics_search_vector_idx", "search_vector", postgresql_using="gin"),
        Index(
            "generics_name_trgm_idx",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
    )


class Brand(Base):
    __tablename__ = "brands"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    medex_url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    strength: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dosage_form: Mapped[str] = mapped_column(Text, nullable=False, default="")
    medicine_type: Mapped[str] = mapped_column(Text, nullable=False, default="Allopathic")
    generic_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("generics.id", ondelete="RESTRICT"), nullable=False
    )
    manufacturer_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("manufacturers.id", ondelete="RESTRICT"), nullable=False
    )
    unit_price_bdt: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    unit_price_raw: Mapped[str] = mapped_column(Text, nullable=False, default="")
    strip_price_bdt: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), nullable=True)
    strip_price_raw: Mapped[str] = mapped_column(Text, nullable=False, default="")
    pack_size_info: Mapped[str] = mapped_column(Text, nullable=False, default="")
    pack_image_url: Mapped[str] = mapped_column(Text, nullable=False, default="")
    alternate_brands: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('english', coalesce(name, '')), 'A') || "
            "setweight(to_tsvector('english', coalesce(strength, '') || ' ' || coalesce(dosage_form, '')), 'B')",
            persisted=True,
        ),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    generic: Mapped[Generic] = relationship("Generic", back_populates="brands")
    manufacturer: Mapped[Manufacturer] = relationship("Manufacturer", back_populates="brands")

    __table_args__ = (
        CheckConstraint(
            "medicine_type IN ('Allopathic', 'Herbal', 'Unani', 'Ayurvedic', 'Other')",
            name="brands_medicine_type_check",
        ),
        Index("brands_generic_id_idx", "generic_id"),
        Index("brands_manufacturer_id_idx", "manufacturer_id"),
        Index("brands_generic_price_idx", "generic_id", "unit_price_bdt"),
        Index("brands_search_vector_idx", "search_vector", postgresql_using="gin"),
        Index(
            "brands_name_trgm_idx",
            "name",
            postgresql_using="gin",
            postgresql_ops={"name": "gin_trgm_ops"},
        ),
    )


class ClinicalChunk(Base):
    __tablename__ = "clinical_chunks"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    generic_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("generics.id", ondelete="CASCADE"), nullable=False
    )
    section: Mapped[str] = mapped_column(Text, nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(content, ''))", persisted=True),
    )
    embedding: Mapped[list[float] | None] = mapped_column(HALFVEC(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    generic: Mapped[Generic] = relationship("Generic", back_populates="chunks")

    __table_args__ = (
        UniqueConstraint(
            "generic_id", "section", "chunk_index", name="clinical_chunks_generic_section_uidx"
        ),
        Index("clinical_chunks_generic_id_idx", "generic_id"),
        Index("clinical_chunks_search_vector_idx", "search_vector", postgresql_using="gin"),
        Index(
            "clinical_chunks_embedding_hnsw_idx",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "halfvec_cosine_ops"},
        ),
    )
