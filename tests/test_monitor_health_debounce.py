"""稳态健康监控超时放宽与连续失败防抖回归测试。

覆盖 ReMe 语料增长导致单次 ``POST /health_check`` 超过 3 秒时的稳态保护：
* 稳态监控与运行期前置检查显式使用 ``MONITOR_PROBE_TIMEOUT``（>= 10s）；
* 进程存活且原为 ``running`` 时，连续失败未达 ``MONITOR_FAILURE_THRESHOLD``（3 次）
  不降级、记录瞬时失败日志；中途恢复立即归零计数；达到阈值才转 ``error``；
* 进程已退出时单次失败立即转 ``stopped``，不等待防抖；
* 从 ``error`` 恢复只需单次成功；``set_state`` 显式生命周期切换同步清零计数。
"""
from conftest import TOOL  # noqa: E402, F401  (puts src/ on sys.path)
import main  # noqa: E402


def _check(name, fn):
    fn()
    print(f"ok  {name}")


class _FakeProc:
    def __init__(self, pid=9527):
        self.pid = pid


class _Probe:
    """按序列返回健康结果，同时记录 timeout 实参并写入线程内失败依据。"""

    def __init__(self, results, detail="TimeoutError within 10.0s: timed out"):
        self._it = iter(results)
        self._last = results[-1]
        self._detail = detail
        self.calls = []

    def __call__(self, timeout=3.0):
        self.calls.append(timeout)
        try:
            ok = next(self._it)
        except StopIteration:
            ok = self._last
        main._PROBE_LOCAL.detail = "status=200 success=True answer='ok'" if ok else self._detail
        return ok


def _with_monitor_env(fn):
    saved = {
        "probe_health": main.probe_health,
        "matching_reme_processes": main.matching_reme_processes,
        "STATE": dict(main.STATE),
        "SERVICE_PROCESS": main.SERVICE_PROCESS,
        "log": main.log,
        "_MONITOR_CONSECUTIVE_FAILURES": main._MONITOR_CONSECUTIVE_FAILURES,
        "detail": main.last_probe_detail(),
    }
    logs = []
    try:
        main.SERVICE_PROCESS = None
        main.log = lambda *parts: logs.append(" ".join(str(p) for p in parts))
        main._MONITOR_CONSECUTIVE_FAILURES = 0
        main._PROBE_LOCAL.detail = ""
        fn(logs)
    finally:
        main.probe_health = saved["probe_health"]
        main.matching_reme_processes = saved["matching_reme_processes"]
        with main.STATE_LOCK:
            main.STATE.clear()
            main.STATE.update(saved["STATE"])
            main._MONITOR_CONSECUTIVE_FAILURES = saved["_MONITOR_CONSECUTIVE_FAILURES"]
        main.SERVICE_PROCESS = saved["SERVICE_PROCESS"]
        main.log = saved["log"]
        main._PROBE_LOCAL.detail = saved["detail"]


def _constants():
    assert main.MONITOR_PROBE_TIMEOUT >= 10.0, main.MONITOR_PROBE_TIMEOUT
    assert main.MONITOR_PROBE_TIMEOUT > main.CONFIRM_PROBE_TIMEOUT, (
        main.MONITOR_PROBE_TIMEOUT,
        main.CONFIRM_PROBE_TIMEOUT,
    )
    assert main.MONITOR_FAILURE_THRESHOLD >= 3, main.MONITOR_FAILURE_THRESHOLD


