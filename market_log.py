"""Paper observations only. Store one encrypted file per NY session."""
import json, time, math, urllib.request, statistics
from pathlib import Path
from datetime import datetime, date
from concurrent.futures import ThreadPoolExecutor
from cryptography.fernet import Fernet
import base64, hashlib, hmac
import almilyoni_weekly as m
import contract_select as cs

ROOT = Path(__file__).resolve().parent
SYMS = m.ALL_TRADE_SYMBOLS
def ny(t):
    return datetime.fromtimestamp(t, m.NY)

def cipher(key):
    raw = hmac.digest(key, b'almilyoni/market-log/v1', hashlib.sha256)
    return Fernet(base64.urlsafe_b64encode(raw))

def bars(sym, end):
    url = f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=5m'
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=7) as res:
        r = json.load(res)['chart']['result'][0]
    q = r['indicators']['quote'][0]
    out = []
    for i,t in enumerate(r['timestamp']):
        if t % 300 or t+300>end: continue
        vals=[q[k][i] for k in ('open','high','low','close','volume')]
        if None not in vals: out.append(dict(t=t, **dict(zip('ohlcv',vals))))
    if len(out)<60 or out[-1]['t']!=end-300: raise ValueError('stale')
    f=l=out[0]['c']; vol=pv=0; day=None
    for x in out:
        d=ny(x['t']).date()
        if day!=d: day=d; vol=pv=0
        vol+=x['v']; pv+=x['v']*(x['c']+x['h']+x['l'])/3
        f+=(x['c']-f)/5; l+=(x['c']-l)/11
        x.update(w=pv/vol if vol else x['c'], fast=f, slow=l, day=str(day))
    return out

def rules(b,spy):
    x=b[-1]; p=b[-2]; today=[a for a in b if a['day']==x['day']]
    if len(today)<7 or x['t']-b[-7]['t']!=1800: return [],{}
    c=x['c']; v=x['v']/max(1,statistics.mean(q['v'] for q in b[-21:-1]))
    s=1 if x['fast']>x['slow'] else -1
    meta=dict(close=c,relative_volume=v,vwap=x['w'],ema9=x['fast'],ema21=x['slow'],spy=spy[-1]['c'],spy_vwap=spy[-1]['w'])
    if v<1.5 or min(s*(x['fast']-x['slow']),s*(c-x['w']),s*(spy[-1]['c']-spy[-1]['w']))<=0: return [],meta
    hi='h' if s==1 else 'l'; lo='l' if s==1 else 'h'
    edge=lambda a:max(s*j[hi] for j in a)
    prev=b[-7:-1]; level=edge(b[-8:-2]); opening=edge(today[:3])
    ret=s*(c/b[-7]['c']-spy[-1]['c']/spy[-7]['c'])
    def rsi(j):
        z=[s*(a['c']-d['c']) for a,d in zip(b[j-13:j+1 or None],b[j-14:j])]
        return sum(max(0,u) for u in z)/max(1e-10,sum(abs(u) for u in z))
    tests={'breakout':s*c>edge(prev),'reclaim':s*(p['c']-p['w'])<=0,
        'opening15':s*p['c']<=opening<s*c,
        'vwap_pullback':s*(p['c']-p['w'])>0 and s*(x[lo]-x['w'])<=0,
        'ema_pullback':s*(x[lo]-x['fast'])<=0<s*(c-x['fast']),
        'sweep':s*x[lo]<min(s*j[lo] for j in prev)<s*c,
        'retest':len(today)>=8 and s*p['c']>level and s*x[lo]<=level<s*c,
        'relative_strength':ret>0.005,
        'rsi_divergence':s*c<s*b[-7]['c'] and rsi(-1)>rsi(-7),
        'multi_5_15':(x['t']+300)%900==0 and s*(c-b[-4]['c'])>0 and s*(c-p['c'])>0}
    return [(k,'C' if s==1 else 'P') for k,val in tests.items() if val],meta

