"""Docker Worker 调度器.

负责从 Master 节点通过 Docker SDK 动态拉起/销毁 Worker 容器。
每个容器运行一次注册任务，任务完成后容器自动销毁 (auto_remove=True)。

核心职责:
  - 生成 Cursor 设备标识 machine_id (secrets.token_hex(16))
  - 将 machine_id 通过环境变量传递给 Worker 容器
  - 管理容器生命周期 (启动、监控、销毁)
  - Token 刷新：启动 Worker 容器重新登录账号，提取新 Token
"""

from __future__ import annotations

import base64
import json
import secrets
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import docker
from docker.models.containers import Container

from master.core.config import settings


@dataclass
class WorkerEnv:
    """Worker 容器环境变量集合.

    通过 Docker SDK 的 environment 参数注入 Worker 容器。
    Phase 3 新增字段：platform_key / mail_sender / mail_keyword /
    promo_code / upgrade_strategy，支持一个 Worker 镜像动态适配所有平台。
    """

    task_id: int
    email: str
    email_password: str
    proxy_url: str
    machine_id: str
    master_api_url: str
    api_key: str
    captcha_api_key: str
    captcha_provider: str
    task_type: str = "REGISTER"  # REGISTER | REFRESH_TOKEN

    # ── Phase 3: 平台配置动态注入 ──────────────────────────────
    platform_key: str = "cursor"
    mail_sender: str = ""
    mail_keyword: str = ""
    promo_code: str = ""
    upgrade_strategy: str = "NONE"

    # ── Task 4: 资产关联 ID ──────────────────────────────────
    email_asset_id: int = 0  # 关联的 EmailAsset 表主键（TaskLog.email_asset_id）

    # ── Task 1 安全修复：信用卡不再通过 ENV 明文注入 ───────
    # Worker 仅接收 TASK_SECRET，启动后通过内部接口按需拉取一次性凭据。
    task_secret: str = ""
    card_credential_url: str = ""

    def to_dict(self) -> dict[str, str]:
        """转换为 Docker SDK 所需的环境变量字典."""
        result: dict[str, str] = {
            "TASK_ID": str(self.task_id),
            "EMAIL": self.email,
            "EMAIL_PASSWORD": self.email_password,
            "PROXY_URL": self.proxy_url,
            "CURSOR_MACHINE_ID": self.machine_id,
            "MASTER_API_URL": self.master_api_url,
            "API_KEY": self.api_key,
            "CAPTCHA_API_KEY": self.captcha_api_key,
            "CAPTCHA_PROVIDER": self.captcha_provider,
            "TASK_TYPE": self.task_type,
            # Phase 3: 平台配置
            "PLATFORM_KEY": self.platform_key,
            "MAIL_SENDER": self.mail_sender,
            "MAIL_KEYWORD": self.mail_keyword,
            "PROMO_CODE": self.promo_code,
            "UPGRADE_STRATEGY": self.upgrade_strategy,
            # Task 4: 资产关联
            "EMAIL_ASSET_ID": str(self.email_asset_id) if self.email_asset_id else "",
            # 安全修复：仅传递一次性任务密钥
            "TASK_SECRET": self.task_secret,
            "CARD_CREDENTIAL_URL": self.card_credential_url,
        }
        return result


# =============================================================================
# 刷新结果
# =============================================================================


@dataclass
class RefreshResult:
    """Token 刷新的结果数据。"""

    success: bool
    machine_id: str
    token_imported_at: datetime
    token_expires_at: datetime
    logs: str
    access_token: str | None = None


# =============================================================================
# DockerScheduler
# =============================================================================


