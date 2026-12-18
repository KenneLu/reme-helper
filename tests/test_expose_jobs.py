# -*- coding: utf-8 -*-
"""MCP 暴露 job 表的纯逻辑判据（无窗口、无网络、不碰真 ReMe 安装）。

覆盖三件事：
  ① `is_servable()` 必须排除**显式 `enable_serve: false` 或 `enabled: false` 的 base job**
     （例如靠调度跑的 `proactive_refresh`）——否则会被当可服务写进 MCP 白名单，
     ReMe add_jobs() raise（判据与 `not job.enabled or not job.enable_serve` 一致）。
  ② job 名 `proactive_read` 与 EXPOSE 分组/标签/信息/removals 一致；兼容旧版 job 名时
     由 `expose_values()` 在写盘前过滤。
  ③ `list_tags`（backend=base、可服务、只读）进入候选名单与「检索与浏览」组，且等级/
     标签/说明齐备。

用**合成 default.yaml 表**（monkeypatch `official_jobs`）跑，不受本机装的 ReMe 版本影响；
真安装表读不到时（CI）同样可跑。
"""
import sys
from pathlib import Path

import yaml

import conftest  # noqa: E402, F401  (sets sys.path and isolates data/scratch dirs)
from _cleanup import scratch  # noqa: E402
import main  # noqa: E402

FAILS = []


def check(name, ok, detail=""):
    print(("  ok  " if ok else "  FAIL") + " " + name + ("  " + str(detail) if not ok else ""), flush=True)
    if not ok:
        FAILS.append(name)


# ---------- ① is_servable：enable_serve:false / enabled:false 的 base job 不可服务 ----------
check("is_servable: base + enable_serve:false -> False",
      main.is_servable({"backend": "base", "enable_serve": False}) is False)
check("is_servable: base + enable_serve:true -> True",
      main.is_servable({"backend": "base", "enable_serve": True}) is True)
check("is_servable: base without enable_serve -> True",
      main.is_servable({"backend": "base"}) is True)
check("is_servable: base + enabled:false -> False",
      main.is_servable({"backend": "base", "enabled": False}) is False)
check("is_servable: base + enabled:true -> True",
      main.is_servable({"backend": "base", "enabled": True}) is True)
check("is_servable: base + enabled:0 -> False (falsy, same as add_jobs not)",
      main.is_servable({"backend": "base", "enabled": 0}) is False)
check("is_servable: base + enable_serve:0 -> False (falsy, same as add_jobs not)",
      main.is_servable({"backend": "base", "enable_serve": 0}) is False)
check("is_servable: background -> False", main.is_servable({"backend": "background"}) is False)
check("is_servable: cron -> False", main.is_servable({"backend": "cron"}) is False)
check("is_servable: non-dict spec stays permitted (defensive, old behavior)",
      main.is_servable(None) is True)

