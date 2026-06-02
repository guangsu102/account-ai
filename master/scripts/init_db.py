"""数据库初始化脚本.

仅首次运行时执行，创建所有数据表、生成加密密钥并写入平台种子数据。
运行方式: python -m master.scripts.init_db
"""

import asyncio

from loguru import logger

from master.core.database import init_database
from master.core.logging import setup_logging


SEED_PLATFORMS = [
    {
        "platform_key": "cursor",
        "name": "Cursor AI",
        "register_url": "https://www.cursor.com/signup",
        "captcha_type": "TURNSTILE",
        "upgrade_strategy": "PROMO_CODE",
        "mail_sender": "noreply@cursor.com",
        "mail_keyword": "verification code",
        "rpa_script_path": "worker/bot/plugins/cursor_bot.py",
        "extra_config": {"trial_days": 14},
    },
    {
        "platform_key": "windsurf",
        "name": "Windsurf AI",
        "register_url": "https://codeium.com/windsurf",
        "captcha_type": "NONE",
        "upgrade_strategy": "PROMO_CODE",
        "mail_sender": "no-reply@codeium.com",
        "mail_keyword": "verify",
        "rpa_script_path": "worker/bot/plugins/windsurf_bot.py",
        "extra_config": {"trial_days": 14},
    },
]


async def main() -> None:
    """执行数据库初始化."""
    setup_logging("INFO")
    logger.info("开始初始化数据库...")

    await init_database()
    logger.success("所有数据表创建完成。")

    logger.info("检查 ENCRYPTION_KEY 配置...")
    from master.core.config import settings
    from cryptography.fernet import Fernet

    key = settings.encryption.key
    if not key:
        new_key = Fernet.generate_key().decode()
        logger.warning(
            "ENCRYPTION_KEY 未配置，已生成密钥 (请保存到 .env 文件中):\n"
            f"  ENCRYPTION_KEY={new_key}\n"
            "WARNING: 重启应用后密钥会丢失，请立即配置到 .env 文件。"
        )
    else:
        logger.success("ENCRYPTION_KEY 已配置。")

    logger.info("写入平台种子数据...")
    await _seed_platforms()


async def _seed_platforms() -> None:
    """将平台种子数据写入数据库 (幂等 upsert)."""
    from master.core.database import async_session_maker
    from master.models import PlatformConfig
    from master.models.enums import PlatformStatus
    from sqlalchemy import select

    async with async_session_maker() as db:
        for seed in SEED_PLATFORMS:
            existing = (
                await db.execute(
                    select(PlatformConfig).where(
                        PlatformConfig.platform_key == seed["platform_key"]
                    )
                )
            ).scalar_one_or_none()

            if existing:
                logger.info(f"平台 '{seed['platform_key']}' 已存在，跳过。")
                continue

            db.add(PlatformConfig(**seed))
            logger.info(f"已写入平台: {seed['name']} ({seed['platform_key']})")

        await db.commit()
        logger.success("平台种子数据写入完成。")


if __name__ == "__main__":
    asyncio.run(main())
