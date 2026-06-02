"""add fingerprint fields to account pools

Revision ID: 0013_add_fingerprint_fields
Revises: 0012
Create Date: 2026-05-28 00:00:00.000000

方案A Phase 1：为 cursor_account_pools 和 windsurf_account_pools 新增设备指纹字段。
这些字段由 Worker 在注册时采集并回调上报，Checkout API 返回给渠道服务使用。
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0013_add_fingerprint_fields'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade():
    # === cursor_account_pools 新增指纹字段 ===
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_proxy_endpoint', sa.String(512), nullable=True, comment='注册时使用的代理端点')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_user_agent', sa.String(512), nullable=True, comment='注册时的浏览器 User-Agent')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_viewport', sa.String(32), nullable=True, comment='注册时的视口尺寸')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_screen_resolution', sa.String(32), nullable=True, comment='注册时的屏幕分辨率')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_timezone', sa.String(64), nullable=True, comment='注册时的时区')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_language', sa.String(16), nullable=True, comment='注册时的语言')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_platform', sa.String(32), nullable=True, comment='注册时的平台标识')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_webgl_vendor', sa.String(256), nullable=True, comment='注册时的 WebGL 厂商')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_webgl_renderer', sa.String(256), nullable=True, comment='注册时的 WebGL 渲染器')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_canvas_fingerprint', sa.String(64), nullable=True, comment='注册时的 Canvas 指纹')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_fonts', sa.String(2048), nullable=True, comment='注册时的字体列表（JSON）')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_plugins', sa.String(2048), nullable=True, comment='注册时的插件列表（JSON）')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_hardware_concurrency', sa.Integer, nullable=True, comment='注册时的 CPU 逻辑核心数')
    )
    op.add_column(
        'cursor_account_pools',
        sa.Column('registration_device_memory', sa.Integer, nullable=True, comment='注册时的设备内存（GB）')
    )

    # === windsurf_account_pools 新增指纹字段 ===
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_proxy_endpoint', sa.String(512), nullable=True, comment='注册时使用的代理端点')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_user_agent', sa.String(512), nullable=True, comment='注册时的浏览器 User-Agent')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_viewport', sa.String(32), nullable=True, comment='注册时的视口尺寸')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_screen_resolution', sa.String(32), nullable=True, comment='注册时的屏幕分辨率')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_timezone', sa.String(64), nullable=True, comment='注册时的时区')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_language', sa.String(16), nullable=True, comment='注册时的语言')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_platform', sa.String(32), nullable=True, comment='注册时的平台标识')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_webgl_vendor', sa.String(256), nullable=True, comment='注册时的 WebGL 厂商')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_webgl_renderer', sa.String(256), nullable=True, comment='注册时的 WebGL 渲染器')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_canvas_fingerprint', sa.String(64), nullable=True, comment='注册时的 Canvas 指纹')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_fonts', sa.String(2048), nullable=True, comment='注册时的字体列表（JSON）')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_plugins', sa.String(2048), nullable=True, comment='注册时的插件列表（JSON）')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_hardware_concurrency', sa.Integer, nullable=True, comment='注册时的 CPU 逻辑核心数')
    )
    op.add_column(
        'windsurf_account_pools',
        sa.Column('registration_device_memory', sa.Integer, nullable=True, comment='注册时的设备内存（GB）')
    )


def downgrade():
    # === cursor_account_pools 删除指纹字段 ===
    op.drop_column('cursor_account_pools', 'registration_device_memory')
    op.drop_column('cursor_account_pools', 'registration_hardware_concurrency')
    op.drop_column('cursor_account_pools', 'registration_plugins')
    op.drop_column('cursor_account_pools', 'registration_fonts')
    op.drop_column('cursor_account_pools', 'registration_canvas_fingerprint')
    op.drop_column('cursor_account_pools', 'registration_webgl_renderer')
    op.drop_column('cursor_account_pools', 'registration_webgl_vendor')
    op.drop_column('cursor_account_pools', 'registration_platform')
    op.drop_column('cursor_account_pools', 'registration_language')
    op.drop_column('cursor_account_pools', 'registration_timezone')
    op.drop_column('cursor_account_pools', 'registration_screen_resolution')
    op.drop_column('cursor_account_pools', 'registration_viewport')
    op.drop_column('cursor_account_pools', 'registration_user_agent')
    op.drop_column('cursor_account_pools', 'registration_proxy_endpoint')

    # === windsurf_account_pools 删除指纹字段 ===
    op.drop_column('windsurf_account_pools', 'registration_device_memory')
    op.drop_column('windsurf_account_pools', 'registration_hardware_concurrency')
    op.drop_column('windsurf_account_pools', 'registration_plugins')
    op.drop_column('windsurf_account_pools', 'registration_fonts')
    op.drop_column('windsurf_account_pools', 'registration_canvas_fingerprint')
    op.drop_column('windsurf_account_pools', 'registration_webgl_renderer')
    op.drop_column('windsurf_account_pools', 'registration_webgl_vendor')
    op.drop_column('windsurf_account_pools', 'registration_platform')
    op.drop_column('windsurf_account_pools', 'registration_language')
    op.drop_column('windsurf_account_pools', 'registration_timezone')
    op.drop_column('windsurf_account_pools', 'registration_screen_resolution')
    op.drop_column('windsurf_account_pools', 'registration_viewport')
    op.drop_column('windsurf_account_pools', 'registration_user_agent')
    op.drop_column('windsurf_account_pools', 'registration_proxy_endpoint')
