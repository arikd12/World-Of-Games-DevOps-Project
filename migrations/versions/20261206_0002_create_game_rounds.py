"""Persist active game rounds in MySQL.

Revision ID: 20261206_0002
Revises: 20261204_0001
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "20261206_0002"
down_revision = "20261204_0001"
branch_labels = None
depends_on = None


SCHEMA_NAME = "games"
TABLE_NAME = "game_rounds"


def upgrade():
    op.create_table(
        TABLE_NAME,
        sa.Column("round_id", sa.String(length=64), nullable=False),
        sa.Column("game", sa.String(length=16), nullable=False),
        sa.Column("difficulty", mysql.TINYINT(unsigned=True), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("state_json", mysql.JSON(), nullable=False),
        sa.Column("won", sa.Boolean(), nullable=True),
        sa.Column(
            "score_saved",
            sa.Boolean(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("score_after", mysql.BIGINT(unsigned=True), nullable=True),
        sa.Column("last_activity", mysql.BIGINT(unsigned=True), nullable=False),
        sa.PrimaryKeyConstraint("round_id", name="pk_game_rounds"),
        schema=SCHEMA_NAME,
    )
    op.create_index(
        "ix_game_rounds_last_activity",
        TABLE_NAME,
        ["last_activity"],
        schema=SCHEMA_NAME,
    )


def downgrade():
    op.drop_index(
        "ix_game_rounds_last_activity",
        table_name=TABLE_NAME,
        schema=SCHEMA_NAME,
    )
    op.drop_table(TABLE_NAME, schema=SCHEMA_NAME)
