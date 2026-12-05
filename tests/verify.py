"""Reproduce practice/baseline and stress results; write artifacts only under /tmp.

Run from repository root: python3 -m tests.verify --kit /path/to/kit
"""
import argparse
import hashlib
import json
from pathlib import Path
from .replay import practice, synthetic, replay, run_process

ROOT = Path(__file__).resolve().parents[1]


def verify(kit, output):
    output = Path(output).resolve()
    if not output.is_relative_to(Path('/tmp')):
        raise ValueError('verification artifacts must be under /tmp')
    output.mkdir(parents=True, exist_ok=True)
    kit = Path(kit).resolve()
    steps = practice(kit)
    report = {}
    for name, main in [('bot', ROOT/'main.py'),
                       ('momentum', kit/'baselines/momentum-python/main.py')]:
        ds, raw = run_process(main, steps)
        again = run_process(main, steps)[1]
        assert raw == again, f'{name}: nondeterministic stdout'
        metrics, ledger = replay(steps, ds)
        metrics['deterministic'] = True
        metrics['stdout_sha256'] = hashlib.sha256(raw).hexdigest()
        report[name] = metrics
        (output/f'{name}-decisions.ndjson').write_bytes(raw)
        (output/f'{name}-fills.json').write_text(json.dumps(ledger.fills, indent=2)+'\n')
    report['hold'] = replay(steps, [{'action':'hold'} for step in steps for c in step])[0]
    report['synthetic'] = {}
    for kind in ('uptrend','downtrend','chop','crash_recovery','whipsaw'):
        ss = synthetic(kind)
        ds, raw = run_process(ROOT/'main.py',ss)
        assert raw == run_process(ROOT/'main.py',ss)[1], kind
        metrics, ledger = replay(ss,ds)
        assert metrics['rejected'] == 0, (kind,ledger.rejected)
        assert metrics['trades'] == 0 if kind == 'downtrend' else True
        if kind == 'crash_recovery':
            assert metrics['drawdown_ppm'] < 300000
        report['synthetic'][kind] = metrics
        (output/f'{kind}-candles.ndjson').write_text(''.join(json.dumps(c)+'\n' for s in ss for c in s))
        (output/f'{kind}-decisions.ndjson').write_bytes(raw)
    (output/'results.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kit', required=True)
    p.add_argument('--out', default='/tmp/btc-ledger-verification')
    p.add_argument('--grade-report', help='optional grade-local --json output to cross-check')
    args = p.parse_args()
    report = verify(args.kit,args.out)
    if args.grade_report:
        official = json.loads(Path(args.grade_report).read_text())
        assert official['valid'] and official['status'] == 'finished', official.get('error')
        assert official['l1']['reproduced']
        metrics = official['result']['performance']['metrics']
        for key in ('final_pbtc','score_pbtc','keep_num','keep_den','drawdown_ppm','trades','rejected'):
            assert metrics[key] == report['bot'][key], (key,metrics[key],report['bot'][key])
        report['grade_matches'] = True
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()
