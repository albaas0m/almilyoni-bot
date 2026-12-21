"""(21 ديسمبر 2026، طلب أحمد: "سجله") استراتيجية شريط المتوسطات بالعقود اليومية — تداول ورقي للمقارنة بس، بأسعار أبيان اللحظية.

الاختبار (21 ديسمبر، أسعار تقديرية، يناير–4 ديسمبر، الأسهم الثمانية): +8,545$ مقابل +2,358$ للبوت، ورابحة في نصّي السنة.
إضافة RSI جربناها وما حسّنت (أفضلها +8,210$، وRSI<70 نزّلها لـ +5,269$)، فالتسجيل بدون RSI.
القواعد (شموع 15 دقيقة، الجلسة العادية بس):
  1) الإشارة: المتوسطات EMA 8/13/21/34/55 صارت مرتبة كلها للتو (8>13>21>34>55 = CALL، والعكس = PUT)
     على شمعة مقفلة، والإغلاق فوق VWAP اليوم للـCALL (تحته للـPUT).
  2) الدخول: من 9:45 لين 11:30 نيويورك، بس الأيام اللي فيها عقد ينتهي نفس اليوم في أبيان. صفقة وحدة مفتوحة لكل سهم.
  3) العقد: ينتهي نفس اليوم، من 100$ لين 1000$ (نفس اختيار مقارنة العقد اليومي daily_cmp.pick).
  4) الوقف: السهم يتحرك ضدك 1.5 × ATR(14) لشمعة 15د. بدون هدف. وإلا يطلع 3:45 (أو قبل الإغلاق المبكر بربع ساعة).
الصفقات تنحفظ في live.json تحت 'ribbon' (منفصلة) — ما تأثر على البوت ولا على صفقاته ولا تقريره الأساسي.
يشتغل بس من FROM لين UNTIL، وبعدها يوقف لحاله. أي خطأ هنا ما يأثر على البوت.
"""
from datetime import datetime, date

import almilyoni_weekly as m
import daily_cmp

NY = m.NY
FROM, UNTIL = '2026-12-22', '2026-12-31'   # هالأسبوع فيه عقود يومية الأربعاء والخميس بس، فمددناها لين 31 ديسمبر
SYMS = list(m.ALL_TRADE_SYMBOLS)
KS = (8, 13, 21, 34, 55)
STOP_ATR, FIRST_MIN, LAST_MIN, EXIT_BEFORE = 1.5, 15, 120, 15
TV_CAP = 80                                # حد طلبات TradingView لهالتجربة في اليوم (حد الحساب 500)
SCAN_DELAY = 40                            # ثواني بعد إغلاق الشمعة


def active(day_iso): return FROM <= day_iso <= UNTIL


# ───────── الحساب (بدون شبكة، ينختبر لحاله) ─────────
def ema(v, n):
    o, e = [], None
    for x in v: e = x if e is None else e + (x - e) * 2 / (n + 1); o.append(e)
    return o


def rth(bars):
    out = []
    for b in bars:
        d = datetime.fromtimestamp(b['t'], NY)
        if 570 <= d.hour * 60 + d.minute < 960: out.append(b)
    return out


def signal(bars, now):
    """bars: شموع 15د (t = بداية الشمعة). يرجع (side 'C'/'P' أو None، ATR، آخر شمعة مقفلة t) من آخر شمعة مقفلة لين now."""
    bs = [b for b in rth(bars) if b['t'] + 900 <= now]
    if len(bs) < max(KS) + 5: return None, None, None
    c = [b['c'] for b in bs]
    E = {k: ema(c, k) for k in KS}
    tr = [bs[0]['h'] - bs[0]['l']] + [max(bs[i]['h'], bs[i - 1]['c']) - min(bs[i]['l'], bs[i - 1]['c']) for i in range(1, len(bs))]
    atr = ema(tr, 14)[-1]
    def stack(i):
        if all(E[a][i] > E[b][i] for a, b in zip(KS, KS[1:])): return 1
        if all(E[a][i] < E[b][i] for a, b in zip(KS, KS[1:])): return -1
        return 0
    day = datetime.fromtimestamp(bs[-1]['t'], NY).date()
    today = [b for b in bs if datetime.fromtimestamp(b['t'], NY).date() == day]
    pv = sum((b['h'] + b['l'] + b['c']) / 3 * b['v'] for b in today); vol = sum(b['v'] for b in today)
    vwap = pv / vol if vol else c[-1]
    s = stack(-1)
    if s and stack(-2) != s and s * (c[-1] - vwap) > 0:
        return ('C' if s == 1 else 'P'), atr, bs[-1]['t']
    return None, atr, bs[-1]['t']


def stop_hit(side, px, stop): return (px <= stop) if side == 'C' else (px >= stop)