def quote(call,r):
    typ='call' if r['side']=='C' else 'put'
    x=call('get_current_price',dict(symbol=r['symbol'],asset_class='us_option',
           option_type=typ,expiration_date=r['expiry'],strike_price=r['strike']))
    if (x.get('symbol'),x.get('option_type'),x.get('expiration_date'),float(x['strike_price'])) != (r['symbol'],typ,r['expiry'],r['strike']): raise ValueError('contract mismatch')
    price=float(x['fmv'])
    if not math.isfinite(price) or price<=0: raise ValueError('price')
    return dict(at=int(time.time()),fmv=price,bid=x.get('bid'),ask=x.get('ask'),volume=x.get('volume'),oi=x.get('open_interest'))

def choose(call,r):
    day=ny(r['signal']).date(); sym=r['symbol']; side=r['side']; S=r['metrics']['close']
    dates=[date.fromisoformat(d) for d in call('browse_options_chain',dict(symbol=sym))['expiration_dates']]
    exps=sorted(d for d in dates if 2<=(d-day).days<=7)
    if not exps: return 'no_expiry'
    exp=exps[0]; typ='call' if side=='C' else 'put'
    chain=call('browse_options_chain',dict(symbol=sym,expiration_date=str(exp),type=typ,limit=250))
    ks=sorted({float(q['strike_price']) for q in chain['contracts']},key=lambda k:abs(k-S))
    for k in ks[:3]:
        if time.time()-r['signal']>110: return 'late'
        candidate=dict(r,expiry=str(exp),strike=k)
        q=quote(call,candidate)
        a=cs.make_cand(exp,side,k,q['fmv'],S,q['at'])
        if q['at']-r['signal']>120: return 'late'
        if a and .5<=q['fmv']<=1.5 and .4<=abs(a['delta'])<=.6:
            r.update(expiry=str(exp),strike=k,entry=q,delta_model=a['delta'],iv_model=a['iv'])
            return 'observed'
    return 'no_match_top3'

def follow(r,call,now,close):
    if not r.get('entry'): return False
    changed=False
    for n in (5,10,15):
        key=f'm{n}'; due=r['entry']['at']+60*n
        if key in r or now<min(close,due): continue
        if now>=close or now-due>90:
            q={'status':'closed' if now>=close else 'missed'}
        else:
            try: q=quote(call,r)
            except (Exception,SystemExit): continue
            q['lag_sec']=q['at']-due
            if q['lag_sec']>90 or q['at']>=close: q={'status':'late','at':q['at']}
            else: q['gross_fmv_usd']=round(100*(q['fmv']-r['entry']['fmv']),3)
        r[key]=q; changed=True
    return changed

