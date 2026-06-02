"""Captcha solver providers — provider-specific implementations.

Each provider inherits from BaseCaptchaSolver and implements
_submit() and _poll_result() methods.
"""

import asyncio
import time
from abc import abstractmethod
from typing import TYPE_CHECKING, Any

import httpx

from worker.bot.captcha_types import (
    CaptchaConfig,
    CaptchaToken,
    CaptchaType,
    ProviderName,
)

if TYPE_CHECKING:
    from loguru import Logger

DEFAULT_LOGGER: Any = None  # filled at module level


class BaseCaptchaSolver:
    """打码平台抽象基类.

    所有打码平台适配器必须继承此类并实现 submit() 和 poll_result() 方法。
    """

    PROVIDER_NAME: str = "unknown"
    BASE_URL: str = ""

    def __init__(
        self,
        config: CaptchaConfig,
        *,
        logger: Any | None = None,
    ) -> None:
        """初始化打码平台适配器.

        Args:
            config: 验证码配置
            logger: 日志记录器
        """
        self.config = config
        self._log = logger or DEFAULT_LOGGER
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "BaseCaptchaSolver":
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0),
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    async def solve(self) -> CaptchaToken:
        """执行验证码识别.

        Returns:
            验证码 token 或识别结果

        Raises:
            TimeoutError: 超时未返回结果
            RuntimeError: 打码平台返回错误
        """
        if self.config.captcha_type == CaptchaType.IMAGE:
            captcha_id = await self._submit_image()
        else:
            captcha_id = await self._submit()

        self._log.info(
            f"[{self.PROVIDER_NAME}] Captcha submitted, id={captcha_id[:12]}..., "
            f"type={self.config.captcha_type}"
        )
        return await self._poll_until_done(captcha_id)

    @abstractmethod
    async def _submit(self) -> str:
        """向打码平台提交任务，返回任务 ID.

        Returns:
            任务 ID (用于后续轮询)
        """

    @abstractmethod
    async def _poll_result(self, captcha_id: str) -> CaptchaToken | None:
        """轮询打码平台获取结果.

        Args:
            captcha_id: 任务 ID

        Returns:
            token 字符串 (识别成功) 或 None (尚未完成)
            失败时抛出异常
        """

    async def _submit_image(self) -> str:
        """提交图片验证码任务（通用实现，子类可覆盖）。"""
        params = {
            "key": self.config.api_key,
            "method": "base64",
            "body": self.config.image_base64,
            "numeric": 4,
            "min_len": self.config.image_len,
            "max_len": self.config.image_len,
            "chars": self.config.image_chars,
            "json": 1,
        }
        resp = await self._client.get("http://2captcha.com/res.php", params=params)
        data = resp.json()
        if data.get("status") == 1:
            return str(data["request"])
        raise RuntimeError(f"Image captcha submit failed: {data.get('request')}")

    async def _poll_until_done(self, captcha_id: str) -> CaptchaToken:
        """轮询直到返回结果或超时."""
        start_time = time.monotonic()
        poll_count = 0

        while True:
            elapsed = time.monotonic() - start_time
            if elapsed >= self.config.timeout_seconds:
                raise TimeoutError(
                    f"Captcha solving timed out after {elapsed:.1f}s "
                    f"(provider={self.PROVIDER_NAME}, type={self.config.captcha_type})"
                )

            try:
                result = await self._poll_result(captcha_id)
                if result:
                    self._log.info(
                        f"[{self.PROVIDER_NAME}] Captcha solved in {elapsed:.1f}s "
                        f"(polls={poll_count})"
                    )
                    return result
            except Exception as exc:
                self._log.warning(f"[{self.PROVIDER_NAME}] Poll error (will retry): {exc}")

            poll_count += 1
            await asyncio.sleep(self.config.poll_interval_seconds)


# ── 2Captcha Implementation ───────────────────────────────────────────────────


class TwoCaptchaSolver(BaseCaptchaSolver):
    """2captcha.com 打码平台适配器.

    API 文档: https://2captcha.com/2captcha-api
    支持: Turnstile, reCAPTCHA, hCaptcha, Image
    """

    PROVIDER_NAME = "2captcha"
    BASE_URL = "http://2captcha.com"
    RES_URL = "http://2captcha.com/res.php"

    async def _submit(self) -> str:
        params = {
            "key": self.config.api_key,
            "method": self._get_method_name(),
            "sitekey": self.config.sitekey,
            "pageurl": self.config.page_url,
            "json": 1,
        }

        if self.config.captcha_type == CaptchaType.RECAPTCHA_V3:
            params["action"] = self.config.recaptcha_action or "verify"
            params["min_score"] = str(self.config.recaptcha_min_score)

        if self.config.proxy_url:
            params["proxy"] = self.config.proxy_url
            params["proxytype"] = "HTTP"

        resp = await self._client.get(self.RES_URL, params=params)
        data = resp.json()

        if data.get("status") == 1:
            return str(data["request"])

        error_code = data.get("request", "")
        raise RuntimeError(
            f"2Captcha submit failed: error={error_code} "
            f"(see https://2captcha.com/7-digits-error-codes)"
        )

    async def _poll_result(self, captcha_id: str) -> CaptchaToken | None:
        params = {
            "key": self.config.api_key,
            "action": "get",
            "id": captcha_id,
            "json": 1,
        }
        resp = await self._client.get(self.RES_URL, params=params)
        data = resp.json()

        if data.get("status") == 1:
            return str(data["request"])

        request_str = str(data.get("request", ""))
        if request_str in ("CAPCHA_NOT_READY", ""):
            return None

        raise RuntimeError(f"2Captcha poll error: {data}")

    def _get_method_name(self) -> str:
        type_map = {
            CaptchaType.TURNSTILE: "turnstile",
            CaptchaType.RECAPTCHA_V2: "userrecaptcha",
            CaptchaType.RECAPTCHA_V3: "userrecaptcha",
            CaptchaType.HCAPTCHA: "hcaptcha",
        }
        return type_map.get(self.config.captcha_type, "userrecaptcha")


