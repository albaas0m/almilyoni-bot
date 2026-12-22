import time,tempfile
from pathlib import Path
from unittest.mock import patch
import market_log as ml

def fake(tool,args):
    assert tool=='get_current_price'
    return dict(args,fmv=1.25)
def run():
    t=1797955200
    row=dict(symbol='AAPL',expiry='2026-12-24',strike=342.5,side='C',entry={'at':t,'fmv':1})
    for n in (5,10,15):
        stamp=t+n*60+12
        with patch.object(time,'time',return_value=stamp):
            assert ml.follow(row,fake,stamp,t+1000)
            assert row[f'm{n}']['gross_fmv_usd']==25
            assert not ml.follow(row,fake,stamp,t+1000)
    del row['m5']
    assert ml.follow(row,fake,t+400,t+1000) and row['m5']['status']=='missed'
    del row['m15']
    assert ml.follow(row,fake,t+880,t+880) and row['m15']['status']=='closed'
    with tempfile.TemporaryDirectory() as folder:
        def create():return ml.Recorder(Path(folder),b'test only')
        a=create()
        st={'trades':[dict(key='demo',src='أبيان لحظي',day=str(ml.ny(t).date()),symbol='AAPL',t_entry=t,side='C',expiry='2026-12-24',strike=342.5,opt_entry=1,opt_entry_at=t,entry=342)]}
        with patch.object(time,'time',return_value=t+190):
            assert a.tick(st,t+190,t+1800,fake,print)
        assert b'AAPL' not in a.file.read_bytes()
        b=create()
        with patch.object(time,'time',return_value=t+320),patch.object(ml,'scan',return_value=([],[])):
            assert b.tick(st,t+320,t+1800,fake,print)
            assert b.db['records']['original-demo']['m5']['lag_sec']==20
            assert len(b.db['records'])==1
    print('PASS 5/10/15, missed, closed, duplicate, encrypted restart')
if __name__=='__main__':run()
