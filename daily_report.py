"""
每日统计报告生成器
==================
读取 reply_log.csv 和 unknown_log.csv，输出当日或指定日期的统计摘要。

用法：
    python daily_report.py              # 查看今天
    python daily_report.py 2025-01-15  # 查看指定日期
"""

import csv
import os
import sys
from datetime import datetime, date
from collections import Counter
from config import LOG_FILE

UNKNOWN_LOG = "unknown_log.csv"


def _read_csv(filepath: str) -> list[dict]:
    if not os.path.exists(filepath):
        return []
    with open(filepath, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def generate_report(target_date: date | None = None) -> str:
    if target_date is None:
        target_date = date.today()

    date_str = target_date.strftime("%Y-%m-%d")

    # ── 读取回复日志 ─────────────────────────────────────
    all_rows = _read_csv(LOG_FILE)
    rows = [r for r in all_rows if r.get("时间", "").startswith(date_str)]

    # ── 读取未识别日志 ───────────────────────────────────
    unk_rows = _read_csv(UNKNOWN_LOG)
    unk_rows = [r for r in unk_rows if r.get("时间", "").startswith(date_str)]

    total = len(rows)
    if total == 0:
        return f"[{date_str}] 当日无回复记录。"

    # 分类统计
    category_counts = Counter(r.get("命中分类", "未知") for r in rows)

    # AI 回复统计
    ai_rows     = [r for r in rows if r.get("命中分类") == "AI生成"]
    ai_count    = len(ai_rows)
    ai_rate     = ai_count / total * 100
    ai_times    = [int(r["耗时(ms)"]) for r in ai_rows if r.get("耗时(ms)", "").isdigit()]
    ai_avg_ms   = int(sum(ai_times) / len(ai_times)) if ai_times else 0

    # 未识别统计
    unk_count   = category_counts.get("未识别", 0) + category_counts.get("转人工（自动升级）", 0)
    unk_rate    = unk_count / total * 100

    # 工作时间分布
    work_count  = sum(1 for r in rows if r.get("是否工作时间") == "是")

    # 活跃用户 Top 5
    sender_counts = Counter(r.get("发送方", "?") for r in rows)
    top_senders   = sender_counts.most_common(5)

    # 高频未识别消息 Top 10
    unk_msg_counts = Counter(r.get("消息内容", "")[:50] for r in unk_rows)
    top_unknown    = unk_msg_counts.most_common(10)

    # ── 构建报告文本 ─────────────────────────────────────
    lines = [
        "=" * 55,
        f"  每日统计报告  [{date_str}]",
        "=" * 55,
        f"  总回复数：{total} 条",
        f"  工作时间内回复：{work_count} 条  非工作时间：{total - work_count} 条",
        "",
        "── 命中分类分布 ──────────────────────────────────",
    ]

    for cat, cnt in category_counts.most_common():
        pct  = cnt / total * 100
        bar  = "█" * int(pct / 5)
        lines.append(f"  {cat:<18}  {cnt:>4} 条  {pct:5.1f}%  {bar}")

    lines += [
        "",
        "── AI 智能回复 ──────────────────────────────────",
        f"  调用次数：{ai_count} 条（占 {ai_rate:.1f}%）",
        f"  平均耗时：{ai_avg_ms} ms" if ai_avg_ms else "  平均耗时：N/A",
        "",
        "── 识别情况 ─────────────────────────────────────",
        f"  未识别 / 转人工：{unk_count} 条（占 {unk_rate:.1f}%）",
        f"  unknown_log.csv 新增条目：{len(unk_rows)} 条",
        "",
        "── 活跃用户 Top 5 ───────────────────────────────",
    ]

    for sender, cnt in top_senders:
        lines.append(f"  {sender:<20}  {cnt} 条")

    if top_unknown:
        lines += [
            "",
            "── 高频未识别消息 Top 10（建议添加为规则）────────",
        ]
        for msg, cnt in top_unknown:
            lines.append(f"  [{cnt}次] {msg}")

    lines += ["", "=" * 55]
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        try:
            target = datetime.strptime(sys.argv[1], "%Y-%m-%d").date()
        except ValueError:
            print(f"日期格式错误，应为 YYYY-MM-DD，收到：{sys.argv[1]}")
            sys.exit(1)
    else:
        target = date.today()

    print(generate_report(target))
