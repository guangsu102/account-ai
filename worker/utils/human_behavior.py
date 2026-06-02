"""行为仿生引擎 (Human Behavior Engine).

提供拟人化操作能力，模拟真人打字、移动鼠标、点击等行为，
有效规避平台基于时序特征的风控检测。

核心能力:
- human_type: 带随机延迟和错误退格的拟人化键盘输入
- move_mouse: 基于贝塞尔曲线的非线性鼠标轨迹
- human_click: 带预热移动和随机延迟的自然点击
- scroll: 模拟人类滚轮行为
"""

from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from loguru import logger as _log

if TYPE_CHECKING:
    from playwright.async_api import Keyboard, Mouse, Page

DEFAULT_LOGGER = _log

# ── 全局配置常量 ─────────────────────────────────────────────


@dataclass
class TypeConfig:
    """键盘输入配置参数."""

    min_key_delay_ms: int = 50
    max_key_delay_ms: int = 200
    min_word_delay_ms: int = 150
    max_word_delay_ms: int = 600
    error_probability: float = 0.02
    correction_delay_ms: tuple[int, int] = (100, 300)
    error_keys: tuple[str, ...] = ("a", "e", "i", "o", "s", "n", "t")
    shift_key_probability: float = 0.1


@dataclass
class MoveConfig:
    """鼠标移动配置参数."""

    min_duration_ms: int = 300
    max_duration_ms: int = 1200
    min_steps: int = 8
    max_steps: int = 40
    overshoot_probability: float = 0.15
    overshoot_distance: int = 30
    wobble_probability: float = 0.3
    wobble_amplitude: int = 15


@dataclass
class ClickConfig:
    """点击操作配置参数."""

    pre_move: bool = True
    pre_move_min_ms: int = 200
    pre_move_max_ms: int = 800
    click_delay_ms: tuple[int, int] = (50, 200)
    double_click_probability: float = 0.05
    button: str = "left"


@dataclass
class ScrollConfig:
    """滚轮操作配置参数."""

    min_distance: int = 50
    max_distance: int = 300
    min_steps: int = 2
    max_steps: int = 8
    step_delay_ms: tuple[int, int] = (20, 80)


# ── 核心仿生类 ───────────────────────────────────────────────


