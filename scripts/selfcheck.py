#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自检脚本：解析录屏脚本与演示数据，逐条校验订单验收条款 AC1–AC4。

用法（仓库根目录）：python scripts/selfcheck.py
全部通过：打印 SCRIPT OK (...) 并以 0 退出；任一失败：打印 [FAIL] 并以 1 退出。
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "docs" / "recording-script.md"
DEMO = ROOT / "docs" / "demo-data.md"

EXPECT_SEGMENTS = 6
MIN_DUR, MAX_DUR = 120, 240
RATE_LO, RATE_HI = 3.2, 4.8

failures = []


def fail(msg):
    failures.append(msg)
    print("[FAIL] " + msg)


def ok(msg):
    print("[OK]   " + msg)


def parse_segments(text):
    parts = re.split(r"(?m)^## 第 (\d+) 段[^\n]*$", text)
    segs = {}
    for i in range(1, len(parts), 2):
        segs[int(parts[i])] = parts[i + 1]
    return segs


def parse_shots(block):
    shots = []
    for line in block.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) != 6:
            continue
        if not re.fullmatch(r"\d+-\d+", cells[0]):
            continue
        try:
            dur = int(cells[5])
        except ValueError:
            fail("镜头 %s 时长不是整数：%r" % (cells[0], cells[5]))
            continue
        shots.append({
            "no": cells[0], "screen": cells[1], "action": cells[2],
            "narr": cells[3], "sub": cells[4], "dur": dur,
        })
    return shots


def speech_chars(s):
    return len(re.findall(r"[\u4e00-\u9fffA-Za-z0-9]", s))


def demo_table_rows(text, pattern):
    rows = []
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and re.fullmatch(pattern, cells[0]):
            rows.append(cells)
    return rows


