"""
日志记录模块
============
将每次自动回复记录到 CSV 文件，便于后续统计分析。

优化：
  - 模块级持久化文件句柄，避免每次写入都开关文件
  - 新增 unknown_log 专项收集未识别消息，驱动规则迭代
"""

import csv
import os
import atexit
from datetime import datetime
from config import LOG_FILE

# ── 回复日志（持久化句柄）────────────────────────────────
_REPLY_HEADERS  = ["时间", "发送方", "收到消息", "回复内容", "命中分类", "是否工作时间", "耗时(ms)"]
_UNKNOWN_LOG    = "unknown_log.csv"
_UNKNOWN_HEADERS = ["时间", "发送方", "消息内容"]

_reply_fh   = None
_reply_writer = None
_unknown_fh   = None
_unknown_writer = None


def _open_log_files():
    """模块加载时打开文件句柄，程序退出时自动关闭。"""
    global _reply_fh, _reply_writer, _unknown_fh, _unknown_writer

    reply_need_header   = not os.path.exists(LOG_FILE)
    unknown_need_header = not os.path.exists(_UNKNOWN_LOG)

    _reply_fh     = open(LOG_FILE,      "a", encoding="utf-8-sig", newline="")
    _reply_writer = csv.writer(_reply_fh)
    if reply_need_header:
        _reply_writer.writerow(_REPLY_HEADERS)

    _unknown_fh     = open(_UNKNOWN_LOG,  "a", encoding="utf-8-sig", newline="")
    _unknown_writer = csv.writer(_unknown_fh)
    if unknown_need_header:
        _unknown_writer.writerow(_UNKNOWN_HEADERS)


def _close_log_files():
    """程序退出时刷新并关闭文件句柄。"""
    if _reply_fh:
        _reply_fh.flush()
        _reply_fh.close()
    if _unknown_fh:
        _unknown_fh.flush()
        _unknown_fh.close()


# 模块加载时自动初始化，退出时自动清理
_open_log_files()
atexit.register(_close_log_files)


def log_reply(sender: str, received: str, replied: str,
              category: str, in_work_time: bool, elapsed_ms: int = 0):
    """
    写入一条回复记录。

    参数:
        elapsed_ms - 本次回复耗时（毫秒），主要用于 AI 生成回复
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _reply_writer.writerow([
        now,
        sender,
        received[:200],
        replied[:200],
        category,
        "是" if in_work_time else "否",
        elapsed_ms if elapsed_ms > 0 else "",
    ])
    _reply_fh.flush()   # 每条立即刷盘，确保数据不丢失

    # 未识别消息同步写入专项日志
    if category in ("未识别", "转人工（自动升级）"):
        log_unknown(sender, received)


def log_unknown(sender: str, message: str):
    """
    将未被规则/AI 识别的消息写入 unknown_log.csv。
    用于事后分析，驱动规则库补充迭代。
    """
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _unknown_writer.writerow([now, sender, message[:300]])
    _unknown_fh.flush()
