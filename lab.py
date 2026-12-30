"""Local, disposable test rig. No credentials or external endpoints."""
import contextlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

ROOT = Path(__file__).resolve().parent
SEED = ROOT / 'fixtures/legacy.json'


def call(url, body=None, trace='lab-1'):
    headers = {'X-Trace': trace, 'Content-Type': 'application/json'}
    req = Request(url, None if body is None else json.dumps(body).encode(), headers)
    try:
        response = build_opener(ProxyHandler({})).open(req, timeout=4)
    except HTTPError as error:
        response = error
    with response:
        raw = response.read().decode()
        try:
            return response.status, json.loads(raw)
        except ValueError:
            return response.status, raw[:160]


class Gate(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        gate = self.server
        gate.calls.append((self.path, self.headers.get('X-Trace'), data))
        if data['id'] == gate.slow:
            gate.entered.set()
            self.connection.settimeout(3)
            if not self.connection.recv(1):
                import time
                gate.cancel_time = time.monotonic()
                gate.cancelled.set()
            return
        self.send_response(503 if data['id'] == gate.denied else 202)
        self.end_headers()


class Rig:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.db = self.folder / 'dock.json'
        self.gate = ThreadingHTTPServer(('127.0.0.1', 0), Gate)
        self.gate.calls = []
        self.gate.slow = self.gate.denied = None
        self.gate.entered = threading.Event()
        self.gate.cancelled = threading.Event()
        self.proc = None

    def build(self, target, name='dock'):
        exe = self.folder / (name + '.exe')
        subprocess.run(['go', 'build', '-p=2', '-trimpath', '-buildvcs=false', '-o', exe, '.'],
                       cwd=ROOT / target, check=True, timeout=240,
                       env=dict(os.environ, GOTOOLCHAIN='local', GOPROXY='off', GOWORK='off', CGO_ENABLED='0'))
        return exe

    def stop(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.terminate()
            self.proc.wait(5)
            if self.proc.poll() is not None:
                msg = self.proc.stderr.read().decode(errors='replace').strip()
                if msg:
                    print('service:',msg[:200])
            self.proc.stderr.close()
            self.proc = None

    def start(self, exe=None):
        self.stop()
        if exe:
            self.exe = exe
        ready = self.folder / 'ready'
        ready.unlink(missing_ok=True)
        self.proc = subprocess.Popen([self.exe, '-db', self.db, '-gate',
            'http://127.0.0.1:%d' % self.gate.server_port, '-ready', ready],
            cwd=self.folder, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        import time
        for _ in range(500):
            if self.proc.poll() is not None:
                raise RuntimeError('exited during startup')
            if ready.exists() and (addr := ready.read_text()).strip().startswith('127.0.0.1:'):
                self.url = 'http://' + addr.strip()
                return
            time.sleep(.02)
        raise RuntimeError('startup timeout')

    def api(self, path, *args):
        return call(self.url + path, *args)


@contextlib.contextmanager
def environment(folder):
    rig = Rig(folder)
    threading.Thread(target=rig.gate.serve_forever, daemon=True).start()
    try:
        yield rig
    finally:
        rig.stop()
        rig.gate.shutdown()
        rig.gate.server_close()


def reset(db):
    shutil.copyfile(SEED, db)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('target', choices=['workspace','solution','alternative'])
    parser.add_argument('--reset', action='store_true')
    args = parser.parse_args()
    state = ROOT / '.state' / args.target
    state.mkdir(exist_ok=True, parents=True)
    with environment(state) as rig:
        if args.reset or not rig.db.exists():
            reset(rig.db)
        rig.start(rig.build(args.target))
        print(rig.url, flush=True)
        try:
            rig.proc.wait()
        except KeyboardInterrupt:
            pass
