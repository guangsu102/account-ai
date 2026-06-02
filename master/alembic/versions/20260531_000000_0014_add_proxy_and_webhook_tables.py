"""add proxy_pools and webhook_logs tables

Revision ID: 20260531_000000_0014
Revises: 0013_add_fingerprint_fields
Create Date: 2026-05-31

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '20260531_000000_0014'
down_revision = '0013_add_fingerprint_fields'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 创建代理池表
    op.create_table(
        'proxy_pools',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('url', sa.String(512), nullable=False),
        sa.Column('protocol', sa.String(16), nullable=False, server_default='socks5'),
        sa.Column('country', sa.String(2), nullable=True),
        sa.Column('region', sa.String(64), nullable=True),
        sa.Column('city', sa.String(64), nullable=True),
        sa.Column('is_active', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('last_check_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('success_rate', sa.Float(), nullable=False, server_default='1.0'),
        sa.Column('total_requests', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('success_requests', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('avg_response_time_ms', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('url'),
    )

    # 创建索引
    op.create_index('ix_proxy_pools_url', 'proxy_pools', ['url'], unique=True)
    op.create_index('ix_proxy_pools_country', 'proxy_pools', ['country'])
    op.create_index('ix_proxy_pools_is_active', 'proxy_pools', ['is_active'])
    op.create_index('ix_proxy_pools_country_region', 'proxy_pools', ['country', 'region'])
    op.create_index('ix_proxy_pools_active_success', 'proxy_pools', ['is_active', 'success_rate'])

    # 创建 webhook_logs 表
    op.create_table(
        'webhook_logs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('task_id', sa.Integer(), nullable=True),
        sa.Column('webhook_url', sa.String(512), nullable=True),
        sa.Column('status_code', sa.Integer(), nullable=True),
        sa.Column('success', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('retry_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['task_id'], ['task_logs.id'], ondelete='SET NULL'),
    )

    # 创建索引
    op.create_index('ix_webhook_logs_task_id', 'webhook_logs', ['task_id'])
    op.create_index('ix_webhook_logs_created_at', 'webhook_logs', ['created_at'])


def downgrade() -> None:
    op.drop_index('ix_webhook_logs_created_at', table_name='webhook_logs')
    op.drop_index('ix_webhook_logs_task_id', table_name='webhook_logs')
    op.drop_table('webhook_logs')

    op.drop_index('ix_proxy_pools_active_success', table_name='proxy_pools')
    op.drop_index('ix_proxy_pools_country_region', table_name='proxy_pools')
    op.drop_index('ix_proxy_pools_is_active', table_name='proxy_pools')
    op.drop_index('ix_proxy_pools_country', table_name='proxy_pools')
    op.drop_index('ix_proxy_pools_url', table_name='proxy_pools')
    op.drop_table('proxy_pools')
