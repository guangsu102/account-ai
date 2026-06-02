"""Worker Node - 容器入口点.

由 Master Node 通过 Docker SDK 动态拉起，每次运行执行单个注册任务。
所有配置通过环境变量注入，不落盘。
"""

import sys
from typing import Any

from pydantic import Field
from pydantic_settings import BaseSettings

from worker.utils.logging import setup_logging, log


class WorkerSettings(BaseSettings):
    """Worker 运行时配置 (从环境变量注入)."""

    model_config = {"extra": "ignore"}

    task_id: int = Field(default=0, description="任务 ID")
    email: str = Field(default="", description="注册邮箱")
    email_password: str = Field(default="", description="邮箱密码")
    platform_key: str = Field(default="cursor", description="平台标识 (cursor / windsurf)")
    proxy_url: str = Field(default="", description="代理 IP URL")
    email_asset_id: int = Field(default=0, description="关联的 EmailAsset 表主键")
    credit_card_id: int = Field(default=0, description="关联的 CreditCard 表主键")
    upgrade_strategy: str = Field(default="NONE", description="权益获取策略")
    promo_code: str = Field(default="", description="邀请码")
    mail_sender: str = Field(default="", description="验证码邮件发件人过滤")
    mail_keyword: str = Field(default="", description="验证码邮件关键词")
    task_secret: str = Field(default="", description="任务一次性密钥", validation_alias="TASK_SECRET")
    card_credential_url: str = Field(default="", description="一次性信用卡凭据接口", validation_alias="CARD_CREDENTIAL_URL")
    master_api_url: str = Field(default="http://host.docker.internal:8000", description="Master API 地址")
    api_key: str = Field(default="changeme", description="API 密钥")
    captcha_api_key: str = Field(default="", description="打码平台 API Key")
    captcha_provider: str = Field(default="2captcha", description="打码平台")
    machine_id: str = Field(default="", description="Cursor 设备标识", validation_alias="CURSOR_MACHINE_ID")


async def run_task(settings: WorkerSettings) -> None:
    from worker.bot.bot_loader import load_bot
    from worker.bot.models import BrowserProfile

    log.info(f"[Task {settings.task_id}] Starting registration task...")
    log.info(
        f"[Task {settings.task_id}] Email: {settings.email}, Platform: {settings.platform_key}, Upgrade: {settings.upgrade_strategy}"
    )
    if settings.machine_id:
        log.info(f"[Task {settings.task_id}] Machine ID: {settings.machine_id[:8]}...")
    if settings.promo_code:
        log.info(f"[Task {settings.task_id}] Promo Code: {settings.promo_code}")

    card_info = await _fetch_card_info(settings)

    profile = BrowserProfile(
        user_agent="",
        proxy_url=settings.proxy_url,
        mail_sender=settings.mail_sender,
        mail_keyword=settings.mail_keyword,
        promo_code=settings.promo_code,
        upgrade_strategy=settings.upgrade_strategy,
        extra={
            "email": settings.email,
            "email_password": settings.email_password,
            "card_number": card_info["card_number"],
            "card_expiry": card_info["card_expiry"],
            "card_cvv": card_info["card_cvv"],
            "card_billing_zip": card_info["card_billing_zip"],
            "cardholder_name": card_info.get("cardholder_name", ""),
            "billing_country": card_info.get("billing_country", ""),
            "card_bin": card_info.get("card_bin", ""),
            "last_four": card_info.get("last_four", ""),
        },
    )

    bot = load_bot(
        settings.platform_key,
        email=settings.email,
        password=settings.email_password,
        profile=profile,
        promo_code=settings.promo_code,
        captcha_api_key=settings.captcha_api_key,
        captcha_provider=settings.captcha_provider,
        machine_id=settings.machine_id,
        email_asset_id=settings.email_asset_id,
        credit_card_id=settings.credit_card_id,
        master_api_url=settings.master_api_url,
        api_key=settings.api_key,
        task_id=settings.task_id,
    )

    try:
        result = await bot.run()
        await _report_credentials(settings, result)
        log.info(f"[Task {settings.task_id}] Registration completed successfully.")
    except Exception as e:
        log.exception(f"[Task {settings.task_id}] Registration failed: {e}")
        await _report_failure(settings, str(e))
        raise


