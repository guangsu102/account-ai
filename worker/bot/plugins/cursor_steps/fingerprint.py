"""Cursor 注册步骤 1: 设备指纹注入."""

import secrets
import uuid

from playwright.async_api import BrowserContext


async def inject_device_fingerprint(context: BrowserContext, log) -> str:
    """向 localStorage 注入伪造的 Cursor 设备指纹.

    macMachineId 和 sqmId 是 Cursor 用于识别设备唯一性的标识。
    每个容器实例注入随机值，使后台无法识别为同一设备。

    Args:
        context: Playwright 浏览器上下文
        log: 日志记录器

    Returns:
        注入的 macMachineId（前8字符）
    """
    mac_id = secrets.token_hex(16)
    sqm_id = str(uuid.uuid4()).upper()
    install_id = str(uuid.uuid4())
    machine_id = secrets.token_hex(32)

    await context.add_init_script(
        f"""
        const store = {{}};
        const _originalSetItem = window.localStorage.setItem.bind(window.localStorage);
        window.localStorage.setItem = function(key, value) {{
            store[key] = value;
            _originalSetItem(key, value);
        }};
        window.localStorage.getItem = function(key) {{
            return store[key] || null;
        }};
        Object.assign(store, {{
            'cursor-machine-id': '{mac_id}',
            'cursor-sqm-id': '{sqm_id}',
            'cursor-install-id': '{install_id}',
            'cursor-machine-id-hash': '{machine_id}',
        }});
        Object.defineProperty(window, 'localStorage', {{
            value: {{ ...store,
                setItem: window.localStorage.setItem,
                getItem: window.localStorage.getItem,
                removeItem: window.localStorage.removeItem.bind(store),
                clear: () => Object.keys(store).forEach(k => delete store[k]),
                get length() {{ return Object.keys(store).length; }},
                key: (i) => Object.keys(store)[i] || null,
            }},
            writable: false,
            configurable: false,
        }});
        """
    )
    log.info(
        f"[cursor] Fingerprint injected: macMachineId={mac_id[:8]}..., "
        f"sqmId={sqm_id[:8]}..."
    )
    return mac_id
