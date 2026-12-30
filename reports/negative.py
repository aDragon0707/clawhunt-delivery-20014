"""Deliberately break local copies to audit the grader, outside the grading process."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def change(file, old, new):
    original=file.read_text(encoding='utf-8')
    if original.count(old)!=1:
        raise RuntimeError('mutation site missing')
    file.write_text(original.replace(old,new),encoding='utf-8')


def probe(case, module, marker):
    result=subprocess.run([sys.executable,'-B','-X','utf8','verifier/run.py',module,'--seed','20014'],
                          cwd=ROOT,text=True,capture_output=True,encoding='utf-8',timeout=240)
    evidence=[row for row in result.stdout.splitlines() if ' FAIL ' in row]
    if result.returncode==0 or marker not in result.stdout+result.stderr:
        raise AssertionError((case,result.returncode,result.stdout[-400:],result.stderr[-400:]))
    print('N1 PASS rejected',case,'exit='+str(result.returncode),evidence[-1] if evidence else marker,flush=True)


with tempfile.TemporaryDirectory() as folder:
    base=Path(folder)
    empty=base/'empty'
    empty.mkdir()
    probe('empty',empty,'CalledProcessError')
    probe('unchanged',ROOT/'workspace','M1 /v2/orders/PO-410?zone=Asia/Shanghai&day=2026-03-07 FAIL')
    ui=base/'ui'
    shutil.copytree(ROOT/'workspace',ui)
    shutil.copyfile(ROOT/'solution/index.html',ui/'index.html')
    probe('UI only',ui,'M1 /v2/orders/PO-410?zone=Asia/Shanghai&day=2026-03-07 FAIL')
    for case, filename, old, new, marker in [
        ('sample-only','calendar.go','if zone == ""','if order != "PO-410" && order != "PO-520" {return View{},404}; if zone == ""',
         "AssertionError: ('/v2/orders/LOT-"),
        ('lost-ack','store.go','next.Events[i].Ack = true','next.Events[i].Ack = false','A1 durable acknowledgements FAIL'),
        ('flag-only','schema.go','if d.Version == 1 {','if d.Version >= 1 {','missing timeline'),
    ]:
        module=base/case
        shutil.copytree(ROOT/'solution',module)
        change(module/'internal/ledger'/filename,old,new)
        probe(case,module,marker)
print('ALL NEGATIVE CONTROLS REJECTED')
