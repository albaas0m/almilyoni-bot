"""(16 ديسمبر 2026، قرار أحمد) استراتيجية "ارتداد الإغلاق الضعيف الجماعي" — تداول ورقي للمقارنة مع البوت، بأسعار أبيان اللحظية.

الاختبار (تقرير 16 ديسمبر): 2022–2026 على الأسهم الثمانية، 348 صفقة، نجاح 73%، عامل ربح 2.0، رابحة كل سنة.
القواعد:
  1) الساعة 15:45 نيويورك (أو قبل الإغلاق المبكر بربع ساعة): لكل سهم موقع السعر في مدى اليوم = (السعر − أدنى اليوم) ÷ (أعلى اليوم − أدنى اليوم).
  2) إذا 3 أسهم أو أكثر موقعها < 0.15 → CALL على أقل سهمين في RSI(2) اليومي (مع إغلاق اليوم الحالي).
  3) العقد من أبيان (نفس اختيار البوت: ~14 يوم، 100–1000$).
  4) الخروج: أول إغلاق يكون فيه العقد رابح بعد العمولة، وإلا إغلاق اليوم الثالث.
الصفقات تنحفظ في live.json تحت 'wcb' (منفصلة عن صفقات البوت) — ما تأثر على البوت ولا على تقريره.
"""
import json, math, urllib.request
from datetime import datetime, date

import almilyoni_weekly as m

NY = m.NY
SYMS = list(m.ALL_TRADE_SYMBOLS)        # AAPL NVDA TSLA AMD AVGO LRCX TSM ARM
IBS_MAX, MIN_COUNT, PICK, MAX_DAYS = 0.15, 3, 2, 3
SIGNAL_BEFORE_CLOSE = 15                # دقايق قبل الإغلاق (390 → 15:45)


# ───────── الحساب (بدون شبكة، ينختبر لحاله) ─────────
def rsi2(closes):
    """RSI(2) بطريقة Wilder (alpha = 1/2) — نفس الباك تيست."""
    if len(closes) < 3: return None
    up = dn = None
    for a, b in zip(closes, closes[1:]):
        d = b - a; u, w = max(d, 0.0), max(-d, 0.0)
        up = u if up is None else up + (u - up) / 2
        dn = w if dn is None else dn + (w - dn) / 2
    return 100.0 if dn == 0 else 100 - 100 / (1 + up / dn)


def day_stats(bars, now, day):
    """من شموع 15د (t = بداية الشمعة UTC) المكتملة لين now: أعلى/أدنى اليوم، السعر الحالي، موقعه، RSI(2) اليومي، ATR تقريبي."""
    done = [b for b in bars if b['t'] + 900 <= now]
    by = {}
    for b in done:
        d = datetime.fromtimestamp(b['t'], NY)
        if not (570 <= d.hour * 60 + d.minute < 960): continue          # الجلسة العادية بس
        by.setdefault(d.date(), []).append(b)
    if day not in by: return None
    today = by[day]; H = max(b['h'] for b in today); L = min(b['l'] for b in today); px = today[-1]['c']
    closes = [by[d][-1]['c'] for d in sorted(by) if d < day] + [px]
    rng = [max(b['h'] for b in by[d]) - min(b['l'] for b in by[d]) for d in sorted(by)[-15:-1]]
    return dict(H=H, L=L, px=px, ibs=(px - L) / max(H - L, 1e-6), rsi2=rsi2(closes[-12:]),
                atr=(sum(rng) / len(rng)) if rng else px * 0.02, bars_today=len(today))


def pick(stats):
    """stats: {sym: day_stats}. يرجع (عدد الضعاف، [الأسهم المختارة]) حسب القاعدة."""
    weak = [s for s, x in stats.items() if x and x['ibs'] < IBS_MAX]
    if len(weak) < MIN_COUNT: return len(weak), []
    return len(weak), sorted(weak, key=lambda s: (stats[s]['rsi2'] if stats[s]['rsi2'] is not None else 50.0))[:PICK]


