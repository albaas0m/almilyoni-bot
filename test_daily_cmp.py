"""اختبارات بدون شبكة لمقارنة العقد اليومي. python3 test_daily_cmp.py"""
from datetime import date
import daily_cmp as d

EXPS = ['2026-12-21', '2026-12-23', '2026-12-24', '2026-12-28']
KS = [380 + 2.5 * i for i in range(20)]   # 380..427.5
def call(tool, a):
    if 'expiration_date' not in a: return dict(expiration_dates=EXPS)
    return dict(contracts=[dict(strike_price=k) for k in KS])
def px_for(S):   # سعر تقريبي: داخل النقود غالي، خارجها رخيص
    def opt_px(sym, exp, side, K):
        intr = max(S - K, 0) if side == 'C' else max(K - S, 0)
        return round(intr + max(3.0 - 0.6 * abs(S - K), 0.05), 2)
    return opt_px

def test_expiry():
    assert d.nearest_expiry(EXPS, date(2026, 12, 21)) == date(2026, 12, 21)    # الاثنين: نفس اليوم
    assert d.nearest_expiry(EXPS, date(2026, 12, 22)) == date(2026, 12, 23)    # الثلاثاء: عقد بكرة
    assert d.nearest_expiry(EXPS, date(2026, 12, 29)) is None

def test_pick_atm_in_budget():
    r = d.pick('TSLA', 'C', 400.0, date(2026, 12, 21), call, px_for(400.0), 1000, 100, 0.995)
    assert r and r['d0_strike'] == 400.0 and r['d0_expiry'] == '2026-12-21' and 100 <= r['d0_entry'] * 100 <= 1000

def test_pick_moves_otm_when_expensive():
    S = 400.0
    def opt_px(sym, exp, side, K): return 20.0 if K <= 405 else (5.0 if K < 415 else 0.5)
    r = d.pick('TSLA', 'C', S, date(2026, 12, 21), call, opt_px, 1000, 100, 0.995)
    assert r['d0_strike'] == 407.5, r
    r = d.pick('TSLA', 'P', S, date(2026, 12, 21), call, lambda *a: 20.0 if a[3] >= 395 else 5.0, 1000, 100, 0.995)
    assert r['d0_strike'] == 392.5, r

def test_pick_moves_itm_when_cheap():
    r = d.pick('TSLA', 'C', 400.0, date(2026, 12, 21), call, lambda *a: 0.5 if a[3] >= 400 else 3.0, 1000, 100, 0.995)
    assert r['d0_strike'] == 397.5, r

def test_no_strike_in_range():
    r = d.pick('TSLA', 'C', 400.0, date(2026, 12, 21), call, lambda *a: 20.0 if a[3] <= 402.5 else 0.5, 1000, 100, 0.995)
    assert r is None

def test_exit_and_report():
    r = dict(symbol='TSLA', side='C', day='2026-12-21', d0_strike=400.0, d0_expiry='2026-12-21', d0_entry=3.0, opt_usd=50, t_exit=1)
    d.on_exit(r, lambda *a: 4.5, 0.995)
    assert r['d0_usd'] == 148 and r['d0_exit'] == 4.5
    d.on_exit(r, lambda *a: 9.9, 0.995); assert r['d0_exit'] == 4.5          # ما يتسجل مرتين
    L = d.week_lines([r, dict(day='2026-12-21', symbol='AAPL', side='P', opt_usd=10)], date(2026, 12, 21), date(2026, 12, 25))
    assert any('نجح لأن العقد اليومي +148$ مقابل العقد الحالي +50$' in x for x in L), L
    assert d.week_lines([dict(day='2026-12-21', opt_usd=10)], date(2026, 12, 21), date(2026, 12, 25)) == []

def test_active():
    assert d.active('2026-12-21') and d.active('2026-12-31') and not d.active('2027-01-04') and not d.active('2026-12-18')

if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_'): f(); n += 1
    print(f'OK {n} اختبار')