def main():
    for p in (SCRIPT, DEMO):
        if not p.exists():
            print("[FAIL] 缺少文件：%s" % p)
            return 1

    script_text = SCRIPT.read_text(encoding="utf-8")
    demo_text = DEMO.read_text(encoding="utf-8")

    # ---------- 解析 ----------
    segs = parse_segments(script_text)
    if sorted(segs) != list(range(1, EXPECT_SEGMENTS + 1)):
        fail("段标题不是 1..6：实际 %r" % sorted(segs))
        return 1
    data = {}
    for n in range(1, EXPECT_SEGMENTS + 1):
        shots = parse_shots(segs[n])
        if len(shots) < 4:
            fail("第 %d 段镜头数过少：%d" % (n, len(shots)))
        nos = [s["no"] for s in shots]
        if len(set(nos)) != len(nos):
            fail("第 %d 段镜头编号重复：%r" % (n, nos))
        for s in shots:
            if s["dur"] <= 0:
                fail("镜头 %s 时长必须为正数" % s["no"])
        data[n] = shots

    # ---------- AC1：6 段，每段 120–240 秒 ----------
    durations = []
    for n in range(1, EXPECT_SEGMENTS + 1):
        total = sum(s["dur"] for s in data[n])
        durations.append(total)
        if not (MIN_DUR <= total <= MAX_DUR):
            fail("AC1 第 %d 段时长合计 %d 秒，超出 %d–%d" % (n, total, MIN_DUR, MAX_DUR))
    if len(failures) == 0:
        ok("AC1 segments=%d durations=%s range=%d-%d" %
           (len(segs), ",".join(str(d) for d in durations), MIN_DUR, MAX_DUR))

    # ---------- 语速自洽（旁白字数 / 时长） ----------
    rates = []
    for n in range(1, EXPECT_SEGMENTS + 1):
        chars = sum(speech_chars(s["narr"]) for s in data[n])
        rate = chars / float(durations[n - 1]) if durations[n - 1] else 0
        rates.append(rate)
        if not (RATE_LO <= rate <= RATE_HI):
            fail("第 %d 段语速 %.2f 字/秒，超出 %.1f–%.1f" % (n, rate, RATE_LO, RATE_HI))
    if all(RATE_LO <= r <= RATE_HI for r in rates):
        ok("RATE chars_per_second=%s" % ",".join("%.2f" % r for r in rates))

    # ---------- 统一口径：每段旁白都讲明复核队列 / 不得直接对外发送 ----------
    for n in range(1, EXPECT_SEGMENTS + 1):
        narr = "".join(s["narr"] for s in data[n])
        if "复核队列" not in narr or "不得直接对外发送" not in narr:
            fail("第 %d 段旁白缺少统一口径（复核队列 / 不得直接对外发送）" % n)
    if not any("统一口径" in f for f in failures):
        ok("RULE all 6 segments narrate: AI 输出进复核队列 / 不得直接对外发送")

    # ---------- AC2：第 4 段两个镜头（草稿进入复核队列 / 确认后发送） ----------
    queue_shots = [s["no"] for s in data[4] if "复核队列" in s["action"]]
    send_shots = [s["no"] for s in data[4] if ("确认并发送" in s["action"] or "确认后发送" in s["action"])]
    ac2 = len(set(queue_shots) | set(send_shots))
    if not queue_shots:
        fail("AC2 第 4 段没有「草稿进入复核队列」镜头")
    if not send_shots:
        fail("AC2 第 4 段没有「确认并发送」镜头")
    if ac2 != 2:
        fail("AC2 受理镜头数应为 2，实际 %d（queue=%r send=%r）" % (ac2, queue_shots, send_shots))
    if queue_shots and send_shots and ac2 == 2:
        ok("AC2 seg4 draft_queue_shots=%s confirm_send_shots=%s count=2" %
           (",".join(queue_shots), ",".join(send_shots)))

    # ---------- AC3：第 6 段金额人工录入 + 旁白「AI 不计算金额」 ----------
    ac3_shots = [s["no"] for s in data[6]
                 if "人工录入" in s["action"] and "AI 不计算金额" in s["narr"]]
    if len(ac3_shots) != 1:
        fail("AC3 第 6 段应恰有 1 个「人工录入 + AI 不计算金额」镜头，实际 %d" % len(ac3_shots))
    else:
        shot = [s for s in data[6] if s["no"] == ac3_shots[0]][0]
        if "128,000.00" not in shot["action"] or "HT-YX-2026-1218-0031" not in shot["action"]:
            fail("AC3 镜头 %s 未同时录入合同编号与成交金额" % shot["no"])
        else:
            ok("AC3 seg6 shot=%s contract=HT-YX-2026-1218-0031 amount=128,000.00 human_input=yes ai_no_amount=yes" % shot["no"])

    # ---------- AC4：演示数据 3 个商机 / 6 家候选企业 ----------
    opps = {}
    for row in demo_table_rows(demo_text, r"OPP-\d{6}-\d{4}"):
        opps[row[0]] = row
    cands = {}
    for row in demo_table_rows(demo_text, r"C-\d{2}"):
        cands[row[0]] = row
    ac4 = (len(opps), len(cands))
    if ac4 != (3, 6):
        fail("AC4 演示数据应为 3 个商机 / 6 家候选企业，实际 %d / %d" % ac4)
    else:
        ok("AC4 demo opportunities=3 candidates=6 ids=%s" %
           ",".join(sorted(opps) + sorted(cands)))

    # 候选数合计与候选清单一致，且脚本画面文字与清单对得上
    try:
        declared = sum(int(r[5]) for r in opps.values())
    except (ValueError, IndexError):
        declared = -1
    if declared != len(cands):
        fail("AC4 商机清单「匹配候选数」合计 %d，与候选企业清单 %d 家不一致" % (declared, len(cands)))
    else:
        ok("AC4 candidate_counts_sum=%d" % declared)
    if "澄光合众科技" not in script_text or "澄光合众科技" not in demo_text:
        fail("AC4 脚本与演示数据的候选企业名不一致（澄光合众科技）")
    if "虚构" not in script_text or "虚构" not in demo_text:
        fail("AC4 缺少虚构声明")

    print("")
    if failures:
        print("SCRIPT FAIL (%d checks failed)" % len(failures))
        return 1
    print("SCRIPT OK (segments=%d durations=%s ac2=%d ac3=%d demo=%d/%d)" %
          (len(segs), ",".join(str(d) for d in durations), ac2,
           1 if len(ac3_shots) == 1 else 0, len(opps), len(cands)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
