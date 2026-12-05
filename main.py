"""Deterministic, causal BTC-quoted trend follower. Python standard library only."""
import json
import sys

SCALE = 10**12
STEP_MS = 900000
ASSETS = ('ETH', 'SOL', 'RAY')
FAST = 8
SLOW = 32
GAP_BPS = 30
BUY_PCT = 20
STOP_BPS = 250
BRAKE_BPS = 400
COOLDOWN_STEPS = 16
WINDOW_STEPS = 288
ENTRY_END_BUFFER = 4
# Published schedules only constrain the horizon, never the trading signal.
KNOWN_WINDOWS = ((1796084100000, 1796342400000),
                 (1796991300000, 1797249600000))
EMA_SCALE = 10**9
HOLD = {'action': 'hold'}
FIELDS = {'asset', 't', 'open', 'high', 'low', 'close', 'volume'}


def parse_candle(line):
    """Reject malformed observations without modifying trading state."""
    try:
        c = json.loads(line, object_pairs_hook=unique_object)
        if not isinstance(c, dict) or set(c) != FIELDS:
            return None
        if c['asset'] not in ASSETS or type(c['t']) is not int:
            return None
        if not 0 <= c['t'] <= 9007199254740991 or c['volume'] != '0':
            return None
        prices = []
        for key in ('open', 'high', 'low', 'close'):
            s = c[key]
            if (not isinstance(s, str) or not 1 <= len(s) <= 20 or
                    not s.isascii() or not s.isdigit() or
                    (len(s) > 1 and s[0] == '0')):
                return None
            n = int(s)
            if not 0 < n <= 2**64-1:
                return None
            prices.append(n)
        o, h, l, close = prices
        if l > min(o, close) or h < max(o, close):
            return None
        return c['asset'], c['t'], o, close
    except (ValueError, TypeError, RecursionError):
        return None


def unique_object(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate key')
        out[key] = value
    return out


class Position:
    def __init__(self):
        self.qty = 0
        self.close = 0
        self.closes = []
        self.fast = 0
        self.slow = 0
        self.highest = 0
        self.confirmed = False

    def observe(self, close):
        p = close * EMA_SCALE
        if not self.closes:
            self.fast = self.slow = p
        else:
            self.fast = (2*p + (FAST-1)*self.fast) // (FAST+1)
            self.slow = (2*p + (SLOW-1)*self.slow) // (SLOW+1)
        self.closes.append(close)
        self.close = close
        if self.qty:
            self.highest = max(self.highest, close)
        confirmed = len(self.closes) >= SLOW and self.fast*10000 > self.slow*(10000+GAP_BPS)
        fresh = confirmed and not self.confirmed
        self.confirmed = confirmed
        return fresh


class Bot:
    def __init__(self):
        self.btc = SCALE
        self.positions = {a: Position() for a in ASSETS}
        # Accepted orders: (asset, side, fixed spend or quantity, decision time).
        self.pending = []
        self.t = None
        self.first_t = None
        self.end_t = None
        self.last_rank = -1
        self.peak = SCALE
        self.cooldown_until = 0
        self.braking = False
        self.trades = 0

    def equity(self):
        return self.btc + sum(self.positions[a].qty*self.positions[a].close//SCALE for a in ASSETS)

    def unresolved(self):
        return any(t < self.t for _, _, _, t in self.pending)

    def risk(self, completed=False):
        e = self.equity()
        if self.braking:
            if self.t >= self.cooldown_until and not any(self.positions[a].qty for a in ASSETS) and not self.pending:
                self.braking = False
                # Start a new risk episode; do not repeatedly trigger on the old peak.
                self.peak = e
            return
        if completed:
            self.peak = max(self.peak, e)
        if e*10000 < self.peak*(10000-BRAKE_BPS):
            self.braking = True
            self.cooldown_until = self.t + COOLDOWN_STEPS*STEP_MS

    def settle(self, asset, open_):
        """Resolve only fills whose opens have actually arrived; cancel known gaps."""
        keep = []
        rank = ASSETS.index(asset)
        for a, side, amount, t in self.pending:
            due = t + STEP_MS
            if due > self.t:
                keep.append((a, side, amount, t))
                continue
            if due < self.t or ASSETS.index(a) < rank:
                continue
            if a != asset:
                keep.append((a, side, amount, t))
                continue
            p = self.positions[a]
            if side == 'buy':
                qty = (amount*9970//10000)*SCALE//open_
                if qty == 0:
                    continue
                self.btc -= amount
                p.qty += qty
                p.highest = open_
            else:
                self.btc += (amount*open_//SCALE)*9970//10000
                p.qty -= amount
                if not p.qty:
                    p.highest = 0
            self.trades += 1
        self.pending = keep

    def order(self, asset, side, pct):
        """Only create orders for which exact size and acceptance are knowable."""
        if self.t is None or not 20 <= pct <= 100:
            return HOLD
        if self.t >= self.end_t:
            return HOLD
        if any(a == asset and t == self.t for a, _, _, t in self.pending):
            return HOLD
        p = self.positions[asset]
        if side == 'buy':
            if self.unresolved():
                return HOLD
            amount = self.equity()*pct//100
            reserved = sum(n for _, s, n, _ in self.pending if s == 'buy')
            if amount > self.btc-reserved:
                return HOLD
        elif side == 'sell' and p.qty:
            # At 100% of E, the entire position is always sold, even when
            # another asset's next-open fill has not yet been observed.
            if pct != 100 and self.unresolved():
                return HOLD
            amount = p.qty if pct == 100 else min(p.qty, (self.equity()*pct//100)*SCALE//p.close)
            if not amount:
                return HOLD
        else:
            return HOLD
        self.pending.append((asset, side, amount, self.t))
        return {'action': side, 'pct': pct}

    def decide(self, line):
        cd = parse_candle(line)
        if cd is None:
            return HOLD
        asset, t, open_, close = cd
        rank = ASSETS.index(asset)
        if self.t is not None:
            if t < self.t or (t == self.t and rank <= self.last_rank):
                return HOLD
            if (t-self.first_t) % STEP_MS:
                return HOLD
        if t != self.t:
            if self.t is not None:
                # Unseen due fills in the completed step had no candle.
                self.pending = [p for p in self.pending if p[3]+STEP_MS > self.t]
                self.risk(completed=True)
            else:
                self.first_t = t
                self.end_t = next((end for start, end in KNOWN_WINDOWS if start <= t <= end),
                                  t+(WINDOW_STEPS-1)*STEP_MS)
            self.t = t
            self.last_rank = -1
        self.last_rank = rank
        self.settle(asset, open_)
        p = self.positions[asset]
        fresh = p.observe(close)
        if not self.unresolved():
            self.risk()
        if self.t >= self.end_t:
            return HOLD
        if p.qty:
            if (self.braking or p.fast < p.slow or
                    close*10000 <= p.highest*(10000-STOP_BPS)):
                return self.order(asset, 'sell', 100)
        elif (fresh and not self.braking and self.t >= self.cooldown_until and
              self.t < self.end_t-(ENTRY_END_BUFFER-1)*STEP_MS):
            return self.order(asset, 'buy', BUY_PCT)
        return HOLD


def main():
    bot = Bot()
    for raw in sys.stdin.buffer:
        line = raw.decode('utf-8', errors='replace').rstrip('\r\n')
        decision = bot.decide(line)
        sys.stdout.write(json.dumps(decision, separators=(',', ':'))+'\n')
        sys.stdout.flush()


if __name__ == '__main__':
    main()
