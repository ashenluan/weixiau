"""
回复规则单元测试
================
无需连接微信，可在任何环境直接运行：
    python test_rules.py
"""

import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from engine import match_reply

# ── 测试用例 ──────────────────────────────────────
TEST_CASES = [
    # (发送方, 消息, 期望命中分类)
    ("客户A", "你好",            "问候"),
    ("客户A", "这个多少钱",       "产品价格/购买"),
    ("客户B", "我想退款",         "售后/投诉"),
    ("客户B", "快递到哪里了",     "售后/投诉"),
    ("客户C", "我要投诉你们",     "售后/投诉"),
    ("客户C", "怎么购买",         "产品价格/购买"),
    ("客户D", "想预约一下",       "预约/咨询"),
    ("客户D", "你们营业时间",     "FAQ"),
    ("客户E", "转人工",           "转人工"),
    ("客户E", "谢谢",             "问候"),
    ("客户F", "asdfgh随机消息1",  "未识别"),
    ("客户F", "asdfgh随机消息2",  "未识别"),
    ("客户F", "asdfgh随机消息3",  "转人工（自动升级）"),   # 第3次触发升级
]

PASS = 0
FAIL = 0

print("=" * 60)
print("  微信自动回复规则测试")
print("=" * 60)

for sender, msg, expected_cat in TEST_CASES:
    reply, category = match_reply(sender, msg)
    ok = (category == expected_cat)
    status = "✅ PASS" if ok else "❌ FAIL"
    if ok:
        PASS += 1
    else:
        FAIL += 1
    print(f"{status}  [{sender}] \"{msg}\"")
    print(f"       期望分类: {expected_cat:<18}  实际分类: {category}")
    if not ok:
        print(f"       回复预览: {reply[:60]}")
    print()

print("=" * 60)
print(f"  结果：{PASS} 通过 / {FAIL} 失败  （共 {len(TEST_CASES)} 条）")
print("=" * 60)
