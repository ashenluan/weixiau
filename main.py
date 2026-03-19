"""
微信客服自动回复系统 — 主程序 v3.1
======================================
修复：
  - 群聊判断改为使用 wxauto msg_obj 属性，避免备注含"群"字的误判
  - 注入 _running_ref 给 risk_guard，使随机休眠可响应 Ctrl+C

依赖：wxauto（微信 PC 端 Python 自动化库）
运行前请先打开微信 PC 客户端并保持登录状态。

安装依赖：
    pip install wxauto openai
"""

import time
import sys
import signal
import logging
from datetime import datetime

# ── 日志配置 ────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("run.log", encoding="utf-8"),
    ],
)
log = logging.getLogger("main")

try:
    from wxauto import WeChat
except ImportError:
    log.error("未找到 wxauto 库，请先执行: pip install wxauto")
    sys.exit(1)

import config
from engine import match_reply, set_ai_client
from logger import log_reply
from risk_guard import RiskGuard, set_running_ref
from ai_client import AIClient

from config import (
    POLLING_INTERVAL_SEC,
    LISTEN_CONTACTS,
    LISTEN_GROUP,
    LISTEN_GROUP_NAMES,
    GROUP_REPLY_AT_ONLY,
    WORK_TIME_ENABLED,
    WORK_TIME_START,
    WORK_TIME_END,
    OFFLINE_MESSAGE,
    BLACKLIST,
    MAX_REPLIES_PER_HOUR,
    MAX_REPLIES_PER_DAY,
)


# ─────────────────────────────────────────────────
#  工具函数
# ─────────────────────────────────────────────────

def _in_work_time() -> bool:
    if not WORK_TIME_ENABLED:
        return True
    now = datetime.now().strftime("%H:%M")
    return WORK_TIME_START <= now <= WORK_TIME_END


def _is_group_chat(msg_obj, sender: str) -> bool:
    """
    判断是否为群聊消息。
    优先使用 wxauto 提供的 chat_type 属性；
    若不可用则回退到检查 sender 是否在 LISTEN_GROUP_NAMES 中，
    彻底避免"备注名含'群'字"的误判。
    """
    # wxauto 部分版本在消息对象上暴露 chat_type
    chat_type = getattr(msg_obj, "chat_type", None)
    if chat_type is not None:
        return str(chat_type).lower() in ("group", "chatroom", "2")

    # 回退方案：只有明确在群聊名单里才认为是群聊
    if LISTEN_GROUP and LISTEN_GROUP_NAMES:
        return sender in LISTEN_GROUP_NAMES

    return False


def _should_listen(sender: str, is_group: bool) -> bool:
    if sender in BLACKLIST:
        return False
    if is_group:
        if not LISTEN_GROUP:
            return False
        if LISTEN_GROUP_NAMES and sender not in LISTEN_GROUP_NAMES:
            return False
        return True
    if LISTEN_CONTACTS and sender not in LISTEN_CONTACTS:
        return False
    return True


def _print_status(guard: RiskGuard):
    stats = guard.get_stats()
    ts = datetime.now().strftime("%H:%M:%S")
    print(
        f"[{ts}] 状态 | "
        f"本小时已回复 {stats['hourly']}/{MAX_REPLIES_PER_HOUR} 条 | "
        f"今日已回复 {stats['daily']}/{MAX_REPLIES_PER_DAY} 条"
    )


# ─────────────────────────────────────────────────
#  Graceful Shutdown
# ─────────────────────────────────────────────────
# 使用可变列表作为引用，方便注入到 risk_guard
_running = [True]


def _handle_signal(sig, frame):
    log.info("收到中断信号，正在安全退出...")
    _running[0] = False


signal.signal(signal.SIGINT,  _handle_signal)
signal.signal(signal.SIGTERM, _handle_signal)


