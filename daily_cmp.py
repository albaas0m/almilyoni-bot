"""(20 ديسمبر، طلب أحمد: "سجّله أسبوع") مقارنة العقد اليومي — للمقارنة بس، ما يغيّر دخول ولا خروج البوت.

مع كل دخول حي، البوت يسجل كمان أقرب عقد ينتهي من اليوم (أبيان يعرض تواريخ الاثنين/الأربعاء/الجمعة، فالثلاثاء والخميس يكون عقد بكرة)
بسعره من أبيان لحظة الدخول، ولحظة خروج الصفقة الأساسية (نفس الهدف/الوقف/نهاية الجلسة) يسجل سعره من أبيان.
اختيار السترايك: نبدأ من أقرب سترايك للسعر؛ إذا غالي (فوق 1000$ مع العمولة) نبعد خارج النقود، وإذا أرخص من 100$ نقرّب داخل النقود.
يشتغل بس من FROM لين UNTIL (أسبوع)، وبعدها يوقف لحاله. أي خطأ هنا ما يأثر على الصفقة الأساسية.
"""
from datetime import date, datetime

FROM, UNTIL = '2026-12-21', '2026-12-31'      # 21–24 ديسمبر، ومدّدها أحمد (26 ديسمبر) أسبوع ثاني لين 31 ديسمبر (1 يناير عطلة)
MAX_STEPS = 12                                # كم سترايك نجرب قبل ما نتوقف
FRESH_SEC = 600                               # بس للدخول الحي (مو التسجيل بأثر رجعي، سعره القديم ما ينعرف)


def active(day_iso): return FROM <= day_iso <= UNTIL


def nearest_expiry(exps, d0):
    ds = sorted(date.fromisoformat(x) for x in exps)
    return next((x for x in ds if x >= d0), None)


def pick(sym, side, S, d0, call, opt_px, budget, prem_min, comm):
    """يرجع dict(d0_expiry, d0_strike, d0_entry) أو None. call = abyan.call، opt_px(sym, exp, side, K)."""
    exp = nearest_expiry(call('browse_options_chain', dict(symbol=sym))['expiration_dates'], d0)
    if exp is None: return None
    typ = {'C': 'call', 'P': 'put'}[side]
    ks = sorted({float(c['strike_price']) for c in call('browse_options_chain', dict(symbol=sym, expiration_date=exp.isoformat(), type=typ, limit=250)).get('contracts', [])})
    if not ks: return None
    i = min(range(len(ks)), key=lambda j: abs(ks[j] - S))
    otm = 1 if side == 'C' else -1                 # خارج النقود: الكول لفوق والبوت لتحت
    went = 0
    for _ in range(MAX_STEPS):
        if not 0 <= i < len(ks): return None
        p = opt_px(sym, exp, side, ks[i])
        if p is None: i += (went or otm); continue  # سترايك بدون سعر: نكمل بنفس الاتجاه
        if p * 100 + comm > budget: d = otm         # غالي: نبعد
        elif p * 100 < prem_min: d = -otm           # رخيص: نقرّب
        else: return dict(d0_expiry=exp.isoformat(), d0_strike=ks[i], d0_entry=p)
        if went and d != went: return None          # ما فيه سترايك بينهم يدخل المدى
        went = d; i += d
    return None


def on_exit(r, opt_px, comm):
    """يسجل سعر العقد اليومي لحظة خروج الصفقة الأساسية."""
    if not r.get('d0_strike') or r.get('d0_exit_done'): return
    p = opt_px(r['symbol'], date.fromisoformat(r['d0_expiry']), r['side'], r['d0_strike'])
    r['d0_exit_done'] = True; r['d0_exit'] = p
    r['d0_usd'] = None if p is None else round((p - r['d0_entry']) * 100 - 2 * comm)


def week_lines(tr, mon, fri):
    ts = [t for t in tr if str(mon) <= t.get('day', '') <= str(fri) and t.get('d0_strike')]
    if not ts: return []
    both = [t for t in ts if t.get('d0_usd') is not None and t.get('opt_usd') is not None]
    L = ['', '### مقارنة العقد اليومي (تجربة أسبوع، بأسعار أبيان)']
    if both:
        a = sum(t['d0_usd'] for t in both); b = sum(t['opt_usd'] for t in both)
        v = 'نجح لأن' if a > b else 'فشل لأن'
        L.append(f"**{v} العقد اليومي {a:+,.0f}$ مقابل العقد الحالي {b:+,.0f}$** على {len(both)} صفقة (نفس الدخول والخروج).")
    for t in ts:
        res = f"{t['d0_usd']:+,.0f}$" if t.get('d0_usd') is not None else ('مفتوحة' if not t.get('t_exit') else 'ما رجع سعر')
        cur = f"{t['opt_usd']:+,.0f}$" if t.get('opt_usd') is not None else '—'
        L.append(f"- {t['day']} {t['symbol']} {t['side']}: يومي {t['d0_strike']:g} ينتهي {t['d0_expiry'][5:]} سعره {t['d0_entry'] * 100:,.0f}$ → {res} | الحالي {cur}")
    return L
