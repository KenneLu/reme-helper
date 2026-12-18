# -*- coding: utf-8 -*-
"""退出确认与降级链的回归测试。

验证点：
  1. 用户明确取消（富对话框或原生降级确认框）时绝不退出；
  2. 确认链路完全不可用（例如 Tcl/Tk 缺失）时放行退出且强制不动服务/隧道；
  3. 原生框确认成功时保留已持久化的清理选项；
  4. 退出确认在后台线程执行、不设固定业务超时，并防重复点击重入。
"""
import sys
import threading
import time

from conftest import TOOL  # noqa: E402, F401  (puts src/ on sys.path)
import main  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("  ok  " if ok else "  FAIL") + " " + name + ("  " + detail if detail else ""),
          flush=True)
    if not ok:
        FAILS.append(name)


class _Boom(RuntimeError):
    pass


def _raise(*_a, **_k):
    raise _Boom("no Tcl interpreter (damaged package)")


CALLS = {"shutdown": 0, "notify": [], "log": [], "timeouts": []}
_DONE = threading.Event()


def _fake_shutdown(_icon, **_kw):
    CALLS["shutdown"] += 1
    _DONE.set()


# ---- 替身：不碰 Tk / 不落盘 / 不停止真实托盘 ----
main.save_config = lambda *a, **k: None
main.notify = lambda *a, **k: CALLS["notify"].append(a)
main.log = lambda *a, **k: CALLS["log"].append(" ".join(str(x) for x in a))
main.shutdown_tray = _fake_shutdown


def _wait_lock_free(limit=1.0):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if main._QUIT_DIALOG_LOCK.acquire(blocking=False):
            main._QUIT_DIALOG_LOCK.release()
            return True
        time.sleep(0.01)
    return False


def _run(rich, native):
    """跑一次 quit_app，等待后台确认线程结束并返回是否进入了清理。"""
    CALLS["shutdown"] = 0
    CALLS["notify"].clear()
    CALLS["log"].clear()
    CALLS["timeouts"].clear()
    _DONE.clear()
    main.SHUTDOWN_STARTED.clear()
    main.STOP_EVENT.clear()

    def _ui_call(work, timeout=None):
        CALLS["timeouts"].append(timeout)
        return work()

    main.ui_call = _ui_call
    main.QUIT_CONFIRM = rich
    main.messagebox.askyesno = native
    main.quit_app(object(), None)
    _DONE.wait(0.4)
    _wait_lock_free(1.0)
    return CALLS["shutdown"] > 0


# ---------- 1. 用户明确取消：一律不退出 ----------
def _rich_cancel():
    return (False, False, False)


def _native_no(*_a, **_k):
    return False


check("rich dialog 'cancel' -> no exit", not _run(_rich_cancel, _native_no))
check("rich dialog ui_call receives no fixed timeout",
      CALLS["timeouts"] == [None], repr(CALLS["timeouts"]))
check("rich dialog raises + native 'No' -> no exit",
      not _run(_raise, _native_no),
      "the native fallback did run and the user said no; must be respected")
check("fallback native ui_call also receives no fixed timeout",
      CALLS["timeouts"] == [None, None], repr(CALLS["timeouts"]))

# ---------- 2. 链路不可用：必须放行退出（否则用户被锁死） ----------
check("rich dialog raises + native raises -> exit anyway (fail open)",
      _run(_raise, _raise), "both dialogs unusable")
check("...and it says so in the log",
      any("proceeding without confirmation" in line for line in CALLS["log"]),
      " | ".join(CALLS["log"]))

# ---------- 3. 正向对照：确认了当然要退出 ----------
def _rich_confirm():
    return (True, False, False)


check("rich dialog 'confirm' -> exit", _run(_rich_confirm, _native_no))

# ---------- 4. 清理选项：用户没被问过时一律不动服务 ----------
main.CFG["quit_stop_tunnels"] = True
main.CFG["quit_stop_reme"] = True
_run(_raise, _raise)
check("fail-open forces cleanup OFF (user was never asked)",
      main.CFG.get("quit_stop_tunnels") is False and main.CFG.get("quit_stop_reme") is False,
      "CFG[reme]=%r CFG[tunnels]=%r"
      % (main.CFG.get("quit_stop_reme"), main.CFG.get("quit_stop_tunnels")))

# 正向对照：原生框问到了用户，仍按持久化配置走
main.CFG["quit_stop_tunnels"] = True
main.CFG["quit_stop_reme"] = True
_run(_raise, lambda *_a, **_k: True)
check("native confirm (user WAS asked) still honours the persisted choice",
      main.CFG.get("quit_stop_tunnels") is True,
      "CFG[quit_stop_tunnels]=%r" % main.CFG.get("quit_stop_tunnels"))
main.CFG["quit_stop_tunnels"] = False
main.CFG["quit_stop_reme"] = False

# ---------- 5. 重入保护：确认框打开期间重复点击退出不得叠加弹窗 ----------
_dialog_entered = threading.Event()
_dialog_release = threading.Event()
_dialog_calls = [0]


def _blocking_dialog():
    _dialog_calls[0] += 1
    _dialog_entered.set()
    _dialog_release.wait(2.0)
    return (False, False, False)


main.SHUTDOWN_STARTED.clear()
main.STOP_EVENT.clear()
main.ui_call = lambda work, timeout=None: work()
main.QUIT_CONFIRM = _blocking_dialog
main.quit_app(object(), None)
check("first quit click opens confirmation asynchronously", _dialog_entered.wait(1.0))
main.quit_app(object(), None)
time.sleep(0.05)
check("duplicate quit click while dialog open is ignored", _dialog_calls[0] == 1, str(_dialog_calls))
_dialog_release.set()
check("lock released after user cancels dialog", _wait_lock_free(1.0))

# ---------- 6. 二次退出：SHUTDOWN_STARTED 已置位时不再启动清理 ----------
_run(_rich_confirm, _native_no)
before = CALLS["shutdown"]
main.SHUTDOWN_STARTED.set()
try:
    CALLS["notify"].clear()
    main.quit_app(object(), None)
    time.sleep(0.05)
    check("a second quit request does not start shutdown twice",
          CALLS["shutdown"] == before and not CALLS["notify"],
          "shutdown %s -> %s" % (before, CALLS["shutdown"]))
finally:
    main.SHUTDOWN_STARTED.clear()
    main.STOP_EVENT.clear()

print("QUIT FAIL-OPEN TEST " + ("FAILED: " + ",".join(FAILS) if FAILS else "OK"), flush=True)
sys.exit(1 if FAILS else 0)
