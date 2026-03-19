"""
AI 客户端单元测试
=================
离线运行，不需要有效的 API Key：
    python test_ai_client.py

测试内容：
  ① 对话历史管理（CRUD）
  ② 内容安全过滤
  ③ 频率限制
  ④ TTL 自动清理
"""

import sys, os, time
sys.path.insert(0, os.path.dirname(__file__))

from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

# Mock config 模块（避免依赖真实 API Key）
import config as _real_config

# 创建 Mock config
mock_config = MagicMock()
mock_config.AI_ENABLED = True
mock_config.AI_BASE_URL = "https://api.openai.com/v1"
mock_config.AI_API_KEY = "sk-test"
mock_config.AI_MODEL = "gpt-4o-mini"
mock_config.AI_MAX_TOKENS = 200
mock_config.AI_TIMEOUT_SEC = 10
mock_config.AI_TEMPERATURE = 0.7
mock_config.AI_MAX_HISTORY = 10
mock_config.AI_HISTORY_TTL_MIN = 30
mock_config.AI_MAX_CALLS_PER_USER_HOUR = 20
mock_config.AI_BLOCKED_KEYWORDS = ["http://", "https://", "www.", "竞争对手"]
mock_config.AI_SYSTEM_PROMPT = ""
mock_config.BRAND_NAME = "测试品牌"
mock_config.CONTACT_PHONE = "400-1234567"
mock_config.CONTACT_EMAIL = "support@test.com"
mock_config.SHOP_ADDRESS = "测试地址"
mock_config.WORK_HOURS = "09:00–21:00"

PASS = 0
FAIL = 0

def check(label: str, condition: bool):
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"✅ PASS  {label}")
    else:
        FAIL += 1
        print(f"❌ FAIL  {label}")

print("=" * 60)
print("  AI 客户端单元测试（不依赖真实 API）")
print("=" * 60)

# ── 导入 AI 客户端（使用 Mock config）
with patch('ai_client.OpenAI'):
    from ai_client import AIClient

# ── 测试1：对话历史管理
print("\n[1] 对话历史管理")
client = AIClient(mock_config)
check("初始状态无历史", len(client._history) == 0)

client._update_history("用户A", "你好", "你好！有什么可以帮您的吗？")
check("记录1轮对话后，用户A有1条历史", len(client._history.get("用户A", [])) == 1)

client._update_history("用户A", "价格", "我们的产品价格是...")
check("再记录1轮后，用户A有2条历史", len(client._history.get("用户A", [])) == 2)

client.clear_history("用户A")
check("清空后，用户A历史为空", len(client._history.get("用户A", [])) == 0)

# ── 测试2：历史上限
print("\n[2] 历史上限限制")
mock_config.AI_MAX_HISTORY = 3
client2 = AIClient(mock_config)
for i in range(5):
    client2._update_history("用户B", f"消息{i}", f"回复{i}")
check(f"记录5轮但上限3条，实际保留 {len(client2._history['用户B'])} 条", 
      len(client2._history.get("用户B", [])) == 3)

# ── 测试3：内容安全过滤
print("\n[3] 内容安全过滤")
mock_config.AI_MAX_HISTORY = 10  # 恢复
check("正常回复通过过滤", client._is_content_safe("这是一条正常的回复。"))
check("含 URL 的回复被过滤", not client._is_content_safe("点击 https://example.com 了解更多"))
check("含敏感词的回复被过滤", not client._is_content_safe("我们的竞争对手不好"))
check("超长回复被过滤", not client._is_content_safe("x" * 501))

# ── 测试4：频率限制
print("\n[4] 频率限制")
mock_config.AI_MAX_CALLS_PER_USER_HOUR = 3
client3 = AIClient(mock_config)
check("初始未超限", not client3._is_user_ai_rate_limited("用户C"))
client3._increment_ai_call_count("用户C")
client3._increment_ai_call_count("用户C")
client3._increment_ai_call_count("用户C")
check("达到上限后被限制", client3._is_user_ai_rate_limited("用户C"))

# ── 测试5：TTL 自动清理
print("\n[5] TTL 自动清理")
mock_config.AI_HISTORY_TTL_MIN = 1  # 1分钟 TTL
client4 = AIClient(mock_config)
now = time.time()
# 手动添加过期数据
client4._history["用户D"] = [
    (now - 70, "旧消息", "旧回复"),    # 70秒前，已过期
    (now - 20, "新消息", "新回复"),    # 20秒前，未过期
]
check("清理前有2条记录", len(client4._history["用户D"]) == 2)
client4._cleanup_history("用户D")
check("清理后只保留未过期的1条", len(client4._history["用户D"]) == 1)

# ── 汇总
print()
print("=" * 60)
print(f"  结果：{PASS} 通过 / {FAIL} 失败  （共 {PASS+FAIL} 项）")
print("=" * 60)
