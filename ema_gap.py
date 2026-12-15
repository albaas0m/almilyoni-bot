"""(15 ديسمبر 2026، قرار أحمد: مقارنة بس) فلتر البعد عن متوسط 50 اليومي.

السبب: خسارة أسبوع 7–11 ديسمبر جت من CALL والسهم نازل بقوة وبعيد عن EMA50 اليومي (TSM مرتين) — الارتداد ما جا وضرب الوقف.
الباك تيست (يناير–4 ديسمبر، 8 أسهم، أسعار عقود تقديرية): تجاهل الإشارة لما يكون السهم أبعد من 2× متوسط المدى اليومي (14 يوم)
عن EMA50 اليومي رفع الربح من +2,248$ (161 صفقة) إلى +4,504$ (89 صفقة)، والتراجع من 4,067$ إلى 1,133$، وتحسن في نصّي السنة.
بس على 16 صفقة حقيقية بأسعار أبيان كان أسوأ (-178$ بدل +46$)، فعشان كذا يتسجل للمقارنة بس وما يمنع أي صفقة.

gap = (سعر الدخول − EMA50 أمس) ÷ ADR14 × اتجاه الصفقة: سالب = السهم عكس اتجاه الصفقة (CALL تحت المتوسط / PUT فوقه).
"""
from datetime import datetime

GAP_MAX = 2.0          # أبعد من 2× المدى اليومي = الفلتر يتجاهلها (مقارنة)
EMA_N, ADR_N = 50, 14


def daily_levels(bars, day):
    """EMA50 وADR14 من الشموع اليومية المكتملة قبل اليوم day (تاريخ نيويورك). bars: [{t,o,h,l,c}] مرتبة. يرجع (ema, adr) أو None."""
    from almilyoni_weekly import NY
    done = [b for b in bars if datetime.fromtimestamp(b['t'], NY).date() < day]
    if len(done) < EMA_N + 5: return None
    c = [b['c'] for b in done]; ema = sum(c[:EMA_N]) / EMA_N; k = 2 / (EMA_N + 1)   # نفس ta.ema في Pine (بداية SMA)
    for x in c[EMA_N:]: ema += (x - ema) * k
    adr = sum(b['h'] - b['l'] for b in done[-ADR_N:]) / ADR_N
    return (ema, adr) if adr > 0 else None


def gap(side, price, ema, adr):
    s = 1 if side in ('C', 1) else -1
    return round(s * (price - ema) / adr, 2)


def tag(rec, levels):
    """يكتب في سجل الصفقة: ema50d، adr14، ema_gap_adr، ema_gap_skip (True = الفلتر كان بيتجاهلها). levels = (ema, adr) أو None."""
    if not levels or rec.get('entry') is None: rec['ema_gap_adr'] = None; return rec
    ema, adr = levels; g = gap(rec['side'], rec['entry'], ema, adr)
    rec.update(ema50d=round(ema, 2), adr14=round(adr, 3), ema_gap_adr=g, ema_gap_skip=g < -GAP_MAX)
    return rec


def compare_lines(ts, title):
    """سطر المقارنة للتقرير: الحالي مقابل لو تجاهلنا الإشارات البعيدة. يحسب الصفقات المقفلة اللي عليها علامة بس."""
    done = [t for t in ts if t.get('opt_usd') is not None and t.get('ema_gap_adr') is not None]
    if not done: return []
    kept = [t for t in done if not t.get('ema_gap_skip')]
    cur = sum(t['opt_usd'] for t in done); new = sum(t['opt_usd'] for t in kept)
    return [f"- {title}: بالفلتر {new:+,.0f}$ على {len(kept)} صفقة (ربحت {sum(t['opt_usd'] > 0 for t in kept)}) — "
            f"بدونه {cur:+,.0f}$ على {len(done)} صفقة · تجاهل {len(done) - len(kept)}"]
