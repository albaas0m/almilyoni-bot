"""Local export for repository owner. Supply existing ABYAN_KEY in the environment only."""
import sys, csv, json
from pathlib import Path
import abyan
from market_log import cipher, ny

def export(paths):
    box=cipher(abyan._key())
    w=csv.writer(sys.stdout)
    w.writerow(['rule','symbol','side','signal_NY','expiry','strike','status','entry_NY','fmv','delta_model','iv_model','minutes','sample_NY','lag_sec','sample_status','fmv_later','gross_fmv_usd','bid','ask'])
    for path in paths:
        db=json.loads(box.decrypt(Path(path).read_bytes()))
        for r in db['records'].values():
            e=r.get('entry',{})
            for n in (5,10,15):
                q=r.get('m'+str(n),{})
                w.writerow([r['rule'],r['symbol'],r['side'],ny(r['signal']),r.get('expiry'),r.get('strike'),r['status'],ny(e['at']) if e else '',e.get('fmv'),r.get('delta_model'),r.get('iv_model'),n,ny(q['at']) if q.get('at') else '',q.get('lag_sec'),q.get('status','ok' if 'fmv' in q else 'missing'),q.get('fmv'),q.get('gross_fmv_usd'),q.get('bid'),q.get('ask')])
if __name__=='__main__':export(sys.argv[1:])
