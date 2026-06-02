"""任务全生命周期状态机调度器 (WorkflowOrchestrator).

核心职责：
  - 管理每个注册任务的全生命周期状态
  - 从 PlatformConfig 读取平台配置，生成 Worker 环境变量
  - 驱动 DockerScheduler 启动 Worker 容器
  - 通过回调接口接收 Worker 凭证上报，写入 Account + 平台账号池表
  - 根据 upgrade_strategy 分发权益获取流程

状态流转：
  PENDING → INIT → REGISTERING → WAITING_CODE → GETTING_PRO → SUCCESS / FAILED

Phase 3 新增：Task 2（权益策略分发与状态机串联）
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from loguru import logger as log

from master.core.config import settings
from master.core.docker_scheduler import DockerScheduler, WorkerEnv
from master.models import PlatformConfig, TaskLog
from master.models.enums import AccountLevel, AccountStatus, TaskStatus


# =============================================================================
# 数据结构
# =============================================================================


@dataclass
class TaskLaunchResult:
    """任务启动结果."""

    task_id: int
    container_id: str
    machine_id: str
    success: bool
    error: str | None = None


@dataclass
class TaskProgress:
    """任务当前进度."""

    task_id: int
    status: str
    sub_status: str | None
    step_detail: str | None
    started_at: datetime | None
    finished_at: datetime | None
    elapsed_seconds: float | None


# =============================================================================
# WorkflowOrchestrator
# =============================================================================


class WorkflowOrchestrator:
    """任务全生命周期状态机调度器.

    管理从 PENDING 到 SUCCESS / FAILED 的完整流程。

    使用示例:
        orchestrator = WorkflowOrchestrator()
        result = await orchestrator.start_task(task_id=123)
        print(f"Container {result.container_id} launched with machine_id {result.machine_id}")
    """

    def __init__(
        self,
        scheduler: DockerScheduler | None = None,
    ) -> None:
        """初始化调度器.

        Args:
            scheduler: Docker 调度器实例（默认使用全局单例）
        """
        self._scheduler = scheduler or DockerScheduler()

    async def start_task(
        self,
        task_id: int,
        platform_key: str,
        email: str,
        email_password: str,
        *,
        proxy_url: str = "",
        promo_code: str = "",
        upgrade_strategy: str = "NONE",
        mail_sender: str = "",
        mail_keyword: str = "",
        captcha_api_key: str = "",
        captcha_provider: str = "2captcha",
        credit_card_id: int | None = None,
    ) -> TaskLaunchResult:
        """启动注册任务.

        从 TaskLog 读取任务，查询 PlatformConfig 获取平台参数，
        生成 WorkerEnv 并启动 Docker 容器。

        Args:
            task_id: 任务 ID
            platform_key: 平台标识 (cursor / windsurf)
            email: 注册邮箱
            email_password: 邮箱密码 (IMAP 读取验证码)
            proxy_url: 代理 URL
            promo_code: 邀请码
            upgrade_strategy: 权益获取策略
            mail_sender: 验证码邮件发件人过滤
            mail_keyword: 验证码邮件关键词
            captcha_api_key: 打码平台 API Key
            captcha_provider: 打码平台名称
            credit_card_id: 分配的信用卡 ID

        Returns:
            TaskLaunchResult: 包含容器 ID 和 machine_id
        """
        try:
            # 生成 machine_id（仅 Cursor 需要）
            machine_id = self._scheduler._generate_machine_id()

            # 构建 WorkerEnv
            env = WorkerEnv(
                task_id=task_id,
                email=email,
                email_password=email_password,
                proxy_url=proxy_url,
                machine_id=machine_id,
                master_api_url=settings.api_base_url,
                api_key=settings.api_key,
                captcha_api_key=captcha_api_key,
                captcha_provider=captcha_provider,
                task_type="REGISTER",
                # Phase 3: 平台配置
                platform_key=platform_key,
                mail_sender=mail_sender,
                mail_keyword=mail_keyword,
                promo_code=promo_code,
                upgrade_strategy=upgrade_strategy,
            )

            # 启动容器
            container = self._scheduler.launch_worker(env)

            log.info(
                f"[Orchestrator] Task {task_id} started: "
                f"container={container.id[:12]}, machine_id={machine_id[:8]}..."
            )

            return TaskLaunchResult(
                task_id=task_id,
                container_id=container.id,
                machine_id=machine_id,
                success=True,
            )

        except Exception as exc:
            log.error(f"[Orchestrator] Failed to start task {task_id}: {exc}")
            return TaskLaunchResult(
                task_id=task_id,
                container_id="",
                machine_id="",
                success=False,
                error=str(exc),
            )

    async def refresh_token(
        self,
        account_id: int,
        platform_key: str,
        email: str,
        password: str | None = None,
        *,
        proxy_url: str = "",
        machine_id: str = "",
        captcha_api_key: str = "",
        captcha_provider: str = "2captcha",
    ) -> bool:
        """启动 Token 刷新任务.

        复用 Worker 容器执行登录流程，提取新的 access_token。
        仅 Cursor 需要此流程。

        Args:
            account_id: 账号 ID
            platform_key: 平台标识
            email: 账号邮箱
            password: 账号密码（用于重新登录）
            proxy_url: 代理 URL
            machine_id: 已有 machine_id（复用，不传则生成新的）
            captcha_api_key: 打码平台 API Key
            captcha_provider: 打码平台名称

        Returns:
            bool: 刷新是否成功
        """
        try:
            machine_id = machine_id or self._scheduler._generate_machine_id()

            env = WorkerEnv(
                task_id=account_id,
                email=email,
                email_password=password or "",
                proxy_url=proxy_url,
                machine_id=machine_id,
                master_api_url=settings.api_base_url,
                api_key=settings.api_key,
                captcha_api_key=captcha_api_key,
                captcha_provider=captcha_provider,
                task_type="REFRESH_TOKEN",
                platform_key=platform_key,
            )

            container = self._scheduler.launch_worker(env)
            log.info(
                f"[Orchestrator] Token refresh started: "
                f"account_id={account_id}, container={container.id[:12]}"
            )
            return True

        except Exception as exc:
            log.error(f"[Orchestrator] Token refresh failed: {exc}")
            return False

    def get_task_progress(
        self,
        task: TaskLog,
    ) -> TaskProgress:
        """获取任务当前进度.

        Args:
            task: TaskLog 实例

        Returns:
            TaskProgress: 任务进度信息
        """
        elapsed: float | None = None
        if task.started_at and task.finished_at:
            delta = task.finished_at - task.started_at
            elapsed = delta.total_seconds()
        elif task.started_at:
            delta = datetime.now(UTC) - task.started_at
            elapsed = delta.total_seconds()

        return TaskProgress(
            task_id=task.id,
            status=task.status,
            sub_status=getattr(task, "sub_status", None),
            step_detail=getattr(task, "step_detail", None),
            started_at=task.started_at,
            finished_at=task.finished_at,
            elapsed_seconds=elapsed,
        )

    def determine_upgrade_strategy(
        self,
        platform_config: PlatformConfig,
    ) -> str:
        """从 PlatformConfig 提取权益策略.

        Args:
            platform_config: 平台配置实例

        Returns:
            str: upgrade_strategy 值 (REQUIRE_CARD / PROMO_CODE / NONE)
        """
        return getattr(platform_config, "upgrade_strategy", "NONE")

    def __repr__(self) -> str:
        return f"<WorkflowOrchestrator(scheduler={self._scheduler})>"


# 全局单例
_orchestrator: WorkflowOrchestrator | None = None


def get_orchestrator() -> WorkflowOrchestrator:
    """获取 WorkflowOrchestrator 全局实例."""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = WorkflowOrchestrator()
    return _orchestrator