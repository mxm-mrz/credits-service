"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("balance", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("balance >= 0", name="balance_non_negative"),
    )

    op.create_table(
        "generations",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("cost", sa.Integer, nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'done', 'failed')", name="generation_status_valid"
        ),
    )
    op.create_index("ix_generations_user_id", "generations", ["user_id"])

    op.create_table(
        "operations",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("amount", sa.BigInteger, nullable=False),
        sa.Column("payment_id", sa.String(128), unique=True),
        sa.Column("generation_id", sa.Uuid, sa.ForeignKey("generations.id")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("kind IN ('topup', 'charge', 'refund')", name="operation_kind_valid"),
    )
    op.create_index("ix_operations_user_id_id", "operations", ["user_id", "id"])
    op.create_index(
        "uq_operations_generation_kind",
        "operations",
        ["generation_id", "kind"],
        unique=True,
        postgresql_where=sa.text("generation_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_table("operations")
    op.drop_table("generations")
    op.drop_table("users")
