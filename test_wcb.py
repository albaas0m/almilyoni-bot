"""اختبارات استراتيجية ارتداد الإغلاق الضعيف (wcb.py) — بدون شبكة: python3 test_wcb.py"""
from datetime import datetime, date, timedelta
import wcb, almilyoni_weekly as m

NY = m.NY


def day_bars(d, o, path):
    """شموع 15د ليوم d تبدأ 9:30 نيويورك؛ path = أسعار الإغلاق لكل شمعة."""
    t0 = int(datetime(d.year, d.month, d.day, 9, 30, tzinfo=NY).timestamp()); out = []; p = o
    for i, c in enumerate(path):
        out.append(dict(t=t0 + i * 900, o=p, h=max(p, c) + 0.1, l=min(p, c) - 0.1, c=c, v=1000)); p = c
    return out


def history(days, last_path):
    """أيام سابقة صاعدة شوي + يوم أخير بمسار معيّن."""
    bars = []; d0 = date(2026, 12, 1); px = 100.0
    for k in range(days):
        d = d0 + timedelta(days=k)
        bars += day_bars(d, px, [px + 0.05 * i for i in range(1, 27)]); px += 1.3
    d = d0 + timedelta(days=days)
    return bars + day_bars(d, px, last_path), d


def test_rsi2():
    assert wcb.rsi2([1, 2, 3, 4]) == 100.0
    assert wcb.rsi2([4, 3, 2, 1]) < 1
    assert wcb.rsi2([1, 2]) is None


def test_day_stats_weak_close():
    path = [110 - 0.4 * i for i in range(1, 26)]                       # نازل طول اليوم: يقفل قرب القاع
    bars, d = history(8, path)
    now = bars[-1]['t'] + 900                                          # بعد إغلاق آخر شمعة (15:45)
    x = wcb.day_stats(bars, now, d)
    assert x['bars_today'] == 25 and x['ibs'] < 0.15, x
    assert x['rsi2'] < 30                                              # بعد صعود أيام ثم نزول قوي


def test_day_stats_ignores_open_bar():
    path = [110 - 0.4 * i for i in range(1, 26)]
    bars, d = history(8, path)
    x = wcb.day_stats(bars, bars[-1]['t'] + 600, d)                    # آخر شمعة لسا ما سكرت
    assert x['bars_today'] == 24


def test_pick_rules():
    mk = lambda ibs, r: dict(ibs=ibs, rsi2=r)
    st = {'A': mk(0.05, 20), 'B': mk(0.10, 5), 'C': mk(0.12, 40), 'D': mk(0.6, 1)}
    assert wcb.pick(st) == (3, ['B', 'A'])                             # 3 ضعيفة → أقل سهمين RSI(2)
    st['C'] = mk(0.2, 40)
    assert wcb.pick(st) == (2, [])                                     # سهمين بس: ما فيه إشارة


def test_should_exit():
    assert wcb.should_exit(5.10, 5.00, 1, comm=1) == 'ربح'             # +10$ − 2$ عمولة
    assert wcb.should_exit(5.01, 5.00, 1, comm=1) is None              # +1$ ما يغطي العمولة
    assert wcb.should_exit(4.00, 5.00, 3, comm=1) == 'اليوم الثالث'
    assert wcb.should_exit(None, 5.00, 2, comm=1) is None


