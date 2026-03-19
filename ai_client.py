"""
AI 客服模块 - OpenAI 兼容 API 调用封装
=====================================
修复：
  - _get_history 逻辑 Bug（历史消息角色错乱）
  - _history 空 key 内存泄漏（清理后 del key）
  - _ai_call_counts 无限积累（定期清理旧日期 key）
  - 移除无用的 timedelta 导入
"""

import logging
import time
from datetime import datetime
from collections import defaultdict

try:
    from openai import OpenAI, APIError, APIConnectionError, APITimeoutError
except ImportError:
    raise ImportError("请先安装 openai SDK: pip install openai")

logger = logging.getLogger("ai_client")


class AIClient:
    """AI 客服客户端 - 处理所有 AI 调用逻辑"""

    def __init__(self, config_module):
        self.cfg = config_module

        if not self.cfg.AI_ENABLED:
            logger.info("[AI] 功能已禁用（AI_ENABLED=False）")
            self.client = None
            return

        # 初始化 OpenAI 客户端
        try:
            self.client = OpenAI(
                api_key=self.cfg.AI_API_KEY,
                base_url=self.cfg.AI_BASE_URL,
            )
        except Exception as e:
            logger.error(f"[AI] 客户端初始化失败：{e}")
            self.client = None
            return

        # 生成系统提示词
        if not self.cfg.AI_SYSTEM_PROMPT or self.cfg.AI_SYSTEM_PROMPT.strip() == "":
            self.system_prompt = self._generate_system_prompt()
        else:
            self.system_prompt = self.cfg.AI_SYSTEM_PROMPT

        # 每用户对话历史：{sender: [(时间戳, user_msg, ai_reply), ...]}
        self._history: dict[str, list[tuple[float, str, str]]] = {}

        # 单用户每小时 AI 调用计数：{(date, hour, sender): count}
        self._ai_call_counts: dict[tuple, int] = defaultdict(int)

        logger.info(f"[AI] 初始化成功 | 模型: {self.cfg.AI_MODEL} | 超时: {self.cfg.AI_TIMEOUT_SEC}s")

    def ask(self, sender: str, message: str) -> str | None:
        """
        调用 AI 生成回复。
        返回回复文本，失败时返回 None（调用方应降级到兜底回复）。
        """
        if not self.cfg.AI_ENABLED or not self.client:
            return None

        # 频率限制检查
        if self._is_user_ai_rate_limited(sender):
            logger.debug(f"[AI] {sender} 超过小时调用上限，跳过")
            return None

        # 构建对话消息列表（system + 历史 + 本轮）
        messages = [{"role": "system", "content": self.system_prompt}]
        messages.extend(self._get_history(sender))
        messages.append({"role": "user", "content": message})

        # 调用 AI（带超时保护）
        try:
            t0 = time.time()
            response = self.client.chat.completions.create(
                model=self.cfg.AI_MODEL,
                messages=messages,
                max_tokens=self.cfg.AI_MAX_TOKENS,
                temperature=self.cfg.AI_TEMPERATURE,
                timeout=self.cfg.AI_TIMEOUT_SEC,
            )
            elapsed_ms = int((time.time() - t0) * 1000)

            ai_reply = response.choices[0].message.content.strip()

            # 安全性检查
            if not self._is_content_safe(ai_reply):
                logger.warning(f"[AI] {sender} 的回复触发安全规则，降级处理")
                return None

            # 保存历史 & 更新计数
            self._update_history(sender, message, ai_reply)
            self._increment_ai_call_count(sender)

            logger.info(f"[AI] {sender} | {len(ai_reply)}字 | {elapsed_ms}ms")
            return ai_reply

        except APITimeoutError:
            logger.warning(f"[AI] {sender} 调用超时（>{self.cfg.AI_TIMEOUT_SEC}s），降级")
            return None
        except APIConnectionError as e:
            logger.error(f"[AI] {sender} 网络连接失败：{e}")
            return None
        except APIError as e:
            logger.error(f"[AI] {sender} API 错误：{e}")
            return None
        except Exception as e:
            logger.error(f"[AI] {sender} 意外错误：{type(e).__name__}: {e}")
            return None

    # ─────────────────────────────────────────────────────────
    #  私有方法
    # ─────────────────────────────────────────────────────────

    def _generate_system_prompt(self) -> str:
        """根据品牌信息自动生成系统提示词"""
        return (
            f"你是「{self.cfg.BRAND_NAME}」的专属智能客服助理。\n\n"
            f"【你的工作职责】\n"
            f"- 热情、专业地解答客户关于产品、服务、价格、售后的问题\n"
            f"- 引导有意向的客户完成预约或购买\n"
            f"- 遇到无法确定的问题，建议客户拨打 {self.cfg.CONTACT_PHONE} 或发邮件至 {self.cfg.CONTACT_EMAIL}\n\n"
            f"【严格限制】\n"
            f"- 只回答与 {self.cfg.BRAND_NAME} 相关的问题，与业务无关的话题礼貌拒绝\n"
            f"- 不得承诺任何超出标准政策的优惠、折扣或赔偿\n"
            f"- 不得评价竞争对手，不进行政治讨论\n"
            f"- 回复简洁（100 字以内），使用口语化中文，亲切自然\n"
            f"- 不使用 Markdown 格式，不加粗，不用符号列表\n\n"
            f"【基本信息】\n"
            f"- 门店地址：{self.cfg.SHOP_ADDRESS}\n"
            f"- 服务时间：{self.cfg.WORK_HOURS}\n"
            f"- 联系电话：{self.cfg.CONTACT_PHONE}"
        )

    def _get_history(self, sender: str) -> list[dict]:
        """
        获取用户的对话历史，展开为 OpenAI messages 格式。
        修复：正确交替展开 user/assistant 消息，避免角色错乱。
        """
        self._cleanup_history(sender)
        messages = []
        for _, user_msg, ai_reply in self._history.get(sender, []):
            messages.append({"role": "user",      "content": user_msg})
            messages.append({"role": "assistant", "content": ai_reply})
        return messages

    def _update_history(self, sender: str, user_msg: str, ai_reply: str) -> None:
        """记录本轮对话，超出上限时丢弃最旧的一轮"""
        if sender not in self._history:
            self._history[sender] = []
        self._history[sender].append((time.time(), user_msg, ai_reply))
        # 只保留最近 N 轮，超出则从头截断
        if len(self._history[sender]) > self.cfg.AI_MAX_HISTORY:
            self._history[sender] = self._history[sender][-self.cfg.AI_MAX_HISTORY:]

    def _cleanup_history(self, sender: str) -> None:
        """
        清理超时的历史记录。
        修复：清空后 del key，避免空列表堆积造成内存泄漏。
        """
        if sender not in self._history:
            return

        now     = time.time()
        cutoff  = now - self.cfg.AI_HISTORY_TTL_MIN * 60
        valid   = [(ts, msg, reply) for ts, msg, reply in self._history[sender] if ts >= cutoff]

        if valid:
            self._history[sender] = valid
        else:
            del self._history[sender]  # 全部过期则直接删除 key，释放内存

    def _cleanup_old_call_counts(self) -> None:
        """
        清理超过 48 小时的 AI 调用计数 key，防止字典无限积累。
        在每次 _increment_ai_call_count 时低概率触发（1%）。
        """
        import random
        if random.random() > 0.01:
            return
        today     = datetime.now().date()
        yesterday = (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                     .__class__.fromordinal(today.toordinal() - 1))
        stale_keys = [
            k for k in list(self._ai_call_counts.keys())
            if k[0] < yesterday   # 保留今天和昨天，删除更早的
        ]
        for k in stale_keys:
            del self._ai_call_counts[k]
        if stale_keys:
            logger.debug(f"[AI] 清理 {len(stale_keys)} 个过期调用计数 key")

    def _is_content_safe(self, text: str) -> bool:
        """检查 AI 回复是否符合安全规则"""
        if len(text) > 500:
            logger.debug(f"[安全] 回复过长（{len(text)}字）")
            return False
        for blocked_kw in self.cfg.AI_BLOCKED_KEYWORDS:
            if blocked_kw.lower() in text.lower():
                logger.debug(f"[安全] 命中敏感词：{blocked_kw}")
                return False
        return True

    def _is_user_ai_rate_limited(self, sender: str) -> bool:
        """检查单用户是否超过本小时 AI 调用限额"""
        now   = datetime.now()
        key   = (now.date(), now.hour, sender)
        return self._ai_call_counts[key] >= self.cfg.AI_MAX_CALLS_PER_USER_HOUR

    def _increment_ai_call_count(self, sender: str) -> None:
        """增加单用户的 AI 调用计数，并低概率触发旧 key 清理"""
        now = datetime.now()
        self._ai_call_counts[(now.date(), now.hour, sender)] += 1
        self._cleanup_old_call_counts()

    def clear_history(self, sender: str) -> None:
        """手动清空用户的对话历史"""
        self._history.pop(sender, None)
        logger.debug(f"[AI] 清空 {sender} 的对话历史")
