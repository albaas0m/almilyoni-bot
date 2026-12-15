"""اختبار فلتر البعد عن EMA50 اليومي (مقارنة بس): python3 test_ema_gap.py"""
from datetime import datetime, date, timedelta
import ema_gap
from almilyoni_weekly import NY


def bars(closes, rng=2.0, start=date(2026, 9, 1)):
    out = []; d = start
    for c in closes:
        while d.weekday() >= 5: d += timedelta(days=1)
        out.append(dict(t=int(datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY).timestamp()), o=c, h=c + rng / 2, l=c - rng / 2, c=c)); d += timedelta(days=1)
    return out


b = bars([100.0] * 70)
last = datetime.fromtimestamp(b[-1]['t'], NY).date()
ema, adr = ema_gap.daily_levels(b, last + timedelta(days=1))
assert abs(ema - 100) < 1e-9 and abs(adr - 2) < 1e-9
# شمعة اليوم نفسه ما تدخل الحساب (بدون نظر للمستقبل)
b2 = b + bars([500.0], start=last + timedelta(days=1))
assert ema_gap.daily_levels(b2, last + timedelta(days=1)) == (ema, adr)
assert ema_gap.daily_levels(b[:40], last) is None                       # بيانات ناقصة
r = ema_gap.tag(dict(side='C', entry=95.0), (100.0, 2.0)); assert r['ema_gap_adr'] == -2.5 and r['ema_gap_skip']
r = ema_gap.tag(dict(side='C', entry=97.0), (100.0, 2.0)); assert r['ema_gap_adr'] == -1.5 and not r['ema_gap_skip']
r = ema_gap.tag(dict(side='P', entry=105.0), (100.0, 2.0)); assert r['ema_gap_adr'] == -2.5 and r['ema_gap_skip']
r = ema_gap.tag(dict(side='C', entry=95.0), None); assert r['ema_gap_adr'] is None
ts = [dict(opt_usd=-100, ema_gap_adr=-3, ema_gap_skip=True), dict(opt_usd=50, ema_gap_adr=-1, ema_gap_skip=False), dict(opt_usd=20)]
line = ema_gap.compare_lines(ts, 'x')[0]; assert '+50$ على 1' in line and '-50$ على 2' in line and 'تجاهل 1' in line
assert ema_gap.compare_lines([dict(opt_usd=5)], 'x') == []
print('✅ كل اختبارات فلتر EMA50 نجحت')