class HumanBehavior:
    """拟人化行为引擎.

    所有操作均模拟真人的不精确性和随机性，不可预测但合乎人类行为模式。

    Attributes:
        _page: Playwright Page 对象
        _log: 日志记录器
        _type_cfg: 键盘输入配置
        _move_cfg: 鼠标移动配置
        _click_cfg: 点击配置
        _scroll_cfg: 滚轮配置
    """

    def __init__(
        self,
        page: "Page",
        *,
        type_cfg: TypeConfig | None = None,
        move_cfg: MoveConfig | None = None,
        click_cfg: ClickConfig | None = None,
        scroll_cfg: ScrollConfig | None = None,
        logger: Any | None = None,
    ) -> None:
        """初始化仿生引擎.

        Args:
            page: Playwright Page 对象
            type_cfg: 键盘输入配置
            move_cfg: 鼠标移动配置
            click_cfg: 点击配置
            scroll_cfg: 滚轮配置
            logger: 日志记录器
        """
        self._page = page
        self._log = logger or DEFAULT_LOGGER
        self._type_cfg = type_cfg or TypeConfig()
        self._move_cfg = move_cfg or MoveConfig()
        self._click_cfg = click_cfg or ClickConfig()
        self._scroll_cfg = scroll_cfg or ScrollConfig()
        self._last_position: tuple[int, int] = (0, 0)

    # ── 键盘输入 ──────────────────────────────────────────────

    async def type(
        self,
        text: str,
        delay_ms: int | None = None,
        clear_first: bool = False,
    ) -> None:
        """拟人化键盘输入.

        每个字符之间添加 50-200ms 随机延迟，字与字之间添加较长停顿。
        随机触发错误退格模拟纠正行为，提升真实感。

        Args:
            text: 要输入的文本
            delay_ms: 可选，强制所有字符统一延迟 (ms)，覆盖随机行为
            clear_first: 是否在输入前清空目标字段
        """
        if clear_first:
            await self._page.keyboard.press("Control+A")
            await asyncio.sleep(0.1)
            await self._page.keyboard.press("Backspace")
            await asyncio.sleep(0.15)

        if delay_ms is not None:
            await self._page.keyboard.type(text, delay=delay_ms)
            return

        cfg = self._type_cfg
        words = text.split(" ")
        keyboard = self._page.keyboard

        for word_idx, word in enumerate(words):
            for char_idx, char in enumerate(word):
                if self._is_error_triggered(cfg):
                    await self._do_backspace_correction(keyboard, char, cfg)

                await self._type_single_key(keyboard, char, cfg)

                if char_idx < len(word) - 1:
                    await asyncio.sleep(self._random_ms(cfg.min_key_delay_ms, cfg.max_key_delay_ms))

            if word_idx < len(words) - 1:
                await asyncio.sleep(self._random_ms(cfg.min_word_delay_ms, cfg.max_word_delay_ms))
                await keyboard.press("Space")
                await asyncio.sleep(self._random_ms(cfg.min_key_delay_ms, cfg.max_key_delay_ms))

        self._log.debug(f"[HumanBehavior] Typed text: {text[:30]}***")

    async def _type_single_key(self, keyboard: "Keyboard", char: str, cfg: TypeConfig) -> None:
        """输入单个字符，处理大小写."""
        needs_shift = char.isupper() or char in '!@#$%^&*()_+{}|:"<>?~'

        if needs_shift and random.random() < cfg.shift_key_probability:
            await keyboard.down("Shift")
            await asyncio.sleep(self._random_ms(5, 20))
            await keyboard.press(char)
            await keyboard.up("Shift")
        elif needs_shift:
            async with keyboard.down("Shift"):
                await asyncio.sleep(self._random_ms(5, 20))
                await keyboard.press(char)
        else:
            await keyboard.press(char)

        await asyncio.sleep(self._random_ms(5, 25))

    async def _do_backspace_correction(self, keyboard: "Keyboard", char: str, cfg: TypeConfig) -> None:
        """模拟打字错误并纠正."""
        error_char = random.choice(cfg.error_keys)
        if error_char != char:
            await keyboard.press(error_char)
            await asyncio.sleep(self._random_ms(*cfg.correction_delay_ms))
            await keyboard.press("Backspace")
            await asyncio.sleep(self._random_ms(*cfg.correction_delay_ms))

    def _is_error_triggered(self, cfg: TypeConfig) -> bool:
        """判断是否触发打字错误."""
        return random.random() < cfg.error_probability

    # ── 鼠标移动 ──────────────────────────────────────────────

    async def move_to(
        self,
        x: int,
        y: int,
        duration_ms: int | None = None,
        force: bool = False,
    ) -> None:
        """基于贝塞尔曲线的非线性鼠标移动.

        移动过程包含:
        - 过冲 (Overshoot): 鼠标先超过目标再回拉，模拟手部惯性
        - 颤抖 (Wobble): 移动末端添加小幅抖动，模拟手部不稳定
        - 随机步数: 移动分多步完成，引入非线性速度变化

        Args:
            x: 目标 X 坐标
            y: 目标 Y 坐标
            duration_ms: 可选，强制固定移动时长 (ms)
            force: 是否使用 force 模式 (绕过可操作性检查)
        """
        cfg = self._move_cfg
        start_x, start_y = self._last_position

        path_points = self._build_bezier_path(start_x, start_y, x, y, cfg)

        duration = duration_ms or self._random_ms(cfg.min_duration_ms, cfg.max_duration_ms)
        steps = len(path_points) - 1
        step_delay = duration / duration if duration > 0 else 1

        mouse = self._page.mouse

        for i in range(steps):
            target_x, target_y = path_points[i + 1]
            await mouse.move(target_x, target_y, steps=1)
            await asyncio.sleep(step_delay / 1000)

        self._last_position = (x, y)
        self._log.debug(f"[HumanBehavior] Moved to ({x}, {y}), path_length={steps}")

    def _build_bezier_path(
        self,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        cfg: MoveConfig,
    ) -> list[tuple[int, int]]:
        """构建带过冲和颤抖的贝塞尔路径点.

        三阶贝塞尔曲线: B(t) = (1-t)³P₀ + 3(1-t)²tP₁ + 3(1-t)t²P₂ + t³P₃
        """
        steps = random.randint(cfg.min_steps, cfg.max_steps)
        points: list[tuple[int, int]] = [(start_x, start_y)]

        # 控制点 1: 过冲方向 (超出起点到终点向量)
        cp1_offset_x = (end_x - start_x) * 0.3
        cp1_offset_y = (end_y - start_y) * 0.3

        # 偶尔添加过冲效果
        if random.random() < cfg.overshoot_probability:
            overshoot_x = random.choice([-1, 1]) * cfg.overshoot_distance
            overshoot_y = random.choice([-1, 1]) * cfg.overshoot_distance
            cp1_x = start_x + cp1_offset_x + overshoot_x
            cp1_y = start_y + cp1_offset_y + overshoot_y
        else:
            cp1_x = start_x + cp1_offset_x
            cp1_y = start_y + cp1_offset_y

        # 控制点 2: 末端方向
        cp2_x = end_x - (end_x - start_x) * 0.2
        cp2_y = end_y - (end_y - start_y) * 0.2

        for i in range(1, steps):
            t = i / steps
            one_minus_t = 1 - t
            bx = (
                one_minus_t ** 3 * start_x
                + 3 * one_minus_t ** 2 * t * cp1_x
                + 3 * one_minus_t * t ** 2 * cp2_x
                + t ** 3 * end_x
            )
            by = (
                one_minus_t ** 3 * start_y
                + 3 * one_minus_t ** 2 * t * cp1_y
                + 3 * one_minus_t * t ** 2 * cp2_y
                + t ** 3 * end_y
            )

            bx = int(bx)
            by = int(by)

            # 偶尔在移动末端添加颤抖
            if i > steps * 0.7 and random.random() < cfg.wobble_probability:
                bx += random.randint(-cfg.wobble_amplitude, cfg.wobble_amplitude)
                by += random.randint(-cfg.wobble_amplitude, cfg.wobble_amplitude)

            points.append((bx, by))

        points.append((end_x, end_y))
        return points

    # ── 点击操作 ──────────────────────────────────────────────

    async def click(
        self,
        x: int,
        y: int,
        button: str = "left",
        click_count: int = 1,
        force: bool = False,
    ) -> None:
        """拟人化点击.

        在正式点击前，先将鼠标移动到目标区域 (模拟视觉定位)，
        添加随机延迟后再点击，模拟人眼观察和手部反应时间。

        Args:
            x: 目标 X 坐标
            y: 目标 Y 坐标
            button: 鼠标按钮 (left / right)
            click_count: 点击次数
            force: 是否强制点击
        """
        cfg = self._click_cfg

        if cfg.pre_move:
            pre_move_time = self._random_ms(cfg.pre_move_min_ms, cfg.pre_move_max_ms)
            await asyncio.sleep(pre_move_time / 1000)
            await self.move_to(x, y)

        await asyncio.sleep(self._random_ms(*cfg.click_delay_ms) / 1000)
        await self._page.mouse.click(x, y, button=button, click_count=click_count, force=force)
        self._log.debug(f"[HumanBehavior] Clicked ({x}, {y}), button={button}, count={click_count}")

    async def click_element(
        self,
        selector: str,
        timeout_ms: int = 10000,
        force: bool = False,
        click_count: int = 1,
    ) -> None:
        """点击选择器指定的页面元素.

        先 hover 到元素中心位置，再点击。

        Args:
            selector: CSS 选择器或 XPath
            timeout_ms: 元素等待超时
            force: 是否强制点击
            click_count: 点击次数
        """
        element = self._page.locator(selector)
        await element.wait_for(state="visible", timeout=timeout_ms)
        box = await element.bounding_box()
        if not box:
            raise RuntimeError(f"Element {selector} has no bounding box")

        center_x = int(box["x"] + box["width"] / 2)
        center_y = int(box["y"] + box["height"] / 2)

        await self.hover_element(selector, timeout_ms=timeout_ms)
        await asyncio.sleep(self._random_ms(*self._click_cfg.click_delay_ms) / 1000)
        await self._page.mouse.click(center_x, center_y, button=self._click_cfg.button, click_count=click_count, force=force)
        self._log.debug(f"[HumanBehavior] Clicked element {selector}")

    async def hover_element(
        self,
        selector: str,
        timeout_ms: int = 10000,
    ) -> None:
        """悬停到元素中心.

        Args:
            selector: CSS 选择器或 XPath
            timeout_ms: 元素等待超时
        """
        element = self._page.locator(selector)
        await element.wait_for(state="visible", timeout=timeout_ms)
        box = await element.bounding_box()
        if not box:
            raise RuntimeError(f"Element {selector} has no bounding box")

        center_x = int(box["x"] + box["width"] / 2)
        center_y = int(box["y"] + box["height"] / 2)
        await self.move_to(center_x, center_y)
        self._log.debug(f"[HumanBehavior] Hovered element {selector} at ({center_x}, {center_y})")

    # ── 滚轮操作 ──────────────────────────────────────────────

    async def scroll(
        self,
        x: int,
        y: int,
        scroll_x: int = 0,
        scroll_y: int = 0,
        steps: int | None = None,
    ) -> None:
        """拟人化滚轮操作.

        将目标滚动量分成多步，每步之间添加随机延迟。

        Args:
            x: 鼠标位置 X (滚轮操作通常在当前位置触发)
            y: 鼠标位置 Y
            scroll_x: X 方向滚动量 (负值向左)
            scroll_y: Y 方向滚动量 (负值向上/下取决于平台约定)
            steps: 分几步完成，默认根据滚动量自动计算
        """
        cfg = self._scroll_cfg
        steps = steps or random.randint(cfg.min_steps, cfg.max_steps)

        distance_x = scroll_x / steps if steps else scroll_x
        distance_y = scroll_y / steps if steps else scroll_y

        for i in range(steps):
            await self._page.mouse.wheel(delta_x=int(distance_x), delta_y=int(distance_y))
            await asyncio.sleep(self._random_ms(*cfg.step_delay_ms) / 1000)

        self._log.debug(f"[HumanBehavior] Scrolled ({scroll_x}, {scroll_y}) in {steps} steps")

    # ── 工具方法 ──────────────────────────────────────────────

    @staticmethod
    def _random_ms(min_val: int, max_val: int) -> int:
        """生成 [min_val, max_val] 范围内的随机整数 (毫秒)."""
        return random.randint(min_val, max_val)

    # ── 便捷工厂 ─────────────────────────────────��────────────

    @classmethod
    def create_aggressive(cls, page: "Page", **kwargs: Any) -> "HumanBehavior":
        """创建激进型配置 (快但仍有随机性)."""
        return cls(
            page,
            type_cfg=TypeConfig(
                min_key_delay_ms=30,
                max_key_delay_ms=100,
                min_word_delay_ms=80,
                max_word_delay_ms=250,
                error_probability=0.0,
            ),
            move_cfg=MoveConfig(
                min_duration_ms=150,
                max_duration_ms=500,
                min_steps=5,
                max_steps=15,
            ),
            logger=kwargs.get("logger"),
        )

    @classmethod
    def create_stealth(cls, page: "Page", **kwargs: Any) -> "HumanBehavior":
        """创建高度隐蔽型配置 (慢但最真实)."""
        return cls(
            page,
            type_cfg=TypeConfig(
                min_key_delay_ms=80,
                max_key_delay_ms=250,
                min_word_delay_ms=300,
                max_word_delay_ms=800,
                error_probability=0.04,
            ),
            move_cfg=MoveConfig(
                min_duration_ms=600,
                max_duration_ms=2000,
                min_steps=20,
                max_steps=60,
                overshoot_probability=0.3,
                wobble_probability=0.5,
            ),
            logger=kwargs.get("logger"),
        )
