"""容器调度执行层.

将 Docker 容器启动能力从业务编排层中抽离，便于后续替换为独立受限服务。
当前实现仍然复用 DockerScheduler，但调用入口已集中到本模块。
"""

from __future__ import annotations

from master.core.docker_scheduler import DockerScheduler, RefreshResult, WorkerEnv


async def dispatch_register_task(
    *,
    task_id: int,
    email: str,
    email_password: str,
    proxy_url: str,
    machine_id: str,
    master_api_url: str,
    api_key: str,
    captcha_api_key: str,
    captcha_provider: str,
    platform_key: str,
    mail_sender: str,
    mail_keyword: str,
    promo_code: str,
    upgrade_strategy: str,
    email_asset_id: int,
    credit_card_json: str = "",
    task_secret: str = "",
) -> str:
    """启动注册任务容器并返回 container_id."""
    scheduler = DockerScheduler()
    env = WorkerEnv(
        task_id=task_id,
        email=email,
        email_password=email_password,
        proxy_url=proxy_url,
        machine_id=machine_id,
        master_api_url=master_api_url,
        api_key=api_key,
        captcha_api_key=captcha_api_key,
        captcha_provider=captcha_provider,
        task_type="REGISTER",
        platform_key=platform_key,
        mail_sender=mail_sender,
        mail_keyword=mail_keyword,
        promo_code=promo_code,
        upgrade_strategy=upgrade_strategy,
        email_asset_id=email_asset_id,
        task_secret=task_secret,
    )
    container = scheduler.launch_worker(env)
    return container.id


async def dispatch_refresh_task(
    *,
    account_id: int,
    email: str,
    password: str,
    proxy_url: str,
    master_api_url: str,
    captcha_api_key: str,
    captcha_provider: str,
    machine_id: str,
    timeout_seconds: int = 300,
) -> RefreshResult:
    """启动刷新任务容器并返回结果。"""
    scheduler = DockerScheduler()
    return scheduler.refresh_cursor_token(
        account_id=account_id,
        email=email,
        password=password,
        proxy_url=proxy_url,
        master_api_url=master_api_url,
        captcha_api_key=captcha_api_key,
        captcha_provider=captcha_provider,
        machine_id=machine_id,
        timeout_seconds=timeout_seconds,
    )
