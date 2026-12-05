import json
import unittest
from .replay import Replay, SCALE, ASSETS, synthetic, replay, run_process
from .test_bot import ROOT, load_bot, candle, STEP


class ReplayTests(unittest.TestCase):
    def test_known_buy_and_terminal_fee(self):
        r = Replay()
        c = candle(price=1000000000)
        r.answer(c, {'action':'buy','pct':30})
        r.curve.append(r.equity())
        r.fill([c])
        r.answer(c, {'action':'hold'})
        r.curve.append(r.equity())
        m = r.finish()
        self.assertEqual(m['final_pbtc'], '998202700000')
        self.assertEqual(m['score_pbtc'], str(998202700000**2//SCALE))
        self.assertEqual(m['trades'], 1)

    def test_gap_cancels_and_final_orders_reject(self):
        r = Replay()
        c = candle()
        r.answer(c, {'action':'buy','pct':30})
        r.fill([])
        self.assertEqual(r.btc,SCALE)
        r.answer(c, {'action':'buy','pct':30}, last=True)
        self.assertEqual(r.rejected, ['no_candle','after_end'])

    def test_internal_ledger_matches_independent_replay(self):
        for kind in ('uptrend','crash_recovery','whipsaw'):
            for gaps in (False,True):
                b = load_bot().Bot()
                r = Replay()
                steps = synthetic(kind,gaps)
                for k,step in enumerate(steps):
                    r.fill(step)
                    for c in step:
                        d = b.decide(json.dumps(c))
                        r.answer(c,d,last=k == len(steps)-1)
                        if not b.unresolved():
                            self.assertEqual(b.btc,r.btc,(kind,k,c['asset']))
                            self.assertEqual(b.equity(),r.equity(),(kind,k,c['asset']))
                            self.assertEqual([b.positions[a].qty for a in ASSETS], list(r.qty.values()))
                    r.curve.append(r.equity())

    def test_synthetic_protocol_and_crash_bound(self):
        for kind in ('uptrend','downtrend','chop','crash_recovery','whipsaw'):
            with self.subTest(kind=kind):
                steps = synthetic(kind)
                ds,raw = run_process(ROOT/'main.py',steps)
                self.assertEqual(raw,run_process(ROOT/'main.py',steps)[1])
                metrics,_ = replay(steps,ds)
                self.assertEqual(metrics['rejected'],0)
                if kind == 'crash_recovery':
                    self.assertLess(metrics['drawdown_ppm'],300000)
                if kind == 'uptrend':
                    self.assertGreater(int(metrics['final_pbtc']),SCALE)
                if kind == 'downtrend':
                    self.assertEqual(metrics['trades'],0)


if __name__ == '__main__':
    unittest.main()
