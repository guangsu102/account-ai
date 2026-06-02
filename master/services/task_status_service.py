"""任务状态流转服务。

状态机规则
==========

主状态集合
----------
- PENDING：已创建，等待初始化
- INIT：初始化中
- REGISTERING：注册执行中
- WAITING_CODE：等待验证码
- CODE_FAILED：验证码获取失败
- GETTING_PRO_OR_BINDING：权益获取 / 绑卡中
- SUCCESS：执行成功终态
- FAILED：执行失败终态
- CRASHED：执行崩溃终态

允许流转
--------
- PENDING -> INIT / FAILED / CRASHED
- INIT -> REGISTERING / FAILED / CRASHED
- REGISTERING -> WAITING_CODE / FAILED / CRASHED
- WAITING_CODE -> CODE_FAILED / GETTING_PRO_OR_BINDING / FAILED / CRASHED
- CODE_FAILED -> FAILED
- GETTING_PRO_OR_BINDING -> SUCCESS / FAILED / CRASHED
- SUCCESS / FAILED / CRASHED 为终态，禁止再转出

约束
----
- 状态值必须属于 `TaskStatus`
- 禁止跳阶段和回退到前置阶段
- `source` 等审计字段不得改变状态语义
"""

from __future__ import annotations

from fastapi import HTTPException, status

from master.models.enums import TaskStatus

# TaskLog 历史上可能写入过 QUEUED，但它不是正式状态机的一部分。
# 为了兼容旧数据/旧链路，回读时会把 QUEUED 归一为 PENDING。
TASK_STATUS_ALIASES: dict[str, str] = {
    "QUEUED": TaskStatus.PENDING.value,
}


def normalize_task_status(status: str | TaskStatus | None) -> str:
    """将任务状态归一为状态机支持的值。

    兼容历史脏数据或旧链路写入的非标准状态值。
    """
    if status is None:
        return TaskStatus.PENDING.value
    value = status.value if isinstance(status, TaskStatus) else str(status)
    return TASK_STATUS_ALIASES.get(value, value)


ALLOWED_TASK_STATUS_TRANSITIONS: dict[str, set[str]] = {
    TaskStatus.PENDING.value: {TaskStatus.INIT.value, TaskStatus.FAILED.value, TaskStatus.CRASHED.value},
    TaskStatus.INIT.value: {TaskStatus.REGISTERING.value, TaskStatus.FAILED.value, TaskStatus.CRASHED.value},
    TaskStatus.REGISTERING.value: {TaskStatus.RUNNING.value, TaskStatus.FAILED.value, TaskStatus.CRASHED.value},
    TaskStatus.RUNNING.value: {
        TaskStatus.WAITING_CODE.value,
        TaskStatus.CODE_FAILED.value,
        TaskStatus.GETTING_PRO_OR_BINDING.value,
        TaskStatus.FAILED.value,
        TaskStatus.CRASHED.value,
    },
    TaskStatus.WAITING_CODE.value: {
        TaskStatus.CODE_FAILED.value,
        TaskStatus.GETTING_PRO_OR_BINDING.value,
        TaskStatus.FAILED.value,
        TaskStatus.CRASHED.value,
    },
    TaskStatus.CODE_FAILED.value: {TaskStatus.FAILED.value},
    TaskStatus.GETTING_PRO_OR_BINDING.value: {
        TaskStatus.SUCCESS.value,
        TaskStatus.FAILED.value,
        TaskStatus.CRASHED.value,
    },
    TaskStatus.SUCCESS.value: set(),
    TaskStatus.FAILED.value: set(),
    TaskStatus.CRASHED.value: set(),
}


def validate_task_status_transition(current_status: str, next_status: str) -> None:
    """校验任务状态是否允许从当前状态流转到目标状态。"""
    current_status = normalize_task_status(current_status)
    next_status = normalize_task_status(next_status)

    if next_status not in TaskStatus._value2member_map_:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid task status: {next_status}",
        )

    allowed_next = ALLOWED_TASK_STATUS_TRANSITIONS.get(current_status, set())
    if next_status != current_status and next_status not in allowed_next:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Illegal task status transition: {current_status} -> {next_status}",
        )
