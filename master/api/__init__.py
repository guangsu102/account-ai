from master.api.accounts import router as accounts_router
from master.api.admin import router as admin_router
from master.api.cards import router as cards_router
from master.api.callback import router as callback_router
from master.api.email_assets import router as email_assets_router
from master.api.monitor import router as monitor_router
from master.api.platforms import router as platforms_router
from master.api.pool import router as pool_router
from master.api.pool_checkout import router as pool_checkout_router
from master.api.pool_config import router as pool_config_router
from master.api.proxies import router as proxies_router
from master.api.tasks import router as tasks_router
from master.api.tasks_ops import router as tasks_ops_router

__all__ = [
    "accounts_router",
    "admin_router",
    "cards_router",
    "callback_router",
    "email_assets_router",
    "monitor_router",
    "platforms_router",
    "pool_router",
    "pool_checkout_router",
    "pool_config_router",
    "proxies_router",
    "tasks_router",
    "tasks_ops_router",
]
