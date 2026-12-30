"""Grade an arbitrary Go module by public contracts. Run trusted submissions only."""
import argparse
import secrets
import tempfile
from pathlib import Path
from check import baseline, calendar, migrate, writes, downstream, reset, environment
from exchange import challenge
from recovery import reject_corruption
from browser import interact


def clean(r):
    r.stop()
    reset(r.db)
    r.start()


def grade(target, seed, starter=False):
    with tempfile.TemporaryDirectory() as folder, environment(folder) as r:
        r.exe = r.build(target)
        clean(r)
        baseline(r)
        clean(r)
        if not starter:
            calendar(r)
            migrate(r)
            writes(r)
            downstream(r)
            reject_corruption(r)
            challenge(r, seed, r.build('workspace','legacy'))
            clean(r)
        interact(r,legacy=starter)
        print('STARTER SMOKE ONLY' if starter else 'ALL CONTRACTS PASS')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('module',type=Path)
    parser.add_argument('--seed',type=int)
    parser.add_argument('--starter-smoke',action='store_true')
    args = parser.parse_args()
    seed = secrets.randbits(32) if args.seed is None else args.seed
    print('seed',seed,flush=True)
    grade(args.module.resolve(),seed,args.starter_smoke)