class DockerScheduler:
    """Docker Worker 容器调度器.

    通过 Docker SDK 与宿主机 Docker daemon 通信，动态管理 Worker 容器的生命周期。

    Attributes:
        client: docker-py 客户端实例 (连接宿主机 Docker daemon)
        image: Worker 镜像名 (来自 settings.docker.worker_image)
    """

    def __init__(self) -> None:
        """初始化调度器，连接到宿主机 Docker daemon."""
        if not settings.docker.enabled:
            raise RuntimeError("Docker scheduler is disabled by configuration")
        self.client = docker.from_env()
        self.image = settings.docker.worker_image

    def _generate_machine_id(self) -> str:
        """生成 Cursor 设备标识.

        machine_id 是 CCS 协议的必需参数，格式为 32 位十六进制字符串。
        由 Master 在任务创建时统一生成，Worker 直接使用，无需读取 SQLite。

        Returns:
            32 字符十六进制字符串
        """
        return secrets.token_hex(16)

    def launch_worker(self, env: WorkerEnv) -> Container:
        """启动一个 Worker 容器执行注册任务.

        Args:
            env: 任务环境变量

        Returns:
            Container: Docker 容器对象
        """
        container = self.client.containers.run(
            image=self.image,
            environment=env.to_dict(),
            detach=True,
            auto_remove=True,
            labels={"app": settings.app_name, "role": "worker"},
            mem_limit=settings.docker.memory_limit,
            cpu_period=100000,
            cpu_quota=int(settings.docker.cpu_limit * 100000),
            network=settings.docker.network,
        )
        return container

    def launch_cursor_task(
        self,
        task_id: int,
        email: str,
        email_password: str,
        *,
        proxy_url: str = "",
        master_api_url: str = "http://host.docker.internal:8000",
        captcha_api_key: str = "",
        captcha_provider: str = "2captcha",
        # ── Phase 3: 平台配置动态注入 ────────────────────────────
        platform_key: str = "cursor",
        mail_sender: str = "",
        mail_keyword: str = "",
        promo_code: str = "",
        upgrade_strategy: str = "NONE",
        # ── Task 4: 资产关联 ─────────────────────────────────
        email_asset_id: int = 0,
        # ── Task 1 安全修复：一次性任务密钥 ───────────────────
        task_secret: str = "",
    ) -> tuple[Container, str]:
        """为 Cursor 注册任务启动 Worker 容器.

        Args:
            task_id: 数据库中的任务 ID
            email: 注册邮箱
            email_password: 邮箱密码 (IMAP 读取验证码用)
            proxy_url: 代理 URL
            master_api_url: Master API 地址
            captcha_api_key: 打码平台 API Key
            captcha_provider: 打码平台名称
            platform_key: 平台标识 (cursor / windsurf)
            mail_sender: 验证码邮件发件人过滤
            mail_keyword: 验证码邮件关键词
            promo_code: 邀请码
            upgrade_strategy: 权益获取策略
            email_asset_id: 关联的 EmailAsset 表主键
            task_secret: 一次性任务密钥（Worker 拉取信用卡凭据用）

        Returns:
            (Container 对象, machine_id) 元组
        """
        machine_id = self._generate_machine_id()

        env = WorkerEnv(
            task_id=task_id,
            email=email,
            email_password=email_password,
            proxy_url=proxy_url,
            machine_id=machine_id,
            master_api_url=master_api_url,
            api_key=settings.api_key,
            captcha_api_key=captcha_api_key,
            captcha_provider=captcha_provider,
            # Phase 3: 平台配置
            platform_key=platform_key,
            mail_sender=mail_sender,
            mail_keyword=mail_keyword,
            promo_code=promo_code,
            upgrade_strategy=upgrade_strategy,
            # Task 4: 资产关联
            email_asset_id=email_asset_id,
            # Task 1: 一次性密钥
            task_secret=task_secret,
        )

        container = self.launch_worker(env)
        return container, machine_id

    def refresh_cursor_token(
        self,
        account_id: int,
        email: str,
        password: str | None,
        *,
        proxy_url: str = "",
        master_api_url: str = "http://host.docker.internal:8000",
        captcha_api_key: str = "",
        captcha_provider: str = "2captcha",
        machine_id: str | None = None,
        timeout_seconds: int = 300,
    ) -> "RefreshResult | None":
        """为指定账号启动 Worker 容器执行 Token 刷新任务。

        Worker 容器完成刷新后，会将新的 access_token / machine_id 通过 API 上报给 Master。
        本方法等待容器完成并返回刷新结果。

        Args:
            account_id: 数据库账号 ID
            email: 账号邮箱
            password: 账号密码（用于重新登录，可为 None 使用已有 session）
            proxy_url: 代理 URL
            master_api_url: Master API 地址
            captcha_api_key: 打码平台 API Key
            captcha_provider: 打码平台名称
            machine_id: 已有 machine_id（可复用，不传则生成新的）
            timeout_seconds: 等待容器完成的最大超时（秒）

        Returns:
            RefreshResult（刷新后的 token 信息），失败返回 None
        """
        machine_id = machine_id or self._generate_machine_id()

        from master.models.cursor_account_pool import CursorAccountPool

        env = WorkerEnv(
            task_id=account_id,
            email=email,
            email_password=password or "",
            proxy_url=proxy_url,
            machine_id=machine_id,
            master_api_url=master_api_url,
            api_key=settings.api_key,
            captcha_api_key=captcha_api_key,
            captcha_provider=captcha_provider,
            task_type="REFRESH_TOKEN",
        )

        container = self.launch_worker(env)

        # 轮询容器状态，等待完成
        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            container.reload()
            if container.status == "exited":
                break
            time.sleep(2)

        # 读取容器日志（上报的新 token 信息）
        result = RefreshResult(
            success=container.attrs.get("State", {}).get("ExitCode", 1) == 0,
            machine_id=machine_id,
            token_imported_at=datetime.now(UTC),
            token_expires_at=datetime.now(UTC) + timedelta(hours=24),
            logs="",
        )
        try:
            logs = container.logs(stdout=True, stderr=True).decode("utf-8", errors="replace")
            result.logs = logs
            # 从日志中解析新 token（格式: REFRESH_SUCCESS:{json}）
            for line in logs.splitlines():
                if line.startswith("REFRESH_SUCCESS:"):
                    try:
                        data = json.loads(line[len("REFRESH_SUCCESS:") :])
                        result.machine_id = data.get("machine_id", machine_id)
                        result.access_token = data.get("access_token")
                        result.token_imported_at = datetime.fromisoformat(
                            data.get("imported_at", datetime.now(UTC).isoformat())
                        )
                        result.token_expires_at = result.token_imported_at + timedelta(hours=24)
                    except Exception:
                        pass
        except Exception:
            pass

        return result

    def stop_container(self, container_id: str) -> None:
        """强制停止并移除容器 (用于异常时紧急清理).

        Args:
            container_id: 容器 ID 或名称
        """
        try:
            container = self.client.containers.get(container_id)
            container.stop(timeout=5)
        except docker.errors.NotFound:
            pass

    def list_running_workers(self) -> list[dict[str, Any]]:
        """列出当前所有运行中的 Worker 容器.

        Returns:
            容器信息列表 [{id, name, status, labels}, ...]
        """
        containers = self.client.containers.list(
            filters={"label": f"app={settings.app_name}"},
        )
        return [
            {
                "id": c.id,
                "name": c.name,
                "status": c.status,
                "image": c.image.tags[0] if c.image.tags else c.image.short_id,
            }
            for c in containers
        ]


# 全局单例 (延迟初始化)
_scheduler: DockerScheduler | None = None


def get_scheduler() -> DockerScheduler:
    """获取 DockerScheduler 全局实例."""
    global _scheduler
    if _scheduler is None:
        _scheduler = DockerScheduler()
    return _scheduler


# 全局别名供便捷访问（保持惰性，不在导入时初始化 Docker 连接）
docker_scheduler: DockerScheduler | None = None