def test_step_entry_and_exits():
    saved = []; logs = []
    d = date(2026, 12, 9)
    def mk_bars(sym):
        path = [110 - 0.4 * i for i in range(1, 26)] if sym in ('NVDA', 'AMD', 'TSM') else [100 + 0.4 * i for i in range(1, 26)]
        b, _ = history(8, path); return b
    # نخلي تاريخ آخر يوم = d
    def bars_for(sym):
        b = mk_bars(sym); last = datetime.fromtimestamp(b[-1]['t'], NY).date(); shift = int((datetime(d.year, d.month, d.day) - datetime(last.year, last.month, last.day)).total_seconds())
        return [dict(x, t=x['t'] + shift) for x in b]
    t_sig = int(datetime(2026, 12, 9, 15, 46, tzinfo=NY).timestamp())
    class K: pass
    def choose(sym, side, S, a, now):
        return dict(c=dict(exp=date(2026, 12, 24), K=round(S), price=5.0))
    prices = {'x': 5.0}
    st = {'tv_calls': {}}
    args = dict(stock_px=lambda s: 100.0, choose_contract=choose, opt_px=lambda s, e, sd, k: prices['x'],
                tv_bars=bars_for, log=lambda *a: logs.append(a), save=lambda s, msg: saved.append(msg))
    wcb.step(st, t_sig, 376, 390, **args)
    tr = st['wcb']['trades']
    assert [t['symbol'] for t in tr] and len(tr) == 2, (tr, logs)
    assert st['wcb']['scans']['2026-12-09']['weak'] == 3
    wcb.step(st, t_sig + 60, 377, 390, **args); assert len(st['wcb']['trades']) == 2        # مرة وحدة باليوم
    # نفس يوم الدخول: ما يطلع
    wcb.step(st, int(datetime(2026, 12, 9, 15, 59, tzinfo=NY).timestamp()), 389, 390, **args)
    assert all(not t.get('t_exit') for t in tr)
    # اليوم الثاني: العقد خسران → يبقى
    prices['x'] = 4.5; d2 = int(datetime(2026, 12, 10, 15, 59, tzinfo=NY).timestamp())
    st['wcb']['scans']['2026-12-10'] = {}                                                     # نتجاوز فحص الإشارة لهاليوم
    wcb.step(st, d2, 389, 390, **args); assert all(t['closes_seen'] == 1 and not t.get('t_exit') for t in tr)
    # اليوم الثالث: العقد رابح → يطلع
    prices['x'] = 5.6; d3 = int(datetime(2026, 12, 11, 15, 59, tzinfo=NY).timestamp())
    st['wcb']['scans']['2026-12-11'] = {}
    wcb.step(st, d3, 389, 390, **args)
    assert all(t['why'] == 'ربح' and t['opt_usd'] == round(60 - 2 * m.COMM) for t in tr), tr
    L = wcb.week_lines(st, date(2026, 12, 7), date(2026, 12, 11), [])
    assert any('مقارنة' in x for x in L) and any('+' in x for x in L)


def test_step_retry_cap():
    calls = []
    def bad(sym): calls.append(sym); raise RuntimeError('x')
    wcb.yahoo_bars = lambda s: (_ for _ in ()).throw(RuntimeError('no yahoo'))
    st = {}; saved = []
    t = int(datetime(2026, 12, 9, 15, 46, tzinfo=NY).timestamp())
    for k in range(10):
        wcb.step(st, t + 60 * k, 376 + k, 390, stock_px=None, choose_contract=None, opt_px=None, tv_bars=bad,
                 log=lambda *a: None, save=lambda s, m: saved.append(m))
    assert len(calls) == 3 * len(wcb.SYMS), len(calls)                # 3 محاولات بس
    assert st['wcb']['scans']['2026-12-09']['error'] and saved


def test_step_exit_day3_loss():
    st = {'wcb': {'trades': [dict(key='k', day='2026-12-07', symbol='AMD', side='C', entry=100, ibs=0.1, rsi2=5, weak=3,
                                  closes_seen=2, expiry='2026-12-24', strike=100, opt_entry=5.0, opt_entry_at=0)], 'scans': {'2026-12-10': {}}}}
    t = int(datetime(2026, 12, 10, 15, 59, tzinfo=NY).timestamp())
    wcb.step(st, t, 389, 390, stock_px=lambda s: 95.0, choose_contract=None, opt_px=lambda *a: 3.0,
             tv_bars=None, log=lambda *a: None, save=lambda *a: None)
    r = st['wcb']['trades'][0]
    assert r['why'] == 'اليوم الثالث' and r['opt_usd'] == round(-200 - 2 * m.COMM)


if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_'): f(); n += 1; print('✅', k)
    print(f'{n} اختبار نجحت')
