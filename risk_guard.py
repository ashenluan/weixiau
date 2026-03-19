"""
风控守卫模块
============
集中管理所有降低封号风险的策略：
  1. 仿人延迟（阅读延迟 + 按字数估算打字延迟）
  2. 单用户冷却（同一人短时间内不重复触发）
  3. 全局频率限制（每小时/每天上限）
  4. 随机主动休眠（模拟人工离开，可响应 Ctrl+C）
  5. 回复内容随机化后缀
"""

import time
import random
import logging
from datetime import datetime, date
from collections import defaultdict

from config import (
    READ_DELAY_MIN, READ_DELAY_MAX,
    TYPING_CHARS_PER_SEC_MIN, TYPING_CHARS_PER_SEC_MAX, TYPING_DELAY_MAX_SEC,
    PER_USER_COOLDOWN_SEC,
    MAX_REPLIES_PER_HOUR, MAX_REPLIES_PER_DAY,
    RANDOM_BREAK_ENABLED, RANDOM_BREAK_PROBABILITY,
    RANDOM_BREAK_MIN_MIN, RANDOM_BREAK_MAX_MIN,
    REPLY_SUFFIX_ENABLED, REPLY_SUFFIXES,
)

logger = logging.getLogger("risk_guard")

# 主循环运行标志引用（由 main.py 注入，用于休眠中响应 Ctrl+C）
_running_ref: list[bool] = [True]


def set_running_ref(ref: list[bool]) -> None:
    """由 main.py 注入 _running 标志的可变引用，使休眠可被中断"""
    global _running_ref
    _running_ref = ref


class RiskGuard:
    """风控守卫，main.py 中实例化一个，全程使用。"""

    def __init__(self):
        # 单用户最近一次回复时间戳
        self._user_last_reply: dict[str, float] = {}

        # 小时级计数：{(date, hour): count}
        self._hourly_counts: dict[tuple, int] = defaultdict(int)

        # 日级计数：{date: count}
        self._daily_counts: dict[date, int] = defaultdict(int)

    # ── 1. 仿人延迟 ────────────────────────────────────────
    def human_like_delay(self, reply_text: str) -> None:
        """
        先随机阅读延迟，再按回复长度估算打字延迟。
        总体模拟：人看完消息 → 思考 → 打字 → 发送。
        """
        read_delay = random.uniform(READ_DELAY_MIN, READ_DELAY_MAX)
        logger.debug(f"阅读延迟 {read_delay:.1f}s")
        time.sleep(read_delay)

        char_count = len(reply_text)
        speed      = random.uniform(TYPING_CHARS_PER_SEC_MIN, TYPING_CHARS_PER_SEC_MAX)
        type_delay = min(char_count / speed, TYPING_DELAY_MAX_SEC)
        type_delay *= random.uniform(0.8, 1.2)
        logger.debug(f"打字延迟 {type_delay:.1f}s（{char_count}字 @ {speed:.1f}字/秒）")
        time.sleep(type_delay)

    # ── 2. 单用户冷却检查 ───────────────────────────────────
    def is_user_cooling_down(self, sender: str) -> bool:
        """返回 True 表示该用户仍在冷却期，本次消息跳过。"""
        last    = self._user_last_reply.get(sender, 0)
        elapsed = time.time() - last
        if elapsed < PER_USER_COOLDOWN_SEC:
            logger.info(f"[冷却] {sender} 距上次回复仅 {elapsed:.1f}s，跳过")
            return True
        return False

    def mark_replied(self, sender: str) -> None:
        """记录本次回复时间，供冷却检查使用"""
        self._user_last_reply[sender] = time.time()

    # ── 3. 全局频率限制 ─────────────────────────────────────
    def is_rate_limited(self) -> bool:
        """
        返回 True 表示已触达频率上限，本次跳过。
        每次调用时实时读取 config，方便测试动态修改。
        """
        import config as _cfg
        now      = datetime.now()
        key_hour = (now.date(), now.hour)
        key_day  = now.date()

        hourly = self._hourly_counts[key_hour]
        daily  = self._daily_counts[key_day]

        if hourly >= _cfg.MAX_REPLIES_PER_HOUR:
            logger.warning(f"[频率限制] 本小时已回复 {hourly} 条，达到上限 {_cfg.MAX_REPLIES_PER_HOUR}")
            return True
        if daily >= _cfg.MAX_REPLIES_PER_DAY:
            logger.warning(f"[频率限制] 今日已回复 {daily} 条，达到上限 {_cfg.MAX_REPLIES_PER_DAY}")
            return True
        return False

    def increment_count(self) -> None:
        """每次成功回复后调用，更新计数"""
        now = datetime.now()
        self._hourly_counts[(now.date(), now.hour)] += 1
        self._daily_counts[now.date()] += 1

    def get_stats(self) -> dict:
        """返回当前计数统计，用于日志打印"""
        now = datetime.now()
        return {
            "hourly": self._hourly_counts.get((now.date(), now.hour), 0),
            "daily":  self._daily_counts.get(now.date(), 0),
        }

    # ── 4. 随机主动休眠（可响应 Ctrl+C）────────────────────
    def maybe_take_break(self) -> None:
        """
        按概率随机触发休眠，模拟人工暂时离开电脑。
        改为分段 sleep，每秒检查一次 _running_ref，
        确保 Ctrl+C 能在 1 秒内生效，不再阻塞主线程。
        """
        if not RANDOM_BREAK_ENABLED:
            return
        if random.random() > RANDOM_BREAK_PROBABILITY:
            return

        minutes  = random.uniform(RANDOM_BREAK_MIN_MIN, RANDOM_BREAK_MAX_MIN)
        total_sec = int(minutes * 60)

        from datetime import timedelta
        wake_str = (datetime.now() + timedelta(seconds=total_sec)).strftime("%H:%M")

        logger.info(f"[随机休眠] 触发！暂停 {minutes:.1f} 分钟（预计 {wake_str} 恢复）")
        print(f"\n[风控] 随机休眠 {minutes:.1f} 分钟，预计 {wake_str} 恢复...\n")

        for _ in range(total_sec):
            if not _running_ref[0]:   # 收到退出信号则立即中断
                break
            time.sleep(1)

        print("[风控] 休眠结束，恢复监听\n")

    # ── 5. 回复内容随机化 ───────────────────────────────────
    @staticmethod
    def randomize_reply(reply_text: str) -> str:
        """随机在回复末尾附加一个结尾语，避免每次发送完全相同的内容。"""
        if not REPLY_SUFFIX_ENABLED:
            return reply_text
        suffix = random.choice(REPLY_SUFFIXES)
        return reply_text + suffix
