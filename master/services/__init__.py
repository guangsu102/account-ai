"""业务逻辑服务模块."""
from master.services.card_circuit_breaker import (
    CardBINCircuitBreaker,
    CircuitBreakerResult,
    get_card_breaker,
)
from master.services.card_service import (
    CardService,
    CardAllocationResult,
    CardInventoryStatus,
    CardInfo,
    VirtualCardProvider,
    VirtualCardAPIError,
    get_card_provider,
    register_card_provider,
)
from master.services.cursor_pool_manager import (
    CursorPoolManager,
    NoAvailableAccountError,
    acquire_account_lock,
    AccountLock,
)
from master.services.cursor_token_scheduler import (
    start_scheduler as start_token_scheduler,
    stop_scheduler as stop_token_scheduler,
    run_token_scheduler_cycle,
)
from master.services.workflow_orchestrator import (
    WorkflowOrchestrator,
    TaskLaunchResult,
    TaskProgress,
    get_orchestrator,
)
from master.services.task_compensation import rollback_task_creation

# 方案A：导入适配器以触发 @register_pool_manager 装饰器
import master.services.pool_manager_adapters  # noqa: F401

# 方案A：导出统一接口
from master.services.base_pool_manager import (
    BasePoolManager,
    CheckoutContext,
    get_pool_manager,
    list_registered_platforms,
)

__all__ = [
    # Cursor 账号池管理
    "CursorPoolManager",
    "NoAvailableAccountError",
    "AccountLock",
    "acquire_account_lock",
    # Token 刷新调度器
    "start_token_scheduler",
    "stop_token_scheduler",
    "run_token_scheduler_cycle",
    # Phase 3: 工作流调度器
    "WorkflowOrchestrator",
    "TaskLaunchResult",
    "TaskProgress",
    "get_orchestrator",
    # 补偿工具
    "rollback_task_creation",
    # Phase 3: 信用卡
    "CardBINCircuitBreaker",
    "CircuitBreakerResult",
    "get_card_breaker",
    "CardService",
    "CardAllocationResult",
    "CardInventoryStatus",
    "CardInfo",
    "VirtualCardProvider",
    "VirtualCardAPIError",
    "get_card_provider",
    "register_card_provider",
    # 方案A：统一账号池接口
    "BasePoolManager",
    "CheckoutContext",
    "get_pool_manager",
    "list_registered_platforms",
]