# ───────── التشغيل داخل live_abyan (كل دقيقة وقت السوق) ─────────
def step(st, now, mins, cm, stock_px, opt_px, abyan_call, tv_bars, tv_blocked_until, log, save):
    day = datetime.fromtimestamp(now, NY).date(); dk = day.isoformat()
    if not active(dk): return
    w = st.setdefault('ribbon', {'trades': []})
    if w.get('day') != dk: w.update(day=dk, tv=0, scanned=[], exp_ok={})

    # 1) الخروج: كل دقيقة على سعر السهم من أبيان (الوقف) أو 3:45
    for r in w['trades']:
        if r.get('t_exit') or 'd0_strike' not in r: continue
        px = stock_px(r['symbol']); why = None
        if stop_hit(r['side'], px, r['stop']): why = 'وقف'
        elif mins >= cm - EXIT_BEFORE: why = 'نهاية الوقت'
        if not why: continue
        p = opt_px(r['symbol'], date.fromisoformat(r['d0_expiry']), r['side'], r['d0_strike'])
        r.update(t_exit=int(now), exit=px, why=why, opt_exit=p,
                 opt_usd=None if p is None else round((p - r['d0_entry']) * 100 - 2 * m.COMM))
        log('شريط المتوسطات خروج', r['symbol'], why, r['opt_usd'])
        save(st, f"شريط المتوسطات: خروج {r['symbol']} ({why})")

    # 2) الإشارة: بعد إغلاق كل شمعة من 9:45 لين 11:30
    b_end = (int(now) // 900) * 900; bm = datetime.fromtimestamp(b_end, NY); bmin = bm.hour * 60 + bm.minute - 570
    if not (FIRST_MIN <= bmin <= LAST_MIN) or now - b_end < SCAN_DELAY or b_end in w['scanned']: return
    if now - b_end > 300: w['scanned'].append(b_end); return          # فاتت (البوت كان واقف): ما ندخل متأخر
    w['scanned'].append(b_end)
    for s in SYMS:
        if any(r['symbol'] == s and not r.get('t_exit') for r in w['trades']): continue
        ok = w['exp_ok'].get(s)
        if ok is None:          # فيه عقد ينتهي اليوم؟ (مرة باليوم لكل سهم، من أبيان)
            try:
                exps = abyan_call('browse_options_chain', dict(symbol=s))['expiration_dates']
                ok = w['exp_ok'][s] = daily_cmp.nearest_expiry(exps, day) == day
            except Exception as e: log('شريط المتوسطات: تواريخ أبيان فشلت', s, repr(e)[:120]); continue
        if not ok: continue
        if now < tv_blocked_until() or w['tv'] >= TV_CAP: log('شريط المتوسطات: حد TradingView، أوقف الفحص اليوم'); return
        w['tv'] += 1
        try: side, atr, tb = signal(tv_bars(s), now)
        except Exception as e: log('شريط المتوسطات: شموع TradingView فشلت', s, repr(e)[:120]); continue
        if tb != b_end - 900: log('شريط المتوسطات: شموع', s, 'قديمة، أتجاهل'); continue
        if not side: continue
        S = stock_px(s); sg = 1 if side == 'C' else -1
        rec = dict(key=f'RB-{s}-{b_end}', day=dk, symbol=s, side=side, t_entry=int(now), entry=S, atr=round(atr, 4),
                   stop=round(S - sg * STOP_ATR * atr, 2))
        d0 = daily_cmp.pick(s, side, S, day, abyan_call, opt_px, m.BUDGET, m.PREM_MIN, m.COMM)
        if d0 and d0['d0_expiry'] == dk:
            rec.update(d0, d0_entry_at=int(now)); log('شريط المتوسطات دخول', s, side, d0['d0_strike'], f"{d0['d0_entry'] * 100:.0f}$")
        else:
            rec.update(t_exit=int(now), why='بدون عقد'); log('شريط المتوسطات: ما لقيت عقد يومي ضمن 100–1000$', s)
        w['trades'].append(rec)
        save(st, f"شريط المتوسطات: دخول {s} {side}")


# ───────── التقرير الأسبوعي ─────────
def week_lines(st, mon, fri, bot_trades):
    tr = (st.get('ribbon') or {}).get('trades', [])
    ts = [t for t in tr if str(mon) <= t['day'] <= str(fri)]
    if not ts and not any(active(str(d)) for d in (mon, fri)): return []
    done = [t for t in ts if t.get('opt_usd') is not None]
    bot = [t for t in bot_trades if str(mon) <= t.get('day', '') <= str(fri) and t.get('opt_usd') is not None]
    L = ['', '## 🆚 مقارنة: شريط المتوسطات بالعقود اليومية (تداول ورقي بأسعار أبيان)']
    if not ts:
        L.append('ما طلعت إشارة هالأسبوع (العقود اليومية بس الأيام اللي فيها عقد ينتهي نفس اليوم).')
    else:
        L += ['| اليوم | السهم | النوع | العقد | سعر الدخول | وش صار | سعر الخروج | الربح / الخسارة |', '|---|---|---|---|---:|---|---:|---:|']
        for t in ts:
            con = f"{t['d0_strike']:g}" if t.get('d0_strike') else 'ما لقى عقد'
            pin = f"{t['d0_entry'] * 100:,.0f}$" if t.get('d0_entry') else '—'
            pout = f"{t['opt_exit'] * 100:,.0f}$" if t.get('opt_exit') is not None else '—'
            res = '—' if t.get('opt_usd') is None else f"{'✅' if t['opt_usd'] > 0 else '❌'} {t['opt_usd']:+,.0f}$"
            st_ = t.get('why', 'مفتوحة') if t.get('t_exit') else 'مفتوحة'
            L.append(f"|{t['day'][5:]}|{t['symbol']}|{'CALL' if t['side'] == 'C' else 'PUT'}|{con}|{pin}|{st_}|{pout}|{res}|")
    a, b = sum(t['opt_usd'] for t in done), sum(t['opt_usd'] for t in bot)
    if done:
        v = 'نجح لأن' if a > b else 'فشل لأن'
        L += ['', f"**{v} شريط المتوسطات {a:+,.0f}$ ({len(done)} صفقة) مقابل البوت {b:+,.0f}$ ({len(bot)} صفقة)** هالأسبوع."]
    return L