def should_exit(opt_now, opt_entry, closes_seen, comm=None):
    """أول إغلاق يكون فيه العقد رابح بعد العمولة، أو إغلاق اليوم الثالث."""
    comm = m.COMM if comm is None else comm
    if opt_now is not None and (opt_now - opt_entry) * 100 - 2 * comm > 0: return 'ربح'
    if closes_seen >= MAX_DAYS: return 'اليوم الثالث'
    return None


# ───────── مصادر الشموع ─────────
def yahoo_bars(sym):
    """احتياط إذا TradingView ما رد: شموع 15د من ياهو (آخر 15 يوم)."""
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=15m&range=15d'
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'}), timeout=20) as r:
        d = json.load(r)['chart']['result'][0]
    q = d['indicators']['quote'][0]; out = []
    for i, t in enumerate(d['timestamp']):
        if None in (q['open'][i], q['high'][i], q['low'][i], q['close'][i]): continue
        out.append(dict(t=t, o=q['open'][i], h=q['high'][i], l=q['low'][i], c=q['close'][i], v=q['volume'][i] or 0))
    return out


def fetch_stats(now, day, tv_bars, log, usage=None):
    """شموع كل سهم من TradingView (طلب واحد للسهم) وإذا فشل من ياهو. يرجع ({sym: stats}, {sym: المصدر})."""
    stats, src = {}, {}
    for s in SYMS:
        x = None
        try:
            if usage is not None: usage['n'] = usage.get('n', 0) + 1
            x = day_stats(tv_bars(s), now, day); src[s] = 'TradingView'
        except Exception as e:
            log('WCB: TradingView ما رد لـ', s, repr(e)[:120], '— أجرب ياهو')
        if x is None or x['bars_today'] < 20:          # ناقص (أقل من 5 ساعات): نجرب ياهو
            try: x = day_stats(yahoo_bars(s), now, day); src[s] = 'Yahoo'
            except Exception as e: log('WCB: ياهو فشل لـ', s, repr(e)[:120])
        stats[s] = x
    return stats, src


# ───────── التشغيل داخل live_abyan (كل دقيقة وقت السوق) ─────────
def step(st, now, mins, cm, stock_px, choose_contract, opt_px, tv_bars, log, save):
    w = st.setdefault('wcb', {'trades': [], 'scans': {}})
    day = datetime.fromtimestamp(now, NY).date(); dk = day.isoformat()

    # 1) الإشارة: مرة وحدة في اليوم عند 15:45 (أو قبل الإغلاق المبكر بربع ساعة)
    if cm - SIGNAL_BEFORE_CLOSE <= mins < cm - 2 and dk not in w['scans']:
        tries = w.setdefault('tries', {}); tries = {k: v for k, v in tries.items() if k == dk}; w['tries'] = tries
        if tries.get(dk, 0) >= 3: return                # حماية حد TradingView: 3 محاولات بس باليوم (كل محاولة ≤ 8 طلبات)
        tries[dk] = tries.get(dk, 0) + 1
        stats, src = fetch_stats(now, day, tv_bars, log, st.get('tv_calls'))
        if sum(1 for x in stats.values() if x) < 6:
            log('WCB: شموع ناقصة لأكثر من سهمين (محاولة', tries[dk], 'من 3)')
            if tries[dk] >= 3: w['scans'][dk] = dict(t=int(now), weak=None, chosen=[], error='شموع ناقصة'); save(st, f'WCB: فحص {dk} فشل (شموع ناقصة)')
            return
        n, chosen = pick(stats)
        w['scans'][dk] = dict(t=int(now), weak=n, chosen=chosen,
                              ibs={s: (round(x['ibs'], 3) if x else None) for s, x in stats.items()}, src=src)
        log('WCB: الأسهم الضعيفة', n, '← المختار', chosen or 'ما فيه إشارة')
        for s in chosen:
            S = stock_px(s); x = stats[s]
            c = choose_contract(s, 'C', S, x['atr'] / 4, now)
            rec = dict(key=f'WCB-{s}-{dk}', day=dk, symbol=s, side='C', t_entry=int(now), entry=S, ibs=round(x['ibs'], 3),
                       rsi2=None if x['rsi2'] is None else round(x['rsi2'], 1), weak=n, closes_seen=0)
            if c:
                k = c['c']; rec.update(expiry=k['exp'].isoformat(), strike=k['K'], opt_entry=k['price'], opt_entry_at=int(now), src='أبيان لحظي')
                log('WCB دخول', s, k['K'], k['exp'], f"{k['price'] * 100:.0f}$")
            else:
                rec.update(t_exit=int(now), why='بدون عقد')
            w['trades'].append(rec)
        save(st, f'WCB: فحص {dk} ({n} ضعيفة)')

    # 2) الخروج: عند الإغلاق (آخر دقيقة) لكل صفقة مفتوحة من أيام سابقة
    if mins >= cm - 1 and w.get('exit_day') != dk:
        w['exit_day'] = dk; changed = False
        for r in w['trades']:
            if r.get('t_exit') or 'strike' not in r or r['day'] >= dk: continue
            r['closes_seen'] = r.get('closes_seen', 0) + 1
            p = opt_px(r['symbol'], date.fromisoformat(r['expiry']), 'C', r['strike'])
            why = should_exit(p, r['opt_entry'], r['closes_seen'])
            if why:
                r.update(t_exit=int(now), exit=stock_px(r['symbol']), opt_exit=p, why=why,
                         opt_usd=None if p is None else round((p - r['opt_entry']) * 100 - 2 * m.COMM))
                log('WCB خروج', r['symbol'], why, r['opt_usd'])
            changed = True
        if changed: save(st, f'WCB: إغلاق {dk}')