async def _report_credentials(settings: WorkerSettings, credentials: dict[str, Any]) -> None:
    await _append_task_result(
        settings,
        {
            "status": "SUCCESS",
            "sub_status": None,
            "credentials": credentials,
            "screenshot_base64": None,
            "error_message": None,
            "step_detail": "Token extracted successfully",
            "card_info": {
                "credit_card_id": settings.credit_card_id,
                "last_four": credentials.get("card_last_four", ""),
            }
            if settings.credit_card_id
            else None,
        },
    )


async def _report_failure(settings: WorkerSettings, error: str) -> None:
    await _append_task_result(
        settings,
        {
            "status": "FAILED",
            "sub_status": None,
            "credentials": None,
            "screenshot_base64": None,
            "error_message": error,
            "step_detail": None,
        },
    )


async def _append_task_result(settings: WorkerSettings, payload: dict[str, Any]) -> None:
    import httpx

    stream_url = f"{settings.master_api_url}/internal/task-results/consume"
    body = {
        "task_id": settings.task_id,
        "task_secret": settings.task_secret,
        "payload": payload,
    }
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            stream_url,
            json=body,
            headers={"X-Api-Key": settings.api_key},
        )
        resp.raise_for_status()


async def _fetch_card_info(settings: WorkerSettings) -> dict[str, Any]:
    import httpx

    if not settings.task_secret:
        log.warning(f"[Task {settings.task_id}] TASK_SECRET missing; card info unavailable")
        return {
            "card_number": "",
            "card_expiry": "",
            "card_cvv": "",
            "card_billing_zip": "",
        }

    endpoint = settings.card_credential_url or f"{settings.master_api_url}/internal/task/{settings.task_id}/card-credential"
    headers = {"X-Task-Secret": settings.task_secret}
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(endpoint, headers=headers)
        resp.raise_for_status()
        payload = resp.json()

    data = payload.get("data", payload)
    if not data:
        return {
            "card_number": "",
            "card_expiry": "",
            "card_cvv": "",
            "card_billing_zip": "",
        }

    exp_month = data.get("expiry_month", "")
    exp_year = data.get("expiry_year", "")
    return {
        "card_number": data.get("card_number", ""),
        "card_expiry": f"{exp_month}/{str(exp_year)[-2:]}" if exp_month and exp_year else "",
        "card_cvv": data.get("cvv", ""),
        "card_billing_zip": data.get("billing_zip", ""),
        "cardholder_name": data.get("cardholder_name", ""),
        "billing_country": data.get("billing_country", ""),
        "card_bin": data.get("card_bin", ""),
        "last_four": data.get("last_four", ""),
    }


def main() -> None:
    setup_logging(level="INFO")
    log.info("=" * 50)
    log.info("Worker Node Starting...")
    log.info("=" * 50)

    worker_settings = WorkerSettings()

    if not worker_settings.task_id:
        log.error("No task_id provided. Exiting.")
        sys.exit(1)

    log.info(f"Task ID: {worker_settings.task_id}")
    log.info(f"Email: {worker_settings.email}")
    log.info(f"Machine ID: {worker_settings.machine_id[:8]}..." if worker_settings.machine_id else "Machine ID: (not set)")

    try:
        import asyncio
        asyncio.run(run_task(worker_settings))
    except KeyboardInterrupt:
        log.warning("Task interrupted by user.")
        sys.exit(130)
    except Exception as e:
        log.exception(f"Task failed with error: {e}")
        sys.exit(1)

    log.info(f"Task {worker_settings.task_id} completed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
