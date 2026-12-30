import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab import environment, reset


def expect(label, actual, expected):
    ok = actual == expected
    print(label, 'PASS' if ok else 'FAIL', 'expected', expected, 'actual', actual, flush=True)
    if not ok:
        raise AssertionError(label)


def baseline(r):
    code, view = r.api('/v1/orders/PO-410')
    expect('B0 GET PO-410', (code,view['ordered'],view['received'],view['open'],
           [e['id'] for e in view['events']],view['issues']),
           (200,100,40,60,['LOT-A','LOT-B','LOT-C'],{'LOT-A':2,'LOT-C':1}))
    item = dict(order='PO-410',id='OLD-1',at='2026-03-08T02:04:00Z',units=4,damaged=1)
    expect('B0 POST legacy +4',r.api('/v1/receipts',item)[0],201)
    r.start()
    view = r.api('/v1/orders/PO-410')[1]
    expect('B0 restart', (view['received'],view['open'],view['issues'].get('OLD-1')), (44,56,1))


def calendar(r):
    for zone, day, ids in [
        ('Asia/Shanghai','2026-03-07',['LOT-A']),
        ('Asia/Shanghai','2026-03-08',['LOT-B']),
        ('America/Los_Angeles','2026-03-07',['LOT-A','LOT-B']),
        ('America/Los_Angeles','2026-03-08',['LOT-C'])]:
        path = '/v2/orders/PO-410?zone='+zone+'&day='+day
        code, v = r.api(path)
        expect('M1 '+path, code, 200)
        expect('M1 selection', ([e['id'] for e in v['events']],v['received'],v['open']),
               (ids,40,60))
        expect('M1 day', [e['day'] for e in v['events']], [day]*len(ids))


def switch(r, target):
    path = '/admin/schema'
    expect('M2 POST version '+str(target),r.api(path,{'version':target})[0],200)
    r.start()
    expect('M2 persisted',r.api(path),(200,{'version':target}))


def migrate(r):
    expect('M2 fresh',r.api('/admin/schema'),(200,{'version':1}))
    switch(r,2)
    switch(r,2)
    calendar(r)
    item = dict(order='PO-410',id='INC-1',at='2026-03-06T23:30:00-08:00',units=2,damaged=1)
    expect('M2 incremental',r.api('/v1/receipts',item)[0],201)
    for target in (2,1,1,2):
        switch(r,target)
        for path,day in [('/v1/orders/PO-410','2026-03-07'),
                         ('/v2/orders/PO-410?zone=America/Los_Angeles','2026-03-06')]:
            v = r.api(path)[1]
            expect('M2 '+path,(v['received'],v['open'],len(v['events']),v['events'][-1]['day'],v['issues']),
                   (42,58,4,day,{'LOT-A':2,'LOT-C':1,'INC-1':1}))


def writes(r):
    from concurrent.futures import ThreadPoolExecutor
    path = '/v2/receipts'
    item = dict(order='PO-520',id='DUP',at='2026-11-01T08:30:00Z',units=10,damaged=3)
    missing = dict(item)
    del missing['damaged']
    expect('W1 missing damage',r.api(path,missing)[0],400)
    expect('W1 null damage',r.api(path,dict(item,damaged=None))[0],400)
    expect('W1 malformed ID',r.api(path,dict(item,id='bad id'))[0],400)
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda _: r.api(path,item)[0],range(6)))
        expect('W1 parallel replay',sorted(codes),[200]*5+[201])
        alias = dict(item,at='2026-11-01T01:30:00-07:00')
        expect('W1 equivalent instant',r.api('/v1/receipts',alias)[0],200)
        for changes, status in [
            ({'at':'2026-11-01T01:30:00-08:00'},409),({'units':11},409),
            ({'damaged':2},409),({'order':'PO-410'},409),({'units':0},400),
            ({'damaged':11},400),({'damaged':-1},400),({'order':'NONE'},404),
            ({'id':''},400),({'at':'2026-02-29T10:00:00Z'},400),
            ({'at':'2026-01-01T00:00:00.111Z'},400),({'at':'2026-01-01T00:00:00+24:00'},400)]:
            expect('W1 invalid '+str(changes),r.api(path,dict(item,**changes))[0],status)
        tail = [dict(item,id='LAST-'+str(i),units=15) for i in range(2)]
        codes = list(pool.map(lambda x:r.api(path,x)[0],tail))
        expect('W1 competing final 15',sorted(codes),[201,409])
    r.start()
    v = r.api('/v1/orders/PO-520')[1]
    expect('W1 conservation',(v['received'],v['open'],v['issues']),
           (32,0,{'DUP':3,tail[codes.index(201)]['id']:3}))
    for q in ('zone=Local','zone=No/Such','zone=UTC&day=2026-02-29','zone='):
        expect('W1 '+q,r.api('/v2/orders/PO-410?'+q)[0],400)
    expect('W1 invalid schema',r.api('/admin/schema',{'version':3})[0],400)


def downstream(r):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic
    gate = r.gate
    slow = dict(id='WAIT',order='PO-410',at='2026-03-08T10:00:00Z',units=3,damaged=1)
    fast = dict(slow,id='FAST')
    path = '/v2/receipts'
    gate.denied = fast['id']
    expect('A1 upstream 503',r.api(path,fast)[0],502)
    gate.denied = None
    gate.slow = slow['id']
    with ThreadPoolExecutor(1) as pool:
        start = monotonic()
        blocked = pool.submit(r.api,path,slow,'dock-73')
        expect('A1 slow request reached gate',gate.entered.wait(1),True)
        expect('A1 propagated',gate.calls[-1],('/inspect','dock-73',slow))
        # Observe lock availability without placing three fsync calls on a timer.
        expect('A1 read during inspection',r.api('/v1/orders/PO-410')[1]['received'],42)
        expect('A1 read before gate closes',gate.cancelled.is_set(),False)
        expect('A1 concurrent migration',r.api('/admin/schema',{'version':1})[0],200)
        expect('A1 concurrent write',r.api('/v1/receipts',fast)[0],201)
        expect('A1 receipt during wait',r.api('/acks',{'id':'FAST'})[0],200)
        expect('A1 timeout',blocked.result()[0],504)
        elapsed = gate.cancel_time-start if gate.cancelled.wait(1) else float('inf')
        print('A1 elapsed ms',int(elapsed*1000) if elapsed<10 else 'timeout')
        expect('A1 socket reclaimed',elapsed<2,True)
    gate.slow = None
    expect('A1 missing ack',r.api('/acks',{'id':'WAIT'})[0],404)
    expect('A1 retry',r.api(path,slow)[0],201)
    gate.denied = slow['id']
    expect('A1 replay bypasses unavailable gate',r.api('/v1/receipts',slow)[0],200)
    gate.denied = None
    expect('A1 migration before delayed ack',r.api('/admin/schema',{'version':2})[0],200)
    for name in ['WAIT','FAST','LOT-B','WAIT']:
        expect('A1 confirm '+name,r.api('/acks',{'id':name})[0],200)
    switch(r,1)
    v = r.api('/v1/orders/PO-410')[1]
    expect('A1 durable acknowledgements',(v['received'],v['open'],[e['id'] for e in v['events'] if e['ack']]),
           (48,52,['LOT-A','LOT-B','LOT-C','FAST','WAIT']))


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder, environment(folder) as rig:
        reset(rig.db)
        rig.start(rig.build(sys.argv[1]))
        baseline(rig)
        rig.stop()
        reset(rig.db)
        rig.start()
        calendar(rig)
        migrate(rig)
        writes(rig)
        downstream(rig)
