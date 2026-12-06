"""(6 ديسمبر 2026، طلب أحمد) ملخص الجلسة الليلية قبل الافتتاح.

من 6 ديسمبر البورصات الأمريكية تتداول الأسهم 23 ساعة (جلسة ليلية 9م–4ف نيويورك + ما قبل الافتتاح)،
لكن عقود الأوبشن ما زالت وقت الجلسة الرسمية بس — فالبوت ما يدخل صفقات بالليل.
الفايدة: حركة السهم من إغلاق أمس لين قبل الافتتاح تعطي اتجاه مبدئي لليوم.

مرة وحدة كل يوم تداول، بين 9:00 و9:29 نيويورك (البوت يشتغل 8:58):
  الإغلاق الرسمي لأمس (من data/<سهم>-15m.json) مقابل سعر أبيان الحين (fmv) → النسبة والاتجاه، ويرسلها تيليجرام.
للمعلومة بس: ما تغيّر الإشارات ولا اختيار العقد ولا النتائج. تنحفظ في live.json → brief.
"""
import json, time
from pathlib import Path
from datetime import datetime

import almilyoni_weekly as m

ROOT = Path(__file__).resolve().parent; DATA = ROOT / 'data'; NY = m.NY
WINDOW = (-30, -1)        # دقايق من 9:30 نيويورك
GAP = 0.5                 # % : أقل من كذا = محايد
STALE = 0.02              # % : لو كل الأسهم تحركت أقل من كذا، غالباً سعر أبيان لسا سعر الإغلاق (مو ليلي)


def prev_close(sym, today):
    """آخر إغلاق رسمي (شمعة 15د تبدأ قبل 16:00 نيويورك) من يوم تداول قبل اليوم."""
    p = DATA / f'{sym}-15m.json'
    if not p.exists(): return None
    for b in reversed(json.loads(p.read_text())['bars']):
        d = datetime.fromtimestamp(b['t'], NY)
        if d.date() < today and 570 <= d.hour * 60 + d.minute < 960: return b['c'], d.date()
    return None


def label(pct):
    if pct >= GAP: return '🟢 CALL محتمل'
    if pct <= -GAP: return '🔴 PUT محتمل'
    return '⚪ محايد'


def build(price, now):
    """price(sym) → سعر الحين. يرجع (rows, text)."""
    today = datetime.fromtimestamp(now, NY).date(); rows = []
    for s in m.ALL_TRADE_SYMBOLS + ['SPY']:
        pc = prev_close(s, today)
        if not pc: rows.append(dict(sym=s, err='ما فيه إغلاق أمس')); continue
        try: px = float(price(s))
        except Exception as e: rows.append(dict(sym=s, err=f'سعر أبيان فشل: {repr(e)[:60]}')); continue
        pct = (px / pc[0] - 1) * 100
        rows.append(dict(sym=s, prev=pc[0], prev_day=pc[1].isoformat(), now=px, pct=round(pct, 2)))
    ok = [r for r in rows if 'pct' in r]
    lines = [f'🌙 ملخص الجلسة الليلية — {today:%Y-%m-%d} (قبل الافتتاح)', '']
    spy = next((r for r in ok if r['sym'] == 'SPY'), None)
    if spy: lines += [f"مقارنة بإغلاق {spy['prev_day']}", f"السوق (SPY): {spy['pct']:+.2f}% {label(spy['pct'])}", '']
    for r in sorted((r for r in ok if r['sym'] != 'SPY'), key=lambda r: -abs(r['pct'])):
        lines.append(f"{r['sym']}: {r['pct']:+.2f}% {label(r['pct'])} (أمس {r['prev']:.2f} · الحين {r['now']:.2f})")
    for r in rows:
        if 'err' in r: lines.append(f"{r['sym']}: ⚠️ {r['err']}")
    stale = bool(ok) and all(abs(r['pct']) < STALE for r in ok)
    if stale: lines += ['', '⚠️ الأسعار نفس إغلاق أمس تقريباً: يمكن أبيان ما يعطي سعر الجلسة الليلية.']
    lines += ['', 'للمعلومة بس — البوت يدخل على إشارة الاستراتيجية وقت الجلسة الرسمية.']
    return rows, '\n'.join(lines), stale


def maybe_run(st, now, price, send, log=print):
    """يُنادى كل دورة من البوت اللحظي. يرجع True إذا انرسل الملخص (عشان ينحفظ)."""
    d = datetime.fromtimestamp(now, NY); mins = d.hour * 60 + d.minute - 570
    if not (WINDOW[0] <= mins <= WINDOW[1]): return False
    b = st.setdefault('brief', {}); day = d.date().isoformat()
    if day in b: return False
    rows, text, stale = build(price, now)
    try: send(text); sent = True
    except Exception as e: sent = False; log('⚠️ إرسال ملخص الليل فشل:', repr(e)[:150])
    b[day] = dict(t=int(now), rows=rows, stale=stale, sent=sent)
    for k in sorted(b)[:-30]: del b[k]                   # آخر 30 يوم بس
    log('🌙 ملخص الجلسة الليلية', 'انرسل' if sent else 'ما انرسل', '| أسهم:', len([r for r in rows if 'pct' in r]))
    return True
