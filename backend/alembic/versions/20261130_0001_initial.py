"""Initial schema.

Revision ID: 20261130_0001
Revises:
Create Date: 2026-11-30
"""

from alembic import op

from app.storage.schema import Base

revision = "20261130_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
