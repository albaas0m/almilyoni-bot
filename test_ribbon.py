"""اختبارات بدون شبكة لشريط المتوسطات. python3 test_ribbon.py"""
from datetime import datetime
from zoneinfo import ZoneInfo
import ribbon as R

NY = ZoneInfo('America/New_York')
def T(d, hh, mm): return int(datetime(2026, 12, d, hh, mm, tzinfo=NY).timestamp())

def bars_up():   # أيام هابطة ثم صعود قوي اليوم: الشريط يترتب لفوق
    out = []; px = 100.0
    for d in (14, 15, 16, 17, 18, 21, 22):
        for k in range(26):
            t = T(d, 9, 30) + 900 * k
            if d < 23: px -= 0.05
            out.append(dict(t=t, o=px, h=px + 0.1, l=px - 0.1, c=px, v=1000))
    for k in range(8):
        t = T(23, 9, 30) + 900 * k; px += 1.5
        out.append(dict(t=t, o=px - 1.5, h=px + 0.1, l=px - 1.6, c=px, v=1000))
    return out

def test_signal_call_once():
    bs = bars_up(); sides = []
    for k in range(1, 8):
        now = T(23, 9, 30) + 900 * (k + 1) + 40
        side, atr, tb = R.signal(bs, now); sides.append(side)
        assert tb == now - 40 - 900 and atr > 0
    assert sides.count('C') == 1 and 'P' not in sides, sides     # يطلع مرة وحدة لما يترتب للتو

def test_mirror_put():
    bs = [dict(b, o=200 - b['o'], h=200 - b['l'], l=200 - b['h'], c=200 - b['c']) for b in bars_up()]
    sides = [R.signal(bs, T(23, 9, 30) + 900 * (k + 1) + 40)[0] for k in range(1, 8)]
    assert sides.count('P') == 1 and 'C' not in sides, sides

def test_ignores_open_bar_and_extended_hours():
    bs = bars_up() + [dict(t=T(23, 17, 0), o=1, h=1, l=1, c=1, v=1)]
    now = T(23, 9, 30) + 900 * 3 + 40
    assert R.signal(bs, now)[2] == T(23, 9, 30) + 900 * 2

def test_stop_and_window():
    assert R.stop_hit('C', 99.0, 99.5) and not R.stop_hit('C', 100.0, 99.5)
    assert R.stop_hit('P', 101.0, 100.5) and not R.stop_hit('P', 100.0, 100.5)
    assert R.active('2026-12-22') and R.active('2026-12-31') and not R.active('2026-12-21') and not R.active('2027-01-04')

def test_step_enters_and_exits():
    import daily_cmp
    st = {}; bs = bars_up(); logs = []; saves = []
    exps = ['2026-12-23', '2026-12-24']
    def call(tool, a):
        if 'expiration_date' not in a: return dict(expiration_dates=exps)
        return dict(contracts=[dict(strike_price=k) for k in range(100, 125)])
    def opt_px(sym, exp, side, K): return 3.0
    px = {'v': 112.0}
    for k in range(1, 8):
        now = T(23, 9, 30) + 900 * (k + 1) + 45; mins = (now - T(23, 9, 30)) // 60
        R.step(st, now, mins, 390, lambda s: px['v'], opt_px, call, lambda s: bs, lambda: 0, lambda *a: logs.append(a), lambda *a: saves.append(a))
    tr = st['ribbon']['trades']
    assert tr and all(t['side'] == 'C' and t['d0_expiry'] == '2026-12-23' for t in tr), tr
    assert st['ribbon']['tv'] <= R.TV_CAP
    px['v'] = 0.0      # السهم طاح تحت الوقف
    now = T(23, 12, 0); R.step(st, now, 150, 390, lambda s: px['v'], opt_px, call, lambda s: bs, lambda: 0, lambda *a: None, lambda *a: None)
    assert all(t['why'] == 'وقف' and t['opt_usd'] == round(-2 * 0.995) for t in tr)

def test_no_same_day_expiry_no_tv():
    st = {}; n = {'tv': 0}
    def call(tool, a): return dict(expiration_dates=['2026-12-23'])
    def bars(s): n['tv'] += 1; return []
    now = T(22, 10, 0) + 45
    R.step(st, now, 30, 390, lambda s: 100.0, lambda *a: 1.0, call, bars, lambda: 0, lambda *a: None, lambda *a: None)
    assert n['tv'] == 0 and st['ribbon']['trades'] == []           # الثلاثاء ما فيه عقد يومي: ولا طلب TradingView

def test_week_lines():
    st = {'ribbon': {'trades': [dict(day='2026-12-23', symbol='AMD', side='C', d0_strike=210.0, d0_entry=2.5, t_exit=1, why='وقف', opt_exit=1.0, opt_usd=-152)]}}
    L = R.week_lines(st, '2026-12-21', '2026-12-25', [dict(day='2026-12-23', opt_usd=40)])
    assert any('فشل لأن شريط المتوسطات -152$' in x for x in L), L

if __name__ == '__main__':
    for k, f in list(globals().items()):
        if k.startswith('test_'): f(); print('✓', k)
