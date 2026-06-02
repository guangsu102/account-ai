"""initial migration: 创建全部数据表

Revision ID: 0001
Revises:
Create Date: 2025-01-01 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ============================================================
    # platform_configs
    # ============================================================
    op.create_table(
        "platform_configs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform_key", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("register_url", sa.String(length=512), nullable=False),
        sa.Column("captcha_type", sa.String(length=32), nullable=False),
        sa.Column("upgrade_strategy", sa.String(length=32), nullable=False),
        sa.Column("captcha_api_key", sa.String(length=256), nullable=True),
        sa.Column("mail_sender", sa.String(length=256), nullable=True),
        sa.Column("mail_keyword", sa.String(length=256), nullable=True),
        sa.Column("promo_code", sa.String(length=128), nullable=True),
        sa.Column("rpa_script_path", sa.String(length=256), nullable=True),
        sa.Column("extra_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_platform_configs_platform_key", "platform_configs", ["platform_key"], unique=True)
    op.create_index("ix_platform_configs_status", "platform_configs", ["status"])

    # ============================================================
    # credit_cards
    # ============================================================
    op.create_table(
        "credit_cards",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("card_number_encrypted", sa.Text(), nullable=False),
        sa.Column("card_bin", sa.String(length=8), nullable=False),
        sa.Column("last_four", sa.String(length=4), nullable=False),
        sa.Column("expiry_month", sa.Integer(), nullable=False),
        sa.Column("expiry_year", sa.Integer(), nullable=False),
        sa.Column("cvv_encrypted", sa.Text(), nullable=False),
        sa.Column("cardholder_name", sa.String(length=255), nullable=False),
        sa.Column("billing_zip", sa.String(length=20), nullable=False),
        sa.Column("billing_country", sa.String(length=2), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("fail_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_fail_at", sa.DateTime(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("external_id", sa.String(length=255), nullable=True),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_credit_cards_card_bin", "credit_cards", ["card_bin"])
    op.create_index("ix_credit_cards_card_bin_status", "credit_cards", ["card_bin", "status"])
    op.create_index("ix_credit_cards_status_expires", "credit_cards", ["status", "expires_at"])

    # ============================================================
    # email_assets
    # ============================================================
    op.create_table(
        "email_assets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("email_password_encrypted", sa.String(length=512), nullable=False),
        sa.Column("imap_host", sa.String(length=255), nullable=False),
        sa.Column("imap_port", sa.Integer(), nullable=False, server_default="993"),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("fail_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_email_assets_email", "email_assets", ["email"], unique=True)
    op.create_index("ix_email_assets_status_id", "email_assets", ["status", "id"])

    # ============================================================
    # accounts
    # ============================================================
    op.create_table(
        "accounts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_encrypted", sa.Text(), nullable=False),
        sa.Column("account_level", sa.String(length=32), nullable=False),
        sa.Column("session_cookies", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("local_storage", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("trial_end_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("credit_card_id", sa.Integer(), nullable=True),
        sa.Column("task_log_id", sa.Integer(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_to", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["platform_id"], ["platform_configs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["credit_card_id"], ["credit_cards.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_accounts_email", "accounts", ["email"])
    op.create_index("ix_accounts_status", "accounts", ["status"])
    op.create_index("ix_accounts_platform_id", "accounts", ["platform_id"])
    op.create_index("ix_accounts_credit_card_id", "accounts", ["credit_card_id"], unique=True)

    # ============================================================
    # task_logs（必须在 accounts 之后创建，因 accounts.task_log_id FK 依赖它）
    # ============================================================
    op.create_table(
        "task_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("email_asset_id", sa.Integer(), nullable=True),
        sa.Column("credit_card_id", sa.Integer(), nullable=True),
        sa.Column("creation_ip", sa.String(length=64), nullable=True),
        sa.Column("proxy_country", sa.String(length=2), nullable=True),
        sa.Column("account_id", sa.Integer(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("screenshot_base64", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("webhook_url", sa.String(length=512), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["platform_id"], ["platform_configs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["email_asset_id"], ["email_assets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["credit_card_id"], ["credit_cards.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_task_logs_platform_id", "task_logs", ["platform_id"])
    op.create_index("ix_task_logs_status_started_at", "task_logs", ["status", "started_at"])
    op.create_index("ix_task_logs_email_asset_id", "task_logs", ["email_asset_id"])
    op.create_index("ix_task_logs_credit_card_id", "task_logs", ["credit_card_id"])
    op.create_foreign_key(
        "fk_accounts_task_log_id_task_logs",
        "accounts",
        "task_logs",
        ["task_log_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    # ============================================================
    # cursor_account_pools
    # ============================================================
    op.create_table(
        "cursor_account_pools",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("machine_id", sa.String(length=64), nullable=False),
        sa.Column("token_imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("health_score", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("credit_remaining", sa.Integer(), nullable=False, server_default="150"),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rate_limit_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cursor_pools_account_id", "cursor_account_pools", ["account_id"], unique=True)
    op.create_index("ix_cursor_pools_machine_id", "cursor_account_pools", ["machine_id"], unique=True)
    op.create_index("ix_cursor_pools_health_last_used", "cursor_account_pools", ["health_score", "last_used_at"])
    op.create_index("ix_cursor_pools_token_expires", "cursor_account_pools", ["token_expires_at"])
    op.create_index("ix_cursor_pools_rate_limit", "cursor_account_pools", ["rate_limit_until"])

    # ============================================================
    # windsurf_account_pools
    # ============================================================
    op.create_table(
        "windsurf_account_pools",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("account_id", sa.Integer(), nullable=False),
        sa.Column("health_score", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_windsurf_pools_account_id", "windsurf_account_pools", ["account_id"], unique=True)
    op.create_index("ix_windsurf_pools_health_last_used", "windsurf_account_pools", ["health_score", "last_used_at"])


def downgrade() -> None:
    op.drop_table("windsurf_account_pools")
    op.drop_table("cursor_account_pools")
    op.drop_table("task_logs")
    op.drop_table("accounts")
    op.drop_table("email_assets")
    op.drop_table("credit_cards")
    op.drop_table("platform_configs")
