"""日志配置模块.

统一使用 loguru 进行日志管理，禁止使用原生 logging 或 print。
"""

import sys
from loguru import logger


def setup_logging(level: str = "INFO") -> None:
    """配置 loguru 日志系统.

    Args:
        level: 日志级别，默认 INFO
    """
    # 移除默认处理器
    logger.remove()

    # 配置标准输出格式
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
               "<level>{message}</level>",
        level=level,
        colorize=True,
        backtrace=True,
        diagnose=True,
    )

    # 配置错误输出到 stderr
    logger.add(
        sys.stderr,
        format="<red>{time:YYYY-MM-DD HH:mm:ss}</red> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
               "<level>{message}</level>",
        level="ERROR",
        colorize=True,
    )


# 预配置的日志记录器
log = logger
