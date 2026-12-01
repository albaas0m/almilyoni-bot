"""أوامر مقترحة بموافقة أحمد (1 ديسمبر 2026).

لما تجي إشارة ويختار البوت العقد، يجهّز أمر شراء مقترح (ميزانية 500$) ويرسله لأحمد على تيليجرام مع زرين: موافق / رفض.
ولما الصفقة توصل الهدف أو الوقف أو نهاية الجلسة، يجهّز أمر البيع بنفس الطريقة.

الأمان (ما ينرسل أي أمر بدون موافقة صريحة):
  1) الميزة كلها تشتغل بس إذا فيه ملف orders_on وسر TG_TOKEN.
  2) التنفيذ نفسه مقفول إلا بملف execute_on — بدونه الموافقة تتسجل بس وما ينرسل شي لأبيان.
  3) ما فيه إلا مكان واحد في الكود ينادي place_order (_send_to_broker)، ويتأكد قبلها: الحالة "approved"،
     والموافقة جت من محادثة أحمد المربوطة، وخلال صلاحية الأمر (5 دقايق للشراء)، والأمر ما انرسل قبل.
  4) قبل الإرسال يعيد سعر العقد من أبيان: إذا تحرك أكثر من 10% يلغي الأمر.
  5) أبيان نفسه يطلب تأكيد أحمد في تطبيقه قبل ما يوصل الأمر للسوق.
الربط بتيليجرام: أحمد يرسل للبوت "/start <رمز الربط>"، والريبو فيه بصمة الرمز بس (tg_pair.sha256)، مو الرمز.
"""
import os, json, math, time, secrets, hashlib, urllib.request
from pathlib import Path
from datetime import datetime, date
import almilyoni_weekly as m
import contract_select as cs
import abyan

ROOT = Path(__file__).resolve().parent
TG_TOKEN = os.environ.get('TG_TOKEN', '')
ENABLED = (ROOT / 'orders_on').exists() and bool(TG_TOKEN)
EXECUTE = (ROOT / 'execute_on').exists()
PAIR_FILE = ROOT / 'tg_pair.sha256'
BUDGET = 500.0                      # قرار أحمد 1 ديسمبر: ميزانية الصفقة الحقيقية 500$
BUY_TTL, SELL_TTL = 300, 900        # صلاحية الموافقة: الشراء 5 دقايق (السعر يتغير)، البيع 15 دقيقة
MAX_MOVE = 0.10                     # إذا سعر العقد تحرك أكثر من 10% بين الاقتراح والإرسال: إلغاء
SLIP = 0.03                         # سعر الحد = fmv ± 3% (أبيان يعطي سعر تقديري مو عرض/طلب)
COMM = m.COMM


def _log(*a): print(datetime.now(m.NY).strftime('%H:%M:%S'), '[أوامر]', *a, flush=True)


