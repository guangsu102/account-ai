"""Worker 日志配置模块.

Worker 节点专用日志配置，通过环境变量控制日志级别。
"""

import os
import sys
from loguru import logger


def setup_logging(level: str | None = None) -> None:
    """配置 Worker 日志系统.

    Args:
        level: 日志级别，默认从环境变量 LOG_LEVEL 读取
    """
    _level = level or os.getenv("LOG_LEVEL", "INFO")

    # 移除默认处理器
    logger.remove()

    # 统一输出到 stdout (容器日志收集)
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
               "<level>{message}</level>",
        level=_level,
        colorize=True,
        backtrace=True,
        diagnose=True,
    )


# 预配置的日志记录器
log = logger
