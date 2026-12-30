"""Black-box compatibility with independent senders and readers of both file formats."""
import json
import random
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from check import expect, environment, switch


def instant(at):
    return datetime.fromisoformat(at)


def business(at, zone):
    return instant(at).astimezone(ZoneInfo(zone)).date().isoformat()


def v2(e):
    t = instant(e['at'])
    return dict(order=e['order'], id=e['id'], unix=int(t.timestamp()),
                offset=int(t.utcoffset().total_seconds()), units=e['units'],
                damaged=e['damaged'], ack=e['ack'])


def compare(r, order, events, capacity, zone=None, day=''):
    path = '/v1/orders/'+order if not zone else '/v2/orders/'+order+'?zone='+zone+'&day='+day
    status, result = r.api(path)
    if status != 200:
        raise AssertionError((path, status))
    expected = [dict(e,day=business(e['at'],zone or 'Asia/Shanghai')) for e in events]
    rows = [e for e in expected if not day or e['day']==day]
    wanted = {e['id']:e['damaged'] for e in rows if e['damaged']}
    received = sum(e['units'] for e in events)
    expect('P1 '+path, (result['ordered'],result['received'],result['open'],len(result['events'])),
           (capacity,received,capacity-received,len(rows)))
    if result['issues'] != wanted:
        raise AssertionError(('issues',wanted,result['issues']))
    for actual, row in zip(result['events'],rows):
        for key,value in row.items():
            if key=='at':
                if instant(actual[key])==instant(value):
                    continue
            if actual[key]!=value:
                raise AssertionError((path,key,row,actual))
    print('P1 PASS every event and discrepancy',len(rows))


def challenge(r, seed, original):
    rng = random.Random(seed)
    print('P1 seed',seed,flush=True)
    r.stop()
    order = 'LOT-'+str(rng.randrange(10000,90000))
    capacity = rng.randrange(4000,8000)
    events = []
    anchors = ['2026-11-01T08:30:00Z','2026-11-01T09:30:00Z','2026-11-01T09:30:00Z',
               '2026-03-08T07:59:59Z','2026-03-08T08:00:00Z','2026-03-09T06:59:59Z',
               '2026-03-09T07:00:00Z','2026-11-02T07:59:59Z','2026-11-02T08:00:00Z',
               '2024-02-29T18:15:00Z','2026-01-01T00:00:00+05:45']
    for i in range(256):
        at = anchors[i] if i<len(anchors) else (
            datetime(2026,1,1,tzinfo=timezone.utc)+timedelta(seconds=rng.randrange(31536000))
        ).isoformat().replace('+00:00','Z')
        n = rng.randrange(1,9)
        events.append(dict(order=order,id=order+'-'+str(i),at=at,units=n,damaged=rng.randint(0,n),
                           ack=bool(i%2),day=business(at,'Asia/Shanghai')))
    data = dict(version=1,orders={order:capacity},events=events)
    r.db.write_text(json.dumps(data),encoding='utf-8')
    candidate = r.exe
    r.start()
    compare(r,order,events,capacity)
    switch(r,2)
    for zone, day in [('America/Los_Angeles','2026-11-01'),('America/Los_Angeles','2026-03-08'),
                      ('Asia/Kathmandu','2024-03-01'),('UTC',''),('Asia/Shanghai','')]:
        compare(r,order,events,capacity,zone,day)
    clock = time.monotonic()
    for _ in range(25):
        code, view = r.api('/v2/orders/'+order+'?zone=Asia/Kathmandu')
        if code!=200 or len(view['events'])!=256:
            raise AssertionError('incomplete projection')
    elapsed = time.monotonic()-clock
    print('P1 25 queries / 256 events in ms',round(elapsed*1000))
    expect('P1 budget <10s',elapsed<10,True)
    item = dict(order=order,id='NEW-'+order,at='2026-12-31T16:00:00Z',units=7,damaged=2)
    expect('P1 v2 incremental',r.api('/v2/receipts',item)[0],201)
    events.append(dict(item,day='2027-01-01',ack=False))
    r.stop()
    exported = json.loads(r.db.read_text(encoding='utf-8'))
    if 'events' in exported or exported.get('version')!=2 or exported.get('orders')!=data['orders']:
        raise AssertionError('invalid V2 transfer envelope')
    rows = [v2(e) for e in events]
    if exported.get('timeline')!=rows:
        raise AssertionError('V2 transfer timeline mismatch')
    print('P1 PASS portable epoch ledger',len(rows))
    rows[-1]['ack']=True
    events[-1]['ack']=True
    r.db.write_text(json.dumps(dict(version=2,orders=data['orders'],timeline=rows)),encoding='utf-8')
    r.start()
    compare(r,order,events,capacity)
    switch(r,1)
    r.start(original)
    compare(r,order,events,capacity)
    extra = dict(item,id='LEGACY-'+order,units=5)
    expect('P1 starter adds after rollback',r.api('/v1/receipts',extra)[0],201)
    events.append(dict(extra,day='2027-01-01',ack=False))
    r.start(candidate)
    switch(r,2)
    compare(r,order,events,capacity,'America/Los_Angeles')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder, environment(folder) as r:
        r.exe = r.build(sys.argv[1])
        challenge(r,20014,r.build('workspace','origin'))
