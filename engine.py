"""
触发词匹配引擎 + AI 智能回复层
==========================
流程：关键词规则 → AI 生成回复 → 兜底回复
"""

from reply_rules import REPLY_RULES, DEFAULT_REPLY, ESCALATE_REPLY
from config import MAX_UNKNOWN_HINTS

# 记录每位用户连续未识别次数
_unknown_counts: dict[str, int] = {}

# AI 客户端（由 main.py 在启动时注入）
_ai_client = None

# 规则预排序缓存：模块加载时排序一次，全程复用，避免每次调用重复排序
_sorted_rules = sorted(REPLY_RULES, key=lambda r: r["priority"], reverse=True)


def set_ai_client(ai_client_obj):
    """由 main.py 启动时调用，注入 AI 客户端"""
    global _ai_client
    _ai_client = ai_client_obj


def _normalize(text: str) -> str:
    """统一转小写、去除全角空格"""
    return text.lower().replace("　", " ").strip()


def match_reply(sender: str, message: str) -> tuple[str, str]:
    """
    参数:
        sender  - 消息发送方昵称（用于跟踪未识别计数）
        message - 消息正文

    返回:
        (回复内容, 命中规则分类)

    匹配顺序：
        1. 关键词规则（优先、快速、成本低）
        2. AI 生成回复（灵活、成本高）
        3. 兜底回复（失败保障）
    """
    norm_msg = _normalize(message)

    # ────────────────────────────────────────────────────────
    # ① 关键词规则匹配（优先）
    # ────────────────────────────────────────────────────────
    for rule in _sorted_rules:
        for kw in rule["keywords"]:
            kw_norm = _normalize(kw)
            if rule["match"] == "exact":
                hit = (norm_msg == kw_norm)
            else:
                hit = (kw_norm in norm_msg)

            if hit:
                _unknown_counts[sender] = 0   # 命中后重置未识别计数
                return rule["reply"], rule["category"]

    # ────────────────────────────────────────────────────────
    # ② AI 智能回复（规则未命中时尝试）
    # ────────────────────────────────────────────────────────
    if _ai_client:
        ai_reply = _ai_client.ask(sender, message)
        if ai_reply:
            _unknown_counts[sender] = 0   # AI 命中也重置计数
            return ai_reply, "AI生成"

    # ────────────────────────────────────────────────────────
    # ③ 兜底回复（规则+AI都未命中）
    # ────────────────────────────────────────────────────────
    _unknown_counts[sender] = _unknown_counts.get(sender, 0) + 1

    if _unknown_counts[sender] >= MAX_UNKNOWN_HINTS:
        _unknown_counts[sender] = 0
        return ESCALATE_REPLY, "转人工（自动升级）"

    return DEFAULT_REPLY, "未识别"


def reset_unknown_count(sender: str) -> None:
    """人工接管后重置计数"""
    _unknown_counts.pop(sender, None)