# ─────────────────────────────────────────────────
#  主循环
# ─────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  微信客服自动回复系统 v3.1（含 AI 智能回复）  —  启动中...")
    print("=" * 60)
    print(f"  工作时间：{WORK_TIME_START}–{WORK_TIME_END}  |  "
          f"频率上限：{MAX_REPLIES_PER_HOUR}/小时  {MAX_REPLIES_PER_DAY}/天")
    print("=" * 60)

    try:
        wx = WeChat()
    except Exception as e:
        log.error(f"无法连接微信客户端：{e}")
        log.error("请确认：① 微信 PC 客户端已打开  ② 已登录账号")
        sys.exit(1)

    log.info(f"成功连接微信，账号：{getattr(wx, 'nickname', '未知')}")

    # ── 初始化 AI 客户端 ────────────────────────────────────
    ai_client = AIClient(config)
    set_ai_client(ai_client)

    # ── 注入 _running 引用给 risk_guard（使随机休眠可响应 Ctrl+C）
    set_running_ref(_running)

    guard = RiskGuard()
    log.info("系统运行中，按 Ctrl+C 安全退出")

    # 注册监听列表
    listen_list = LISTEN_CONTACTS.copy()
    if LISTEN_GROUP and LISTEN_GROUP_NAMES:
        listen_list.extend(LISTEN_GROUP_NAMES)

    if listen_list:
        for name in listen_list:
            try:
                wx.AddListenChat(who=name, savepic=False)
            except Exception as ex:
                log.warning(f"添加监听失败 [{name}]：{ex}")
    else:
        log.info("未指定监听联系人，将处理所有新私聊消息")

    log.info(f"当前状态：{'工作时间内' if _in_work_time() else '非工作时间'}")

    _poll_count = 0

    while _running[0]:
        try:
            msgs = wx.GetListenMessage()

            for sender, msg_list in msgs.items():
                # 修复：传入 msg_list[0] 作为代表性消息对象，用于可靠判断群聊
                first_msg  = msg_list[0] if msg_list else None
                is_group   = _is_group_chat(first_msg, sender) if first_msg else False

                if not _should_listen(sender, is_group):
                    continue

                # 全局频率限制
                if guard.is_rate_limited():
                    log.warning("已达频率上限，跳过本轮所有消息")
                    break

                in_work_now = _in_work_time()

                for msg_obj in msg_list:
                    msg_type    = getattr(msg_obj, "type", "")
                    msg_content = getattr(msg_obj, "content", "")
                    msg_sender  = getattr(msg_obj, "sender", sender)

                    # 只处理文字消息
                    if (msg_type not in ("friend", "self", "")
                            and "text" not in str(msg_type).lower()):
                        continue
                    # 忽略自己发出的消息
                    if msg_sender == "Self" or msg_type == "self":
                        continue
                    # 群聊仅在 @ 时响应
                    if is_group and GROUP_REPLY_AT_ONLY:
                        if "@" not in msg_content:
                            continue

                    # 单用户冷却
                    if guard.is_user_cooling_down(sender):
                        continue

                    # 非工作时间
                    if not in_work_now:
                        guard.human_like_delay(OFFLINE_MESSAGE)
                        final_msg = RiskGuard.randomize_reply(OFFLINE_MESSAGE)
                        wx.SendMsg(final_msg, who=sender)
                        guard.mark_replied(sender)
                        guard.increment_count()
                        log.info(f"[非工作时间] -> {sender}")
                        log_reply(sender, msg_content, final_msg, "非工作时间", False)
                        continue

                    # 匹配规则 & AI
                    t0 = time.time()
                    reply_text, category = match_reply(msg_sender or sender, msg_content)
                    elapsed_ms = int((time.time() - t0) * 1000)

                    # 仿人延迟
                    guard.human_like_delay(reply_text)

                    # 内容随机化
                    final_reply = RiskGuard.randomize_reply(reply_text)

                    # 发送回复
                    wx.SendMsg(final_reply, who=sender)
                    guard.mark_replied(sender)
                    guard.increment_count()

                    log.info(f"[{category}] {sender} -> 已回复（{len(final_reply)}字，{elapsed_ms}ms）")
                    log_reply(
                        sender, msg_content, final_reply, category, True,
                        elapsed_ms if category == "AI生成" else 0
                    )

        except Exception as e:
            log.error(f"轮询异常：{e}", exc_info=True)

        # 随机主动休眠（可响应 Ctrl+C）
        guard.maybe_take_break()

        # 每 30 轮打印一次状态
        _poll_count += 1
        if _poll_count % 30 == 0:
            _print_status(guard)

        time.sleep(POLLING_INTERVAL_SEC)

    log.info("自动回复系统已安全退出。")


if __name__ == "__main__":
    main()