# ── YesCaptcha Implementation ─────────────────────────────────────────────────


class YesCaptchaSolver(BaseCaptchaSolver):
    """yescaptcha.com 打码平台适配器.

    API 文档: https://yescaptcha.com/help/api/t urnstile-api
    """

    PROVIDER_NAME = "yescaptcha"
    BASE_URL = "https://api.yescaptcha.com"

    async def _submit(self) -> str:
        payload: dict[str, Any] = {
            "clientKey": self.config.api_key,
            "task": {
                "type": "TurnstileTaskProxyless",
                "websiteURL": self.config.page_url,
                "websiteKey": self.config.sitekey,
            },
        }

        resp = await self._client.post(
            f"{self.BASE_URL}/createTask",
            json=payload,
        )
        data = resp.json()

        if data.get("errorId") == 0:
            return str(data["taskId"])

        raise RuntimeError(f"YesCaptcha submit failed: {data.get('errorDescription')}")

    async def _poll_result(self, captcha_id: str) -> CaptchaToken | None:
        resp = await self._client.post(
            f"{self.BASE_URL}/getTaskResult",
            json={"clientKey": self.config.api_key, "taskId": captcha_id},
        )
        data = resp.json()

        status = data.get("status", "")
        if status == "ready":
            return data["solution"]["token"]

        if status == "processing":
            return None

        raise RuntimeError(f"YesCaptcha poll error: {data}")


# ── Anti-Captcha Implementation ───────────────────────────────────────────────


class AntiCaptchaSolver(BaseCaptchaSolver):
    """anti-captcha.com 打码平台适配器.

    API 文档: https://anticaptcha.com/apidocs
    """

    PROVIDER_NAME = "anti-captcha"
    BASE_URL = "https://api.anti-captcha.com"

    async def _submit(self) -> str:
        payload: dict[str, Any] = {
            "clientKey": self.config.api_key,
            "task": self._build_task_payload(),
        }

        resp = await self._client.post(
            f"{self.BASE_URL}/createTask",
            json=payload,
        )
        data = resp.json()

        if data.get("errorId") == 0:
            return str(data["taskId"])

        raise RuntimeError(
            f"AntiCaptcha submit failed: {data.get('errorDescription')}"
        )

    async def _poll_result(self, captcha_id: str) -> CaptchaToken | None:
        resp = await self._client.post(
            f"{self.BASE_URL}/getTaskResult",
            json={"clientKey": self.config.api_key, "taskId": captcha_id},
        )
        data = resp.json()

        status = data.get("status", "")
        if status == "ready":
            return data["solution"]["gRecaptchaResponse"]

        if status == "processing":
            return None

        raise RuntimeError(f"AntiCaptcha poll error: {data}")

    def _build_task_payload(self) -> dict[str, Any]:
        type_map = {
            CaptchaType.TURNSTILE: "TurnstileTask",
            CaptchaType.RECAPTCHA_V2: "NoCaptchaTask",
            CaptchaType.RECAPTCHA_V3: "RecaptchaV3TaskProxyless",
            CaptchaType.HCAPTCHA: "HCaptchaTask",
        }
        task_type = type_map.get(self.config.captcha_type, "NoCaptchaTask")

        payload: dict[str, Any] = {
            "type": task_type,
            "websiteURL": self.config.page_url,
            "websiteKey": self.config.sitekey,
        }

        if self.config.captcha_type == CaptchaType.RECAPTCHA_V3:
            payload["minScore"] = self.config.recaptcha_min_score
            payload["pageAction"] = self.config.recaptcha_action or "verify"

        return payload


# ── Registry & Factory ────────────────────────────────────────────────────────


_PROVIDER_REGISTRY: dict[str, type[BaseCaptchaSolver]] = {
    ProviderName.TWO_CAPTCHA: TwoCaptchaSolver,
    ProviderName.YES_CAPTCHA: YesCaptchaSolver,
    ProviderName.ANTI_CAPTCHA: AntiCaptchaSolver,
}


def create_solver(config: CaptchaConfig) -> BaseCaptchaSolver:
    """根据配置创建对应的打码平台适配器.

    Args:
        config: 验证码配置

    Returns:
        打码平台适配器实例

    Raises:
        ValueError: 不支持的 provider
    """
    provider = config.provider.lower()
    solver_cls = _PROVIDER_REGISTRY.get(provider)

    if not solver_cls:
        available = list(_PROVIDER_REGISTRY.keys())
        raise ValueError(
            f"Unsupported captcha provider: '{provider}'. "
            f"Available: {available}"
        )

    return solver_cls(config)
