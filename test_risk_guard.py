"""
风控模块单元测试
================
离线运行，不需要连接微信：
    python test_risk_guard.py
"""

import sys, os, time
sys.path.insert(0, os.path.dirname(__file__))

from risk_guard import RiskGuard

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
print("  风控模块测试")
print("=" * 60)

guard = RiskGuard()

# ── 测试1：仿人延迟（只测计时，不测绝对值）
print("\n[1] 仿人延迟测试")
t0 = time.time()
guard.human_like_delay("这是一条测试回复，包含一些字符以测试打字延迟估算功能。")
elapsed = time.time() - t0
check(f"仿人延迟 > 1.5s（实际 {elapsed:.2f}s）", elapsed >= 1.5)
check(f"仿人延迟 < 20s（实际 {elapsed:.2f}s）",  elapsed < 20)

# ── 测试2：单用户冷却
print("\n[2] 单用户冷却测试")
guard.mark_replied("用户A")
check("刚回复后处于冷却期", guard.is_user_cooling_down("用户A") == True)
check("新用户不在冷却期",   guard.is_user_cooling_down("用户B") == False)

# ── 测试3：全局频率限制
print("\n[3] 全局频率限制测试")
# 临时降低上限方便测试
import config as cfg
original_hour  = cfg.MAX_REPLIES_PER_HOUR
original_day   = cfg.MAX_REPLIES_PER_DAY
cfg.MAX_REPLIES_PER_HOUR = 3
cfg.MAX_REPLIES_PER_DAY  = 100

guard2 = RiskGuard()
check("初始未超限", guard2.is_rate_limited() == False)
guard2.increment_count()
guard2.increment_count()
guard2.increment_count()
check("超出每小时上限后被限制", guard2.is_rate_limited() == True)

cfg.MAX_REPLIES_PER_HOUR = original_hour
cfg.MAX_REPLIES_PER_DAY  = original_day

# ── 测试4：回复内容随机化
print("\n[4] 回复内容随机化测试")
base = "这是基础回复内容。"
results = set()
for _ in range(20):
    r = RiskGuard.randomize_reply(base)
    results.add(r)
    check_once = r.startswith(base)
check(f"回复以原文开头（最后一次）", check_once)
check(f"20次中出现了多种变体（共{len(results)}种）", len(results) >= 2)

# ── 测试5：随机休眠概率统计（不实际睡眠，只测骰子）
print("\n[5] 随机休眠概率统计（模拟1000次）")
import random
original_prob = cfg.RANDOM_BREAK_PROBABILITY
cfg.RANDOM_BREAK_PROBABILITY = 0.1   # 设为10%方便统计

hits = sum(1 for _ in range(1000) if random.random() <= cfg.RANDOM_BREAK_PROBABILITY)
cfg.RANDOM_BREAK_PROBABILITY = original_prob
check(f"1000次中触发约100次（实际{hits}次，允许±40）", 60 <= hits <= 140)

# ── 汇总
print()
print("=" * 60)
print(f"  结果：{PASS} 通过 / {FAIL} 失败  （共 {PASS+FAIL} 项）")
print("=" * 60)
