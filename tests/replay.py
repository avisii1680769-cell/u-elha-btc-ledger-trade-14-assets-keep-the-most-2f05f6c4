"""Independent rules replay and deterministic fixtures; never imported by the bot."""
import gzip
import json
from pathlib import Path
import subprocess
import sys

SCALE = 10**12
STEP = 900000
ASSETS = ('ETH', 'SOL', 'RAY')


def practice(kit):
    root = Path(kit)/'dataset'
    manifest = json.loads((root/'manifest.json').read_text())
    series = {}
    for a in ('BTC',)+ASSETS:
        with gzip.open(root/'candles'/f'{a}.ndjson.gz', 'rt') as f:
            series[a] = {c['t']: c for c in map(json.loads, f)}
    steps = []
    for k in range(manifest['window']['steps']):
        t = manifest['window']['start_ms']+(k+1)*STEP
        b = series['BTC'].get(t)
        step = []
        if b:
            for a in ASSETS:
                c = series[a].get(t)
                if not c:
                    continue
                o = int(c['o'])*SCALE//int(b['o'])
                close = int(c['c'])*SCALE//int(b['c'])
                h = max(o, close, int(c['h'])*SCALE//int(b['l']))
                l = min(o, close, int(c['l'])*SCALE//int(b['h']))
                step.append(dict(asset=a,t=t,open=str(o),high=str(h),low=str(l),close=str(close),volume='0'))
        steps.append(step)
    return steps


def synthetic(kind, gaps=False):
    steps = []
    previous = {a: 1000000000*(i+1) for i,a in enumerate(ASSETS)}
    for k in range(288):
        if kind == 'uptrend':
            factor = 10000+15*k
        elif kind == 'downtrend':
            factor = 15000-15*k
        elif kind == 'chop':
            factor = 10000+(k%8-4)*7
        elif kind == 'crash_recovery':
            factor = 10000+20*k if k < 120 else (7000+30*(k-120))
        elif kind == 'whipsaw':
            phase = k%48
            factor = 10000+40*(phase if phase < 24 else 48-phase)
        else:
            raise ValueError(kind)
        step = []
        for i,a in enumerate(ASSETS):
            p = factor*100000*(i+1)
            o = previous[a]
            # The crash includes an adverse next-open gap: stops cannot cap it.
            if kind == 'crash_recovery' and k == 120:
                o = p
            if not gaps or (k+i)%29 != 17:
                step.append(dict(asset=a,t=(k+1)*STEP,open=str(o),
                                 high=str(max(o,p)),low=str(min(o,p)),close=str(p),volume='0'))
            previous[a] = p
        steps.append(step)
    return steps


def run_process(main, steps):
    data = ''.join(json.dumps(c,separators=(',',':'))+'\n' for step in steps for c in step).encode()
    p = subprocess.run([sys.executable, '-P', '-s', str(main)], input=data,
                       capture_output=True, timeout=15)
    if p.returncode or p.stderr:
        raise AssertionError((p.returncode,p.stderr))
    replies = p.stdout.splitlines()
    if len(replies) != sum(map(len, steps)):
        raise AssertionError('one decision per input line')
    decisions = [json.loads(r) for r in replies]
    for d in decisions:
        if d == {'action':'hold'}:
            continue
        if (set(d) != {'action','pct'} or d['action'] not in ('buy','sell') or
                type(d['pct']) is not int or not 20 <= d['pct'] <= 100):
            raise AssertionError(d)
    return decisions, p.stdout


class Replay:
    def __init__(self):
        self.btc = SCALE
        self.qty = dict.fromkeys(ASSETS,0)
        self.latest = dict.fromkeys(ASSETS,0)
        self.pending = []
        self.curve = [SCALE]
        self.trades = 0
        self.rejected = []
        self.fills = []

    def equity(self):
        return self.btc+sum(self.qty[a]*self.latest[a]//SCALE for a in ASSETS)

    def fill(self, step):
        opens = {c['asset']:int(c['open']) for c in step}
        for a,side,n in self.pending:
            o = opens.get(a)
            if o is None:
                self.rejected.append('no_candle')
                continue
            if side == 'buy':
                q = (n*9970//10000)*SCALE//o
                if not q:
                    self.rejected.append('zero_qty')
                    continue
                self.btc -= n
                self.qty[a] += q
            else:
                self.btc += (n*o//SCALE)*9970//10000
                self.qty[a] -= n
            self.trades += 1
            self.fills.append((a,side,n,o))
        self.pending = []

    def answer(self, c, d, last=False):
        a = c['asset']
        self.latest[a] = int(c['close'])
        side = d['action']
        if side == 'hold':
            return
        if last:
            self.rejected.append('after_end')
            return
        want = self.equity()*d['pct']//100
        if side == 'buy':
            reserved = sum(n for _,s,n in self.pending if s == 'buy')
            if want > self.btc-reserved:
                self.rejected.append('insufficient_btc')
                return
            self.pending.append((a,side,want))
        else:
            left = self.qty[a]-sum(n for b,s,n in self.pending if b == a and s == 'sell')
            if left <= 0:
                self.rejected.append('no_position')
                return
            q = want*SCALE//self.latest[a]
            if q == 0:
                self.rejected.append('zero_qty')
                return
            self.pending.append((a,side,min(q,left)))

    def finish(self):
        for a in ASSETS:
            self.btc += (self.qty[a]*self.latest[a]//SCALE)*9970//10000
            self.qty[a] = 0
        self.curve.append(self.btc)
        peak = self.curve[0]
        num = den = 1
        for e in self.curve:
            peak = max(peak,e)
            if e*den < num*peak:
                num,den = e,peak
        return dict(final_pbtc=str(self.btc),keep_num=str(num),keep_den=str(den),
                    score_pbtc=str(self.btc*num//den),drawdown_ppm=(den-num)*1000000//den,
                    trades=self.trades,rejected=len(self.rejected))


def replay(steps, decisions):
    r = Replay()
    ds = iter(decisions)
    for k,step in enumerate(steps):
        r.fill(step)
        for c in step:
            r.answer(c,next(ds),last=k == len(steps)-1)
        r.curve.append(r.equity())
    return r.finish(),r