# ───────── تيليجرام ─────────
def tg(method, **p):
    req = urllib.request.Request(f'https://api.telegram.org/bot{TG_TOKEN}/{method}', json.dumps(p).encode(),
                                 {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        out = json.loads(r.read())
    if not out.get('ok'): raise RuntimeError(f'تيليجرام {method}: {out}')
    return out['result']


def _tgs(st): return st.setdefault('tg', {})


def _say(st, text, kb=None):
    chat = _tgs(st).get('chat')
    if not chat: _log('⚠️ تيليجرام مو مربوط (أرسل /start <رمز الربط> للبوت)'); return None
    p = dict(chat_id=chat, text=text)
    if kb: p['reply_markup'] = dict(inline_keyboard=kb)
    return tg('sendMessage', **p)['message_id']


def _edit(st, o, text):
    try: tg('editMessageText', chat_id=_tgs(st)['chat'], message_id=o['msg_id'], text=text)
    except Exception as e: _log('تعديل الرسالة فشل:', repr(e)[:120])


# ───────── أدوات الأسعار ─────────
def occ(sym, exp, side, K):
    """رمز عقد OCC اللي يقبله أبيان، مثل NVDA260819C00230000."""
    return f"{sym}{exp:%y%m%d}{side}{int(round(K * 1000)):08d}"


def tick(p): return 0.01 if p < 3 else 0.05


def limit_px(fmv, side):
    """شراء: fmv + 3% مقرّب لفوق للتكة. بيع: fmv − 3% مقرّب لتحت (أقل شي تكة وحدة)."""
    t = tick(fmv)
    if side == 'buy': return round(math.ceil(fmv * (1 + SLIP) / t - 1e-9) * t, 2)
    return round(max(t, math.floor(fmv * (1 - SLIP) / t + 1e-9) * t), 2)


def pick_500(cands, side, S, a):
    """نفس مفاضلة البوت (contract_select) بس على العقود اللي تدخل ضمن 500$."""
    pool = [c for c in cands if m.PREM_MIN <= c['price'] * 100 and limit_px(c['price'], 'buy') * 100 + COMM <= BUDGET]
    if not pool: return None, 'ما فيه عقد ضمن 500$ بين مرشحي أبيان'
    return cs.select(pool, side, S, a)


def _new_id(st):
    while True:
        i = secrets.token_hex(3)
        if i not in st.setdefault('orders', {}): return i


# ───────── الاقتراح ─────────
def propose_buy(st, rec, cands, now):
    if not ENABLED: return None
    sel, why = pick_500(cands, rec['side'], rec['entry'], rec['atr'])
    if not sel: _say(st, f"⚠️ إشارة {rec['symbol']} {'CALL' if rec['side'] == 'C' else 'PUT'} بس {why} — ما جهزت أمر."); return None
    c = sel['c']; lim = limit_px(c['price'], 'buy'); qty = max(1, int((BUDGET - COMM) // (lim * 100)))       # كم عقد يدخل في 500$ بعد العمولة
    oid = _new_id(st); cost = qty * lim * 100
    o = dict(id=oid, kind='buy', trade_key=rec['key'], symbol=rec['symbol'], side=rec['side'], exp=c['exp'].isoformat(), K=c['K'],
             occ=occ(rec['symbol'], c['exp'], rec['side'], c['K']), qty=qty, fmv=c['price'], limit=lim, created=int(now),
             expires=int(now) + BUY_TTL, status='proposed')
    st['orders'][oid] = o
    nm = 'CALL' if rec['side'] == 'C' else 'PUT'
    txt = (f"🟢 أمر شراء مقترح #{oid}\n{rec['symbol']} {nm} {c['K']:g} · انتهاء {c['exp']:%d-%m-%Y}\n"
           f"الكمية: {qty} عقد · سعر الحد: {lim:.2f} (أبيان {c['price']:.2f})\nالتكلفة: {cost:.0f}$ + عمولة\n"
           f"السهم الحين {rec['entry']:.2f} · الهدف {rec['target']:.2f} · الوقف {rec['stop']:.2f}\n"
           f"تقدير العقد: +{sel['gain'] * qty:.0f}$ عند الهدف · −{sel['loss'] * qty:.0f}$ عند الوقف · أقصى خسارة {cost:.0f}$\n"
           f"الموافقة صالحة 5 دقايق." + ('' if EXECUTE else '\n(التنفيذ مقفول حالياً: الموافقة تتسجل بس)'))
    o['msg_id'] = _say(st, txt, [[dict(text='✅ موافق — اشترِ', callback_data=f'ok:{oid}'), dict(text='❌ رفض', callback_data=f'no:{oid}')]])
    _log('اقتراح شراء', oid, o['occ'], qty, lim)
    return o


def propose_sell(st, rec, fmv, now):
    """الصفقة طلعت (هدف/وقف/نهاية الجلسة): إذا فيه أمر شراء حقيقي انرسل لها، نجهّز أمر البيع."""
    if not ENABLED: return None
    buy = next((o for o in st.get('orders', {}).values() if o['kind'] == 'buy' and o['trade_key'] == rec['key'] and o['status'] == 'sent'), None)
    if not buy: return None
    if any(o['kind'] == 'sell' and o.get('buy_id') == buy['id'] and o['status'] in ('proposed', 'approved', 'sent') for o in st['orders'].values()): return None
    fmv = fmv or buy['fmv']; lim = limit_px(fmv, 'sell'); oid = _new_id(st)
    o = dict(id=oid, kind='sell', buy_id=buy['id'], trade_key=rec['key'], symbol=buy['symbol'], side=buy['side'], exp=buy['exp'], K=buy['K'],
             occ=buy['occ'], qty=buy['qty'], fmv=fmv, limit=lim, created=int(now), expires=int(now) + SELL_TTL, status='proposed')
    st['orders'][oid] = o
    pl = (lim - buy['limit']) * 100 * buy['qty']
    txt = (f"🔴 أمر بيع مقترح #{oid} ({rec.get('why', '')})\n{buy['symbol']} {'CALL' if buy['side'] == 'C' else 'PUT'} {buy['K']:g} · {buy['qty']} عقد\n"
           f"سعر الحد: {lim:.2f} (أبيان {fmv:.2f}) · تقدير الربح/الخسارة: {pl:+.0f}$\nالموافقة صالحة 15 دقيقة." +
           ('' if EXECUTE else '\n(التنفيذ مقفول حالياً)'))
    o['msg_id'] = _say(st, txt, [[dict(text='✅ موافق — بِع', callback_data=f'ok:{oid}'), dict(text='❌ رفض', callback_data=f'no:{oid}')]])
    _log('اقتراح بيع', oid, o['occ'], o['qty'], lim)
    return o


# ───────── الموافقة والتنفيذ ─────────
def poll(st, now):
    """كل دقيقة وقت السوق: يقرا ردود تيليجرام (ربط، موافقة، رفض) وينهي الاقتراحات اللي خلص وقتها."""
    if not ENABLED: return
    t = _tgs(st)
    for u in tg('getUpdates', offset=t.get('offset', 0), timeout=0, allowed_updates=['message', 'callback_query']):
        t['offset'] = u['update_id'] + 1
        if 'message' in u: _pair(st, u['message'])
        elif 'callback_query' in u: _callback(st, u['callback_query'], now)
    for o in st.get('orders', {}).values():
        if o['status'] == 'proposed' and now > o['expires']:
            o['status'] = 'expired'; _edit(st, o, f"⌛ الأمر #{o['id']} انتهت صلاحيته وما انرسل.")


def _pair(st, msg):
    txt = (msg.get('text') or '').strip(); t = _tgs(st)
    if not txt.startswith('/start') or t.get('chat'): return
    code = txt.split(maxsplit=1)[1].strip() if ' ' in txt else ''
    want = PAIR_FILE.read_text().strip() if PAIR_FILE.exists() else ''
    if want and hashlib.sha256(code.encode()).hexdigest() == want:
        t['chat'] = msg['chat']['id']; _say(st, '✅ انربطت. أي أمر مقترح بيوصلك هنا، وما ينرسل شي بدون موافقتك.')
        _log('تيليجرام انربط')


def _callback(st, q, now):
    t = _tgs(st); ok = q.get('from', {}).get('id') == t.get('chat') and q.get('message', {}).get('chat', {}).get('id') == t.get('chat')
    act, _, oid = (q.get('data') or '').partition(':'); o = st.get('orders', {}).get(oid)
    note = 'تم'
    if not ok: note = 'غير مسموح'
    elif not o or o['status'] != 'proposed': note = 'هذا الأمر انتهى أو انرد عليه'
    elif now > o['expires']: o['status'] = 'expired'; note = 'انتهت الصلاحية'; _edit(st, o, f"⌛ الأمر #{oid} انتهت صلاحيته وما انرسل.")
    elif act == 'no': o['status'] = 'rejected'; note = 'انرفض'; _edit(st, o, f"❌ رفضت الأمر #{oid}. ما انرسل شي.")
    elif act == 'ok':
        o.update(status='approved', approved_by=q['from']['id'], approved_at=int(now)); note = 'انقبل'
        execute(st, o, now)
    try: tg('answerCallbackQuery', callback_query_id=q['id'], text=note)
    except Exception: pass


def execute(st, o, now):
    if not EXECUTE:
        o['status'] = 'approved_no_exec'; _edit(st, o, f"☑️ وافقت على #{o['id']} — بس التنفيذ مقفول، فما انرسل لأبيان."); return
    try: fmv = abyan.option_price(o['symbol'], o['exp'], o['side'], o['K'])
    except Exception: fmv = None
    if not fmv or abs(fmv - o['fmv']) / o['fmv'] > MAX_MOVE:
        o['status'] = 'cancelled_price'; o['fmv_check'] = fmv
        _edit(st, o, f"⛔ ألغيت #{o['id']}: سعر العقد تغيّر ({o['fmv']:.2f} ← {fmv or 0:.2f}). ما انرسل شي."); return
    o['limit'] = limit_px(fmv, o['kind']); o['fmv_send'] = fmv
    try:
        o['broker'] = _send_to_broker(st, o, now); o['status'] = 'sent'
        _edit(st, o, f"📨 #{o['id']} انرسل لأبيان ({o['qty']} عقد بسعر حد {o['limit']:.2f}). أكّده في تطبيق أبيان.")
    except Exception as e:
        o['status'] = 'failed'; o['error'] = repr(e)[:300]
        _edit(st, o, f"❌ #{o['id']} ما انرسل: {repr(e)[:150]}")


def _send_to_broker(st, o, now):
    """المكان الوحيد اللي ينادي place_order. أي شرط ناقص = ما ينرسل."""
    t = _tgs(st)
    assert EXECUTE, 'التنفيذ مقفول'
    assert o['status'] == 'approved', 'الأمر مو موافق عليه'
    assert t.get('chat') and o.get('approved_by') == t['chat'], 'الموافقة مو من محادثة أحمد'
    assert o['approved_at'] <= o['expires'] and now <= o['expires'] + 60, 'الموافقة بعد انتهاء الصلاحية'
    assert not o.get('broker'), 'انرسل قبل'
    return abyan.call('place_order', dict(symbol=o['occ'], side=o['kind'], asset_class='us_option', type='limit',
                                          limit_price=f"{o['limit']:.2f}", qty=str(o['qty']), time_in_force='day',
                                          symbol_nav=o['fmv_send']))


if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['pair']:      # يطلع رمز ربط جديد ويحفظ بصمته بس
        code = secrets.token_hex(4); PAIR_FILE.write_text(hashlib.sha256(code.encode()).hexdigest() + '\n'); print(code)
