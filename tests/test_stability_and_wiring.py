# -*- coding: utf-8 -*-
"""稳定性与模板新能力接线回归测试（离线隔离，不触碰真实服务与用户数据目录）。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import conftest  # noqa: E402, F401
from _cleanup import scratch  # noqa: E402
import main  # noqa: E402

main.CFG["ui_lang"] = "zh"
main.i18n.init("zh")

FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("  ok  " if ok else "  FAIL") + " " + name + (("  " + str(detail)) if detail and not ok else ""),
          flush=True)
    if not ok:
        FAILS.append(name)


# ---- 1. AUTOSTART_TARGET = "runtime" ----
check("app_params declares AUTOSTART_TARGET='runtime'",
      getattr(main.app_params, "AUTOSTART_TARGET", None) == "runtime",
      getattr(main.app_params, "AUTOSTART_TARGET", None))
check("template.appconfig propagates AUTOSTART_TARGET='runtime'",
      getattr(main.appconfig, "AUTOSTART_TARGET", None) == "runtime",
      getattr(main.appconfig, "AUTOSTART_TARGET", None))

# ---- 2. temp_kit.sweep 清理过期目录后，主日志器仍可持续写入 ----
with scratch("reme-sweep-log-") as tmp:
    old_dir = main.temp_kit.scratch_dir("expired-sweep")
    ancient = time.time() - 3 * 24 * 60 * 60
    os.utime(old_dir, (ancient, ancient))
    swept = main.temp_kit.sweep(log=main.log)
    check("temp_kit.sweep removes expired temp dir",
          swept >= 1 and not old_dir.exists(), (swept, old_dir.exists()))
    marker = f"post-sweep-log-alive-{time.time_ns()}"
    main.log(marker)
    log_text = main.LOG_PATH.read_text(encoding="utf-8", errors="replace") if main.LOG_PATH.is_file() else ""
    check("main logger continues writing after temp_kit.sweep()",
          marker in log_text, str(main.LOG_PATH))

# ---- 3. update_helper.sweep_stale_update_dirs 清理自定义暂存目录 ----
with scratch("reme-upd-sweep-") as tmp:
    custom_staging = Path(tmp) / "update-staging"
    custom_staging.mkdir(parents=True, exist_ok=True)
    main.temp_kit.mark_staging(custom_staging)
    ancient = time.time() - 7200
    for child in custom_staging.iterdir():
        os.utime(child, (ancient, ancient))
    os.utime(custom_staging, (ancient, ancient))
    removed = main.update_helper.sweep_stale_update_dirs(max_age=3600.0, extra_dirs=[custom_staging])
    check("sweep_stale_update_dirs cleans expired custom staging dir",
          removed >= 1 and not custom_staging.exists(), (removed, custom_staging.exists()))

# ---- 4. .venv 路径兼容 ----
with scratch("reme-dotvenv-") as tmp:
    saved_root = main.CFG.get("reme_root")
    try:
        dot_root = Path(tmp) / "ReMeDotVenv"
        py_exe = dot_root / ".venv" / "Scripts" / "python.exe"
        py_exe.parent.mkdir(parents=True, exist_ok=True)
        py_exe.write_bytes(b"")
        main.CFG["reme_root"] = str(dot_root)
        check(".venv resolved by reme_python()", main.reme_python() == py_exe, main.reme_python())
        check(".venv resolved by reme_exe()",
              main.reme_exe() == dot_root / ".venv" / "Scripts" / "reme.exe", main.reme_exe())
        check(".venv resolved by official_default_path()",
              main.official_default_path() == dot_root / ".venv" / "Lib" / "site-packages" / "reme" / "config" / "default.yaml",
              main.official_default_path())
    finally:
        main.CFG["reme_root"] = saved_root

# ---- 5. load_config 区分显式空 targets 与缺失 targets ----
with scratch("reme-targets-empty-") as tmp:
    saved_cfg_path = main.CONFIG_PATH
    try:
        cfg_file = Path(tmp) / "config.json"
        main.CONFIG_PATH = cfg_file
        cfg_file.write_text(json.dumps({"mode": "minimal", "targets": []}), encoding="utf-8")
        loaded_empty = main.load_config()
        check("load_config preserves explicit empty targets=[]",
              loaded_empty["targets"] == [], loaded_empty["targets"])
        cfg_file.write_text(json.dumps({"mode": "minimal"}), encoding="utf-8")
        loaded_missing = main.load_config()
        check("load_config fills default targets when key is absent",
              loaded_missing["targets"] == main.DEFAULT_CONFIG["targets"], loaded_missing["targets"])
    finally:
        main.CONFIG_PATH = saved_cfg_path

# ---- 6. write_env_values 防换行注入 ----
with scratch("reme-env-inject-") as tmp:
    saved_root = main.CFG.get("reme_root")
    try:
        env_root = Path(tmp) / "ReMeEnv"
        env_root.mkdir(parents=True, exist_ok=True)
        main.CFG["reme_root"] = str(env_root)
        main.write_env_values({"LLM_MODEL_NAME": "safe-model"})
        check("write_env_values writes normal value",
              "LLM_MODEL_NAME=safe-model" in (env_root / ".env").read_text(encoding="utf-8"))
        for bad_label, bad_payload in (
            ("LF in value", {"LLM_API_KEY": "sk-1\nEVIL=1"}),
            ("CR in value", {"LLM_API_KEY": "sk-1\rEVIL=1"}),
            ("LF in key", {"BAD\nKEY": "val"}),
        ):
            rejected = False
            try:
                main.write_env_values(bad_payload)
            except ValueError:
                rejected = True
            check(f"write_env_values rejects {bad_label}", rejected)
    finally:
        main.CFG["reme_root"] = saved_root

# ---- 7. ssh_command 无重复 -p 且目标前有 -- 防选项注入 ----
t_normal = {"name": "vm", "user": "ubuntu", "host": "192.168.1.10", "port": 2222, "remote_port": 22333, "key": ""}
cmd_rev = main.ssh_command(t_normal)
check("ssh_command reverse tunnel has single -p", cmd_rev.count("-p") == 1, cmd_rev)
check("ssh_command reverse tunnel places '--' immediately before host",
      cmd_rev[-2:] == ["--", "ubuntu@192.168.1.10"], cmd_rev)
cmd_rem = main.ssh_command(t_normal, "echo ok")
check("ssh_command remote command has single -p", cmd_rem.count("-p") == 1, cmd_rem)
check("ssh_command remote command places '--' immediately before host",
      cmd_rem[-3:] == ["--", "ubuntu@192.168.1.10", "echo ok"], cmd_rem)
t_dash = {"name": "dash", "user": "", "host": "-oProxyCommand=calc", "port": 22, "remote_port": 22333, "key": ""}
cmd_dash = main.ssh_command(t_dash)
check("ssh_command neutralizes leading-dash host via '--'",
      cmd_dash[-2:] == ["--", "-oProxyCommand=calc"], cmd_dash)

# ---- 8. 隧道失败保留 TUNNEL_WANTED 且未就绪前不登记 TUNNEL_PROCS ----
_t_target = {"name": "HealVM", "user": "u", "host": "10.255.255.2", "port": 22,
             "key": "", "remote_port": 22339, "enabled": True}
_t_key = main.target_key(_t_target)
_saved_t = (
    main.probe_health, main.probe_tunnel, main.subprocess.Popen,
    main.terminate_process_tree, main.notify, main.refresh_tray_icon,
    main.service_up, main.CFG["targets"],
)
try:
    class _DeadProc:
        pid = 99991
        returncode = 1
        stderr = None

        def poll(self):
            return 1

        def terminate(self):
            return None

        def wait(self, timeout=None):
            return 1

    class _AliveProc:
        pid = 99992
        returncode = None
        stderr = None

        def poll(self):
            return None

        def terminate(self):
            self.returncode = 0

        def wait(self, timeout=None):
            return 0

    _saw_proc_during_probe = []

    def _probe_fails_check_procs(_target):
        _saw_proc_during_probe.append(_t_key in main.TUNNEL_PROCS)
        return False

    main.probe_health = lambda *_a, **_k: True
    main.service_up = lambda *_a, **_k: True
    main.notify = lambda *_a, **_k: None
    main.refresh_tray_icon = lambda: None
    main.terminate_process_tree = lambda _pid: None
    main.TUNNEL_WANTED.clear()
    main.TUNNEL_PROCS.clear()
    main.TUNNEL_STATE.clear()
    main.CFG["targets"] = [_t_target]
    main.TUNNEL_MANAGER.sync_targets([_t_target])

    # (a) 连接失败时保留 TUNNEL_WANTED=True，且未探测成功前不登记 TUNNEL_PROCS
    main.subprocess.Popen = lambda *_a, **_k: _DeadProc()
    main.probe_tunnel = _probe_fails_check_procs
    ok_fail, _ = main.start_tunnel(_t_target)
    check("start_tunnel returns False on failure", ok_fail is False)
    check("start_tunnel preserves TUNNEL_WANTED=True on connect failure",
          main.TUNNEL_WANTED.get(_t_key) is True, main.TUNNEL_WANTED)
    check("start_tunnel does not expose unverified process in TUNNEL_PROCS",
          not any(_saw_proc_during_probe) and _t_key not in main.TUNNEL_PROCS,
          (_saw_proc_during_probe, main.TUNNEL_PROCS))

    # (b) 达到防抖与退避窗口后，VM 恢复时 refresh_tunnels 自动拉回并登记 TUNNEL_STATE / TUNNEL_PROCS
    probe_seq = iter([False, True, True])
    main.subprocess.Popen = lambda *_a, **_k: _AliveProc()
    main.probe_tunnel = lambda _t: next(probe_seq, True)
    _runner = main.TUNNEL_MANAGER._runners[_t_key]
    _runner.fail_streak = _runner.params["confirm_n"] - 1
    _runner.last_action = 0.001
    main.refresh_tunnels()
    check("refresh_tunnels auto-recovers tunnel once VM is back",
          main.TUNNEL_STATE.get(_t_key) is True and _t_key in main.TUNNEL_PROCS,
          (main.TUNNEL_STATE, main.TUNNEL_PROCS))
finally:
    (main.probe_health, main.probe_tunnel, main.subprocess.Popen,
     main.terminate_process_tree, main.notify, main.refresh_tray_icon,
     main.service_up, main.CFG["targets"]) = _saved_t
    main.TUNNEL_MANAGER.sync_targets(main.CFG.get("targets", []))
    main.TUNNEL_WANTED.clear()
    main.TUNNEL_PROCS.clear()
    main.TUNNEL_STATE.clear()

# ---- 9. stop_service(only_attached=True) 终止仍存活的自启进程并关句柄 + refresh_service_state 避让过渡态 ----
_saved_svc = (
    main.SERVICE_PROCESS, main.SERVICE_LOG_HANDLE, main.matching_reme_processes,
    main.adopted_reme_pid, main.probe_health, main.terminate_process_tree,
    main.wait_for_health, main.stop_all_tunnels, main.state_copy(),
)
try:
    class _FakeLogHandle:
        def __init__(self):
            self.closed = False

        def close(self):
            self.closed = True

    class _ManagedProc:
        def __init__(self, pid, rc=None):
            self.pid = pid
            self._rc = rc

        def poll(self):
            return self._rc

    killed_pids = []
    handle1 = _FakeLogHandle()
    main.SERVICE_PROCESS = _ManagedProc(55501, rc=None)
    main.SERVICE_LOG_HANDLE = handle1
    main.matching_reme_processes = lambda: []
    main.adopted_reme_pid = lambda: None   # 尚未监听 2333 端口
    main.probe_health = lambda *_a, **_k: False
    main.terminate_process_tree = lambda pid: killed_pids.append(pid)
    main.wait_for_health = lambda *_a, **_k: True
    main.stop_all_tunnels = lambda: (True, "")

    ok_stop, _ = main.stop_service(include_tunnels=False, only_attached=True)
    check("stop_service(only_attached=True) terminates live SERVICE_PROCESS without port listener",
          ok_stop and killed_pids == [55501], (ok_stop, killed_pids))
    check("stop_service closes SERVICE_LOG_HANDLE and clears SERVICE_PROCESS",
          handle1.closed and main.SERVICE_PROCESS is None and main.SERVICE_LOG_HANDLE is None)

    # refresh_service_state 避让 starting/stopping 过渡态
    for phase in ("starting", "stopping"):
        main.set_state(phase=phase, healthy=False, pid=None, managed=True)
        main.probe_health = lambda *_a, **_k: True
        main.refresh_service_state()
        check(f"refresh_service_state preserves transitional phase '{phase}'",
              main.state_copy().get("phase") == phase, main.state_copy())

    # refresh_service_state 清理已退出托管进程并关闭日志句柄
    handle2 = _FakeLogHandle()
    main.SERVICE_PROCESS = _ManagedProc(55502, rc=0)
    main.SERVICE_LOG_HANDLE = handle2
    main.set_state(phase="running", healthy=True, pid=55502, managed=True)
    main.probe_health = lambda *_a, **_k: False
    main.matching_reme_processes = lambda: []
    main.refresh_service_state()
    check("refresh_service_state clears exited SERVICE_PROCESS and closes log handle",
          main.SERVICE_PROCESS is None and handle2.closed and main.state_copy().get("phase") == "stopped")
finally:
    (main.SERVICE_PROCESS, main.SERVICE_LOG_HANDLE, main.matching_reme_processes,
     main.adopted_reme_pid, main.probe_health, main.terminate_process_tree,
     main.wait_for_health, main.stop_all_tunnels, _orig_state) = _saved_svc
    main.set_state(**_orig_state)

# ---- 10. monitor_loop 顶层容错：异常记日志且持续循环 ----
_saved_mon = (
    main.refresh_service_state, main.refresh_tunnels, main.log,
    main.CFG.get("probe_interval_sec"), main.TRAY_ICON,
)
try:
    mon_calls = [0]
    mon_logs = []
    main.TRAY_ICON = None
    main.CFG["probe_interval_sec"] = 1
    main.STOP_EVENT.clear()
    main.MONITOR_WAKE_EVENT.clear()
    main.log = lambda *a: mon_logs.append(" ".join(str(x) for x in a))

    def _flaky_refresh():
        mon_calls[0] += 1
        if mon_calls[0] == 1:
            main.MONITOR_WAKE_EVENT.set()
            raise RuntimeError("simulated monitor failure")
        main.STOP_EVENT.set()
        main.MONITOR_WAKE_EVENT.set()

    main.refresh_service_state = _flaky_refresh
    main.refresh_tunnels = lambda: None
    t_mon = threading.Thread(target=main.monitor_loop, daemon=True)
    t_mon.start()
    t_mon.join(timeout=3.0)
    check("monitor_loop survives exception and keeps running",
          not t_mon.is_alive() and mon_calls[0] >= 2
          and any("monitor loop error" in l for l in mon_logs),
          (mon_calls[0], mon_logs))
finally:
    main.STOP_EVENT.clear()
    main.MONITOR_WAKE_EVENT.clear()
    (main.refresh_service_state, main.refresh_tunnels, main.log,
     _saved_iv, main.TRAY_ICON) = _saved_mon
    main.CFG["probe_interval_sec"] = _saved_iv

# ---- 11. shutdown_tray 先 icon.stop() 再 ui_post(finish) ----
_saved_sd = (
    main.threading.Timer, main.begin_shutdown, main.UI_HOST.get("root"),
    main.ui_post, main.TRAY_LOOP_ENDED.is_set(),
)
try:
    order = []

    class _OrderTimer:
        def __init__(self, *_a, **_k):
            self.daemon = False

        def start(self):
            pass

    class _OrderIcon:
        def stop(self):
            order.append("icon.stop")
            main.TRAY_LOOP_ENDED.set()

    main.threading.Timer = _OrderTimer
    main.begin_shutdown = lambda **_k: order.append("begin_shutdown")
    main.UI_HOST["root"] = object()
    main.TRAY_LOOP_ENDED.clear()
    main.ui_post = lambda _fn: order.append("ui_post(finish)")
    main.SHUTDOWN_STARTED.clear()
    main.STOP_EVENT.clear()
    main.shutdown_tray(_OrderIcon(), claimed=True)
    check("shutdown_tray executes icon.stop() before ui_post(finish)",
          order == ["begin_shutdown", "icon.stop", "ui_post(finish)"], order)
finally:
    (main.threading.Timer, main.begin_shutdown, _old_root, main.ui_post, _was_ended) = _saved_sd
    main.UI_HOST["root"] = _old_root
    if _was_ended:
        main.TRAY_LOOP_ENDED.set()
    else:
        main.TRAY_LOOP_ENDED.clear()
    main.SHUTDOWN_STARTED.clear()
    main.STOP_EVENT.clear()

# ---- 12. check_helper_update 网络错误不清零已发现新版状态 & toggle_autostart 容错 ----
_saved_upd_fn = main.update_helper.check_update
_saved_upd_st = dict(main.HELPER_UPDATE_STATE)
_saved_as = (main.autostart.is_autostart_enabled, main.autostart.set_autostart, main.notify, main.refresh_tray_menu)
try:
    main.HELPER_UPDATE_STATE.update(checked=True, latest="9.9.9", newer=True, detail="")
    main.update_helper.check_update = lambda *_a, **_k: {"latest": "", "newer": False, "error": "network timeout"}
    ok_u, _ = main.check_helper_update(force=True)
    check("check_helper_update preserves newer/latest on network error",
          ok_u is False and main.HELPER_UPDATE_STATE["newer"] is True
          and main.HELPER_UPDATE_STATE["latest"] == "9.9.9", main.HELPER_UPDATE_STATE)
    check("helper_version_text still displays discovered newer version on transient error",
          "9.9.9" in main.helper_version_text(), main.helper_version_text())

    notes = []
    refreshed = []
    main.notify = lambda m: notes.append(m)
    main.refresh_tray_menu = lambda force=False: refreshed.append(force)
    main.autostart.is_autostart_enabled = lambda: False
    main.autostart.set_autostart = lambda _v: (_ for _ in ()).throw(OSError("reg denied"))
    main.toggle_autostart(None, None)
    check("toggle_autostart catches exception, notifies user, and refreshes menu",
          bool(notes) and refreshed == [True], (notes, refreshed))
finally:
    main.update_helper.check_update = _saved_upd_fn
    main.HELPER_UPDATE_STATE.clear()
    main.HELPER_UPDATE_STATE.update(_saved_upd_st)
    (main.autostart.is_autostart_enabled, main.autostart.set_autostart, main.notify, main.refresh_tray_menu) = _saved_as

# ---- 13. skills/capture/*.mjs 语法与关键加固校验 ----
cap_dir = conftest.ROOT / "skills" / "capture"
for name in ("capture.mjs", "capture_cc.mjs", "capture_zcode.mjs"):
    fp = cap_dir / name
    src = fp.read_text(encoding="utf-8")
    check(f"{name}: atomic rename in takeQueue", "await rename(QUEUE_FILE" in src)
    check(f"{name}: EBUSY/EPERM retry in takeQueue", "EBUSY" in src and "EPERM" in src)
    check(f"{name}: AbortSignal.timeout in submit", "AbortSignal.timeout(" in src)
    check(f"{name}: re-queues remaining messages after batch cap",
          "remaining" in src or "res.fresh || 0) > (res.batch || 0)" in src)
    try:
        res = subprocess.run(["node", "--check", str(fp)], capture_output=True, text=True, timeout=15)
        check(f"{name}: node --check passes", res.returncode == 0, res.stderr.strip())
    except FileNotFoundError:
        pass

# ---- 14. 设置页异步 save() 并发二次编辑防串写与仅改 .env 失败回滚回归 ----
_saved_ui_save = (
    main.CONFIG_PATH,
    main.deep_copy(main.CFG),
    main.service_is_healthy,
    main.looks_like_reme_install,
    main.validate_install,
    main.stop_service,
    main.start_service,
    main.generate_mode_config,
    main.stop_all_tunnels,
    main.start_all_tunnels,
    main.last_dream_summary,
    main.messagebox.askyesno,
    main.messagebox.showinfo,
    main.messagebox.showerror,
    main.messagebox.showwarning,
    dict(main.TUNNEL_STATE),
)
try:
    with scratch("reme-async-save-ui-") as ui_tmp:
        fake_root = Path(ui_tmp) / "reme-root"
        (fake_root / "venv" / "Scripts").mkdir(parents=True, exist_ok=True)
        (fake_root / "venv" / "Scripts" / "python.exe").write_text("", encoding="utf-8")
        (fake_root / "venv" / "Scripts" / "reme.exe").write_text("", encoding="utf-8")
        (fake_root / ".env").write_text(
            "LLM_BASE_URL=http://127.0.0.1:9999/v1\n"
            "LLM_MODEL_NAME=model-init\n"
            "LLM_API_KEY=sk-init-key\n",
            encoding="utf-8",
        )
        disk_cfg_path = Path(ui_tmp) / "config.json"
        base_cfg = main.deep_copy(main.DEFAULT_CONFIG)
        base_cfg["reme_root"] = str(fake_root)
        base_cfg["mode"] = "custom"
        base_cfg["llm"].update(base_url="http://127.0.0.1:9999/v1", model="model-init")
        main._strip_secret_fields(base_cfg)

        main.CONFIG_PATH = disk_cfg_path
        main.CFG.clear()
        main.CFG.update(main.deep_copy(base_cfg))
        main.save_config()
        main.TUNNEL_STATE.clear()
        main.looks_like_reme_install = lambda p: Path(p).resolve() == fake_root.resolve()
        main.last_dream_summary = lambda: (True, "无记录")
        main.stop_all_tunnels = lambda: None
        main.start_all_tunnels = lambda: (True, "")

        # (14a) 并发二次编辑：保存期间按钮保持禁用、discard/reset 被拦截、完成后内存与磁盘一致且保留二次编辑
        dlg_a = {"infos": [], "errors": [], "ask": []}
        worker_entered = threading.Event()
        worker_release = threading.Event()
        done_a = threading.Event()
        probe_a = {}

        main.service_is_healthy = lambda: False
        main.messagebox.showinfo = lambda *a, **_k: dlg_a["infos"].append(" ".join(str(x) for x in a[1:])) or True
        main.messagebox.showerror = lambda *a, **_k: dlg_a["errors"].append(" ".join(str(x) for x in a[1:])) or True
        main.messagebox.showwarning = lambda *a, **_k: True
        main.messagebox.askyesno = lambda *a, **_k: dlg_a["ask"].append(" ".join(str(x) for x in a[1:])) or False

        def _slow_validate(_mode):
            worker_entered.set()
            worker_release.wait(timeout=5.0)
            return True, "配置校验通过"

        main.validate_install = _slow_validate

        def _harness_a(api):
            root = api["root"]

            def _step1():
                api["set_field"]("llm_model", "model-saved-1")
                api["set_field"]("llm_key", "sk-first-key-111")
                api["instant_flush"]()
                api["save"]()
                root.after(40, _step2_wait_worker)

            def _step2_wait_worker(retries=0):
                if not worker_entered.is_set() and retries < 80:
                    root.after(30, lambda: _step2_wait_worker(retries + 1))
                    return
                st_before_edit = api["ui_state"]()
                probe_a["busy_before_edit"] = (st_before_edit["save_button"], st_before_edit["discard_button"])
                # 保存进行中模拟用户二次编辑并触发 150ms 即时刷新
                api["set_field"]("llm_model", "model-unsaved-2")
                api["set_field"]("llm_key", "sk-second-key-222")
                api["instant_flush"]()
                st_during_edit = api["ui_state"]()
                probe_a["busy_during_edit"] = (
                    st_during_edit["save_button"],
                    st_during_edit["discard_button"],
                    st_during_edit["save_button_text"],
                )
                # 保存期间点击放弃/重置必须被拦截
                api["discard_all"]()
                api["reset_section"]("llm")
                probe_a["model_after_blocked_discard"] = api["field"]("llm_model")
                probe_a["ask_during_save"] = list(dlg_a["ask"])
                worker_release.set()
                root.after(40, _step3_wait_finish)

            def _step3_wait_finish(retries=0):
                if (api["saving"]() or not dlg_a["infos"]) and retries < 100:
                    root.after(30, lambda: _step3_wait_finish(retries + 1))
                    return
                st_after = api["ui_state"]()
                probe_a["disk_cfg"] = json.loads(disk_cfg_path.read_text(encoding="utf-8"))
                probe_a["mem_model"] = main.CFG["llm"]["model"]
                probe_a["env_text"] = (fake_root / ".env").read_text(encoding="utf-8")
                probe_a["ui_model_after"] = api["field"]("llm_model")
                probe_a["ui_key_after"] = api["field"]("llm_key")
                probe_a["pending_after"] = api["pending_count"]()
                probe_a["buttons_after"] = (
                    st_after["save_button"],
                    st_after["discard_button"],
                    st_after["save_button_text"],
                )
                def _finish_a():
                    try:
                        api["close"]()
                    finally:
                        done_a.set()

                root.after(20, _finish_a)

            root.after(100, _step1)

        main.show_settings(autoclose_ms=15000, harness=_harness_a)
        check("async save concurrency probe completed", done_a.wait(timeout=15.0))
        check("buttons disabled while saving (before second edit)",
              probe_a.get("busy_before_edit") == ("disabled", "disabled"),
              probe_a.get("busy_before_edit"))
        check("buttons stay disabled and keep busy label during second edit",
              probe_a.get("busy_during_edit", ("", "", ""))[:2] == ("disabled", "disabled")
              and ("保存" in probe_a.get("busy_during_edit", ("", "", ""))[2]
                   or "Saving" in probe_a.get("busy_during_edit", ("", "", ""))[2]),
              probe_a.get("busy_during_edit"))
        check("discard_all and reset_section blocked while saving",
              probe_a.get("model_after_blocked_discard") == "model-unsaved-2"
              and probe_a.get("ask_during_save") == [],
              (probe_a.get("model_after_blocked_discard"), probe_a.get("ask_during_save")))
        check("memory CFG matches disk config.json (no pollution from second edit)",
              probe_a.get("disk_cfg", {}).get("llm", {}).get("model") == "model-saved-1"
              and probe_a.get("mem_model") == "model-saved-1"
              and "api_key" not in probe_a.get("disk_cfg", {}).get("llm", {}),
              (probe_a.get("disk_cfg", {}).get("llm"), probe_a.get("mem_model")))
        check("first key saved to .env while second edit preserved in UI as pending",
              "LLM_API_KEY=sk-first-key-111" in probe_a.get("env_text", "")
              and probe_a.get("ui_model_after") == "model-unsaved-2"
              and probe_a.get("ui_key_after") == "sk-second-key-222"
              and probe_a.get("pending_after", 0) >= 1
              and probe_a.get("buttons_after", ("", "", ""))[:2] == ("normal", "normal"),
              (probe_a.get("ui_model_after"), probe_a.get("ui_key_after"),
               probe_a.get("pending_after"), probe_a.get("buttons_after")))

        # (14b) was_running=True 仅改 API Key（changed==False）且首次重启失败 -> 回滚必须重启原服务并还原 .env
        (fake_root / ".env").write_text(
            "LLM_BASE_URL=http://127.0.0.1:9999/v1\n"
            "LLM_MODEL_NAME=model-init\n"
            "LLM_API_KEY=sk-init-key\n",
            encoding="utf-8",
        )
        main.CFG.clear()
        main.CFG.update(main.deep_copy(base_cfg))
        main.save_config()

        dlg_b = {"infos": [], "errors": []}
        stop_calls_b = []
        start_calls_b = []
        done_b = threading.Event()

        main.service_is_healthy = lambda: True
        main.validate_install = lambda _m: (True, "ok")
        main.messagebox.askyesno = lambda *a, **_k: True
        main.messagebox.showinfo = lambda *a, **_k: dlg_b["infos"].append(" ".join(str(x) for x in a[1:])) or True
        main.messagebox.showerror = lambda *a, **_k: dlg_b["errors"].append(" ".join(str(x) for x in a[1:])) or True
        main.stop_service = lambda *_a, **_k: stop_calls_b.append("stop") or (True, "stopped")

        def _flaky_start_b(mode):
            start_calls_b.append(mode)
            if len(start_calls_b) == 1:
                return False, "injected start failure on bad key"
            return True, "restored"

        main.start_service = _flaky_start_b

        def _harness_b(api):
            root = api["root"]

            def _step1():
                api["set_field"]("llm_key", "sk-bad-key-000")
                api["instant_flush"]()
                api["save"]()
                root.after(40, _step2_wait)

            def _step2_wait(retries=0):
                if (api["saving"]() or not dlg_b["errors"]) and retries < 100:
                    root.after(30, lambda: _step2_wait(retries + 1))
                    return
                def _finish_b():
                    try:
                        api["close"]()
                    finally:
                        done_b.set()

                root.after(20, _finish_b)

            root.after(100, _step1)

        main.show_settings(autoclose_ms=15000, harness=_harness_b)
        check("env-only rollback (was_running=True) probe completed", done_b.wait(timeout=15.0))
        env_after_b = (fake_root / ".env").read_text(encoding="utf-8")
        check("env-only rollback restores .env and restarts original service",
              "LLM_API_KEY=sk-init-key" in env_after_b
              and "sk-bad-key-000" not in env_after_b
              and stop_calls_b == ["stop", "stop"]
              and start_calls_b == ["custom", "custom"]
              and any("injected start failure" in e for e in dlg_b["errors"]),
              (stop_calls_b, start_calls_b, dlg_b["errors"], env_after_b.strip()))

        # (14c) was_running=False 仅改 API Key（changed==False）且 validate_install 失败 -> 回滚必须重建旧模式 YAML
        dlg_c = {"infos": [], "errors": []}
        gen_calls_c = []
        done_c = threading.Event()
        main.service_is_healthy = lambda: False
        main.validate_install = lambda _m: (False, "injected yaml check failure")
        main.generate_mode_config = lambda mode: gen_calls_c.append(mode) or (fake_root / "app-custom.yaml")
        main.messagebox.showerror = lambda *a, **_k: dlg_c["errors"].append(" ".join(str(x) for x in a[1:])) or True

        def _harness_c(api):
            root = api["root"]

            def _step1():
                api["set_field"]("llm_key", "sk-bad-key-yaml")
                api["instant_flush"]()
                api["save"]()
                root.after(40, _step2_wait)

            def _step2_wait(retries=0):
                if (api["saving"]() or not dlg_c["errors"]) and retries < 100:
                    root.after(30, lambda: _step2_wait(retries + 1))
                    return
                def _finish_c():
                    try:
                        api["close"]()
                    finally:
                        done_c.set()

                root.after(20, _finish_c)

            root.after(100, _step1)

        main.show_settings(autoclose_ms=15000, harness=_harness_c)
        check("env-only rollback (was_running=False) probe completed", done_c.wait(timeout=15.0))
        env_after_c = (fake_root / ".env").read_text(encoding="utf-8")
        check("env-only rollback when stopped regenerates old mode YAML and restores .env",
              "LLM_API_KEY=sk-init-key" in env_after_c
              and gen_calls_c == ["custom"]
              and any("injected yaml check failure" in e for e in dlg_c["errors"]),
              (gen_calls_c, dlg_c["errors"]))
finally:
    (main.CONFIG_PATH, _old_cfg_ui, main.service_is_healthy, main.looks_like_reme_install,
     main.validate_install, main.stop_service, main.start_service, main.generate_mode_config,
     main.stop_all_tunnels, main.start_all_tunnels, main.last_dream_summary,
     main.messagebox.askyesno, main.messagebox.showinfo, main.messagebox.showerror,
     main.messagebox.showwarning, _old_tunnels_ui) = _saved_ui_save
    main.CFG.clear()
    main.CFG.update(_old_cfg_ui)
    main.TUNNEL_STATE.clear()
    main.TUNNEL_STATE.update(_old_tunnels_ui)

print("STABILITY AND WIRING TEST " + ("FAILED: " + ",".join(FAILS) if FAILS else "OK"), flush=True)
main.close_settings_window()
time.sleep(0.1)
sys.exit(1 if FAILS else 0)
