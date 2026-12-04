"""Create the shared score table.

Revision ID: 20261204_0001
Revises:
Create Date: 2026-12-04
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


revision = "20261204_0001"
down_revision = None
branch_labels = None
depends_on = None


SCHEMA_NAME = "games"
TABLE_NAME = "users_scores"


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table(TABLE_NAME, schema=SCHEMA_NAME):
        columns = {
            column["name"]
            for column in inspector.get_columns(TABLE_NAME, schema=SCHEMA_NAME)
        }
        primary_key = inspector.get_pk_constraint(
            TABLE_NAME, schema=SCHEMA_NAME
        ).get("constrained_columns")
        if not {"id", "score"}.issubset(columns) or primary_key != ["id"]:
            raise RuntimeError(
                f"Existing {SCHEMA_NAME}.{TABLE_NAME} table is incompatible."
            )
        return

    op.create_table(
        TABLE_NAME,
        sa.Column("id", mysql.INTEGER(unsigned=True), nullable=False),
        sa.Column(
            "score",
            mysql.BIGINT(unsigned=True),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users_scores"),
        schema=SCHEMA_NAME,
    )


def downgrade():
    op.drop_table(TABLE_NAME, schema=SCHEMA_NAME)
