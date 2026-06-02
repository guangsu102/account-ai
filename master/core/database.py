"""数据库连接管理模块.

提供异步数据库会话管理，支持上下文管理器和依赖注入。
"""

import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, AsyncGenerator

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import text

from master.core.config import settings


class Base(DeclarativeBase):
    """SQLAlchemy 异步 ORM 基类."""

    pass


# 创建异步引擎 (连接池配置)
engine = create_async_engine(
    settings.database.async_url,
    echo=settings.debug,  # 仅在调试模式输出 SQL
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True,  # 连接前探测
    pool_recycle=3600,   # 1小时回收连接
)

# 异步会话工厂
async_session_maker = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,  # 避免事务外访问已过期对象
    autocommit=False,
    autoflush=False,
)


class DatabaseSession:
    """数据库会话管理类.

    支持依赖注入和上下文管理器两种使用方式。

    Examples:
        # 依赖注入方式 (推荐用于 FastAPI 路由)
        @app.get("/accounts")
        async def get_accounts(db: DatabaseSession):
            accounts = await db.execute(select(Account))
            return accounts.scalars().all()

        # 上下文管理器方式
        async with DatabaseSession() as db:
            account = await db.get(Account, 1)
    """

    def __init__(self) -> None:
        """初始化会话."""
        self._session: AsyncSession | None = None

    async def __aenter__(self) -> AsyncSession:
        """进入异步上下文管理器."""
        self._session = async_session_maker()
        return self._session

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """退出异步上下文管理器."""
        if self._session:
            if exc_type:
                await self._session.rollback()
            else:
                await self._session.commit()
            await self._session.close()

    async def execute(self, *args, **kwargs) -> Any:
        """执行数据库操作 (代理到 session.execute)."""
        if not self._session:
            raise RuntimeError("DatabaseSession not initialized. Use 'async with' or inject as dependency.")
        return await self._session.execute(*args, **kwargs)

    async def commit(self) -> None:
        """提交事务."""
        if self._session:
            await self._session.commit()

    async def rollback(self) -> None:
        """回滚事务."""
        if self._session:
            await self._session.rollback()


@asynccontextmanager
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """获取数据库会话的上下文管理器 (替代 DatabaseSession 类方式).

    Yields:
        AsyncSession: 数据库会话实例
    """
    async with async_session_maker() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_database() -> None:
    """初始化数据库 (执行 Alembic 迁移至最新版本).

    通过 Alembic 迁移管理替代 create_all，保证 schema 与迁移文件一致。
    如数据库不存在（首次启动），alembic upgrade 会自动创建全部表。
    """
    from alembic import command
    from alembic.config import Config

    # 1. 注册所有模型（确保 Base.metadata 包含全部表）
    import master.models  # noqa: F401

    # 2. 通过 Alembic 公开 API 执行迁移（不依赖 subprocess）
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database.async_url)
    try:
        await asyncio.to_thread(command.upgrade, alembic_cfg, "head")
    except Exception:
        if not await _is_public_schema_empty():
            raise

        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await asyncio.to_thread(command.stamp, alembic_cfg, "head")


async def _is_public_schema_empty() -> bool:
    """判断 public schema 是否没有业务表，用于干净库部署兜底."""
    query = text(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_type = 'BASE TABLE'
          AND table_name <> 'alembic_version'
        LIMIT 1
        """
    )
    async with engine.connect() as conn:
        result = await conn.execute(query)
        return result.first() is None


async def init_database_create_all() -> None:
    """直接通过 create_all 建表（仅用于测试/无迁移场景）。

    正式环境请使用 init_database()（Alembic 迁移方式）。
    """
    import master.models  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_database() -> None:
    """关闭数据库连接池."""
    await engine.dispose()
