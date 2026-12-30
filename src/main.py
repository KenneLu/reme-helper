#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ReMe helper: Windows tray process, mode, configuration, and VM tunnel manager."""

from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
import zipfile
from collections import deque
from collections.abc import Iterable
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, ttk
from tkinter import messagebox as _raw_messagebox
import guide
import icon_pipeline
from template import appconfig   # noqa: F402  appconfig 参数区（REPO/EXE 经模块引用）
from template.appconfig import APP_NAME, APP_ID   # noqa: F402
import app_params   # noqa: F402  专有键 SUPPORTED_REME_VERSION（kit 参数卡不覆盖的工具差异）
from app_params import SUPPORTED_REME_VERSION   # noqa: F402
from template.i18n import i18n   # noqa: F402  i18n 轻形态（locales/*.json；R 垫层见 i18n_bridge）
import i18n_bridge  # noqa: F402  迁移垫层：中文原文→键反查 + 语言态同步
from template.autostart import autostart  # noqa: F402  autostart 开机自启（1.2.0：键名 AUTOSTART_KEY=APP_ID）
from template.update_helper import update_helper  # noqa: F402  update_helper 在线更新 1.5.3
from template import update_ui  # noqa: F402  统一更新弹窗（进度/立即更新/稍后更新）
from template import config_kit  # noqa: F402  原子 JSON 配置持久化与密钥守卫
from template import temp_kit  # noqa: F402  临时目录/崩溃日志标准件（logs\crash\；不可写时兜底 %TEMP%\<APP_ID>\crash\）
from template.tray_icons import tray_icons
from template.tunnel_kit import tunnel_kit  # noqa: F402  ：OpenSSH 隧道编排正本
from template import tunnel_ui  # noqa: F402  ：统一 OpenSSH 隧道设置页、发现弹窗与托盘子菜单
from template import log_kit as _log_kit  # noqa: F402  log_kit 模块（读 LAST_INIT_ERROR；1.0.5 起初始化失败在模板层静默）
from template.log_kit import make_logger  # noqa: F402  log_kit 日志（模板正本 1.0.5：named logger + 闭包；log 为 print 形态/可变参数）
from template.paths import (  # noqa: F402  paths 路径与数据区（模板正本 1.1.4：四区 + _CONFIG/_DATA_DIR env + exe-delete-guard）
    APP_DIR, RUN_DIR, USER_DATA_DIR, LEGACY_CONFIG_PATH, CONFIG_PATH,
    LOG_DIR, LOG_PATH, hold_exe_delete_guard, migrate_log_dir)
try:
    import ctypes
except ImportError:  # pragma: no cover - Windows 一定有；非 Windows 源码态降级为无弹窗
    ctypes = None

from template.tray_kit import (  # noqa: F402  tray_kit 单实例互斥体、重复启动移交与菜单占用探测器
    acquire_single_instance,
    clear_stale_show_request,
    consume_show_request as _tray_consume_show_request,
    make_show_request_path,
    menu_is_open,
    mutex_name_is_valid,
    request_show_existing as _tray_request_show_existing,
    single_instance_free,
)

# reme 专有派生：模板 paths.py 只出四区正本与稳定安装位，下面这些由四区派生，不进模板件。
DIAG_LOG_DIR = RUN_DIR / "log"        # 诊断输出跟「这次跑的那个包」走（构建脚本在这里读/清）
QUIT_REQUEST_PATH = USER_DATA_DIR / "quit.request"   # --quit 请求文件（与 tray_kit 契约同形）
SHOW_REQUEST_PATH = make_show_request_path(USER_DATA_DIR)   # 第二实例请求常驻实例打开/前置设置页
# `<APP>_CONFIG` 显式钉配置与 `<APP>_DATA_DIR` 数据根重定向都由模板 paths 提供
# （CONFIG_PATH / USER_DATA_DIR）；main.py 不再自己接管 env。
# 图标资产与多帧渲染参数（reme 专有：运行态着色 + 任务栏高 DPI 帧表）
ICON_PATH = RUN_DIR / f"{APP_ID}.ico"
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256)
TASKBAR_ICON_PATH = RUN_DIR / f"{APP_ID}-taskbar.ico"
TASKBAR_ICON_SIZES = (16, 20, 24, 28, 30, 32, 36, 40, 42, 48, 56, 64, 96, 128, 256)
TRAY_HICON_PIXELS = 32

import psutil
import pystray
import yaml
from PIL import Image, ImageDraw, ImageFont


# 共享模板模块（来自 src/template/）：paths、log_kit、tray_kit、i18n、autostart、
# update_helper、update_ui、temp_kit、tray_icons、tunnel_kit、tunnel_ui、icons 均已接入使用；
# 应用差异参数由 src/app_params.py 与 src/template/appconfig.py 维护。
VERSION = "1.2.32"
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DEFAULT_REME_ROOT = r"H:\Tools\ReMe"
MODE_NAMES = {"minimal": "基础模式", "full": "全功能模式", "custom": "自定义模式"}
MODE_ORDER = ("minimal", "full", "custom")
MODE_SUBTITLE = {
    "minimal": "不调用模型；手动写记忆，关键词检索",
    "full": "自动整理记忆；需在【LLM 与模型】填 Key",
    "custom": "按需挑选能力（官方默认 + 你的选择）",
}
MODE_NOTE = "前两项是固定预设：改动其中任意一项，会自动转为自定义模式（可撤销）。"
CRON_PRESETS = (
    ("0 23 * * *", "每天 23:00（默认）"),
    ("0 3 * * *", "每天 03:00"),
    ("0 12 * * *", "每天 12:00"),
)
SCAN_DAY_CHOICES = (1, 2, 3, 7)
MAX_UNIT_CHOICES = (3, 5, 10)
PROBE_INTERVAL_CHOICES = (
    (20, "20 秒"),
    (60, "1 分钟"),
    (300, "5 分钟"),
    (600, "10 分钟"),
    (1800, "30 分钟"),
    (3600, "1 小时"),
)
PROBE_INTERVAL_VALUES = {seconds for seconds, _label in PROBE_INTERVAL_CHOICES}
# reasoning_effort 的档位（值发给模型，标签给人看）。
# 合法集合不是照抄某个客户端，而是由「ReMe 实际用的 agentscope 模型类」决定：
# openai 收 none/minimal/low/medium/high/xhigh，deepseek 只收 high/max，
# anthropic 收 low/medium/high/xhigh/max，xai 只收 low/medium/high。
# 这里只列「界面上可能出现的档位」；具体出现哪几个由能力层算（见 effort_options）。
# ultra 不在任何 backend 的集合里，已移除。
EFFORT_CHOICES = (
    ("", "不设置"),
    ("none", "关闭"),
    ("minimal", "最小"),
    ("low", "低"),
    ("medium", "中"),
    ("high", "高"),
    ("xhigh", "极高"),
    ("max", "最大"),
)
EFFORT_LABELS = {value: label for value, label in EFFORT_CHOICES}
EFFORT_VALUES = {label: value for value, label in EFFORT_CHOICES}

# effort_options() 的原因码 → 给用户看的一句话。写在界面上，让人知道档位是怎么来的。
EFFORT_REASON_NOTES = {
    "backend_none": "该后台没有 reasoning_effort 参数，无需设置。",
    "backend_only": "端点未提供模型能力信息，这里按本机 ReMe 的合法集合显示。",
    "model_declared": "端点声明该模型支持：",
}
# 端点声明只是参考：实测那份元数据两个方向都会错，所以不能拿它禁用档位
EFFORT_DECLARED_SUFFIX = "（仅供参考；可选项以本机 ReMe 的合法集合为准）"
GLOSSARY = {
    "LLM": "负责“写与整理记忆”的模型：把对话提炼成卡片、把卡片沉淀成长期记忆。需要在【LLM 与模型】里填地址与 API Key。",
    "Embedding": "负责“按意思找”的检索模型：忘了原词也能搜到（搜“打包没反应”能命中“构建卡死”）。与 LLM 分开配置，通常不是同一个服务。",
    "token": "模型的计费单位，约等于字数。开启带模型的能力后，按实际用量计费。",
    "cron": "定时表达式，五个字段依次是 分 时 日 月 周。例如 0 23 * * * 表示每天 23:00。",
    "effort": "思考强度（reasoning_effort）：档位越高，模型在回答前思考得越久，也越费 token。"
              "可选档位不是照抄某个客户端：先取本机 ReMe 使用的 agentscope 模型类接受的集合，"
              "再与该模型声明的档位取交集；写出集合外的值会让服务在启动时直接失败。"
              "不确定时保持“不设置”。",
    "scan_days": "扫描范围：从今天往回数 N 个 daily 目录，ReMe 官方默认 2 天。\n"
                 "先说结论：调大 ≠ 记得更准，越大越慢越贵。\n"
                 "机制：内容没变的日记本来就不会被抽取（按 mtime 比对），整个窗口都没变化时这次整理直接跳过、不花钱；"
                 "但窗口越大，只要其中任意一天有变化，这次抽取就要把窗口里所有变化一起读进去——输入更大、更慢更贵，"
                 "还会把早已沉淀过的旧内容再提一遍。\n"
                 "建议：日常保持 2；刚补录了一批旧日记、或连着几天没开机时临时调到 3–7，扫完调回 2。",
    "max_units": "一次整理最多产出几个长期节点（unit），ReMe 官方默认 5。\n"
                 "先说结论：调大 ≠ 记忆更好，只是把一次运行拉长、账单变高。\n"
                 "机制：每个 unit 都要单独调一次模型把它融合进 digest，所以一次整理的费用与耗时 ≈ 1 次抽取 + N 次融合"
                 "（N 是实际产出的 unit 数，上限就是这里）；写得多也意味着更次要的内容会被一起沉淀进去。\n"
                 "建议：日常 3–5；首次补历史可以临时调到 10，补完调回 5。",
}
CRON_RE = re.compile(r"^\s*\S+(\s+\S+){4}\s*$")
# ---------------- MCP 暴露允许列表 ----------------
# 白名单里的名字必须**逐字**等于 ReMe 真实注册的 job 名。base_service.add_jobs() 会先做
# self.jobs.difference(app.context.jobs)，有一个对不上就 raise KeyError，服务直接起不来；
# 加不进去的 job 则是 raise TypeError。官方「功能名」与「job 名」不一定一致（本工具适配的
# job 名是 proactive_read），所以这里绝不手抄名单：候选一律由 servable_job_names() 从官方
# default.yaml 推导，写盘前再按这份配置真正产出的 job 表过滤。
EXPOSE_JOB_GROUPS = (
    ("记忆读写", ("read", "write", "edit", "save", "load", "daily_write", "read_image",
                  "frontmatter_read", "frontmatter_update", "frontmatter_delete")),
    ("检索与浏览", ("search", "node_search", "traverse", "graph_snapshot",
                    "list", "stat", "daily_list", "list_tags", "dashscope_search")),
    ("索引与维护", ("reindex", "daily_reindex", "move", "delete")),
    ("自动记忆", ("auto_memory", "auto_memory_cc", "auto_dream", "auto_resource",
                  "proactive_read", "chat")),
    ("主动会话", ("session_read", "session_status", "session_append")),
    ("服务信息", ("health_check", "status", "version", "help", "app_config", "job_status")),
)
EXPOSE_JOB_LABELS = {
    "read": "read（读一个记忆文件）",
    "write": "write（新建记忆文件）",
    "edit": "edit（精确替换记忆内容）",
    "save": "save（整份覆盖保存）",
    "load": "load（整份载入文件）",
    "daily_write": "daily_write（写当天的卡片）",
    "read_image": "read_image（读图片，需视觉模型）",
    "frontmatter_read": "frontmatter_read（读文件头字段）",
    "frontmatter_update": "frontmatter_update（改文件头字段）",
    "frontmatter_delete": "frontmatter_delete（删文件头字段）",
    "search": "search（关键词 / 语义检索）",
    "node_search": "node_search（按节点检索）",
    "traverse": "traverse（沿关系图遍历）",
    "graph_snapshot": "graph_snapshot（导出关系图快照）",
    "list": "list（列目录）",
    "stat": "stat（看文件元信息）",
    "daily_list": "daily_list（列 daily 卡片）",
    "list_tags": "list_tags（列出活跃标签与文件数）",
    "reindex": "reindex（重建检索索引）",
    "daily_reindex": "daily_reindex（重建 daily 索引）",
    "move": "move（移动记忆文件）",
    "delete": "delete（删除记忆文件）",
    "auto_memory": "auto_memory（把对话提炼成记忆）",
    "auto_memory_cc": "auto_memory_cc（从 Claude Code 会话提炼）",
    "auto_dream": "auto_dream（立刻整理成长期记忆）",
    "auto_resource": "auto_resource（把资料转成卡片）",
    "proactive_read": "proactive_read（读当天的兴趣主题）",
    "chat": "chat（对话，仅 HTTP / SSE）",
    "health_check": "health_check（健康检查）",
    "status": "status（服务状态）",
    "version": "version（版本号）",
    "help": "help（列出全部 Job）",
    "app_config": "app_config（导出生效配置，密钥已脱敏）",
    "session_read": "session_read（读会话历史）",
    "session_status": "session_status（查会话状态）",
    "session_append": "session_append（向会话追加消息）",
    "job_status": "job_status（查任务执行状态）",
    "dashscope_search": "dashscope_search（联网搜索）",
}
# 默认不勾的理由只有两类：会改动 / 删除已有记忆，或代价明显（重建索引 / 主动注入会话）。
# health_check 与 status 必须默认勾上——helper 自己的健康探测打的就是 /health_check，
# 官方 DSH 插件的状态卡片读的也是这两个，漏掉它们会让人以为服务挂了。
# 0.4.2.3 新增的 5 个 job（session_read/status/append、job_status、dashscope_search）
# 一律默认不勾：session_* 依赖 agent_wrapper，job_status / dashscope_search 非默认必需。
EXPOSE_DEFAULT_OFF = ("delete", "move", "frontmatter_delete", "reindex", "daily_reindex",
                      "session_read", "session_status", "session_append", "job_status",
                      "dashscope_search")
# 官方 default.yaml 读不到时的兜底（正常安装不会走到）：只用来建界面，写盘前一定再过滤。
EXPOSE_JOBS_FALLBACK = tuple(job for _group, jobs in EXPOSE_JOB_GROUPS for job in jobs)
EXPOSE_DEFAULT_FALLBACK = tuple(job for job in EXPOSE_JOBS_FALLBACK
                                if job not in EXPOSE_DEFAULT_OFF)

# 每项的等级与说明。等级只用来给提示和「只勾推荐」分组，**不影响能不能勾**——
# 判断依据是「不勾会不会让谁坏掉」和「勾了会不会改删数据」，不是抽象的好坏。
EXPOSE_TIER_ORDER = ("必留", "推荐", "可选", "慎开")
# 等级 → 主题色键：必留=必须留（蓝）、推荐=绿、可选=灰、慎开=琥珀。
EXPOSE_TIER_COLORS = {"必留": "link", "推荐": "ok", "可选": "muted", "慎开": "warn"}
EXPOSE_JOB_INFO = {
    "health_check": ("必留", "健康检查。ReMe 助手自己的「服务」状态探测、DSH 插件的状态卡片读的就是它，"
                             "不勾会让两边都显示成服务没起来。"),
    "status": ("必留", "服务状态。同上：助手与 DSH 插件都靠它判断服务是否在跑。"),
    "read": ("推荐", "读取一个记忆文件的内容。外部 Agent 回忆时的基本动作。"),
    "write": ("推荐", "新建一个记忆文件。精确写入的前提，通常和 edit 配对使用。"),
    "edit": ("推荐", "精确替换记忆文件里的内容。比整份覆盖安全，建议保留。"),
    "search": ("推荐", "关键词 / 语义检索。回忆的入口。"),
    "traverse": ("推荐", "沿关系图（[[链接]]）遍历相关记忆，从一条记忆找到关联的其它记忆。"),
    "list": ("推荐", "列出目录内容，用来发现有哪些记忆文件。"),
    "stat": ("推荐", "看一个文件的元信息（大小、修改时间等），不改内容。"),
    "save": ("可选", "整份覆盖保存文件。用传入内容替换整个文件，比 edit 粗放。"),
    "load": ("可选", "整份载入文件内容，read 的变体，一次把文件全部读出来。"),
    "daily_write": ("可选", "写当天的 daily 卡片，也就是对话记忆的落地形式。"),
    "read_image": ("可选", "读取图片内容。没配视觉模型时没有意义。"),
    "frontmatter_read": ("可选", "读取文件头（--- 之间的字段，例如 tags、title）。"),
    "frontmatter_update": ("可选", "修改文件头字段，不动正文。"),
    "node_search": ("可选", "按节点（沉淀后的长期记忆单元）检索，比全文检索更聚焦。"),
    "graph_snapshot": ("可选", "导出关系图快照，用于整体查看记忆之间的连接。"),
    "daily_list": ("可选", "列出 daily 卡片（默认今天；可选日期范围与分页）。"),
    "list_tags": ("可选", "列出活跃标签及文件数（只读）。"),
    "auto_memory": ("可选", "把一段对话提炼成记忆卡片。DSH 插件的后台工具会调它。"),
    "auto_memory_cc": ("可选", "从 Claude Code 会话提炼记忆。不用 Claude Code 时没有价值。"),
    "auto_dream": ("可选", "立刻把 daily 整理沉淀成长期记忆，相当于手动触发一次「做梦」。"),
    "auto_resource": ("可选", "把 resource 目录里的资料转成卡片。大文件会明显增加 token 与耗时。"),
    "proactive_read": ("可选", "读当天的兴趣主题（daily/<日期>/interests.yaml）。"),
    "chat": ("可选", "对话入口。只提供 HTTP / SSE 流式接口，不是 MCP 工具。"),
    "version": ("可选", "返回 ReMe 版本号。无副作用，排查问题时有用。"),
    "help": ("可选", "列出全部 Job 及其参数。排查与探索用。"),
    "app_config": ("可选", "导出生效配置。密钥类字段会被脱敏（api_key / token 等显示成 ***）。"),
    "session_read": ("可选", "读取会话历史（含 proactive 助手消息）。依赖 agent_wrapper，基础模式不含。"),
    "session_status": ("可选", "查看会话活动状态，不等待生成完成。依赖 agent_wrapper，基础模式不含。"),
    "session_append": ("慎开", "向会话追加一条 proactive 助手消息，会主动注入会话内容。"),
    "job_status": ("可选", "查询内存中的任务执行记录与当前步骤路径（newest first）。"),
    "dashscope_search": ("可选", "用 qwen3.8-flash 联网搜索，需 DASHSCOPE_API_KEY。"),
    "delete": ("慎开", "删除记忆文件。删掉就没了，外部 Agent 一旦被误导会真的删数据。"),
    "move": ("慎开", "移动 / 重命名记忆文件，会改变引用路径。"),
    "frontmatter_delete": ("慎开", "删除文件头字段，属于破坏性修改。"),
    "reindex": ("慎开", "重建检索索引。不改内容，但会明显占用 CPU 与时间。"),
    "daily_reindex": ("慎开", "重建 daily 卡片索引。同上，代价明显。"),
}
EXPOSE_GROUP_NOTES = {
    "记忆读写": "读写记忆文件本身。外部 Agent 的日常动作主要落在这里。",
    "检索与浏览": "把记忆找出来。这一组都是只读的。",
    "索引与维护": "会改动已有数据、或重建索引，默认不勾。",
    "自动记忆": "触发 ReMe 的记忆生产线（提炼、整理、资料转卡）。",
    "主动会话": "读取 / 操作 agent 会话。依赖 agent_wrapper，基础模式不含。",
    "服务信息": "服务自身的信息类 Job，无副作用；其中 health_check 与 status 是必留项。",
    "其他 Job": "官方新增、分组表里还没归档的 Job。",
}

# ---------------- 密钥字段 ----------------
# 从配置里读出来的密钥**不放进控件**：控件里存的本来就是真值，星号只是渲染，所以星号
# 数量等于密钥长度——.env 里写着 123，界面上就是 ***，长度直接泄漏。改成填一个定长
# 占位符，长度不再有意义；用户自己敲的照常按真实长度掩码（那是他自己输的）。
KEY_MASK_PLACEHOLDER = "*" * 40


def key_field_untouched(field_text: str) -> bool:
    """用户有没有动过密钥字段（没动过＝还是占位符，或他自己清空了）。"""
    text = (field_text or "").strip()
    return not text or text == KEY_MASK_PLACEHOLDER


def key_field_value(field_text: str, stored: str) -> str:
    """字段当前**代表**的密钥：没动过就用 .env 里存的那份。"""
    return stored if key_field_untouched(field_text) else (field_text or "").strip()

FEATURES = {
    "auto_memory": {
        "name": "Auto Memory",
        "official": True,
        "requires": "LLM",
        "effect": "把对话整理为 daily 记忆卡片",
        "impact": "每批对话产生模型调用；更及时也更耗 token",
    },
    "auto_memory_cc": {
        "name": "Auto Memory CC",
        "official": True,
        "requires": "Claude Code + LLM",
        "effect": "从 Claude Code 会话生成 daily 记忆",
        "impact": "不用 Claude Code 时没有价值；被调用时产生模型费用",
    },
    "auto_resource": {
        "name": "Auto Resource",
        "official": True,
        "requires": "LLM；图像需视觉模型",
        "effect": "监听 resource 并自动生成资料卡片",
        "impact": "大文件或批量资料可能显著增加 token、内存和处理时间",
    },
    "auto_dream": {
        "name": "Auto Dream",
        "official": True,
        "requires": "LLM",
        "effect": "每天把变化的 daily 提炼、关联和纠正到 digest",
        "impact": "抽取一次且每个 unit 再调用 Agent；默认最多 5 个 unit",
    },
    "proactive_read": {
        "name": "Proactive Read",
        "official": True,
        "requires": "已有兴趣主题",
        "effect": "读取已有的主动主题",
        "impact": "读取本身低成本；新主题由后台 job 定时刷新（不对外服务）",
    },
    "chat": {
        "name": "ReMe Chat",
        "official": True,
        "requires": "LLM",
        "effect": "提供 ReMe 内部只读 Agent 聊天入口",
        "impact": "Codex/DSH 已有 Agent 时通常不需要，会增加模型调用",
    },
    "embedding": {
        "name": "Embedding",
        "official": False,
        "requires": "Embedding 模型或 API",
        "effect": "增强近义、中英混合和改写召回",
        "impact": "新增/修改和查询需要向量计算；可能产生 API 费用",
    },
    "faiss": {
        "name": "FAISS HNSW",
        "official": False,
        "requires": "Embedding",
        "effect": "大量向量时加速近邻检索",
        "impact": "增加索引内存和重建时间；小库收益有限",
    },
    "studio": {
        "name": "ReMe Studio",
        "official": True,
        "requires": "reme_studio",
        "effect": "浏览、编辑、搜索和查看运行状态",
        "impact": "少量 Web 服务开销，不调用 LLM",
    },
    "mcp": {
        "name": "MCP Server",
        "official": True,
        "requires": "无",
        "effect": "让 Codex 和其他 MCP 客户端使用 ReMe 工具",
        "impact": "只注册工具；实际成本由调用的 Job 决定",
    },
}

DEFAULT_CONFIG = {
    "reme_root": DEFAULT_REME_ROOT,
    "mode": "minimal",
    "start_on_launch": False,
    "start_tunnels_with_reme": False,
    # G4.2 条款 5：退出时的清理勾选（持久化、默认不清理——服务与隧道越过托盘生命周期继续运行）
    "quit_stop_reme": False,
    "quit_stop_tunnels": False,
    "probe_interval_sec": 300,
    "probe_interval_user_set": False,
    "custom": {
        "auto_memory": True,
        "auto_memory_cc": False,
        "auto_resource": False,
        "auto_dream": True,
        "proactive_read": True,
        "chat": False,
        "embedding": False,
        "faiss": False,
        "studio": True,
        "mcp": True,
    },
    "llm": {
        "base_url": "",
        "model": "",
        "max_tokens": 65536,
        "thinking_enable": False,
        "reasoning_effort": "",
        "probe_ok": False,
        "probe_detail": "未测试",
    },
    "embedding": {
        "base_url": "",
        "model": "text-embedding-v4",
        "dimensions": 1024,
        "probe_ok": False,
        "probe_detail": "未测试",
    },
    "pipeline": {
        "scan_days": 2,
        "max_units": 5,
        "dream_cron": "0 23 * * *",
    },
    "expose": {
        "custom": False,
        # 出厂默认＝「默认勾选集」的内置副本；真正的候选名单在运行时由官方 default.yaml 推导
        "jobs": list(EXPOSE_DEFAULT_FALLBACK),
    },
    "targets": [
        {
            "name": "Ubuntu24.04",
            "user": "ubuntu",
            "host": "192.168.1.100",
            "port": 22,
            "key": "",
            "remote_port": 22333,
            "enabled": True,
        }
    ],
}

MINIMAL_FEATURES = {
    "auto_memory": False,
    "auto_memory_cc": False,
    "auto_resource": False,
    "auto_dream": False,
    "proactive_read": False,
    "chat": False,
    "embedding": False,
    "faiss": False,
    "studio": True,
    "mcp": True,
}
FULL_FEATURES = {key: bool(item["official"]) for key, item in FEATURES.items()}
PRESET_LLM = {"max_tokens": 65536, "thinking_enable": False, "reasoning_effort": ""}
PRESET_PIPELINE = {"scan_days": 2, "max_units": 5, "dream_cron": "0 23 * * *"}
PRESET_EMBEDDING = {"model": "text-embedding-v4", "dimensions": 1024}
# 只在读不到 ReMe 生成的 app.yaml 时兜底（比如还没安装 ReMe）。基础模式真正的 job 名单
# 由 existing_job_names() 从 app.yaml 读——那份配置里其实有二十多个 job，不是这五个。
MINIMAL_JOBS = ("search", "read", "write", "edit", "traverse")
FEATURE_GROUPS = (
    ("记忆的产生", ("auto_memory", "auto_memory_cc", "auto_resource", "auto_dream", "proactive_read")),
    ("检索与成本", ("embedding", "faiss")),
    ("界面与接入", ("chat", "studio", "mcp")),
)


def preset_features(mode: str) -> dict:
    if mode == "minimal":
        return dict(MINIMAL_FEATURES)
    return dict(FULL_FEATURES)


# ---------------- 设置窗口状态逻辑（纯函数，可独立测试） ----------------
BASELINE_SAVED = "saved"  # 基线 = 磁盘上已保存的配置（自定义模式打开时的起点）


def _strip_secret_fields(cfg_like: dict) -> None:
    """移除 config.json 字典结构中的明文密钥字段（密钥仅存于 .env）。"""
    for section in ("llm", "embedding"):
        block = cfg_like.get(section)
        if isinstance(block, dict):
            block.pop("api_key", None)


def settings_new_draft(cfg: dict, root_value: str) -> dict:
    mode = cfg["mode"]
    draft = {
        "mode": mode,
        "baseline": mode if mode != "custom" else BASELINE_SAVED,
        "features": deep_copy(cfg["custom"]),
        "llm": deep_copy(cfg["llm"]),
        "embedding": deep_copy(cfg["embedding"]),
        "pipeline": deep_copy(cfg["pipeline"]),
        "expose": deep_copy(cfg["expose"]),
        "reme_root": root_value,
        "key_dirty": {"llm": False, "embedding": False},
    }
    _strip_secret_fields(draft)
    return draft


def settings_display_features(draft: dict) -> dict:
    """What the checkboxes show: the draft in custom mode, the preset otherwise."""
    if draft["mode"] == "custom":
        return draft["features"]
    return preset_features(draft["mode"])


def settings_load_mode(draft: dict, mode: str, saved_cfg: dict, saved_root: str, saved_mode: str) -> bool:
    """Switch the capability set for `mode`; keep everything the user has filled in.

    Endpoints, model names, keys, dimensions and tuning values are account-level data that
    is valid in every mode, so switching modes must not wipe them — only the capability set
    (which features are on) changes. Returns True when the mode actually changed.
    """
    if mode == draft["mode"]:
        return False
    draft["mode"] = mode
    draft["baseline"] = mode if mode != "custom" else BASELINE_SAVED
    draft["features"] = preset_features(mode) if mode != "custom" else deep_copy(saved_cfg["custom"])
    return True


def settings_baseline_values(draft: dict, saved_cfg: dict) -> dict:
    """Values “回到基线” restores.

    Credentials are deliberately excluded: base URLs, model names and API keys are never
    reset, because they belong to the user's account rather than to a mode.
    """
    baseline = draft.get("baseline", BASELINE_SAVED)
    if baseline == BASELINE_SAVED:
        return {
            "features": deep_copy(saved_cfg["custom"]),
            "llm_params": dict(PRESET_LLM),
            "embedding_space": dict(PRESET_EMBEDDING),
            "pipeline": deep_copy(saved_cfg["pipeline"]),
            "expose": deep_copy(saved_cfg["expose"]),
        }
    return {
        "features": preset_features(baseline),
        "llm_params": dict(PRESET_LLM),
        "embedding_space": dict(PRESET_EMBEDDING),
        "pipeline": dict(PRESET_PIPELINE),
        "expose": {"custom": False, "jobs": list(EXPOSE_DEFAULT_FALLBACK)},
    }


def settings_baseline_label(draft: dict) -> str:
    baseline = draft.get("baseline", BASELINE_SAVED)
    if baseline == BASELINE_SAVED:
        return "已保存配置"
    return MODE_NAMES.get(baseline, baseline)


def settings_matches_preset(draft: dict, mode: str) -> bool:
    """模式身份 = **能力集合**（哪些功能与后台 Job 开着），公共设置不参与判断。

    以前这里把 token 预算、思考强度、Embedding 维度/模型、整理参数、MCP 允许列表一起比，
    结果是「在全功能模式下只调了个思考强度」也被判定与预设不同而降级为自定义——用户无法预期。
    这些参数与地址/模型/Key 一样属于**公共设置**：在哪个模式下都成立，改它们不该改变模式。
    """
    features = draft.get("features") or {}
    preset = preset_features(mode)
    return all(bool(features.get(key)) == bool(preset[key]) for key in FEATURES)


def settings_collapse_mode(draft: dict) -> str | None:
    """Mode is derived from the values: if the draft equals a preset, that IS the mode.

    Returns the collapsed mode name, or None when the draft is a genuine custom set.
    """
    if draft["mode"] != "custom":
        return None
    for mode in ("minimal", "full"):
        if settings_matches_preset(draft, mode):
            draft["mode"] = mode
            draft["baseline"] = mode
            return mode
    return None


def settings_materialize_display(draft: dict) -> None:
    """Make the draft mirror what the window currently shows for a fixed preset.

    The window is the source of truth while editing (the UI collects widget values before
    every change); this helper exists so tests and other callers can reproduce that state
    without a window.
    """
    if draft["mode"] == "custom":
        return
    draft["features"] = preset_features(draft["mode"])
    draft["pipeline"] = dict(PRESET_PIPELINE)
    draft["expose"] = {"custom": False, "jobs": list(EXPOSE_DEFAULT_FALLBACK)}


def settings_apply_edit(draft: dict, section: str, key: str, value,
                        saved_cfg: dict) -> tuple[bool, str | None]:
    """Apply one edit.

    The caller must first make the draft mirror the window (the UI collects every widget
    value, so text the user just typed is preserved and never overwritten by a stale copy).

    Returns (degraded_to_custom, collapsed_mode): a fixed preset degrades to custom, and a
    custom draft that becomes identical to a preset collapses back to that preset so the
    mode label always matches the content.
    """
    degraded = False
    if draft["mode"] != "custom" and section == "feature":
        # 只有改「能力项」才离开固定预设；改参数/凭据/整理参数/MCP 允许列表都留在预设里
        # （保留下当前显示/刚输入的值，用磁盘旧值覆盖是不行的）
        previous = draft["mode"]
        draft["mode"] = "custom"
        draft["baseline"] = previous
        degraded = True
    if section == "feature":
        draft["features"][key] = bool(value)
        if key == "embedding" and not value:
            draft["features"]["faiss"] = False  # FAISS 依赖 Embedding
    elif section in ("llm", "embedding", "pipeline"):
        draft[section][key] = value
        if section == "llm" and key in ("base_url", "model", "thinking_enable", "reasoning_effort"):
            # 参数一变，上次的测试结论就不再代表当前配置——否则状态条会一直显示"就绪"
            draft["llm"]["probe_ok"] = False
            draft["llm"]["probe_detail"] = "未测试"
    elif section == "expose":
        if key == "custom":
            draft["expose"]["custom"] = bool(value)
        else:
            jobs = set(draft["expose"]["jobs"])
            jobs.add(key) if value else jobs.discard(key)
            draft["expose"]["jobs"] = [job for job in servable_job_names() if job in jobs]
    return degraded, settings_collapse_mode(draft)


def settings_resettable(draft: dict, saved_cfg: dict) -> set:
    """Which “回到基线” affordances apply right now.

    与基线对比的部分：能力集合 + 参数 + 整理参数 + MCP 允许列表；**凭据永远不可重置**。
    注意固定预设也要走这套比较：模式现在只由能力项决定，预设里照样可能有被调过的参数
    （以前这里对非自定义模式直接返回空集，用户改了参数就没法一键还原）。
    """
    base = settings_baseline_values(draft, saved_cfg)
    names = set()
    # 用"将要写入的能力集"（窗口显示值）而不是草稿里可能还没同步的那份：
    # 固定预设下窗口显示的是预设能力集，而草稿在第一次 collect 之前还留着保存下来的自定义集合。
    pending_features = settings_display_features(draft)
    for key in FEATURES:
        if bool(pending_features.get(key)) != bool(base["features"].get(key)):
            names.add(f"feature:{key}")
    if draft["pipeline"] != base["pipeline"]:
        names.add("pipeline")
    if any(draft["llm"].get(key) != base["llm_params"].get(key) for key in PRESET_LLM):
        names.add("llm")
    if draft["llm"].get("max_tokens") != base["llm_params"].get("max_tokens"):
        names.add("llm_tokens")
    if any(draft["embedding"].get(key) != base["embedding_space"].get(key)
           for key in PRESET_EMBEDDING):
        names.add("embedding")
    if draft["embedding"].get("dimensions") != base["embedding_space"].get("dimensions"):
        names.add("embedding_dims")
    if draft["expose"] != base["expose"]:
        names.add("expose")
    return names


def _strip_probe(section: dict) -> dict:
    """剔除探测副作用字段：probe_ok / probe_detail 是「测试连接」写进草稿的运行状态，
    不是用户的可保存改动——计数与悬浮明细都必须把它们排除（否则点了测试就永远"待保存"）。"""
    return {k: v for k, v in section.items() if k not in ("probe_ok", "probe_detail")}


def settings_changed_items(draft: dict, saved_cfg: dict, saved_root: str, saved_mode: str,
                           targets: list) -> list:
    """Differences against what is currently saved on disk (not against defaults).

    能力集要比较「**将要写入的**」与「**当前生效的**」：
      * 将要写入 = 窗口显示的能力集（固定预设下就是该预设的能力集）；
      * 当前生效 = 当前模式对应的能力集（固定预设用它自己的，自定义才用保存下来的 custom）。
    否则固定预设下刚打开窗口就会把预设与旧 custom 的差异列成"未保存改动"（误报）。
    LLM / Embedding 的比较剔除探测副作用字段，与 settings_pending_details 同一口径。
    """
    items = []
    if draft["mode"] != saved_mode:
        items.append("模式")
    pending_features = settings_display_features(draft)
    effective_features = (saved_cfg["custom"] if saved_mode == "custom"
                          else preset_features(saved_mode))
    for key in FEATURES:
        if bool(pending_features.get(key)) != bool(effective_features.get(key)):
            items.append(FEATURES[key]["name"])
    key_dirty = draft.get("key_dirty") or {}
    if _strip_probe(draft["llm"]) != _strip_probe(saved_cfg["llm"]) or key_dirty.get("llm"):
        items.append("LLM 与模型")
    if _strip_probe(draft["embedding"]) != _strip_probe(saved_cfg["embedding"]) or key_dirty.get("embedding"):
        items.append("Embedding（语义检索）")
    if draft["pipeline"] != saved_cfg["pipeline"]:
        items.append("记忆管道")
    if draft["expose"] != saved_cfg["expose"]:
        items.append("MCP 工具暴露")
    if draft["reme_root"] != saved_root:
        items.append("ReMe 目录")
    if targets != saved_cfg.get("targets", []):
        items.append("ssh 隧道目标")
    return items


def _format_pending_value(section: str, key: str, value) -> str:
    """把单个字段值格式化成人能读的短文本（差异列表右列/左列共用）。"""
    if isinstance(value, bool):
        return "开启" if value else "停用"
    if isinstance(value, list):
        return f"{len(value)} 项" + (f"（{'、'.join(str(x) for x in value[:3])}{'…' if len(value) > 3 else ''}）" if value else "")
    text = str(value)
    lower = text.lower()
    if "key" in key.lower() or ("token" in lower and len(text) > 12):
        text = "•" * 8 if text else "（空）"
    if key == "reasoning_effort":
        text = EFFORT_LABELS.get(text, text) or "不设置"
    if key == "mode":
        text = MODE_NAMES.get(text, text)
    if len(text) > 46:
        text = text[:45] + "…"
    return text or "（空）"


# 悬浮明细的大节顺序与字段标签：严格对应面板的大标题与选项小标题，按面板顺序排列方便对照修改。
PENDING_SECTION_ORDER = (
    "运行与模式", "LLM 与模型", "Embedding（语义检索）",
    "记忆管道", "MCP 工具暴露", "自定义模式功能", "ssh 隧道目标",
)
PENDING_FIELD_LABELS = {
    "mode": "模式",
    "reme_root": "ReMe 目录",
    "base_url": "Base URL",
    "model": "模型",
    "api_key": "API Key",
    "max_tokens": "max_tokens",
    "thinking_enable": "允许内部思考",
    "reasoning_effort": "思考强度",
    "dimensions": "维度",
    "scan_days": "扫描天数",
    "max_units": "每次最沉淀",
    "dream_cron": "整理计划",
    "custom": "自定义选择",
    "jobs": "暴露的 Job",
    "targets": "ssh 目标",
}


def settings_pending_details(draft: dict, saved_cfg: dict, saved_root: str, saved_mode: str,
                             targets: list) -> list[tuple[str, str, str, str]]:
    """字段级未保存差异：[(大节名, 选项小标题, 旧值文本, 新值文本), …]，供悬浮明细用。

    与 settings_changed_items() 同一套比较口径（对比磁盘已保存值、剔除探测副作用）。
    排版跟随面板：大节按 PENDING_SECTION_ORDER（即面板大标题顺序），节内先按面板
    出现顺序、功能开关按 FEATURE_GROUPS 分组，字段显示面板上的小标题。
    """
    grouped: dict[str, list[tuple[str, str, str]]] = {}

    def add(section: str, key: str, old, new, label: str | None = None) -> None:
        grouped.setdefault(section, []).append(
            (label or PENDING_FIELD_LABELS.get(key, key),
             _format_pending_value(section, key, old),
             _format_pending_value(section, key, new)))

    def walk(section: str, new: dict, old: dict) -> None:
        for key in list(new) + [k for k in old if k not in new]:
            nv, ov = new.get(key, "（新增）"), old.get(key, "（新增）")
            if nv != ov and key not in ("probe_ok", "probe_detail"):
                add(section, key, ov, nv)

    # ---- 1. 运行与模式 ----
    if draft["mode"] != saved_mode:
        add("运行与模式", "mode", saved_mode, draft["mode"])
    if draft["reme_root"] != saved_root:
        add("运行与模式", "reme_root",
            str(saved_root or "（空）"), str(draft["reme_root"] or "（空）"))
    # ---- 6. 自定义模式功能（按面板的 FEATURE_GROUPS 分组顺序）----
    pending_features = settings_display_features(draft)
    effective_features = (saved_cfg["custom"] if saved_mode == "custom"
                          else preset_features(saved_mode))
    for _group_name, keys in FEATURE_GROUPS:
        for key in keys:
            new_on, old_on = bool(pending_features.get(key)), bool(effective_features.get(key))
            if new_on != old_on:
                add("自定义模式功能", key, old_on, new_on, label=FEATURES[key]["name"])
    # ---- 2/3. LLM 与模型 / Embedding ----
    key_dirty = draft.get("key_dirty") or {}
    if _strip_probe(draft["llm"]) != _strip_probe(saved_cfg["llm"]):
        walk("LLM 与模型", _strip_probe(draft["llm"]), _strip_probe(saved_cfg["llm"]))
    if key_dirty.get("llm"):
        add("LLM 与模型", "api_key", "", "updated")
    if _strip_probe(draft["embedding"]) != _strip_probe(saved_cfg["embedding"]):
        walk("Embedding（语义检索）", _strip_probe(draft["embedding"]), _strip_probe(saved_cfg["embedding"]))
    if key_dirty.get("embedding"):
        add("Embedding（语义检索）", "api_key", "", "updated")
    # ---- 4. 记忆管道 ----
    if draft["pipeline"] != saved_cfg["pipeline"]:
        walk("记忆管道", draft["pipeline"], saved_cfg["pipeline"])
    # ---- 5. MCP 工具暴露 ----
    if draft["expose"] != saved_cfg["expose"]:
        walk("MCP 工具暴露", draft["expose"], saved_cfg["expose"])
    # ---- 7. ssh 隧道目标 ----
    if targets != saved_cfg.get("targets", []):
        add("ssh 隧道目标", "targets", f"{len(saved_cfg.get('targets', []))} 项", f"{len(targets)} 项")

    details: list[tuple[str, str, str, str]] = []
    for sec in PENDING_SECTION_ORDER:
        for label, ov, nv in grouped.get(sec, []):
            details.append((sec, label, ov, nv))
    return details


def settings_gating(draft: dict, service_up: bool, llm_ready: bool) -> dict:
    """Every enable/disable decision in one place, keyed by capability (not by section)."""
    features = settings_display_features(draft)
    custom = draft["mode"] == "custom"
    return {
        "editable": custom,
        "features": features,
        "model_features": any(features.get(key) for key in
                              ("auto_memory", "auto_memory_cc", "auto_resource", "auto_dream", "chat")),
        "embedding_fields": bool(features.get("embedding")),
        "dream_fields": bool(features.get("auto_dream")),
        # 能不能勾＝这个 job 在当前模式 / 功能开关下**真的存在**（一条规则代替了以前
        # 三处手写条件：mcp 开关、基础模式名单、auto_* 功能对应关系）
        "job_enabled": {
            job: bool(features.get("mcp")) and job in existing_job_names(draft["mode"], features)
            for job in servable_job_names()
        },
        "dream_button": bool(features.get("auto_dream")) and service_up and llm_ready,
        "reindex_button": service_up,
        "reindex_scopes": (["all", "embedding", "bm25"] if features.get("embedding") else ["all", "bm25"]),
    }


def settings_reset_feature(draft: dict, key: str, saved_cfg: dict) -> None:
    base = settings_baseline_values(draft, saved_cfg)
    draft["features"][key] = bool(base["features"].get(key))
    if not draft["features"][key] and key == "embedding":
        draft["features"]["faiss"] = False


def settings_reset_section(draft: dict, section: str, saved_cfg: dict) -> None:
    base = settings_baseline_values(draft, saved_cfg)
    if section == "llm":
        # 只重置参数，保留端点与 Key；参数一变，上次的测试结论随之作废
        draft["llm"].update(base["llm_params"], probe_ok=False, probe_detail="未测试")
    elif section == "embedding":
        draft["embedding"].update(base["embedding_space"], probe_ok=False, probe_detail="未测试")
    elif section == "pipeline":
        draft["pipeline"] = deep_copy(base["pipeline"])
    elif section == "expose":
        draft["expose"] = deep_copy(base["expose"])


def settings_reset_field(draft: dict, section: str, key: str, saved_cfg: dict) -> None:
    base = settings_baseline_values(draft, saved_cfg)
    source = {"llm": base["llm_params"], "embedding": base["embedding_space"],
              "pipeline": base["pipeline"]}.get(section)
    if source is not None and key in source:
        draft[section][key] = source[key]


def settings_reset_all(draft: dict, saved_cfg: dict) -> None:
    base = settings_baseline_values(draft, saved_cfg)
    draft["features"] = deep_copy(base["features"])
    draft["llm"].update(base["llm_params"], probe_ok=False, probe_detail="未测试")  # 端点/模型/Key 保留
    draft["embedding"].update(base["embedding_space"], probe_ok=False, probe_detail="未测试")
    draft["pipeline"] = deep_copy(base["pipeline"])
    draft["expose"] = deep_copy(base["expose"])


# log_kit：1MB×3 滚动 + 升级窗口回退 FileHandler（模板 make_logger 内部完成，含 mkdir）。
# open_log_dir 是模板给的「打开日志目录」闭包，已接到托盘「打开区」。
# 日志初始化失败绝不能弄死主流程（模板 log_kit 自己承诺「任何日志失败都静默」）：日志目录
# 路径被另一实例/升级窗口占住时 make_logger 会抛，这里退化为无操作闭包——托盘照常启动，
# 只是这一轮没有日志文件。
# 日志初始化失败的原因（None = 正常）。启动失败弹窗文案会据此说明「日志目录也不可写」。
LOG_INIT_ERROR = None


def _noop_log(*parts):
    """print 形态的无操作日志：接受任意个位置参数。"""
    return None


def _noop_open_log_dir():
    return None


try:
    log, open_log_dir = make_logger(LOG_DIR)
    # log_kit 1.0.5 起初始化失败在模板层静默（NullHandler + LAST_INIT_ERROR）；
    # 工具侧仍要保留「可见的失败信号 + LOG_INIT_ERROR」诊断契约，故把它转成异常走同一兜底。
    if getattr(_log_kit, "LAST_INIT_ERROR", ""):
        raise RuntimeError(_log_kit.LAST_INIT_ERROR)
except Exception as exc:  # noqa: BLE001 - 日志永远不能把主流程弄死
    LOG_INIT_ERROR = exc
    try:
        print("log init failed: %s" % exc, file=sys.stderr, flush=True)
    except Exception:
        pass
    log, open_log_dir = _noop_log, _noop_open_log_dir


def write_log_file(name: str, text: str) -> Path:
    """把一次诊断（--smoke / --ui-check / --release / --lang-audit）的结论落到 ``DIAG_LOG_DIR``。

    以前这些文件写在程序目录根部，仓库根就被 smoke.log、ui-check.log、lang-audit.log
    这些「跑一次留一个」的文件堆满了。它们属于「跑完即弃」：进分发包的 log/，仓库根只留
    需要长期维护的文件，构建时也只需清一个目录。

    注意别用 LOG_DIR（那是应用自己的日志目录，在 %LOCALAPPDATA% 下）：诊断输出要跟着
    这次运行的那个包走，构建脚本才找得到、也才清得掉。
    """
    DIAG_LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = DIAG_LOG_DIR / name
    path.write_text(text, encoding="utf-8")
    return path


def deep_copy(value):
    return json.loads(json.dumps(value, ensure_ascii=False))


def clamp_int(value, low: int, high: int, fallback: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, number))


def validate_cron(value) -> str:
    text = str(value or "").strip()
    return text if CRON_RE.match(text) else "0 23 * * *"


def normalize_advanced(cfg: dict) -> None:
    llm = cfg.setdefault("llm", {})
    llm["base_url"] = str(llm.get("base_url") or "").strip()
    llm["model"] = str(llm.get("model") or "").strip()
    llm["max_tokens"] = clamp_int(llm.get("max_tokens"), 512, 131072, 65536)
    llm["thinking_enable"] = bool(llm.get("thinking_enable"))
    llm["reasoning_effort"] = str(llm.get("reasoning_effort") or "").strip()
    llm["probe_ok"] = bool(llm.get("probe_ok"))
    llm["probe_detail"] = str(llm.get("probe_detail") or "未测试")
    pipe = cfg.setdefault("pipeline", {})
    pipe["scan_days"] = clamp_int(pipe.get("scan_days"), 1, 14, 2)
    pipe["max_units"] = clamp_int(pipe.get("max_units"), 1, 20, 5)
    pipe["dream_cron"] = validate_cron(pipe.get("dream_cron"))
    expose = cfg.setdefault("expose", {})
    expose["custom"] = bool(expose.get("custom"))
    # 这里**不校验 job 名是否存在**：本函数在 CFG 绑定之前就会被调用，而名单要靠 CFG 里的
    # reme_root 才能读出来。校验放在 expose_values() 与写盘前，那是 CFG 已经就位的地方。
    # 「勾了配置项但一项都没勾」是合法状态（＝不写白名单），所以只在键缺失时才补默认值。
    if not isinstance(expose.get("jobs"), list):
        expose["jobs"] = list(EXPOSE_DEFAULT_FALLBACK)
    else:
        expose["jobs"] = [item for item in expose["jobs"]
                          if isinstance(item, str) and item.strip()]
    emb = cfg.setdefault("embedding", {})
    emb["base_url"] = str(emb.get("base_url") or "").strip()
    emb["model"] = str(emb.get("model") or PRESET_EMBEDDING["model"]).strip()
    emb["dimensions"] = clamp_int(emb.get("dimensions"), 64, 8192, PRESET_EMBEDDING["dimensions"])
    emb["probe_ok"] = bool(emb.get("probe_ok"))
    emb["probe_detail"] = str(emb.get("probe_detail") or "未测试")


def llm_values() -> dict:
    llm = CFG.get("llm") or {}
    return {
        "base_url": str(llm.get("base_url") or "").strip(),
        "model": str(llm.get("model") or "").strip(),
        "max_tokens": clamp_int(llm.get("max_tokens"), 512, 131072, 65536),
        "thinking_enable": bool(llm.get("thinking_enable")),
        "reasoning_effort": str(llm.get("reasoning_effort") or "").strip(),
    }


def pipeline_values() -> dict:
    pipe = CFG.get("pipeline") or {}
    return {
        "scan_days": clamp_int(pipe.get("scan_days"), 1, 14, 2),
        "max_units": clamp_int(pipe.get("max_units"), 1, 20, 5),
        "dream_cron": validate_cron(pipe.get("dream_cron")),
    }


_OFFICIAL_JOBS_CACHE: dict = {"key": None, "jobs": {}}


def official_jobs() -> dict:
    """官方 default.yaml 声明的全部 job —— 真实 job 名的唯一来源。

    带 mtime 缓存：每次刷新界面都会问一次，不能每次都重解析 21 KB 的 YAML。
    """
    path = official_default_path()
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        key = (str(path), None)
    if _OFFICIAL_JOBS_CACHE["key"] != key:
        declared: dict = {}
        try:
            if path.is_file():
                config = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                found = config.get("jobs")
                if isinstance(found, dict):
                    declared = found
        except (OSError, yaml.YAMLError) as exc:
            log(f"official default config unreadable ({path}): {exc}")
        _OFFICIAL_JOBS_CACHE["key"] = key
        _OFFICIAL_JOBS_CACHE["jobs"] = declared
    return _OFFICIAL_JOBS_CACHE["jobs"]


def is_servable(spec) -> bool:
    """这个 job 能否被服务层注册。

    判据就是 base_service.add_jobs() 的那一条（`reme/components/service/base_service.py`）：
    `not job.enabled or not job.enable_serve` 的 job 若被写进白名单会 raise ValueError；
    background / cron 的 job 被强制 enable_serve=False，永远不会对外服务；**显式声明
    `enable_serve: false` 的 base job**（例如靠调度跑的 proactive_refresh）同样不对外服务。
    三类都不可服务，必须挡在白名单之外。两个开关都用 `not spec.get(..., True)` 判定，
    与 `not job.enabled` / `not job.enable_serve` 完全等价（`0` / `None` 也算关闭），
    缺省 True 保持「未声明即可服务」的既有语义。
    """
    if not isinstance(spec, dict):
        return True
    if not spec.get("enabled", True):
        return False
    if not spec.get("enable_serve", True):
        return False
    return spec.get("backend") not in ("background", "cron")


def servable_job_names() -> tuple:
    """允许列表的**全部候选**：官方声明、且服务层加得进去的 job，按分组表排好。

    官方将来新增、而分组表还没收录的名字会附在末尾——宁可多列一个，也不静默漏掉。
    """
    declared = official_jobs()
    if not declared:
        return EXPOSE_JOBS_FALLBACK
    names = {name for name, spec in declared.items() if is_servable(spec)}
    grouped = tuple(job for _group, jobs in EXPOSE_JOB_GROUPS for job in jobs if job in names)
    extra = tuple(sorted(name for name in names if name not in grouped))
    return grouped + extra


def custom_job_removals(mode: str, selected: dict) -> set:
    """当前功能选择会砍掉哪些 job —— generate_mode_config 与界面（existing_job_names）共用这一份规则。

    以前两处各写一份，界面上标着「可用」的 job 在生成出来的配置里可能并不存在，
    白名单一旦引用它就会让 ReMe 起不来。

    mode 决定 agent_wrapper 是否被 pop：session_read/status/append 依赖它，pop 后必须
    一并移除，否则配置里留下悬空的 agent_wrapper 引用。
    """
    removals = set()
    if mode == "full":
        llm_needed = True
    elif mode != "custom":
        llm_needed = False
    else:
        # 与 mode_needs_llm 的 custom 分支同口径，但用传入的 selected（界面会用合成选择调用）。
        llm_needed = any(selected.get(key) for key in
                         ("auto_memory", "auto_memory_cc", "auto_resource", "auto_dream", "chat"))
    if not llm_needed:
        removals.update({"session_read", "session_status", "session_append"})
    if not selected.get("auto_memory"):
        removals.add("auto_memory")
    if not selected.get("auto_memory_cc"):
        removals.add("auto_memory_cc")
    if not selected.get("auto_resource"):
        removals.update({"resource_watch_loop", "auto_resource"})
    if not selected.get("auto_dream"):
        removals.update({"dream_cron", "auto_dream"})
    if not selected.get("proactive_read"):
        removals.add("proactive_read")
    if not selected.get("chat"):
        removals.add("chat")
    return removals


def existing_job_names(mode: str, selected: dict | None = None) -> set:
    """该模式下**真正会存在**的 job 名，用来灰显勾选框。

    全部由官方 default.yaml + 功能开关推导，**不再读回生成出来的配置**：读回来就又绕成
    「文件可能过时」，而这正是白名单会写进不存在名字的根源。基础模式与自定义模式只差
    一组功能开关，所以走的是同一条推导路径。
    """
    declared = official_jobs()
    if not declared:
        return set(MINIMAL_JOBS)
    if mode == "full":
        return set(declared)
    if mode == "custom":
        features = selected if selected is not None else CFG.get("custom") or {}
    else:
        features = preset_features(mode)
    return set(declared) - custom_job_removals(mode, features)


def default_expose_jobs() -> list:
    """默认勾选：可服务名单里去掉会改删记忆、或代价明显的那几项。"""
    return [job for job in servable_job_names() if job not in EXPOSE_DEFAULT_OFF]


def expose_job_rows() -> tuple:
    """按分组返回要显示的 (组名, (job, ...))，组内只保留当前候选名单里的 job。"""
    names = set(servable_job_names())
    rows = []
    for group_name, jobs in EXPOSE_JOB_GROUPS:
        kept = tuple(job for job in jobs if job in names)
        if kept:
            rows.append((group_name, kept))
    known = {job for _group, jobs in EXPOSE_JOB_GROUPS for job in jobs}
    extra = tuple(job for job in servable_job_names() if job not in known)
    if extra:
        rows.append(("其他 Job", extra))
    return tuple(rows)


def expose_values() -> dict:
    """写进配置的暴露设置。

    顺手丢掉已经不存在的 job 名——老配置里的旧 job 名（例如已改名的 `proactive`）就是这样
    退场的，留着它下次生成配置会让 ReMe 起不来。
    """
    expose = CFG.get("expose") or {}
    jobs = [item for item in (expose.get("jobs") or []) if isinstance(item, str) and item.strip()]
    allowed = set(servable_job_names())
    return {"custom": bool(expose.get("custom")),
            "jobs": [job for job in jobs if job in allowed]}


def embedding_values() -> dict:
    emb = CFG.get("embedding") or {}
    return {
        "base_url": str(emb.get("base_url") or "").strip(),
        "model": str(emb.get("model") or PRESET_EMBEDDING["model"]).strip(),
        "dimensions": clamp_int(emb.get("dimensions"), 64, 8192, PRESET_EMBEDDING["dimensions"]),
        "probe_ok": bool(emb.get("probe_ok")),
        "probe_detail": str(emb.get("probe_detail") or "未测试"),
    }


def cron_echo(expr: str) -> str:
    """Turn a cron string into a plain-language line, or say it will fall back."""
    text = str(expr or "").strip()
    for known, label in CRON_PRESETS:
        if text == known:
            return f"下次整理：{label.split('（')[0]}"
    if not CRON_RE.match(text):
        return "cron 格式不正确，将回退为每天 23:00"
    parts = text.split()
    try:
        minute, hour = int(parts[0]), int(parts[1])
        return f"下次整理：每天 {hour:02d}:{minute:02d}"
    except (ValueError, IndexError):
        return "下次整理：按自定义计划执行"


def daily_stats(scan_days: int) -> tuple[int, int]:
    """Count daily files and characters inside the scan window (real workspace data)."""
    root = reme_root() / "workspace" / "daily"
    if not root.is_dir():
        return 0, 0
    days = sorted((item for item in root.glob("2*-*-*") if item.is_dir()), reverse=True)[:max(1, scan_days)]
    targets = [item for day in days for item in day.glob("*.md")]
    targets += [root / f"{day.name}.md" for day in days if (root / f"{day.name}.md").is_file()]
    chars = 0
    for path in targets:
        try:
            chars += len(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
    return len(targets), chars


def cosine_similarity(left: list, right: list) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    norm_left = math.sqrt(sum(a * a for a in left))
    norm_right = math.sqrt(sum(b * b for b in right))
    if not norm_left or not norm_right:
        return 0.0
    return dot / (norm_left * norm_right)


def extract_json_object(text: str):
    """Pull the first JSON object out of a model reply, tolerating ``` fences."""
    cleaned = re.sub(r"```(?:json)?", "", text or "").strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(cleaned[start:end + 1])
    except Exception:  # noqa: BLE001 - callers only care whether it parsed
        return None


def test_embedding(base_url: str, model: str, api_key: str, dimensions: int) -> tuple[bool, str, bool]:
    """Verify the endpoint serves embeddings, honours the dimension, and ranks a paraphrase
    above an unrelated sentence — a retrieval sanity check rather than a bare ping."""
    if not base_url or not model:
        return False, "请先填写 Embedding 的地址与模型", False
    samples = ["猫喜欢吃鱼", "小猫爱吃鱼", "今天股市大涨"]
    url = base_url.rstrip("/") + "/embeddings"
    started = time.time()
    ok, data = http_json(url, {"model": model, "input": samples, "dimensions": dimensions},
                         timeout=60.0, api_key=api_key)
    dimension_note = ""
    if not ok and "400" in str(data):
        # 部分端点不接受 dimensions 参数，去掉参数重试一次
        ok, data = http_json(url, {"model": model, "input": samples}, timeout=60.0, api_key=api_key)
        if ok:
            dimension_note = "；该端点不接受 dimensions 参数，按原生维度返回"
    elapsed = time.time() - started
    if not ok:
        detail = str(data)
        if "404" in detail:
            return False, f"该端点不提供 embedding（HTTP 404，{elapsed:.1f}s）。换一个端点，或改用本地模型。", False
        return False, f"调用失败（{elapsed:.1f}s）：{detail}", False
    try:
        vectors = [item["embedding"] for item in data["data"]]
        actual = len(vectors[0])
    except Exception:
        return False, f"返回结构异常（{elapsed:.1f}s）：{str(data)[:200]}", False
    if actual != dimensions:
        return False, (
            f"端点返回 {actual} 维，与配置的 {dimensions} 维不一致（{elapsed:.1f}s）。"
            "必须把“维度”改成一致，否则检索结果不可用（改完要重建索引）。"
        ), False
    near = cosine_similarity(vectors[0], vectors[1])
    far = cosine_similarity(vectors[0], vectors[2])
    if near <= far:
        return False, (
            f"维度 {actual} 一致，但语义排序异常（近义 {near:.2f} ≤ 无关 {far:.2f}，{elapsed:.1f}s）："
            "该模型可能不适合中文检索，或模型名/维度填错了。"
        ), False
    return True, (
        f"已验证：embedding 接口可用 + 语义排序正常（近义 {near:.2f} > 无关 {far:.2f}）"
        f"，维度 {actual}，{elapsed:.1f}s{dimension_note}"
    ), True


def load_config() -> dict:
    raw = {}
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            log(f"config load failed: {exc}")
    cfg = deep_copy(DEFAULT_CONFIG)
    cfg.update({k: v for k, v in raw.items() if k not in {"custom", "llm", "embedding", "pipeline", "expose", "targets"}})
    for section in ("custom", "llm", "embedding", "pipeline", "expose"):
        incoming = raw.get(section)
        if isinstance(incoming, dict):
            cfg[section].update(incoming)
    _strip_secret_fields(cfg)
    normalize_advanced(cfg)
    if "targets" in raw and isinstance(raw["targets"], list):
        cfg["targets"] = deep_copy(raw["targets"])
    else:
        cfg["targets"] = deep_copy(DEFAULT_CONFIG["targets"])
    if cfg.get("mode") not in MODE_NAMES:
        cfg["mode"] = "minimal"
    try:
        probe_interval = int(cfg.get("probe_interval_sec", 300))
    except (TypeError, ValueError):
        probe_interval = 300
    # Before the menu existed, every config inherited the hard-coded 20-second default. Treat that
    # unmarked legacy value as the new five-minute default; once the user chooses any menu item the
    # marker preserves even an explicit 20-second choice across restarts.
    user_set_interval = bool(raw.get("probe_interval_user_set", False))
    if not user_set_interval and probe_interval == 20:
        probe_interval = 300
    cfg["probe_interval_sec"] = probe_interval if probe_interval in PROBE_INTERVAL_VALUES else 300
    cfg["probe_interval_user_set"] = user_set_interval
    for target in cfg["targets"]:
        target.setdefault("name", target.get("host") or "VM")
        target.setdefault("user", "")
        target.setdefault("host", "")
        target.setdefault("port", 22)
        target.setdefault("key", "")
        target.setdefault("remote_port", 22333)
        target.setdefault("enabled", True)
    return cfg


def seed_config() -> None:
    """首次运行：把 config.json 放进用户数据目录（**播种 + 迁移二合一**）。

    源文件 `APP_DIR/config.json` 有**两种身份**，取决于用户是怎么拿到它的：
      * 新装 —— 发布包里那份是 `make_release_config.py` 生成的**出厂模板**
      * 老用户升级 —— 那份是**他自己的活配置**
    所以「新位置不存在就复制过去」这一段代码同时覆盖播种与迁移，不必分两条路。

    幂等：第二次启动时新位置已存在，直接返回。**只复制、不删除** —— 旧文件留着当回退材料。
    显式覆盖（REME_HELPER_CONFIG）时什么都不做：那种情况下调用方自己指定了配置，不该被我们
    的播种逻辑插一脚。
    """
    if os.environ.get("REME_HELPER_CONFIG"):
        return
    migrate_log_dir(log=log)
    if CONFIG_PATH.exists() or not LEGACY_CONFIG_PATH.is_file():
        return
    try:
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(LEGACY_CONFIG_PATH, CONFIG_PATH)
        log(f"config seeded: {LEGACY_CONFIG_PATH} -> {CONFIG_PATH}")
    except OSError as exc:  # noqa: BLE001 - 读不到旧文件就按出厂默认跑，别拦住启动
        log(f"config seed failed: {exc}")


seed_config()
CFG = load_config()
CONFIG_LOCK = threading.RLock()


def save_config() -> None:
    """线程安全、原子落盘配置，并经 config_kit 阻断明文 api_key 写入 config.json。"""
    with CONFIG_LOCK:
        _strip_secret_fields(CFG)
        config_kit.save_json_config(
            CONFIG_PATH,
            CFG,
            merge_existing=True,
            strip_keys=("llm.api_key", "embedding.api_key", "api_key"),
            forbidden_keys=("llm.api_key", "embedding.api_key", "api_key"),
        )


def reme_root() -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(CFG.get("reme_root") or DEFAULT_REME_ROOT))))


def looks_like_reme_install(path: Path) -> bool:
    """A usable ReMe root: the venv python plus either the CLI or the package."""
    if not path.is_dir():
        return False
    python = path / "venv" / "Scripts" / "python.exe"
    if not python.is_file():
        python = path / ".venv" / "Scripts" / "python.exe"
    if not python.is_file():
        return False
    markers = [
        path / "venv" / "Scripts" / "reme.exe",
        path / ".venv" / "Scripts" / "reme.exe",
        path / "venv" / "Lib" / "site-packages" / "reme",
        path / ".venv" / "Lib" / "site-packages" / "reme",
    ]
    return any(marker.exists() for marker in markers)


def scan_reme_installations() -> list[Path]:
    """Look for existing ReMe installs so a fresh user does not have to type the path."""
    candidates: list[Path] = [reme_root()]
    env_root = os.environ.get("REME_ROOT")
    if env_root:
        candidates.append(Path(os.path.expandvars(env_root)))
    home = Path(os.path.expanduser("~"))
    local_appdata = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
    for base in ("H:/Tools", "C:/Tools", "D:/Tools", "E:/Tools"):
        candidates.append(Path(base) / "ReMe")
    candidates += [
        home / "ReMe",
        home / "reme",
        home / "Documents" / "ReMe",
        local_appdata / "Programs" / "ReMe",
        Path("C:/ReMe"),
    ]
    for drive in ("C:/", "D:/", "E:/", "F:/", "H:/"):
        candidates.append(Path(drive) / "ReMe")
    found: list[Path] = []
    for candidate in candidates:
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if resolved in found:
            continue
        if looks_like_reme_install(resolved):
            found.append(resolved)
    return found


def reme_log_dir() -> Path:
    return reme_root() / "logs"


DREAM_SCAN_RE = re.compile(
    r"scan summary existing=(?P<existing>\d+) indexed=(?P<indexed>\d+) changed=(?P<changed>\d+)"
    r" unchanged=(?P<unchanged>\d+) deleted=(?P<deleted>\d+)"
)
DREAM_START_RE = re.compile(r"\[DreamExtractStep\].*\bstart date=", re.IGNORECASE)
DREAM_INTEGRATE_RE = re.compile(
    r"\[DreamIntegrateStep\].*\bfinish success=(?P<success>True|False) "
    r"integrated=(?P<units>\d+) failed=(?P<failed>\d+)",
    re.IGNORECASE,
)
DREAM_FINISH_RE = re.compile(
    r"\[DreamFinishStep\].*\bfinish success=(?P<success>True|False) "
    r"checkpointed=(?P<checkpointed>\d+) failed_units=(?P<failed>\d+) errors=(?P<errors>\d+)",
    re.IGNORECASE,
)
DREAM_SKIP_MARK = "skip no changed input"
LOG_TIME_RE = re.compile(r"^(?P<when>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2})")


def dream_runs_from_log(lines: Iterable[str]) -> list[dict]:
    """Parse completed Auto Dream runs from one ReMe log file.

    ReMe returns ``Integrated N unit(s)`` as the job answer, but its logger emits
    ``[DreamIntegrateStep] finish success=... integrated=N failed=M``. The old parser
    confused those two channels and therefore never recognised a real successful run.
    """
    runs: list[dict] = []
    current: dict | None = None

    def ensure_run(line: str) -> dict:
        nonlocal current
        if current is None:
            match = LOG_TIME_RE.match(line)
            current = {
                "when": match.group("when") if match else "",
                "skip": False,
                "units": 0,
                "failed": 0,
                "checkpointed": 0,
                "errors": 0,
                "changed": None,
                "existing": None,
            }
        return current

    for line in lines:
        if "[Dream" not in line and "scan summary " not in line and DREAM_SKIP_MARK not in line:
            continue
        if DREAM_START_RE.search(line):
            current = None
            ensure_run(line)
        scan = DREAM_SCAN_RE.search(line)
        if scan:
            run = ensure_run(line)
            run["changed"] = int(scan.group("changed"))
            run["existing"] = int(scan.group("existing"))
        if DREAM_SKIP_MARK in line:
            ensure_run(line)["skip"] = True
        integrated = DREAM_INTEGRATE_RE.search(line)
        if integrated:
            run = ensure_run(line)
            run["units"] = int(integrated.group("units"))
            run["failed"] = int(integrated.group("failed"))
        finished = DREAM_FINISH_RE.search(line)
        if finished:
            run = ensure_run(line)
            match = LOG_TIME_RE.match(line)
            if match:
                run["when"] = match.group("when")
            run["success"] = finished.group("success").lower() == "true"
            run["checkpointed"] = int(finished.group("checkpointed"))
            run["failed"] = max(run["failed"], int(finished.group("failed")))
            run["errors"] = int(finished.group("errors"))
            runs.append(run)
            current = None
    return runs


def last_dream_summary(max_files: int = 32, tail_lines: int | None = None) -> tuple[bool, str]:
    """Summarise the most recent Auto Dream run (read-only, no service call).

    Primary source is ReMe's logs (parsed by ``dream_runs_from_log``), which
    carry the completion time, written node count, scanned/changed file counts,
    skip reason, and failure details. Log files are streamed in full by default
    (``tail_lines=None``) so long-running services with tens of thousands of
    health-check lines do not truncate earlier dream records.

    Workspace fallback uses Auto Dream's own checkpoint catalog
    (``workspace/metadata/file_catalog/dream.jsonl.zst``), written exclusively
    by ``dream_finish_step``. We deliberately do NOT inspect
    ``daily/*/interests.yaml`` because modern ReMe owns that file in the
    separate ``proactive_refresh`` pipeline (18:00 cron), not Auto Dream.
    """
    workspace_when = ""
    try:
        dream_catalog = reme_root() / "workspace" / "metadata" / "file_catalog" / "dream.jsonl.zst"
        if dream_catalog.is_file():
            workspace_when = time.strftime(
                "%Y-%m-%d %H:%M:%S", time.localtime(dream_catalog.stat().st_mtime))
    except OSError:
        workspace_when = ""

    def _as_timestamp(text: str):
        try:
            return time.mktime(time.strptime(text, "%Y-%m-%d %H:%M:%S"))
        except (ValueError, TypeError):
            return None

    log_dir = reme_log_dir()
    runs: list[dict] = []
    if log_dir.is_dir():
        try:
            files = sorted(
                (path for path in log_dir.glob("*.log")),
                key=lambda path: path.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            files = []
        newest_ts: float | None = None
        for path in files[:max_files]:
            try:
                file_mtime = path.stat().st_mtime
            except OSError:
                continue
            # Files are ordered newest-mtime first. Once we already found a completed
            # dream run, older files whose mtime trails it by more than a day cannot
            # contain a newer run (1-day slack covers clock skew and same-day dual logs).
            if newest_ts is not None and file_mtime < newest_ts - 86400:
                break
            try:
                with path.open("r", encoding="utf-8", errors="replace") as fh:
                    lines_iter: Iterable[str] = (
                        deque(fh, maxlen=tail_lines)
                        if tail_lines is not None and tail_lines > 0
                        else fh
                    )
                    file_runs = dream_runs_from_log(lines_iter)
            except OSError:
                continue
            if file_runs:
                runs.extend(file_runs)
                for item in file_runs:
                    ts = _as_timestamp(str(item.get("when") or ""))
                    if ts is not None and (newest_ts is None or ts > newest_ts):
                        newest_ts = ts
    state = (
        max(runs, key=lambda item: (str(item.get("when") or ""), item.get("changed") is not None))
        if runs
        else None
    )

    ws_ts = _as_timestamp(workspace_when)
    log_ts = _as_timestamp(state.get("when", "")) if state else None
    # 日志缺失，或比 workspace 产物旧 5 分钟以上：最后一轮梦发生在我们看不到日志的地方
    if ws_ts is not None and (log_ts is None or ws_ts - log_ts > 300):
        detail = f"上次整理：{workspace_when} · 来自 workspace 产物"
        if log_ts is None:
            detail += "（该轮日志缺失，详细统计不可用）"
        else:
            detail += "（日志中的记录更旧，应为外部服务所做）"
        return True, detail
    if state is None:
        if ws_ts is not None:
            return True, f"上次整理：{workspace_when} · 来自 workspace 产物"
        return False, "还没有整理记录"
    when = state["when"] or "（时间未知）"
    if state["skip"]:
        return True, f"上次整理：{when} · 判定无新内容，直接跳过（未消耗 token）"
    if not state["success"]:
        return False, (f"上次整理失败：{when} · 已整合 {state['units']} 个单元，"
                       f"失败 {state['failed']} 个单元，错误 {state['errors']} 项")
    detail = f"上次整理：{when} · 写入 {state['units']} 个节点"
    if state["changed"] is not None:
        detail += f"（扫描 {state['existing']} 个文件、其中 {state['changed']} 个有变化"
        detail += f"，失败 {state['failed']} 个单元）" if state["failed"] else "）"
    elif state["failed"]:
        detail += f"（失败 {state['failed']} 个单元）"
    return True, detail


def reme_installed() -> bool:
    return looks_like_reme_install(reme_root())


def reme_install_prompt(root_hint: str = DEFAULT_REME_ROOT) -> str:
    """A ready-to-paste prompt that lets an agent install and start ReMe for the user."""
    return (
        "请在这台 Windows 机器上安装并启动 ReMe（本地优先的长期记忆服务），完成后回报结果。\n"
        "\n"
        "背景：ReMe 用 Markdown 文件保存记忆，本机服务默认监听 2333 端口，供 DSH / Codex 等客户端"
        "通过 MCP 读写记忆。\n"
        "\n"
        "请按官方方式安装（PowerShell）：\n"
        f"1) 建目录与虚拟环境：mkdir \"{root_hint}\"；用 Python 3.11+（推荐 3.13）执行 "
        f"python -m venv \"{root_hint}\\venv\"\n"
        f"2) 安装：\"{root_hint}\\venv\\Scripts\\python.exe\" -m pip install -U \"{reme_pip_spec()}\""
        + t("（版本必须锁死，不要装更高版本、也不要写 latest；上游更新了也先别动）") + "\n"
        f"3) 启动服务：先 cd 到安装目录再启动（0.4.2.1 会从 cwd 向上找 .env，在其它目录启动会报 "
        "Config references undefined env var）："
        f"cd \"{root_hint}\"；\"{root_hint}\\venv\\Scripts\\reme.exe\" start service.backend=http"
        "（默认 http://127.0.0.1:2333/，Studio 也在同一个地址）\n"
        f"4) 验证：请求 http://127.0.0.1:2333/health_check 应返回正常；浏览器打开 "
        "http://127.0.0.1:2333/ 能看到工作区界面\n"
        "5) 如果 2333 被占用，用 service.port=<其他端口> 启动并告诉我端口号\n"
        "\n"
        "完成后请告诉我：① 安装根目录的绝对路径 ② 服务地址与端口 ③ 是否已配置 LLM / Embedding"
        "（记忆的自动提炼需要 LLM；语义检索需要 Embedding，可选）。\n"
        "官方文档：https://github.com/agentscope-ai/ReMe"
    )


def helper_location() -> str:
    """本工具自己的位置（打包后是 exe，源码运行是目录）。"""
    return str(Path(sys.executable) if getattr(sys, "frozen", False) else APP_DIR)


def reme_upgrade_prompt(current: str = "", latest: str = "", root_hint: str = "") -> str:
    """给 AI 的升级提示词：**两段式**——先只分析并回报方案，等用户说「执行」才动手。

    关键设计：不允许 AI 照着步骤直接升级。升级会牵动配置、依赖与配套工具，必须先让它
    读一遍目标版本、评估风险、把决策点摆出来；用户确认后才执行。

    目标版本**恒为** `SUPPORTED_REME_VERSION`（用户 2026-09-19 定）。以前这里写
    "以你自己在 PyPI 上查到的最新版为准"——等于把升级目标交给 AI 现场决定，上游一发
    新版就会把用户推到助手没适配过的组合上。`latest` / `REME_UPDATE_STATE` 现在只用于
    附注"上游更新了但尚未适配"。
    """
    root = root_hint or str(CFG.get("reme_root") or DEFAULT_REME_ROOT)
    versions = reme_versions()
    installed = current or versions.get("reme-ai", "") or "未知"
    target = reme_upgrade_target()
    upstream = latest or str(REME_UPDATE_STATE.get("latest") or "")
    target_hint = t("（本助手适配的版本，请勿替换成别的版本）")
    upstream_note = reme_upstream_note(upstream)
    running = "运行中" if service_is_healthy() else "已停止"
    return "\n".join([
        t("请帮我升级这台机器上的 ReMe（本地优先的长期记忆服务）。"),
        t("先只做分析，把方案报给我；等我说「执行」再动手。"),
        "",
        t("## 现状"),
        f"- {t('安装根目录：')}{root}{t('（venv 在同一目录下）')}",
        f"- {t('当前版本：')}reme-ai {installed}{t('，pip 安装，extra 是 [core]')}",
        f"- {t('目标版本：')}reme-ai=={target}{target_hint}{upstream_note}",
        f"- {t('服务地址：')}http://127.0.0.1:2333{t('，当前')}{t(running)}",
        f"- {t('配套工具：')}{helper_location()}{t('，负责生成配置、启停服务、ssh 隧道')}",
        "",
        t("## 第一阶段：只分析，不动手"),
        t("允许的动作：读已装包的 METADATA 与 default.yaml、必要时把**目标版本**的 wheel 下载到临时目录解包对比、读 config/ 与日志。不要去看上游有没有更新的版本。"),
        t("在我说「执行」之前：不要运行任何 pip 安装命令、不要停启服务、不要改任何配置文件。"),
        t("请按这个格式回报："),
        t("1. 版本与来源：当前 → 目标（目标必须正好是上面那个 ==版本，不要自己换一个）"),
        t("2. 会影响什么：新版 default.yaml 的 job 表差异（新增 / 删除 / 改名了哪些）；"
          "依赖变化，尤其是 agentscope 的 pin（现在是 ==") + agentscope_pin() + t("）"),
        t("3. 需要联动 ReMe 助手的地方：升级后要用它重新生成三份配置（app.yaml / app-full.yaml / "
          "app-custom.yaml）；要重启它（它启动时才重新内省思考强度档位的合法集合）；"
          "要重新核对 MCP 工具暴露白名单（新 default.yaml 的 job 表可能变了）；助手本身不用重装"),
        t("4. 升级步骤：编号、简明、每一步带决策点"),
        t("5. 风险与回滚：回滚要给出一条具体命令"),
        t("6. 结论：有问题就把问题列出来；没问题就说「没有问题」，然后停下等我回复「执行」"),
        "",
        t("## 第二阶段：我说「执行」之后"),
        t("1. 先备份：完整复制 workspace（我的记忆本体），再备份 config\\ 与 .env。备份是复制，不是移动。"),
        t("2. 确认服务已停止（本机由 ReMe 助手的托盘菜单启停）。"),
        f"3. {t('用同一个 extra 升级到锁定版本：')}\"{root}\\venv\\Scripts\\python.exe\" -m pip install -U \"{reme_pip_spec()}\"",
        t("必须带 ==版本号：不带的话 pip 会去拿最新的，那正是本提示词要避免的事。"),
        t("4. 打开 ReMe 助手设置页，逐项核对后点「验证并保存」，重新生成配置。"),
        t("5. 起服务验证：先 cd 到安装目录再启动（0.4.2.1 会从 cwd 向上找 .env，在其它目录启动会报 "
          "Config references undefined env var），再验证 health_check、Studio 页面、reme version；"
          "再用助手跑一次「测试连接」确认 LLM / Embedding 仍可用。"),
        t("6. 回报新版本号，以及第 2 项里预判的差异是否属实。"),
        "",
        t("## 硬约束"),
        t("- 版本只能是上面那个 ==锁定版本；不要装更新的版本，也不要用 latest"),
        t("- 不要改动 .env 与 workspace 的内容（只备份）"),
        t("- 不要用 --no-deps「图省事」"),
        t("- 保持 [core] extra，否则会丢掉 agentscope 与 reme_studio"),
        t("- 只升级 ReMe，ReMe 助手不用动"),
        t("- 任何一步失败就停下来告诉我，不要自行绕过"),
    ])


def merge_env_defaults(draft: dict, env: dict) -> dict:
    """用 .env 校正端点字段，返回 ``{"filled": [...], "corrected": [...]}``。

    **ReMe 真正读的是 .env**，所以这里以 .env 为准：
      * 保存值为空 → 直接补上（filled）：老版本可能存过空模型，不补的话界面看着像「配置丢了」；
      * 保存值与 .env 不同 → 用 .env 覆盖（corrected）：否则界面显示的和实际生效的是两回事
        （外部工具/Studio 改过 .env 就会这样）。

    两项都会提示用户，保存后会把 .env 的值写回 config.json，两边重新一致。
    """
    filled: list[str] = []
    corrected: list[str] = []
    pairs = (
        ("llm", "base_url", "LLM_BASE_URL"),
        ("llm", "model", "LLM_MODEL_NAME"),
        ("embedding", "base_url", "EMBEDDING_BASE_URL"),
        ("embedding", "model", "EMBEDDING_MODEL_NAME"),
    )
    for section, key, env_name in pairs:
        current = str(draft[section].get(key) or "").strip()
        value = str(env.get(env_name) or "").strip()
        if not value:
            continue
        if not current:
            draft[section][key] = value
            filled.append(f"{section}.{key}")
        elif current != value:
            draft[section][key] = value
            corrected.append(f"{section}.{key}")
    return {"filled": filled, "corrected": corrected}


def _venv_dir(root: Path | None = None) -> Path:
    """兼容 venv 与 .venv 两种虚拟环境目录命名，优先返回已存在的目录。"""
    base = root or reme_root()
    for name in ("venv", ".venv"):
        candidate = base / name
        if (candidate / "Scripts" / "python.exe").is_file() or candidate.is_dir():
            return candidate
    return base / "venv"


def reme_exe() -> Path:
    return _venv_dir() / "Scripts" / "reme.exe"


def reme_python() -> Path:
    return _venv_dir() / "Scripts" / "python.exe"


def mode_config_path(mode: str | None = None) -> Path:
    selected = mode or CFG["mode"]
    names = {"minimal": "app.yaml", "full": "app-full.yaml", "custom": "app-custom.yaml"}
    return reme_root() / "config" / names[selected]


def official_default_path() -> Path:
    return _venv_dir() / "Lib" / "site-packages" / "reme" / "config" / "default.yaml"


# 升级提示词「依赖变化」一项要展示的 agentscope pin。优先读 ReMe 自己的 venv 里**实际装的**
# agentscope 版本（helper 进程里没有 agentscope，与 `_run_model_library_effort_script`
# 同一手法：短超时子进程）；读不到回退这个常量。
# 一次性缓存：提示词可能连开两次，不值得每次都起子进程。
# 回退值随适配版本走：0.4.2.3 的 pyproject 钉 `agentscope[model-ollama]==2.0.11`。
AGENTSCOPE_PIN_FALLBACK = "2.0.11"
_AGENTSCOPE_PIN_CACHE: dict = {"value": None}


def agentscope_pin() -> str:
    """已装 ReMe venv 里的 agentscope 版本；读不到回退 2.0.11（0.4.2.3 的 pyproject pin）。仅用于提示词展示。"""
    cached = _AGENTSCOPE_PIN_CACHE.get("value")
    if cached:
        return cached
    value = AGENTSCOPE_PIN_FALLBACK
    try:
        py = reme_python()
        if py.is_file():
            result = subprocess.run(
                [str(py), "-c",
                 "import importlib.metadata as m; print(m.version('agentscope'))"],
                cwd=str(reme_root()),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=CREATE_NO_WINDOW,
                timeout=5,
            )
            lines = (result.stdout or "").strip().splitlines()
            if result.returncode == 0 and lines and re.match(r"^\d+(?:\.\d+)+", lines[-1]):
                value = lines[-1]
    except (OSError, subprocess.SubprocessError):
        value = AGENTSCOPE_PIN_FALLBACK
    _AGENTSCOPE_PIN_CACHE["value"] = value
    return value


# ---------------- ReMe 版本与更新 ----------------
PYPI_REME_JSON = "https://pypi.org/pypi/reme-ai/json"
# 托盘菜单的文案**每次右键都会重新求值**，所以这里既不能起子进程（实测 160ms，右键会卡），
# 也不该反复读盘 —— 目录 mtime 一变（装了/升了包）就自动失效。
_VERSION_CACHE: dict = {"key": None, "value": {}}
# 最近一次「检查更新」的结果：托盘版本行要把它显示出来，气泡被系统吞掉也看得见。
REME_UPDATE_STATE: dict = {"checked_for": "", "latest": "", "at": 0.0, "error": ""}


def site_packages_dir(root: Path | None = None) -> Path | None:
    base = root or reme_root()
    for relative in (("venv", "Lib", "site-packages"), (".venv", "Lib", "site-packages")):
        path = base.joinpath(*relative)
        if path.is_dir():
            return path
    return None


def installed_package_version(dist: str, root: Path | None = None) -> str:
    """从 site-packages 的 *.dist-info 里读版本号，不起子进程。

    METADATA 里的 Version 是权威值；读不到才退回解析目录名（reme_ai-0.4.2.1.dist-info）。
    """
    site = site_packages_dir(root)
    if site is None:
        return ""
    prefix = dist.replace("-", "_").lower() + "-"
    try:
        found = sorted(entry for entry in site.iterdir()
                       if entry.is_dir()
                       and entry.name.lower().startswith(prefix)
                       and entry.name.lower().endswith(".dist-info"))
    except OSError as exc:
        log(f"dist-info scan failed: {exc}")
        return ""
    if not found:
        return ""
    info = found[-1]
    try:
        metadata = info / "METADATA"
        if metadata.is_file():
            for line in metadata.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("Version:"):
                    version = line.split(":", 1)[1].strip()
                    if version:
                        return version
    except OSError as exc:
        log(f"METADATA read failed: {exc}")
    stem = info.name[: -len(".dist-info")]
    return stem.split("-", 1)[1] if "-" in stem else ""


def reme_versions() -> dict:
    """``{"reme-ai": "0.4.2.1", "reme_studio": "0.1.1"}``，带目录 mtime 缓存。"""
    site = site_packages_dir()
    try:
        key = (str(site), site.stat().st_mtime_ns if site else None)
    except OSError:
        key = (str(site), None)
    if _VERSION_CACHE["key"] != key:
        _VERSION_CACHE["key"] = key
        _VERSION_CACHE["value"] = {name: installed_package_version(name)
                                   for name in ("reme-ai", "reme_studio")}
    return _VERSION_CACHE["value"]


def is_prerelease(value: str) -> bool:
    """``0.4.2.0b1`` / ``0.5.0rc1`` / ``0.5.0.dev1`` 这类都算预发布。

    PyPI 的 ``info.version`` 是「最后一次上传」，上游发了预发布它就会变成预发布版，
    所以我们只看稳定版。
    """
    return bool(re.search(r"[A-Za-z]", str(value or "")))


def version_key(value: str) -> tuple:
    """把版本号拆成可比较的元组（``0.4.2.1`` → ``(0, 4, 2, 1)``）。"""
    parts = []
    for chunk in re.split(r"[.\-+]", str(value or "").strip()):
        match = re.match(r"^(\d+)", chunk)
        parts.append(int(match.group(1)) if match else 0)
    return tuple(parts)


def version_is_newer(candidate: str, current: str) -> bool:
    """candidate 是否比 current 新。优先用 packaging 按 PEP 440 比，取不到再退化成元组比较。

    退化的那种分不清 ``0.4.2.0b1`` 与 ``0.4.2.0`` —— 但我们只拿稳定版来比，不影响。
    """
    if not candidate or not current:
        return False
    try:
        from packaging.version import InvalidVersion, parse
    except ImportError:
        return version_key(candidate) > version_key(current)
    try:
        return parse(candidate) > parse(current)
    except InvalidVersion:
        return version_key(candidate) > version_key(current)


def pick_latest_stable(data: dict) -> str:
    """从 PyPI 的 JSON 里挑出最新的**稳定**版本号。"""
    candidates = [name for name in (data.get("releases") or {}) if name and not is_prerelease(name)]
    info_version = str((data.get("info") or {}).get("version") or "").strip()
    if info_version and not is_prerelease(info_version):
        candidates.append(info_version)
    if not candidates:
        return ""
    try:
        from packaging.version import parse
        return str(max(candidates, key=parse))
    except Exception:  # noqa: BLE001 - packaging 不在或版本号怪：退回元组比较
        return max(candidates, key=version_key)


def fetch_latest_reme_version(timeout: float = 8.0) -> tuple[bool, str]:
    """查 PyPI 上 reme-ai 当前发布的版本号。返回 ``(ok, 版本号或错误说明)``。

    注意这**不是升级目标**（目标恒为 `SUPPORTED_REME_VERSION`）：这个值只用来判断
    "上游已经有比适配版本更新的东西了"，然后提示用户**先别升**。
    """
    request = urllib.request.Request(
        PYPI_REME_JSON, headers={"User-Agent": f"{APP_ID}/{VERSION}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            if response.status != 200:
                return False, f"HTTP {response.status}"
            data = json.load(response)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    latest = pick_latest_stable(data if isinstance(data, dict) else {})
    if not latest:
        return False, "响应里没有可用的稳定版本号"
    return True, latest


# 本机已装 ReMe 相对**适配版本**（`SUPPORTED_REME_VERSION`）的四种状态，全家族一套判据。
REME_PIN_UNKNOWN = "unknown"
REME_PIN_OUTDATED = "outdated"
REME_PIN_OK = "ok"
REME_PIN_AHEAD = "ahead"


def reme_pin_state(installed: str = "") -> str:
    """四象限：本机 ReMe 相对**适配版本**的判定（用户 2026-09-19 定）。

      * `outdated` —— 本机 < pin：提示升级，且**只升到 pin**（``==<pin>``）；
      * `ok`       —— 本机 == pin：已是最新适配版本；
      * `ahead`    —— 本机 > pin：**越界**，本助手未适配，给出警告而不是升级引导；
      * `unknown`  —— 没检测到 ReMe。

    **与 PyPI 无关**：上游有没有更新版本只影响一句"尚未适配"的附注（见
    `reme_upstream_note`），永远不改变升级目标。旧实现拿"PyPI 上查到的最新版"当目标，
    上游一发版就把用户推到未验证的组合上。
    """
    current = installed or reme_versions().get("reme-ai", "")
    if not current:
        return REME_PIN_UNKNOWN
    if version_is_newer(SUPPORTED_REME_VERSION, current):
        return REME_PIN_OUTDATED
    if version_is_newer(current, SUPPORTED_REME_VERSION):
        return REME_PIN_AHEAD
    return REME_PIN_OK


def reme_upgrade_target() -> str:
    """升级目标**单点**：恒为适配版本，不吃"上游最新"。"""
    return SUPPORTED_REME_VERSION


def reme_pip_spec() -> str:
    """pip 的目标串，提示词与界面提示共用一处，避免有人只改一半。"""
    return f"reme-ai[core]=={SUPPORTED_REME_VERSION}"


def reme_upstream_note(latest: str = "") -> str:
    """上游比适配版本新时的**附注**：只说"尚未适配"，绝不引导升级。"""
    latest = latest or str(REME_UPDATE_STATE.get("latest") or "")
    if latest and version_is_newer(latest, SUPPORTED_REME_VERSION):
        return t("（上游已有 ") + latest + t("，本助手尚未适配，不要升级到它）")
    return ""


def check_reme_update() -> tuple[bool, str]:
    """托盘「检查 ReMe 更新」：只提示，不升级。run_action 会把返回值弹成气泡。

    结论以**适配版本**为准；PyPI 只用来补一句"上游已更新但尚未适配"。
    网络不通**不再**算失败——判定一个离线也成立的 pin 状态不需要网络。
    """
    current = reme_versions().get("reme-ai", "")
    state = reme_pin_state(current)
    if state == REME_PIN_UNKNOWN:
        return False, "没检测到 ReMe，先安装再检查更新"
    if state == REME_PIN_OUTDATED:
        return True, (t("检测到 ReMe ") + current + t("，本助手适配 ") + SUPPORTED_REME_VERSION
                      + t("，建议升级到 ") + SUPPORTED_REME_VERSION
                      + t("（") + reme_pip_spec() + t("）") + t("。")
                      + t("右键「复制 ReMe 更新步骤（交给 AI 执行）」"))
    if state == REME_PIN_AHEAD:
        return True, (t("检测到 ReMe ") + current + t(" **高于**本助手适配的 ")
                      + SUPPORTED_REME_VERSION
                      + t("：未适配的组合可能生成不出可用配置，建议装回 ")
                      + SUPPORTED_REME_VERSION + t("（") + reme_pip_spec() + t("）"))
    ok, detail = fetch_latest_reme_version()
    REME_UPDATE_STATE.update(checked_for=current, latest=detail if ok else "",
                             at=time.time(), error="" if ok else detail)
    return True, (t("ReMe 已是最新适配版本 ") + SUPPORTED_REME_VERSION
                  + t("（本机 ") + current + t("）") + reme_upstream_note())


def read_env_values() -> dict[str, str]:
    values = {k: str(v) for k, v in os.environ.items()}
    path = reme_root() / ".env"
    if path.is_file():
        try:
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith("#") or "=" not in stripped:
                    continue
                key, value = stripped.split("=", 1)
                values[key.strip()] = value.strip().strip('"').strip("'")
        except OSError as exc:
            log(f"env read failed: {exc}")
    return values


def env_file_text() -> str:
    path = reme_root() / ".env"
    try:
        return path.read_text(encoding="utf-8-sig") if path.is_file() else ""
    except OSError as exc:
        log(f"env read failed: {exc}")
        return ""


def write_env_values(updates: dict[str, str]) -> None:
    """Update .env keys in place, keeping unrelated lines and comments, rejecting newline injection."""
    path = reme_root() / ".env"
    remaining: dict[str, str] = {}
    for key, value in updates.items():
        if value is None:
            continue
        key_text = str(key).strip()
        val_text = str(value)
        if not key_text or "\r" in key_text or "\n" in key_text or "=" in key_text:
            raise ValueError(f"Invalid .env key: {key!r}")
        if "\r" in val_text or "\n" in val_text:
            raise ValueError(f"Invalid newline in .env value for {key_text}")
        remaining[key_text] = val_text
    lines = env_file_text().splitlines()
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in remaining:
                out.append(f"{key}={remaining.pop(key)}")
                continue
        out.append(line)
    for key, value in remaining.items():
        out.append(f"{key}={value}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")


def write_env_text(text: str) -> None:
    """Restore a previous .env snapshot (used to roll back a failed save)."""
    path = reme_root() / ".env"
    if text:
        path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    elif path.is_file():
        path.unlink()


def http_json(url: str, payload: dict | None = None, timeout: float = 30.0, api_key: str = "") -> tuple[bool, object]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET")
    request.add_header("Content-Type", "application/json")
    if api_key:
        request.add_header("Authorization", f"Bearer {api_key}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
        return True, (json.loads(body) if body.strip() else {})
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace").strip()[:400]
        return False, f"HTTP {exc.code} {detail}"
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def fetch_models(base_url: str, api_key: str = "") -> tuple[bool, object]:
    ok, result = fetch_models_detailed(base_url, api_key)
    if not ok:
        return False, result
    ids, _caps = result
    return True, ids


def fetch_models_detailed(base_url: str, api_key: str = "") -> tuple[bool, object]:
    """→ (True, (ids, caps_by_id)) 或 (False, 错误文本)。

    caps_by_id 保留每个模型的 capabilities：部分网关（例如本机的 opencodex）会声明
    supports_reasoning 与 reasoning_effort，用来把「思考强度」那一行收窄；普通
    OpenAI 兼容端点只返回 id，这时 caps 是空字典，就只用本地那一层判断。
    """
    if not base_url:
        return False, "请先填写 Base URL"
    ok, data = http_json(base_url.rstrip("/") + "/models", timeout=20.0, api_key=api_key)
    if not ok:
        return False, data
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        ids: list[str] = []
        caps: dict[str, dict] = {}
        for item in data["data"]:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            model_id = str(item["id"])
            ids.append(model_id)
            if isinstance(item.get("capabilities"), dict):
                caps[model_id] = item["capabilities"]
        if ids:
            return True, (ids, caps)
        return False, "端点没有返回任何模型"
    return False, "返回结构不是 OpenAI 兼容的模型列表"


# ================= reasoning 能力：硬约束 + 参考信息 =================
# ReMe 把 reasoning_effort 原样塞进 agentscope 的 Parameters，那是个 pydantic Literal：
# 值不在集合里就在**组件构造时**失败（一个网络包都不发），整个服务起不来。所以
# 「ReMe 那一层」是**唯一的硬约束**，必须离线、确定性地校验。
# 端点声明的模型能力只当**参考信息**，不用来禁用档位：实测那份元数据两个方向都会错
# （声明 ultra 却全部拒收；声明 supports_reasoning=false 却全都接受），拿它过滤会把本来
# 能用的选项悄悄藏掉——那比"多显示几个档位"更糟。真发错了上游会明确报错。
EFFORT_BACKEND_FALLBACK: dict[str, tuple[str, ...]] = {
    "openai": ("none", "minimal", "low", "medium", "high", "xhigh"),
    "deepseek": ("high", "max"),
    "anthropic": ("low", "medium", "high", "xhigh", "max"),
    "moonshot": ("low", "high", "max"),
    "xai": ("low", "medium", "high"),
    "dashscope": (),
    "gemini": (),
    "ollama": (),
}
_BACKEND_EFFORT_CACHE: dict[str, tuple[str, ...]] = {}
_BACKEND_EFFORT_STARTED = False
_BACKEND_EFFORT_LOCK = threading.Lock()

# 走 ReMe 自己那条链（wrapper.credential_cls.get_chat_model_class()）去问模型类，
# 所以不用硬编码、也不会随 agentscope 升级而漂移。
_MODEL_LIBRARY_EFFORT_SCRIPT = (
    "import json,typing\n"
    "from reme.components.as_llm import (AnthropicAsLLM, DashScopeAsLLM, DeepSeekAsLLM,"
    " GeminiAsLLM, MoonshotAsLLM, OllamaAsLLM, OpenAIAsLLM, XAIAsLLM)\n"
    "WRAPPERS={'openai':OpenAIAsLLM,'anthropic':AnthropicAsLLM,'dashscope':DashScopeAsLLM,"
    "'deepseek':DeepSeekAsLLM,'gemini':GeminiAsLLM,'moonshot':MoonshotAsLLM,"
    "'ollama':OllamaAsLLM,'xai':XAIAsLLM}\n"
    "out={}\n"
    "for name,cls in WRAPPERS.items():\n"
    "    try:\n"
    "        mc=cls.credential_cls.get_chat_model_class()\n"
    "        fld=getattr(mc.Parameters,'model_fields',{}).get('reasoning_effort')\n"
    "        vals=None\n"
    "        if fld is not None:\n"
    "            for arg in typing.get_args(fld.annotation):\n"
    "                got=[x for x in typing.get_args(arg) if isinstance(x,str)]\n"
    "                if got:\n"
    "                    vals=got\n"
    "                    break\n"
    "        out[name]=vals\n"
    "    except Exception:\n"
    "        out[name]=None\n"
    "print(json.dumps(out))\n"
)


def _run_model_library_effort_script() -> dict[str, tuple[str, ...]]:
    """跑模型接入库档位脚本：起子进程读已安装 agentscope 的类型注解。只在后台线程调用。"""
    try:
        result = subprocess.run(
            [str(reme_python()), "-c", _MODEL_LIBRARY_EFFORT_SCRIPT],
            cwd=str(reme_root()),
            env={**os.environ, "PYTHONUTF8": "1"},
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=30,
        )
        raw = json.loads(result.stdout.strip().splitlines()[-1])
        return {str(key): tuple(values or ()) for key, values in raw.items()}
    except Exception as exc:  # noqa: BLE001 - 跑脚本只是增强手段，失败就用内置表
        log(f"model-library effort script failed: {exc}")
        return {}


def _warm_backend_effort_values() -> None:
    global _BACKEND_EFFORT_STARTED
    with _BACKEND_EFFORT_LOCK:
        if _BACKEND_EFFORT_STARTED:
            return
        _BACKEND_EFFORT_STARTED = True
    table = _run_model_library_effort_script()
    if not table:
        return
    for name, values in EFFORT_BACKEND_FALLBACK.items():
        table.setdefault(name, values)
    _BACKEND_EFFORT_CACHE.clear()
    _BACKEND_EFFORT_CACHE.update(table)


def backend_effort_values() -> dict[str, tuple[str, ...]]:
    """{backend: 该 backend 允许的档位}。**永不阻塞 UI 线程**。

    跑模型接入库档位脚本只是"增强"，不是前提：内置表已与当前安装一致，所以先返回
    内置值、后台线程换新即可。第一次调用会拉起一个约 1 秒的子进程——绝不能落在建窗口
    的路径上，否则整页要晚一拍才排完版。
    """
    if not _BACKEND_EFFORT_CACHE:
        _BACKEND_EFFORT_CACHE.update(EFFORT_BACKEND_FALLBACK)
        threading.Thread(target=_warm_backend_effort_values, daemon=True).start()
    return dict(_BACKEND_EFFORT_CACHE)


def llm_backend_name() -> str:
    """ReMe 真正使用的 backend：.env 里的 LLM_BACKEND（ReMe 默认 openai）。"""
    return str(read_env_values().get("LLM_BACKEND") or "").strip().lower() or "openai"


def effort_options(model_caps: dict | None = None) -> tuple[list[str], str, list[str]]:
    """→ (可选档位, 原因码, 端点声明的档位)。

    可选档位**只由 ReMe 那一层决定**（agentscope 的 pydantic Literal）—— 那是硬约束：
    值不在集合里，服务在**组件构造**时就会直接失败，连网络请求都发不出去。

    端点声明的模型能力只作为提示返回，**不用来过滤**：实测这份元数据两个方向都可能错
    （声明 ultra 却全部拒收；声明 supports_reasoning=false 却全都接受），拿它禁用档位
    会把本来能用的选项悄悄藏掉。真发错了上游会明确报错，而「测试连接」现在会带上
    真实生效的参数，能当场测出来。

    原因码：backend_none（该后台没有这个参数）/ model_declared（端点声明了档位）
    / backend_only（端点没提供能力信息）。
    """
    allowed = list(backend_effort_values().get(llm_backend_name(), ()))
    declared: list[str] = []
    if isinstance(model_caps, dict):
        raw = model_caps.get("reasoning_effort")
        if isinstance(raw, list):
            declared = [value for value in raw if isinstance(value, str)]
    if not allowed:
        return [], "backend_none", declared
    return allowed, ("model_declared" if declared else "backend_only"), declared


def effort_is_allowed(value: str, options: list[str]) -> bool:
    """"不设置"（空串）永远允许；其余必须落在可用集合里。"""
    return not value or value in options



def test_llm(base_url: str, model: str, api_key: str = "",
             thinking_enable: bool = False, reasoning_effort: str = "") -> tuple[bool, str]:
    """Verify the endpoint serves chat completions *and* returns structured JSON.

    A bare ping would pass on a model that cannot produce the JSON that auto_memory and
    auto_dream depend on, so the probe asks for a fixed JSON object and checks the answer.

    同时按**将要写进配置的那组参数**再发一次：agentscope 只在 thinking_enable 为真时
    才把 reasoning_effort 带上线（见其 _openai_chat/_model.py），所以这里照同样的条件
    带上。否则「测试通过」和「服务能起来」说的不是一回事。
    """
    if not base_url or not model:
        return False, "请先填写 Base URL 与模型名"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You reply with a JSON object only, no prose."},
            {"role": "user", "content": 'Reply with exactly {"ok": true} and nothing else.'},
        ],
        "max_tokens": 256,
    }
    if thinking_enable and reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    started = time.time()
    ok, data = http_json(base_url.rstrip("/") + "/chat/completions", payload, timeout=90.0, api_key=api_key)
    elapsed = time.time() - started
    if not ok:
        if payload.get("reasoning_effort"):
            return False, (f"调用失败（{elapsed:.1f}s，这次带了 reasoning_effort="
                           f"{reasoning_effort}）：{data}")
        return False, f"调用失败（{elapsed:.1f}s）：{data}"
    try:
        message = data["choices"][0]["message"]
    except Exception:
        return False, f"返回结构异常（{elapsed:.1f}s）：{str(data)[:200]}"
    content = str(message.get("content") or "").strip()
    reasoning = str(message.get("reasoning_content") or "").strip()
    if not content and reasoning:
        return False, (
            f"连通但 content 为空（{elapsed:.1f}s）：模型把预算花在 reasoning 上。"
            "请提高 max_tokens 或保持“允许内部思考”关闭，否则 auto_dream 会写出空内容。"
        )
    if not content:
        return False, f"连通但返回空内容（{elapsed:.1f}s）"
    parsed = extract_json_object(content)
    if isinstance(parsed, dict) and parsed.get("ok") is True:
        return True, f"已验证：对话接口可用 + 能按要求输出 JSON（{elapsed:.1f}s）"
    return False, (
        f"接口可用，但未按要求输出 JSON（{elapsed:.1f}s）：{content[:80]!r}。"
        "记忆提炼依赖结构化输出，建议换模型或提高 max_tokens。"
    )


def run_reme_job(job: str, payload: dict | None = None, timeout: float = 900.0) -> tuple[bool, str]:
    if not probe_health(MONITOR_PROBE_TIMEOUT):
        return False, "ReMe 未运行，请先启动服务"
    started = time.time()
    ok, data = http_json(f"http://127.0.0.1:2333/{job}", payload or {}, timeout=timeout)
    elapsed = time.time() - started
    if not ok:
        return False, f"{job} 调用失败（{elapsed:.0f}s）：{data}"
    if isinstance(data, dict):
        if data.get("success") is False:
            return False, f"{job} 返回失败（{elapsed:.0f}s）：{str(data.get('answer'))[:300]}"
        answer = str(data.get("answer") or "").strip()
        if answer:
            return True, f"{job} 完成（{elapsed:.0f}s）：{answer[:400]}"
        metadata = json.dumps(data.get("metadata") or {}, ensure_ascii=False)
        return True, f"{job} 完成（{elapsed:.0f}s）：{metadata[:300]}"
    return True, f"{job} 完成（{elapsed:.0f}s）"


def missing_env_names(env: dict, section: str) -> list[str]:
    """Which credential variables are missing, by exact name (no 「和/或」 ambiguity)."""
    if section == "llm":
        names = ("LLM_BASE_URL", "LLM_API_KEY")
    else:
        names = ("EMBEDDING_BASE_URL", "EMBEDDING_API_KEY")
    return [name for name in names if not str(env.get(name) or "").strip()]


def missing_env_text(env: dict, section: str) -> str:
    missing = missing_env_names(env, section)
    return "、".join(missing) if missing else "（无）"


def mode_needs_llm(mode: str) -> bool:
    if mode == "full":
        return True
    if mode != "custom":
        return False
    selected = CFG["custom"]
    return any(selected.get(key) for key in ("auto_memory", "auto_memory_cc", "auto_resource", "auto_dream", "chat"))


def llm_ready() -> bool:
    env = read_env_values()
    if env.get("LLM_BACKEND", "").casefold() == "ollama":
        return True
    return bool(env.get("LLM_API_KEY") and env.get("LLM_BASE_URL"))


def embedding_ready() -> bool:
    env = read_env_values()
    return bool(env.get("EMBEDDING_API_KEY") and env.get("EMBEDDING_BASE_URL"))


def validate_install(mode: str | None = None) -> tuple[bool, str]:
    selected = mode or CFG["mode"]
    root = reme_root()
    exe = reme_exe()
    python = reme_python()
    config = mode_config_path(selected)
    if not root.is_dir():
        return False, f"ReMe 目录不存在：{root}"
    if not exe.is_file():
        return False, f"找不到命令：{exe}"
    if not python.is_file():
        return False, f"找不到 ReMe 虚拟环境 Python：{python}"
    if mode_needs_llm(selected):
        # 保存/启动前先拦住：非法档位的失败发生在本地组件构造，日志里只是一串
        # pydantic 报错，用户很难自己连回到"思考强度选错了"。
        effort = str((CFG.get("llm") or {}).get("reasoning_effort") or "").strip()
        allowed = effort_options()[0]
        if not effort_is_allowed(effort, allowed):
            return False, (
                f"思考强度“{effort}”不被当前后台（{llm_backend_name()}）接受。\n\n"
                "ReMe 把 reasoning_effort 交给 agentscope 校验，取值是固定集合；填错了会在"
                "启动时直接失败（连网络请求都发不出去）。\n"
                f"当前可用：{'、'.join(allowed) if allowed else '（该后台不支持这一项，请选“不设置”）'}\n"
                "请在【LLM 与模型】里重新选择后再保存。"
            )
    # 三份配置全部由官方 default.yaml 推导：别人装了官方 ReMe 时 config/ 里一份都没有，
    # 这里就是它们的来源。自定义模式每次都重生成（功能开关随时可改）；基础/完整两份是
    # 固定预设，同样按当前设置重写 —— 以前它们是从不更新的预置文件，界面上改整理参数
    # 在服务端根本不生效。
    try:
        generate_mode_config(selected, config)
    except FileNotFoundError:
        pass          # 官方配置还没装出来：让下面的存在性检查给出可读的报错
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return False, f"{MODE_NAMES[selected]}配置生成失败：{exc}"
    if not config.is_file():
        return False, f"配置不存在：{config}"
    try:
        data = yaml.safe_load(config.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("根节点不是对象")
    except Exception as exc:
        return False, f"配置解析失败：{exc}"
    if mode_needs_llm(selected) and not llm_ready():
        missing = missing_env_text(read_env_values(), "llm")
        return False, (
            f"该模式需要 LLM，但 {reme_root() / '.env'} 中以下变量未填写：{missing}\n\n"
            "请点击“写入 .env”写入，或直接在【LLM 与模型】里填写。\n"
            "（本地无鉴权网关可随便填一个 Key，例如 sk-local）"
        )
    if selected == "custom" and CFG["custom"].get("embedding") and not embedding_ready():
        missing = missing_env_text(read_env_values(), "embedding")
        return False, (
            f"Embedding 已启用，但 {reme_root() / '.env'} 中以下变量未填写：{missing}\n\n"
            "请填写后点“写入 .env”，并先用“测试 Embedding”验证。"
        )
    try:
        result = subprocess.run(
            [str(python), "-c", "import importlib.metadata; print(importlib.metadata.version('reme-ai'))"],
            cwd=str(root),
            env={**os.environ, "PYTHONUTF8": "1"},
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=15,
        )
        version = result.stdout.strip()
        if result.returncode != 0 or not version:
            return False, f"ReMe 版本校验失败：{result.stdout.strip()[-300:]}"
    except Exception as exc:
        return False, f"ReMe 命令校验失败：{exc}"
    return True, f"{MODE_NAMES[selected]}配置有效（ReMe {version}）"


def env_value_survives_interpolation(value: str) -> bool:
    """True when ReMe's post-substitution coercion returns this value unchanged.

    ReMe expands `${ENV}` inside the already-parsed string and then runs the
    result through `_convert_value` (reme/config/config_parser.py), which turns
    "123" into int, "true" into bool, "[a]" into a list. Quoting the placeholder
    in YAML does not help: the quotes are consumed by the YAML parser before
    expansion, so the coercion still sees the bare number.
    """
    text = str(value).strip()
    if not text:
        return True
    if text.casefold() in ("none", "null", "true", "false"):
        return False
    if text[0] in "[{\"":
        return False
    for cast in (int, float):
        try:
            cast(text)
        except ValueError:
            continue
        return False
    return True


def credential_field(env_name: str, value: str, placeholder: str) -> str:
    """YAML value for one credential field.

    Keeps the `${ENV}` placeholder while the value survives ReMe's coercion, so
    `.env` stays the single place credentials live. A value that would be retyped
    (a purely numeric API key, say) is written as a literal instead — PyYAML then
    quotes it and ReMe never passes a placeholder-free scalar through
    `_convert_value`. That is what makes an arbitrary API key safe.
    """
    text = str(value or "").strip()
    if not text or env_value_survives_interpolation(text):
        return placeholder
    log(f"credential {env_name}: value would be retyped by ReMe, inlined as a YAML literal")
    return text


_OFFICIAL_CONFIG_CACHE: dict = {"key": None, "config": {}}


def official_default_config() -> dict:
    """官方 default.yaml 的完整配置（带 mtime 缓存）。"""
    source = official_default_path()
    try:
        key = (str(source), source.stat().st_mtime_ns)
    except OSError:
        key = (str(source), None)
    if _OFFICIAL_CONFIG_CACHE["key"] != key:
        if not source.is_file():
            raise FileNotFoundError(f"官方 default 配置不存在：{source}")
        config = yaml.safe_load(source.read_text(encoding="utf-8")) or {}
        if not isinstance(config, dict):
            raise ValueError(f"官方 default 配置结构异常：{source}")
        _OFFICIAL_CONFIG_CACHE["key"] = key
        _OFFICIAL_CONFIG_CACHE["config"] = config
    return deep_copy(_OFFICIAL_CONFIG_CACHE["config"])


def local_config_overrides(selected: dict) -> dict:
    """三份配置共用的本机覆盖项：路径、时区、语言、服务地址。"""
    return {
        "app_name": "ReMe",
        "enable_logo": False,
        "workspace_dir": (reme_root() / "workspace").as_posix(),
        "timezone": "Asia/Shanghai",
        "language": "zh",
        "service": {
            "backend": "http",
            "host": "127.0.0.1",
            "port": 2333,
            "web_enabled": bool(selected.get("studio")),
            "mcp_enabled": bool(selected.get("mcp")),
            "mcp_path": "/mcp",
        },
    }


def apply_llm_settings(config: dict, env: dict) -> None:
    """把界面上的 LLM 参数与凭据写进 ``components.as_llm.default``。

    **凭据必须显式覆盖**：官方 default.yaml 里是裸写的 ``${LLM_API_KEY:-}``，纯数字
    Key 会在 ReMe 插值后被改成 int，as_llm 在组件构造时就校验类型，整个服务起不来。
    """
    default_llm = ((config.get("components") or {}).get("as_llm") or {}).get("default")
    if not isinstance(default_llm, dict):
        return
    llm = llm_values()
    parameters = dict(default_llm.get("parameters") or {})
    parameters["max_tokens"] = llm["max_tokens"]
    parameters["thinking_enable"] = llm["thinking_enable"]
    effort = llm["reasoning_effort"]
    if effort and not effort_is_allowed(effort, effort_options()[0]):
        # 绝不把 ReMe 会拒绝的值写进配置：as_llm 在**组件构造**时就校验 reasoning_effort
        # （pydantic Literal），一个网络包都发不出去，整个服务直接起不来。
        log(f"reasoning_effort {effort!r} not accepted by backend "
            f"{llm_backend_name()}; omitted from generated config")
        effort = ""
    if effort:
        parameters["reasoning_effort"] = effort
    default_llm["parameters"] = parameters
    default_llm["credential"] = {
        "api_key": credential_field("LLM_API_KEY", env.get("LLM_API_KEY", ""), "${LLM_API_KEY:-}"),
        "base_url": credential_field("LLM_BASE_URL",
                                     env.get("LLM_BASE_URL") or llm["base_url"], "${LLM_BASE_URL:-}"),
    }


def apply_wrapper_credentials(config: dict, env: dict) -> None:
    """同一类坑：agent_wrapper 的 claude_code / codex 也用裸 ``${...}`` 写凭据。

    保留原占位符文本（含它自己的 ``:-`` 默认值），只在值会被改型时写死字面量。

    0.4.2.3 起凭据还散落在两处：``components.codex_app_server``（default 的
    api_key/base_url、oauth 的 codex_home）与 ``jobs.dashscope_search.steps[0].api_key``。
    """
    components = config.get("components") or {}
    wrappers = (components.get("agent_wrapper") or {})
    for wrapper_name, env_prefix in (("claude_code", "CLAUDE_CODE"),
                                     ("codex", "CODEX"), ("codex_oauth", "CODEX")):
        wrapper = wrappers.get(wrapper_name)
        if not isinstance(wrapper, dict):
            continue
        for field, suffix in (("api_key", "API_KEY"), ("base_url", "BASE_URL")):
            placeholder = wrapper.get(field)
            if isinstance(placeholder, str) and placeholder.startswith("${"):
                env_name = f"{env_prefix}_{suffix}"
                wrapper[field] = credential_field(env_name, env.get(env_name, ""), placeholder)

    app_server = components.get("codex_app_server")
    if isinstance(app_server, dict):
        default_server = app_server.get("default")
        if isinstance(default_server, dict):
            for field, env_name in (("api_key", "CODEX_API_KEY"), ("base_url", "CODEX_BASE_URL")):
                placeholder = default_server.get(field)
                if isinstance(placeholder, str) and placeholder.startswith("${"):
                    default_server[field] = credential_field(env_name, env.get(env_name, ""), placeholder)
        oauth_server = app_server.get("oauth")
        if isinstance(oauth_server, dict):
            placeholder = oauth_server.get("codex_home")
            if isinstance(placeholder, str) and placeholder.startswith("${"):
                oauth_server["codex_home"] = credential_field(
                    "CODEX_HOME", env.get("CODEX_HOME", ""), placeholder)

    dashscope = (config.get("jobs") or {}).get("dashscope_search")
    steps = dashscope.get("steps") if isinstance(dashscope, dict) else None
    if isinstance(steps, list):
        for step in steps:
            if not isinstance(step, dict):
                continue
            placeholder = step.get("api_key")
            if isinstance(placeholder, str) and placeholder.startswith("${"):
                step["api_key"] = credential_field(
                    "DASHSCOPE_API_KEY", env.get("DASHSCOPE_API_KEY", ""), placeholder)


def apply_pipeline_settings(config: dict) -> None:
    """把整理参数（扫描天数 / 单次上限 / cron）写进 dream_cron 与 auto_dream。

    写的是**整份 job**（从官方配置取来再打补丁），不是片段：``extends`` 的深合并对
    列表是整体替换，只写半截 steps 会把继承来的其它步骤弄丢。
    """
    pipe = pipeline_values()
    jobs = config.setdefault("jobs", {})
    for job_name in ("dream_cron", "auto_dream"):
        job = jobs.get(job_name)
        if not isinstance(job, dict):
            continue
        for step in job.get("steps") or []:
            if isinstance(step, dict) and step.get("backend") == "dream_extract_step":
                step["scan_days"] = pipe["scan_days"]
                step["max_units"] = pipe["max_units"]
        properties = ((job.get("parameters") or {}).get("properties") or {})
        for key, value in (("scan_days", pipe["scan_days"]), ("max_units", pipe["max_units"])):
            if isinstance(properties.get(key), dict):
                properties[key]["default"] = value
    dream_cron = jobs.get("dream_cron")
    if isinstance(dream_cron, dict):
        dream_cron["cron"] = pipe["dream_cron"]


def _apply_expose_allowlist(config: dict, effective_jobs: dict) -> None:
    """按配置里的 MCP 暴露白名单写入 service.jobs（只保留当前配置实际存在且可服务的 job）。"""
    expose = expose_values()
    if not expose["custom"]:
        return
    # 只写这份配置里真正存在、且服务层可注册的名字；未知或不可服务项在启动时会被 ReMe 拒绝。
    allowed = [name for name in expose["jobs"]
               if name in effective_jobs and is_servable(effective_jobs.get(name))]
    dropped = [name for name in expose["jobs"] if name not in allowed]
    if dropped:
        log(f"expose allowlist: dropped jobs that do not exist in this config: {dropped}")
    if allowed:
        config.setdefault("service", {})["jobs"] = allowed
    else:
        # 一项都没勾等于不写白名单（全部对外开放），与界面提示一致
        log("expose allowlist is empty after validation; not writing service.jobs")


def generate_full_config(destination: Path | None = None) -> Path:
    """全功能模式：``extends: default`` + 本机覆盖项。

    继承官方 default，所以升级后天然跟随新版；同时显式覆盖凭据、LLM 参数、整理参数
    以及自定义 MCP 暴露白名单，确保界面设置在该模式下完整生效。
    """
    env = read_env_values()
    config: dict = {"extends": "default"}
    config.update(local_config_overrides(preset_features("full")))
    official = official_default_config()
    jobs = official.get("jobs") or {}
    # 带需要打补丁的 job：dream_cron/auto_dream（整理参数）、dashscope_search（内联凭据，
    # 继承块同样会被 ReMe 插值，纯数字 Key 会 int 化）。其余全部继承，保持这份配置短小。
    config["jobs"] = {name: deep_copy(jobs[name])
                      for name in ("dream_cron", "auto_dream", "dashscope_search")
                      if isinstance(jobs.get(name), dict)}
    apply_pipeline_settings(config)
    components = {"as_llm": {"default": {"parameters": {}, "credential": {}}}}
    official_components = official.get("components") or {}
    wrappers = official_components.get("agent_wrapper") or {}
    if wrappers:
        components["agent_wrapper"] = deep_copy(wrappers)
    # full 是 extends:default，官方 default 已含 codex_app_server；仍 deep-copy 出来，
    # 让它的凭据（default 的 api_key/base_url、oauth 的 codex_home）过 credential_field，
    # 否则继承块里的纯数字 Key 会被 ReMe 插值成 int。
    app_server = official_components.get("codex_app_server") or {}
    if app_server:
        components["codex_app_server"] = deep_copy(app_server)
    config["components"] = components
    apply_llm_settings(config, env)
    apply_wrapper_credentials(config, env)
    _apply_expose_allowlist(config, jobs)

    target = destination or mode_config_path("full")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return target


def generate_mode_config(mode: str, destination: Path | None = None) -> Path:
    """按模式生成配置，三份都从**官方 default.yaml 推导**。

    基础模式与自定义模式是同一套逻辑换一组功能开关（实测与旧脚本产出的 app.yaml
    零差异）；全功能模式继承官方 default。ReMe 目录里因此不需要预置任何东西——
    别人装了官方 ReMe 也能用，升级后重新生成即可，没有本地脚本要维护。
    """
    if mode == "full":
        return generate_full_config(destination)
    config = official_default_config()
    selected = CFG["custom"] if mode == "custom" else preset_features(mode)
    env = read_env_values()
    jobs = config.get("jobs", {})
    removals = custom_job_removals(mode, selected)
    config["jobs"] = {name: value for name, value in jobs.items() if name not in removals}

    components = config.setdefault("components", {})
    llm_needed = mode_needs_llm(mode)
    if not llm_needed:
        components.pop("as_llm", None)
        components.pop("agent_wrapper", None)
    # 关掉自动整理或资料监听后，把对应的 file_catalog 一并摘掉：ReMe 在退出时会把
    # 内存里已启动的 file_catalog 无条件回写磁盘（BaseFileCatalog._close -> dump），
    # 若仍留着未启用的 dream 清单，代理做梦写进 dream.jsonl.zst 的新进度会在服务
    # 优雅退场时被旧内存快照覆盖。
    file_catalog = components.get("file_catalog")
    if isinstance(file_catalog, dict):
        if not selected.get("auto_dream"):
            file_catalog.pop("dream", None)
        if not selected.get("auto_resource"):
            file_catalog.pop("resource", None)
    if selected.get("embedding"):
        emb = embedding_values()
        components["as_embedding"] = {
            "default": {
                "backend": "openai",
                "model": emb["model"],
                "dimensions": emb["dimensions"],
                "credential": {
                    "api_key": credential_field("EMBEDDING_API_KEY", env.get("EMBEDDING_API_KEY", ""), "${EMBEDDING_API_KEY}"),
                    "base_url": credential_field("EMBEDDING_BASE_URL", env.get("EMBEDDING_BASE_URL") or emb["base_url"], "${EMBEDDING_BASE_URL}"),
                },
                "parameters": {},
            }
        }
        components["embedding_store"] = {"default": {"backend": "local", "as_embedding": "default"}}
        components["file_store"]["default"]["embedding_store"] = "default"
        components["file_store"]["default"]["backend"] = "faiss" if selected.get("faiss") else "local"
    else:
        components.pop("as_embedding", None)
        components.pop("embedding_store", None)
        components["file_store"]["default"]["embedding_store"] = ""
        components["file_store"]["default"]["backend"] = "local"

    config.update(local_config_overrides(selected))

    if llm_needed:
        apply_llm_settings(config, env)
    apply_wrapper_credentials(config, env)
    apply_pipeline_settings(config)

    _apply_expose_allowlist(config, config.get("jobs") or {})

    target = destination or mode_config_path(mode)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return target


def generate_custom_config(destination: Path | None = None) -> Path:
    """旧名字，保留给已有调用点与测试（等价于生成自定义模式）。"""
    return generate_mode_config("custom", destination)


STATE_LOCK = threading.RLock()
ACTION_LOCK = threading.Lock()
STOP_EVENT = threading.Event()
MONITOR_WAKE_EVENT = threading.Event()
SHUTDOWN_STARTED = threading.Event()
SHUTDOWN_LOCK = threading.Lock()
TRAY_LOOP_ENDED = threading.Event()
SHUTDOWN_FORCE_TIMEOUT = 30.0
STATE = {"phase": "stopped", "healthy": False, "pid": None, "managed": False, "message": ""}
SERVICE_PROCESS: subprocess.Popen | None = None
SERVICE_LOG_HANDLE = None
SETTINGS_ROOT = None
AUX_WINDOWS: list = []   # 非设置的辅助窗口（路径指引 / 说明文档）
GUIDE_WINDOW: dict = {"win": None}   # 「路径与入口」窗口：语言一变就整体重建
TUNNEL_PROCS: dict[str, subprocess.Popen] = {}
TUNNEL_STATE: dict[str, bool] = {}
TUNNEL_TAB_REF: dict = {"tab": None}
# 窗口图标句柄与 DPI 缓存：句柄交给窗口后不能再释放，引用留着防止被回收。
WINDOW_ICON_HANDLES: list = []
WINDOW_DPI: dict = {"value": 0}
# 用户希望这条隧道是连着的（连过一次就为 True；手动停止置 False）。
# 健康检查据此决定要不要把掉线的隧道接回来，而不是无脑重启用户刚停掉的隧道。
TUNNEL_WANTED: dict[str, bool] = {}
TRAY_ICON = None

# ---------------- UI 线程：整个进程只用一个 Tk 解释器 ----------------
# Tk 对象与创建它的线程绑定，而托盘回调跑在 pystray 自己的线程上。跨线程碰 Tcl 有两种
# 致命后果：调用方（托盘线程）会卡死在 Tcl_ConditionWait 里永不返回；隐式默认根窗口
# 会把 ttk.Style()/Toplevel()/StringVar() 引到别的解释器上，抛 “main thread is not in
# main loop”，窗口建到一半就死掉——这两种都会表现为「点设置没反应」。
# 规则：
#   * 只有 UI 线程碰 Tk，其它线程一律通过 ui_post() 投递请求（只碰 Python 队列）；
#   * Tk 解释器只创建一次并常驻，语言/主题切换只重建窗口内容，不重建解释器。
UI_LOCK = threading.Lock()
UI_QUEUE: queue.Queue = queue.Queue()
UI_HOST: dict = {"root": None, "thread": None, "win": None, "ready": threading.Event(), "error": ""}
UI_ERRORS: list = []          # UI 线程里被捕获的异常（测试与 --ui-check 用它当红灯）


def in_ui_thread() -> bool:
    """当前线程是否是 UI 线程（唯一允许直接操作 Tk 的线程）。"""
    thread = UI_HOST.get("thread")
    return thread is not None and threading.current_thread() is thread


def ui_post(work) -> None:
    """从任意线程投递一个「在 UI 线程里执行」的请求，由 UI 线程稍后执行。"""
    start_ui_thread()
    UI_QUEUE.put(work)


def start_ui_thread(wait: float = 20.0) -> None:
    """按需启动 UI 线程（进程内唯一）；并发调用方统一等待就绪信号后再投递任务。"""
    with UI_LOCK:
        thread = UI_HOST.get("thread")
        if thread is None or not thread.is_alive():
            UI_HOST["ready"].clear()
            UI_HOST["error"] = ""
            UI_HOST["root"] = None
            thread = threading.Thread(target=ui_thread_main, name="reme-helper-ui", daemon=True)
            UI_HOST["thread"] = thread
            thread.start()
    if not in_ui_thread():
        UI_HOST["ready"].wait(wait)


def report_ui_exception(exc_type, exc_value, exc_tb) -> None:
    """Tk 回调里的未捕获异常：进日志，绝不让窗口悄悄死掉。"""
    detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    UI_ERRORS.append(detail)
    try:
        log("unhandled error in a UI callback:\n" + detail)
    except Exception:  # noqa: BLE001
        pass


def ui_call(work, timeout: float | None = None):
    """在 UI 线程里执行 work 并等它返回结果（测试与需要同步结果的调用用）。

    和 ui_post 一样只碰 Python 队列，唯一区别是等结果：绝不在调用线程碰 Tcl。

    ``timeout`` 默认 ``None``（无限等）。**这是有意的**：本函数的等待对象可能是
    模态对话框（下载 + 等用户点按钮），耗时由用户决定，任何固定业务超时都会把
    「用户还在操作」误判成「UI 线程没响应」（2026-11-05 实测：17.5MB 下载超过
    20s → 误报 → 调用方退出 → 对话框成孤儿 → 点【立即更新】无人接收）。网络极差
    时下载更慢，固定超时只会更频繁地误伤。下载请求本身的错误由 update_helper
    的 HTTP 超时（120s）负责，那一层才是「请求没响应」的正确判据。
    确实需要超时的高端场景（例如探测 UI 是否卡死）再显式传 ``timeout=``。
    """
    box: dict = {}
    done = threading.Event()

    def wrapper() -> None:
        try:
            box["value"] = work()
        except Exception as exc:  # noqa: BLE001 - 交回调用方
            box["error"] = exc
        finally:
            done.set()

    if in_ui_thread():
        wrapper()
    else:
        ui_post(wrapper)
        thread = UI_HOST.get("thread")
        if UI_HOST.get("error") or UI_HOST.get("root") is None or thread is None or not thread.is_alive():
            if not done.wait(0.05):
                detail = UI_HOST.get("error") or "UI thread is not running"
                raise RuntimeError(f"UI thread unavailable: {detail}")
        if timeout is None:
            while not done.wait(0.5):
                thread = UI_HOST.get("thread")
                if UI_HOST.get("error") or thread is None or not thread.is_alive():
                    if done.is_set():
                        break
                    detail = UI_HOST.get("error") or "UI thread exited"
                    raise RuntimeError(f"UI thread unavailable: {detail}")
        elif not done.wait(timeout):
            raise TimeoutError("UI 线程没有在限定时间内响应")

    if "error" in box:
        raise box["error"]
    return box.get("value")


def console_widgets(include_aux: bool = True) -> list[dict]:
    """当前设置里每个控件的类型/文字/颜色/几何（主题一致性与布局测试用）。

    ``include_aux`` 为 False 时只看设置窗口本身，用于严格的布局比对
    （辅助窗口和主窗口的 Toplevel/TFrame 在按类型归并时会撞在一起）。
    """
    def collect() -> list[dict]:
        roots = [UI_HOST.get("win")] + (list(AUX_WINDOWS) if include_aux else [])
        stack = [widget for widget in roots if widget is not None]
        if not stack:
            return []
        out: list[dict] = []
        while stack:
            widget = stack.pop()
            try:
                cls = widget.winfo_class()
            except tk.TclError:
                continue
            try:
                mapped = bool(widget.winfo_ismapped())
            except tk.TclError:
                mapped = False
            item = {"class": cls, "text": "", "fg": "", "bg": "", "mapped": mapped,
                    "console_root": widget is UI_HOST.get("win"),
                    "x": widget.winfo_rootx(), "y": widget.winfo_rooty(),
                    "w": widget.winfo_width(), "h": widget.winfo_height()}
            try:
                if cls in ("Label", "Button", "Checkbutton", "Radiobutton",
                           "TLabel", "TButton", "TCheckbutton", "TRadiobutton", "TLabelframe"):
                    item["text"] = str(widget.cget("text"))
                elif cls in ("TCombobox", "Combobox"):
                    item["text"] = str(widget.get())
            except tk.TclError:
                pass
            try:
                item["fg"] = str(widget.cget("foreground"))
                item["bg"] = str(widget.cget("background"))
            except tk.TclError:
                pass
            out.append(item)
            try:
                stack.extend(widget.winfo_children())
            except tk.TclError:
                pass
        return out

    return ui_call(collect, timeout=20.0)


def console_texts() -> list[tuple[str, str]]:
    """当前设置里所有控件的文字（测试/英文模式审查用）。

    返回 [(控件类, 文字)]：标签、按钮、勾选/单选、下拉框选项与当前值、表格表头与行。
    """
    def collect() -> list[tuple[str, str]]:
        roots = [UI_HOST.get("win")] + list(AUX_WINDOWS)
        stack = [widget for widget in roots if widget is not None]
        if not stack:
            return []
        out: list[tuple[str, str]] = []
        while stack:
            widget = stack.pop()
            try:
                cls = widget.winfo_class()
            except tk.TclError:
                continue
            try:
                if cls in ("Label", "Button", "Checkbutton", "Radiobutton",
                           "TLabel", "TButton", "TCheckbutton", "TRadiobutton", "TLabelframe"):
                    value = str(widget.cget("text"))
                    if value:
                        out.append((cls, value))
                elif cls == "Text":
                    body = str(widget.get("1.0", "end"))
                    if body.strip():
                        out.append((cls, body[:6000]))
                elif cls in ("TCombobox", "Combobox"):
                    out.append((cls, str(widget.get())))
                    out.extend((cls, str(option)) for option in (widget.cget("values") or []))
                elif cls == "Treeview":
                    for column in widget.cget("columns"):
                        out.append(("Treeview.heading", str(widget.heading(column, "text"))))
                    for item in widget.get_children():
                        out.extend(("Treeview.row", str(value)) for value in widget.item(item, "values"))
            except tk.TclError:
                pass
            try:
                stack.extend(widget.winfo_children())
            except tk.TclError:
                pass
        return out

    return ui_call(collect, timeout=20.0)


def ui_parent():
    """对话框的父窗口：优先设置，否则用隐藏的根窗口。"""
    win = UI_HOST.get("win")
    try:
        if win is not None and win.winfo_exists():
            return win
    except tk.TclError:
        pass
    return UI_HOST.get("root")


def ui_thread_main() -> None:
    """UI 线程主体：创建唯一的 Tk 解释器（隐藏的根窗口），然后循环处理请求队列。"""
    try:
        host = tk.Tk()
    except Exception as exc:  # noqa: BLE001 - reported to whoever is waiting
        UI_HOST["error"] = f"{type(exc).__name__}: {exc}"
        log(f"ui: cannot create the Tk interpreter: {exc}")
        UI_HOST["ready"].set()
        return
    host.withdraw()
    host.title(app_title())
    host.report_callback_exception = report_ui_exception
    apply_window_icon(host)
    UI_HOST["root"] = host
    UI_THREADS[:] = [threading.current_thread()]   # 只保留当前 UI 线程，避免残留已死线程
    apply_theme()
    UI_HOST["ready"].set()
    pump_ui_requests()
    log("ui: interpreter ready")
    host.mainloop()
    log("ui: window loop ended")


def run_theme_hooks() -> None:
    """主题切换后调用登记的钩子（说明文档的 tag 颜色等）。"""
    for hook in list(THEME_HOOKS):
        try:
            hook()
        except Exception as exc:  # noqa: BLE001 - 钩子失败不该影响主题切换
            log(f"theme hook failed: {exc}")
            if hook in THEME_HOOKS:
                THEME_HOOKS.remove(hook)


def restyle_all() -> None:
    """把当前主题铺到所有窗口的普通 tk 控件上，并跑一遍主题钩子。"""
    host = UI_HOST.get("root")
    if host is not None:
        try:
            if host.winfo_exists():
                restyle_widgets(host)     # host 的子窗口包含设置与指引/说明
        except tk.TclError:
            pass
    run_theme_hooks()


def apply_pending_theme() -> None:
    """把挂起的主题切换在当前（UI）线程里落地。

    托盘切主题时只是置了 PENDING_THEME，由**设置窗口**的轮询负责落地；如果这时设置
    没开着，就没人消费它——接着打开的「打开指引」/说明文档/VM 对话框会用旧样式，看着还是
    上一个主题的样子（用户报的「切了深色，指引还是浅色」）。所以进入 UI 线程的请求泵里先补上。
    """
    if PENDING_THEME["dirty"]:
        PENDING_THEME["dirty"] = False
        apply_theme()
        restyle_all()


def pump_ui_requests() -> None:
    """在 UI 线程里排空请求队列。"""
    host = UI_HOST.get("root")
    if host is None:
        return
    apply_pending_theme()   # 每一轮都先落地挂起的主题（队列空时也要生效）
    while True:
        try:
            work = UI_QUEUE.get_nowait()
        except queue.Empty:
            break
        try:
            work()
        except Exception as exc:  # noqa: BLE001 - one bad request must not kill the thread
            UI_ERRORS.append(f"{type(exc).__name__}: {exc}")
            log(f"ui request failed: {type(exc).__name__}: {exc}")
            log(traceback.format_exc())
    try:
        host.after(80, pump_ui_requests)
    except tk.TclError:
        pass


def state_copy() -> dict:
    with STATE_LOCK:
        return dict(STATE)


def service_is_healthy() -> bool:
    """Return the monitor's cached result without blocking the tray UI."""
    return bool(state_copy().get("healthy"))


def set_state(**values) -> None:
    global _MONITOR_CONSECUTIVE_FAILURES
    with STATE_LOCK:
        STATE.update(values)
        if values.get("healthy") is True or values.get("phase") in {"stopped", "starting", "stopping"}:
            _MONITOR_CONSECUTIVE_FAILURES = 0


# 启动就绪判定（1.2.26）。1.2.25 及以前单次探测只给 1.5s、总窗口 35s：ReMe 冷启动重建
# 索引时 health_check 的响应会贴着 1.5s 边缘，探针连续超时 -> 一个已经健康、只是还没被
# 探到的服务被 terminate_process_tree 杀掉（2026-11-23 现场：reme 侧同一时段 16 条
# health collection 全 healthy:True，其中 09:16:26 那条来自监控线程的 3s 探测；helper
# 仍判「启动后健康检查失败」并终止进程）。现在单次探测回到 3s、窗口维持 35s，且超时后
# 先复核再决定是否终止。
# 窗口不延长：现场证据（监控线程的 3s 探测在等待开始后约 17s 成功）表明 35s 本就够，
# 真正救场的是放宽单次探测；延长窗口只会把「失败判定要等多久」一起拖长。
START_HEALTH_TIMEOUT = 35.0
# 原 1.5s 是误杀根因：服务端延迟落在 (1.5, 3] 区间（1.5s 一律放弃、3s 能成功）。
START_PROBE_TIMEOUT = 3.0
# 停止流程要快：保持原来的 1.5s 语义，不让「停止」因为放宽启动判定而变慢。
STOP_PROBE_TIMEOUT = 1.5
# 超时后的「最后一搏」用更宽的预算：它决定要不要杀掉一个进程，比常规探测更该保守。
CONFIRM_PROBE_TIMEOUT = 5.0
# 稳态监控与运行期前置探测：ReMe 语料增长后单次 /health_check 可能超过 3 秒；放宽单次上限
# （健康时仍按实际耗时立即返回）并要求进程存活状态下连续失败达阈值才判 error，避免托盘闪烁。
MONITOR_PROBE_TIMEOUT = 10.0
MONITOR_FAILURE_THRESHOLD = 3
_MONITOR_CONSECUTIVE_FAILURES = 0
# 探测依据按线程隔离：启动 worker 与监控线程并发探测时，失败日志不能互相串台。
_PROBE_LOCAL = threading.local()


def last_probe_detail() -> str:
    """当前线程最近一次探测的判定依据（成功也记；只用于失败日志）。"""
    return getattr(_PROBE_LOCAL, "detail", "")


def health_url() -> str:
    return "http://127.0.0.1:2333/health_check"


def probe_health(timeout: float = 3.0) -> bool:
    request = urllib.request.Request(
        health_url(), data=b"{}", headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        # status 在 with 内取：不是为了回避未定义行为（属性关连接后仍可读），而是让
        # 「响应完整到手」和「读状态码」发生在同一段生命周期里，读代码时不会误以为
        # 这里还在用已关闭的连接。
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.status
            data = json.load(response)
    except Exception as exc:  # noqa: BLE001  探测函数不得向外抛，理由见下
        # http.client.IncompleteRead / BadStatusLine 等 HTTPException 既不是 OSError 也
        # 不是 ValueError（实测 chunked 响应中途断开就会抛它）。让它逃出去会弄死没有兜
        # 底的 monitor_loop，托盘状态从此冻结——比「探不到」严重得多。但预期集合之外的
        # 类型必须留痕，否则将来一个编程错误会表现成「服务永远不健康」且毫无线索。
        _PROBE_LOCAL.detail = f"{type(exc).__name__} within {timeout:.1f}s: {exc}"
        if not isinstance(exc, (OSError, ValueError, urllib.error.URLError, http.client.HTTPException)):
            log(f"probe_health unexpected {type(exc).__name__}: {exc}")
        return False
    if not isinstance(data, dict):
        _PROBE_LOCAL.detail = f"status={status} non-object body: {type(data).__name__}"
        return False
    answer = str(data.get("answer") or "")
    metadata = data.get("metadata")
    health = metadata.get("health") if isinstance(metadata, dict) else None
    version = str(health.get("version") or "") if isinstance(health, dict) else ""
    _PROBE_LOCAL.detail = f"status={status} success={data.get('success')!r} answer={answer[:80]!r}"
    return status == 200 and bool(data.get("success")) and ("ReMe" in answer or bool(version))


def service_up(timeout: float = MONITOR_PROBE_TIMEOUT) -> bool:
    """ReMe 现在是否真的在跑 —— 直接探测，而不是读监控缓存。

    ``service_is_healthy()`` 返回的是监控线程缓存的状态（不阻塞托盘），在刚启动、
    监控还没跑完第一轮时是 False。判断「能不能开隧道」这种要立刻做决定的地方，
    必须看实况：隧道完全可以连上一个健康、但不由本工具托管的 ReMe。
    """
    return probe_health(timeout)


def matching_reme_processes() -> list[psutil.Process]:
    root = str(reme_root()).casefold()
    found = []
    for proc in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            command = " ".join(proc.info.get("cmdline") or []).casefold()
            if root in command and "reme" in command and "start" in command:
                found.append(proc)
        except (psutil.Error, OSError):
            continue
    return found


def _close_service_log_handle() -> None:
    """安全关闭并释放托管 ReMe 子进程的日志文件句柄。"""
    global SERVICE_LOG_HANDLE
    handle = SERVICE_LOG_HANDLE
    SERVICE_LOG_HANDLE = None
    if handle is not None:
        try:
            handle.close()
        except OSError:
            pass


def refresh_service_state() -> None:
    """刷新 ReMe 服务状态；避让启停过渡态，进程退出时同步回收子进程句柄。"""
    global _MONITOR_CONSECUTIVE_FAILURES, SERVICE_PROCESS
    if state_copy().get("phase") in ("starting", "stopping"):
        return
    healthy = probe_health(MONITOR_PROBE_TIMEOUT)
    processes = matching_reme_processes()
    pid = processes[0].pid if processes else None
    transient_count = 0
    with STATE_LOCK:
        if STATE.get("phase") in ("starting", "stopping"):
            return
        if SERVICE_PROCESS is not None and SERVICE_PROCESS.poll() is not None:
            SERVICE_PROCESS = None
            _close_service_log_handle()
        managed = bool(SERVICE_PROCESS)
        if healthy:
            _MONITOR_CONSECUTIVE_FAILURES = 0
            STATE.update(phase="running", healthy=True, pid=pid, managed=managed, message="")
        elif not processes:
            _MONITOR_CONSECUTIVE_FAILURES = 0
            STATE.update(phase="stopped", healthy=False, pid=None, managed=managed, message="")
        elif STATE.get("healthy"):
            _MONITOR_CONSECUTIVE_FAILURES += 1
            if _MONITOR_CONSECUTIVE_FAILURES < MONITOR_FAILURE_THRESHOLD:
                transient_count = _MONITOR_CONSECUTIVE_FAILURES
                STATE.update(phase="running", healthy=True, pid=pid, managed=managed, message="")
            else:
                STATE.update(phase="error", healthy=False, pid=pid, managed=managed, message="")
        else:
            _MONITOR_CONSECUTIVE_FAILURES = MONITOR_FAILURE_THRESHOLD
            STATE.update(phase="error", healthy=False, pid=pid, managed=managed, message="")
    if transient_count:
        detail = last_probe_detail() or "no detail"
        log(f"health probe transient failure ({transient_count}/{MONITOR_FAILURE_THRESHOLD}): {detail}")


def wait_for_health(expected: bool, timeout: float, probe_timeout: float = START_PROBE_TIMEOUT) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        # A start operation may be racing with Exit. Stop waiting immediately so the start worker
        # can release ACTION_LOCK and the shutdown worker can perform one final, ordered cleanup.
        if expected and STOP_EVENT.is_set():
            return False
        if probe_health(probe_timeout) is expected:
            return True
        time.sleep(0.5)
    return False


def confirm_start_after_timeout(process) -> bool:
    """启动等待超时后的复核：进程还在、且此刻真的探测得到，才算起来了。

    1.2.26 起超时不再直接判失败——冷启动重建索引时探针会被拖到秒级，窗口边缘才就绪的
    服务不该被终止（1.2.25 曾用 1.5s 单次超时在此处误杀健康进程）。
    预算比常规探测宽（CONFIRM_PROBE_TIMEOUT）：这一步决定要不要杀掉一个进程，比
    「再探一次」更该保守。
    """
    return bool(process.poll() is None and probe_health(CONFIRM_PROBE_TIMEOUT))


def terminate_process_tree(pid: int) -> None:
    try:
        root = psutil.Process(pid)
        children = root.children(recursive=True)
        for proc in reversed(children):
            with proc.oneshot():
                proc.terminate()
        root.terminate()
        _, alive = psutil.wait_procs([*children, root], timeout=8)
        for proc in alive:
            proc.kill()
    except psutil.NoSuchProcess:
        return
    except psutil.Error as exc:
        log(f"process termination failed pid={pid}: {exc}")


def start_service(mode: str | None = None) -> tuple[bool, str]:
    global SERVICE_PROCESS, SERVICE_LOG_HANDLE
    selected = mode or CFG["mode"]
    valid, detail = validate_install(selected)
    if not valid:
        return False, detail
    if probe_health():
        refresh_service_state()
        return True, "ReMe 已经运行"
    config = mode_config_path(selected)
    if STOP_EVENT.is_set():
        return False, "应用正在退出，已取消启动 ReMe"
    log_file = reme_root() / "logs" / f"reme-{time.strftime('%Y%m%d')}.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    SERVICE_LOG_HANDLE = log_file.open("a", encoding="utf-8")
    command = [str(reme_exe()), "start", f"config={config.as_posix()}"]
    env = {**os.environ, "PYTHONUTF8": "1"}
    set_state(phase="starting", message=MODE_NAMES[selected])
    try:
        SERVICE_PROCESS = subprocess.Popen(
            command,
            cwd=str(reme_root()),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=SERVICE_LOG_HANDLE,
            stderr=subprocess.STDOUT,
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError as exc:
        SERVICE_LOG_HANDLE.close()
        SERVICE_LOG_HANDLE = None
        SERVICE_PROCESS = None
        set_state(phase="error", message=str(exc))
        return False, f"启动失败：{exc}"
    if not wait_for_health(True, START_HEALTH_TIMEOUT):
        if STOP_EVENT.is_set():
            # 退出请求打断了等待：这不是"慢启动"，绝不能走复核成功分支——否则退出的
            # 过程中会报「ReMe 已启动」、写 running、还会去起隧道。保持 1.2.25 的
            # 「终止进程 + 取消启动」语义，让 shutdown 拿到干净的收尾。
            log("start aborted by exit request")
            if SERVICE_PROCESS.poll() is None:
                terminate_process_tree(SERVICE_PROCESS.pid)
            SERVICE_PROCESS = None
            if SERVICE_LOG_HANDLE:
                SERVICE_LOG_HANDLE.close()
                SERVICE_LOG_HANDLE = None
            set_state(phase="stopped", healthy=False, pid=None, managed=False, message="start cancelled")
            return False, "应用正在退出，已取消启动 ReMe"
        # 窗口边缘才就绪是常态（冷启动重建索引时 health_check 会被拖到秒级）。先复核
        # 「进程还在 + 现在探得到」，再决定是否终止——不把慢启动当失败。
        alive = SERVICE_PROCESS.poll() is None
        if confirm_start_after_timeout(SERVICE_PROCESS):
            log("ReMe slow start: healthy only on the timeout re-check")
        else:
            log(f"ReMe start failed: process_alive={alive} probe={last_probe_detail() or 'no probe attempted'}")
            if alive:
                terminate_process_tree(SERVICE_PROCESS.pid)
            SERVICE_PROCESS = None
            if SERVICE_LOG_HANDLE:
                SERVICE_LOG_HANDLE.close()
                SERVICE_LOG_HANDLE = None
            set_state(phase="error", message="health timeout")
            return False, f"启动后健康检查失败，请查看 {log_file}"
    if STOP_EVENT.is_set():
        # 探测成功与退出请求同一瞬间落下时，超时分支根本不会执行；这里再收一次尾，
        # 避免退出过程中写 running、起隧道（隧道侧虽有守卫，但不该靠第二道防线兜底）。
        log("start aborted by exit request after readiness")
        terminate_process_tree(SERVICE_PROCESS.pid)
        SERVICE_PROCESS = None
        if SERVICE_LOG_HANDLE:
            SERVICE_LOG_HANDLE.close()
            SERVICE_LOG_HANDLE = None
        set_state(phase="stopped", healthy=False, pid=None, managed=False, message="start cancelled")
        return False, "应用正在退出，已取消启动 ReMe"
    set_state(phase="running", healthy=True, pid=SERVICE_PROCESS.pid, managed=True, message="")
    log(f"ReMe started mode={selected} pid={SERVICE_PROCESS.pid} config={config}")
    if CFG.get("start_tunnels_with_reme"):
        start_all_tunnels()
    return True, f"ReMe 已启动（{MODE_NAMES[selected]}）"


def adopted_reme_pid():
    """接入实例 = 规范端点（health_url）的监听进程（G4.2 条款 2）。

    多开（调试等业务自由）时，其余实例是旁观者，不清理。查找失败返回 None。
    """
    try:
        import psutil
        from urllib.parse import urlsplit

        port = urlsplit(health_url()).port or 80
        for conn in psutil.net_connections(kind="inet"):
            if conn.status == psutil.CONN_LISTEN and conn.laddr and conn.laddr.port == port:
                return conn.pid
    except Exception as exc:
        log(f"adopted pid lookup failed: {exc}")
    return None


def stop_service(include_tunnels: bool = True, only_attached: bool = True) -> tuple[bool, str]:
    global SERVICE_PROCESS
    if include_tunnels:
        stop_all_tunnels()
    processes = matching_reme_processes()
    if only_attached:
        # 只终止接入实例（规范端点的监听者）；旁观者调试实例保持不动
        attached = adopted_reme_pid()
        processes = [proc for proc in processes if proc.pid == attached] if attached else []
    managed_alive = bool(SERVICE_PROCESS and SERVICE_PROCESS.poll() is None)
    if not processes and not managed_alive and not probe_health():
        SERVICE_PROCESS = None
        _close_service_log_handle()
        set_state(phase="stopped", healthy=False, pid=None, managed=False, message="")
        return True, "ReMe 已经停止"
    set_state(phase="stopping")
    terminated_pids: set[int] = set()
    for proc in processes:
        terminate_process_tree(proc.pid)
        terminated_pids.add(proc.pid)
    if SERVICE_PROCESS and SERVICE_PROCESS.poll() is None and SERVICE_PROCESS.pid not in terminated_pids:
        terminate_process_tree(SERVICE_PROCESS.pid)
    wait_for_health(False, 10, STOP_PROBE_TIMEOUT)
    SERVICE_PROCESS = None
    _close_service_log_handle()
    healthy = probe_health()
    set_state(phase="error" if healthy else "stopped", healthy=healthy, pid=None, managed=False)
    return (not healthy), ("停止失败，2333端口仍响应" if healthy else "ReMe 已停止")


def restart_service() -> tuple[bool, str]:
    stop_service()
    return start_service()


def switch_mode(mode: str) -> tuple[bool, str]:
    old = CFG["mode"]
    if mode == old:
        return True, f"当前已经是{MODE_NAMES[mode]}"
    valid, detail = validate_install(mode)
    if not valid:
        return False, detail
    was_running = probe_health(MONITOR_PROBE_TIMEOUT)
    if was_running:
        ok, stop_detail = stop_service()
        if not ok:
            return False, stop_detail
    CFG["mode"] = mode
    if was_running:
        ok, start_detail = start_service(mode)
        if not ok:
            CFG["mode"] = old
            restored, restore_detail = start_service(old)
            return False, f"新模式启动失败：{start_detail}；旧模式恢复：{restore_detail if restored else '失败'}"
    save_config()
    return True, f"已切换到{MODE_NAMES[mode]}" + ("并重新启动" if was_running else "")


def target_key(target: dict) -> str:
    return tunnel_kit.target_key(target, default_remote_port=22333)


def target_connection(target: dict) -> str:
    return tunnel_kit.target_connection(target)


def ssh_command(target: dict, remote_command: str | None = None) -> list[str]:
    return tunnel_kit.build_ssh_command(
        target,
        2333,
        remote_command,
        default_remote_port=22333,
        remote_bind="127.0.0.1",
    )


def probe_tunnel(target: dict) -> bool:
    remote = (
        f"curl -sf --max-time 5 -H 'Content-Type: application/json' -d '{{}}' "
        f"http://127.0.0.1:{int(target.get('remote_port', 22333))}/health_check"
    )
    try:
        result = subprocess.run(
            ssh_command(target, remote),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            close_fds=True,
            creationflags=CREATE_NO_WINDOW,
            timeout=15,
        )
        return result.returncode == 0 and '"success":true' in result.stdout.replace(" ", "").lower()
    except (OSError, subprocess.TimeoutExpired):
        return False


def _sync_tunnel_mirrors() -> None:
    """将 TUNNEL_MANAGER 内部状态镜像同步到模块级字典，兼容既有状态读取与单测。"""
    with TUNNEL_MANAGER._lock:
        states = {k: bool(v.get("connected", False)) for k, v in TUNNEL_MANAGER._states.items()}
        wanted = {k: bool(v) for k, v in TUNNEL_MANAGER._wanted.items()}
        procs = {
            k: runner.proc
            for k, runner in TUNNEL_MANAGER._runners.items()
            if runner.state == tunnel_kit.STATE_OWNED and runner.proc is not None and runner.proc.poll() is None
        }
    TUNNEL_STATE.clear()
    TUNNEL_STATE.update(states)
    TUNNEL_WANTED.clear()
    TUNNEL_WANTED.update(wanted)
    TUNNEL_PROCS.clear()
    TUNNEL_PROCS.update(procs)


def _schedule_tunnel_tab_status_refresh() -> None:
    tab = TUNNEL_TAB_REF.get("tab")
    if tab is None:
        return

    def _do_refresh() -> None:
        cur = TUNNEL_TAB_REF.get("tab")
        if cur is None:
            return
        try:
            if cur.winfo_exists():
                cur.refresh_status_only()
        except tk.TclError:
            pass

    if in_ui_thread():
        _do_refresh()
    elif UI_HOST.get("root") is not None:
        ui_post(_do_refresh)


def _on_tunnel_manager_change(_summary: dict) -> None:
    _sync_tunnel_mirrors()
    refresh_tray_icon()
    if "MENU_DIRTY" in globals():
        MENU_DIRTY["dirty"] = True
    _schedule_tunnel_tab_status_refresh()


def _on_tunnel_manager_transition(target: dict, connected: bool, _detail: str) -> None:
    refresh_tray_icon()
    if not SHUTDOWN_STARTED.is_set() and not STOP_EVENT.is_set():
        status = "已连接" if connected else "已断开"
        notify(f"{target.get('name') or target.get('host') or 'VM'} 隧道{status}")


def _ensure_tunnel_manager_synced() -> None:
    targets = CFG.get("targets", [])
    if TUNNEL_MANAGER._targets != targets:
        TUNNEL_MANAGER.sync_targets(targets)


TUNNEL_MANAGER = tunnel_kit.TunnelManager(
    local_port_getter=lambda: 2333,
    default_local_port=2333,
    default_remote_port=22333,
    health_path="/health_check",
    health_expected='"success":true',
    health_method="POST",
    health_body="{}",
    remote_bind="127.0.0.1",
    local_health_fn=lambda _lp: bool(service_up()),
    remote_probe_fn=lambda t, _lp: bool(probe_tunnel(t)),
    on_change=_on_tunnel_manager_change,
    on_transition=_on_tunnel_manager_transition,
    lang="en" if str(CFG.get("ui_lang") or "zh").lower().startswith("en") else "zh",
    log=log,
)
TUNNEL_MANAGER.sync_targets(CFG.get("targets", []))


def set_tunnel_state(target: dict, connected: bool, *, announce: bool = True) -> None:
    """Publish one tunnel state transition to every user-visible status channel."""
    key = target_key(target)
    previous = bool(TUNNEL_STATE.get(key, False))
    connected = bool(connected)
    TUNNEL_STATE[key] = connected
    with TUNNEL_MANAGER._lock:
        if key in TUNNEL_MANAGER._states:
            TUNNEL_MANAGER._states[key]["connected"] = connected
            if not connected:
                TUNNEL_MANAGER._states[key]["state"] = tunnel_kit.STATE_NONE
    if previous == connected:
        return
    refresh_tray_icon()
    if announce and not SHUTDOWN_STARTED.is_set() and not STOP_EVENT.is_set():
        status = "已连接" if connected else "已断开"
        notify(f"{target.get('name') or target.get('host') or 'VM'} 隧道{status}")


def start_tunnel(target: dict) -> tuple[bool, str]:
    key = target_key(target)
    name = target.get("name") or target.get("host") or "VM"
    if STOP_EVENT.is_set():
        return False, f"应用正在退出，已取消启动 {name} 隧道"
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.set_language(ui_lang())
    ok, detail = TUNNEL_MANAGER.connect_target(target, wait_verify_s=5.0, announce=True)
    _sync_tunnel_mirrors()
    if ok:
        log(f"tunnel started target={key}")
    return ok, detail


def stop_tunnel(target: dict, clear_wanted: bool = True, stop_adopted: bool = True) -> None:
    """停止隧道；用户主动停止时清除自愈意图，并按逐参数精确签名补停收养态进程。"""
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.disconnect_target(
        target,
        stop_adopted=stop_adopted,
        clear_wanted=clear_wanted,
        announce=True,
    )
    _sync_tunnel_mirrors()


def start_all_tunnels() -> tuple[bool, str]:
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.set_language(ui_lang())
    ok, detail = TUNNEL_MANAGER.connect_all_enabled()
    _sync_tunnel_mirrors()
    return ok, detail


def stop_all_tunnels() -> tuple[bool, str]:
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.disconnect_all(stop_adopted=True)
    _sync_tunnel_mirrors()
    return True, "ssh 隧道已停止"


def refresh_tunnels() -> None:
    """每轮健康检查调用：委托 TUNNEL_MANAGER 执行先收养后自愈的防抖退避巡检。"""
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.set_language(ui_lang())
    TUNNEL_MANAGER.probe_and_heal_once(auto_heal=True, announce=True)
    _sync_tunnel_mirrors()


def seed_tunnels_wanted() -> None:
    """启动时按配置播种自愈在线意图（用户手动停过的目标不会被自动重拉）。"""
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.seed_wanted(bool(CFG.get("start_tunnels_with_reme")))
    _sync_tunnel_mirrors()


def notify(message: str) -> bool:
    log(message)
    if TRAY_ICON:
        try:
            TRAY_ICON.notify(message, t(APP_NAME))
            return True
        except Exception as exc:  # noqa: BLE001 - 气泡发不出去不该影响动作本身，但必须留痕
            # 以前这里是 `pass`：气泡失败完全无声。而 notify() 是所有托盘动作的反馈通道，
            # 它坏掉的表现与"点了没反应"一模一样 —— 正是本次排查里最难分辨的那一类。
            log(f"balloon failed: {type(exc).__name__}: {exc}")
    return False


def run_action(function, refresh=True, notify_result=True) -> None:
    def worker():
        if SHUTDOWN_STARTED.is_set():
            log("action ignored: shutdown already started")
            return
        if not ACTION_LOCK.acquire(blocking=False):
            notify("正在执行另一项操作")
            return
        try:
            if SHUTDOWN_STARTED.is_set():
                log("action cancelled before execution: shutdown already started")
                return
            ok, detail = function()
            message = ("成功：" if ok else "失败：") + detail
            if SHUTDOWN_STARTED.is_set():
                log(f"action completed during shutdown; notification suppressed: {message}")
            elif notify_result:
                notify(message)
            else:
                log(message)
        except Exception as exc:
            log(f"action failed: {exc}")
            if not SHUTDOWN_STARTED.is_set():
                notify(f"操作失败：{exc}")
        finally:
            ACTION_LOCK.release()
            if refresh and not SHUTDOWN_STARTED.is_set():
                refresh_service_state()
                if TRAY_ICON:
                    refresh_tray_menu()
    threading.Thread(target=worker, daemon=True).start()


def open_path(path) -> None:
    target = str(path)
    if target.startswith(("http://", "https://")):
        webbrowser.open(target)
        return
    if Path(target).exists():
        os.startfile(target)
    else:
        notify(f"路径不存在：{target}")


def choose_from_list(parent, title: str, options: list[str], prompt: str) -> str | None:
    """Small modal picker used when a scan finds several candidates."""
    chosen: dict[str, str | None] = {"value": None}
    master = parent if parent is not None else ui_parent()
    dialog = toplevel(master)
    dialog.title(f"{t(APP_NAME)} · {title}")
    attach_dialog(master, dialog)
    dialog.grab_set()
    body = ttk.Frame(dialog, padding=14)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=prompt, font=FONT_UI).pack(anchor="w", pady=(0, 8))
    box = tk.Listbox(body, height=min(len(options), 8), width=max(len(item) for item in options) + 2,
                     activestyle="none", font=FONT_UI)
    for option in options:
        box.insert("end", option)
    box.selection_set(0)
    box.pack(fill="both", expand=True)
    row = ttk.Frame(body)
    row.pack(fill="x", pady=(10, 0))

    def confirm(_event=None):
        selection = box.curselection()
        chosen["value"] = options[selection[0]] if selection else None
        dialog.destroy()

    ttk.Button(row, text="使用这个", command=confirm).pack(side="right")
    ttk.Button(row, text="取消", command=dialog.destroy).pack(side="right", padx=(0, 6))
    box.bind("<Double-Button-1>", confirm)
    dialog.wait_window()
    return chosen["value"]


SERVICE_PORT_TEXT = "2333"
# 随包文档的布局：docs/<lang>/setup.md + docs/<lang>/configuration.md。
# 文档只放文档；capture 脚本属于技能/运行资源，放在 skills/capture/。
INTEGRATION_DOC_NAME = "setup.md"
CONFIG_DOC_NAME = "configuration.md"
# 脚本正文只在 skills/capture/ 里存一份，复制时才按占位符拼进正文，避免两处内容漂移。
# 占位符是 ASCII，放在正文里（正文本身中英两份），因此这里不需要任何文案，也就不会与语言版本脱节。
INTEGRATION_DOC_SCRIPTS: tuple[tuple[str, str], ...] = (
    ("<!--APPENDIX A-->", "capture.mjs"),
    ("<!--APPENDIX B-->", "capture_cc.mjs"),
    ("<!--APPENDIX C-->", "capture_zcode.mjs"),
)
SETUP_GUIDE_MIN_CHARS = 20000


def doc_file_dir() -> Path:
    """随工具分发的文档目录（``docs/``）；打包后随 ``_internal`` 一起走。

    开发态在仓库根（``APP_DIR``，模板 1.1.2 起四区同一锚点），打包态在 exe 目录。
    """
    for candidate in (APP_DIR / "docs", APP_DIR / "_internal" / "docs"):
        if candidate.is_dir():
            return candidate
    return APP_DIR / "docs"

def capture_script_dir() -> Path:
    """capture 脚本目录（``skills/capture``）；不再放在 docs 下。"""
    for candidate in (APP_DIR / "skills" / "capture", APP_DIR / "_internal" / "skills" / "capture"):
        if candidate.is_dir():
            return candidate
    return APP_DIR / "skills" / "capture"


def integration_doc_markdown() -> str:
    """接入文档正文：按界面语言取 ``docs/<lang>/setup.md``，并把附录脚本按占位符拼进去。

    端口与 workspace 现场替换成当前配置的值；脚本在文件系统里各保留一份
    （``docs/capture.mjs``、``docs/capture_cc.mjs``），复制时才拼接，避免两处内容漂移。
    占位符若没被替换（脚本缺失），也要把它清掉：正文里留一个 HTML 注释对读者毫无意义。
    """
    directory = doc_file_dir()
    scripts = capture_script_dir()
    lang = "en" if ui_lang() == "en" else "zh"
    path = directory / lang / INTEGRATION_DOC_NAME
    if not path.exists():
        fallback = directory / "zh" / INTEGRATION_DOC_NAME
        if fallback.exists():
            path = fallback
    if not path.exists():
        return t("setup_guide_is_missing_make_sure_the_doc_folder")
    body = path.read_text(encoding="utf-8")
    body = body.replace("<REME_PORT>", SERVICE_PORT_TEXT).replace(
        "<REME_WORKSPACE>", str(reme_root() / "workspace"))
    for marker, name in INTEGRATION_DOC_SCRIPTS:
        script = scripts / name
        if script.exists():
            block = "```javascript\n" + script.read_text(encoding="utf-8").rstrip() + "\n```"
        else:
            # 缺脚本时给一句可读的说明，但绝不留下占位符。
            block = f"_(missing from skills/capture/: {name})_"
        body = body.replace(marker, block)
    return body


def show_integration_doc() -> None:
    """在同一个内置窗口里阅读接入文档；要交给 AI 时用「复制接入文档」。"""
    show_doc_viewer(integration_doc_markdown, " · 接入 Agent 文档")


def copy_integration_doc() -> None:
    """把接入文档（含附录 A 脚本）放进剪贴板，提示粘贴给 AI。"""
    doc = integration_doc_markdown()
    if copy_to_clipboard(doc):
        toast("接入文档已复制：粘贴给 AI，让它先探测本机客户端，再接到 ReMe")
    else:
        notify(t("复制失败"))


def _console_guide_markdown() -> str:
    """设置说明的正文（内容随工具分发，见 guide.py）。"""
    return guide.guide_markdown({
        "lang": ui_lang(),
        "reme_root": str(reme_root()),
        "mode_label": t(MODE_NAMES.get(CFG.get("mode"), CFG.get("mode") or "")),
        "config_path": str(mode_config_path()),
        "workspace": str(reme_root() / "workspace"),
        "env_path": str(reme_root() / ".env"),
        "logs": str(reme_root() / "logs"),
        "service_url": "http://127.0.0.1:2333/",
        "version": VERSION,
    })


def show_doc_viewer(build_markdown=None, title_suffix: str = " · 设置说明") -> None:
    """在内置窗口里渲染设置说明。

    内容随工具分发（``guide.py``），不再依赖 ReMe 安装目录里的 Markdown 文件——那份文件
    是某台机器上写的、普通用户装完 ReMe 并不会带着它，而且里面的路径不具备通用性。
    正文讲通用做法，只有「本机路径」那一节在打开时现场取值。
    """
    def ui():
        host = UI_HOST.get("root")
        if host is None:
            return
        root = toplevel(host)
        AUX_WINDOWS.append(root)   # 留住引用，避免被 GC 掉
        root.title(app_title() + t(title_suffix))
        markdown = (build_markdown or _console_guide_markdown)()
        root.geometry("1120x780")
        root.minsize(760, 520)
        frame = ttk.Frame(root, padding=10)
        frame.pack(fill="both", expand=True)
        text = tk.Text(frame, wrap="word", padx=24, pady=18, borderwidth=0, cursor="arrow",
                       background=THEME["panel"], foreground=THEME["text"], insertbackground=THEME["text"])
        scroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        base = ("Microsoft YaHei UI", 10)
        text.configure(font=base, spacing1=2, spacing3=4)
        text.tag_configure("h1", font=(base[0], 20, "bold"), spacing1=14, spacing3=10)
        text.tag_configure("h2", font=(base[0], 15, "bold"), spacing1=12, spacing3=7)
        text.tag_configure("h3", font=(base[0], 12, "bold"), spacing1=9, spacing3=5)
        text.tag_configure("bold", font=(base[0], base[1], "bold"))
        text.tag_configure("list", lmargin1=18, lmargin2=36)

        def apply_doc_tags() -> None:
            """说明文档里的代码块/引用/表格颜色跟着主题走（以前写死浅色，深色下看不清）。"""
            text.tag_configure("code", font=("Cascadia Mono", 9), background=THEME["code_bg"],
                               foreground=THEME["text"], lmargin1=18, lmargin2=18)
            text.tag_configure("quote", foreground=THEME["muted"], lmargin1=18, lmargin2=18)
            text.tag_configure("table", font=("Cascadia Mono", 9), background=THEME["table_bg"],
                               foreground=THEME["text"])

        apply_doc_tags()
        THEME_HOOKS.append(apply_doc_tags)
        root.bind("<Destroy>", lambda event: THEME_HOOKS.remove(apply_doc_tags)
                  if event.widget is root and apply_doc_tags in THEME_HOOKS else None)
        link_count = 0

        def insert_inline(line: str, base_tag: str | None = None):
            nonlocal link_count
            pattern = re.compile(r"(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")
            position = 0
            for match in pattern.finditer(line):
                text.insert("end", line[position:match.start()], base_tag)
                token = match.group(0)
                if token.startswith("**"):
                    text.insert("end", token[2:-2], (base_tag, "bold") if base_tag else "bold")
                elif token.startswith("`"):
                    text.insert("end", token[1:-1], (base_tag, "code") if base_tag else "code")
                else:
                    label, url = re.match(r"\[([^\]]+)\]\(([^)]+)\)", token).groups()
                    tag = f"link-{link_count}"
                    link_count += 1
                    text.tag_configure(tag, foreground=THEME["link"], underline=True)
                    text.tag_bind(tag, "<Enter>", lambda _e: text.configure(cursor="hand2"))
                    text.tag_bind(tag, "<Leave>", lambda _e: text.configure(cursor="arrow"))
                    text.tag_bind(tag, "<Button-1>", lambda _e, u=url: webbrowser.open(u))
                    text.insert("end", label, (base_tag, tag) if base_tag else tag)
                position = match.end()
            text.insert("end", line[position:], base_tag)

        in_code = False
        for raw in markdown.splitlines():
            if raw.strip().startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                text.insert("end", raw + "\n", "code")
            elif raw.startswith("### "):
                insert_inline(raw[4:], "h3"); text.insert("end", "\n")
            elif raw.startswith("## "):
                insert_inline(raw[3:], "h2"); text.insert("end", "\n")
            elif raw.startswith("# "):
                insert_inline(raw[2:], "h1"); text.insert("end", "\n")
            elif re.match(r"^\s*[-*+]\s+", raw):
                insert_inline("• " + re.sub(r"^\s*[-*+]\s+", "", raw), "list"); text.insert("end", "\n")
            elif re.match(r"^\s*\d+[.)]\s+", raw):
                insert_inline(raw.strip(), "list"); text.insert("end", "\n")
            elif raw.startswith("> "):
                insert_inline(raw[2:], "quote"); text.insert("end", "\n")
            elif raw.startswith("|") and raw.endswith("|"):
                if not re.match(r"^\|[\s:|-]+\|$", raw):
                    text.insert("end", "  ".join(cell.strip() for cell in raw.strip("|").split("|")) + "\n", "table")
            elif re.match(r"^\s*([-*_])\1\1+\s*$", raw):
                text.insert("end", "─" * 72 + "\n", "quote")
            else:
                insert_inline(raw); text.insert("end", "\n")
        text.configure(state="disabled")

    ui_post(ui)


def copy_to_clipboard(value: str) -> bool:
    """把文本放进剪贴板（必须在 UI 线程里调用：剪贴板要一个活着的 Tk 窗口）。"""
    host = UI_HOST.get("root")
    if host is None:
        return False
    try:
        host.clipboard_clear()
        host.clipboard_append(value)
        host.update_idletasks()
        return True
    except tk.TclError:
        return False


def path_guide_items() -> list[dict]:
    """「文件都在哪」的清单：名称、说明、路径、打开动作。"""
    root = reme_root()
    return [
        {"name": "ReMe 目录", "desc": "安装根目录，config / workspace / logs 都在下面",
         "path": root, "action": lambda: open_path(root)},
        {"name": "workspace", "desc": "你的记忆文件（Markdown），可以直接翻看或备份",
         "path": root / "workspace", "action": lambda: open_path(root / "workspace")},
        {"name": "当前配置", "desc": "设置页保存后生效的 app*.yaml；一般不用手改",
         "path": mode_config_path(), "action": lambda: open_path(mode_config_path())},
        {"name": "官方 default 配置", "desc": "ReMe 自带的默认配置，只读参考",
         "path": official_default_path(), "action": lambda: open_path(official_default_path())},
        {"name": ".env（凭据）", "desc": "LLM / Embedding 的地址与 Key，注意别外传",
         "path": root / ".env", "action": open_env_template},
        {"name": "日志目录", "desc": "出问题时看这里的 *.log",
         "path": root / "logs", "action": lambda: open_path(root / "logs")},
        {"name": "设置说明", "desc": "内置的接入与排障说明（在窗口里打开，不依赖 ReMe 目录）",
         "path": "（内置文档）", "action": show_doc_viewer},
        {"name": "接入 Agent 文档", "desc": "怎么把 Codex、Claude Code、DSH 接到 ReMe 上（可阅读，也可复制给 AI，由它探测后逐端接上）",
         "path": "（内置文档）", "action": show_integration_doc},
    ]


def _copy_path(value: str) -> None:
    notify(t("已复制路径：") + value if copy_to_clipboard(value) else t("复制失败"))


def show_path_guide() -> None:
    """「路径与入口」窗口：替代托盘里堆着的一排「打开…」。"""
    ui_post(_open_path_guide)


def _open_path_guide() -> None:
    host = UI_HOST.get("root")
    if host is None:
        return
    apply_theme()
    items = path_guide_items()
    win = toplevel(host)
    AUX_WINDOWS.append(win)
    GUIDE_WINDOW["win"] = win
    win.bind("<Destroy>", lambda event: (GUIDE_WINDOW.update({"win": None})
                                         if event.widget is win else None))
    win.title(app_title() + t(" · 路径与入口"))
    win.geometry("1000x470")
    win.minsize(780, 380)
    body = ttk.Frame(win, padding=16)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=t("这些文件在哪、点一下就能打开；平时改配置请用设置页，这里只是帮你找到它们。"),
              font=FONT_UI, foreground=THEME["muted"], wraplength=920, justify="left").grid(
        row=0, column=0, columnspan=5, sticky="w", pady=(0, 12))
    for index, item in enumerate(items, start=1):
        ttk.Label(body, text=t(item["name"]), font=FONT_BOLD).grid(row=index, column=0, sticky="w", pady=5)
        ttk.Label(body, text=t(item["desc"]), font=FONT_HINT, foreground=THEME["muted"],
                  wraplength=300, justify="left").grid(row=index, column=1, sticky="w", padx=(12, 12))
        path_text = str(item["path"])
        if not re.search(r"[:\\\\/]", path_text):
            path_text = t(path_text)      # 「（内置文档）」这类说明性取值也要翻；真路径原样
        tk.Label(body, text=path_text, font=FONT_HINT, foreground=THEME["link"],
                 background=THEME["bg"], anchor="w", justify="left", wraplength=330).grid(
            row=index, column=2, sticky="w")
        ttk.Button(body, text=t("打开"), width=8, command=item["action"]).grid(
            row=index, column=3, sticky="e", padx=(12, 4))
        ttk.Button(body, text=t("复制路径"), width=10,
                   command=lambda path=str(item["path"]): _copy_path(path)).grid(row=index, column=4, sticky="e")
    body.columnconfigure(1, weight=1)
    footer = ttk.Frame(body)
    footer.grid(row=len(items) + 1, column=0, columnspan=5, sticky="ew", pady=(16, 0))
    ttk.Label(footer, text=t("密钥只放在 .env；改完配置记得回设置页保存。"),
              font=FONT_HINT, foreground=THEME["muted"]).pack(side="left")
    ttk.Button(footer, text=t("关闭"), command=win.destroy).pack(side="right")
    restyle_widgets(win)


def open_env_template() -> None:
    path = reme_root() / ".env"
    if not path.exists():
        path.write_text(
            "# ReMe LLM configuration\n"
            "LLM_BACKEND=openai\n"
            "LLM_MODEL_NAME=qwen3.7-plus\n"
            "LLM_API_KEY=\n"
            "LLM_BASE_URL=\n\n"
            "# Optional embedding configuration\n"
            "EMBEDDING_BACKEND=openai\n"
            "EMBEDDING_MODEL_NAME=text-embedding-v4\n"
            "EMBEDDING_API_KEY=\n"
            "EMBEDDING_BASE_URL=\n",
            encoding="utf-8",
        )
    os.startfile(str(path))


def toggle_autostart(_icon, _item) -> None:
    want = not autostart.is_autostart_enabled()
    try:
        autostart.set_autostart(want)
        ok = autostart.is_autostart_enabled() == want
    except Exception as exc:  # noqa: BLE001 - 注册表写入失败不得中断托盘回调
        log(f"autostart toggle failed: {exc}")
        ok = False
    if ok:
        notify(t("已开启开机自启") if want else t("已关闭开机自启"))
    else:
        notify(t("修改开机自启失败，请查看日志"))
    refresh_tray_menu(force=True)


def toggle_start_on_launch(_icon, _item) -> None:
    CFG["start_on_launch"] = not CFG.get("start_on_launch", False)
    save_config()
    if TRAY_ICON:
        refresh_tray_menu()


def _set_start_tunnels_with_reme(enabled: bool) -> None:
    CFG["start_tunnels_with_reme"] = bool(enabled)
    save_config()
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.seed_wanted(bool(enabled))
    _sync_tunnel_mirrors()
    TUNNEL_MANAGER.wake()
    MONITOR_WAKE_EVENT.set()
    if TRAY_ICON:
        refresh_tray_menu(force=True)
    _schedule_tunnel_tab_status_refresh()


def toggle_tunnels_on_start(_icon, _item) -> None:
    _set_start_tunnels_with_reme(not CFG.get("start_tunnels_with_reme", False))


def set_probe_interval(seconds: int) -> None:
    """Persist and immediately apply the shared ReMe/tunnel status refresh interval."""
    seconds = int(seconds)
    if seconds not in PROBE_INTERVAL_VALUES:
        raise ValueError("状态刷新间隔不受支持")
    CFG["probe_interval_sec"] = seconds
    CFG["probe_interval_user_set"] = True
    save_config()
    MONITOR_WAKE_EVENT.set()
    label = next(label for value, label in PROBE_INTERVAL_CHOICES if value == seconds)
    notify(f"状态刷新间隔已设为 {label}")


def build_probe_interval_menu() -> pystray.Menu:
    def action(value: int):
        return lambda _icon, _item: set_probe_interval(value)

    def checked(value: int):
        return lambda _item: int(CFG.get("probe_interval_sec", 300)) == value

    return pystray.Menu(*(
        pystray.MenuItem(
            menu_text(label),
            action(seconds),
            checked=checked(seconds),
        )
        for seconds, label in PROBE_INTERVAL_CHOICES
    ))


def scan_local_keys() -> list[str]:
    return tunnel_kit.scan_local_keys()


def target_has_key(target: dict) -> bool:
    return tunnel_kit.target_has_key(target)


def validate_targets(targets: list[dict]) -> None:
    normalized = tunnel_kit.validate_targets(targets, default_remote_port=22333, lang=ui_lang())
    for raw, norm in zip(targets, normalized):
        raw.update(norm)


def edit_target_dialog(parent, target: dict | None = None) -> dict | None:
    initial = deep_copy(target or {
        "name": "Ubuntu24.04", "user": "ubuntu", "host": "192.168.1.100",
        "port": 22, "remote_port": 22333, "key": "", "enabled": True,
    })
    window = toplevel(parent)
    window.title("编辑 ssh 目标" if target else "添加 ssh 目标")
    window.geometry("520x350")
    attach_dialog(parent, window)
    window.grab_set()
    body = ttk.Frame(window, padding=14)
    body.pack(fill="both", expand=True)
    fields = (("名称", "name"), ("用户名", "user"), ("主机 / IP / SSH 别名", "host"),
              ("SSH 端口", "port"), ("VM 映射端口", "remote_port"), ("私钥路径（留空使用 ~/.ssh）", "key"))
    variables = {}
    for row, (label, key) in enumerate(fields):
        ttk.Label(body, text=label).grid(row=row, column=0, sticky="w", pady=5)
        variables[key] = tk.StringVar(value=str(initial.get(key, "")))
        ttk.Entry(body, textvariable=variables[key], width=46).grid(row=row, column=1, sticky="ew", padx=(10, 0), pady=5)
    enabled = tk.BooleanVar(value=bool(initial.get("enabled", True)))
    ttk.Checkbutton(body, text="启用（参与隧道连接与状态统计）", variable=enabled).grid(
        row=len(fields), column=0, columnspan=2, sticky="w", pady=6)
    local_keys = scan_local_keys()
    ttk.Label(body, text="本机密钥：" + ("、".join(Path(item).name for item in local_keys) if local_keys else "未发现"),
              foreground="#666666").grid(row=len(fields) + 1, column=0, columnspan=2, sticky="w")
    body.columnconfigure(1, weight=1)
    result = {}

    def accept():
        candidate = {key: value.get().strip() for key, value in variables.items()}
        candidate["name"] = candidate["name"] or candidate["host"] or "VM"
        candidate["enabled"] = enabled.get()
        try:
            validate_targets([candidate])
        except ValueError as exc:
            messagebox.showerror(APP_NAME, str(exc), parent=window)
            return
        result.update(candidate)
        window.destroy()

    buttons = ttk.Frame(body)
    buttons.grid(row=len(fields) + 2, column=0, columnspan=2, sticky="e", pady=(16, 0))
    ttk.Button(buttons, text="取消", command=window.destroy).pack(side="left", padx=6)
    ttk.Button(buttons, text="确定", command=accept).pack(side="left")
    window.bind("<Return>", lambda _event: accept())
    parent.wait_window(window)
    return result or None


def choose_target_dialog(title: str) -> dict | None:
    targets = CFG.get("targets", [])
    if not targets:
        notify("还没有 ssh 目标")
        return None
    if len(targets) == 1:
        return targets[0]
    parent = ui_parent()
    if parent is None:
        return None
    root = toplevel(parent)
    root.title(title)
    root.geometry("460x300")
    box = tk.Listbox(root)
    box.pack(fill="both", expand=True, padx=12, pady=12)
    for target in targets:
        box.insert("end", f"{target['name']}  {target['user']}@{target['host']}:{target['port']}")
    selected = {}

    def accept():
        indexes = box.curselection()
        if indexes:
            selected["target"] = targets[indexes[0]]
        root.destroy()

    ttk.Button(root, text="确定", command=accept).pack(side="right", padx=12, pady=(0, 12))
    ttk.Button(root, text="取消", command=root.destroy).pack(side="right", pady=(0, 12))
    root.wait_window()
    return selected.get("target")


def target_line(target: dict) -> str:
    connected = "●" if TUNNEL_STATE.get(target_key(target), False) else "○"
    key_status = "🔑" if target_has_key(target) else "无密钥"
    enabled = "☑" if target.get("enabled", True) else "☐"
    return f"{enabled} {target['name']}  {target['host']}  {connected} {key_status}"


def _stop_tunnel_async(target_snapshot: dict) -> None:
    """在后台线程持 ACTION_LOCK 停止隧道，避免阻塞托盘或 UI 线程。"""
    snapshot = deep_copy(target_snapshot)

    def worker() -> None:
        try:
            with ACTION_LOCK:
                stop_tunnel(snapshot)
        except Exception as exc:  # noqa: BLE001
            log(f"async stop_tunnel failed: {exc}")
        finally:
            if TRAY_ICON and not SHUTDOWN_STARTED.is_set():
                refresh_tray_menu()

    threading.Thread(target=worker, name="reme-stop-tunnel", daemon=True).start()


def toggle_target(target: dict):
    def action(_icon, _item):
        target["enabled"] = not target.get("enabled", True)
        save_config()
        if target["enabled"] and service_is_healthy():
            run_action(lambda: start_tunnel(target), notify_result=False)
        else:
            _stop_tunnel_async(target)
            if TRAY_ICON:
                refresh_tray_menu()
    return action


def add_target(_icon=None, _item=None) -> None:
    def ui():
        parent = ui_parent()
        if parent is None:
            return
        candidate = edit_target_dialog(parent)
        if candidate:
            try:
                validate_targets(CFG["targets"] + [candidate])
                CFG["targets"].append(candidate)
                save_config()
            except ValueError as exc:
                messagebox.showerror(APP_NAME, str(exc), parent=parent)
        if TRAY_ICON:
            refresh_tray_menu()
    ui_post(ui)


def edit_target(_icon=None, _item=None) -> None:
    def ui():
        parent = ui_parent()
        if parent is None:
            return
        selected = choose_target_dialog("选择要编辑的 ssh 目标")
        if not selected:
            return
        candidate = edit_target_dialog(parent, selected)
        if candidate:
            others = [item for item in CFG["targets"] if item is not selected]
            try:
                validate_targets(others + [candidate])
                old_snapshot = deep_copy(selected)
                selected.clear(); selected.update(candidate)
                save_config()
                _stop_tunnel_async(old_snapshot)
            except ValueError as exc:
                messagebox.showerror(APP_NAME, str(exc), parent=parent)
        if TRAY_ICON:
            refresh_tray_menu()
    ui_post(ui)


def delete_target(_icon=None, _item=None) -> None:
    def ui():
        parent = ui_parent()
        if parent is None:
            return
        selected = choose_target_dialog("选择要删除的 ssh 目标")
        if not selected:
            return
        accepted = messagebox.askyesno(APP_NAME, f"确定删除 {selected['name']}（{selected['host']}）？", parent=parent)
        if accepted:
            old_snapshot = deep_copy(selected)
            CFG["targets"] = [item for item in CFG["targets"] if item is not selected]
            save_config()
            _stop_tunnel_async(old_snapshot)
            if TRAY_ICON:
                refresh_tray_menu()
    ui_post(ui)


def rescan_keys(_icon=None, _item=None) -> None:
    keys = scan_local_keys()
    notify("已扫描本机 SSH 密钥：" + ("、".join(Path(item).name for item in keys) if keys else "未发现"))
    refresh_tray_menu()


def _tunnel_theme_colors() -> dict[str, str]:
    return {
        "muted": THEME["muted"],
        "ok": THEME["ok"],
        "error": THEME["err"],
        "warn": THEME["warn"],
        "accent": THEME["link"],
        "offline": THEME["muted"],
    }


def _open_discover_ssh_hosts_ui() -> None:
    tab = TUNNEL_TAB_REF.get("tab")
    if tab is not None:
        try:
            if tab.winfo_exists():
                show_settings()
                tab.open_discover_dialog()
                return
        except tk.TclError:
            pass
    parent = ui_parent()
    if parent is None:
        return
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.set_language(ui_lang())
    current_targets = deep_copy(CFG.get("targets", []))
    outcome = tunnel_ui.run_discover_hosts_dialog(
        parent,
        tunnel_manager=TUNNEL_MANAGER,
        existing_targets=current_targets,
        default_remote_port=22333,
        on_ui_post=ui_post,
        on_apply_icon=apply_window_icon,
        theme_colors=_tunnel_theme_colors(),
        lang=ui_lang(),
    )
    if not outcome:
        return
    selected = outcome.get("imported") or []
    connect_now = bool(outcome.get("connect_now", True))
    merged, added = tunnel_ui.merge_discovered_targets(
        current_targets,
        selected,
        default_remote_port=22333,
    )
    if not added:
        return
    CFG["targets"] = deep_copy(merged)
    save_config()
    TUNNEL_MANAGER.sync_targets(CFG["targets"])
    TUNNEL_MANAGER.seed_wanted(bool(CFG.get("start_tunnels_with_reme")))
    _sync_tunnel_mirrors()
    TUNNEL_MANAGER.wake()
    MONITOR_WAKE_EVENT.set()
    if TRAY_ICON:
        refresh_tray_menu(force=True)
    if connect_now:
        def _connect_added() -> None:
            for entry in added:
                ok, detail = TUNNEL_MANAGER.connect_target(entry)
                if not ok:
                    notify(f"{entry.get('name') or entry.get('host')}: {detail}")
            _sync_tunnel_mirrors()

        threading.Thread(target=_connect_added, name="reme-discover-connect", daemon=True).start()


def build_targets_menu() -> pystray.Menu:
    _ensure_tunnel_manager_synced()
    TUNNEL_MANAGER.set_language(ui_lang())
    items = tunnel_ui.build_tunnel_menu_items(
        pystray_mod=pystray,
        tunnel_manager=TUNNEL_MANAGER,
        get_targets=lambda: CFG.get("targets", []),
        get_auto_connect=lambda: bool(CFG.get("start_tunnels_with_reme")),
        on_toggle_auto_connect=_set_start_tunnels_with_reme,
        get_probe_interval=None,
        on_set_probe_interval=None,
        on_discover_hosts=lambda: ui_post(_open_discover_ssh_hosts_ui),
        on_open_settings=lambda: show_settings(),
        on_notify=notify,
        lang=ui_lang(),
    )
    return pystray.Menu(*items)


FONT_UI = ("Microsoft YaHei UI", 10)
FONT_SECTION = ("Microsoft YaHei UI", 11, "bold")
FONT_BOLD = ("Microsoft YaHei UI", 10, "bold")
FONT_HINT = ("Microsoft YaHei UI", 9)
FONT_NUM = ("Microsoft YaHei UI", 12, "bold")

# ---------------- 主题（浅色 / 深色） ----------------
PALETTES = {
    "light": {
        "bg": "#f4f5f7", "panel": "#ffffff", "text": "#111827", "text2": "#374151",
        "muted": "#6b7280", "disabled": "#4b5563", "link": "#0969da",
        "ok": "#0a7d28", "warn": "#b26a00", "err": "#b3261e",
        "indicator_edge": "#98a1ae",
        "field_bg": "#ffffff", "field_fg": "#111827", "tip_bg": "#ffffe0", "tip_fg": "#111827",
        "toast_bg": "#1f2937", "toast_fg": "#f9fafb", "sel_bg": "#cfe3ff", "border": "#d0d4da",
        "code_bg": "#f3f3f3", "table_bg": "#fafafa",
    },
    "dark": {
        "bg": "#1b1f27", "panel": "#222833", "text": "#e8eaed", "text2": "#c7ccd6",
        "muted": "#98a2b3", "disabled": "#aab3c2", "link": "#6cb6ff",
        "ok": "#4ade80", "warn": "#fbbf24", "err": "#f87171",
        "indicator_edge": "#b9c3d1",
        "field_bg": "#2a313d", "field_fg": "#e8eaed", "tip_bg": "#2f3744", "tip_fg": "#e8eaed",
        "toast_bg": "#3b4354", "toast_fg": "#f3f4f6", "sel_bg": "#33507a", "border": "#3a4250",
        "code_bg": "#2a313d", "table_bg": "#242b36",
    },
}
THEME: dict = dict(PALETTES["light"])


def theme_name() -> str:
    return "dark" if str(CFG.get("theme") or "light").lower() == "dark" else "light"


# 浅色/深色共用同一个 ttk 引擎：
#   1) 两个引擎的控件高度不一样（vista 27px / clam 33px），一切主题整页都会位移；
#   2) clam 在这台机器上把「选中」画成 ✗、未选画成实心块，勾选框含义正好反了；
#   3) alt 是 Tk 自带引擎，接受完整的颜色配置，勾选框就是标准的空框/对勾。
TTK_ENGINE = "alt"
COLOR_KEYS = ("bg", "panel", "text", "text2", "muted", "disabled", "link", "ok", "warn", "err",
              "field_bg", "field_fg", "tip_bg", "tip_fg", "toast_bg", "toast_fg", "sel_bg", "border",
              "code_bg", "table_bg")
PALETTE_BEFORE: dict = dict(PALETTES["light"])
# 勾选/单选指示框：Tk 原图在深色底上是没有抗锯齿的灰白细线，换成自制图。
# 13px 是 alt 引擎在 100% 缩放下的指示框边长，取同值才不会挪动布局。
INDICATOR_PIXELS = 13
INDICATOR_IMAGES: dict = {}
INDICATOR_ELEMENTS: set = set()
# 每个样式名最初（还没被我们改过）的 layout：切主题时都从它重建，避免越改越走样。
INDICATOR_BASE_LAYOUT: dict = {}


def _relabel_layout(nodes, old: str, new: str) -> list:
    """把 ttk layout 树里的旧元素名换成新元素名，其余结构原样保留。"""
    result = []
    for name, options in nodes:
        options = dict(options)
        children = options.get("children")
        if children:
            options["children"] = _relabel_layout(children, old, new)
        result.append((new if name == old else name, options))
    return result


def draw_indicator(kind: str, state: str, theme: dict, pixels: int = INDICATOR_PIXELS) -> Image.Image:
    """画一枚指示图。kind ∈ {check, radio}，state ∈ {normal, selected, disabled, disabled-selected}。

    Tk 自带的指示框是 C 代码逐像素画的：13px 的圆和方块没有抗锯齿，深色底上那圈浅灰
    细线放大看就是一团糊。这里改成自己画：尺寸取一样的 13px（布局不动），边缘用 4 倍
    超采样缩放得到，所以深浅两色下边缘都是干净的。
    """
    ratio = 4
    box = pixels * ratio
    image = Image.new("RGBA", (box, box), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    disabled = state.startswith("disabled")
    selected = state.endswith("selected")
    # 指示框的描边单独给一档颜色：它要压在深色底/浅色底上都看得见，
    # 直接用 border 在深色下几乎与背景同色（用户反馈「对比不强烈」）。
    edge = theme["disabled"] if disabled else theme.get("indicator_edge", theme["border"])
    fill = theme["bg"] if disabled else theme["field_bg"]
    mark = theme["disabled"] if disabled else theme["ok"]
    stroke = max(ratio, round(box * 0.10))
    margin = round(box * 0.06)
    area = (margin, margin, box - margin - 1, box - margin - 1)
    if kind == "check":
        draw.rectangle(area, fill=fill, outline=edge, width=stroke)
        if selected:
            draw.line([(box * 0.26, box * 0.53), (box * 0.44, box * 0.70), (box * 0.75, box * 0.30)],
                      fill=mark, width=max(ratio * 2, round(box * 0.15)), joint="curve")
    else:
        draw.ellipse(area, fill=fill, outline=edge, width=stroke)
        if selected:
            inside = round(box * 0.32)
            draw.ellipse((inside, inside, box - inside - 1, box - inside - 1), fill=mark)
    return image.resize((pixels, pixels), Image.LANCZOS)


def indicator_image_name(interpreter, kind: str, state: str, palette_name: str) -> str:
    """按需生成 PNG 并在 Tcl 里建一枚命名 photo image，返回它的名字。

    这里刻意**不**返回 tkinter.PhotoImage：Python 包装对象在解释器退出时会由主线程回收，
    而它调的是 Tcl 的 image delete——Tcl 解释器归 UI 线程所有，跨线程调用会把进程挂死
    （实测设置窗口用例就是卡在这里不退）。只留在 Tcl 里，解释器销毁时随 UI 线程一起收。
    """
    name = f"reme_indicator_{kind}_{state}_{palette_name}"
    directory = USER_DATA_DIR / "ui-icons"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{kind}-{state}-{palette_name}.png"
    draw_indicator(kind, state, THEME).save(path)
    try:
        interpreter.call("image", "create", "photo", name, "-file", str(path))
    except tk.TclError:
        # 已经建过就保持同一个 Tk 图像：删掉再建会让 ttk 元素里那份引用失效，
        # 元素随后会画出上一个主题的图（浅色底下看到黑点就是这么来的）。
        pass
    return name


def install_indicator_images(style, palette_name: str) -> None:
    """把复选/单选指示框换成上面的自制图。

    两处坑都踩过，留在这里免得再走一遍：
      1. layout 必须**从最初的树重建**。第一版是拿当前 layout 去找 "Checkbutton.indicator"
         再改名，可第一次改完树里就没有这个名字了；第二次切主题找不到节点、原样写回时，
         换过去的主题仍然画着上一个主题的图——浅色下那团黑点就是这么来的。
      2. element_create 一旦失败就保持 Tk 原样，绝不能因为图标把设置窗口弄坏。
    """
    interpreter = style.master.tk
    for kind, style_name, element in (("check", "TCheckbutton", "Checkbutton.indicator"),
                                      ("radio", "TRadiobutton", "Radiobutton.indicator")):
        base_layout = INDICATOR_BASE_LAYOUT.setdefault(style_name, style.layout(style_name))
        element_name = f"ReMe.{kind}.{palette_name}"
        images = {state: indicator_image_name(interpreter, kind, state, palette_name)
                  for state in ("normal", "selected", "disabled", "disabled-selected")}
        if element_name not in INDICATOR_ELEMENTS:
            style.element_create(element_name, "image", images["normal"],
                                 (("selected",), images["selected"]),
                                 (("disabled",), images["disabled"]),
                                 (["disabled", "selected"], images["disabled-selected"]))
            INDICATOR_ELEMENTS.add(element_name)
        style.layout(style_name, _relabel_layout(base_layout, element, element_name))


def _configure_styles(style, palette_name: str = "") -> None:
    """把当前调色板铺到所有用到的 ttk 样式上（每次切主题都要重配：setTheme 会重置样式）。"""
    bg, panel, text_color = THEME["bg"], THEME["panel"], THEME["text"]
    border, field_bg, field_fg = THEME["border"], THEME["field_bg"], THEME["field_fg"]
    # 这里**不是**「防中文字体回退」：实测这台机器上 Tk 的默认字体本来就是 Microsoft YaHei UI，
    # 只是 9pt。显式写出来的作用是让 ttk 交互控件用跟界面里那批 FONT_UI 标签同一档字号（10pt），
    # 不再出现「按钮 9pt、说明文字 10pt」这种混排。（禁用态文字之所以糊，是 Tk 给禁用标签加了
    # embossed 效果，已单独关掉，跟字体无关。）
    style.configure(".", font=FONT_UI, background=bg, foreground=text_color, fieldbackground=field_bg,
                    bordercolor=border, lightcolor=border, darkcolor=border,
                    troughcolor=bg, focuscolor=THEME["sel_bg"],
                    selectbackground=THEME["sel_bg"], selectforeground=text_color)
    style.configure("TFrame", background=bg)
    style.configure("TLabelframe", background=bg, bordercolor=border, lightcolor=border, darkcolor=border)
    style.configure("TLabelframe.Label", background=bg, foreground=text_color, font=FONT_BOLD)
    style.configure("TLabel", background=bg, foreground=text_color)
    style.configure("TButton", font=FONT_UI, background=panel, foreground=text_color, bordercolor=border,
                    lightcolor=panel, darkcolor=panel, focuscolor=THEME["sel_bg"], padding=(8, 4))
    style.map("TButton",
              background=[("pressed", THEME["sel_bg"]), ("active", THEME["sel_bg"]), ("disabled", bg)],
              foreground=[("disabled", THEME["disabled"])],
              # Tk 的 alt 主题在禁用态默认给标签设 embossed=1：文字会被再画一遍浅色阴影，
              # 笔画加粗、边缘起毛，深色底上就是用户说的「底部三个按钮糊」。关掉后禁用态
              # 只剩颜色差异，字形与启用态一致（实测 style.lookup('TButton','embossed',
              # ('disabled',)) 由 '1' 变 '0'）。
              embossed=[("disabled", 0)])
    for name_ in ("TCheckbutton", "TRadiobutton"):
        style.configure(name_, font=FONT_UI, background=bg, foreground=text_color, focuscolor=bg,
                        indicatorcolor=THEME["ok"], indicatormargin=(1, 1, 6, 1))
        style.map(name_,
                  background=[("active", bg)],
                  indicatorcolor=[("selected", THEME["ok"]), ("!selected", field_bg),
                                  ("disabled", THEME["disabled"])],
                  foreground=[("disabled", THEME["disabled"])],
                  embossed=[("disabled", 0)])
    style.configure("TEntry", font=FONT_UI, fieldbackground=field_bg, foreground=field_fg, insertcolor=text_color,
                    bordercolor=border, lightcolor=border, darkcolor=border)
    style.map("TEntry", fieldbackground=[("disabled", bg)], foreground=[("disabled", THEME["disabled"])])
    style.configure("TCombobox", font=FONT_UI, fieldbackground=field_bg, background=panel, foreground=field_fg,
                    arrowcolor=text_color, bordercolor=border, lightcolor=border, darkcolor=border)
    style.map("TCombobox", fieldbackground=[("readonly", field_bg), ("disabled", bg)],
              foreground=[("readonly", field_fg), ("disabled", THEME["disabled"])],
              arrowcolor=[("disabled", THEME["disabled"])])
    style.configure("TSeparator", background=border)
    style.configure("Treeview", font=FONT_UI, background=panel, fieldbackground=panel, foreground=text_color,
                    bordercolor=border, lightcolor=panel, darkcolor=panel)
    style.map("Treeview", background=[("selected", THEME["sel_bg"])],
              foreground=[("selected", text_color)])
    style.configure("Treeview.Heading", font=FONT_BOLD, background=bg, foreground=text_color, bordercolor=border,
                    lightcolor=bg, darkcolor=bg)
    style.map("Treeview.Heading", background=[("active", THEME["sel_bg"])])
    style.configure("Vertical.TScrollbar", background=panel, troughcolor=bg, bordercolor=border,
                    arrowcolor=text_color, lightcolor=panel, darkcolor=panel)
    style.map("Vertical.TScrollbar", background=[("active", THEME["sel_bg"])])
    # 思考强度那一排「分段按钮」：自己建的样式，必须每次都重配，否则切主题会退化成黑块
    style.configure("Segmented.Toolbutton", font=FONT_UI, anchor="center", padding=(10, 4),
                    background=panel, foreground=text_color, bordercolor=border,
                    lightcolor=panel, darkcolor=panel, focuscolor=THEME["sel_bg"])
    style.map("Segmented.Toolbutton",
              background=[("selected", THEME["sel_bg"]), ("active", THEME["sel_bg"]),
                          ("disabled", bg)],
              foreground=[("selected", text_color), ("disabled", THEME["disabled"])])
    try:
        install_indicator_images(style, palette_name or theme_name())
    except Exception as exc:  # noqa: BLE001 - 指示图失败就退回 Tk 原图
        log(f"indicator images failed: {type(exc).__name__}: {exc}")


def apply_theme(name: str | None = None) -> None:
    """把调色板铺到界面。

    浅色和深色用的是同一个 ttk 引擎（见 TTK_ENGINE），所以切换主题不会引起布局位移。
    Only the thread that owns windows may touch ttk: Tk objects are thread-affine, so a
    palette switch from elsewhere just updates THEME and lets the window apply it.
    """
    global PALETTE_BEFORE
    PALETTE_BEFORE = dict(THEME)      # 记下旧颜色，restyle_widgets 据此把前景色也换掉
    THEME.clear()
    THEME.update(PALETTES[theme_name() if name is None else name])
    if threading.current_thread() not in UI_THREADS:
        return
    try:
        style = ttk.Style()
        try:
            style.theme_use(TTK_ENGINE)
        except tk.TclError:  # 万一该 Tk 构建没有 alt，就沿用当前引擎，至少颜色是对的
            log(f"theme_use({TTK_ENGINE}) failed, keeping {style.theme_use()}")
        _configure_styles(style, theme_name() if name is None else name)
    except tk.TclError as exc:  # noqa: BLE001 - theming must never break the app
        log(f"apply_theme failed: {exc}")


def theme_color_map() -> dict:
    """旧调色板的颜色 → 新调色板里同一个键的颜色。

    这样「按语义上色」的控件（muted 灰、warn 橙、ok 绿、link 蓝）在换主题后仍然是同一个语义色，
    而不是被一律刷成正文色。
    """
    return {PALETTE_BEFORE[key]: THEME[key]
            for key in COLOR_KEYS
            if key in PALETTE_BEFORE and key in THEME and PALETTE_BEFORE[key] != THEME[key]}


PALETTE_COLORS = {color for palette in PALETTES.values() for color in palette.values()}


def restyle_widgets(widget, remap: dict | None = None) -> None:
    """给普通 tk 控件换色（ttk 的跟着样式走）。

    两处必须小心，都是踩过的坑：
      * 只改 background 不改 foreground → 深色切浅色后 tk.Label 还是近白字，浅底上「看不清」；
      * 只映射已知颜色 → 没显式设过背景的 Label（Tk 系统默认色）映射不到，深色下变成白块。
    所以：认识的调色板颜色按语义映射，不认识的一律用主题色兜底。
    """
    if remap is None:
        remap = theme_color_map()
        remap = dict(remap)
        remap.setdefault("SystemButtonFace", THEME["bg"])
        remap.setdefault("SystemWindow", THEME["bg"])
        remap.setdefault("white", THEME["panel"])
        remap.setdefault("black", THEME["text"])
    try:
        cls = widget.winfo_class()
    except tk.TclError:
        return

    def keep(value, fallback: str) -> str:
        text = str(value)
        if text in remap:
            return remap[text]
        if text in PALETTE_COLORS:
            return text
        return fallback

    try:
        if cls in ("Frame", "Toplevel", "Tk"):
            widget.configure(background=keep(widget.cget("background"), THEME["bg"]))
        elif cls == "Canvas":
            widget.configure(background=THEME["bg"], highlightthickness=0)
        elif cls == "Label":
            widget.configure(background=keep(widget.cget("background"), THEME["bg"]),
                             foreground=keep(widget.cget("foreground"), THEME["text"]))
        elif cls == "Text":
            widget.configure(background=THEME["panel"], foreground=THEME["text"],
                             insertbackground=THEME["text"])
        elif cls == "Listbox":
            widget.configure(background=THEME["panel"], foreground=THEME["text"],
                             selectbackground=THEME["sel_bg"], selectforeground=THEME["text"])
    except tk.TclError:
        pass
    for child in widget.winfo_children():
        restyle_widgets(child, remap)


# 主题切换后需要「手工重新上色」的地方（tk.Text 的 tag 颜色不会跟着 ttk 样式走）
THEME_HOOKS: list = []
PENDING_THEME = {"dirty": False}
PENDING_LANG = {"dirty": False}
UI_THREADS: list = []


def ui_lang() -> str:
    return "en" if str(CFG.get("ui_lang") or "zh").lower().startswith("en") else "zh"


def t(text) -> str:
    """把界面文案换成当前语言（轻形态 i18n + R 垫层；未收录的也原样返回）。

    词表在 locales/{zh,en}.json；i18n_bridge 做中文原文→键反查：已键化的调用点
    传键直接命中，历史中文调用点（迁移期双轨）由反查兜底。
    """
    try:
        i18n_bridge.sync_lang(ui_lang())
        return i18n_bridge.tt(text)
    except Exception:  # noqa: BLE001 - translation must never break the UI
        return str(text)


def app_title() -> str:
    """标题栏 / 托盘提示里的产品名。

    APP_NAME 是个常量，不跟着语言走；弹窗标题早就被 messagebox 包装层翻掉了，
    只剩窗口标题和托盘提示需要在这里补上。注意别去动 APP_ID：托盘窗口类名和开机
    自启的注册表项都靠它，必须与语言无关。
    """
    return f"{t(APP_NAME)} {VERSION}"


def expose_open_prefix(exposed: int, total: int) -> str:
    """「已开放 27/32：」——两种暴露状态共用的平行前缀。

    整句作为一个词条翻译、计数走占位符：半角冒号在中文里难看，而全角冒号一旦留在
    f-string 里就会在英文模式下残留（英文模式的全树扫描正是这么抓到它的）。
    """
    return t("已开放 {exposed}/{total}：").format(exposed=exposed, total=total)


def translate_tree(widget) -> None:
    """Translate the static texts of an already-built widget tree.

    Widgets are created with their Chinese text; this pass swaps in English where a
    translation exists, which keeps the call sites free of translation noise.
    """
    if ui_lang() == "zh":
        return
    if isinstance(widget, tunnel_ui.TunnelTabFrame):
        return
    try:
        cls = widget.winfo_class()
    except tk.TclError:
        return
    try:
        if cls in ("Label", "Button", "Checkbutton", "Radiobutton", "LabelFrame", "TLabel",
                   "TButton", "TCheckbutton", "TRadiobutton", "TLabelframe"):
            current = str(widget.cget("text"))
            if current:
                widget.configure(text=t(current))
        elif cls == "Treeview":
            for column in widget.cget("columns"):
                widget.heading(column, text=t(str(widget.heading(column, "text"))))
        elif cls in ("TCombobox", "Combobox"):
            values = list(widget.cget("values") or [])
            if values:
                widget.configure(values=[t(value) for value in values])
        elif cls == "TNotebook":
            for index in range(widget.index("end")):
                widget.tab(index, text=t(str(widget.tab(index, "text"))))
    except tk.TclError:
        pass
    try:
        for child in widget.winfo_children():
            translate_tree(child)
    except tk.TclError:
        pass


class _TranslatedMessageBox:
    """messagebox shim: translates the title and body of every dialog automatically."""

    def __getattr__(self, name):
        target = getattr(_raw_messagebox, name)

        def call(title="", message="", *args, **kwargs):
            return target(t(title), t(message), *args, **kwargs)

        return call


messagebox = _TranslatedMessageBox()


def set_language(lang: str, reopen: bool = True) -> None:
    """Switch UI language, persist it, and rebuild the console so the change is visible."""
    CFG["ui_lang"] = "en" if str(lang).lower().startswith("en") else "zh"
    TUNNEL_MANAGER.set_language(ui_lang())
    save_config()
    if TRAY_ICON:
        TRAY_ICON.title = t(APP_NAME)   # 托盘悬浮提示也跟着换
        refresh_tray_menu(force=True)   # 菜单项文案是「重建菜单时」求值的，必须重画
    if not reopen:
        return
    if in_ui_thread():
        reload_console()
    else:
        PENDING_LANG["dirty"] = True


def reload_console() -> None:
    """重建设置内容（切换语言后用它整体换文案）。解释器与 UI 线程都保持不变。"""
    def work() -> None:
        win = UI_HOST.get("win")
        if win is not None:
            try:
                win.destroy()
            except tk.TclError:
                pass
            if UI_HOST.get("win") is win:
                UI_HOST["win"] = None
        PENDING_LANG["dirty"] = False
        PENDING_THEME["dirty"] = False
        open_console()
        refresh_aux_windows()

    if in_ui_thread():
        work()
    else:
        ui_post(work)


def toggle_language(_icon=None, _item=None) -> None:
    set_language("zh" if ui_lang() == "en" else "en")


def toggle_theme(_icon=None, _item=None) -> None:
    """Flip light/dark and persist it.

    A tray menu callback runs on pystray's thread, where touching another thread's Tk
    widgets raises; in that case the window applies the change on its next pump tick.
    """
    CFG["theme"] = "light" if theme_name() == "dark" else "dark"
    save_config()
    if in_ui_thread():
        apply_theme()
        for window in (UI_HOST.get("win"), UI_HOST.get("root")):
            try:
                if window is not None and window.winfo_exists():
                    restyle_widgets(window)
            except tk.TclError:
                pass
    else:
        PENDING_THEME["dirty"] = True
    if TRAY_ICON:
        refresh_tray_menu()
    notify("已切换到" + ("深色" if theme_name() == "dark" else "浅色") + "主题")


class LinkLabel(tk.Label):
    """Clickable text link (used for per-section and per-field “恢复默认”)."""

    def __init__(self, parent, text: str, command, font=FONT_HINT) -> None:
        super().__init__(parent, text=text, foreground=THEME["link"], cursor="hand2", font=font)
        self.command = command
        self.font_base = font
        self._enabled = True
        self.bind("<Button-1>", self._click)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)

    def _click(self, _event=None) -> None:
        if self._enabled and self.command:
            self.command()

    def _enter(self, _event=None) -> None:
        if self._enabled:
            self.configure(font=(self.font_base[0], self.font_base[1], "underline"))

    def _leave(self, _event=None) -> None:
        self.configure(font=self.font_base)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.configure(foreground=THEME["link"] if enabled else THEME["disabled"],
                       cursor="hand2" if enabled else "arrow")

    @property
    def enabled(self) -> bool:
        return self._enabled


class Tooltip:
    """Hover help for a widget: a borderless toplevel shown next to it."""

    REGISTRY: dict = {}   # widget -> Tooltip, so text can be updated later

    def __init__(self, widget, text: str) -> None:
        self.widget = widget
        self.text = text
        self.tip = None
        Tooltip.REGISTRY[str(widget)] = self
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def set_text(self, text: str) -> None:
        self.text = text
        # 悬停期间文本被刷新（如「测试连接」完成回写计数）：重建浮窗，否则显示滞留旧内容。
        # text 为空且浮窗开着 → 直接熄灭（无差异时不该有任何浮窗）。
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:  # noqa: BLE001
                pass
            self.tip = None
            if text:
                self.show()

    @classmethod
    def update_text(cls, widget, text: str) -> None:
        """Attach or replace hover help for a widget."""
        existing = cls.REGISTRY.get(str(widget))
        if existing is None:
            cls(widget, text)
        else:
            existing.set_text(text)

    def show(self, _event=None) -> None:
        if self.tip is not None or not self.text:
            return
        try:
            x = self.widget.winfo_rootx() + 14
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
            self.tip = tk.Toplevel(self.widget)
            self.tip.wm_overrideredirect(True)
            self.tip.wm_geometry(f"+{x}+{y}")
            tk.Label(self.tip, text=t(self.text), justify="left", background=THEME["tip_bg"],
                     foreground=THEME["tip_fg"], relief="solid",
                     borderwidth=1, wraplength=430, font=("Microsoft YaHei UI", 9)).pack(ipadx=6, ipady=4)
        except Exception:  # noqa: BLE001 - tooltips must never break the window
            self.tip = None

    def hide(self, event=None) -> None:
        # 组合悬停（attach_to + 多个部件共享同一浮窗）：指针从子部件移到父容器时，Tk 会给
        # **子部件**发一个 <Leave>（detail=NotifyInferior），此时指针并没有离开整块区域，
        # 熄灭浮窗就会在标题/数字之间移动时产生闪烁。于是先查指针真实位置：仍落在宿主
        # 部件（或其子部件）内就吞掉这次 Leave。普通单部件悬浮不受影响（enter 恒在）。
        if event is not None and getattr(self, "attach_to", None) is not None:
            try:
                host = self.attach_to
                w = host.winfo_containing(event.x_root, event.y_root)
                inside = False
                while w is not None:
                    if str(w) == str(host):
                        inside = True
                        break
                    w = w.master
                if inside:
                    return
            except Exception:  # noqa: BLE001 - 判定失败按普通悬浮处理
                pass
        if self.tip is not None:
            try:
                self.tip.destroy()
            except Exception:  # noqa: BLE001
                pass
            self.tip = None

    def attach(self, widget) -> None:
        """把同一浮窗挂到更多部件上（组合块悬浮：整块区域任一处都保持显示）。"""
        self.attach_to = self.widget
        widget.bind("<Enter>", self.show, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")


def show_settings(autoclose_ms: int | None = None, harness=None) -> None:
    """打开设置。

    可以从任意线程调用（托盘回调、测试、命令行都走这里）：真正的构建被投递到 UI 线程，
    因为 Tk 对象只能由创建它的线程操作。

    ``harness`` is a test seam: it receives a small dict of inspectors/actions so an
    automated check can drive the real window instead of re-implementing its logic.
    """
    ui_post(lambda: open_console(autoclose_ms, harness))


def open_console(autoclose_ms: int | None = None, harness=None) -> None:
    """在 UI 线程里打开设置：已经开着就前置，否则构建一个（不新建解释器）。"""
    host = UI_HOST.get("root")
    if host is None:
        detail = UI_HOST.get("error") or "Tk 解释器未能创建"
        log(f"console: cannot open ({detail})")
        try:
            messagebox.showerror(APP_NAME, f"设置页无法打开：{detail}\n\n详见日志：{LOG_PATH}")
        except Exception:  # noqa: BLE001 - 连对话框都弹不出来时只能记日志
            pass
        return
    apply_pending_theme()
    existing = UI_HOST.get("win")
    if existing is not None:
        try:
            if existing.winfo_exists():
                existing.deiconify()
                existing.lift()
                existing.focus_force()
                return
        except tk.TclError:
            pass
        UI_HOST["win"] = None
    build_console(host, autoclose_ms, harness)


def build_console(host, autoclose_ms: int | None = None, harness=None) -> None:
    """构建设置窗口（必须在 UI 线程里调用）。

    窗口是常驻解释器的一个 Toplevel：关闭只销毁它，切语言只重建它，解释器始终活着。
    这正是「切换几次后设置打不开」的根因修复——旧实现每次开窗都新建一个 Tk 解释器，
    跨线程的隐式默认根窗口会让新解释器抛 “main thread is not in main loop”。
    """
    PENDING_THEME["dirty"] = False   # 新窗口直接读当前配置，用不到挂起的切换
    PENDING_LANG["dirty"] = False

    def ui():
        global SETTINGS_ROOT
        root = toplevel(host)
        UI_HOST["win"] = root
        SETTINGS_ROOT = root
        apply_theme()
        root.title(app_title() + t(" · 设置"))
        root.geometry("1040x820")
        root.minsize(880, 560)

        # ---------- 滚动容器 ----------
        body = ttk.Frame(root)
        body.pack(fill="both", expand=True)
        canvas = tk.Canvas(body, highlightthickness=0, borderwidth=0, background=THEME["bg"])
        vbar = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        vbar.pack(side="right", fill="y")
        inner = ttk.Frame(canvas)
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")

        scroll_pending = [False]
        width_state = {"pending": False, "value": 0}

        def apply_scrollregion() -> None:
            scroll_pending[0] = False
            canvas.configure(scrollregion=canvas.bbox("all"))

        def schedule_scrollregion(_event=None) -> None:
            if not scroll_pending[0]:
                scroll_pending[0] = True
                root.after(40, apply_scrollregion)

        def apply_width() -> None:
            width_state["pending"] = False
            viewport = width_state["value"]
            target = max(560, min(viewport - 28, 920))  # readable column, centred on wide screens
            canvas.coords(inner_id, max(14, (viewport - target) // 2), 6)
            canvas.itemconfigure(inner_id, width=target)

        def sync_inner_width(event) -> None:
            width_state["value"] = event.width
            if not width_state["pending"]:
                width_state["pending"] = True
                root.after(40, apply_width)

        def on_wheel(event) -> None:
            # Only scroll the page when the pointer is not over a widget that scrolls itself
            # (combobox dropdowns live in their own toplevel, so they never reach here).
            widget = getattr(event, "widget", None)
            if widget is not None:
                try:
                    if widget.winfo_class() in ("Listbox", "Treeview", "Text", "Spinbox", "TCombobox", "TSpinbox"):
                        return
                except Exception:  # noqa: BLE001 - widget may be gone
                    return
            box = canvas.bbox("all")
            if box and (box[3] - box[1]) > canvas.winfo_height():
                canvas.yview_scroll((-1 if event.delta > 0 else 1) * 3, "units")

        def on_destroy(event) -> None:
            global SETTINGS_ROOT
            if event.widget is not root:
                return
            try:
                root.unbind_all("<MouseWheel>")
            except tk.TclError:
                pass
            SETTINGS_ROOT = None
            if UI_HOST.get("win") is root:
                UI_HOST["win"] = None   # 解释器保留，下次开窗复用

        inner.bind("<Configure>", schedule_scrollregion)
        canvas.bind("<Configure>", sync_inner_width)
        # Bind on the toplevel (its bindtag is shared by every child) instead of bind_all:
        # events inside a combobox popdown stay inside that popdown and never scroll the page.
        root.bind("<MouseWheel>", on_wheel)
        root.bind("<Destroy>", on_destroy)

        task_results: queue.Queue = queue.Queue()

        # 必须先占位再定义 pump()：pump 在窗口还没建完时就被调用了（下面 pump() 一行），
        # 而它引用的 theme_button 要到本函数靠后处才创建。Python 把 theme_button 当作
        # **闭包变量**，未赋值时读取直接 NameError（不是 None）——实测：托盘线程在构建
        # 期间切主题会让 PENDING_THEME 变脏，下一次 pump 走到 configure 就抛
        # "cannot access free variable 'theme_button'"，异常从 ui() 冒到 UI 线程的
        # mainloop 之外把线程打死：之后窗口引用永远清不掉、设置再也打不开。
        # 占位成 None 后，脏标记那一支会安全跳过；按钮随后按**当时的**主题创建，文案不会错。
        theme_button = None

        def submit(work, done) -> None:
            def worker():
                try:
                    result = work()
                except Exception as exc:  # noqa: BLE001 - surfaced in the UI
                    result = (False, f"{type(exc).__name__}: {exc}")
                task_results.put((done, result))

            threading.Thread(target=worker, daemon=True).start()

        def pump() -> None:
            if not root.winfo_exists():
                return      # 窗口已销毁：停止这个窗口的轮询
            try:
                while True:
                    done, result = task_results.get_nowait()
                    done(*result)
            except queue.Empty:
                pass
            if PENDING_THEME["dirty"]:
                # 托盘线程切换了主题：在这里（Tk 线程）落地
                PENDING_THEME["dirty"] = False
                apply_theme()
                restyle_all()   # 含指引/说明等辅助窗口与它们的 tag 颜色
                if theme_button is not None:
                    theme_button.configure(text=t("深色") if theme_name() == "light" else t("浅色"))
            if PENDING_LANG["dirty"]:
                # 托盘线程切换了语言：重建窗口以整体换语言
                PENDING_LANG["dirty"] = False
                root.after(10, reload_console)
                return
            root.after(200, pump)

        pump()

        # ---------- 版式助手 ----------

        def section(index: int, title: str, subtitle: str, reset_name: str | None = None,
                    reset_command=None) -> ttk.Frame:
            """Numbered section: bold title, one-line description, hairline separator."""
            frame = ttk.Frame(inner)
            frame.pack(fill="x", padx=12, pady=(16, 0))
            head = ttk.Frame(frame)
            head.pack(fill="x")
            tk.Label(head, text=f"{index}. " + t(title), font=FONT_SECTION, foreground=THEME["text"]).pack(side="left")
            if reset_name:
                link = LinkLabel(head, t("回到基线"), reset_command)
                link.pack(side="right")
                Tooltip(link, "把本区可调项恢复为基线值（见顶部状态条的“基线”）。\n"
                              "固定预设下，基线就是该预设的标准值。")
                reset_widgets[reset_name] = link
            ttk.Label(frame, text=subtitle, font=FONT_HINT, foreground=THEME["muted"], justify="left",
                      wraplength=820).pack(anchor="w", pady=(2, 6))
            ttk.Separator(frame, orient="horizontal").pack(fill="x", pady=(0, 4))
            holder = ttk.Frame(frame)
            holder.pack(fill="x")
            holder.columnconfigure(0, minsize=150)
            holder.columnconfigure(1, weight=1)
            return holder

        def field_label(holder, row: int, text: str, key: str | None = None,
                        reset_name: str | None = None, reset_command=None) -> None:
            box = ttk.Frame(holder)
            box.grid(row=row, column=0, sticky="nw", pady=(8, 0))
            tk.Label(box, text=t(text), font=FONT_UI, foreground=THEME["text"]).pack(side="left")
            if key:
                marker = ttk.Label(box, text=" ?", foreground=THEME["link"], cursor="hand2")
                marker.pack(side="left")
                Tooltip(marker, GLOSSARY[key])
            if reset_name:
                link = LinkLabel(box, " ↺", reset_command)
                link.pack(side="left")
                Tooltip(link, "恢复到基线值（该预设的标准值）")
                reset_widgets[reset_name] = link

        def hint(holder, row: int, text: str) -> None:
            ttk.Label(holder, text=text, font=FONT_HINT, foreground=THEME["muted"], justify="left",
                      wraplength=560).grid(row=row, column=1, sticky="w", pady=(2, 0))

        def inline_hint(holder, row: int, text: str):
            label = ttk.Label(holder, text=text, font=FONT_HINT, foreground=THEME["muted"])
            label.grid(row=row, column=2, sticky="w", padx=(8, 0))
            return label

        # ---------- 草稿状态（保存前只改这里） ----------
        draft = settings_new_draft(CFG, str(reme_root()))
        env_merge = merge_env_defaults(draft, read_env_values())
        saved_snapshot = [deep_copy(CFG), str(reme_root()), CFG["mode"]]
        _strip_secret_fields(saved_snapshot[0])

        env_values = read_env_values()
        llm_key_present = bool(str(env_values.get("LLM_API_KEY") or "").strip())
        emb_key_present = bool(str(env_values.get("EMBEDDING_API_KEY") or "").strip())
        key_present = {"llm": llm_key_present, "embedding": emb_key_present}

        root_var = tk.StringVar(value=draft["reme_root"])
        mode_var = tk.StringVar(value=draft["mode"])
        llm_base_var = tk.StringVar(value=draft["llm"]["base_url"])
        llm_model_var = tk.StringVar(value=draft["llm"]["model"])
        # 密钥按密码框的常规做法：已配置就显示成一串定长的 ****（长度不泄漏），
        # 点「显示」才明文——但占位符状态下没有内容可显示，那个按钮会被禁用。
        llm_key_var = tk.StringVar(value=KEY_MASK_PLACEHOLDER if llm_key_present else "")
        llm_tokens_var = tk.StringVar(value=str(draft["llm"]["max_tokens"]))
        llm_thinking_var = tk.BooleanVar(value=draft["llm"]["thinking_enable"])
        llm_effort_var = tk.StringVar(value=draft["llm"]["reasoning_effort"] or "不设置")
        emb_base_var = tk.StringVar(value=draft["embedding"]["base_url"])
        emb_model_var = tk.StringVar(value=draft["embedding"]["model"])
        emb_key_var = tk.StringVar(value=KEY_MASK_PLACEHOLDER if emb_key_present else "")
        emb_dims_var = tk.StringVar(value=str(draft["embedding"]["dimensions"]))
        scan_days_var = tk.StringVar(value=str(draft["pipeline"]["scan_days"]))
        max_units_var = tk.StringVar(value=str(draft["pipeline"]["max_units"]))
        cron_choice_var = tk.StringVar(value=draft["pipeline"]["dream_cron"])
        cron_custom_var = tk.StringVar(value=draft["pipeline"]["dream_cron"])
        reindex_scope_var = tk.StringVar(value="all")
        # 二选一：官方默认（不写白名单＝全开）或自定义（只开放勾选的）
        expose_mode_var = tk.StringVar(value="custom" if draft["expose"]["custom"] else "official")
        auto_enable_var = tk.BooleanVar(value=False)
        feature_vars = {key: tk.BooleanVar(value=True) for key in FEATURES}
        expose_vars = {job: tk.BooleanVar(value=True) for job in servable_job_names()}

        llm_status = None
        emb_status = None
        pipe_status = None
        preview_label = None
        footer_label = None
        save_button = None
        discard_button = None
        reset_all_button = None
        switch_note = None
        feature_note = None
        expose_hint = None
        custom_box = None
        expose_gray_hint = None
        chips: dict = {}
        llm_widgets: list = []
        effort_widgets: list = []          # 动态重画的档位按钮（llm_widgets 只建一次，不能用）
        emb_widgets: list = []
        dream_widgets: list = []
        feature_widgets: dict = {}
        job_widgets: dict = {}
        reset_widgets: dict = {}
        model_caps: dict = {}              # {model_id: capabilities}，由「刷新模型」填充
        effort_dropped = {"label": ""}     # 因当前后台/模型不接受而被清空的档位
        saving = {"active": False}

        def reset_field(section_name: str, key: str) -> None:
            if saving["active"]:
                return
            collect_widgets()
            settings_reset_field(draft, section_name, key, saved_snapshot[0])
            collapsed = settings_collapse_mode(draft)
            toast(f"{key} 已回到基线" + (f"；模式自动切换为{MODE_NAMES[collapsed]}" if collapsed else ""))
            apply_widgets()
            refresh_state()
        # ================= 0. 状态条 =================
        strip = ttk.Frame(inner)
        strip.pack(fill="x", padx=14, pady=(14, 0))
        pending_tip: Tooltip | None = None   # 「未保存改动」整格的组合悬浮明细
        for index, name in enumerate(("模式", "基线", "服务", "LLM", "Embedding", "未保存改动")):
            cell = ttk.Frame(strip)
            cell.grid(row=0, column=index, sticky="w", padx=(0, 30))
            ttk.Label(cell, text=name, font=FONT_HINT, foreground=THEME["muted"]).pack(anchor="w")
            value = tk.Label(cell, text="—", font=FONT_NUM, foreground=THEME["text"], background=THEME["bg"])
            value.pack(anchor="w")
            chips[name] = value
            if name == "未保存改动":
                # 明细挂在**整格**上（容器+两个 Label 共享同一浮窗）：只绑 Label 的话，
                # 指针在标题与数字之间的空隙就会离开部件、浮窗熄灭，看起来像闪烁。
                pending_tip = Tooltip(cell, "")
                cell.configure(cursor="hand2")
                value.configure(cursor="hand2")
                for w in cell.winfo_children():
                    pending_tip.attach(w)
                # 容器本身也要听事件（Label 之间的空隙属于它）
                cell.bind("<Enter>", pending_tip.show, add="+")
                cell.bind("<Leave>", pending_tip.hide, add="+")
                cell.bind("<ButtonPress>", pending_tip.hide, add="+")
        theme_button = ttk.Button(strip, text="深色" if theme_name() == "light" else "浅色",
                                  command=lambda: switch_theme_here())
        theme_button.grid(row=0, column=len(chips), sticky="e", padx=(0, 4))
        Tooltip(theme_button, "切换浅色 / 深色主题（会记住选择）")
        lang_button = ttk.Button(strip, text="English" if ui_lang() == "zh" else "中文",
                                 command=lambda: set_language("en" if ui_lang() == "zh" else "zh"))
        lang_button.grid(row=0, column=len(chips) + 1, sticky="e")
        Tooltip(lang_button, "切换界面语言 / Switch interface language（会记住选择）")
        ttk.Separator(inner, orient="horizontal").pack(fill="x", padx=12, pady=(10, 0))

        # ================= 1. 运行与模式 =================
        gen = section(1, "运行与模式",
                      "模式决定能力范围（哪些功能与后台 Job 开着）。只改能力项会转为自定义模式；"
                      "地址、模型、Key 与各项参数属于公共设置，改它们不会离开预设。")
        field_label(gen, 0, "ReMe 目录")
        root_entry = ttk.Entry(gen, textvariable=root_var, width=48)
        root_entry.grid(row=0, column=1, sticky="w", pady=(8, 0))
        root_buttons = ttk.Frame(gen)
        root_buttons.grid(row=0, column=2, sticky="w", padx=(8, 0), pady=(8, 0))
        ttk.Button(root_buttons, text="选择…", command=lambda: browse_root()).pack(side="left")
        ttk.Button(root_buttons, text="扫描…", command=lambda: scan_root()).pack(side="left", padx=(6, 0))
        install_note = ttk.Label(gen, text="", font=FONT_HINT, foreground=THEME["warn"],
                                 justify="left", wraplength=620)
        install_note.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        install_buttons = ttk.Frame(gen)
        install_buttons.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        copy_prompt_button = ttk.Button(install_buttons, text="复制安装提示词",
                                        command=lambda: copy_install_prompt())
        copy_prompt_button.pack(side="left")
        open_docs_button = ttk.Button(install_buttons, text="打开官方文档",
                                      command=lambda: open_path("https://github.com/agentscope-ai/ReMe"))
        open_docs_button.pack(side="left", padx=(6, 0))
        read_doc_button = ttk.Button(install_buttons, text="阅读接入文档",
                                     command=lambda: show_integration_doc())
        read_doc_button.pack(side="left", padx=(6, 0))
        copy_doc_button = ttk.Button(install_buttons, text="复制接入文档",
                                     command=lambda: copy_integration_doc())
        copy_doc_button.pack(side="left", padx=(6, 0))
        Tooltip(copy_prompt_button, "复制一段可直接发给 DSH / Codex 的安装指令，让它替你把 ReMe 装好并启动。")
        Tooltip(open_docs_button, "在浏览器打开 ReMe 官方仓库。")
        Tooltip(read_doc_button, "先看这篇：怎么把 Codex、Claude Code、DSH 接到 ReMe 上。想交给 AI 去做，再用右边的「复制接入文档」。")
        Tooltip(copy_doc_button, "复制整篇接入文档（含两份捕获脚本），粘贴给 AI，它会先探测本机装了哪些客户端，再照着接上 ReMe。")

        mode_box = ttk.Frame(gen)
        mode_box.grid(row=3, column=0, columnspan=3, sticky="w", pady=(12, 0))
        for key in MODE_ORDER:
            line = ttk.Frame(mode_box)
            line.pack(anchor="w", pady=(0, 6))
            ttk.Radiobutton(line, text=t(MODE_NAMES[key]), variable=mode_var, value=key,
                            command=lambda k=key: on_mode_click(k)).pack(side="left")
            ttk.Label(line, text=t(MODE_SUBTITLE[key]), font=FONT_HINT, foreground=THEME["muted"]).pack(side="left", padx=(8, 0))
        note_row = ttk.Frame(gen)
        note_row.grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        switch_note = ttk.Label(note_row, text="", font=FONT_HINT, foreground=THEME["warn"],
                                justify="left", wraplength=540)
        switch_note.pack(side="left")
        LinkLabel(note_row, "  " + t("撤销修改"), lambda: undo_switch()).pack(side="left")

        # ================= 2. LLM =================
        llm_holder = section(2, "LLM 与模型", "写记忆用的模型。地址与 Key 保存在 .env，保存时写入。",
                             "llm", lambda: reset_section("llm"))
        field_label(llm_holder, 0, "Base URL", "LLM")
        llm_base_entry = ttk.Entry(llm_holder, textvariable=llm_base_var, width=46)
        llm_base_entry.grid(row=0, column=1, sticky="w", pady=(8, 0))
        field_label(llm_holder, 1, "模型")
        llm_model_box = ttk.Combobox(llm_holder, textvariable=llm_model_var, width=42)
        llm_model_box.grid(row=1, column=1, sticky="w", pady=(8, 0))
        ttk.Button(llm_holder, text="刷新模型", command=lambda: refresh_models()).grid(
            row=1, column=2, padx=(8, 0), pady=(8, 0))
        # 换了模型就可能换一套合法档位：选中或手输都要重画那一行
        llm_model_box.bind("<<ComboboxSelected>>",
                           lambda _e: on_edit("llm", "model", llm_model_var.get().strip()), add="+")
        def sync_key_toggle(entry, var, toggle, show_var) -> None:
            """占位符还在＝没有内容可显示：禁用「显示」并保持掩码。"""
            untouched = key_field_untouched(var.get())
            if untouched:
                show_var.set(False)
            entry.configure(show="" if show_var.get() else "*")
            toggle.configure(state="disabled" if untouched else "normal")

        def install_key_field(entry, var, toggle, show_var) -> None:
            """定长占位符的交互。

            一敲键、按删除或粘贴就把占位符整体丢掉——否则 BackSpace/Delete 只会删掉
            一个星号，剩下 39 个星号就不再等于占位符，紧接着粘贴会拼成
            「39 个星号 + 真 Key」这种四不像，测试 401 且保存时会把脏值写进 .env。
            """
            def is_placeholder() -> bool:
                return var.get().strip() == KEY_MASK_PLACEHOLDER

            def drop_placeholder(_event=None) -> None:
                if is_placeholder():
                    var.set("")

            def on_key(event) -> str | None:
                if is_placeholder():
                    if event.keysym in ("BackSpace", "Delete"):
                        var.set("")
                        return "break"
                    if event.char and event.char.isprintable():
                        var.set("")
                return None

            def on_cut(_event=None) -> str | None:
                if is_placeholder():
                    var.set("")
                    return "break"
                return None

            def on_focus_in(_event=None) -> None:
                def select_placeholder() -> None:
                    if is_placeholder():
                        try:
                            entry.selection_range(0, "end")
                            entry.icursor("end")
                        except Exception:  # noqa: BLE001
                            pass
                entry.after_idle(select_placeholder)

            entry.bind("<KeyPress>", on_key)
            entry.bind("<<Paste>>", drop_placeholder)
            entry.bind("<<Cut>>", on_cut)
            entry.bind("<FocusIn>", on_focus_in, add="+")
            var.trace_add("write", lambda *_a: sync_key_toggle(entry, var, toggle, show_var))
            sync_key_toggle(entry, var, toggle, show_var)

        field_label(llm_holder, 2, "API Key")
        llm_key_row = ttk.Frame(llm_holder)
        llm_key_row.grid(row=2, column=1, sticky="w", pady=(8, 0))
        llm_key_entry = ttk.Entry(llm_key_row, textvariable=llm_key_var, width=42, show="*")
        llm_key_entry.pack(side="left")
        llm_key_show = tk.BooleanVar(value=False)
        llm_key_toggle = ttk.Checkbutton(
            llm_key_row, text="显示", variable=llm_key_show,
            command=lambda: llm_key_entry.configure(show="" if llm_key_show.get() else "*"))
        llm_key_toggle.pack(side="left", padx=(8, 0))
        install_key_field(llm_key_entry, llm_key_var, llm_key_toggle, llm_key_show)
        llm_key_hint = inline_hint(llm_holder, 2, "（已配置；不动这里＝不改，输入新 Key 才覆盖）" if llm_key_present
                                   else "（未配置；填写后保存）")
        field_label(llm_holder, 3, "max_tokens", "token", "llm_tokens", lambda: reset_field("llm", "max_tokens"))
        llm_tokens_entry = ttk.Entry(llm_holder, textvariable=llm_tokens_var, width=10)
        llm_tokens_entry.grid(row=3, column=1, sticky="w", pady=(8, 0))
        hint(llm_holder, 4, "建议 ≥8192；过小会导致记忆提炼写出空内容。")
        llm_thinking_check = ttk.Checkbutton(llm_holder, text="允许内部思考（建议保持关闭）",
                                            variable=llm_thinking_var,
                                            command=lambda: on_edit("llm", "thinking_enable", llm_thinking_var.get()))
        llm_thinking_check.grid(row=5, column=1, sticky="w", pady=(8, 0))
        Tooltip(llm_thinking_check, "对应配置 thinking_enable：开启后模型先推理再输出，"
                                    "容易把 token 预算花在推理上，导致记忆提炼返回空内容。")
        field_label(llm_holder, 6, "思考强度", "effort")
        effort_row = ttk.Frame(llm_holder)
        effort_row.grid(row=6, column=1, columnspan=2, sticky="w", pady=(8, 0))
        # 档位由 sync_effort_row() 动态画：可选项**只由本机 ReMe 那一层决定**（硬约束，
        # 见 backend_effort_values）；端点声明的模型能力只作为提示显示。写死的列表正是
        # 上一轮让 max 混进配置、导致 as_llm 起不来、服务整体失败的原因。
        effort_note = ttk.Label(llm_holder, text="", font=FONT_HINT, foreground=THEME["muted"],
                                wraplength=620, justify="left")
        effort_note.grid(row=7, column=0, columnspan=3, sticky="w", pady=(4, 0))
        llm_status = ttk.Label(llm_holder, text="", font=FONT_HINT, wraplength=560, justify="left")
        llm_status.grid(row=8, column=0, columnspan=3, sticky="w", pady=(10, 0))
        actions = ttk.Frame(llm_holder)
        actions.grid(row=9, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(actions, text="测试连接", command=lambda: run_test()).pack(side="left")
        ttk.Label(actions, text="测试只读；保存时会自动把地址 / 模型 / Key 写入 .env"
                                "（手工编辑：托盘右键「打开 .env（凭据）」）",
                  font=FONT_HINT, foreground=THEME["muted"]).pack(side="left", padx=(10, 0))
        llm_widgets.extend([llm_base_entry, llm_model_box, llm_key_entry, llm_tokens_entry,
                            llm_thinking_check])

        # ================= 3. Embedding =================
        emb_holder = section(3, "Embedding（语义检索）", "按语义检索，与 LLM 分开配置；同一份记忆可用不同服务。",
                             "embedding", lambda: reset_section("embedding"))
        emb_head = ttk.Frame(emb_holder)
        emb_head.grid(row=0, column=0, columnspan=3, sticky="w", pady=(4, 0))
        emb_enable_check = ttk.Checkbutton(
            emb_head, text="启用语义检索", variable=feature_vars["embedding"],
            command=lambda: on_edit("feature", "embedding", feature_vars["embedding"].get()),
        )
        emb_enable_check.pack(side="left")
        emb_marker = ttk.Label(emb_head, text=" ?", foreground=THEME["link"], cursor="hand2")
        emb_marker.pack(side="left")
        Tooltip(emb_marker, GLOSSARY["Embedding"])
        field_label(emb_holder, 1, "地址")
        emb_base_entry = ttk.Entry(emb_holder, textvariable=emb_base_var, width=46)
        emb_base_entry.grid(row=1, column=1, sticky="w", pady=(8, 0))
        field_label(emb_holder, 2, "模型")
        emb_model_entry = ttk.Entry(emb_holder, textvariable=emb_model_var, width=26)
        emb_model_entry.grid(row=2, column=1, sticky="w", pady=(8, 0))
        field_label(emb_holder, 3, "API Key")
        emb_key_row = ttk.Frame(emb_holder)
        emb_key_row.grid(row=3, column=1, sticky="w", pady=(8, 0))
        emb_key_entry = ttk.Entry(emb_key_row, textvariable=emb_key_var, width=42, show="*")
        emb_key_entry.pack(side="left")
        emb_key_show = tk.BooleanVar(value=False)
        emb_key_toggle = ttk.Checkbutton(
            emb_key_row, text="显示", variable=emb_key_show,
            command=lambda: emb_key_entry.configure(show="" if emb_key_show.get() else "*"))
        emb_key_toggle.pack(side="left", padx=(8, 0))
        install_key_field(emb_key_entry, emb_key_var, emb_key_toggle, emb_key_show)
        emb_key_hint = inline_hint(emb_holder, 3, "（已配置；不动这里＝不改，输入新 Key 才覆盖）" if emb_key_present
                                   else "（未配置；填写后保存）")
        field_label(emb_holder, 4, "维度", None, "embedding_dims", lambda: reset_field("embedding", "dimensions"))
        emb_dims_entry = ttk.Entry(emb_holder, textvariable=emb_dims_var, width=10)
        emb_dims_entry.grid(row=4, column=1, sticky="w", pady=(8, 0))
        hint(emb_holder, 5, "需与模型输出一致，否则检索不可用。")
        emb_status = ttk.Label(emb_holder, text="", font=FONT_HINT, wraplength=560, justify="left")
        emb_status.grid(row=6, column=0, columnspan=3, sticky="w", pady=(10, 0))
        emb_actions = ttk.Frame(emb_holder)
        emb_actions.grid(row=7, column=0, columnspan=3, sticky="w", pady=(8, 0))
        ttk.Button(emb_actions, text="测试 Embedding", command=lambda: run_emb_test()).pack(side="left")
        ttk.Label(emb_actions, text="未通过测试也可保存，但不会生效", font=FONT_HINT,
                  foreground=THEME["muted"]).pack(side="left", padx=(10, 0))
        emb_widgets.extend([emb_enable_check, emb_base_entry, emb_model_entry, emb_key_entry, emb_dims_entry])
        # 离开输入框即视为一次编辑：把输入收进草稿，避免后续操作把它回写覆盖掉
        for widget in (llm_base_entry, llm_model_box, llm_key_entry, llm_tokens_entry,
                       emb_base_entry, emb_model_entry, emb_key_entry, emb_dims_entry):
            widget.bind("<FocusOut>", lambda _event: on_field_exit(), add="+")

        # ================= 4. 记忆管道 =================
        pipe_holder = section(4, "记忆管道", "自动整理的频率、范围与上限。auto_dream 是常规操作里最贵的一环。",
                              "pipeline", lambda: reset_section("pipeline"))
        auto_head = ttk.Frame(pipe_holder)
        auto_head.grid(row=0, column=0, columnspan=3, sticky="w", pady=(4, 0))
        auto_enable_check = ttk.Checkbutton(auto_head, text="启用自动记忆与整理（Auto Memory + Auto Dream）",
                                           variable=auto_enable_var, command=lambda: on_auto_toggle())
        auto_enable_check.pack(side="left")
        auto_marker = ttk.Label(auto_head, text=" ?", foreground=THEME["link"], cursor="hand2")
        auto_marker.pack(side="left")
        Tooltip(auto_marker, "开启后：对话会被自动提炼成每日记忆卡片（Auto Memory），"
                             "每天再沉淀为长期记忆节点（Auto Dream）。\n"
                             "两项都需要【LLM 与模型】填好地址与 Key；开启会自动转为自定义模式。")
        auto_hint = ttk.Label(pipe_holder, text="", font=FONT_HINT, foreground=THEME["muted"],
                              wraplength=600, justify="left")
        auto_hint.grid(row=1, column=0, columnspan=3, sticky="w", pady=(2, 0))
        field_label(pipe_holder, 2, "扫描天数", "scan_days")
        scan_days_box = ttk.Combobox(pipe_holder, textvariable=scan_days_var, width=8, state="readonly",
                                     values=[str(value) for value in SCAN_DAY_CHOICES])
        scan_days_box.grid(row=2, column=1, sticky="w", pady=(8, 0))
        scan_days_box.bind("<<ComboboxSelected>>", lambda _e: on_edit("pipeline", "scan_days", scan_days_var.get()))
        inline_hint(pipe_holder, 2, "官方默认 2；调大≠更准，更慢更贵")
        field_label(pipe_holder, 3, "每次最多沉淀", "max_units")
        max_units_box = ttk.Combobox(pipe_holder, textvariable=max_units_var, width=8, state="readonly",
                                     values=[str(value) for value in MAX_UNIT_CHOICES])
        max_units_box.grid(row=3, column=1, sticky="w", pady=(8, 0))
        max_units_box.bind("<<ComboboxSelected>>", lambda _e: on_edit("pipeline", "max_units", max_units_var.get()))
        inline_hint(pipe_holder, 3, "官方默认 5；调大只更慢更贵")
        field_label(pipe_holder, 4, "整理计划")
        # 宽度按当前语言里最长的档位名算，英文 "Daily 23:00 (default)" 才不会被截断
        cron_width = max(16, max(len(t(label)) for _expr, label in CRON_PRESETS) + 2)
        cron_box = ttk.Combobox(pipe_holder, textvariable=cron_choice_var, width=cron_width,
                                state="readonly",
                                values=[t(label) for _expr, label in CRON_PRESETS] + [t("自定义…")])
        cron_box.grid(row=4, column=1, sticky="w", pady=(8, 0))
        cron_box.bind("<<ComboboxSelected>>", lambda _e: on_cron_choice())
        cron_entry = ttk.Entry(pipe_holder, textvariable=cron_custom_var, width=16)
        cron_entry.grid(row=4, column=2, sticky="w", padx=(8, 0), pady=(8, 0))
        cron_entry.bind("<FocusOut>", lambda _e: on_edit("pipeline", "dream_cron", cron_custom_var.get()))
        preview_label = ttk.Label(pipe_holder, text="", font=FONT_UI, foreground=THEME["text2"],
                                  wraplength=600, justify="left")
        preview_label.grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 0))
        pipe_status = ttk.Label(pipe_holder, text="", font=FONT_HINT, wraplength=600, justify="left")
        pipe_status.grid(row=6, column=0, columnspan=3, sticky="w", pady=(8, 0))
        pipe_actions = ttk.Frame(pipe_holder)
        pipe_actions.grid(row=7, column=0, columnspan=3, sticky="w", pady=(8, 0))
        dream_button = ttk.Button(pipe_actions, text="立即整理一次", command=lambda: run_dream_now())
        dream_button.pack(side="left")
        ttk.Button(pipe_actions, text="重建索引", command=lambda: run_reindex_now()).pack(side="left", padx=6)
        reindex_button = pipe_actions.winfo_children()[-1]
        reindex_scope_box = ttk.Combobox(pipe_actions, textvariable=reindex_scope_var,
                                         values=["all", "bm25"], state="readonly", width=10)
        reindex_scope_box.pack(side="left")
        Tooltip(dream_button, "立即整理（auto_dream）：需要 Auto Dream 已启用、LLM 已配置、服务运行中。\n"
                              "会调用模型并写入 digest/，产生 token 费用。")
        pipe_hint = ttk.Label(pipe_holder, text="", font=FONT_HINT, foreground=THEME["muted"],
                              wraplength=600, justify="left")
        pipe_hint.grid(row=8, column=0, columnspan=3, sticky="w", pady=(6, 0))
        dream_history = ttk.Label(pipe_holder, text="", font=FONT_HINT, foreground=THEME["muted"],
                                  wraplength=600, justify="left")
        dream_history.grid(row=9, column=0, columnspan=3, sticky="w", pady=(2, 0))
        ttk.Button(pipe_holder, text="刷新整理记录", command=lambda: refresh_dream_history()).grid(
            row=10, column=0, sticky="w", pady=(4, 0))
        dream_widgets.extend([scan_days_box, max_units_box, cron_box, cron_entry, dream_button])

        def on_expose_mode() -> None:
            """切换「官方默认 / 自定义」。

            选回官方**不重置**已勾的集合——draft 里一直留着，再点自定义还是上次那份。
            """
            on_edit("expose", "custom", expose_mode_var.get() == "custom")

        def apply_expose_preset(kind: str) -> None:
            """「只勾推荐 / 全选 / 全不选」：只动界面上的勾，保存时才落盘。"""
            if kind == "all":
                chosen = set(expose_vars)
            elif kind == "none":
                chosen = set()
            else:
                chosen = {job for job in expose_vars
                          if EXPOSE_JOB_INFO.get(job, ("可选",))[0] in ("必留", "推荐")}
            for job, var in expose_vars.items():
                var.set(job in chosen)
            collect_widgets()
            refresh_state()

        # ================= 5. MCP 工具暴露 =================
        job_holder = section(5, "MCP 工具暴露",
                             "其他 Agent（Codex / VS Code）通过 HTTP 与 MCP 能主动调用的操作。"
                             "这里只决定「外部能不能调」；ReMe 自己的定时任务（索引维护、做梦）不受影响。",
                             "expose", lambda: reset_section("expose"))
        # 二选一：普通用户只需要「官方默认」，专业用户才进自定义。选回官方**不清空**
        # 已勾的集合，再点自定义还是上次那份——draft 里一直留着。
        expose_mode_row = ttk.Frame(job_holder)
        expose_mode_row.grid(row=0, column=0, columnspan=3, sticky="w", pady=(4, 0))
        official_radio = ttk.Radiobutton(expose_mode_row, text="官方默认：全部开放",
                                         value="official", variable=expose_mode_var,
                                         command=lambda: on_expose_mode())
        official_radio.pack(side="left")
        official_mark = ttk.Label(expose_mode_row, text=" ?", foreground=THEME["link"], cursor="hand2")
        official_mark.pack(side="left")
        Tooltip(official_mark, t("不写 service.jobs，ReMe 的原生行为：注册进服务的每个 Job 都对外开放。"
                                 "普通用户保持这一项即可；它和没装这个助手时的行为完全一致。"))
        custom_row = ttk.Frame(job_holder)
        custom_row.grid(row=1, column=0, columnspan=3, sticky="w", pady=(4, 0))
        custom_radio = ttk.Radiobutton(custom_row, text="自定义：只开放我勾选的",
                                       value="custom", variable=expose_mode_var,
                                       command=lambda: on_expose_mode())
        custom_radio.pack(side="left")
        custom_mark = ttk.Label(custom_row, text=" ?", foreground=THEME["link"], cursor="hand2")
        custom_mark.pack(side="left")
        Tooltip(custom_mark, t("写 service.jobs，只把下面勾选的 Job 对外开放。"
                               "适合「虚拟机里的 Agent 只该读写记忆」这类场景。"
                               "没勾的 Job 外部调不到，但 ReMe 内部的定时任务照常使用它们。"))
        # 判据常驻：勾与不勾各自什么时候才对，必须写在**同一个位置**、两种状态下都不变。
        # 以前两种状态各说一句「当前是什么」，都是坏消息的样子，用户看不出该选哪个。
        expose_rule = ttk.Label(
            job_holder, font=FONT_HINT, foreground=THEME["muted"], justify="left", wraplength=680,
            text="什么时候用官方默认：只是自己用、外部客户端也都在本机 → 保持全开最省事。"
                 "什么时候用自定义：虚拟机等外部 Agent 只该读写记忆、你不想让它们删改 → 收窄。")
        expose_rule.grid(row=2, column=0, columnspan=3, sticky="w", pady=(6, 0))
        expose_hint = ttk.Label(job_holder, text="", font=FONT_HINT, foreground=THEME["muted"],
                                justify="left", wraplength=680)
        expose_hint.grid(row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))

        # 以下只在「自定义」时出现：官方默认下没有可挑的东西，露出来只会让人以为要配。
        custom_box = ttk.Frame(job_holder)
        custom_box.grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 0))
        preset_row = ttk.Frame(custom_box)
        preset_row.pack(anchor="w")
        for label, kind, note in (
            ("只勾推荐", "recommended",
             "勾上「必留」与「推荐」两组，也就是外部 Agent 读写记忆需要的那些；慎开项一律不勾。"),
            ("全选", "all", "32 项全勾上，风险最大，只有在确实需要时才用。"),
            ("全不选", "none", "一项都不勾＝不写白名单＝全部开放，和不选「自定义」是一样的效果。"),
        ):
            button = ttk.Button(preset_row, text=t(label),
                                command=lambda k=kind: apply_expose_preset(k))
            button.pack(side="left", padx=(0, 8))
            Tooltip(button, t(note))
        job_box = ttk.Frame(custom_box)
        job_box.pack(anchor="w", pady=(6, 0))
        job_row = 0
        for group_name, group_jobs in expose_job_rows():
            header = ttk.Frame(job_box)
            header.grid(row=job_row, column=0, columnspan=2, sticky="w", pady=(8, 2))
            tk.Label(header, text=t(group_name), font=FONT_BOLD,
                     foreground=THEME["text2"]).pack(side="left")
            group_mark = ttk.Label(header, text=" ?", foreground=THEME["link"], cursor="hand2")
            group_mark.pack(side="left")
            Tooltip(group_mark, t(EXPOSE_GROUP_NOTES.get(group_name, "")))
            job_row += 1
            for index, job in enumerate(group_jobs):
                tier, note = EXPOSE_JOB_INFO.get(job, ("可选", ""))
                cell = ttk.Frame(job_box)
                cell.grid(row=job_row + index // 2, column=index % 2, sticky="w",
                          padx=(16, 16), pady=2)
                box = ttk.Checkbutton(cell, text=t(EXPOSE_JOB_LABELS.get(job, job)),
                                      variable=expose_vars[job],
                                      command=lambda j=job: on_edit("expose", j, expose_vars[j].get()))
                box.pack(side="left")
                job_widgets[job] = box
                tk.Label(cell, text=t(tier), font=FONT_HINT,
                         foreground=THEME[EXPOSE_TIER_COLORS.get(tier, "muted")]).pack(side="left", padx=(6, 0))
                item_mark = ttk.Label(cell, text=" ?", foreground=THEME["link"], cursor="hand2")
                item_mark.pack(side="left")
                Tooltip(item_mark, t(note))
            job_row += (len(group_jobs) + 1) // 2
        # 只在**真的有灰项**时才说这句话：当前模式 / 功能开关下全都存在时，一个字都不显示，
        # 否则就是描述一个根本不存在的状态（用户会去找那些并不存在的灰项）。
        expose_gray_hint = ttk.Label(custom_box, text="", font=FONT_HINT,
                                     foreground=THEME["muted"], justify="left", wraplength=680)
        expose_gray_hint.pack(anchor="w", pady=(8, 0))

        # ================= 6. 自定义模式功能 =================
        feat_holder = section(6, "自定义模式功能", "逐项开关；关闭只停用入口或后台 Job，不删除已有数据。")
        headers = ("", "功能", "默认", "依赖", "效果", "")
        for col, text in enumerate(headers):
            tk.Label(feat_holder, text=text, font=FONT_BOLD, foreground=THEME["text2"]).grid(
                row=0, column=col, sticky="w", padx=(0, 14), pady=(4, 2))
        row_index = 1
        for group_name, keys in FEATURE_GROUPS:
            tk.Label(feat_holder, text=group_name, foreground=THEME["text"], font=FONT_BOLD).grid(
                row=row_index, column=0, columnspan=6, sticky="w", pady=(12, 4))
            row_index += 1
            for key in keys:
                item = FEATURES[key]
                box = ttk.Checkbutton(feat_holder, variable=feature_vars[key],
                                      command=lambda k=key: on_edit("feature", k, feature_vars[k].get()))
                box.grid(row=row_index, column=0, sticky="w", padx=(0, 14), pady=4)
                feature_widgets[key] = box
                name_box = ttk.Frame(feat_holder)
                name_box.grid(row=row_index, column=1, sticky="w", padx=(0, 14))
                tk.Label(name_box, text=t(item["name"]), font=FONT_UI, foreground=THEME["text"]).pack(side="left")
                marker = ttk.Label(name_box, text=" ?", foreground=THEME["link"], cursor="hand2")
                marker.pack(side="left")
                Tooltip(marker, f"{item['effect']}\n\n成本/性能：{item['impact']}")
                ttk.Label(feat_holder, text=t("开启") if item["official"] else t("关闭"), font=FONT_HINT).grid(
                    row=row_index, column=2, sticky="w", padx=(0, 14))
                ttk.Label(feat_holder, text=item["requires"], font=FONT_HINT, foreground=THEME["muted"]).grid(
                    row=row_index, column=3, sticky="w", padx=(0, 14))
                summary = t(item["effect"])
                summary = summary if len(summary) <= 46 else summary[:46] + "…"
                ttk.Label(feat_holder, text=summary, font=FONT_HINT, foreground=THEME["muted"]).grid(
                    row=row_index, column=4, sticky="w", padx=(0, 14))
                link = LinkLabel(feat_holder, "↺", lambda k=key: reset_feature(k))
                link.grid(row=row_index, column=5, sticky="w")
                Tooltip(link, t("把 ") + t(item["name"]) + t(" 恢复到基线值（该预设的标准值）"))
                reset_widgets[f"feature:{key}"] = link
                row_index += 1
        feature_note = ttk.Label(feat_holder, text="", font=FONT_HINT, foreground=THEME["muted"],
                                 wraplength=760, justify="left")
        feature_note.grid(row=row_index, column=0, columnspan=6, sticky="w", pady=(12, 0))

        # ================= 7. ssh 隧道（复用 template.tunnel_ui.TunnelTabFrame，即时生效） =================
        vm_holder = section(7, "ssh 隧道目标", "把 Windows 上的 ReMe 反向映射给虚拟机内的 Agent。")
        targets_data = deep_copy(CFG.get("targets", []))
        _ensure_tunnel_manager_synced()
        TUNNEL_MANAGER.set_language(ui_lang())

        def _save_tunnel_targets_now(new_targets: list[dict]) -> None:
            copied = deep_copy(new_targets)
            CFG["targets"] = deep_copy(copied)
            targets_data.clear()
            targets_data.extend(deep_copy(copied))
            saved_snapshot[0]["targets"] = deep_copy(copied)
            save_config()
            TUNNEL_MANAGER.sync_targets(CFG["targets"])
            TUNNEL_MANAGER.seed_wanted(bool(CFG.get("start_tunnels_with_reme")))
            _sync_tunnel_mirrors()
            TUNNEL_MANAGER.wake()
            MONITOR_WAKE_EVENT.set()
            if TRAY_ICON:
                refresh_tray_menu()
            refresh_state()

        def _set_tunnel_auto_now(enabled: bool) -> None:
            _set_start_tunnels_with_reme(enabled)
            saved_snapshot[0]["start_tunnels_with_reme"] = bool(enabled)

        tunnel_tab = tunnel_ui.TunnelTabFrame(
            vm_holder,
            tunnel_manager=TUNNEL_MANAGER,
            get_targets=lambda: CFG.get("targets", []),
            on_save_targets=_save_tunnel_targets_now,
            default_remote_port=22333,
            get_auto_connect=lambda: bool(CFG.get("start_tunnels_with_reme")),
            on_set_auto_connect=_set_tunnel_auto_now,
            get_probe_interval=lambda: int(CFG.get("probe_interval_sec", 300)),
            on_set_probe_interval=set_probe_interval,
            on_status=lambda msg: toast(msg),
            on_ui_post=ui_post,
            on_apply_icon=apply_window_icon,
            theme_colors=_tunnel_theme_colors(),
            lang=ui_lang(),
            interval_choices=tuple(sec for sec, _lbl in PROBE_INTERVAL_CHOICES),
        )
        tunnel_tab.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(4, 2))
        TUNNEL_TAB_REF["tab"] = tunnel_tab

        def _apply_tunnel_tab_theme() -> None:
            try:
                if tunnel_tab.winfo_exists():
                    tunnel_tab.apply_theme_colors(_tunnel_theme_colors())
            except tk.TclError:
                pass

        THEME_HOOKS.append(_apply_tunnel_tab_theme)

        def _cleanup_tunnel_tab(event) -> None:
            if event.widget is not root:
                return
            if TUNNEL_TAB_REF.get("tab") is tunnel_tab:
                TUNNEL_TAB_REF["tab"] = None
            if _apply_tunnel_tab_theme in THEME_HOOKS:
                THEME_HOOKS.remove(_apply_tunnel_tab_theme)
            for _attr in (
                "name_var", "user_var", "host_var", "ssh_port_var", "remote_port_var",
                "key_var", "enabled_var", "auto_connect_var", "interval_var",
                "keys_summary_var", "detail_var",
                "get_targets", "on_save_targets", "get_auto_connect", "on_set_auto_connect",
                "get_probe_interval", "on_set_probe_interval", "on_status", "on_ui_post", "on_apply_icon",
            ):
                try:
                    setattr(tunnel_tab, _attr, None)
                except Exception:
                    pass

        root.bind("<Destroy>", _cleanup_tunnel_tab, add="+")

        def refresh_target_tree() -> None:
            tunnel_tab.refresh()

        def vm_button_fit() -> dict:
            """Whether each VM button is wide enough for its label (layout regression guard)."""
            import tkinter.font as tkfont
            font = tkfont.Font(font=FONT_UI)
            report = {}
            for widget in (tunnel_tab.btn_add, tunnel_tab.btn_discover, tunnel_tab.btn_delete,
                           tunnel_tab.btn_probe, tunnel_tab.btn_scan_keys):
                label = str(widget.cget("text"))
                report[label] = [int(widget.winfo_reqwidth()), int(font.measure(label) + 22)]
            return report

        # ================= 底部固定栏 =================
        buttons = ttk.Frame(root)
        buttons.pack(fill="x", padx=12, pady=(6, 12))
        reset_all_button = ttk.Button(buttons, text="↺ 回到基线", command=lambda: reset_all(), state="disabled")
        reset_all_button.pack(side="left")
        Tooltip(reset_all_button, "把整份草稿恢复到基线（你本次的起点）。\n"
                                  "基线是“已保存配置”时，请用右侧的“放弃改动”。")
        footer_label = ttk.Label(buttons, text="", font=FONT_HINT, foreground=THEME["muted"])
        footer_label.pack(side="left", padx=10)
        toasts: list = []
        last_toast = {"text": ""}

        def toast(text: str, seconds: float = 3.0) -> None:
            """Small floating notice in the window's top-right corner, auto-dismissed."""
            text = t(text)
            last_toast["text"] = text
            for old in list(toasts):
                try:
                    old.destroy()
                except Exception:  # noqa: BLE001
                    pass
            toasts.clear()
            try:
                tip = tk.Toplevel(root)
                tip.wm_overrideredirect(True)
                tip.attributes("-topmost", True)
                frame = tk.Frame(tip, background=THEME["toast_bg"], padx=14, pady=9)
                frame.pack()
                tk.Label(frame, text=text, background=THEME["toast_bg"], foreground=THEME["toast_fg"],
                         font=FONT_UI, justify="left", wraplength=430).pack()
                root.update_idletasks()
                x = root.winfo_rootx() + max(12, root.winfo_width() - tip.winfo_reqwidth() - 26)
                y = root.winfo_rooty() + 52
                tip.wm_geometry(f"+{x}+{y}")
                toasts.append(tip)

                def dismiss():
                    if tip in toasts:
                        toasts.remove(tip)
                    try:
                        tip.destroy()
                    except Exception:  # noqa: BLE001
                        pass

                root.after(int(seconds * 1000), dismiss)
            except Exception as exc:  # noqa: BLE001 - a failed toast must not break the window
                log(f"toast failed: {exc}")

        def discard_all():
            if saving["active"]:
                return
            if not messagebox.askyesno(APP_NAME, "放弃所有未保存的改动？", parent=root):
                return
            draft["mode"] = saved_snapshot[2]
            draft["features"] = deep_copy(saved_snapshot[0]["custom"])
            draft["llm"] = deep_copy(saved_snapshot[0]["llm"])
            draft["embedding"] = deep_copy(saved_snapshot[0]["embedding"])
            draft["pipeline"] = deep_copy(saved_snapshot[0]["pipeline"])
            draft["expose"] = deep_copy(saved_snapshot[0]["expose"])
            draft["reme_root"] = saved_snapshot[1]
            draft["key_dirty"] = {"llm": False, "embedding": False}
            llm_key_show.set(False)
            llm_key_var.set(KEY_MASK_PLACEHOLDER if key_present["llm"] else "")
            emb_key_show.set(False)
            emb_key_var.set(KEY_MASK_PLACEHOLDER if key_present["embedding"] else "")
            targets_data.clear()
            targets_data.extend(deep_copy(saved_snapshot[0].get("targets", [])))
            refresh_target_tree()
            apply_widgets()
            refresh_state()

        discard_button = ttk.Button(buttons, text="放弃改动", command=discard_all, state="disabled")
        discard_button.pack(side="right", padx=8)
        save_button = ttk.Button(buttons, text="验证并保存", command=lambda: save(), state="disabled")
        save_button.pack(side="right")

        # ================= 逻辑 =================
        def browse_root():
            selected = filedialog.askdirectory(initialdir=root_var.get(), title="选择 ReMe 安装根目录")
            if selected:
                root_var.set(selected)
                collect_widgets()
                refresh_state()

        def scan_root() -> None:
            """Look for existing installs; adopt the only hit, let the user pick among several."""
            found = scan_reme_installations()
            if not found:
                messagebox.showinfo(
                    APP_NAME,
                    "没有扫描到已安装的 ReMe。\n\n"
                    "可以点“复制安装提示词”，把它发给 DSH / Codex，让 agent 帮你装好并启动，"
                    "然后回到这里点“扫描…”确认。",
                    parent=root,
                )
                return
            if len(found) == 1:
                root_var.set(str(found[0]))
                collect_widgets()
                refresh_state()
                toast(f"已找到 ReMe：{found[0]}")
                return
            picked = choose_from_list(root, "选择 ReMe 安装目录",
                                      [str(path) for path in found], "扫描到多个 ReMe 安装：")
            if picked:
                root_var.set(picked)
                collect_widgets()
                refresh_state()
                toast(f"已切换 ReMe 目录：{picked}")

        def copy_install_prompt() -> None:
            prompt = reme_install_prompt(str(root_var.get().strip() or DEFAULT_REME_ROOT))
            root.clipboard_clear()
            root.clipboard_append(prompt)
            root.update_idletasks()
            toast("安装提示词已复制，可直接粘贴给 DSH / Codex")
            if messagebox.askyesno(APP_NAME, "安装提示词已复制到剪贴板。\n\n要现在看一下内容吗？", parent=root):
                messagebox.showinfo(APP_NAME, prompt, parent=root)

        def display_features() -> dict:
            return settings_display_features(draft)

        def on_mode_click(mode: str) -> None:
            """Switch the capability set only — everything the user filled in is preserved."""
            collect_widgets()
            previous_mode = draft["mode"]
            if not settings_load_mode(draft, mode, saved_snapshot[0], saved_snapshot[1], saved_snapshot[2]):
                apply_widgets()
                return
            toast(f"模式：{MODE_NAMES[previous_mode]} → {MODE_NAMES[mode]}"
                  f"（地址、模型、Key 等已保留；保存后生效）")
            apply_widgets()
            refresh_state()

        def on_auto_toggle() -> None:
            """Explicit「启用自动记忆与整理」switch: turns Auto Memory + Auto Dream on/off together."""
            collect_widgets()
            want = bool(auto_enable_var.get())
            was_mode = draft["mode"]
            degraded, _ = settings_apply_edit(draft, "feature", "auto_memory", want, saved_snapshot[0])
            settings_apply_edit(draft, "feature", "auto_dream", want, saved_snapshot[0])
            if degraded:
                toast(f"已开启自动记忆与整理 → 模式切换为{MODE_NAMES[draft['mode']]}"
                      "（需要【LLM 与模型】可用）" if want else "已关闭自动记忆与整理")
            else:
                toast("已开启自动记忆与整理" if want else "已关闭自动记忆与整理")
            apply_widgets()
            refresh_state()

        def undo_switch() -> None:
            draft["mode"] = saved_snapshot[2]
            draft["baseline"] = saved_snapshot[2] if saved_snapshot[2] != "custom" else BASELINE_SAVED
            draft["features"] = deep_copy(saved_snapshot[0]["custom"])
            draft["llm"] = deep_copy(saved_snapshot[0]["llm"])
            draft["embedding"] = deep_copy(saved_snapshot[0]["embedding"])
            draft["pipeline"] = deep_copy(saved_snapshot[0]["pipeline"])
            draft["expose"] = deep_copy(saved_snapshot[0]["expose"])
            draft["key_dirty"] = {"llm": False, "embedding": False}
            llm_key_show.set(False)
            llm_key_var.set(KEY_MASK_PLACEHOLDER if key_present["llm"] else "")
            emb_key_show.set(False)
            emb_key_var.set(KEY_MASK_PLACEHOLDER if key_present["embedding"] else "")
            toast("已撤销修改，回到已保存的配置")
            apply_widgets()
            refresh_state()

        def on_cron_choice() -> None:
            label = cron_choice_var.get()
            for expr, known in CRON_PRESETS:
                if label in (known, t(known)):   # 中英两种显示都要能反查到表达式
                    cron_custom_var.set(expr)
                    break
            else:
                cron_custom_var.set("")
            on_edit("pipeline", "dream_cron", cron_custom_var.get())

        def on_edit(section_name: str, key: str, value=None) -> None:
            """Apply one widget change; the mode label follows the values, not the other way round."""
            collect_widgets()  # 先把界面上的值（含刚输入的文字）收进草稿，避免被回写覆盖
            was_mode = draft["mode"]
            degraded, collapsed = settings_apply_edit(draft, section_name, key, value, saved_snapshot[0])
            if degraded:
                toast(f"已从{MODE_NAMES[was_mode]}转为自定义：只应用你刚改的这一项")
            elif collapsed:
                toast(f"配置已与{MODE_NAMES[collapsed]}完全一致 → 模式自动切换为{MODE_NAMES[collapsed]}")
            apply_widgets()
            refresh_state()

        def on_field_exit() -> None:
            """Leaving a text field counts as an edit: keep the typed value and refresh the counter."""
            collect_widgets()
            apply_widgets()
            refresh_state()

        def apply_widgets() -> None:
            mode_var.set(draft["mode"])
            root_var.set(draft["reme_root"])
            features = display_features()
            for key, var in feature_vars.items():
                var.set(bool(features.get(key)))
            llm = draft["llm"]
            llm_base_var.set(llm["base_url"])
            llm_model_var.set(llm["model"])
            llm_tokens_var.set(str(llm["max_tokens"]))
            llm_thinking_var.set(bool(llm["thinking_enable"]))
            llm_effort_var.set(EFFORT_LABELS.get(llm["reasoning_effort"], "不设置"))
            sync_effort_row()
            emb = draft["embedding"]
            emb_base_var.set(emb["base_url"])
            emb_model_var.set(emb["model"])
            emb_dims_var.set(str(emb["dimensions"]))
            pipe = draft["pipeline"]
            scan_days_var.set(str(pipe["scan_days"]))
            max_units_var.set(str(pipe["max_units"]))
            cron_custom_var.set(pipe["dream_cron"])
            labels = [t(label) for _expr, label in CRON_PRESETS]
            cron_choice_var.set(labels[0] if pipe["dream_cron"] == CRON_PRESETS[0][0] else
                                (labels[1] if pipe["dream_cron"] == CRON_PRESETS[1][0] else
                                 (labels[2] if pipe["dream_cron"] == CRON_PRESETS[2][0] else "自定义…")))
            expose_mode_var.set("custom" if draft["expose"]["custom"] else "official")
            auto_enable_var.set(bool(features.get("auto_memory")) and bool(features.get("auto_dream")))
            for job, var in expose_vars.items():
                var.set(job in draft["expose"]["jobs"])

        def collect_widgets() -> None:
            draft["reme_root"] = root_var.get().strip()
            draft["features"] = {key: var.get() for key, var in feature_vars.items()}
            draft["llm"].update(
                base_url=llm_base_var.get().strip(),
                model=llm_model_var.get().strip(),
                max_tokens=clamp_int(llm_tokens_var.get(), 512, 131072, 65536),
                thinking_enable=bool(llm_thinking_var.get()),
                reasoning_effort=EFFORT_VALUES.get(llm_effort_var.get(), ""),
            )
            draft["embedding"].update(
                base_url=emb_base_var.get().strip(),
                model=emb_model_var.get().strip(),
                dimensions=clamp_int(emb_dims_var.get(), 64, 8192, PRESET_EMBEDDING["dimensions"]),
            )
            # 密钥只写入 .env，绝不写入 draft["llm"]/draft["embedding"] 或 config.json；
            # 用独立布尔标记反映未保存改动，确保改了 Key 即刻计入且不落盘明文。
            key_dirty = draft.setdefault("key_dirty", {"llm": False, "embedding": False})
            for _section, _key_var in (("llm", llm_key_var), ("embedding", emb_key_var)):
                draft[_section].pop("api_key", None)
                key_dirty[_section] = not key_field_untouched(_key_var.get())
            draft["pipeline"].update(
                scan_days=clamp_int(scan_days_var.get(), 1, 14, 2),
                max_units=clamp_int(max_units_var.get(), 1, 20, 5),
                dream_cron=validate_cron(cron_custom_var.get() or cron_choice_var.get()),
            )
            custom = expose_mode_var.get() == "custom"
            if custom:
                expose_jobs = [job for job, var in expose_vars.items() if var.get()]
            else:
                # 官方默认（custom=False）时勾选行是禁用的：不要用禁用控件的值回写 jobs。
                # 否则「目标版本 default.yaml 有、本机装的版本里还没有/已改名」的 job 会被
                # 静默抹掉，窗口一打开就误报「MCP 工具暴露 待保存」（辅助版本与已装 ReMe
                # 不同期时必现）。保留已保存的集合，真正写盘前 expose_values() 还会再过滤。
                expose_jobs = list(draft["expose"]["jobs"])
            draft["expose"] = {"custom": custom, "jobs": expose_jobs}

        def sync_effort_row() -> None:
            """重画档位行：可选项**只由 ReMe 那一层决定**（硬约束）。

            已经选中的值若不在合法集合里就清空并红字说明——绝不把它写进配置。
            端点声明的模型能力（来自「刷新模型」）只写进下方提示，**不用来禁用档位**。
            """
            for child in effort_row.winfo_children():
                child.destroy()
            effort_widgets.clear()
            options, reason, declared = effort_options(model_caps.get(llm_model_var.get().strip()))
            current = EFFORT_VALUES.get(llm_effort_var.get(), "")
            if not effort_is_allowed(current, options):
                if current:
                    effort_dropped["label"] = EFFORT_LABELS.get(current, current)
                    draft["llm"]["reasoning_effort"] = ""
                    llm_effort_var.set("不设置")
            else:
                effort_dropped["label"] = ""
            choices = [("", "不设置")] + [(value, EFFORT_LABELS[value])
                                         for value in options if value in EFFORT_LABELS]
            # 英文档位名更长（Very high）：按钮宽度按当前语言算，免得被裁掉
            width = max(6, max(len(t(label)) for _value, label in choices))
            for value, label in choices:
                button = ttk.Radiobutton(effort_row, text=t(label), value=label,
                                         variable=llm_effort_var, style="Segmented.Toolbutton",
                                         width=width,
                                         command=lambda v=value: on_edit("llm", "reasoning_effort", v))
                button.pack(side="left", padx=(0, 2))
                Tooltip(button, f"发给模型的参数：reasoning_effort={value or '（不发送）'}"
                                + ("\n默认：由模型自行决定" if not value else ""))
                effort_widgets.append(button)
            if effort_dropped["label"]:
                effort_note.configure(
                    text=t(f"原档位不被当前后台或模型接受，已清空为不设置：{effort_dropped['label']}"),
                    foreground=THEME["err"])
            elif declared:
                effort_note.configure(
                    text=t(EFFORT_REASON_NOTES["model_declared"])
                         + "、".join(EFFORT_LABELS.get(value, value) for value in declared)
                         + t(EFFORT_DECLARED_SUFFIX),
                    foreground=THEME["muted"])
            else:
                effort_note.configure(text=t(EFFORT_REASON_NOTES.get(reason, "")),
                                      foreground=THEME["muted"])

        def changed_items() -> list:
            return settings_changed_items(draft, saved_snapshot[0], saved_snapshot[1],
                                          saved_snapshot[2], targets_data)

        def enable(widget, on: bool) -> None:
            if not on:
                widget.configure(state="disabled")
            elif isinstance(widget, ttk.Combobox):
                widget.configure(state="readonly")
            else:
                widget.configure(state="normal")

        def refresh_state() -> None:
            features = display_features()
            editable = draft["mode"] == "custom"
            model_features = any(features.get(key) for key in
                                 ("auto_memory", "auto_memory_cc", "auto_resource", "auto_dream", "chat"))

            if switch_note is not None:
                switch_note.configure(text=t(
                    "已转为自定义模式（基线：全功能预设）；保存后生效。"
                ) if (editable and draft["mode"] != saved_snapshot[2]) else "")

            service_up = service_is_healthy()
            llm_ready = bool(llm_base_var.get().strip() and llm_model_var.get().strip() and current_llm_key())
            gate = settings_gating(draft, service_up, llm_ready)
            installed = looks_like_reme_install(Path(str(draft["reme_root"] or "")) if draft["reme_root"] else reme_root())
            chips["服务"].configure(
                text=t("未安装") if not installed else (t("运行中") if service_up else t("已停止")),
                foreground=THEME["err"] if not installed else (THEME["ok"] if service_up else THEME["muted"]))
            for widget in llm_widgets:
                enable(widget, True)
            # 档位按钮按能力开关：模型不支持推理时整行不可点（只剩"不设置"）
            for widget in effort_widgets:
                enable(widget, bool(effort_options(model_caps.get(llm_model_var.get().strip()))[0]))
            for widget in emb_widgets[1:]:
                enable(widget, gate["embedding_fields"])
            for widget in dream_widgets:
                enable(widget, gate["dream_fields"])
            # 官方默认下把整块自定义内容收起来：没有可挑的东西，露出来只会让人以为必须配。
            # 用 grid_remove/grid 而不是 destroy：勾选状态要原样留着，切回来还是那份。
            expose_on = bool(draft["expose"]["custom"])
            if custom_box is not None:
                if expose_on:
                    custom_box.grid()
                else:
                    custom_box.grid_remove()
            for job, widget in job_widgets.items():
                enable(widget, gate["job_enabled"].get(job, False))
            grayed = [job for job in job_widgets if not gate["job_enabled"].get(job)]
            if expose_gray_hint is not None:
                # 只在**真的有灰项**时说话：全都存在时一个字都不显示，否则就是在描述一个
                # 根本不存在的状态，用户会去找那些并不存在的灰项。
                if grayed and expose_on:
                    names = "、".join(grayed[:8]) + ("…" if len(grayed) > 8 else "")
                    expose_gray_hint.configure(
                        text=t("有 {count} 项在当前模式或功能开关下不存在，已灰掉且不能勾："
                               ).format(count=len(grayed)) + names)
                    expose_gray_hint.pack(anchor="w", pady=(8, 0))
                else:
                    expose_gray_hint.pack_forget()
            if expose_hint is not None:
                # 只报「当前结果 + 具体数量」；该不该勾的判据在上面那条常驻说明里，不随状态变。
                # 计数写成句首的「已开放 N/M：」，两种状态因此完全平行，也不会被折行孤立。
                active = [job for job in job_widgets if gate["job_enabled"].get(job)]
                ticked = [job for job in active if job in draft["expose"]["jobs"]]
                if not active:
                    text = t("当前没有可对外暴露的 Job：MCP 功能关掉了，或者当前模式下这些 Job 都不存在。")
                    color = THEME["muted"]
                elif not expose_on:
                    text = (expose_open_prefix(len(active), len(active))
                            + t("下面这些 Job 全部对外开放，含会改动或删除记忆的那些——"
                                "ReMe 的 HTTP 没有鉴权，能连上 2333 的进程都能调。"))
                    color = THEME["warn"]
                elif not ticked:
                    # 一项都没勾＝不写白名单＝和上面不勾时一样是全部开放，所以计数写满而不是 0
                    text = (expose_open_prefix(len(active), len(active))
                            + t("一项都没勾＝不写白名单＝全部对外开放，和上面不勾时一样。"))
                    color = THEME["warn"]
                else:
                    text = (expose_open_prefix(len(ticked), len(active))
                            + t("外部只能调勾选的这些，其余的外部调不到，"
                                "但 ReMe 内部的索引维护与做梦照常运行。"))
                    missing = [name for name in ("health_check", "status") if name not in ticked]
                    if missing:
                        text += t(" 注意：health_check 与 status 没勾——helper 自己的健康探测、"
                                  "DSH 插件的状态卡片读的就是这两个，会显示成服务没起来。")
                        color = THEME["err"]
                    else:
                        color = THEME["ok"]
                expose_hint.configure(text=text, foreground=color)
            for widget in feature_widgets.values():
                enable(widget, True)

            reindex_scope_box.configure(values=gate["reindex_scopes"])
            if reindex_scope_var.get() == "embedding" and not gate["embedding_fields"]:
                reindex_scope_var.set("all")
            dream_button.configure(state="normal" if gate["dream_button"] else "disabled")
            reindex_button.configure(state="normal" if gate["reindex_button"] else "disabled")
            missing = []
            if not gate["dream_fields"]:
                missing.append("Auto Dream 未启用")
            if not llm_ready:
                missing.append("LLM 未就绪（地址 / 模型 / Key）")
            if not service_up:
                missing.append("服务未运行")
            auto_on = bool(features.get("auto_memory")) and bool(features.get("auto_dream"))
            auto_partial = (bool(features.get("auto_memory")) != bool(features.get("auto_dream")))
            if auto_on:
                auto_text = ("已开启：对话自动提炼为每日卡片，并按计划沉淀为长期记忆。"
                             + ("" if llm_ready else " ⚠ LLM 未就绪，现在还不会真正运行。"))
                auto_color = THEME["muted"] if llm_ready else THEME["warn"]
            elif auto_partial:
                auto_text = ("部分启用：" + ("仅 Auto Memory（没有整理）" if features.get("auto_memory")
                                            else "仅 Auto Dream（没有自动记录）")
                             + "；可在下方“自定义模式功能”里逐项调整。")
                auto_color = THEME["warn"]
            else:
                auto_text = ("未开启：记忆只由你手动写入（BM25 与关系检索仍可用）。"
                             "勾选后会自动转为自定义模式，并需要【LLM 与模型】可用。")
                auto_color = THEME["muted"]
            auto_hint.configure(text=t(auto_text), foreground=auto_color)

            root_path = Path(str(draft["reme_root"] or "")) if draft["reme_root"] else reme_root()
            if looks_like_reme_install(root_path):
                install_note.configure(text=t("已检测到 ReMe：") + str(root_path), foreground=THEME["ok"])
            else:
                found = scan_reme_installations()
                if found:
                    install_note.configure(
                        text=(t("这个目录里没有可用的 ReMe（需要 venv\\Scripts\\python.exe 与 reme 包）。")
                              + t("扫描到候选：") + str(found[0])
                              + t("（共 ") + str(len(found)) + t(" 个）—— 点“扫描…”采用。")),
                        foreground=THEME["warn"])
                else:
                    install_note.configure(
                        text=(t("未检测到 ReMe。先安装（Python 3.13 建 venv → pip install \"")
                              + reme_pip_spec() + t("\" → ")
                              + t("reme start service.backend=http），或点“复制安装提示词”把它交给 DSH / Codex 安装。")
                              + t("版本要正好是 ") + SUPPORTED_REME_VERSION + t("，本助手只适配它。")),
                        foreground=THEME["warn"])
            pipe_hint.configure(text=t(
                "立即整理一次（auto_dream）：调用模型把 daily 沉淀为 digest，产生 token 费用。"
                + ("现在可用。" if gate["dream_button"] else "当前不可用 —— " + "、".join(missing) + "。")
                + "\n重建索引（reindex）：不调用模型、不产生费用，只需服务运行中"
                + ("（现在可用）。" if gate["reindex_button"] else "（当前不可用）。")
            ))

            feature_note.configure(text=t(
                f"自定义模式：已启用 {sum(1 for key in FEATURES if features.get(key))}/{len(FEATURES)} 项 → app-custom.yaml"
                if editable else
                f"{MODE_NAMES[draft['mode']]}（固定预设）：下表是该预设的能力；改动能力项会转为自定义模式。"
            ))
            if not model_features:
                llm_status.configure(text=t("未启用需要模型的能力，LLM 参数暂不影响运行。"), foreground=THEME["muted"])
            elif not (llm_base_var.get().strip() and llm_model_var.get().strip()):
                llm_status.configure(text=t("缺地址或模型名：填好后点“测试连接”。"), foreground=THEME["warn"])

            scan_days = clamp_int(scan_days_var.get(), 1, 14, 2)
            max_units = clamp_int(max_units_var.get(), 1, 20, 5)
            files, chars = daily_stats(scan_days)
            if features.get("auto_dream"):
                preview_label.configure(text=t(
                    f"{cron_echo(cron_custom_var.get() or cron_choice_var.get())}\n"
                    f"扫描范围：最近 {scan_days} 天的 daily（当前 {files} 个文件 / 约 {chars // 1000} 千字符）\n"
                    f"调用上界：1 次抽取 + 最多 {max_units} 次整理（每个 unit 一次）\n"
                    f"产出：最多 {max_units} 个长期节点 → digest/personal · procedure · wiki"
                ))
            else:
                preview_label.configure(text=t("Auto Dream 未启用：不会自动整理，也不会产生长期节点。"))

            emb_ok = bool(draft["embedding"]["probe_ok"])
            emb_status.configure(text=t(f"上次测试：{draft['embedding']['probe_detail']}"),
                                 foreground=THEME["ok"] if emb_ok else THEME["muted"])

            pending = changed_items()
            chips["模式"].configure(text=t(MODE_NAMES[draft["mode"]]), foreground=THEME["text"])
            chips["基线"].configure(text=t(settings_baseline_label(draft)), foreground=THEME["muted"])
            chips["服务"].configure(
                text=t("未安装") if not installed else (t("运行中") if service_up else t("已停止")),
                foreground=THEME["err"] if not installed else (THEME["ok"] if service_up else THEME["muted"]))
            # "就绪"必须是「填齐了**且**测过并通过」，不能只是字段非空——这里以前把
            # "什么都没测"显示成"就绪"，正好掩盖了会导致服务起不来的配置。
            llm_filled = bool(llm_base_var.get().strip() and llm_model_var.get().strip()
                              and current_llm_key())
            llm_probed = bool(draft["llm"].get("probe_ok"))
            chips["LLM"].configure(
                text=(t("未启用") if not model_features else
                      (t("就绪") if (llm_filled and llm_probed) else
                       (t("缺地址/Key") if not llm_filled else t("未通过测试")))),
                foreground=THEME["ok"] if (model_features and llm_filled and llm_probed)
                else THEME["muted"])
            chips["Embedding"].configure(
                text=(t("未启用") if not features.get("embedding") else (t("可用") if emb_ok else t("未通过测试"))),
                foreground=THEME["ok"] if (features.get("embedding") and emb_ok) else THEME["muted"])
            chips["未保存改动"].configure(text=str(len(pending)), foreground=THEME["warn"] if pending else THEME["muted"])
            # 悬浮明细与计数同源同刷：按面板大节分组、节间空行；无改动时文本为空 → 不出现
            if pending_tip is not None:
                rows_ = settings_pending_details(draft, saved_snapshot[0], saved_snapshot[1],
                                                 saved_snapshot[2], targets_data)
                if rows_:
                    lines_ = []
                    cur_section = None
                    for sec, label, old_v, new_v in rows_:
                        if sec != cur_section:
                            if cur_section is not None:
                                lines_.append("")
                            lines_.append(t("【" + sec + "】"))
                            cur_section = sec
                        lines_.append("  " + t(f"{label}：{old_v} → {new_v}"))
                    pending_tip.set_text("\n".join(lines_))
                else:
                    pending_tip.set_text("")

            if footer_label is not None:
                footer_label.configure(
                    text=t("没有未保存的改动" if not pending else
                           f"待保存：{'、'.join(pending[:4])}" + ("…" if len(pending) > 4 else "")),
                    foreground=THEME["muted"])
            if save_button is not None:
                if saving["active"]:
                    save_button.configure(state="disabled")
                else:
                    save_button.configure(state="normal" if (pending and installed) else "disabled")
                if not installed:
                    Tooltip.update_text(save_button, "未检测到 ReMe 安装：请先安装（或点上方“复制安装提示词”）")
                else:
                    Tooltip.update_text(save_button, "把待保存改动写入配置并重启服务（窗口不会关闭）")
            if discard_button is not None:
                discard_button.configure(
                    state="disabled" if saving["active"] else ("normal" if pending else "disabled")
                )

            # 固定预设下也可能有被调过的参数，所以这里一视同仁地按“与基线是否有差异”判断。
            resettable = settings_resettable(draft, saved_snapshot[0])
            for name, widget in reset_widgets.items():
                on = (not saving["active"]) and (name in resettable)
                if isinstance(widget, LinkLabel):
                    widget.set_enabled(on)
                    if not editable:
                        widget.configure(font=widget.font_base)
                else:
                    widget.configure(state="normal" if on else "disabled")
            if reset_all_button is not None:
                baseline_is_saved = draft.get("baseline", BASELINE_SAVED) == BASELINE_SAVED
                reset_all_button.configure(
                    state="normal" if ((not saving["active"]) and resettable and not baseline_is_saved) else "disabled")

        def env_updates_for_save() -> dict:
            """保存时要写进 .env 的值（在 commit_draft() 之后调用）。

            密钥单独一条规则：**没动过字段就不写**。字段里放的是定长占位符，
            照搬会拿 40 个星号覆盖掉 .env 里的真 Key。
            """
            updates: dict = {}
            if CFG["llm"]["base_url"]:
                updates["LLM_BASE_URL"] = CFG["llm"]["base_url"]
                # LLM_BACKEND 不在这里写：backend 决定 agentscope 用哪个模型类——档位
                # Literal（openai 类停在 xhigh，deepseek 类只有 high/max）、thinking 字段、
                # formatter 全都跟着变。除 openai/ollama 外的取值是用户在 .env 里的显式
                # 选择，保存端点字段不等于要换模型类。这里曾经无条件写回 "openai"，会把
                # deepseek 后端静默改掉：GUI 按旧 backend 显示的档位随即不被新类接受，
                # 生成器把 effort 整个丢弃，再下次保存才可能被发现。
                if not read_env_values().get("LLM_BACKEND"):
                    updates["LLM_BACKEND"] = "openai"   # 全新 .env 的播种，维持旧行为
            if CFG["llm"]["model"]:
                updates["LLM_MODEL_NAME"] = CFG["llm"]["model"]
            if not key_field_untouched(llm_key_var.get()):
                updates["LLM_API_KEY"] = llm_key_var.get().strip()
            if CFG["embedding"]["base_url"]:
                updates["EMBEDDING_BASE_URL"] = CFG["embedding"]["base_url"]
                # EMBEDDING_BACKEND 同理：.env 里已有值就不动，缺省时才播种 openai。
                if not read_env_values().get("EMBEDDING_BACKEND"):
                    updates["EMBEDDING_BACKEND"] = "openai"
            if CFG["embedding"]["model"]:
                updates["EMBEDDING_MODEL_NAME"] = CFG["embedding"]["model"]
            if not key_field_untouched(emb_key_var.get()):
                updates["EMBEDDING_API_KEY"] = emb_key_var.get().strip()
            return updates

        def current_llm_key() -> str:
            """测试连接要用的 Key：字段没被动过（还是占位符）就用 .env 里存的那份。"""
            return key_field_value(llm_key_var.get(), str(read_env_values().get("LLM_API_KEY") or "").strip())

        def current_emb_key() -> str:
            return key_field_value(emb_key_var.get(), str(read_env_values().get("EMBEDDING_API_KEY") or "").strip())

        def reset_feature(key: str) -> None:
            if saving["active"]:
                return
            collect_widgets()
            settings_reset_feature(draft, key, saved_snapshot[0])
            collapsed = settings_collapse_mode(draft)
            toast(f"{FEATURES[key]['name']} 已回到基线；模式：{MODE_NAMES[collapsed]}" if collapsed
                  else f"{FEATURES[key]['name']} 已回到基线")
            apply_widgets()
            refresh_state()

        def reset_section(section_name: str) -> None:
            if saving["active"]:
                return
            collect_widgets()
            settings_reset_section(draft, section_name, saved_snapshot[0])
            collapsed = settings_collapse_mode(draft)
            label = {"llm": "LLM 参数", "embedding": "Embedding", "pipeline": "记忆管道",
                     "expose": "MCP 暴露"}.get(section_name, section_name)
            toast(f"{label} 已回到基线（{settings_baseline_label(draft)}）"
                  + (f"；模式自动切换为{MODE_NAMES[collapsed]}" if collapsed else ""))
            apply_widgets()
            refresh_state()

        def reset_all() -> None:
            if saving["active"]:
                return
            collect_widgets()
            if not messagebox.askyesno(
                APP_NAME,
                f"回到基线（{settings_baseline_label(draft)}）？\n\n该操作只改草稿，保存后才生效；"
                "地址与 Key 不受影响。",
                parent=root,
            ):
                return
            settings_reset_all(draft, saved_snapshot[0])
            collapsed = settings_collapse_mode(draft)
            toast(f"已回到基线（{settings_baseline_label(draft)}）"
                  + (f"；模式自动切换为{MODE_NAMES[collapsed]}" if collapsed else ""))
            apply_widgets()
            refresh_state()

        def switch_theme_here() -> None:
            """Toggle the theme from inside the console, then keep working in this window."""
            toggle_theme()
            if PENDING_THEME["dirty"]:
                PENDING_THEME["dirty"] = False
                apply_theme()
                restyle_widgets(root)
            _apply_tunnel_tab_theme()
            theme_button.configure(text=t("深色") if theme_name() == "light" else t("浅色"))
            apply_widgets()
            refresh_state()
            refresh_dream_history()

        def commit_draft() -> None:
            """Move the window's draft into the live config (the source of truth for saving)."""
            CFG["reme_root"] = draft["reme_root"]
            CFG["custom"] = deep_copy(draft["features"])
            CFG["llm"] = deep_copy(draft["llm"])
            CFG["embedding"] = deep_copy(draft["embedding"])
            _strip_secret_fields(CFG)
            CFG["pipeline"] = deep_copy(draft["pipeline"])
            CFG["expose"] = deep_copy(draft["expose"])
            CFG["targets"] = deep_copy(targets_data)

        def apply_saved_state(
            detail: str,
            *,
            committed_cfg: dict | None = None,
            committed_root: str | None = None,
            committed_mode: str | None = None,
            saved_llm_key: str | None = None,
            saved_emb_key: str | None = None,
        ) -> None:
            """After a successful save: adopt the new baseline and keep the window open."""
            if committed_cfg is not None:
                # 异步保存完成：以实际落盘的配置快照刷新基线，不对实时 draft 调 commit_draft()，
                # 既保证内存 CFG 与磁盘 config.json 一致，又保留保存期间的二次编辑为未保存改动。
                saved_snapshot[0] = deep_copy(committed_cfg)
                _strip_secret_fields(saved_snapshot[0])
                saved_snapshot[1] = str(committed_root if committed_root is not None else reme_root())
                saved_snapshot[2] = str(committed_mode if committed_mode is not None else saved_snapshot[0]["mode"])
                llm_saved = saved_llm_key is not None and not key_field_untouched(saved_llm_key)
                emb_saved = saved_emb_key is not None and not key_field_untouched(saved_emb_key)
                if llm_saved:
                    key_present["llm"] = True
                    llm_key_hint.configure(text=t("（已配置；不动这里＝不改，输入新 Key 才覆盖）"))
                    if llm_key_var.get() == saved_llm_key:
                        llm_key_show.set(False)
                        llm_key_var.set(KEY_MASK_PLACEHOLDER)
                if emb_saved:
                    key_present["embedding"] = True
                    emb_key_hint.configure(text=t("（已配置；不动这里＝不改，输入新 Key 才覆盖）"))
                    if emb_key_var.get() == saved_emb_key:
                        emb_key_show.set(False)
                        emb_key_var.set(KEY_MASK_PLACEHOLDER)
                collect_widgets()
                refresh_state()
                toast(f"已保存：{detail}（窗口保持打开）", seconds=6)
                return

            llm_touched = not key_field_untouched(llm_key_var.get())
            emb_touched = not key_field_untouched(emb_key_var.get())
            commit_draft()
            CFG["mode"] = draft["mode"]  # 真实保存流程里 switch_mode / save_config 已把它落盘
            saved_snapshot[0] = deep_copy(CFG)
            saved_snapshot[1] = str(reme_root())
            saved_snapshot[2] = CFG["mode"]
            if llm_touched:
                key_present["llm"] = True
                llm_key_show.set(False)
                llm_key_var.set(KEY_MASK_PLACEHOLDER)
                llm_key_hint.configure(text=t("（已配置；不动这里＝不改，输入新 Key 才覆盖）"))
            if emb_touched:
                key_present["embedding"] = True
                emb_key_show.set(False)
                emb_key_var.set(KEY_MASK_PLACEHOLDER)
                emb_key_hint.configure(text=t("（已配置；不动这里＝不改，输入新 Key 才覆盖）"))
            draft["key_dirty"] = {"llm": False, "embedding": False}
            apply_widgets()
            refresh_state()
            toast(f"已保存：{detail}（窗口保持打开）", seconds=6)

        def set_llm_status(ok: bool, text: str) -> None:
            llm_status.configure(text=("✔ " if ok else "✘ ") + t(text),
                                 foreground=THEME["ok"] if ok else THEME["err"])

        def refresh_models() -> None:
            set_llm_status(True, "正在从端点读取模型列表…")

            def done(ok, value) -> None:
                if not ok:
                    set_llm_status(False, str(value))
                    return
                ids, caps = value
                model_caps.clear()
                model_caps.update(caps)
                llm_model_box.configure(values=ids)
                sync_effort_row()
                # 措辞刻意避开「，其中 」这种通用片段：i18n 按最长片段替换，通用词会误伤别的句子
                set_llm_status(True, f"读取到 {len(ids)} 个模型" + ("（含能力信息）" if caps else ""))

            base_url = llm_base_var.get().strip()
            api_key = current_llm_key()
            submit(lambda: fetch_models_detailed(base_url, api_key), done)

        def run_test() -> None:
            """Test only when the request could actually succeed: no key, no request."""
            collect_widgets()
            base_url = llm_base_var.get().strip()
            model = llm_model_var.get().strip()
            if not base_url or not model:
                messagebox.showwarning(APP_NAME, "请先填写 Base URL 与模型名。", parent=root)
                set_llm_status(False, "缺少 Base URL 或模型名：未测试")
                return
            api_key = current_llm_key()
            if not api_key:
                messagebox.showwarning(APP_NAME, "需要 LLM_API_KEY（本地网关可填任意值，例如 sk-local）。",
                                       parent=root)
                set_llm_status(False, "需要 LLM_API_KEY：未测试")
                return
            thinking = bool(llm_thinking_var.get())
            effort = EFFORT_VALUES.get(llm_effort_var.get(), "")
            set_llm_status(True, "正在测试（最长 60s）…")

            def done(ok, message) -> None:
                # 与 embedding 对齐：结论落进草稿，状态条才有据可依，保存时也会持久化
                draft["llm"]["probe_ok"] = bool(ok)
                draft["llm"]["probe_detail"] = message
                set_llm_status(ok, message)
                refresh_state()

            submit(lambda: test_llm(base_url, model, api_key, thinking, effort), done)

        def run_emb_test() -> None:
            """Same rule for embeddings: a missing key is reported instead of a failed call."""
            collect_widgets()
            base_url = emb_base_var.get().strip()
            model = emb_model_var.get().strip()
            if not base_url or not model:
                messagebox.showwarning(APP_NAME, "请先填写 Embedding 的地址与模型名。", parent=root)
                emb_status.configure(text=t("✘ 缺少地址或模型名：未测试"), foreground=THEME["err"])
                return
            api_key = current_emb_key()
            if not api_key:
                messagebox.showwarning(APP_NAME, "需要 EMBEDDING_API_KEY。", parent=root)
                emb_status.configure(text=t("✘ 需要 EMBEDDING_API_KEY：未测试"), foreground=THEME["err"])
                return
            emb_status.configure(text=t("正在测试 Embedding（最长 45s）…"), foreground=THEME["muted"])
            dims = clamp_int(emb_dims_var.get(), 64, 8192, PRESET_EMBEDDING["dimensions"])

            def done(ok, message, probe_ok=False):
                draft["embedding"]["probe_ok"] = bool(probe_ok)
                draft["embedding"]["probe_detail"] = message
                emb_status.configure(text=("✔ " if ok else "✘ ") + t(message),
                                     foreground=THEME["ok"] if ok else THEME["warn"])
                refresh_state()

            submit(lambda: test_embedding(base_url, model, api_key, dims),
                   lambda ok, message, *rest: done(ok, message, rest[0] if rest else False))

        def set_pipe_status(ok: bool, text: str) -> None:
            pipe_status.configure(text=("✔ " if ok else "✘ ") + t(text),
                                  foreground=THEME["ok"] if ok else THEME["err"])

        def begin_dream() -> None:
            """Lock the job buttons while a dream is running (one run at a time from here)."""
            dream_button.configure(state="disabled", text=t("整理中…"))
            reindex_button.configure(state="disabled")
            set_pipe_status(True, "auto_dream 运行中（可能数分钟，期间按钮已禁用）…")

        def finish_dream(ok: bool, message: str) -> None:
            set_pipe_status(ok, message)
            dream_button.configure(text=t("立即整理一次"))
            refresh_state()
            refresh_dream_history()

        def run_dream_now() -> None:
            if not messagebox.askyesno(
                APP_NAME,
                "立即执行一次 auto_dream？\n\n会调用模型并修改 ReMe workspace（digest/）。",
                parent=root,
            ):
                return
            begin_dream()
            submit(lambda: run_reme_job("auto_dream", {
                "scan_days": clamp_int(scan_days_var.get(), 1, 14, 2),
                "max_units": clamp_int(max_units_var.get(), 1, 20, 5),
            }), finish_dream)

        def refresh_dream_history() -> None:
            """Show the last dream outcome parsed from ReMe's logs."""
            ok, detail = last_dream_summary()
            dream_history.configure(text=("" if ok else "· ") + t(detail),
                                    foreground=THEME["muted"] if ok else THEME["warn"])

        def run_reindex_now() -> None:
            scope = reindex_scope_var.get()
            note = "（embedding 范围会重新计算全库向量，可能产生费用）" if scope == "embedding" else ""
            if not messagebox.askyesno(APP_NAME, f"重建索引 scope={scope}？{note}", parent=root):
                return
            set_pipe_status(True, f"reindex({scope}) 运行中…")
            submit(lambda: run_reme_job("reindex", {"scope": scope}), set_pipe_status)

        def _compute_env_updates(draft_snap: dict, llm_key_text: str, emb_key_text: str) -> dict:
            """基于已采集的草稿与密钥快照计算 .env 写入项，避免后台线程访问 Tk 变量。"""
            updates: dict = {}
            existing_env = read_env_values()
            if draft_snap["llm"].get("base_url"):
                updates["LLM_BASE_URL"] = draft_snap["llm"]["base_url"]
                if not existing_env.get("LLM_BACKEND"):
                    updates["LLM_BACKEND"] = "openai"
            if draft_snap["llm"].get("model"):
                updates["LLM_MODEL_NAME"] = draft_snap["llm"]["model"]
            if not key_field_untouched(llm_key_text):
                updates["LLM_API_KEY"] = llm_key_text.strip()
            if draft_snap["embedding"].get("base_url"):
                updates["EMBEDDING_BASE_URL"] = draft_snap["embedding"]["base_url"]
                if not existing_env.get("EMBEDDING_BACKEND"):
                    updates["EMBEDDING_BACKEND"] = "openai"
            if draft_snap["embedding"].get("model"):
                updates["EMBEDDING_MODEL_NAME"] = draft_snap["embedding"]["model"]
            if not key_field_untouched(emb_key_text):
                updates["EMBEDDING_API_KEY"] = emb_key_text.strip()
            return updates

        def save() -> None:
            if saving["active"]:
                return
            collect_widgets()
            pending = changed_items()
            if not pending:
                return
            non_empty_targets = [item for item in CFG.get("targets", []) if str(item.get("host") or "").strip()]
            try:
                if non_empty_targets:
                    validate_targets(deep_copy(non_empty_targets))
            except ValueError as exc:
                messagebox.showerror(APP_NAME, str(exc), parent=root)
                return
            features = draft["features"] if draft["mode"] == "custom" else preset_features(draft["mode"])
            if features.get("embedding") and not draft["embedding"]["probe_ok"]:
                if not messagebox.askyesno(APP_NAME, "Embedding 尚未通过测试，启用后很可能不生效。\n\n仍要保存吗？", parent=root):
                    return
            was_running = service_is_healthy()
            if was_running and Path(draft["reme_root"]).resolve() != reme_root().resolve():
                messagebox.showerror(APP_NAME, "ReMe 运行中不能切换安装根目录；请先停止服务", parent=root)
                return
            if was_running and not messagebox.askyesno(
                APP_NAME, f"保存会重启 ReMe（约 10 秒）。\n\n待保存改动：{len(pending)} 项。继续？", parent=root
            ):
                return

            # 在 UI 线程采集完毕后立即切忙碌态，耗时的校验/启停/隧道重连移至后台线程并持 ACTION_LOCK
            draft_snap = deep_copy(draft)
            targets_snap = deep_copy(targets_data)
            llm_key_text = llm_key_var.get()
            emb_key_text = emb_key_var.get()
            saving["active"] = True
            save_button.configure(state="disabled", text=t("正在保存…"))
            discard_button.configure(state="disabled")
            refresh_state()

            def _save_worker() -> None:
                ok_saved = False
                result_detail = ""
                error_text = ""
                committed_cfg: dict | None = None
                committed_root: str | None = None
                committed_mode: str | None = None
                with ACTION_LOCK:
                    old_cfg = deep_copy(CFG)
                    env_backup = env_file_text()
                    env_written = False
                    yaml_touched = False
                    service_stopped = False
                    try:
                        CFG["reme_root"] = draft_snap["reme_root"]
                        CFG["custom"] = deep_copy(draft_snap["features"])
                        CFG["llm"] = deep_copy(draft_snap["llm"])
                        CFG["embedding"] = deep_copy(draft_snap["embedding"])
                        _strip_secret_fields(CFG)
                        CFG["pipeline"] = deep_copy(draft_snap["pipeline"])
                        CFG["expose"] = deep_copy(draft_snap["expose"])
                        CFG["targets"] = deep_copy(old_cfg.get("targets", targets_snap))
                        env_updates = _compute_env_updates(draft_snap, llm_key_text, emb_key_text)
                        if env_updates:
                            env_written = True
                            write_env_values(env_updates)
                        requested_mode = draft_snap["mode"]
                        yaml_touched = True
                        valid, detail = validate_install(requested_mode)
                        if not valid:
                            raise ValueError(detail)
                        tunnels_were_running = any(TUNNEL_STATE.values())
                        if tunnels_were_running:
                            stop_all_tunnels()
                        old_mode = old_cfg["mode"]
                        CFG["mode"] = old_mode
                        save_config()
                        if requested_mode != old_mode:
                            service_stopped = True
                            ok, switch_detail = switch_mode(requested_mode)
                            if not ok:
                                raise ValueError(switch_detail)
                        else:
                            CFG["mode"] = requested_mode
                            save_config()
                            if was_running:
                                service_stopped = True
                                stop_service()
                                ok, start_detail = start_service(requested_mode)
                                if not ok:
                                    raise ValueError(start_detail)
                                detail = detail + "；服务已按新配置重启"
                        if tunnels_were_running and service_is_healthy():
                            tunnel_ok, tunnel_detail = start_all_tunnels()
                            if not tunnel_ok:
                                # 部分 VM 离线时保留已生效的配置与服务，仅提示未连接隧道，不做过度回滚
                                log(f"save: partial tunnel reconnect failure (config kept): {tunnel_detail}")
                                detail = detail + "\n" + t("部分 ssh 隧道未连接：") + tunnel_detail
                        committed_cfg = deep_copy(CFG)
                        _strip_secret_fields(committed_cfg)
                        committed_root = str(reme_root())
                        committed_mode = committed_cfg["mode"]
                        ok_saved = True
                        result_detail = detail
                    except Exception as exc:  # noqa: BLE001 - surfaced to the user
                        changed = CFG != old_cfg
                        CFG.clear()
                        CFG.update(old_cfg)
                        try:
                            write_env_text(env_backup)
                        except Exception as env_exc:  # noqa: BLE001
                            log(f"env rollback failed: {env_exc}")
                        if changed:
                            save_config()
                        if was_running and (changed or env_written or service_stopped) and not STOP_EVENT.is_set():
                            stop_service()
                            start_service(old_cfg["mode"])
                        elif (not was_running) and (changed or env_written or yaml_touched):
                            try:
                                generate_mode_config(old_cfg["mode"])
                            except Exception as gen_exc:  # noqa: BLE001
                                log(f"yaml rollback failed: {gen_exc}")
                        error_text = str(exc)

                def _finish_save() -> None:
                    saving["active"] = False
                    alive = False
                    try:
                        alive = bool(root.winfo_exists())
                    except tk.TclError:
                        alive = False
                    if alive:
                        save_button.configure(text=t("验证并保存"))
                    if ok_saved:
                        if alive:
                            apply_saved_state(
                                result_detail,
                                committed_cfg=committed_cfg,
                                committed_root=committed_root,
                                committed_mode=committed_mode,
                                saved_llm_key=llm_key_text,
                                saved_emb_key=emb_key_text,
                            )
                            messagebox.showinfo(
                                APP_NAME,
                                "配置已保存。\n" + result_detail + "\n\n窗口保持打开，可继续调整。",
                                parent=root,
                            )
                        if TRAY_ICON:
                            refresh_tray_menu()
                    else:
                        if alive:
                            refresh_state()
                            messagebox.showerror(APP_NAME, error_text, parent=root)
                        else:
                            notify(error_text)

                ui_post(_finish_save)

            threading.Thread(target=_save_worker, name="reme-settings-save", daemon=True).start()

        apply_widgets()
        collect_widgets()   # 草稿对齐窗口显示值：此后所有判定都以窗口为准
        refresh_state()
        refresh_dream_history()
        translate_tree(root)
        restyle_widgets(root)   # plain tk widgets need the palette applied at build time too

        # ---- 输入即识别「未保存改动」：可编辑变量的 write 事件 → 150 ms 去抖 → 重算 ----
        # 以前只在 FocusOut / 按钮事件后 collect_widgets()+refresh_state()，于是用户正在输入
        # 时计数、悬浮明细和保存按钮都不动（用户反馈「改了 Base URL 不显示待保存」）。
        # trace 里只调度、不直接重算：输入很快时合并成一次；refresh_state 不回写这些变量，
        # 所以不会递归。
        instant_change = {"timer": None}

        def _apply_instant_change() -> None:
            instant_change["timer"] = None
            try:
                collect_widgets()
                refresh_state()
            except Exception as exc:  # noqa: BLE001 - 刷新失败不该打断输入
                log(f"instant change refresh failed: {exc}")

        def _schedule_instant_change(*_args) -> None:
            timer = instant_change["timer"]
            if timer is not None:
                try:
                    root.after_cancel(timer)
                except Exception:  # noqa: BLE001
                    pass
            instant_change["timer"] = root.after(150, _apply_instant_change)

        def _flush_instant_change() -> bool:
            """测试用：取消未到期的去抖计时并立即应用；返回是否真有挂起变更。"""
            timer = instant_change["timer"]
            if timer is None:
                return False
            try:
                root.after_cancel(timer)
            except Exception:  # noqa: BLE001
                pass
            _apply_instant_change()
            return True

        for _var in (root_var, llm_base_var, llm_model_var, llm_key_var, llm_tokens_var,
                     llm_thinking_var, llm_effort_var, emb_base_var, emb_model_var, emb_key_var,
                     emb_dims_var, scan_days_var, max_units_var, cron_choice_var, cron_custom_var,
                     *feature_vars.values(), *expose_vars.values()):
            try:
                _var.trace_add("write", _schedule_instant_change)
            except Exception:  # noqa: BLE001 - trace 只影响即时性，不该阻止窗口构建
                pass
        if env_merge["corrected"]:
            toast("已按 .env 校正：" + "、".join(env_merge["corrected"])
                  + "（ReMe 读的是 .env，保存后会写回配置）", seconds=6.5)
        elif env_merge["filled"]:
            toast("已从 .env 补全：" + "、".join(env_merge["filled"]) + "（保存后会写入配置文件）", seconds=5.5)
        if harness is not None:
            try:
                harness({
                    "root": root,
                    "set_mode": lambda mode: on_mode_click(mode),
                    "toggle_auto": lambda value: (auto_enable_var.set(bool(value)), on_auto_toggle()),
                    "auto_enabled": lambda: bool(auto_enable_var.get()),
                    "edit": lambda section, key, value: on_edit(section, key, value),
                    "run_llm_test": lambda: run_test(),
                    "run_emb_test": lambda: run_emb_test(),
                    "vm_button_fit": vm_button_fit,
                    "install_note": lambda: install_note.cget("text"),
                    "scan_installations": lambda: [str(path) for path in scan_reme_installations()],
                    "install_prompt": lambda: reme_install_prompt(str(root_var.get().strip() or DEFAULT_REME_ROOT)),
                    "copy_prompt": lambda: copy_install_prompt(),
                    "set_root": lambda value: (root_var.set(value), collect_widgets(), refresh_state()),
                    "save": lambda: save(),
                    "discard_all": lambda: discard_all(),
                    "saving": lambda: bool(saving["active"]),
                    "apply_saved_state": lambda: apply_saved_state("（测试）"),
                    "window_alive": lambda: bool(root.winfo_exists()),
                    "window_title": lambda: str(root.title()),
                    "theme": lambda: theme_name(),
                    "ui_lang": lambda: ui_lang(),
                    "toggle_theme": lambda: switch_theme_here(),
                    "palette": lambda: dict(THEME),
                    "translated": lambda text: t(text),
                    "dream_history": lambda: dream_history.cget("text"),
                    "refresh_dream_history": lambda: refresh_dream_history(),
                    "dream_button": lambda: str(dream_button.cget("state")),
                    "dream_button_text": lambda: str(dream_button.cget("text")),
                    "begin_dream": lambda: begin_dream(),
                    "finish_dream": lambda ok, message: finish_dream(ok, message),
                    "env_filled": lambda: list(env_merge["filled"]),
                    "key_masked": lambda name: str(
                        {"llm": llm_key_entry, "emb": emb_key_entry}[name].cget("show")) == "*",
                    "reveal_key": lambda name: {
                        "llm": llm_key_toggle, "emb": emb_key_toggle}[name].invoke(),
                    "key_visible": lambda name: not str(
                        {"llm": llm_key_entry, "emb": emb_key_entry}[name].cget("show")),
                    "key_toggle_enabled": lambda name: str(
                        {"llm": llm_key_toggle, "emb": emb_key_toggle}[name].cget("state")) != "disabled",
                    "key_entry": lambda name: {"llm": llm_key_entry, "emb": emb_key_entry}[name],
                    "key_toggle": lambda name: {"llm": llm_key_toggle, "emb": emb_key_toggle}[name],
                    "effective_key": lambda name: {"llm": current_llm_key(), "emb": current_emb_key()}[name],
                    "placeholder": lambda: KEY_MASK_PLACEHOLDER,
                    "env_updates": lambda: env_updates_for_save(),
                    "env_corrected": lambda: list(env_merge["corrected"]),
                    "reset_section": lambda name: reset_section(name),
                    "reset_feature": lambda key: reset_feature(key),
                    "mode": lambda: draft["mode"],
                    "baseline": lambda: draft.get("baseline"),
                    "baseline_label": lambda: settings_baseline_label(draft),
                    "last_toast": lambda: last_toast["text"],
                    "draft": lambda: deep_copy(draft),
                    "display_features": lambda: dict(display_features()),
                    "resettable": lambda: set(settings_resettable(draft, saved_snapshot[0])),
                    "collapse": lambda: settings_collapse_mode(draft),
                    "reset_links": lambda: {name: getattr(widget, "enabled", None)
                                            for name, widget in reset_widgets.items()},
                    "set_field": lambda name, value: {
                        "llm_base": llm_base_var, "llm_model": llm_model_var, "llm_key": llm_key_var,
                        "llm_tokens": llm_tokens_var, "emb_base": emb_base_var, "emb_model": emb_model_var,
                        "emb_key": emb_key_var, "emb_dims": emb_dims_var,
                    }[name].set(value),
                    "field": lambda name: {
                        "llm_base": llm_base_var, "llm_model": llm_model_var, "llm_key": llm_key_var,
                        "llm_tokens": llm_tokens_var, "emb_base": emb_base_var, "emb_model": emb_model_var,
                        "emb_key": emb_key_var, "emb_dims": emb_dims_var,
                    }[name].get(),
                    "gate": lambda: settings_gating(
                        draft, service_is_healthy(),
                        bool(llm_base_var.get().strip() and llm_model_var.get().strip() and current_llm_key())),
                    "ui_state": lambda: {
                        "emb_fields": [str(w.cget("state")) for w in emb_widgets[1:]],
                        "dream_fields": [str(w.cget("state")) for w in dream_widgets],
                        "jobs": {job: str(widget.cget("state")) for job, widget in job_widgets.items()},
                        "dream_button": str(dream_button.cget("state")),
                        "reindex_button": str(reindex_button.cget("state")),
                        "save_button": str(save_button.cget("state")),
                        "save_button_text": str(save_button.cget("text")),
                        "discard_button": str(discard_button.cget("state")),
                        "reset_all_button": str(reset_all_button.cget("state")),
                        "footer": footer_label.cget("text"),
                        "llm_status": llm_status.cget("text"),
                        "emb_status": emb_status.cget("text"),
                        "chips": {name: widget.cget("text") for name, widget in chips.items()},
                    },
                    "instant_pending": lambda: instant_change["timer"] is not None,
                    "instant_flush": lambda: _flush_instant_change(),
                    "pending_count": lambda: len(changed_items()),
                    "pending_details": lambda: list(settings_pending_details(
                        draft, saved_snapshot[0], saved_snapshot[1], saved_snapshot[2], targets_data)),
                    "set_flag": lambda name, value: {
                        "llm_thinking": llm_thinking_var,
                        **{"feature:" + key: var for key, var in feature_vars.items()},
                        **{"expose:" + job: var for job, var in expose_vars.items()},
                    }[name].set(bool(value)),
                    "close": root.destroy,
                })
            except Exception as exc:  # noqa: BLE001 - a broken harness must not break the window
                log(f"settings harness failed: {exc}")
        if autoclose_ms:
            root.after(autoclose_ms, root.destroy)
        root.after(80, lambda: canvas.yview_moveto(0.0))

    ui()   # 在 UI 线程里同步构建，不做 mainloop：事件循环由常驻的根窗口提供

def status_text(_item=None) -> str:
    state = state_copy()
    names = {"stopped": "已停止", "starting": "启动中", "running": "运行中", "stopping": "停止中", "error": "异常"}
    return t("ReMe 状态：") + t(names.get(state["phase"], state["phase"]))


def mode_text(_item=None) -> str:
    return t("当前模式：") + t(MODE_NAMES[CFG["mode"]]) + t("（只读，请在 ReMe 设置页里修改）")


def tunnel_text(_item=None) -> str:
    targets = [target for target in CFG.get("targets", []) if target.get("enabled", True)]
    connected = sum(1 for target in targets if TUNNEL_STATE.get(target_key(target)))
    return t("ssh 隧道：") + f"{connected}/{len(targets)}"


def attach_dialog(parent, dialog) -> None:
    """把对话框挂到父窗口上 —— **只在父窗口真的可见时才挂**。

    Tk 的规矩：master 处于 withdrawn 状态时，设成它 transient 的 Toplevel 会**跟着被
    withdraw**，而且 `deiconify()` 也救不回来。实测三个变体（master 为隐藏根窗口）：

        transient(parent)              → ismapped=0  viewable=0  state=withdrawn
        不设 transient                 → ismapped=1  viewable=1  state=normal
        transient + deiconify()        → ismapped=0  viewable=0  state=withdrawn

    本应用的常驻根窗口**一直是隐藏的**（它只当 Tk 解释器用，见 ui_thread_main），而设置
    没开着时 `ui_parent()` 返回的正是它 —— 所以「无脑 transient」的后果就是**对话框永不
    显示**，用户点了菜单什么都不出现。transient 只是「置顶于父窗口 + 不进任务栏」的
    锦上添花，父窗口不可见时它毫无意义，因此直接跳过。
    """
    try:
        if parent is not None and parent.winfo_exists() and parent.winfo_viewable():
            dialog.transient(parent)
    except tk.TclError:
        pass


def ui_dialog(title: str, message: str, buttons: list[tuple[str, object]]) -> None:
    """模态对话框：标题 + 正文 + 按钮组（每个按钮 = 文案 + 回调，回调可为 None）。

    用在**用户主动发起、并且会等着看结果**的动作上（检查更新、执行更新）。这类动作用
    气泡不合适：气泡会被系统的专注助手吞掉；而「已经是最新」本来就没有别的反馈，
    用户只会以为点了没反应。更新成功尤其如此——进程马上就要退出，气泡根本来不及被看见
    （实测用户就是因为这个以为更新失败了）。右键菜单项照旧保留，只是结论走对话框。
    """
    def build() -> None:
        parent = ui_parent()
        dialog = toplevel(parent)
        dialog.title(f"{t(APP_NAME)} · {title}")
        attach_dialog(parent, dialog)
        dialog.resizable(False, False)
        body = ttk.Frame(dialog, padding=16)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=message, font=FONT_UI, wraplength=460,
                  justify="left").pack(anchor="w", fill="x")
        row = ttk.Frame(body)
        row.pack(fill="x", pady=(16, 0))

        def pick(action) -> None:
            dialog.destroy()
            if callable(action):
                action()

        for label, action in reversed(buttons):
            ttk.Button(row, text=label,
                       command=lambda a=action: pick(a)).pack(side="right", padx=(6, 0))
        dialog.update_idletasks()
        dialog.grab_set()
        dialog.focus_force()

    ui_post(build)


def warn_tray_registration_failed(error: int) -> None:
    """托盘图标没能注册进通知区时，把这件事明确说出来。

    这是「应用活着、用户却完全碰不到它」的那一类故障：进程正常、窗口正常、日志安静，
    唯独通知区里没有它的图标 —— 点哪里都不会有反应。**不说出来，用户只能猜**，
    而实测的代价是用户反复报告"点不动"、排查了三轮才靠新加的探针找到根因。

    文案按实测写：早期版本说「这条 exe 路径的图标记录已损坏，换个目录再跑」，那是基于被
    证伪的假设（同一路径几分钟前刚注册成功，换目录也不是恢复的原因）；真正起作用的是
    换窗口／换身份，以及外壳自己把记录清掉。重试循环已经在换身份继续试，所以这里只说明
    现状、给两个真正有效的手工动作，并且每次进程只弹一次。
    """
    log(f"tray: registration FAILED, telling the user (GetLastError={error})")
    if TRAY_WARNED["done"]:
        return
    TRAY_WARNED["done"] = True
    ui_dialog(
        t("托盘图标未能注册"),
        t("程序在运行，但通知区里没有它的图标 —— 点哪里都不会有反应。")
        + "\n\n"
        + t("原因是外壳（Explorer）暂时拒绝了这次注册，跟程序放在哪个目录无关；助手已经改用"
            "另一种身份继续重试。")
        + "\n\n"
        + t("如果图标始终不出现：在任务管理器里重启「Windows 资源管理器」（任务栏会闪一下），"
            "然后重新启动本程序；或者注销／重启一次。每次尝试的结果都写在下面的日志里。")
        + f"\n\nGetLastError = {error}\n{LOG_PATH}",
        [(t("好"), None)],
    )


def reme_version_text(_item=None) -> str:
    """ReMe（服务）版本行：相对**适配版本**的结论（不再跟 PyPI 最新比）。

    以前这里是"（有新版 0.4.2.0）"——那个"新版"是 PyPI 上的，助手并未适配，等于在
    菜单里催用户升级到一个没验证过的版本。现在只报四象限：可升级到 pin / 已是最新
    适配版本 / 高于适配版本（未适配）。
    """
    version = reme_versions().get("reme-ai", "")
    if not version:
        return t("ReMe 版本：") + t("未安装")
    text = t("ReMe 版本：") + version
    state = reme_pin_state(version)
    if state == REME_PIN_OUTDATED:
        return text + t("（可升级到 ") + SUPPORTED_REME_VERSION + t("）")
    if state == REME_PIN_AHEAD:
        return text + t("（高于适配版本 ") + SUPPORTED_REME_VERSION + t("，未适配）")
    note = ""
    if REME_UPDATE_STATE.get("checked_for") == version:
        note = reme_upstream_note()
    return text + t("（已是最新适配版本）") + note


def helper_version_text(_item=None) -> str:
    """ReMe 助手自己的版本行 —— 以前它和 ReMe 的结论共用一份状态，两件事混成一句。"""
    text = t("ReMe 助手版本：") + VERSION
    if not HELPER_UPDATE_STATE.get("checked"):
        return text
    if HELPER_UPDATE_STATE.get("newer"):
        return text + t("（有新版 ") + str(HELPER_UPDATE_STATE.get("latest") or "") + "）"
    if HELPER_UPDATE_STATE.get("detail"):
        return text + t("（检查更新失败）")
    return text + t("（已是最新）")


def tray_check_reme_update() -> None:
    """托盘「检查 ReMe 更新…」：后台查询，结论用对话框呈现。"""
    def work() -> None:
        current = reme_versions().get("reme-ai", "")
        ok, detail = check_reme_update()
        state = reme_pin_state(current)
        if not ok:
            # 未安装：这里不挂"复制升级提示词"——那是升级用的，没有 ReMe 时该走的是
            # 设置窗口里的"复制安装提示词"。
            ui_dialog(t("检查 ReMe 更新"), detail, [(t("好"), None)])
            return
        if state == REME_PIN_OUTDATED:
            ui_dialog(t("检查 ReMe 更新"),
                      detail + "\n\n"
                      + t("更新 ReMe 会动配置、依赖与配套工具，所以由 AI 按步骤执行："
                          "点下面的按钮复制提示词，粘贴给 AI 即可。"),
                      [(t("复制 ReMe 更新步骤（交给 AI 执行）"), copy_upgrade_prompt_from_tray),
                       (t("稍后"), None)])
        else:
            # ok / ahead 都不引导升级：ahead 是"你比适配版本还新"，正解是装回 pin。
            ui_dialog(t("检查 ReMe 更新"), detail, [(t("好"), None)])

    threading.Thread(target=work, daemon=True).start()


def tray_check_helper_update() -> None:
    """托盘「检查 ReMe 助手更新…」：统一消息模式（模板 update_ui 1.3.0）。

    单飞防重入、快速直查（耗时超 0.8s 再提示检查中）、错误/限频或勿扰态自动降级为可见弹窗。
    """
    lang = i18n.current_lang()

    def check():
        result = update_helper.check_update(VERSION, force=True, lang=lang, log=log)
        _apply_helper_update_result(result)
        return dict(result)

    # ui_dialog 内部已自动拼接 "{t(APP_NAME)} · {title}"，此处传 app_name="" 避免双重应用名前缀
    update_ui.run_check_flow(
        check, notify, VERSION, lang=lang,
        log=log, app_name="",
        on_result=lambda _result: refresh_tray_menu(force=True),
        on_dialog=lambda title, msg, _kind="info": ui_dialog(title, msg, [(t("好"), None)]))


def _helper_update_icon():
    """统一更新弹窗的标题栏图标（各工具自己的 app 图标）。"""
    for base in (Path(getattr(sys, "_MEIPASS", str(APP_DIR))), Path(str(APP_DIR))):
        candidate = base / "resources" / "icons" / "default" / "48.png"
        if candidate.is_file():
            return str(candidate)
    return None


_HELPER_UPDATE_LOCK = threading.Lock()
_UPDATE_LAUNCHED = {"value": False}


def _exit_after_update_launch() -> None:
    """无托盘句柄时在拉起替换脚本后立即退出，避免占住安装目录中的可执行文件。"""
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:  # noqa: BLE001
        pass
    os._exit(0)


def _launch_pending_update_once() -> bool:
    """「立即更新」与「稍后更新→退出」共用的拉起点；保证只拉起一次。"""
    if _UPDATE_LAUNCHED["value"]:
        return True
    if not update_helper.pending_cmd():
        return False
    ok = update_helper.launch_pending_cmd(log=log)
    if ok:
        _UPDATE_LAUNCHED["value"] = True
        log("helper update: replacement script launched")
    return ok


def run_helper_update() -> None:
    """托盘/设置页「下载并更新」：统一 update_ui 弹窗（进度 → 已完成 → 立即/稍后）。"""
    if not getattr(sys, "frozen", False):
        msg = t("源码运行模式不支持在线覆盖更新，请使用打包后的 exe 或手动拉取源码更新")
        log("helper update refused: running from source")
        notify(msg)
        return
    if not _HELPER_UPDATE_LOCK.acquire(blocking=False):
        notify(t("更新下载正在进行中，请勿重复触发"))
        return

    def work() -> None:
        try:
            latest = HELPER_UPDATE_STATE.get("latest")
            if not HELPER_UPDATE_STATE.get("newer") or not latest:
                ok, detail = check_helper_update(force=True)
                if not ok or not HELPER_UPDATE_STATE.get("newer"):
                    notify(detail or t("已是最新版本"))
                    return
                latest = HELPER_UPDATE_STATE.get("latest")

            def download(progress):
                update_helper.download_and_prepare(
                    latest, str(APP_DIR), str(HELPER_UPDATE_STAGING), log=log,
                    backup_dir=str(HELPER_UPDATE_BACKUP), progress=progress)
                return update_helper.pending_cmd()

            try:
                decision = ui_call(lambda: update_ui.run_download_dialog(
                    download, lang=i18n.current_lang(), app_name=t(APP_NAME), log=log,
                    parent=ui_parent(), icon=_helper_update_icon()))
            except Exception as exc:  # noqa: BLE001
                log(f"helper update dialog failed: {exc}")
                notify(t("下载/校验更新包失败：") + str(exc))
                return
            if decision == "apply":
                if not _launch_pending_update_once():
                    notify(t("启动更新程序失败"))
                    return
                log("helper update: user chose apply; shutting down to replace files")
                if TRAY_ICON is not None:
                    # 零中断更新：helper 换装期间 ReMe 与隧道保持运行，重启后自动重新接入
                    shutdown_tray(TRAY_ICON, stop_reme=False, stop_tunnels=False)
                else:
                    # 无托盘句柄时也要立即退出，否则替换脚本无法覆盖当前运行目录
                    _exit_after_update_launch()
                return
            if decision == "later":
                log("helper update: user chose later; applies when the tray exits")
        finally:
            _HELPER_UPDATE_LOCK.release()

    try:
        threading.Thread(target=work, name="reme-helper-update", daemon=True).start()
    except Exception:
        _HELPER_UPDATE_LOCK.release()
        raise


def copy_upgrade_prompt_from_tray() -> None:
    """把「更新步骤」提示词放进剪贴板。

    刻意**不做**一键升级：升级会动配置、依赖和配套工具，必须先让 AI 分析并等用户确认。
    """
    def work() -> None:
        copied = False
        try:
            prompt = reme_upgrade_prompt(str(CFG.get("reme_root") or DEFAULT_REME_ROOT))
            copied = copy_to_clipboard(prompt)
        except Exception as exc:  # noqa: BLE001
            log(f"tray copy upgrade prompt failed: {exc}")
        notify("更新步骤已复制，粘贴给 AI 完成更新" if copied
               else "复制失败，请稍后再试")

    ui_post(work)   # 剪贴板要一个活着的 Tk 窗口 → 只能在 UI 线程里做


def copy_prompt_from_tray() -> None:
    """Tray shortcut: put the install prompt on the clipboard and say so."""
    def work() -> None:
        copied = False
        try:
            prompt = reme_install_prompt(str(CFG.get("reme_root") or DEFAULT_REME_ROOT))
            copied = copy_to_clipboard(prompt)
        except Exception as exc:  # noqa: BLE001
            log(f"tray copy prompt failed: {exc}")
        notify("安装提示词已复制，粘贴给 DSH / Codex 即可" if copied else "复制失败，请在设置页里点“复制安装提示词”")

    ui_post(work)   # 剪贴板要一个活着的 Tk 窗口 → 只能在 UI 线程里做


def menu_text(source: str):
    """托盘菜单项文案（延迟到「重建菜单」时求值）。

    pystray 的 win32 后端在创建菜单时就调用 text/enabled/checked 这些回调，所以
    语言或状态一变就得重建菜单——切换语言时必须 refresh_tray_menu()，否则右键菜单
    会一直停在启动时的语言（这正是之前「切了英文右键还是中文」的原因）。
    """
    return lambda _item: t(source)


# ---------------- 托盘菜单：双粗体（MFS_DEFAULT）patch ----------------
# Windows 的 InsertMenuItem 只接受**一个** MFS_DEFAULT，第二个会失败（WinError 87，
# 1.2.11 现场教训）。Lead 实测 SetMenuItemInfo 虽然返回 FALSE/err 87，但状态位会被置上；
# 于是这里包一层：失败时先去掉状态位插入（保持位置），再补 Set + Get 复核。
_MFS_DEFAULT = 0x00001000
_MIIM_STATE = 0x00000001
_DOUBLE_DEFAULT_STATE = {"installed": False, "warning": ""}


def _menu_item_state(hmenu, index: int, bypos: bool = True):
    """读回 Win32 菜单项的 fState（失败返回 None；测试与 patch 共用）。"""
    try:
        from ctypes import wintypes
        from pystray._util import win32 as pystray_win32

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetMenuItemInfoW.argtypes = (wintypes.HMENU, wintypes.UINT, wintypes.BOOL, ctypes.c_void_p)
        user32.GetMenuItemInfoW.restype = wintypes.BOOL
        info = pystray_win32.MENUITEMINFO(
            cbSize=ctypes.sizeof(pystray_win32.MENUITEMINFO),
            fMask=_MIIM_STATE,
        )
        ok = user32.GetMenuItemInfoW(hmenu, index, bypos, ctypes.byref(info))
        return info.fState if ok else None
    except Exception:  # noqa: BLE001
        return None


def install_double_default_workaround() -> bool:
    """让菜单能显示**两个**粗体项（MFS_DEFAULT），并保证菜单绝不会因此坏掉。

    pystray 调 `InsertMenuItem` 插第二个 MFS_DEFAULT 时会抛 WinError 87。这里包一层：
    原调用失败且该项要 default 时，把状态位去掉按原位置插入（成功），再 SetMenuItemInfo
    补状态位、GetMenuItemInfo 复核。任何一步异常都退化成「这一项不粗体」，但菜单本身
    仍然可用——不允许 1.2.11 那种整份菜单创建失败的情况再出现。
    """
    if _DOUBLE_DEFAULT_STATE["installed"]:
        return True
    try:
        from ctypes import wintypes
        from pystray._util import win32 as pystray_win32

        original = pystray_win32.InsertMenuItem
        if getattr(original, "_reme_double_default", False):
            _DOUBLE_DEFAULT_STATE["installed"] = True
            return True

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetMenuItemInfoW.argtypes = (wintypes.HMENU, wintypes.UINT, wintypes.BOOL, ctypes.c_void_p)
        user32.SetMenuItemInfoW.restype = wintypes.BOOL

        def mark_default(hmenu, index, bypos) -> bool:
            set_info = pystray_win32.MENUITEMINFO(
                cbSize=ctypes.sizeof(pystray_win32.MENUITEMINFO),
                fMask=_MIIM_STATE,
                fState=_MFS_DEFAULT,
            )
            user32.SetMenuItemInfoW(hmenu, index, bypos, ctypes.byref(set_info))
            state = _menu_item_state(hmenu, index, bypos)
            return state is not None and bool(state & _MFS_DEFAULT)

        def patched(hmenu, index, bypos, byref_info):
            info = getattr(byref_info, "_obj", None)
            wants_default = bool(
                info is not None
                and (info.fMask & _MIIM_STATE)
                and (info.fState & _MFS_DEFAULT))
            if not wants_default:
                return original(hmenu, index, bypos, byref_info)
            saved_state = info.fState
            try:
                return original(hmenu, index, bypos, byref_info)
            except OSError:
                pass  # 第二个 default 被 Windows 拒绝 → 走降级路径
            info.fState = saved_state & ~_MFS_DEFAULT
            try:
                inserted = original(hmenu, index, bypos, byref_info)
            finally:
                info.fState = saved_state
            if not inserted:
                return inserted
            try:
                if mark_default(hmenu, index, bypos):
                    return True
            except Exception:  # noqa: BLE001 - 粗体失败不能让菜单创建失败
                pass
            return True  # 至少这一项存在（只是不粗体），整份菜单仍可用

        patched._reme_double_default = True  # type: ignore[attr-defined]
        pystray_win32.InsertMenuItem = patched
        _DOUBLE_DEFAULT_STATE["installed"] = True
        return True
    except Exception as exc:  # noqa: BLE001
        _DOUBLE_DEFAULT_STATE["warning"] = "%s: %s" % (type(exc).__name__, exc)
        return False


class TrayMenu(pystray.Menu):
    """托盘菜单：两个粗体默认项时，双击固定落到「打开 ReMe Studio」。

    pystray 的 Menu.__call__ 取**第一个** default 项；设置项在菜单顺序里更靠前，
    所以要在这里显式优先 Studio，保证双击行为符合用户预期。
    """

    def __init__(self, *items, primary=None):
        super().__init__(*items)
        self._primary_item = primary

    def __call__(self, icon):
        primary = self._primary_item
        if primary is not None and getattr(primary, "default", False):
            return primary(icon)
        return super().__call__(icon)


MENU_DIRTY = {"dirty": False}

# menu_is_open 探测器已随 tray_kit 2.3.0 下沉模板，
# 经 template.tray_kit 具名导入，此处不再内联。


def refresh_tray_menu(force: bool = False) -> None:
    """重画托盘菜单；菜单正开着就推迟，避免把它关掉。"""
    if TRAY_ICON is None:
        return
    if not force and menu_is_open():
        MENU_DIRTY["dirty"] = True
        return
    MENU_DIRTY["dirty"] = False
    try:
        TRAY_ICON.menu = build_menu()
    except Exception as exc:  # noqa: BLE001 - 托盘不该因为菜单出错而崩
        log(f"tray menu refresh failed: {exc}")


def menu_refresh_loop() -> None:
    """把「菜单开着时被推迟的重画」补上。"""
    while not STOP_EVENT.wait(1.5):
        if MENU_DIRTY["dirty"]:
            refresh_tray_menu()


def tray_signature() -> tuple:
    """菜单上会显示出来的状态；只有它变了才值得重画菜单。"""
    state = state_copy()
    _ensure_tunnel_manager_synced()
    tunnel_sig = tunnel_ui.menu_signature_part(
        TUNNEL_MANAGER,
        auto_connect=bool(CFG.get("start_tunnels_with_reme")),
        probe_interval=int(CFG.get("probe_interval_sec", 300)),
    )
    return (state.get("phase"), bool(state.get("healthy")), tunnel_sig,
            reme_installed(), reme_versions().get("reme-ai", ""), theme_name(), ui_lang(),
            bool(CFG.get("start_on_launch")),
            # 更新状态必须进签名：否则后台查到新版后，「下载并更新」要等别的状态变化才亮
            bool(HELPER_UPDATE_STATE.get("newer")), str(HELPER_UPDATE_STATE.get("latest") or ""))


def build_menu() -> pystray.Menu:
    # 用户拍板：Studio 使用频率更高 → 它是**主默认动作**（双击托盘图标打开 Studio）；
    # 设置页也保持粗体。两个 default 在 Windows 上需要 install_double_default_workaround()
    # 的 patch 才能同时立住；pystray 原生只认第一个，所以 TrayMenu 显式优先 Studio。
    settings_item = pystray.MenuItem(menu_text("ReMe 设置…"), lambda _icon, _item: show_settings(), default=True)
    studio_item = pystray.MenuItem(
        menu_text("打开 ReMe Studio"),
        lambda _icon, _item: webbrowser.open("http://127.0.0.1:2333/"),
        enabled=lambda _item: service_is_healthy(),
        default=True)
    return TrayMenu(
        # 分组顺序 = 使用频率：状态(只读) → 更新 → 设置页 → 服务 → ssh 隧道 → 打开 → 偏好设置 → 退出。
        # 每个区内部也按常用度排；「未检测到 ReMe」只在该出现的时候出现。
        pystray.MenuItem(status_text, None, enabled=False),
        # 两个版本行分开：ReMe（服务）在前，ReMe 助手（本工具）在后。
        # 以前只有一行「ReMe版本」，助手的更新结论也被贴在上面，两件事混成一句。
        pystray.MenuItem(reme_version_text, None, enabled=False),
        pystray.MenuItem(helper_version_text, None, enabled=False),
        pystray.MenuItem(mode_text, None, enabled=False),
        pystray.MenuItem(tunnel_text, None, enabled=False),
        pystray.Menu.SEPARATOR,
        # 分区与版本行同序：先 ReMe，再 ReMe 助手；每区最后一项都是「交给 AI」的兜底。
        # 检查与更新都弹对话框（用户主动点了这一项，他会等着看结果）。
        pystray.MenuItem(menu_text("检查 ReMe 更新…"),
                         lambda _icon, _item: tray_check_reme_update(),
                         enabled=lambda _item: reme_installed()),
        pystray.MenuItem(menu_text("复制 ReMe 更新步骤（交给 AI 执行）"),
                         lambda _icon, _item: copy_upgrade_prompt_from_tray(),
                         enabled=lambda _item: reme_installed()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(menu_text("检查 ReMe 助手更新…"),
                         lambda _icon, _item: tray_check_helper_update()),
        pystray.MenuItem(menu_text("下载并更新 ReMe 助手"),
                         lambda _icon, _item: run_helper_update(),
                         enabled=lambda _item: bool(getattr(sys, "frozen", False)) and bool(HELPER_UPDATE_STATE.get("newer"))),
        pystray.MenuItem(menu_text("复制 ReMe 助手更新步骤（交给 AI 执行）"),
                         lambda _icon, _item: copy_helper_upgrade_prompt_from_tray()),
        pystray.Menu.SEPARATOR,
        settings_item,
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(menu_text("启动 ReMe"), lambda _icon, _item: run_action(start_service),
                         enabled=lambda _item: reme_installed() and not service_is_healthy()),
        pystray.MenuItem(menu_text("停止 ReMe"), lambda _icon, _item: run_action(stop_service), enabled=lambda _item: service_is_healthy()),
        pystray.MenuItem(menu_text("重启 ReMe"), lambda _icon, _item: run_action(restart_service), enabled=lambda _item: service_is_healthy()),
        # Studio 也是 default=True；第二个 MFS_DEFAULT 靠 install_double_default_workaround()
        # 的 Set/Get 降级路径才立得住（Windows 原生 InsertMenuItem 只收一个）。
        studio_item,
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(menu_text("ssh 目标"), build_targets_menu()),
        pystray.Menu.SEPARATOR,
        # 配置都在设置里改，托盘不再堆一排「打开本地文件」：常用的 workspace 留一个，
        # 其余（目录 / .env / 官方 default / 当前配置 / 日志 / 说明）收进「打开指引」。
        pystray.MenuItem(menu_text("打开 workspace"), lambda _icon, _item: open_path(reme_root() / "workspace")),
        # /判据·打开日志项：本工具自己的日志目录（%LOCALAPPDATA%\reme-helper\log）。立即执行，按
        # E2 命名五规则②不加「…」；模板 log_kit 的 open_log_dir 闭包（含 mkdir）直接用。
        pystray.MenuItem(menu_text("打开日志目录"), lambda _icon, _item: open_log_dir()),
        pystray.MenuItem(menu_text("打开指引（文件在哪）…"), lambda _icon, _item: show_path_guide()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(menu_text("深色模式"), toggle_theme, checked=lambda _item: theme_name() == "dark"),
        pystray.MenuItem(menu_text("English / 中文"), toggle_language),
        pystray.MenuItem(menu_text("启动工具时启动 ReMe"), toggle_start_on_launch, checked=lambda _item: bool(CFG.get("start_on_launch"))),
        pystray.MenuItem(menu_text("开机自启"), toggle_autostart, checked=lambda _item: autostart.is_autostart_enabled()),
        pystray.MenuItem(menu_text("状态刷新间隔"), build_probe_interval_menu()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(menu_text("未检测到 ReMe —— 复制安装提示词"),
                         lambda _icon, _item: copy_prompt_from_tray(),
                         visible=lambda _item: not reme_installed()),
        pystray.MenuItem(menu_text("退出"), quit_app),
        primary=studio_item,
    )


def _tray_state_key(running: bool, tunnels: bool) -> str:
    """(健康, 隧道) → 贴图状态键。4 形态全量图（D6），运行时只查键不画图。"""
    return ("ok" if running else "down") + ("_tunnel" if tunnels else "")


def refresh_tray_icon() -> None:
    """Apply current ReMe/tunnel state immediately instead of waiting for the monitor tick.

    User actions already update ``TUNNEL_STATE`` before their completion balloon is shown. Without
    this call the menu text changes at once but the yellow tunnel dot can remain for one complete
    probe interval (normally 20 seconds), making two status channels contradict each other.
    """
    icon = TRAY_ICON
    if icon is None or STOP_EVENT.is_set():
        return
    try:
        if icon.visible:
            icon.icon = tray_icons.get(_tray_state_key(bool(STATE.get("healthy")),
                                                       any(TUNNEL_STATE.values())))
    except Exception as exc:  # noqa: BLE001 - status paint failure must not break the action
        log(f"tray icon refresh failed: {type(exc).__name__}: {exc}")


def write_app_icon() -> tuple[Path, Path]:
    """Generate separate multi-size brand/tray and taskbar/window ICO assets.

    每一帧单独按目标尺寸渲染，不靠缩放：256px 缩到 16px 的话那个「R」会糊。
    """
    frames = [icon_pipeline.make_icon(True, False, size) for size in ICON_SIZES]
    frames[-1].save(ICON_PATH, format="ICO",
                    sizes=[(size, size) for size in ICON_SIZES],
                    append_images=frames[:-1])
    taskbar_frames = [icon_pipeline.make_taskbar_icon(size) for size in TASKBAR_ICON_SIZES]
    taskbar_frames[-1].save(TASKBAR_ICON_PATH, format="ICO",
                            sizes=[(size, size) for size in TASKBAR_ICON_SIZES],
                            append_images=taskbar_frames[:-1])
    return ICON_PATH, TASKBAR_ICON_PATH


def icon_path() -> Path | None:
    """找到随包分发的 .ico。

    PyInstaller 6 的 onedir 会把 ``--add-data`` 放进 ``_internal\\``，不在 exe 旁边；
    源码运行时就在脚本目录。三处都找一遍，找不到就返回 None——窗口图标不是必需品。
    """
    candidates = [TASKBAR_ICON_PATH, APP_DIR / "_internal" / TASKBAR_ICON_PATH.name]
    bundle = getattr(sys, "_MEIPASS", "")
    if bundle:
        candidates.append(Path(bundle) / TASKBAR_ICON_PATH.name)
    for path in candidates:
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    return None


def window_dpi() -> int:
    """系统 DPI（96 的倍数判断缩放）。取不到就按 100% 处理。"""
    if WINDOW_DPI["value"]:
        return WINDOW_DPI["value"]
    dpi = 96
    if os.name == "nt":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            gdi32 = ctypes.windll.gdi32
            hdc = user32.GetDC(0)
            try:
                dpi = int(gdi32.GetDeviceCaps(hdc, 88)) or 96   # LOGPIXELSX
            finally:
                user32.ReleaseDC(0, hdc)
        except Exception as exc:  # noqa: BLE001 - 探测失败只影响图标清晰度
            log(f"dpi probe failed: {exc}")
    WINDOW_DPI["value"] = dpi
    return dpi


def window_icon_pixels() -> tuple[int, int]:
    """(小图标, 大图标) 的像素边长，分别给 ICON_SMALL 与 ICON_BIG。

    Windows 不为 ICON_SMALL2 单独留位置：WM_SETICON(wParam=2) 会被忽略，读回的就是
    ICON_SMALL（实测 SMALL=16/SMALL2=16，SMALL=24/SMALL2=24）。可任务栏按钮在 100%
    缩放下是按 24px 画的，标题栏按 16px。只给 16 就一定会被放大成 24——这正是「任务栏
    图标发虚」的来源。所以小图标按任务栏那一档给足，标题栏宁可轻微缩小也不放大。
    """
    scale = window_dpi() / 96
    return max(24, round(24 * scale)), max(32, round(32 * scale))


def apply_window_icon(root) -> None:
    """给窗口装上图标：类图标兜底，再按 DPI 逐档设准尺寸。

    只说 `iconbitmap` 是不够的。它写的是窗口**类**图标，Tk 只会给出 16 与 32 两枚；
    任务栏按钮要 24，拿不到就抓 16 放大——这正是「任务栏图标发虚」的来源。这里再按
    ICON_SMALL / ICON_SMALL2 / ICON_BIG 各送一枚正好那么大（或更大）的图标，外壳就不必
    自己缩放。取不到文件或非 Windows 时静默跳过：图标永远不该挡住启动。
    """
    path = icon_path()
    if path is None:
        return
    try:
        root.iconbitmap(default=str(path))
    except Exception as exc:  # noqa: BLE001 - 图标失败绝不能影响启动
        log(f"window icon failed: {exc}")
        return
    if os.name != "nt":
        return
    try:
        import ctypes

        user32 = ctypes.windll.user32
        hwnd = int(root.wm_frame(), 16)
        if not hwnd:
            return
        small, big = window_icon_pixels()
        for flag, pixels in ((0, small), (1, big)):
            handle = user32.LoadImageW(None, str(path), 1, pixels, pixels, 0x00000010)
            if not handle:
                log(f"window icon {pixels}px not loaded")
                continue
            WINDOW_ICON_HANDLES.append(handle)   # 句柄由窗口接管，但引用得留着
            user32.SendMessageW(hwnd, 0x0080, flag, handle)   # WM_SETICON
        log(f"window icon sized for {window_dpi()} dpi: small={small} big={big}")
    except Exception as exc:  # noqa: BLE001 - 同上，退化成类图标也能用
        log(f"window icon sizing failed: {exc}")


def toplevel(master) -> tk.Toplevel:
    """新建 Toplevel 并立刻按 DPI 装好图标。

    任务栏按钮属于每个 Toplevel 自己；只给隐藏的根窗口设图标，这些窗口仍然回落到
    16px 的类图标上，任务栏依旧发虚。
    """
    window = tk.Toplevel(master)
    apply_window_icon(window)
    return window


def monitor_loop() -> None:
    """定时探测服务与隧道。

    注意：以前这里每轮都无条件重画托盘菜单，而重画 = 销毁并重建菜单句柄——用户右键菜单
    正开着时就会「突然失焦」。现在只在菜单显示内容真的变了（状态签名不同）时才重画，
    而且 menu_is_open() 时会推迟。

    **第一轮立即执行**（先探测、后等待）。`refresh_tunnels()` 要给每台 VM 起 ssh 并等
    探测结果，VM 不在线时实测要 20 秒以上；它以前是启动路径上的**同步**调用、挡在托盘
    图标创建之前，于是那 20 多秒里进程活着却**没有任何托盘图标**——纯托盘应用这段时间
    完全无法操作，用户看到的往往还是上一次被杀掉的实例留下的幽灵图标，点了毫无反应。
    现在图标先立起来，真实状态由这里的第一轮在后台补上。
    """
    last_signature = None
    last_icon = None
    while True:
        try:
            before = state_copy()
            refresh_service_state()
            refresh_tunnels()
            after = state_copy()
            if before.get("phase") != after.get("phase"):
                detail = last_probe_detail()
                suffix = f" ({detail})" if detail and after.get("phase") == "error" else ""
                log(f"state changed {before.get('phase')} -> {after.get('phase')}{suffix}")
            if TRAY_ICON is not None:
                icon_state = (bool(after["healthy"]), any(TUNNEL_STATE.values()))
                # 图标注册进外壳后再改：避免未可见前吃掉比对结果
                if icon_state != last_icon and TRAY_ICON.visible:
                    last_icon = icon_state
                    TRAY_ICON.icon = tray_icons.get(_tray_state_key(*icon_state))
                signature = tray_signature()
                if signature != last_signature:
                    last_signature = signature
                    refresh_tray_menu()
        except Exception as exc:  # noqa: BLE001 - 监控循环异常记日志后继续，永不静默终止
            log(f"monitor loop error: {type(exc).__name__}: {exc}")
        try:
            interval = max(1, int(CFG.get("probe_interval_sec", 300)))
        except (TypeError, ValueError):
            interval = 300
        MONITOR_WAKE_EVENT.wait(interval)
        MONITOR_WAKE_EVENT.clear()
        if STOP_EVENT.is_set():
            return


def request_show_existing() -> int:
    """第二个实例：经模板 tray_kit 写 show.request，请常驻实例打开/前置设置页后静默退出。"""
    if _tray_request_show_existing(
        SHOW_REQUEST_PATH.parent,
        payload=time.strftime("%Y-%m-%dT%H:%M:%S\n"),
        log=log,
    ):
        log(f"duplicate instance: asked the resident instance to show settings ({SHOW_REQUEST_PATH})")
    return 0


def consume_show_request() -> bool:
    """常驻实例侧：经模板 tray_kit 消费 show.request，直接安全调起设置页，失败退化为托盘气泡。"""
    def _on_show() -> None:
        log("settings requested by another instance")
        try:
            show_settings()
            return
        except Exception as exc:  # noqa: BLE001 - 窗口打不开就退化为气泡
            log(f"show request: settings unavailable ({exc})")
        try:
            if TRAY_ICON is not None:
                TRAY_ICON.notify(t("ReMe 助手已在运行"), t(APP_NAME))
        except Exception:  # noqa: BLE001 - 气泡失败只能记日志
            pass

    return _tray_consume_show_request(SHOW_REQUEST_PATH, _on_show, log=log)


def quit_watch_loop() -> None:
    """`--quit` / 重复启动请求的接收端：轮询请求文件，发现就处理。

    quit.request 优先（退出不能被 show 请求挡住）；没有 quit 请求时再看 show.request：
    第二个实例被单实例守卫挡住后只写文件、不弹窗，这里把它 → 设置页带到前台。
    为什么**单开一个循环**：monitor_loop 的节拍是 `probe_interval_sec`（可配置，默认 300 s / 5 分钟），
    满足不了「`--quit` 后 2 秒内退出」的判据；这里用 1.0 s，且不碰探测节拍。
    """
    while not STOP_EVENT.wait(1.0):
        quit_requested = False
        try:
            if QUIT_REQUEST_PATH.exists():
                QUIT_REQUEST_PATH.unlink()
                quit_requested = True
        except OSError as exc:  # noqa: BLE001 - 读不到就下一轮再看，别把线程弄死
            log(f"quit request unreadable: {exc}")
            continue
        if quit_requested:
            log("quit requested via --quit")
            if TRAY_ICON is not None:
                # ⚠ `--quit` 是**无 UI 的外部入口**（外部工具/脚本在用，见 `--quit` 的发送端
                # 与本函数 docstring）：**没有任何人**被问过。
                # ⇒ 不得让它沿用"用户在**有确认框**的语境下保存的勾选"去执行破坏性动作
                #   （停服务/停隧道）——这正是 §4.1.43 / 判据·不可用不停服 禁止的形态，与 dsh/ocx 末级
                #   `return True, False` 同形：**"没问到"与"用户选了"必须分开**。
                # 旧实现调 `shutdown_tray(TRAY_ICON)` 不传 kwargs ⇒ `stop_reme/stop_tunnels`
                # 落 `None` ⇒ 回读 `CFG["quit_stop_*"]` ⇒ **勾过一次的用户会被静默停服务**。
                # 托盘菜单那条路径不受影响：它走 `quit_app`，用户**确实被问到了**。
                shutdown_tray(TRAY_ICON, stop_reme=False, stop_tunnels=False)
            return
        consume_show_request()


def refresh_aux_windows() -> None:
    """语言切换后刷新辅助窗口：指引窗口整体重建，说明文档只换标题。

    （说明文档的内容是磁盘上的中文 Markdown，本来就按原文显示。）
    """
    for win in list(AUX_WINDOWS):
        try:
            if not win.winfo_exists():
                continue
            if win is GUIDE_WINDOW.get("win"):
                win.destroy()
                _open_path_guide()
            else:
                win.title(app_title() + t(" · 设置说明"))
        except tk.TclError:
            pass


def close_settings_window() -> None:
    """关闭设置（可从任意线程调用，真正的 destroy 在 UI 线程里执行）。

    跨线程销毁 Tk 对象会让解释器崩掉（"Tcl_AsyncDelete: async handler deleted by the
    wrong thread"），跨线程调用 Tcl 更会永久挂死调用方（托盘线程），所以统一走队列。
    """
    def work() -> None:
        win = UI_HOST.get("win")
        if win is None:
            return
        try:
            win.destroy()
        except tk.TclError:
            pass
        if UI_HOST.get("win") is win:
            UI_HOST["win"] = None

    if in_ui_thread():
        work()
    else:
        ui_post(work)


def request_quit() -> int:
    """`--quit`：请正在运行的实例退出。

    它自己不清理任何东西 —— 只写一个请求文件，由运行中的实例在 quit_watch_loop 里接手、
    走 shutdown_tray()（摘隧道、停掉自己启动的 ReMe）。没有实例在跑时也返回 0：要达成的
    目标是「确保没有实例在跑」，而它已经成立。
    """
    running = not single_instance_free(SINGLE_INSTANCE_NAME)
    try:
        QUIT_REQUEST_PATH.parent.mkdir(parents=True, exist_ok=True)
        QUIT_REQUEST_PATH.write_text(time.strftime("%Y-%m-%dT%H:%M:%S\n"), encoding="utf-8")
    except OSError as exc:
        log(f"--quit: cannot write {QUIT_REQUEST_PATH}: {exc}")
        print(f"cannot write the quit request: {exc}")
        return 1
    if running:
        detail = f"{APP_ID} is running; asked it to quit (gone within ~2 s)"
    else:
        detail = f"no running {APP_ID} instance found - nothing to stop"
        try:
            QUIT_REQUEST_PATH.unlink()
        except OSError:
            pass
    log(f"--quit: {detail}")
    print(detail)
    return 0


def begin_shutdown(stop_tunnels: bool = True, stop_reme: bool = True) -> None:
    """退出的第一步：按清理开关收拾**接入的服务实例**与隧道。

    抽出来是为了让托盘菜单退出与 `--quit` **走同一条清理路径** —— 不许有第二套关闭逻辑。
    开关来自退出确认的持久化勾选（G4.2 条款 5，默认不清理）：放行的服务与隧道越过托盘
    生命周期继续运行，helper 下次启动自动重新接入。清理范围（G4.2 条款 3）：
    **接入的那一个服务实例**——不管是本 helper 启动的（OWNED，按句柄）还是识别接入的
    （ADOPTED，按签名定位 pid）——**只关这一个**；业务自由多开的其他实例不清理。
    隧道与服务是两个独立开关，避免"只勾关服务"误伤隧道。
    """
    STOP_EVENT.set()
    if stop_tunnels:
        stop_all_tunnels()
    if stop_reme:
        stop_service(include_tunnels=False, only_attached=True)


def claim_shutdown() -> bool:
    """Let exactly one menu/request path own shutdown."""
    with SHUTDOWN_LOCK:
        if SHUTDOWN_STARTED.is_set():
            return False
        SHUTDOWN_STARTED.set()
        return True


def shutdown_tray(icon, *, claimed: bool = False, stop_reme: bool | None = None,
                  stop_tunnels: bool | None = None) -> None:
    """走完整退出路径（菜单项与 quit_watch_loop 共用）。

    清理开关（G4.2）：未显式传入时读持久化配置（quit_stop_reme / quit_stop_tunnels，
    默认不清理）。更新链（run_helper_update）显式传 False——helper 换装期间服务与隧道
    零中断。The final deadline is armed before cleanup and does not depend on Tk ever having been opened.
    A tray-only process commonly has no Tk root; the old conditional timer gave that most common
    path no escape if pystray's message loop did not consume its own WM_STOP.
    """
    if stop_reme is None:
        stop_reme = bool(CFG.get("quit_stop_reme", False))
    if stop_tunnels is None:
        stop_tunnels = bool(CFG.get("quit_stop_tunnels", False))
    if not claimed and not claim_shutdown():
        return

    def force_exit() -> None:
        try:
            log(f"shutdown: forcing process exit after {SHUTDOWN_FORCE_TIMEOUT:.0f}s deadline")
        finally:
            os._exit(0)

    failsafe = threading.Timer(SHUTDOWN_FORCE_TIMEOUT, force_exit)
    failsafe.daemon = True
    failsafe.start()
    log("shutdown: started; failsafe armed")
    # 「稍后更新」路径：包已暂存但脚本还没拉起；退出收尾必须补拉，否则更新永远不落地。
    _launch_pending_update_once()

    # Claiming shutdown prevents new run_action workers. STOP_EVENT asks a start already inside the
    # lock to abandon its health/tunnel wait. Taking the same lock then gives cleanup a stable final
    # view: anything the earlier action managed to create is present and can be stopped exactly once.
    STOP_EVENT.set()
    MONITOR_WAKE_EVENT.set()
    log("shutdown: waiting for active action")
    with ACTION_LOCK:
        log("shutdown: active action drained; cleanup starting")
        begin_shutdown(stop_tunnels=stop_tunnels, stop_reme=stop_reme)
    log("shutdown: tunnels %s; managed ReMe %s" % (
        "stopped" if stop_tunnels else "left running",
        "stopped" if stop_reme else "left running"))

    log("shutdown: requesting tray message-loop stop")
    try:
        icon.stop()
    except Exception as exc:  # noqa: BLE001
        log(f"shutdown: icon.stop failed: {exc}")

    if UI_HOST.get("root") is not None:
        # 先等待托盘消息循环完成图标注销，再销毁 Tk 并退出，避免遗留系统托盘幽灵图标。
        TRAY_LOOP_ENDED.wait(0.5)

        def finish() -> None:
            host = UI_HOST.get("root")
            try:
                if host is not None:
                    host.destroy()
            except Exception:  # noqa: BLE001
                pass
            os._exit(0)   # Tk 解释器已关闭：直接退出，避开 Tcl 线程析构竞态

        ui_post(finish)
        log("shutdown: UI finish queued")


def confirm_quit_dialog() -> tuple[bool, bool, bool]:
    """UI 线程内运行：退出确认 + 两个清理勾选项（G4.2 条款 5）。

    勾选初值回读配置，确认时把选择交回 quit_app 持久化。
    取消/关窗/Esc 都不退出；确认钮红底、取消默认焦点、模态 grab_set（G4.1 条款 4）。
    """
    import tkinter as tk

    win = tk.Toplevel(ui_parent())
    # T3（交接 R1 §3）：原来这里是裸常量 `APP_NAME`，**英文模式下退出框标题仍是
    # "ReMe 助手"**。改用本仓现成的本地化标题入口 `app_title()`（= `f"{t(APP_NAME)} {VERSION}"`）。
    win.title(app_title())
    win.attributes("-topmost", True)
    win.resizable(False, False)
    result = {"go": False,
              "reme": bool(CFG.get("quit_stop_reme", False)),
              "tunnels": bool(CFG.get("quit_stop_tunnels", False))}

    body = tk.Frame(win)
    body.pack(padx=18, pady=(14, 6))
    tk.Label(body, text="确定退出 ReMe 助手？勾选项会记住，下次退出沿用。",
             justify="left", wraplength=380).pack(anchor="w")
    opts = tk.Frame(win)
    opts.pack(anchor="w", padx=18, pady=(6, 0))
    def _persist_quit_choice(key: str, value: bool) -> None:
        # G4.2 条款 5（2026-09-18 用户定）：勾选一变即持久化，不等「退出」点击——
        # 点取消也留存勾选状态。
        CFG[key] = bool(value)
        try:
            save_config()
        except Exception as exc:  # noqa: BLE001 - 落盘失败不拦住退出流程
            log(f"persist quit checkbox failed: {exc}")

    var_reme = tk.BooleanVar(master=win, value=result["reme"])
    var_tunnels = tk.BooleanVar(master=win, value=result["tunnels"])
    tk.Checkbutton(opts, text="同时关闭当前 ReMe 服务", variable=var_reme,
                   command=lambda: _persist_quit_choice("quit_stop_reme", var_reme.get())).pack(anchor="w")
    tk.Checkbutton(opts, text="同时关闭当前 ssh 隧道", variable=var_tunnels,
                   command=lambda: _persist_quit_choice("quit_stop_tunnels", var_tunnels.get())).pack(anchor="w")
    btns = tk.Frame(win)
    btns.pack(pady=(8, 12))

    def confirm():
        result.update(go=True, reme=var_reme.get(), tunnels=var_tunnels.get())
        win.destroy()

    def cancel():
        win.destroy()

    quit_btn = tk.Button(btns, text="退出", command=confirm, width=10,
                         bg="#E5534B", fg="#FFFFFF", relief="flat")
    cancel_btn = tk.Button(btns, text="取消", command=cancel, width=10)
    quit_btn.pack(side="left", padx=8)
    cancel_btn.pack(side="left", padx=8)
    cancel_btn.focus_set()
    win.protocol("WM_DELETE_WINDOW", cancel)
    win.bind("<Escape>", lambda _event: cancel())
    # T3（交接 R1 §3）：正文 / 两个勾选框 / 两个按钮共 5 处原为硬编码中文，
    # **英文模式下全部显示中文**。它们用 Tk 的 Label/Checkbutton/Button 构造，
    # **不经过** `_TranslatedMessageBox` 那条 messagebox 路径 ⇒ 当年两条路都绕开了。
    # 一次 `translate_tree(win)` 递归换掉（它开头 `if ui_lang() == "zh": return` ⇒ 中文侧零风险）。
    translate_tree(win)
    win.update_idletasks()
    win.geometry("+%d+%d" % ((win.winfo_screenwidth() - win.winfo_width()) // 2,
                             max(40, (win.winfo_screenheight() - win.winfo_height()) // 3)))
    win.grab_set()
    win.wait_window()
    return result["go"], result["reme"], result["tunnels"]


QUIT_CONFIRM = confirm_quit_dialog   # 测试缝：可替换为返回 (confirmed, stop_reme, stop_tunnels) 的桩
_QUIT_DIALOG_LOCK = threading.Lock()


def _quit_app_worker(icon) -> None:
    """在后台线程执行退出确认与收尾，不阻塞托盘菜单回调线程。"""
    lock_held = True
    try:
        if SHUTDOWN_STARTED.is_set():
            return
        stop_reme = bool(CFG.get("quit_stop_reme", False))
        stop_tunnels = bool(CFG.get("quit_stop_tunnels", False))
        confirmed = True
        try:
            # 模态确认框耗时由用户决定，不设固定业务超时；UI 线程不可用时由 ui_call 立即报错。
            confirmed, stop_reme, stop_tunnels = ui_call(QUIT_CONFIRM)
        except Exception as exc:
            # 降级链：富对话框失败 → 原生确认框（清理按持久化配置）→ 原生也失败（UI 不可用）→ 放行退出且不动服务。
            log(f"quit dialog failed ({type(exc).__name__}: {exc}); falling back to native confirm")
            try:
                confirmed = bool(ui_call(lambda: messagebox.askyesno(
                    APP_NAME,
                    "确定退出 ReMe 助手？清理选项按配置（退出后可在配置中修改）。",
                    parent=ui_parent(),
                )))
            except Exception as exc2:
                log(f"native confirm failed ({type(exc2).__name__}: {exc2}); "
                    f"proceeding without confirmation (services untouched by default)")
                stop_reme = stop_tunnels = False
        if not confirmed:
            return
        CFG["quit_stop_reme"] = bool(stop_reme)
        CFG["quit_stop_tunnels"] = bool(stop_tunnels)
        save_config()
        if not claim_shutdown():
            return
        STOP_EVENT.set()
        if stop_reme and stop_tunnels:
            notify("正在安全退出：正在停止服务与隧道…")
        elif stop_reme:
            notify("正在安全退出：正在停止 ReMe 服务…")
        elif stop_tunnels:
            notify("正在安全退出：正在停止 ssh 隧道…")
        else:
            notify("正在安全退出（ReMe 与隧道保持运行）…")
        # SHUTDOWN_STARTED 已置位，后续重复退出由它拦住；释放对话框锁再执行收尾清理。
        _QUIT_DIALOG_LOCK.release()
        lock_held = False
        shutdown_tray(icon, claimed=True, stop_reme=bool(stop_reme), stop_tunnels=bool(stop_tunnels))
    finally:
        if lock_held:
            _QUIT_DIALOG_LOCK.release()


def quit_app(icon, _item) -> None:
    """托盘菜单的「退出」：立即归还 pystray 回调线程，确认框与清理在后台线程串行执行。"""
    if SHUTDOWN_STARTED.is_set():
        return
    if not _QUIT_DIALOG_LOCK.acquire(blocking=False):
        log("quit dialog already open; ignoring duplicate quit click")
        return
    try:
        threading.Thread(target=_quit_app_worker, args=(icon,),
                         name="reme-helper-quit", daemon=True).start()
    except Exception:
        _QUIT_DIALOG_LOCK.release()
        raise


# ---------------------------------------------------------------------------
# 在线自更新
#
# 三段：查（GitHub Releases API）→ 下并校验（zip + sha256）→ 换（独立进程 + 自己退出）。
# 为什么非要"独立进程"：**Windows 上正在运行的 exe 与已加载的 DLL 换不掉**。所以流程是
# 先起一个 .bat，再由主进程走 shutdown_tray() 退出；.bat 等进程消失后铺文件、重启、自删。
# 这也是 tufup（PyUpdater 的继任者）在 Windows 上的做法。
#
# 配置已经不在安装目录了（见 CONFIG_PATH），所以这里可以整目录铺过去，不必给任何文件写例外。
# ---------------------------------------------------------------------------
# 后段（接线模板 update_helper 1.5.0）：更新暂存根。模板的派生链全部以它为轴——
# failed_marker = update_dir.parent/update.failed、backup = parent/_backup、
# snapshot = parent/_backup.pre、log = parent/update.log —— 传 update_dir=
# USER_DATA_DIR/"update-staging" 时四者恰与旧内联常量逐一相等（零迁移）。
HELPER_UPDATE_STAGING = USER_DATA_DIR / "update-staging"
# 旧版本备份放**用户数据目录**，不放安装目录里：
#   * 安装目录那份要用 robocopy /purge 清掉上一版的残留文件，备份若在里面就会被一起删；
#   * 而且备份若在 install 下，`robocopy install install\_backup /e` 会扫到自己的输出。
HELPER_UPDATE_BACKUP = USER_DATA_DIR / "_backup"
# 替换前的现场快照：只在**替换成功之后**才轮转为 BACKUP，因此任何时刻都有一份可回退的
# 上一版本；失败时它被保留，供人工恢复。
# 等旧进程退出的预算：**两个常量别合并**——`LIMIT` 是**轮询次数**、`TICK_MS` 是
# **每拍毫秒**；`BUDGET_S` 由两者现算，是**下界**（真墙钟更大，见下）。
# 一个节拍 = 一句真正的 Start-Sleep（**不是** `ping -n 2`：丢 loopback ICMP 的机器上
# 一拍实测 9.0 秒，见 判据·禁ping节拍），再加 PowerShell 自身的启动开销。
# **实测**：本机 2026-09-19 一拍 **1.66s**（1.000s 睡眠 + 0.66s 启动）⇒ 120 拍墙钟约
# 3.3 分钟；模板侧记录的是其机器上的 **1.29s**（PS 启动 ~0.29s）。两个都是**测量值**，
# 差在 PS 冷启动与机器负载——所以预算按 `limit × tick_ms` 算，日志只报这个**下界**。
# ⚠️ **别把次数当秒**：:giveup 报"拍数 × 每拍毫秒 + 名义预算"，不报一个没人量过的秒数
# ——"名义 vs 实际差 9 倍"正是 ping 当节拍被判硬违规的原因（日志说谎）。
# ⚠️ **`LIMIT` 是轮询次数，实际等待 ≈ `(LIMIT - 1) × TICK_MS`**：循环是
# 「探测 → `tries+=1` → `if %tries% geq limit` **先跳走** → 否则才睡一拍」，
# 所以**最后一拍不补睡**：`limit=1` 一次都不睡、`limit=2` 恰好睡一拍。
# 实测（本机 2026-09-19，整轮墙钟）：`limit=1` **0.2 s**、`limit=2` **1.81 s**。
# 门禁里有一条**耗时断言**钉住它（`test_update_bat.py`：limit=2 ⇒ elapsed ≥ tick/1000）——
# "它在等"只能量出来：这一拍历史上曾因 `ping`+`dev/null` 折成 0.03 s（等价于没等）。

# ReMe 助手自己的更新状态。**必须与 REME_UPDATE_STATE 分开**：这两个字典以前都叫
# UPDATE_STATE，后者在模块加载时把前者覆盖掉，于是两个检查共用一份 `latest`——
# 查完 ReMe 再查助手，助手的新版本号会显示在 **ReMe 版本行**上（用户看到
# 「ReMe版本：0.4.1.11（有新版 v1.0.12）」），而两条升级提示词也会互相拿到对方的
# 版本号当作升级目标。
HELPER_UPDATE_STATE: dict = {"checked": False, "latest": "", "newer": False, "detail": ""}



def parse_version(text: str) -> tuple:
    """``'v1.0.7'`` → ``(1, 0, 7)``。取不到数字就给 ``(0,)``，**绝不抛**。"""
    parts = re.findall(r"\d+", str(text or ""))
    return tuple(int(part) for part in parts[:3]) or (0,)


def http_error_hint(exc: Exception) -> str:
    """把 GitHub 的配额拒绝翻译成用户能行动的说明。

    匿名访问 api.github.com 是**每出口 IP 每小时 60 次**，而且与同一网络下的其他工具
    **共用**这份配额。用完之后返回 403，而 str(exc) 只会说 "HTTP Error 403: rate limit
    exceeded" —— 对用户没有任何行动指引：既不知道这是临时的，也不知道该等还是该改配置。
    （本机实测踩到过：调试期间的轮询把配额用光，用户的检查更新随即失败。）
    """
    if getattr(exc, "code", None) in (403, 429):
        return t("（这是 GitHub 的匿名访问配额，同一网络下的其他工具也会消耗它；"
                 "过几分钟再试即可，不是配置问题）")
    return ""


def _apply_helper_update_result(result: dict) -> tuple[bool, str]:
    err = str(result.get("error") or "")
    if err:
        # 网络瞬断等错误仅更新错误详情，不清零此前已发现的可用新版本状态。
        HELPER_UPDATE_STATE.update(checked=True, detail=err)
        return False, t("检查更新失败：") + err
    newer = bool(result.get("newer"))
    latest = str(result.get("latest") or "")
    HELPER_UPDATE_STATE.update(checked=True, latest=latest, newer=newer, detail="")
    if newer:
        return True, t("有新版本，点「下载并更新」会自动替换并重启") + f"（v{latest}）"
    return True, t("已是最新版本") + f"（{VERSION}）"


def check_helper_update(force: bool = False) -> tuple[bool, str]:
    """托盘「检查 ReMe 助手更新」：**只查、只提示**，绝不自动替换。

    ``force=True``：用户主动点了「检查更新」，必须无视 24h 节流真查一次——否则启动时
    缓存的“当时最新”会让运行期间新发布的版本永远查不到（1.2.19 实测：1.2.20 发了仍显示
    已是最新）。启动自动检查保持 force=False（省 GitHub 匿名配额）。
    """
    result = update_helper.check_update(VERSION, force=force, lang=i18n.current_lang(), log=log)
    return _apply_helper_update_result(result)


def _report_failed_previous_update() -> None:
    """上次更新失败时模板件留了 marker：读一次、通知用户、删掉（模板 pop 语义）。

    模板 pop_failed_update_note 已含"先日志后删证据"顺序（判据·证据不先删）；notify 的中文
    文案走 t()（双语），模板 note 的 detail 只进日志不重复弹。
    """
    detail = update_helper.pop_failed_update_note(str(HELPER_UPDATE_STAGING), log=log)
    if detail:
        notify(t("上次自动更新失败，已回退到原版本并保留现场；详见 update.log"))


def startup_helper_update_check() -> None:
    """Check once after every interactive startup without blocking or opening a dialog."""
    if STOP_EVENT.is_set() or SHUTDOWN_STARTED.is_set():
        return
    _report_failed_previous_update()
    ok, detail = check_helper_update()
    # 判据·启动自证：这行原本写的是 `startup update check:`，于是 判据·启动自证 的锚（"第一个以 `startup`
    # 开头的 log 行"）落在**更新检查**上而不是启动上 —— 语义错位。改掉前缀：它本就是
    # 更新检查，不是启动标记（真正的启动标记在 `main()` 单实例守卫之后）。
    log(f"update check: ok={ok} detail={detail}")
    # 状态进签名了，但得有人触发一次重画——否则要等别的状态变化才亮。
    refresh_tray_menu()
    if ok and HELPER_UPDATE_STATE.get("newer") and not STOP_EVENT.is_set():
        notify(detail)


def _rmtree_verified(path, what: str = "temp dir") -> bool:
    """删目录并**回读确认**——删不掉不许静默（判据·临时目录归属）。

    这里以前直接调 rmtree 并传 ignore_errors：Windows 上偶发句柄未释放时
    只是**这一次**删不掉，失败被吞掉之后 %TEMP% 里就留一个空壳，
    而调用方拿到的仍是一个"成功"的返回值——"清理跑过了"被当成了"清理成功了"。
    现在：失败**至少留一行日志**，并且删后**回读**（还在即失败），返回值可供调用方判断。
    """
    target = Path(path)
    if not target.exists():
        return True
    last = ""
    for attempt in range(3):
        try:
            shutil.rmtree(target)
        except OSError as exc:
            last = str(exc)
        if not target.exists():
            return True
        if attempt < 2:
            time.sleep(0.2)
    log(f"cleanup FAILED ({what}): {target} still exists: {last}")
    return False


def download_and_apply_helper_update() -> tuple[bool, str]:
    """无头 `--helper-update` 更新入口：下载校验更新包并立即拉起替换脚本。"""
    if not getattr(sys, "frozen", False):
        log("helper update refused: running from source")
        return False, t("源码运行模式不支持在线覆盖更新，请使用打包后的 exe 或手动拉取源码更新")
    if not _HELPER_UPDATE_LOCK.acquire(blocking=False):
        return False, t("更新下载正在进行中，请勿重复触发")
    try:
        check_helper_update()   # 确保 update_ready() 已发布（无头直调时也要拿到目标版本）
        latest = update_helper.update_ready()
        if not latest:
            return False, t("没有可用的更新目标（检查更新失败或已是最新）")

        def _fail(message: str):
            if not _rmtree_verified(HELPER_UPDATE_STAGING, "helper update download"):
                message += t("（提示：临时目录未能删除，见日志）")
            return False, message

        try:
            update_helper.download_and_prepare(
                latest, str(APP_DIR), str(HELPER_UPDATE_STAGING), log=log,
                backup_dir=str(HELPER_UPDATE_BACKUP))
        except Exception as exc:  # noqa: BLE001
            return _fail(t("下载/校验更新包失败：") + str(exc))
        if not _launch_pending_update_once():
            return _fail(t("启动更新程序失败"))
        log(f"update staged -> {APP_DIR} (tag v{latest})")
        return True, t("更新已开始，本窗口会关闭；新版本会自己起来")
    finally:
        _HELPER_UPDATE_LOCK.release()


def helper_upgrade_prompt(target: str = "") -> str:
    """给 AI 的**助手自己**更新提示词：两段式 —— 先只分析回报，等用户说「执行」才动手。

    与 `reme_upgrade_prompt` 的区别只是升级对象（那个升 **ReMe**，这个升 **助手本身**），
    但**不能互相复用**：牵动的东西、回滚方式都不一样。
    """
    root = str(APP_DIR)
    latest = (target or HELPER_UPDATE_STATE.get("latest")
              or t("（还没查过，请自行查 GitHub Releases 的最新 tag）"))
    running = t("运行中") if service_is_healthy() else t("已停止")
    return "\n".join([
        t("请帮我更新这台机器上的 ReMe 助手（Windows 托盘工具）。"),
        t("先只做分析，把方案报给我；等我说「执行」再动手。"),
        "",
        t("## 现状"),
        f"- {t('当前版本：')}{VERSION}",
        f"- {t('目标版本：')}{latest}",
        f"- {t('安装目录：')}{root}{t('（exe 固定叫 reme-helper.exe，名字不带版本号）')}",
        f"- {t('配置与日志：')}%LOCALAPPDATA%\\reme-helper\\{t('（已不在安装目录里）')}",
        f"- {t('ReMe 服务：')}http://127.0.0.1:2333{t('，当前')}{running}",
        f"- {t('开机自启：')}HKCU\\...\\Run{t(' 的 reme-helper 值，存的是 exe 的完整路径')}",
        "",
        t("## 第一阶段：只分析，不动手"),
        t("允许：读源码与 CHANGELOG、读配置、拉 GitHub Release 的元数据与 sha256。"),
        t("在我说「执行」之前：不要下载替换、不要停止服务、不要改注册表。"),
        t("请按这个格式回报："),
        t("1. 版本与来源：当前 → 目标，数据从哪来"),
        t("2. 新版有哪些变化（读 CHANGELOG.md）"),
        t("3. 影响面：配置格式变没变、自启指向的 exe 路径会不会变、ReMe 与隧道要不要重启"),
        t("4. 更新步骤：编号、简明、每一步带决策点"),
        t("5. 风险与回滚：回滚要给出一条具体命令"),
        t("6. 结论：有问题就列出来；没问题就说「没有问题」，然后停下等我回复「执行」"),
        "",
        t("## 第二阶段：我说「执行」之后"),
        t("1. 先备份整个安装目录（更新脚本自己也会备份到 %LOCALAPPDATA%\\reme-helper\\_backup）"),
        t("2. 退出运行中的助手：reme-helper.exe --quit"),
        t("3. 下载 zip 与 .sha256，校验通过再解压"),
        t("4. 把解压结果铺到安装目录，重启 reme-helper.exe"),
        t("5. 验证：health_check 通过、托盘版本行显示新版本"),
        t("6. 回报新版本号"),
        "",
        t("## 硬约束"),
        t("- 不要改 %LOCALAPPDATA%\\reme-helper\\config.json 的内容（需要时只备份）"),
        t("- 不要动 ReMe 的 workspace 与 .env"),
        t("- 任何一步失败就停下来告诉我，不要自行绕过"),
    ])


def copy_helper_upgrade_prompt_from_tray() -> None:
    """托盘：把「助手自己的更新步骤」放进剪贴板。

    与 ReMe 那条一样，刻意**不做**一键升级：更新会动安装目录与自启注册表，
    必须先让 AI 分析并等用户确认。
    """
    def work() -> None:
        copied = False
        try:
            copied = copy_to_clipboard(helper_upgrade_prompt())
        except Exception as exc:  # noqa: BLE001
            log(f"tray copy helper upgrade prompt failed: {exc}")
        notify("助手更新步骤已复制，粘贴给 AI 完成更新" if copied else "复制失败，请稍后再试")

    ui_post(work)   # 剪贴板要一个活着的 Tk 窗口 → 只能在 UI 线程里做


def ident_line() -> str:
    """取证实读（2026-09-19 全员规则）：取证必须**自带时点**。

    不带修订号的证据是不可反驳的——分不清"它错了"与"它取得更早"，而这两种情况的处置
    完全不同（前者要改、后者只要重取）。所以每份会被贴进对话的诊断日志，第一行都写清：
    版本号 / 源码修订号 / 工作区是否脏 / `main.py` 的 sha256。

    为什么要 sha256：**冻结包和没有 git 的机器上取不到修订号**，而"这份输出是哪份代码"
    必须有个可比的锚点——行号与日期都会漂，内容哈希不会。
    """
    import hashlib

    parts = [f"app={APP_ID}", f"ver={VERSION}", f"frozen={getattr(sys, 'frozen', False)}"]
    try:
        parts.append("main.sha256=" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:16])
    except OSError:
        parts.append("main.sha256=?")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        rev = subprocess.run(["git", "-C", str(APP_DIR), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5, creationflags=flags)
        if rev.returncode == 0 and rev.stdout.strip():
            dirty = subprocess.run(["git", "-C", str(APP_DIR), "status", "--porcelain"],
                                   capture_output=True, text=True, timeout=5, creationflags=flags)
            parts.append("rev=" + rev.stdout.strip())
            parts.append("dirty=" + ("yes" if dirty.stdout.strip() else "no"))
        else:
            parts.append("rev=(no git)")
    except Exception:  # noqa: BLE001 - 身份行绝不能成为诊断失败的原因
        parts.append("rev=(no git)")
    return " ".join(parts)


def smoke() -> int:
    output = DIAG_LOG_DIR / "smoke.log"
    output.parent.mkdir(parents=True, exist_ok=True)   # 发布包里没有 log/，必须自建
    # 具名检查，和 release_check 一致：失败时日志直接写出**哪一个**挂了。
    # 以前是个裸的 True/False 列表，CI 上只留下 checks=[True, True, ...]，
    # 定位失败项只能靠手数下标——第一次发版就是这么卡住的。
    checks: list[tuple[str, bool]] = []

    def check(name: str, value: object) -> None:
        checks.append((name, bool(value)))

    try:
        cfg = load_config()
        check("mode known", cfg.get("mode") in MODE_NAMES)
        check("custom keys", all(key in cfg.get("custom", {}) for key in FEATURES))
        check("llm keys", all(key in cfg.get("llm", {}) for key in ("base_url", "model", "max_tokens", "thinking_enable", "reasoning_effort")))
        check("pipeline keys", all(key in cfg.get("pipeline", {}) for key in ("scan_days", "max_units", "dream_cron")))
        check("embedding keys", all(key in cfg.get("embedding", {}) for key in ("base_url", "model", "dimensions", "probe_ok")))
        check("expose keys", all(key in cfg.get("expose", {}) for key in ("custom", "jobs")))
        check("presets differ", preset_features("minimal")["auto_dream"] is False and preset_features("full")["auto_dream"] is True)
        check("cron echo ok", cron_echo("0 23 * * *").startswith("下次整理："))
        check("cron echo rejects", cron_echo("bad cron").startswith("cron 格式不正确"))
        check("official default readable", bool(yaml.safe_load(official_default_path().read_text(encoding="utf-8"))))
        # 图标必须真的随包分发且找得到：否则窗口又会退回 Tk 的默认图标
        check("icon asset", icon_path() is not None)
        # 三种模式都要能从官方包推导出来：别人装了官方 ReMe 时 config/ 里一份都没有。
        # 全部写进临时目录，不去动用户正在用的那三份。
        with tempfile.TemporaryDirectory(prefix="reme-helper-modes-") as temp:
            for mode_name in MODE_ORDER:
                path = generate_mode_config(mode_name, Path(temp) / f"{mode_name}.yaml")
                made = yaml.safe_load(path.read_text(encoding="utf-8"))
                check(f"{mode_name}: generated", isinstance(made, dict) and bool(made))
                if mode_name == "full":
                    check(f"{mode_name}: extends default", made.get("extends") == "default")
                else:
                    check(f"{mode_name}: standalone", "extends" not in made)
                    check(f"{mode_name}: job set", set(made.get("jobs") or {}) == existing_job_names(mode_name))
                check(f"{mode_name}: mcp path", bool((made.get("service") or {}).get("mcp_path")))
        with tempfile.TemporaryDirectory(prefix="reme-helper-smoke-") as temp:
            old_mode = CFG["mode"]
            old_custom = deep_copy(CFG["custom"])
            old_expose = deep_copy(CFG["expose"])
            CFG["mode"] = "custom"
            CFG["custom"]["auto_memory"] = True
            CFG["expose"]["custom"] = True
            generated = generate_custom_config(Path(temp) / "app-custom.yaml")
            parsed = yaml.safe_load(generated.read_text(encoding="utf-8"))
            check("workspace dir", parsed["workspace_dir"].endswith("/workspace"))
            dream_cron = parsed["jobs"]["dream_cron"]
            check("dream cron", dream_cron["cron"] == CFG["pipeline"]["dream_cron"])
            check("scan days", dream_cron["steps"][0]["scan_days"] == CFG["pipeline"]["scan_days"])
            check("max units", dream_cron["steps"][0]["max_units"] == CFG["pipeline"]["max_units"])
            parameters = parsed["components"]["as_llm"]["default"]["parameters"]
            check("max tokens", parameters["max_tokens"] == CFG["llm"]["max_tokens"])
            check("thinking enable", parameters["thinking_enable"] == CFG["llm"]["thinking_enable"])
            # 白名单的不变量：每个名字都得**这份配置里真实存在**、且服务层加得进去。
            # 名字对不上时 base_service.add_jobs() 是 raise KeyError，ReMe 直接起不来；
            # 这条断言以前写成「等于 CFG 里存的那份」，等于把 bug 也一起断言进去了。
            allowed = parsed["service"]["jobs"]
            check("allowlist non-empty", bool(allowed))
            check("allowlist exists in jobs", all(name in parsed["jobs"] for name in allowed))
            check("allowlist not background", all((parsed["jobs"].get(name) or {}).get("backend")
                                                  not in ("background", "cron") for name in allowed))
            check("allowlist exposed", all(name in CFG["expose"]["jobs"] for name in allowed))
            check("health/status exposed", "health_check" in allowed and "status" in allowed)
            CFG["mode"] = old_mode
            CFG["custom"] = old_custom
            CFG["expose"] = old_expose
        check("reme exe", reme_exe().is_file())
        check("reme venv python", reme_python().is_file())
        # 这里**不**断言 mode_config_path(...) 存在。那三个文件是应用按需写进
        # **用户自己的** ReMe 根目录的，官方 wheel 一份都不带（只有 default /
        # beam / demo / lme）。断言它们存在，在开发机上（应用早就写过）为真，
        # 在任何干净机器上必假——第一次发版的 CI 就是栽在这一条上。
        # 真正的检查是上面那个临时目录块：三种模式都要能**只靠官方包**推出来。
        # 接入文档要真的随包分发：中英两份齐、正文完整、占位符已被现场值替换、
        # 附录脚本已按占位符拼进去、没有留下未替换的占位符。少任何一项，
        # 用户点「阅读接入文档」时才报错，那时人已经在别的机器上了。
        doc_dir = doc_file_dir()
        check("doc dir", doc_dir.is_dir())
        for lang in ("zh", "en"):
            check(f"doc {lang} integration",
                  (doc_dir / lang / INTEGRATION_DOC_NAME).is_file()
                  and (doc_dir / lang / INTEGRATION_DOC_NAME).stat().st_size > 8000)
            check(f"doc {lang} config", (doc_dir / lang / CONFIG_DOC_NAME).is_file())
        capture_dir = capture_script_dir()
        for _, name in INTEGRATION_DOC_SCRIPTS:
            check(f"capture script {name}", (capture_dir / name).is_file())
        doc_text = integration_doc_markdown()
        check("doc text length", len(doc_text) > SETUP_GUIDE_MIN_CHARS)
        check("doc placeholders filled",
              "<REME_PORT>" not in doc_text and "<REME_WORKSPACE>" not in doc_text)
        check("doc appendix markers replaced", all(m not in doc_text for m, _ in INTEGRATION_DOC_SCRIPTS))
        check("doc has codex+mcp", "codex exec" in doc_text and "mcp_servers.reme" in doc_text)
        check("doc has capture.mjs", "capture.mjs" in doc_text)
        check("doc has capture_cc.mjs", "capture_cc.mjs" in doc_text)
        # 守卫覆盖探针（tray_kit 2.2.0 / D3.1 / 判据·smoke不绕）：名字**形状合法且内核收得下**。
        # 不占锁、不弹窗；`ERROR_ALREADY_EXISTS` 也算合法（名字被占用恰恰证明内核接受它），
        # 故用户常驻实例在跑时这条依然为真——**不能用 single_instance_free()**：那个问的是
        # "此刻别处有没有实例在跑"，用户实例在跑时必假，冒烟会假红。
        # 这条断言真正要打的故障是"名字非法 ⇒ 守卫静默 fail-open"。
        check("single-instance name valid",
              mutex_name_is_valid(APP_ID, mutex_name=SINGLE_INSTANCE_NAME))
        # ReMe 适配版本必须随包分发且非空（用户 2026-09-19 定：不再跟随 PyPI 最新）。
        # 升级/安装提示词与四象限判定全靠它；冻结环境里取不到 = 没有升级目标。
        # Wave 2：专有键已搬入工具自持参数卡 src/app_params.py（kit 参数卡不覆盖专有键）。
        # 本条仍是「单一真源」校验：只有 app_params 一处定义，此处核对已导入的名字与
        # 卡内取值一致——将来谁把 pin 复制成第二份字面量/在 main.py 重绑，这条会红。
        check("ReMe pin present",
              bool(SUPPORTED_REME_VERSION)
              and SUPPORTED_REME_VERSION == app_params.SUPPORTED_REME_VERSION)
        failed = [name for name, ok in checks if not ok]
        detail = "PASS" if not failed else "FAIL missing=" + ",".join(failed)
    except Exception as exc:  # noqa: BLE001 - 通过日志文件上报
        detail = f"FAIL {type(exc).__name__}: {exc}"
    output.write_text(ident_line() + "\n" + f"reme-helper smoke: {detail}\n", encoding="utf-8")
    # 同时打到 stdout：CI 上这个日志文件会随 runner 一起消失，只写盘的失败
    # 等于没人看得见。release_check 一直这么做，smoke 之前漏了。
    print(f"reme-helper smoke: {detail}")
    return 0 if detail == "PASS" else 1


def release_check() -> int:
    """在发布目录里跑一遍「这份包能不能直接发」的检查，产 release.log。

    打包版专用：它验证的是**打包产物**而不是源码——冻结环境、出厂配置模板，
    以及托盘图标在这台机器上真的画得出来。构建脚本据此把「发了才发现」的问题
    挡在 [DONE] 之前。
    """
    output = DIAG_LOG_DIR / "release.log"
    output.parent.mkdir(parents=True, exist_ok=True)   # 同上：发布包里没有 log/
    checks = []
    detail = ""
    try:
        checks.append(("frozen", bool(getattr(sys, "frozen", False))))
        # 配置现在住在用户数据目录。打包自检跑在发布目录里，且 build.bat 用
        # REME_HELPER_CONFIG 指向随包的出厂模板，所以这里断言的是「模板读得到」——
        # 若它读到开发机上的活配置，下面几条 llm empty / no personal targets 必然失败。
        checks.append(("config loaded", CONFIG_PATH.is_file()))
        checks.append(("app_dir == exe dir", Path(sys.executable).parent == APP_DIR))
        # 出厂模板的形状：其余键都在，且没有把开发机的数据带出去。
        # 注意 targets 不能断言「为空」——载入时会把空列表规范化成示例目标，
        # 所以这里断言的是「没有真实目标」，而不是「没有目标」。
        checks.append(("llm empty", not CFG["llm"].get("base_url") and not CFG["llm"].get("model")))
        targets = CFG.get("targets") or []
        personal = [entry for entry in targets
                    if entry.get("host") not in ("", "192.168.1.100") or entry.get("user") not in ("", "ubuntu")]
        checks.append(("no personal targets", not personal))
        # 校验出厂模板不默认开启随启动项（不查本机 HKCU\Run，避免开发机日常开启自启误伤发布自检）。
        checks.append(("no autostart", not CFG.get("start_on_launch") and not CFG.get("autostart") and not CFG.get("start_tunnels_with_reme")))
        checks.append(("probe not remembered",
                       not CFG["llm"].get("probe_ok") and not CFG["embedding"].get("probe_ok")))
        checks.append(("icon asset", icon_path() is not None))
        # 托盘与菜单的构造路径（打包后最容易缺资源的地方）
        tray_icons.init()
        icon = tray_icons.get("ok")
        checks.append(("icon asset loaded", icon is not None and icon.size[0] > 0))
        tray = pystray.Icon(APP_ID, icon, t(APP_NAME), build_menu())
        checks.append(("menu built", tray is not None))
        # 此刻没有别的托盘实例在跑（只探测，不占锁）
        checks.append(("no other instance", single_instance_free(SINGLE_INSTANCE_NAME)))
        # 服务探测：**不要求 ReMe 在跑**，也不产生任何网络 I/O —— `service_is_healthy()`
        # 只读监控线程缓存的 STATE（:2761），**不调** `probe_health()`。所以这条断言的是
        # 「取值不抛异常」，**不是**「服务健康」；旧名字 "service probe" 紧挨 "menu built"
        # 排版，读日志的人会当成"探测到服务在跑"（#61）。名字改对 + 把实际值打出来。
        healthy_now = service_is_healthy()
        checks.append(("service probe (no exception; healthy=%s)" % healthy_now,
                       isinstance(healthy_now, bool)))
        doc = integration_doc_markdown()
        checks.append(("setup guide bundled", len(doc) > 20000 and "<REME_PORT>" not in doc))
        failed = [name for name, ok in checks if not ok]
        detail = "PASS" if not failed else "FAIL missing=" + ",".join(failed)
    except Exception as exc:  # noqa: BLE001 - 通过日志文件上报
        detail = f"FAIL {type(exc).__name__}: {exc}"
    output.write_text(ident_line() + "\n" + f"reme-helper release: {detail}\n", encoding="utf-8")
    print(f"reme-helper release: {detail}")
    return 0 if detail == "PASS" else 1


def enable_dpi_awareness() -> None:
    """Let Windows draw the window natively instead of bitmap-stretching it.

    Without this, dragging or resizing the window feels laggy and the UI looks blurry on
    displays that use a scaling factor above 100%.
    """
    if os.name != "nt":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # PROCESS_SYSTEM_DPI_AWARE
        except Exception:  # noqa: BLE001 - older Windows builds expose only the user32 entry
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception as exc:  # noqa: BLE001 - never block startup for this
        log(f"dpi awareness failed: {exc}")


def lang_audit() -> int:
    """审查轻形态词表（locales/*.json）：列出没翻的中文，并生成三列对照 i18n_review.md。"""
    report = i18n_bridge.audit([Path(__file__), Path(__file__).resolve().parent / "guide.py"])
    review = DIAG_LOG_DIR / "i18n_review.md"
    review.parent.mkdir(parents=True, exist_ok=True)
    review.write_text(i18n_bridge.review_markdown(), encoding="utf-8")
    lines = [f"entries={len(i18n_bridge.i18n.TABLES.get('zh', {}))} missing={len(report['missing'])} "
             f"unused={len(report['table_only'])} duplicates={len(report['duplicates'])} "
             f"empty_en={len(report['empty_en'])} cjk_en={len(report['cjk_en'])}", ""]
    lines += ["== 未覆盖 =="] + [f"{name}:{line}: {value}" for name, line, value in report["missing"]]
    lines += ["", "== 表里没被用上 =="] + list(report["table_only"])
    output = DIAG_LOG_DIR / "lang-audit.log"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    for line in lines:
        print(line)
    print(f"对照表已生成：{review}")
    return 0 if not (report["missing"] or report["duplicates"] or report["empty_en"]
                     or report["cjk_en"]) else 1


def ui_check() -> int:
    """Build the console window for real, then close it: catches layout/widget errors.

    Waits for the window to appear and fails on any exception raised inside the UI thread,
    so a silent "clicking the tray does nothing" regression turns into a red build.
    """
    output = DIAG_LOG_DIR / "ui-check.log"
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        show_settings(autoclose_ms=2500)
        deadline = time.time() + 25
        while time.time() < deadline and UI_HOST.get("win") is None:
            time.sleep(0.1)
        appeared = UI_HOST.get("win") is not None
        time.sleep(0.4)
        close_settings_window()
        time.sleep(0.3)
        errors = list(UI_ERRORS)
        ok = appeared and not errors
        detail = "PASS" if ok else ("FAIL window=%s errors=%s" % (appeared, errors[:3]))
        output.write_text(ident_line() + "\n" + f"reme-helper ui-check: {detail}\n", encoding="utf-8")
        return 0 if ok else 1
    except Exception as exc:  # noqa: BLE001 - reported through the log file
        output.write_text(ident_line() + "\n" + f"reme-helper ui-check: FAIL {type(exc).__name__}: {exc}\n", encoding="utf-8")
        return 1


# 互斥体名**显式传入**，不吃模板默认的 `Local\<app_id>-single-instance`：
#   ① 历史行为：自首个版本起就叫 `reme-helper-tray`，不带版本号——升级期间新旧版本
#      必须互斥，否则会出现两个托盘抢同一份配置；
#   ② 改名等于换一个内核对象（`reme-helper-tray` 与 `Local\reme-helper-single-instance`
#      互不相斥），会让「升级期间新旧版本互斥」的既有保护失效；
#   ③ **必须带 `Local\` 前缀**（2.2.0 起 `mutex_name_ok()` 的硬判据）。历史名是裸名，
#      裸名按 Win32 语义落在会话命名空间里，`Local\<同名>` 指的就是**同一个内核对象**
#      （已实测：持有裸名时对 `Local\` 前缀名调用 CreateMutexW 同样返回 183），
#      所以补前缀是**显式化**而不是改名——①②两条保护原样保留。
#   ④ 前缀之后不得再有第二个反斜杠。
# 若还留裸名：2.2.0 的守卫会判其非法并**放行**（D3.2 失败方向），单实例保护会静默消失——
# 这正是构建期 `--smoke` 探针要打红的东西（D3.3）。
SINGLE_INSTANCE_NAME = "Local\\" + APP_ID + "-tray"


def warn_duplicate_instance() -> None:
    """重复启动时的提示：托盘里已经有一个在跑，这里只提示、不执行任何动作。

    提示框 6 秒后自动关掉——开机自启撞上手动启动时没人会去点「确定」。
    """
    message = t("ReMe 助手已在运行：请使用托盘里的那个实例（本次启动已忽略）。")
    log(message)
    try:
        window = tk.Tk()
        window.withdraw()
        window.after(6000, window.destroy)
        try:
            _raw_messagebox.showinfo(t(APP_NAME), message)
        except Exception:  # noqa: BLE001 - 自动关闭时 showinfo 会抛，属预期
            pass
        window.destroy()
    except Exception:  # noqa: BLE001 - 提示失败不该影响退出
        pass


def utf8_diag_streams() -> None:
    """把诊断参数的 stdout/stderr 固定成 UTF-8。

    这些参数的意义就是让脚本与 CI **读到结论**，而结论是中文的。stdout 被重定向时
    Python 用 locale 默认编码（这台机器是 cp936）写出去，读的人只会看到乱码——
    测试套件在 CI 上踩的是同一个坑（见 tests/conftest.py）。冻结的 noconsole 态下
    stream 是 None，reconfigure 会抛，所以整段包住。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 - noconsole 冻结态没有 stream，不是错误
            pass


# NIM_ADD 的结果。注册失败时应用会陷入「活着但碰不到」的状态 —— 用户点哪里都没反应，
# 而日志一片安静，所以必须主动告诉他（见 warn_tray_registration_failed）。
TRAY_ADD_STATE: dict = {"result": None, "error": 0, "attempts": 0}

# Explorer normally accepts the first NIM_ADD. After an old owner window disappears it can retain
# a stale notification-area record for an unpredictable interval (measured elsewhere from seconds
# to minutes), and pystray 0.19.5 makes exactly one attempt and discards the return value. Keep the
# quick retries dense, then back off while Explorer finishes cleaning its private state.
TRAY_RECOVERY_DELAYS = (0.5, 1.0, 2.0, 4.0, 8.0) + (15.0,) * 20
TRAY_RECOVERY_WARN_AFTER = 3
# 重试到这个次数仍失败就换身份：从传统 uID 换成固定 GUID。
# 依据是实测 A/B：外壳拒绝 uID 身份的那段时间里，同一秒、同一进程里 GUID 身份能注册成功。
TRAY_IDENTITY_SWITCH_AFTER = 4
TRAY_UID = 1
TRAY_IDENTITY_GUID = "0f0a6d2c-6c1f-4d63-9a2e-1f0b8c34a7d1"
# mode: "uid" = 传统身份（非零 uID）；"guid" = NIF_GUID 身份（反复被拒后切换）。
TRAY_IDENTITY: dict = {"mode": "uid"}
# 弹框每次进程只弹一次（重试循环本身也只 warn 一次，这里再兜一层）。
TRAY_WARNED: dict = {"done": False}


def tray_guid_struct(win32_module):
    """把固定的 GUID 文本转成外壳要的那个内嵌结构体。"""
    import uuid

    raw = uuid.UUID(TRAY_IDENTITY_GUID).bytes_le
    guid = win32_module.NOTIFYICONDATAW.GUID()
    guid.Data1 = int.from_bytes(raw[0:4], "little")
    guid.Data2 = int.from_bytes(raw[4:6], "little")
    guid.Data3 = int.from_bytes(raw[6:8], "little")
    for index, value in enumerate(raw[8:16]):
        guid.Data4[index] = value
    return guid


def install_tray_identity() -> None:
    """让托盘注册带上规范身份：非零 uID，或切换后的固定 GUID。

    为什么必须自己发这条消息：pystray 的 win32 后端在 `_message` 里传 `hID=id(self)`，而
    `NOTIFYICONDATAW` 的字段名是 `uID` —— ctypes 对未知关键字只当普通属性存下，于是这个
    参数被**静默忽略**：实际发出去的 uID 一直是 0，也没有 GUID（实测字段表里根本没有 hID）。
    按文档 uID 应当非零，否则就得用 NIF_GUID，这里把身份改成规范写法。

    只改身份字段，其余参数（hWnd / hIcon / szTip / 回调消息）原样透传。**不要**顺手去「修好」
    `uTimeoutOrVersion` 的字段名：它现在同样被忽略，等于从未调用 NIM_SETVERSION，回调仍是传统
    语义（lParam 直接是鼠标消息），我们的点击处理依赖这一点；改成 V4 会让 `_on_notify` 收到的
    参数含义变化，点击会失灵。
    """
    try:
        import ctypes

        import pystray._win32 as backend
    except Exception as exc:  # noqa: BLE001 - 非 win32 后端就不装
        log(f"tray identity: unavailable ({type(exc).__name__}: {exc})")
        return
    win32_module = backend.win32
    current = backend.Icon._message
    if getattr(current, "_reme_identity", False):
        return

    def message(self, code, flags, **kwargs):
        kwargs.pop("hID", None)      # 现状里这个字段名是错的，显式丢掉，别再让它误导
        if TRAY_IDENTITY["mode"] == "guid":
            flags |= win32_module.NIF_GUID
            kwargs.setdefault("guidItem", tray_guid_struct(win32_module))
            uid = 0
        else:
            uid = int(TRAY_UID)
        return win32_module.Shell_NotifyIcon(code, win32_module.NOTIFYICONDATAW(
            cbSize=ctypes.sizeof(win32_module.NOTIFYICONDATAW),
            hWnd=self._hwnd,
            uID=uid,
            uFlags=flags,
            **kwargs))

    message._reme_identity = True
    backend.Icon._message = message
    log(f"tray identity: installed (uid={TRAY_UID}, guid fallback {TRAY_IDENTITY_GUID})")


def install_unique_tray_uid() -> None:
    """**已证伪的假设，保留在代码里作为记录 —— 不要调用它。**

    假设：pystray 把 `hID = id(self)` 写死（`_win32.py:340`），而 `id()` 确定 ⇒
    每次运行的 hID 相同 ⇒ 外壳按 (路径, hID) 缓存的那条记录会与第二次注册相撞。

    实测结果（同一路径连跑四次，每次都正常 `--quit`）：

        run 1: NIM_ADD -> 1     run 2: -> 0     run 3: -> 0     run 4: -> 0

    **与修复前一模一样。** 换用「每次运行都不同」的 hID 完全没有改变行为，所以
    缓存键**不是** (路径, uID)。假设作废，函数不再被调用。

    把 `win32.NOTIFYICONDATAW` 换成普通函数会让
    `ctypes.sizeof()` 抛 `TypeError: this type has no size`，`setup()` 于是在
    `visible = True` 里炸掉 —— 表现是"进程在跑、图标从未出现"，比原 bug 更难查。
    必须子类化结构体（保留布局与 sizeof），而不是替换它。

    目前已知的全部事实：失败时 `GetLastError` = `0x80004005` (E_FAIL)，即外壳给的
    是一句无具体原因的失败；**每次新路径的第一次注册成功、之后必失败**（两条路径、
    八次运行，无一例外）。在拿到比 E_FAIL 更具体的原因之前，不再猜。
    """
    raise NotImplementedError("disproven - see the docstring")


def recover_tray_registration(icon, delays=TRAY_RECOVERY_DELAYS,
                              wait=None, warn=None) -> bool:
    """Retry a failed initial NIM_ADD while Explorer clears stale tray state.

    pystray already handles the native ``TaskbarCreated`` recovery message by calling ``_show``.
    Calling that same backend operation here covers the other observable case: Explorer is alive,
    but transiently refuses the initial registration with ``E_FAIL`` and sends no later broadcast.
    The loop is finite, aborts with normal application shutdown, and never runs for a healthy icon.

    ``wait`` and ``warn`` are seams for the focused test; production uses STOP_EVENT and the dialog.
    """
    if TRAY_ADD_STATE.get("result") is not False:
        return bool(TRAY_ADD_STATE.get("result"))
    wait = wait or STOP_EVENT.wait
    warn = warn or warn_tray_registration_failed
    warned = False
    for retry_number, delay in enumerate(delays, start=1):
        if wait(delay):
            log("tray: registration recovery stopped during shutdown")
            return False
        if TRAY_ADD_STATE.get("result") is True:
            return True
        if retry_number >= TRAY_IDENTITY_SWITCH_AFTER and TRAY_IDENTITY["mode"] != "guid":
            TRAY_IDENTITY["mode"] = "guid"
            log("tray: switching to GUID identity after repeated refusals")
        log(f"tray: registration retry {retry_number} after {delay:.1f}s")
        try:
            # Windows pystray's TaskbarCreated handler invokes this exact operation. It is private,
            # but keeping it here avoids replacing pystray's window procedure or structure layout.
            icon._show()
        except Exception as exc:  # noqa: BLE001 - a later retry may still work
            log(f"tray: registration retry {retry_number} raised {type(exc).__name__}: {exc}")
        if TRAY_ADD_STATE.get("result") is True:
            log(f"tray: registration recovered on retry {retry_number}")
            return True
        if not warned and retry_number >= TRAY_RECOVERY_WARN_AFTER:
            warned = True
            warn(int(TRAY_ADD_STATE.get("error") or 0))
    if not warned:
        warn(int(TRAY_ADD_STATE.get("error") or 0))
    log(f"tray: registration recovery exhausted after {len(delays)} retries")
    return False


def install_tray_trace() -> None:
    """把托盘的每一次通知写进日志。

    为什么需要：托盘「点了没反应」有两种**从外面看一模一样**的原因 ——

      ① 外壳根本没把点击投递给本进程。最典型的是点在了**残留的幽灵图标**上：那个进程
         早就没了，图标却还留在通知区里（Windows 10 的图标缓存 `IconStreams` 会留住
         它），直到鼠标划过才可能被清掉。
      ② 点击到了，但菜单没弹出来。pystray 弹菜单前必须先 `SetForegroundWindow`
         （win32 后端 `_on_notify`），而 Windows 的前台锁定会让它失败；失败时
         `TrackPopupMenuEx` 立刻返回 0，表现为「右键毫无反应」。

    区分这两者只能靠**到达即记录**。日志量可忽略：一次用户交互一行。
    只包 win32 后端，且可重入（装两次不会套两层）。
    """
    try:
        import pystray._win32 as backend
    except Exception as exc:  # noqa: BLE001 - 非 win32 后端就不装
        log(f"tray trace: unavailable ({type(exc).__name__}: {exc})")
        return
    original = backend.Icon._on_notify
    if getattr(original, "_reme_traced", False):
        return
    kinds = {0x0202: "left-click", 0x0205: "right-click",
             0x0400: "NIN_SELECT", 0x0401: "NIN_KEYSELECT"}

    def traced(self, wparam, lparam):
        try:
            menu = "ok" if self._menu_handle else "MISSING"
        except Exception:  # noqa: BLE001
            menu = "?"
        log(f"tray notify: lparam=0x{lparam:X} ({kinds.get(lparam, 'other')}) menu={menu}")
        result = original(self, wparam, lparam)
        try:
            import ctypes
            fg = int(ctypes.windll.user32.GetForegroundWindow() or 0)
            ours = int(getattr(self, "_hwnd", 0) or 0)
            log(f"tray notify: handled; foreground=0x{fg:X} tray=0x{ours:X} "
                f"{'ok' if fg == ours else 'NOT-FOREGROUND (menu would fail)'}")
        except Exception:  # noqa: BLE001
            pass
        return result

    traced._reme_traced = True
    backend.Icon._on_notify = traced

    # 另一半：**`Shell_NotifyIcon` 的返回值被 pystray 丢掉了**（它的 `_message` 只调用、
    # 不看结果）。于是 NIM_ADD 失败时没有任何异常：窗口照建、注入消息照样能弹出菜单，
    # 但外壳里根本没有这个图标 —— 真实点击无处可去，日志也一片安静。
    # 包住那个 Win32 函数，把每次调用的结果写下来。
    try:
        win32 = backend.win32
        original_notify = win32.Shell_NotifyIcon
        codes = {0: "NIM_ADD", 1: "NIM_MODIFY", 2: "NIM_DELETE",
                 3: "NIM_SETFOCUS", 4: "NIM_SETVERSION"}

        state = {"added": False}

        def traced_notify(code, data):
            result = original_notify(code, data)
            # 必须**紧跟着**读 GetLastError：中间任何一次 Win32 调用（哪怕 log 的文件 I/O）
            # 都会把它冲掉。
            error = 0
            if not result:
                try:
                    import ctypes as _ctypes
                    error = int(_ctypes.windll.kernel32.GetLastError())
                except Exception:  # noqa: BLE001
                    error = -1
            if code == 0:                                   # NIM_ADD
                already_added = state["added"]
                TRAY_ADD_STATE["attempts"] = int(TRAY_ADD_STATE.get("attempts") or 0) + 1
                if result:
                    state["added"] = True
                    TRAY_ADD_STATE.update(result=True, error=0)
                    log(f"tray: Shell_NotifyIcon(NIM_ADD) -> {result}")
                elif already_added:
                    # TaskbarCreated may arrive while the existing icon is still healthy. pystray
                    # issues another NIM_ADD; Explorer rejects the duplicate, but the old icon was
                    # not removed. Do not turn a healthy registration into a false alarm.
                    log(f"tray: Shell_NotifyIcon(NIM_ADD) -> 0 "
                        f"(GetLastError={error}); duplicate add refused, existing icon kept")
                else:
                    TRAY_ADD_STATE.update(result=False, error=error)
                    log(f"tray: Shell_NotifyIcon(NIM_ADD) -> {result}"
                        f"   <-- FAILED (GetLastError={error}), no icon in the tray:"
                        " real clicks cannot reach us")
            elif code == 2:                                 # NIM_DELETE
                state["added"] = False
                log(f"tray: Shell_NotifyIcon(NIM_DELETE) -> {result}")
            elif not result and state["added"]:
                # 注册成功之后的失败才是真问题。首次显示前的那一次 NIM_MODIFY 失败是
                # **pystray 自己的前奏**（`_base.visible` setter：`_icon_valid` 为假时先
                # `_update_icon()` 再 `_show()`），此时外壳里还没有这条记录，失败是必然的，
                # 不该记成故障 —— 否则每次启动都有一行吓人的假警报。
                import traceback
                frames = traceback.extract_stack()[:-1][-3:]
                where = " <- ".join(f"{f.name}:{f.lineno}" for f in reversed(frames))
                log(f"tray: Shell_NotifyIcon({codes.get(code, code)}) -> 0 "
                    f"(GetLastError={error}) FAILED from {where}")
            return result

        traced_notify._reme_traced = True
        win32.Shell_NotifyIcon = traced_notify
        log("tray trace: Shell_NotifyIcon instrumented")
    except Exception as exc:  # noqa: BLE001
        log(f"tray trace: Shell_NotifyIcon not instrumented ({type(exc).__name__}: {exc})")

    log("tray trace installed")


class TrayStartupError(RuntimeError):
    """托盘窗口创建在重试后仍失败（典型：受限终端/沙箱/远程会话里 PermissionError）。"""


def _run_tray_with_retry(make_icon, setup, attempts=3, delays=(1.0, 2.0)):
    """建托盘窗口并进入消息循环；失败时换一个**新** Icon 重试。

    pystray 的窗口创建失败后旧对象不能复用；最后一次异常包成 ``TrayStartupError``，
    由调用方转成给用户看的可读提示（而不是把 traceback 甩给用户）。
    """
    last = None
    for attempt in range(1, attempts + 1):
        icon = make_icon()
        try:
            icon.run(setup=setup)
            return
        except Exception as exc:  # noqa: BLE001 - 逐次记录后重试，最后一次转可读错误
            last = exc
            try:
                log("tray: run failed (attempt %d/%d): %r" % (attempt, attempts, exc))
            except Exception:
                pass
            if attempt < attempts:
                time.sleep(delays[min(attempt - 1, len(delays) - 1)])
    raise TrayStartupError(last)


def _startup_failure_text(exc, detail):
    """把启动异常翻成用户能照着做的提示（含 traceback 尾部供维护者定位）。"""
    if isinstance(exc, TrayStartupError):
        lines = [
            t("无法创建系统托盘图标（拒绝访问）。"),
            "",
            t("常见原因：程序从受限终端/沙箱/远程会话启动，或系统托盘暂不可用。"),
            t("请从 Windows 文件资源管理器直接双击本程序启动；"),
            t("若仍失败，请重启资源管理器或电脑后重试。"),
        ]
    else:
        lines = [t("程序启动失败：") + str(exc)]
    if LOG_INIT_ERROR is not None:
        lines.extend(["", t("日志目录也不可写（可能被受限环境启动），本次没有写出日志文件。")])
    lines.extend(["", t("详细信息（可复制发给维护者）："), str(detail)[-1500:]])
    return "\n".join(lines)


def _write_startup_failure_log(text):
    """写崩溃日志：``<LOG_DIR>\\crash\\startup-<时间戳>-<随机>.log``（一件一文件，保留 10 份）。

    走模板标准件 temp_kit：首选 ``<LOG_DIR>\\crash\\``；**首选不可写时**兜底到
    ``%TEMP%\\<APP_ID>\\crash\\``（工具目录下，**不是** ``%TEMP%`` 根），并**打印警告**。
    兜底目录**显式排除在 sweep 之外**（证据不能删）。写失败绝不拦住退出。
    """
    try:
        return temp_kit.write_crash_log("startup", text, directory=LOG_DIR / "crash")
    except Exception:  # noqa: BLE001
        return None


def _message_box(text, title=None):
    """MessageBoxW 兜底；任何失败都静默（没有桌面/没有 user32 时不能反过来崩）。"""
    title = title or t("ReMe 助手 启动失败")
    if ctypes is None:
        return False
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
        return True
    except Exception:  # noqa: BLE001
        return False


def _show_startup_failure(exc, detail):
    """启动失败的可读提示：尽力写日志 + MessageBoxW + stderr；本身绝不能抛。"""
    text = _startup_failure_text(exc, detail)
    try:
        _write_startup_failure_log(text)
    except Exception:  # noqa: BLE001
        pass
    try:
        print(text, file=sys.stderr, flush=True)
    except Exception:  # noqa: BLE001
        pass
    # 无头入口（CI/构建/命令行诊断）不弹窗：那里没有用户可看，弹窗只会把流水线挂住。
    headless = {"--smoke", "--ui-check", "--release", "--lang-audit",
                "--make-icon", "--quit", "--check-helper-update", "--helper-update"}
    if not headless.intersection(sys.argv):
        try:
            _message_box(text)
        except Exception:  # noqa: BLE001
            pass


def main() -> int:
    global TRAY_ICON
    started = time.monotonic()
    enable_dpi_awareness()
    apply_theme()
    utf8_diag_streams()
    if "--make-icon" in sys.argv:
        try:
            tray_path, taskbar_path = write_app_icon()
            from template.icons.icons import make_state_icons
            states = make_state_icons(str(Path(__file__).resolve().parent.parent))
            print(f"icons written: tray={tray_path} ({', '.join(str(s) for s in ICON_SIZES)}); "
                  f"taskbar={taskbar_path} ({', '.join(str(s) for s in TASKBAR_ICON_SIZES)}); "
                  f"states={{{', '.join(f'{k}:{len(v)}' for k, v in states.items())}}}")
            return 0
        except Exception as exc:  # noqa: BLE001
            print(f"icon failed: {type(exc).__name__}: {exc}")
            return 1
    if "--smoke" in sys.argv:
        # 冻结环境里排障用：这些路径决定了诊断文件写到哪里，出问题时先看它们。
        print(f"app_dir={APP_DIR} run_dir={RUN_DIR} user_data_dir={USER_DATA_DIR}")
        print(f"diag_log_dir={DIAG_LOG_DIR} app_log_dir={LOG_DIR} frozen={getattr(sys, 'frozen', False)}")
        return smoke()
    if "--ui-check" in sys.argv:
        return ui_check()
    if "--release" in sys.argv:
        return release_check()
    if "--lang-audit" in sys.argv:
        return lang_audit()
    # --quit 必须在 acquire_single_instance() 之前处理：它的整个意义就是「有实例在跑时
    # 请那个实例退出」，走到下面只会变成 warn_duplicate_instance() 然后自己退出。
    if "--quit" in sys.argv:
        return request_quit()
    # 更新流程的无头孪生入口：与托盘那两个菜单项走**完全同一段代码**，只是不需要点菜单。
    # 没有它，自更新只能在源码态验证——而这台机器上合成输入完全不落地（同 --quit 的理由），
    # 菜单点不了；更要紧的是**发出去的那个 exe 才是要验的对象**，源码态验不到它。
    if "--check-helper-update" in sys.argv:
        ok, detail = check_helper_update(force=True)
        print(detail)
        return 0 if ok else 1
    if "--helper-update" in sys.argv:
        ok, detail = download_and_apply_helper_update()
        print(detail)
        if not ok:
            return 1
        # 更新器要等这个镜像名消失才能替换文件，所以这里必须真的退出。
        # 直接 os._exit：正常收尾会去动 Tk 解释器，而这里只是要立刻放手。
        sys.stdout.flush()
        time.sleep(1.5)
        os._exit(0)
    if not acquire_single_instance(APP_ID, mutex_name=SINGLE_INSTANCE_NAME, log=log):
        # 第二个实例：不弹任何模态框，只写 show.request 请常驻实例把设置页带到前台，
        # 然后静默退出（1.2.14；用户从 release 目录双击时不再看到「已在运行」的报错感）。
        return request_show_existing()
    # 判据·启动自证（§4.1.38 的**唯一正本样例**，勿自创变体）：启动标记 + 两行**解析后**的数据根/配置。
    # 位置：单实例守卫**通过之后**（走到这里才叫"本次启动成功"），且在 exe-delete-guard 持句柄之前
    # （保持"唯一合法窗口"那段注释的约束不被挪动）。
    # 为什么值得：`python -c` / heredoc 探针**不落盘**，源码扫描原理上覆盖不到；
    # 能定死归属的只有**产物自带的这几行**。
    log(f"startup {APP_NAME} v{VERSION} (pid {os.getpid()})")
    log("data root: %s" % USER_DATA_DIR)
    log("config   : %s" % CONFIG_PATH)
    # exe-delete-guard：活实例对自己的 exe 持一个不含 FILE_SHARE_DELETE 的句柄 ⇒ 删除/改名由**内核**拒绝。
    # 位置是**唯一合法窗口**，三面都有理由，挪哪边都错：
    #   * 必须在上面那批**无头 CLI 分支之后**——`--helper-update` 走 os._exit(0) 后要靠
    #     更新器**整目录替换 exe**，提前持句柄等于让那次更新自己把自己钉住；
    #   * 必须在**单实例守卫通过之后**——放前面的话，第二个实例会去持第一个实例的 exe 句柄，
    #     语义完全错位；
    #   * 必须在 pystray.Icon 构造**之前**——晚了就等于"窗口还没建"那段时间没有保护。
    # 句柄持有到进程结束（故意不 close）；拿不到只记日志放行（D3.2）；dev 态跳过。
    clear_stale_show_request(SHOW_REQUEST_PATH.parent, log=log)
    hold_exe_delete_guard(log=log)
    autostart.migrate_autostart(log=log)
    temp_kit.sweep(log=log)
    update_helper.sweep_stale_update_dirs(extra_dirs=[HELPER_UPDATE_STAGING])
    # 这两个是**快**的：本地健康探测与读配置。它们决定图标首帧和 setup() 里的
    # 「ReMe 启动后启动隧道」判断，所以留在同步路径上。
    refresh_service_state()
    seed_tunnels_wanted()
    # 托盘图标必须先立起来。refresh_tunnels() 已移进 monitor_loop 的第一轮（立即执行）：
    # 它要给每台 VM 起 ssh 并等探测结果，VM 不在线时实测 ≥20 秒。挡在这里的后果是
    # 启动后 20 多秒内**没有任何托盘图标**（详见 monitor_loop 的说明）。
    tray_icons.init()
    install_tray_identity()   # 身份参数：pystray 传的 hID 会被忽略，实际一直是 uID=0
    install_tray_trace()
    install_double_default_workaround()   # 双粗体（失败自动退化为单默认项，菜单不受影响）
    loops_started = {"done": False}

    def start_background_loops(icon):
        """后台循环只随**成功进入消息循环的那一个** Icon 启动（重试不重复起线程）。"""
        if loops_started["done"]:
            return
        loops_started["done"] = True
        threading.Thread(target=monitor_loop, daemon=True).start()
        threading.Thread(target=menu_refresh_loop, daemon=True).start()
        threading.Thread(target=quit_watch_loop, daemon=True).start()

    def make_tray_icon():
        global TRAY_ICON
        state = _tray_state_key(bool(STATE["healthy"]), any(TUNNEL_STATE.values()))
        icon = pystray.Icon(APP_ID, tray_icons.get(state), t(APP_NAME), build_menu())
        tray_icons.bind(icon, state)
        TRAY_ICON = icon
        log(f"tray: icon created (elapsed {time.monotonic() - started:.2f}s)")
        return icon

    def setup(icon):
        start_background_loops(icon)
        icon.visible = True
        # 这一行是「托盘图标真的注册进外壳了」的证据。启动路径上任何一处变慢，
        # 都能从它与上一行的时间差看出来（详见 monitor_loop 的说明）。
        log(f"tray: icon shown (elapsed {time.monotonic() - started:.2f}s)")
        # 图标没注册进外壳 ⇒ 用户碰不到这个程序。Explorer 清理残留记录的时间不稳定，
        # 后台有限重试；前三次仍失败才弹窗，避免一次几十毫秒的暂态就惊扰用户。
        if TRAY_ADD_STATE.get("result") is False:
            threading.Thread(target=recover_tray_registration, args=(icon,), daemon=True).start()
        threading.Thread(target=startup_helper_update_check, daemon=True).start()
        if CFG.get("start_on_launch") and not service_is_healthy():
            run_action(start_service)

    # install_unique_tray_uid() 已证伪，不再调用（见它的 docstring）
    # 托盘窗口创建可能被受限环境拒绝（ChangeWindowMessageFilterEx → WinError 5）：
    # 失败换新 Icon 重试；最终失败抛 TrayStartupError，由 __main__ 转成可读弹窗。
    TRAY_LOOP_ENDED.clear()
    try:
        _run_tray_with_retry(make_tray_icon, setup)
    finally:
        TRAY_LOOP_ENDED.set()
    # 正常情况走不到这里（run() 一直循环到退出）。真出现了，说明消息循环已经结束、
    # 进程却还活着 —— 那就是「图标还在、点什么都没反应」的另一种成因。
    log("tray: message loop ended")
    return 0


if __name__ == "__main__":
    try:
        exit_code = main()
    except Exception as exc:  # noqa: BLE001 - 启动失败必须给用户可读原因，而不是 traceback
        exit_code = 2
        detail = traceback.format_exc()
        try:
            log("fatal application error:\n" + detail)
        except Exception:  # noqa: BLE001 - 日志已兜底；这里也不能再抛
            pass
        _show_startup_failure(exc, detail)
    # Flush by hand, and do it before os._exit for a reason that is easy to miss:
    # os._exit skips the interpreter's normal finalization, so it does not flush
    # stdio. When stdout is a console that hardly matters - the buffer is line
    # buffered and already empty. When stdout is a *pipe* - which is what CI and
    # every build script give it - Python block-buffers and the whole thing dies
    # with the process. That silently swallowed the diagnostics of --smoke,
    # --release and --make-icon exactly where they were needed most.
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:  # noqa: BLE001 - flushing must never change the exit code
        pass
    # The settings and guide windows own Tk interpreters created on their own threads.
    # CPython's normal finalization would delete them from the main thread and abort with
    # "Tcl_AsyncDelete: async handler deleted by the wrong thread", so exit directly:
    # everything that must be persisted is already written before this point.
    os._exit(exit_code)
