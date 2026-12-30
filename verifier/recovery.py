import json
import sys
import tempfile
from check import environment, expect, reset


def failed_publication(r):
    # Use only the disposable fixture path. A directory cannot be replaced by a file.
    r.stop()
    reset(r.db)
    r.start()
    saved = r.db.with_suffix('.saved')
    r.db.rename(saved)
    r.db.mkdir()
    try:
        body = dict(order='PO-410',id='NOSPACE',units=4,damaged=2,at='2026-07-10T10:15:00Z')
        expect('R1 storage write error',r.api('/v2/receipts',body)[0],500)
        expect('R1 storage migration error',r.api('/admin/schema',{'version':2})[0],500)
        expect('R1 storage ack error',r.api('/acks',{'id':'LOT-B'})[0],500)
        view = r.api('/v1/orders/PO-410')[1]
        expect('R1 failed publication invisible',
               (view['received'],view['events'][1]['ack'],r.api('/admin/schema')[1]['version']),
               (40,False,1))
    finally:
        r.stop()
        r.db.rmdir()
        saved.rename(r.db)
    r.start()
    expect('R1 storage restored',r.api('/v2/receipts',body)[0],201)


def reject_corruption(r):
    failed_publication(r)
    r.stop()
    reset(r.db)
    original = json.loads(r.db.read_text(encoding='utf-8'))
    for label, data in malformed(original):
        content = json.dumps(data).encode()
        r.db.write_bytes(content)
        try:
            r.start()
        except RuntimeError:
            if r.proc.poll() in (None,0):
                raise AssertionError('expected nonzero exit before serving')
            expect('R1 rejected '+label+' unmodified',r.db.read_bytes()==content,True)
        else:
            raise AssertionError('R1 accepted '+label)
        finally:
            r.stop()
    valid = dict(order='PO-410',id='EPOCH',unix=0,offset=0,units=2,damaged=0,ack=False)
    r.db.write_text(json.dumps(dict(version=2,orders=original['orders'],timeline=[valid])),encoding='utf-8')
    r.start()
    v = r.api('/v2/orders/PO-410?zone=UTC')[1]
    expect('R1 valid zero epoch', (v['events'][0]['day'],v['events'][0]['ack'],v['issues']),
           ('1970-01-01',False,{}))
    r.stop()
    original['events'][1]['day']='2026-03-06'
    r.db.write_text(json.dumps(original),encoding='utf-8')
    r.start()
    expect('R1 stale stored day',r.api('/v1/orders/PO-410')[1]['events'][1]['day'],'2026-03-08')


def malformed(original):
    for label, change in [('collision',{'id':'LOT-A'}),('bad instant',{'at':'not-a-clock'}),
                          ('overrun',{'units':99}),('invalid issue',{'damaged':17})]:
        data = json.loads(json.dumps(original))
        data['events'][1].update(change)
        yield label, data
    row = dict(order='PO-410',id='EPOCH',unix=0,offset=0,units=2,damaged=0,ack=False)
    for field in ['unix','offset','ack','damaged']:
        bad = dict(row)
        del bad[field]
        yield 'V2 missing '+field, dict(version=2,orders=original['orders'],timeline=[bad])
    for field in ['ack','damaged']:
        data = json.loads(json.dumps(original))
        data['events'][0][field] = None
        yield 'V1 null '+field, data


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder, environment(folder) as r:
        r.exe = r.build(sys.argv[1])
        reject_corruption(r)
