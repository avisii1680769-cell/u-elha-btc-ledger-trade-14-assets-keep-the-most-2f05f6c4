import importlib.util
import json
from pathlib import Path
import select
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCALE = 10**12
STEP = 900000


def candle(asset='ETH', t=STEP, price=1000000000, open_=None):
    o = price if open_ is None else open_
    return dict(asset=asset, t=t, open=str(o), high=str(max(o, price)),
                low=str(min(o, price)), close=str(price), volume='0')


def load_bot():
    spec = importlib.util.spec_from_file_location('ledger_bot', ROOT / 'main.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ProtocolTests(unittest.TestCase):
    def run_bot(self, data):
        p = subprocess.run([sys.executable, '-P', '-s', str(ROOT/'main.py')],
                           input=data, capture_output=True, timeout=5)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stderr, b'')
        return p.stdout

    def test_malformed_and_invalid_hold(self):
        bad = [b'', b'not json', b'[]', b'null', b'{', b'\xff',
               json.dumps(candle(price=0)).encode(),
               json.dumps(dict(candle(), asset='BTC')).encode(),
               json.dumps(dict(candle(), t=True)).encode(),
               json.dumps(dict(candle(), close='9'*21)).encode(),
               json.dumps(dict(candle(), close='01')).encode(),
               json.dumps(dict(candle(), low='-1')).encode(),
               json.dumps(dict(candle(), volume='1')).encode(),
               json.dumps(dict(candle(), extra=1)).encode()]
        out = self.run_bot(b'\n'.join(bad)+b'\n')
        self.assertEqual(out.splitlines(), [b'{"action":"hold"}']*len(bad))

    def test_streams_before_eof(self):
        p = subprocess.Popen([sys.executable, '-P', '-s', str(ROOT/'main.py')],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            p.stdin.write(json.dumps(candle()).encode()+b'\n')
            p.stdin.flush()
            self.assertTrue(select.select([p.stdout], [], [], 2)[0], 'answer must flush before EOF')
            self.assertEqual(json.loads(p.stdout.readline()), {'action':'hold'})
            p.stdin.close()
            self.assertEqual(p.wait(timeout=2), 0)
            self.assertEqual(p.stdout.read(), b'')
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()
            p.stderr.close()

    def test_deterministic_valid_decisions_and_last_step(self):
        lines = [candle(a, (k+1)*STEP, 1000000000+k*1000000)
                 for k in range(288) for a in ('ETH','SOL','RAY')]
        data = ''.join(json.dumps(c)+'\n' for c in lines).encode()
        first = self.run_bot(data)
        self.assertEqual(first, self.run_bot(data))
        decisions = [json.loads(s) for s in first.splitlines()]
        self.assertEqual(len(decisions), len(lines))
        self.assertTrue(any(d['action']=='buy' for d in decisions))
        for d in decisions:
            self.assertIn(d['action'], ('hold','buy','sell'))
            if d['action'] != 'hold':
                self.assertEqual(type(d['pct']), int)
                self.assertTrue(20 <= d['pct'] <= 100)
        self.assertEqual(decisions[-3:], [{'action':'hold'}]*3)


class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.m = load_bot()
        self.b = self.m.Bot()

    def feed(self, **kwargs):
        return self.b.decide(json.dumps(candle(**kwargs)))

    def test_buy_fee_next_open_and_sell_fee(self):
        self.feed()
        self.assertEqual(self.b.order('ETH','buy',30), {'action':'buy','pct':30})
        self.assertEqual(self.b.btc, SCALE)
        self.feed(t=2*STEP, price=1100000000, open_=1000000001)
        q = (300000000000*9970//10000)*SCALE//1000000001
        self.assertEqual(self.b.positions['ETH'].qty, q)
        self.assertEqual(self.b.btc, 700000000000)
        self.b.order('ETH','sell',100)
        self.feed(t=3*STEP, price=1100000000)
        self.assertEqual(self.b.positions['ETH'].qty, 0)
        self.assertEqual(self.b.btc, 700000000000+(q*1100000000//SCALE)*9970//10000)

    def test_missing_next_candle_cancels(self):
        self.feed()
        self.b.order('ETH','buy',30)
        self.feed(t=3*STEP)
        self.assertEqual(self.b.btc, SCALE)
        self.assertEqual(self.b.positions['ETH'].qty, 0)

    def test_reservations_reject_insufficient_buy(self):
        for a in ('ETH','SOL','RAY'):
            self.feed(asset=a)
        self.b.order('ETH','buy',60)
        self.assertEqual(self.b.order('SOL','buy',60), {'action':'hold'})

    def test_later_asset_fill_blocks_early_buy(self):
        for a in ('ETH','SOL','RAY'):
            self.feed(asset=a)
        self.b.order('RAY','buy',30)
        self.feed(t=2*STEP)
        self.assertEqual(self.b.order('ETH','buy',30), {'action':'hold'})
        self.feed(asset='RAY', t=2*STEP, open_=2000000000)
        self.assertEqual(self.b.btc, 700000000000)
        self.assertEqual(self.b.positions['RAY'].qty, 149550000000000)

    def test_zero_quantity_does_not_spend(self):
        self.feed()
        self.b.order('ETH','buy',20)
        self.feed(t=2*STEP, price=2**64-1)
        # This spend still buys >0 at U64 prices; exercise the exact zero case directly.
        b = self.m.Bot()
        b.decide(json.dumps(candle()))
        b.btc = 1
        b.order('ETH','buy',20)
        b.decide(json.dumps(candle(t=2*STEP)))
        self.assertEqual(b.btc, 1)
        self.assertEqual(b.positions['ETH'].qty, 0)

    def test_brake_liquidates_and_cools_down(self):
        self.feed()
        self.b.order('ETH','buy',30)
        self.feed(t=2*STEP)
        decision = self.feed(t=3*STEP, price=800000000)
        self.assertEqual(decision, {'action':'sell','pct':100})
        self.feed(t=4*STEP, price=800000000)
        self.assertGreater(self.b.cooldown_until, 4*STEP)
        self.assertEqual(self.b.positions['ETH'].qty, 0)

    def test_duplicate_or_backwards_input_preserves_state(self):
        self.feed()
        before = self.b.equity()
        self.assertEqual(self.feed(), {'action':'hold'})
        self.assertEqual(self.feed(t=0), {'action':'hold'})
        self.assertEqual(self.b.equity(), before)
        self.assertEqual(len(self.b.positions['ETH'].closes), 1)


if __name__ == '__main__':
    unittest.main()

class HorizonTests(unittest.TestCase):
    def test_final_window_horizon_with_missing_first_candle(self):
        m = load_bot()
        b = m.Bot()
        # First observed line is step two: the scheduled end must not shift.
        b.decide(json.dumps(candle(t=1796992200000)))
        b.decide(json.dumps(candle(t=1797249600000)))
        self.assertEqual(b.order('ETH','buy',20), {'action':'hold'})
