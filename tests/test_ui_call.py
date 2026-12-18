# -*- coding: utf-8 -*-
"""ui_call 超时与存活契约的回归测试。

规则：
  1. ``ui_call`` 的默认 ``timeout`` 必须是 ``None``（用户节拍的模态框走默认）；
  2. 用户节拍的模态对话框（下载更新弹窗、退出确认对话框及其原生降级确认框）
     不得传固定业务超时，防止用户停留较久时误判为无响应；
  3. 非用户节拍的同步探测调用（``console_widgets`` / ``console_texts``）必须传
     显式有界超时；
  4. UI 线程不可用（初始化失败或已退出）时，即使 ``timeout=None``，``ui_call``
     也必须快速抛出异常，避免退出降级链挂死。
"""
from __future__ import annotations

import ast
import inspect
import sys
from pathlib import Path

import conftest  # noqa: E402, F401  (sets sys.path and isolates data/scratch dirs)
import main  # noqa: E402

FAILS = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("  ok  " if ok else "  FAIL") + " " + name + (("  " + str(detail)) if detail else ""),
          flush=True)
    if not ok:
        FAILS.append(name)


SRC = (Path(__file__).resolve().parents[1] / "src" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SRC)


def call_args_segment(call: ast.Call) -> str:
    """调用的完整实参源码（含嵌套括号），用 AST 的 end 位置截取。"""
    return ast.get_source_segment(SRC, call) or ""


def has_timeout_kw(call: ast.Call) -> bool:
    return any(kw.arg == "timeout" for kw in call.keywords)


def has_no_timeout(call: ast.Call) -> bool:
    """未以任何形式（位置参数、关键字参数或 **kwargs 解包）传入超时。"""
    return (not has_timeout_kw(call)
            and not any(kw.arg is None for kw in call.keywords)
            and len(call.args) <= 1)


def has_bounded_timeout(call: ast.Call) -> bool:
    """是否传了有界超时（值不是显式 ``None``）。"""
    for kw in call.keywords:
        if kw.arg != "timeout":
            continue
        value = kw.value
        if isinstance(value, ast.Constant) and value.value is None:
            return False
        return True
    return False


# ---------- 1. 默认超时为 None ----------
sig = inspect.signature(main.ui_call)
param = sig.parameters.get("timeout")
check("ui_call has a timeout parameter", param is not None, sorted(sig.parameters))
if param is not None:
    check("ui_call default timeout is None (no fixed business timeout)",
          param.default is None, repr(param.default))

# ---------- 收集全部 ui_call 调用 ----------
ui_calls = [n for n in ast.walk(TREE)
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "ui_call"]

# ---------- 2. 用户节拍模态弹窗：一律无固定超时 ----------
modal_markers = ("run_download_dialog", "QUIT_CONFIRM", "messagebox.askyesno")
modal_calls = []
for marker in modal_markers:
    hits = [c for c in ui_calls if marker in call_args_segment(c)]
    check(f"modal ui_call site found ({marker})", len(hits) == 1, len(hits))
    if len(hits) == 1:
        modal_calls.append(hits[0])
        check(f"modal ui_call ({marker}) has no fixed timeout",
              has_no_timeout(hits[0]), call_args_segment(hits[0])[:80])

# ---------- 3. 非用户节拍的 ui_call 必须显式传有界超时 ----------
modal_ids = {id(c) for c in modal_calls}
for call in ui_calls:
    if id(call) in modal_ids:
        continue
    check(f"non-modal ui_call at line {call.lineno} passes a bounded explicit timeout",
          has_bounded_timeout(call), call_args_segment(call)[:60])

# ---------- 4. 已知站点集合未变 ----------
check("ui_call call site count is exactly 5 (no addition/removal without review)",
      len(ui_calls) == 5, len(ui_calls))

# ---------- 5. 运行期防挂死：UI 线程不可用时 timeout=None 快速报错 ----------
_saved_ui_post = main.ui_post
_saved_host = dict(main.UI_HOST)
try:
    main.ui_post = lambda _work: None
    main.UI_HOST["thread"] = None
    main.UI_HOST["root"] = None
    main.UI_HOST["error"] = "TclError: missing init.tcl"
    try:
        main.ui_call(lambda: True)
        check("ui_call fails fast when UI thread is unavailable", False, "did not raise")
    except RuntimeError as exc:
        check("ui_call fails fast when UI thread is unavailable",
              "init.tcl" in str(exc), str(exc))
finally:
    main.ui_post = _saved_ui_post
    main.UI_HOST.clear()
    main.UI_HOST.update(_saved_host)

# ---------- 6. 并发冷启动：线程甲刚拉起 UI 线程时，线程乙并发 ui_call 必须等待就绪而不误报 ----------
import queue as _queue  # noqa: E402
import threading as _threading  # noqa: E402
import time as _time  # noqa: E402

_saved_ui_main = main.ui_thread_main
_saved_queue = main.UI_QUEUE
_saved_host_2 = dict(main.UI_HOST)
_cold_stop = _threading.Event()
try:
    _local_queue = _queue.Queue()
    main.UI_QUEUE = _local_queue
    main.UI_HOST["root"] = None
    main.UI_HOST["thread"] = None
    main.UI_HOST["error"] = ""
    main.UI_HOST["ready"] = _threading.Event()

    def _fake_slow_ui_main() -> None:
        _time.sleep(0.2)
        main.UI_HOST["root"] = object()
        main.UI_HOST["ready"].set()
        while not _cold_stop.is_set():
            try:
                fn = _local_queue.get(timeout=0.05)
            except _queue.Empty:
                continue
            fn()

    main.ui_thread_main = _fake_slow_ui_main
    t_cold = _threading.Thread(target=main.start_ui_thread, daemon=True)
    t_cold.start()
    _time.sleep(0.02)
    try:
        got = main.ui_call(lambda: "dialog-ok")
        check("concurrent cold-start ui_call waits for ready without false RuntimeError",
              got == "dialog-ok", repr(got))
    except Exception as exc:  # noqa: BLE001
        check("concurrent cold-start ui_call waits for ready without false RuntimeError",
              False, f"{type(exc).__name__}: {exc}")
    t_cold.join(timeout=2.0)
finally:
    _cold_stop.set()
    _t = main.UI_HOST.get("thread")
    if _t is not None and _t.is_alive():
        _t.join(timeout=1.0)
    main.ui_thread_main = _saved_ui_main
    main.UI_QUEUE = _saved_queue
    main.UI_HOST.clear()
    main.UI_HOST.update(_saved_host_2)

print("UI CALL TIMEOUT TEST " + ("FAILED: " + ", ".join(FAILS) if FAILS else "OK"), flush=True)
sys.exit(1 if FAILS else 0)
