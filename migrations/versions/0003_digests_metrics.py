"""digests, usage metrics, error log, heartbeats

Revision ID: c4d1e2f3a5b6
Revises: bbef676e0ac8
Create Date: 2026-12-07

"""

import datetime as dt
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import smartday.db.models

revision: str = "c4d1e2f3a5b6"
down_revision: str | Sequence[str] | None = "bbef676e0ac8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UTC = smartday.db.models.UTCDateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "error_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("at", UTC, nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("kind", sa.String(length=80), nullable=False),
        sa.Column("place", sa.String(length=80), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("error_events", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_error_events_at"), ["at"], unique=False)

    op.create_table(
        "heartbeats",
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("at", UTC, nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("name"),
    )
    op.create_table(
        "metrics",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("day", "name"),
    )
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("morning_at", sa.Time(), nullable=True))
        batch_op.add_column(sa.Column("evening_at", sa.Time(), nullable=True))
        batch_op.add_column(sa.Column("weekly_digest", sa.Boolean(), server_default=sa.true(), nullable=False))
        batch_op.add_column(sa.Column("next_morning_at", UTC, nullable=True))
        batch_op.add_column(sa.Column("next_evening_at", UTC, nullable=True))
        batch_op.add_column(sa.Column("next_weekly_at", UTC, nullable=True))
        batch_op.create_index(batch_op.f("ix_users_next_evening_at"), ["next_evening_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_users_next_morning_at"), ["next_morning_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_users_next_weekly_at"), ["next_weekly_at"], unique=False)

    # existing users get the same digest defaults as new ones
    users = sa.table("users", sa.column("morning_at", sa.Time()), sa.column("evening_at", sa.Time()))
    op.execute(users.update().values(morning_at=dt.time(8, 0), evening_at=dt.time(21, 0)))


def downgrade() -> None:
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_users_next_weekly_at"))
        batch_op.drop_index(batch_op.f("ix_users_next_morning_at"))
        batch_op.drop_index(batch_op.f("ix_users_next_evening_at"))
        for col in ("next_weekly_at", "next_evening_at", "next_morning_at", "weekly_digest", "evening_at", "morning_at"):
            batch_op.drop_column(col)
    op.drop_table("metrics")
    op.drop_table("heartbeats")
    with op.batch_alter_table("error_events", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_error_events_at"))
    op.drop_table("error_events")