# ---------- ②③ 候选名单 / 分组 / 标签 / removals（合成 0.4.2.1 表） ----------
_FAKE_DECLARED = {
    "search": {"backend": "base"},
    "read": {"backend": "base"},
    "proactive_read": {"backend": "base"},
    "proactive_refresh": {"backend": "base", "enable_serve": False},
    "proactive_refresh_cron": {"backend": "cron"},
    "list_tags": {"backend": "base"},
    "auto_memory": {"backend": "base"},
    "chat": {"backend": "base"},
}
_saved_official = main.official_jobs
main.official_jobs = lambda: dict(_FAKE_DECLARED)
try:
    names = main.servable_job_names()
    check("candidates: renamed job proactive_read is servable", "proactive_read" in names, names)
    check("candidates: new list_tags is servable", "list_tags" in names, names)
    check("candidates: proactive_refresh excluded (enable_serve:false)",
          "proactive_refresh" not in names, names)
    check("candidates: proactive_refresh_cron excluded (cron)",
          "proactive_refresh_cron" not in names, names)
    check("candidates: legacy job name 'proactive' is gone", "proactive" not in names, names)

    flat_groups = {job for _group, jobs in main.EXPOSE_JOB_GROUPS for job in jobs}
    check("groups: legacy 'proactive' not referenced in any group", "proactive" not in flat_groups)
    check("groups: proactive_read under 自动记忆",
          any(g == "自动记忆" and "proactive_read" in jobs for g, jobs in main.EXPOSE_JOB_GROUPS))
    check("groups: list_tags under 检索与浏览",
          any(g == "检索与浏览" and "list_tags" in jobs for g, jobs in main.EXPOSE_JOB_GROUPS))

    rows = dict(main.expose_job_rows())
    check("ui rows: list_tags actually shown in 检索与浏览", "list_tags" in rows.get("检索与浏览", ()), rows)
    check("ui rows: proactive_read actually shown in 自动记忆", "proactive_read" in rows.get("自动记忆", ()), rows)

    check("labels: list_tags has a label", "list_tags" in main.EXPOSE_JOB_LABELS,
          sorted(main.EXPOSE_JOB_LABELS))
    check("labels: proactive_read label exists (renamed key)", "proactive_read" in main.EXPOSE_JOB_LABELS)

    info = main.EXPOSE_JOB_INFO.get("list_tags")
    check("info: list_tags has tier + description",
          bool(info) and len(info) == 2 and info[0] in main.EXPOSE_TIER_ORDER, info)
    check("info: proactive_read keeps tier + description",
          bool(main.EXPOSE_JOB_INFO.get("proactive_read")))
    check("info: no orphan 'proactive' entry", "proactive" not in main.EXPOSE_JOB_INFO)

    removals_off = main.custom_job_removals("custom", {"proactive_read": False})
    check("removals: disabling proactive_read removes the RENAMED job",
          "proactive_read" in removals_off and "proactive" not in removals_off, removals_off)
    removals_on = main.custom_job_removals("custom", {"proactive_read": True})
    check("removals: enabling proactive_read removes nothing of it",
          "proactive_read" not in removals_on and "proactive" not in removals_on, removals_on)
    # mode 感知：agent_wrapper 被 pop（minimal，或 custom 且无 LLM）时一并移除 session_*。
    minimal_removals = main.custom_job_removals("minimal", main.preset_features("minimal"))
    check("removals: minimal drops session_* (agent_wrapper popped)",
          {"session_read", "session_status", "session_append"} <= minimal_removals, minimal_removals)
    custom_no_llm = main.custom_job_removals("custom", {"auto_memory": False, "auto_memory_cc": False,
                                                        "auto_resource": False, "auto_dream": False,
                                                        "chat": False})
    check("removals: custom without LLM drops session_*",
          {"session_read", "session_status", "session_append"} <= custom_no_llm, custom_no_llm)
    custom_llm = main.custom_job_removals("custom", {"auto_memory": True})
    check("removals: custom with LLM keeps session_*",
          not ({"session_read", "session_status", "session_append"} & custom_llm), custom_llm)

    # ---------- ④ 全功能模式（generate_full_config）必须尊重 MCP 暴露白名单 ----------
    _saved_official_cfg = main.official_default_config
    _saved_read_env = main.read_env_values
    _saved_expose = main.deep_copy(main.CFG.get("expose", {}))
    _fake_full_default = {
        "jobs": {
            "health_check": {"backend": "base"},
            "status": {"backend": "base"},
            "read": {"backend": "base"},
            "search": {"backend": "base"},
            "delete": {"backend": "base"},
            "proactive_refresh": {"backend": "base", "enable_serve": False},
            "dream_cron": {"backend": "cron", "cron": "0 23 * * *"},
            "auto_dream": {"backend": "base", "steps": []},
        },
        "components": {
            "as_llm": {"default": {"backend": "openai", "parameters": {}, "credential": {}}},
        },
    }
    main.official_jobs = lambda: dict(_fake_full_default["jobs"])
    main.official_default_config = lambda: main.deep_copy(_fake_full_default)
    main.read_env_values = lambda: {"LLM_BACKEND": "openai", "LLM_API_KEY": "sk-test"}
    try:
        with scratch("reme-full-expose-") as tmpdir:
            out_custom = Path(tmpdir) / "app-full-custom.yaml"
            main.CFG["expose"] = {
                "custom": True,
                "jobs": ["health_check", "status", "read", "proactive_refresh", "nonexistent_job"],
            }
            main.generate_full_config(out_custom)
            data_custom = yaml.safe_load(out_custom.read_text(encoding="utf-8"))
            check("full mode custom expose writes validated service.jobs",
                  data_custom["service"].get("jobs") == ["health_check", "status", "read"],
                  data_custom["service"].get("jobs"))
            check("full mode custom expose omits unchosen/unservable jobs",
                  "delete" not in data_custom["service"].get("jobs", [])
                  and "proactive_refresh" not in data_custom["service"].get("jobs", []),
                  data_custom["service"].get("jobs"))

            out_official = Path(tmpdir) / "app-full-official.yaml"
            main.CFG["expose"] = {"custom": False, "jobs": ["health_check"]}
            main.generate_full_config(out_official)
            data_official = yaml.safe_load(out_official.read_text(encoding="utf-8"))
            check("full mode official expose omits service.jobs (all open)",
                  "jobs" not in data_official["service"], data_official["service"])
    finally:
        main.official_default_config = _saved_official_cfg
        main.read_env_values = _saved_read_env
        main.CFG["expose"] = _saved_expose
finally:
    main.official_jobs = _saved_official

# ---------- 真安装表（如果本机装了 ReMe）：只能做弱断言 ----------
_real = main.official_jobs()
if _real:
    real_servable = main.servable_job_names()
    for name in ("proactive_refresh", "proactive_refresh_cron"):
        if name in _real:
            check("real default.yaml: %s excluded from candidates" % name,
                  name not in real_servable, sorted(real_servable))
    if "list_tags" in _real:
        check("real default.yaml: list_tags is a candidate",
              "list_tags" in real_servable, sorted(real_servable))
else:
    print("  ok   real default.yaml unavailable (no local ReMe install) - synthetic checks above", flush=True)

print("EXPOSE JOBS TEST " + ("FAILED: " + ",".join(FAILS) if FAILS else "OK"), flush=True)
sys.exit(1 if FAILS else 0)