def trend15(sym,b,spy,end):
    if end%900: return []
    def group(rows):
        bucket={}; out=[]
        for q in rows: bucket.setdefault(q['t']//900*900,[]).append(q)
        for t,l in bucket.items():
            if len(l)==3: out.append(dict(t=t,o=l[0]['o'],h=max(j['h'] for j in l),l=min(j['l'] for j in l),c=l[-1]['c'],v=sum(j['v'] for j in l)))
        return out
    a=group(b); market=group(spy)
    if len(a)<65 or not market or a[-1]['t']!=end-900 or market[-1]['t']!=end-900: return []
    z,sigs,_=m.ut_zlsma(a); s=sigs[-1]; x=a[-1]
    mins=ny(end).hour*60+ny(end).minute-570
    if not s or mins>330 or x['v']<(1.2 if mins<=120 else 2)*statistics.mean(y['v'] for y in a[-21:-1]):return []
    if min(s*(x['c']-z[-1]),s*(x['c']-m.session_info(a)[1][-1]),s*(market[-1]['c']-m.session_info(market)[1][-1]))<=0:return []
    req=urllib.request.Request(f'https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=6mo&interval=1d',headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(req,timeout=6) as res: data=json.load(res)['chart']['result'][0]
    closes=[c for t,c in zip(data['timestamp'],data['indicators']['quote'][0]['close']) if c and ny(t).date()<ny(end).date()]
    if len(closes)<50: raise ValueError('daily')
    ema=closes[0]
    for c in closes[1:]: ema+=(c-ema)*2/51
    return [('trend15','C' if s==1 else 'P')] if s*(x['c']-ema)>0 else []

def scan(end):
    with ThreadPoolExecutor(4) as pool:
        futures={k:pool.submit(bars,k,end) for k in ['SPY']+SYMS}
    issues=[]; entries=[]
    for k in SYMS:
        try:
            b=futures[k].result(); spy=futures['SPY'].result()
            hits,meta=rules(b,spy)
            try: hits+=trend15(k,b,spy,end)
            except Exception: issues.append(k+'-trend')
            for name,side in hits:
                entries.append(dict(rule=name,signal=end,symbol=k,side=side,metrics=meta or {'close':b[-1]['c']}))
        except Exception: issues.append(k)
    return entries,issues

class Recorder:
    def __init__(self,root,secret):
        self.root=root; self.box=cipher(secret); self.file=None
        self.worker=ThreadPoolExecutor(1); self.job=None
    def flush(self):
        tmp=self.file.with_suffix('.tmp')
        tmp.write_bytes(self.box.encrypt(json.dumps(self.db,allow_nan=False).encode()))
        tmp.replace(self.file)
    def tick(self,st,now,close,call,log):
        path=self.root/('quotes-'+str(ny(now).date())+'.enc')
        if path!=self.file:
            self.db=json.loads(self.box.decrypt(path.read_bytes())) if path.exists() else dict(records={},scans={},version=1)
            self.file=path
        rows=self.db['records']; scans=self.db['scans']; changed=False
        for t in st['trades']:
            if t.get('day')!=str(ny(now).date()) or t.get('src')!='أبيان لحظي': continue
            key='original-'+t['key']
            if key in rows: continue
            rows[key]=dict(rule='original',signal=t['t_entry'],symbol=t['symbol'],side=t['side'],expiry=t['expiry'],strike=t['strike'],
                entry=dict(fmv=t['opt_entry'],at=t['opt_entry_at']),status='existing_bot',stock=t['entry'])
            changed=True
        for r in rows.values():
            if follow(r,call,int(time.time()),close): changed=True
        end=int(now)//300*300
        if not self.job and str(end) not in scans and 0<=now-end<105 and now<close-60 and ny(end).hour*60+ny(end).minute>=575:
            self.job=(end,self.worker.submit(scan,end))
        if self.job and self.job[1].done():
            stamp,future=self.job; self.job=None
            found,errors=future.result(); scans[str(stamp)]=errors; changed=True
            log('market-log scan',stamp,'signals',len(found),'unavailable',len(errors))
            for r in found:
                prefix=r['rule']+'-'+r['symbol']+'-'
                if any(k.startswith(prefix) and stamp-v['signal']<900 for k,v in rows.items()):continue
                key=prefix+str(stamp)
                r['status']='pending'; rows[key]=r
        if changed:self.flush()
        until=time.time()+13
        for r in rows.values():
            if r['status']!='pending':continue
            if time.time()>=close or time.time()-r['signal']>110:r['status']='late'
            else:
                same=next((x for x in rows.values() if x['signal']==r['signal'] and x['symbol']==r['symbol'] and x['side']==r['side'] and x['status']=='observed'),None)
                if same:
                    for k in ('entry','expiry','strike','delta_model','iv_model'):r[k]=same[k]
                    r['status']='observed'
                elif time.time()>until:break
                else:
                    try:r['status']=choose(call,r)
                    except (Exception,SystemExit) as exc:r['status']='error_'+type(exc).__name__
            self.flush(); changed=True
        return changed
