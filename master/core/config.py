"""应用配置模块.

集中管理所有环境变量配置，使用 pydantic-settings 进行类型安全的环境变量读取。
每个子配置类独立设置 env_prefix，使其能直接从 .env 读取对应前缀的变量。
"""

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _pg_async_url(host: str, port: int, username: str, password: str, name: str) -> str:
    return f"postgresql+asyncpg://{username}:{password}@{host}:{port}/{name}"


def _pg_sync_url(host: str, port: int, username: str, password: str, name: str) -> str:
    return f"postgresql://{username}:{password}@{host}:{port}/{name}"


def _redis_url(host: str, port: int, password: str, db: int) -> str:
    auth = f":{password}@" if password else ""
    return f"redis://{auth}{host}:{port}/{db}"


class DatabaseSettings(BaseSettings):
    """数据库配置."""

    model_config = SettingsConfigDict(env_prefix="DATABASE_")

    host: str = Field(default="localhost", description="PostgreSQL 主机地址")
    port: int = Field(default=15432, description="PostgreSQL 端口")
    username: str = Field(default="postgres", description="数据库用户名")
    password: str = Field(default="postgres", description="数据库密码")
    name: str = Field(default="cursor_account", description="数据库名")

    @property
    def async_url(self) -> str:
        return _pg_async_url(self.host, self.port, self.username, self.password, self.name)

    @property
    def sync_url(self) -> str:
        return _pg_sync_url(self.host, self.port, self.username, self.password, self.name)


class RedisSettings(BaseSettings):
    """Redis 配置."""

    model_config = SettingsConfigDict(env_prefix="REDIS_")

    host: str = Field(default="localhost", description="Redis 主机地址")
    port: int = Field(default=16379, description="Redis 端口")
    password: str = Field(default="", description="Redis 密码")
    db: int = Field(default=0, description="Redis 数据库编号")

    @property
    def url(self) -> str:
        return _redis_url(self.host, self.port, self.password, self.db)


class DockerSettings(BaseSettings):
    """Docker 容器配置."""

    model_config = SettingsConfigDict(env_prefix="DOCKER_", populate_by_name=True)

    enabled: bool = Field(
        default=False,
        description="是否允许 Master 直接访问 Docker daemon",
        validation_alias=AliasChoices("DOCKER_ENABLED", "DOCKER_DAEMON_ENABLED"),
    )
    worker_image: str = Field(
        default="cursor-account-worker:latest",
        description="Worker 镜像名",
        validation_alias=AliasChoices("DOCKER_WORKER_IMAGE", "WORKER_IMAGE"),
    )
    network: str = Field(default="cursor_net", description="Docker 网络名")
    memory_limit: str = Field(default="2g", description="容器内存限制")
    cpu_limit: float = Field(default=1.0, description="容器 CPU 限制")


class CaptchaSettings(BaseSettings):
    """打码平台配置."""

    model_config = SettingsConfigDict(env_prefix="CAPTCHA_")

    provider: str = Field(default="2captcha", description="打码平台: 2captcha / yescaptcha")
    api_key: str = Field(default="", description="打码平台 API Key")


class IMAPSettings(BaseSettings):
    """IMAP 邮件接收配置."""

    model_config = SettingsConfigDict(env_prefix="IMAP_")

    timeout: int = Field(default=30, description="IMAP 连接超时(秒)")
    poll_interval: int = Field(default=15, description="邮件轮询间隔(秒)")
    max_retries: int = Field(default=3, description="最大重试次数")


class EncryptionSettings(BaseSettings):
    """加密配置."""

    model_config = SettingsConfigDict(env_prefix="ENCRYPTION_")

    key: str = Field(default="", description="Fernet 加密密钥 (44位 base64)")

    def require_key(self) -> str:
        if self.key:
            return self.key
        raise RuntimeError(
            "ENCRYPTION_KEY is required. Set a persistent Fernet key before starting the service."
        )

    @property
    def fernet(self) -> "Fernet":
        from cryptography.fernet import Fernet
        return Fernet(self.require_key().encode())


class EvomiSettings(BaseSettings):
    """Evomi 代理配置."""

    model_config = SettingsConfigDict(env_prefix="EVOMI_")

    customer_id: str = Field(default="", description="Evomi 客户 ID (如 customer-xxx)")
    password: str = Field(default="", description="Evomi 密码")
    enable_adblock: bool = Field(default=True, description="启用 Adblocking 过滤广告")
    default_country: str = Field(default="US", description="默认代理国家")


class Settings(BaseSettings):
    """应用全局配置.

    从 .env 加载顶级变量，子模块通过各自 env_prefix 加载带前缀的变量。
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # === 顶级应用配置 ===
    app_name: str = Field(default="Cursor Account System", description="应用名称")
    debug: bool = Field(default=False, description="调试模式")
    log_level: str = Field(default="INFO", description="日志级别")

    # === API 配置 (无前缀) ===
    api_host: str = Field(default="0.0.0.0", description="API 服务监听地址")
    api_port: int = Field(default=8000, description="API 服务监听端口")
    api_key: str = Field(default="", description="API 访问密钥")
    cors_origins: str = Field(default="", description="CORS 允许的源，逗号分隔")

    # === 方案A：渠道服务 ↔ 账号池内部认证 ===
    internal_secret: str = Field(
        default="",
        description="账号池 /internal/* 接口的内部调用密钥（X-Internal-Secret），渠道服务调用 checkout/checkin 时使用",
    )
    lease_ttl_seconds: int = Field(
        default=300,
        description="账号租约默认 TTL（秒）。渠道服务必须在该时间内完成 checkin，否则 zombie cleaner 自动归还",
    )

    @property
    def api_base_url(self) -> str:
        """构建 Master API 的基础地址 (供 Worker 回调使用)."""
        return f"http://{self.api_host}:{self.api_port}"

    # === 子模块配置 ===
    database: DatabaseSettings = Field(default_factory=DatabaseSettings)
    redis: RedisSettings = Field(default_factory=RedisSettings)
    docker: DockerSettings = Field(default_factory=DockerSettings)
    captcha: CaptchaSettings = Field(default_factory=CaptchaSettings)
    imap: IMAPSettings = Field(default_factory=IMAPSettings)
    encryption: EncryptionSettings = Field(default_factory=EncryptionSettings)
    evomi: EvomiSettings = Field(default_factory=EvomiSettings)

    # === 业务参数 ===
    task_timeout: int = Field(default=600, description="单任务最大执行时间(秒)")
    max_concurrent_workers: int = Field(default=10, description="最大并发 Worker 数量")
    risk_threshold: int = Field(default=3, description="风控熔断阈值")

    # === 渠道服务配置 ===
    channel_service_url: str = Field(
        default="http://localhost:9001",
        description="渠道服务地址（用于余额同步等 API 调用）",
    )


# 全局单例
settings = Settings()
