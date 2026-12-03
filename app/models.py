import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class GenerationStatus(str, enum.Enum):
    pending = "pending"
    done = "done"
    failed = "failed"


class OperationKind(str, enum.Enum):
    topup = "topup"
    charge = "charge"
    refund = "refund"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("balance >= 0", name="balance_non_negative"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    balance: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Generation(Base):
    __tablename__ = "generations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'done', 'failed')", name="generation_status_valid"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    # Цена фиксируется в момент списания: возвращаем именно её, даже если тариф поменяется.
    cost: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class Operation(Base):
    """Журнал движения кредитов (ledger). amount со знаком: +topup, -charge, +refund."""

    __tablename__ = "operations"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('topup', 'charge', 'refund')", name="operation_kind_valid"
        ),
        # На одну генерацию максимум одно списание и один возврат: защита от
        # двойного возврата на уровне БД, даже если в коде будет ошибка.
        Index(
            "uq_operations_generation_kind",
            "generation_id",
            "kind",
            unique=True,
            postgresql_where="generation_id IS NOT NULL",
        ),
        Index("ix_operations_user_id_id", "user_id", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # UNIQUE: идемпотентность пополнений. NULL у charge/refund уникальность не нарушает.
    payment_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    generation_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("generations.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