def _debounce_and_recovery():
    def _body(logs):
        probe = _Probe([True, False, False, True, False, False, False, True])
        main.probe_health = probe
        main.matching_reme_processes = lambda: [_FakeProc(9527)]
        main.set_state(phase="stopped", healthy=False, pid=None, managed=False, message="")

        # 1) 首次成功 -> running，且显式使用 MONITOR_PROBE_TIMEOUT。
        main.refresh_service_state()
        st = main.state_copy()
        assert st["phase"] == "running" and st["healthy"] is True and st["pid"] == 9527, st
        assert probe.calls[-1] == main.MONITOR_PROBE_TIMEOUT, probe.calls

        # 2) 第 1、2 次失败 -> 进程仍在，维持 running，记录瞬时失败日志。
        main.refresh_service_state()
        assert main.state_copy()["phase"] == "running" and main.state_copy()["healthy"] is True
        assert any("transient failure (1/3)" in line and "within 10.0s" in line for line in logs), logs

        main.refresh_service_state()
        assert main.state_copy()["phase"] == "running" and main.state_copy()["healthy"] is True
        assert any("transient failure (2/3)" in line for line in logs), logs

        # 3) 中途一次成功 -> 计数归零。
        main.refresh_service_state()
        assert main.state_copy()["phase"] == "running" and main.state_copy()["healthy"] is True
        assert main._MONITOR_CONSECUTIVE_FAILURES == 0

        # 4) 再次连续失败 2 次仍保持 running，第 3 次才降级为 error。
        main.refresh_service_state()
        main.refresh_service_state()
        assert main.state_copy()["phase"] == "running" and main.state_copy()["healthy"] is True
        main.refresh_service_state()
        st = main.state_copy()
        assert st["phase"] == "error" and st["healthy"] is False and st["pid"] == 9527, st

        # 5) 恢复只需单次成功。
        main.refresh_service_state()
        st = main.state_copy()
        assert st["phase"] == "running" and st["healthy"] is True
        assert main._MONITOR_CONSECUTIVE_FAILURES == 0

    _with_monitor_env(_body)


def _dead_process_stops_immediately():
    def _body(logs):
        main.probe_health = _Probe([False])
        main.matching_reme_processes = lambda: []
        main.set_state(phase="running", healthy=True, pid=9527, managed=False, message="")

        main.refresh_service_state()
        st = main.state_copy()
        assert st["phase"] == "stopped" and st["healthy"] is False and st["pid"] is None, st
        assert main._MONITOR_CONSECUTIVE_FAILURES == 0
        assert not any("transient failure" in line for line in logs), logs

    _with_monitor_env(_body)


def _initial_unhealthy_live_process_is_error_immediately():
    def _body(logs):
        main.probe_health = _Probe([False])
        main.matching_reme_processes = lambda: [_FakeProc(9527)]
        main.set_state(phase="stopped", healthy=False, pid=None, managed=False, message="")

        main.refresh_service_state()
        st = main.state_copy()
        assert st["phase"] == "error" and st["healthy"] is False and st["pid"] == 9527, st
        assert not any("transient failure" in line for line in logs), logs

    _with_monitor_env(_body)


def _set_state_resets_failure_streak():
    def _body(_logs):
        main.probe_health = _Probe([False, False])
        main.matching_reme_processes = lambda: [_FakeProc(9527)]
        main.set_state(phase="running", healthy=True, pid=9527, managed=False, message="")

        main.refresh_service_state()
        assert main._MONITOR_CONSECUTIVE_FAILURES == 1
        main.set_state(phase="stopped", healthy=False, pid=None)
        assert main._MONITOR_CONSECUTIVE_FAILURES == 0

    _with_monitor_env(_body)


def _runtime_prechecks_use_monitor_timeout():
    saved_probe = main.probe_health
    saved_http = main.http_json
    try:
        probe = _Probe([True, False, False])
        main.probe_health = probe
        main.http_json = lambda *_a, **_k: (True, {"success": True, "answer": "ok"})

        assert main.service_up() is True
        ok_job, _ = main.run_reme_job("auto_dream")
        assert ok_job is False
        ok_tunnel, _ = main.start_tunnel({"name": "vm", "host": "127.0.0.1", "port": 22, "remote_port": 22333})
        assert ok_tunnel is False
        assert probe.calls == [
            main.MONITOR_PROBE_TIMEOUT,
            main.MONITOR_PROBE_TIMEOUT,
            main.MONITOR_PROBE_TIMEOUT,
        ], probe.calls
    finally:
        main.probe_health = saved_probe
        main.http_json = saved_http


for _name, _fn in [
    ("监控超时与连续失败阈值常量", _constants),
    ("进程存活时连续失败防抖、中途清零与单次恢复", _debounce_and_recovery),
    ("进程已退出时单次失败立即转 stopped", _dead_process_stops_immediately),
    ("初始非健康态遇存活无响应进程立即报 error", _initial_unhealthy_live_process_is_error_immediately),
    ("set_state 显式状态切换清零失败计数", _set_state_resets_failure_streak),
    ("service_up / run_reme_job / start_tunnel 统一使用监控超时预算", _runtime_prechecks_use_monitor_timeout),
]:
    _check(_name, _fn)

print("test_monitor_health_debounce: all checks passed")