# ───────── التقرير الأسبوعي ─────────
def week_lines(st, mon, fri, bot_trades):
    tr = (st.get('wcb') or {}).get('trades', [])
    ts = [t for t in tr if str(mon) <= t['day'] <= str(fri)]
    done = [t for t in ts if t.get('opt_usd') is not None]
    bot = [t for t in bot_trades if str(mon) <= t['day'] <= str(fri) and t.get('opt_usd') is not None]
    L = ['', '## 🆚 مقارنة: استراتيجية ارتداد الإغلاق الضعيف (تداول ورقي)']
    if not ts:
        L.append('ما طلعت إشارة هالأسبوع (ما صار 3 أسهم ضعيفة مع بعض عند 3:45).')
    else:
        L += ['| اليوم | السهم | موقعه في مدى اليوم | العقد | سعر الدخول | وش صار | سعر الخروج | الربح / الخسارة |', '|---|---|---:|---|---:|---|---:|---:|']
        for t in ts:
            con = f"{t['strike']:g} ينتهي {datetime.fromisoformat(t['expiry']):%d/%m}" if t.get('strike') else 'ما لقى عقد'
            pin = f"{t['opt_entry'] * 100:,.0f}$" if t.get('opt_entry') else '—'
            if t.get('strike') and not t.get('t_exit'):
                L.append(f"|{t['day'][5:]}|{t['symbol']}|{t['ibs']:.2f}|{con}|{pin}|مفتوحة ({t.get('closes_seen', 0)} من 3 أيام)|—|—|"); continue
            pout = f"{t['opt_exit'] * 100:,.0f}$" if t.get('opt_exit') is not None else '—'
            res = '—' if t.get('opt_usd') is None else f"{'✅' if t['opt_usd'] > 0 else '❌'} {t['opt_usd']:+,.0f}$"
            L.append(f"|{t['day'][5:]}|{t['symbol']}|{t['ibs']:.2f}|{con}|{pin}|{t.get('why', '—')}|{pout}|{res}|")
    ws, bs = sum(t['opt_usd'] for t in done), sum(t['opt_usd'] for t in bot)
    L += ['', f"**الأسبوع:** الاستراتيجية الجديدة {ws:+,.0f}$ ({len(done)} صفقة مقفلة) — البوت {bs:+,.0f}$ ({len(bot)} صفقة)"]
    alld = [t for t in tr if t.get('opt_usd') is not None]
    if alld:
        L.append(f"**من بداية المقارنة:** {sum(t['opt_usd'] for t in alld):+,.0f}$ على {len(alld)} صفقة، ربحت {sum(t['opt_usd'] > 0 for t in alld)}.")
    return L
