"""اختبار الأوامر المقترحة بدون شبكة: يتأكد إن place_order ما ينادى أبداً إلا بعد موافقة صحيحة.  python3 test_orders.py"""
import hashlib
from datetime import date
import orders as o

SENT, CALLS = [], []
o.tg = lambda method, **p: (SENT.append((method, p)), {'getUpdates': UPD, 'sendMessage': {'message_id': 7}}.get(method, True))[1]
PRICE = {'v': 4.00}
def fake_call(tool, args): CALLS.append((tool, args)); return {'id': 'ord1', 'status': 'pending_confirmation'}
o.abyan.call = fake_call
o.abyan.option_price = lambda *a: PRICE['v']
o.PAIR_FILE.write_text(hashlib.sha256(b'abcd1234').hexdigest()) if False else None
CODE = 'abcd1234'; o.PAIR_FILE = type('P', (), {'exists': lambda s: True, 'read_text': lambda s: hashlib.sha256(CODE.encode()).hexdigest()})()
o.ENABLED = True
ME, OTHER = 111, 999
UPD = []
cand = dict(exp=date(2026, 12, 18), K=200.0, price=4.00, delta=0.42, iv=0.4, vol=None, oi=None, spread=None, side='C')
o.cs.select = lambda pool, side, S, a: (dict(c=pool[0], gain=120, loss=80), '') if pool else (None, 'x')
rec = dict(key='NVDA-1', symbol='NVDA', side='C', entry=199.0, target=203.0, stop=193.0, atr=2.0)
fails = 0
def check(name, cond):
    global fails; print(('✅' if cond else '❌'), name); fails += not cond
def cb(oid, act='ok', who=ME, chat=ME): return {'update_id': len(SENT) + 100, 'callback_query': {'id': 'q', 'data': f'{act}:{oid}', 'from': {'id': who}, 'message': {'chat': {'id': chat}}}}
def run(st, upd, now): UPD[:] = upd; o.poll(st, now)

st = {}
run(st, [{'update_id': 1, 'message': {'text': '/start wrong', 'chat': {'id': OTHER}}}], 1000)
check('رمز ربط غلط ما يربط', 'chat' not in st['tg'])
run(st, [{'update_id': 2, 'message': {'text': f'/start {CODE}', 'chat': {'id': ME}}}], 1000)
check('الرمز الصحيح يربط محادثة أحمد', st['tg']['chat'] == ME)
run(st, [{'update_id': 3, 'message': {'text': f'/start {CODE}', 'chat': {'id': OTHER}}}], 1000)
check('ما ينربط شخص ثاني بعده', st['tg']['chat'] == ME)

for execute in (False, True):
    o.EXECUTE = execute; CALLS.clear()
    b = o.propose_buy(st, rec, [cand], 1000)
    check(f'[تنفيذ={execute}] الاقتراح ما يرسل أمر', not CALLS)
    check('الكمية ضمن 500$', b['qty'] * b['limit'] * 100 + o.COMM <= 500 and b['qty'] == 1)
    run(st, [cb(b['id'], who=OTHER, chat=OTHER)], 1010)
    check('موافقة من شخص ثاني ما تنفذ', not CALLS and b['status'] == 'proposed')
    run(st, [cb(b['id'])], 1020)
    if execute:
        check('موافقة أحمد + التنفيذ مفتوح = أمر واحد بس', len(CALLS) == 1 and CALLS[0][0] == 'place_order' and b['status'] == 'sent')
        check('الأمر حد (limit) وكمية صح', CALLS[0][1]['type'] == 'limit' and CALLS[0][1]['qty'] == '1' and CALLS[0][1]['symbol'] == 'NVDA261218C00200000')
        run(st, [cb(b['id'])], 1030)
        check('ضغطة ثانية ما تكرر الأمر', len(CALLS) == 1)
    else:
        check('التنفيذ مقفول: الموافقة تتسجل بس', not CALLS and b['status'] == 'approved_no_exec')

o.EXECUTE = True; CALLS.clear()
b = o.propose_buy(st, dict(rec, key='NVDA-2'), [cand], 2000); run(st, [cb(b['id'], 'no')], 2010)
check('الرفض ما يرسل شي', not CALLS and b['status'] == 'rejected')
b = o.propose_buy(st, dict(rec, key='NVDA-3'), [cand], 3000); run(st, [], 3000 + o.BUY_TTL + 1); run(st, [cb(b['id'])], 3000 + o.BUY_TTL + 5)
check('بعد انتهاء الصلاحية ما ينفذ', not CALLS and b['status'] == 'expired')
b = o.propose_buy(st, dict(rec, key='NVDA-4'), [cand], 4000); PRICE['v'] = 4.6; run(st, [cb(b['id'])], 4010); PRICE['v'] = 4.0
check('السعر تحرك >10%: إلغاء بدون إرسال', not CALLS and b['status'] == 'cancelled_price')
b = o.propose_buy(st, dict(rec, key='NVDA-5'), [cand], 5000); b['status'] = 'approved'; b['approved_by'] = OTHER; b['approved_at'] = 5000
try: o._send_to_broker(st, b, 5001); ok = False
except AssertionError: ok = True
check('حارس الإرسال يرفض موافقة مو من أحمد حتى لو الحالة approved', ok and not CALLS)
check('ما فيه عقد ضمن 500$: ما يقترح', o.propose_buy(st, dict(rec, key='NVDA-6'), [dict(cand, price=6.0)], 6000) is None)

# البيع: بس لصفقة شراؤها انرسل فعلاً
CALLS.clear()
check('ما فيه بيع لصفقة ما انشرت', o.propose_sell(st, dict(rec, key='NVDA-2', why='هدف'), 5.0, 7000) is None)
s = o.propose_sell(st, dict(rec, key='NVDA-1', why='هدف'), 5.0, 7000)
check('بيع مقترح لصفقة انشرت فعلاً، بدون إرسال', s and s['kind'] == 'sell' and not CALLS)
PRICE['v'] = 5.0; run(st, [cb(s['id'])], 7010)
check('موافقة البيع = أمر بيع واحد', len(CALLS) == 1 and CALLS[0][1]['side'] == 'sell')
print('\nالنتيجة:', 'نجح كل شي' if not fails else f'فشل {fails}')
raise SystemExit(bool(fails))
