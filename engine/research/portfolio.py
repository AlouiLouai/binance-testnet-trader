"""Daily portfolio simulator for v2. It can also reproduce v1 (see tests)."""
import numpy as np
import pandas as pd
from bot import config as c
from bot.strategy import signals, weight_v2, TRIM_AT


def slip_v2(asset):
    return 0.0005 if asset in ("BTCUSDT", "ETHUSDT") else 0.0015


def simulate(segs, members, start, end=None, entry_days=55, exit_days=20, cost_mult=1, size=weight_v2,
             trim_at=TRIM_AT, slip=slip_v2, stop_slip=0.01, min_order=10, exclude=()):
    """members(day) -> assets that may be bought at that day's open.
    Returns equity curve, trades, and per-trade daily contributions to return."""
    last_day = max(d.index[-1] for d in segs.values())
    days = pd.date_range(start, end or last_day, freq="D")
    used = {a for t in days for a in members(t)} - set(exclude)
    grid = days.insert(0, days[0] - pd.Timedelta(days=1))
    A = {}
    for a in used:
        s = signals(segs[a], entry_days, exit_days).reindex(grid)
        A[a] = {k: s[k].to_numpy(float) for k in ("open", "low", "close", "vol")}
        A[a].update({k: s[k].eq(True).to_numpy() for k in ("entry", "exit")})
        A[a]["end"] = segs[a].index[-1]
    fee = c.FEE * cost_mult
    cash, pos, trades, curve, contrib, prev_eq = c.START_CASH, {}, [], [], [], c.START_CASH

    def sell(a, qty, price, cost):
        nonlocal cash
        p = pos[a]
        got = qty * price * (1 - cost * cost_mult) * (1 - fee)
        cash += got
        p["got"] += got
        p["flow"] += got
        p["qty"] -= qty

    def close(a, price, cost, day, why):
        p = pos[a]
        sell(a, p["qty"], price, cost)
        p["qty"] = 0.0
        trades.append(dict(id=p["id"], symbol=a, entry=p["day"], exit=day, cost=p["cost"],
                           pnl=p["got"] - p["cost"], why=why))
        done.append(pos.pop(a))

    for i in range(1, len(grid)):
        day, done = grid[i], []
        for p in pos.values():
            p["flow"], p["before"] = 0.0, p["value"]
        eq_close = cash + sum(p["value"] for p in pos.values())
        for a in list(pos):
            if day > A[a]["end"]:
                close(a, pos[a]["mark"] * 0.9, slip(a), day, "delisted")
        opens = {a: A[a]["open"][i] for a in used if np.isfinite(A[a]["open"][i])}
        eq = cash + sum(p["qty"] * opens.get(a, p["mark"]) for a, p in pos.items())
        for a in list(pos):
            x, p = A[a], pos[a]
            if a not in opens:
                p["pending_exit"] |= x["exit"][i - 1]
                continue
            if x["exit"][i - 1] or p["pending_exit"]:
                close(a, opens[a], slip(a), day, "exit")
                continue
            w = size(x["vol"][i - 1])
            if trim_at and w > 0 and p["value"] > trim_at * w * eq_close:
                cut = p["qty"] - w * eq / opens[a]
                if cut * opens[a] >= min_order:
                    sell(a, cut, opens[a], slip(a))
        want = {a: eq * size(A[a]["vol"][i - 1]) for a in members(day)
                if a in used and a not in pos and a in opens and A[a]["entry"][i - 1]}
        scale = min(1.0, cash / sum(want.values())) if want and sum(want.values()) else 0
        for a, spend in want.items():
            spend *= scale
            if spend < min_order:
                continue
            fill = opens[a] * (1 + slip(a) * cost_mult)
            pos[a] = dict(id=len(trades) + len(pos), qty=spend * (1 - fee) / fill, cost=spend,
                          got=0.0, day=day, stop=fill * (1 - c.STOP_PCT), value=0.0, before=0.0, mark=fill,
                          flow=-spend, pending_exit=False)
            cash -= spend
        for a in list(pos):
            x, p = A[a], pos[a]
            if a in opens and x["low"][i] <= p["stop"]:
                close(a, min(p["stop"], opens[a]), slip(a) + stop_slip, day, "stop")
        for a, p in pos.items():
            if a in opens:
                p["mark"] = A[a]["close"][i]
            p["value"] = p["qty"] * p["mark"]
        if i == len(grid) - 1:
            for a in list(pos):
                close(a, pos[a]["mark"], slip(a), day, "end")
        equity = cash + sum(p["value"] for p in pos.values())
        for p in [*pos.values(), *done]:
            value = p["value"] if p["qty"] else 0.0
            contrib.append((i - 1, p["id"], (value - p["before"] + p["flow"]) / prev_eq))
        curve.append(equity)
        prev_eq = equity
    return pd.Series(curve, days), pd.DataFrame(trades), contrib


def without_trades(curve, contrib, ids):
    """Total return after removing these trades' daily contributions and recompounding."""
    full = np.r_[c.START_CASH, curve.values]
    r = full[1:] / full[:-1] - 1
    for i, tid, x in contrib:
        if tid in ids:
            r[i] -= x
    return float(np.prod(1 + r) - 1)


def basket(segs, members, start):
    """Equal weight in the monthly list, rebalanced at the open of each month's first day, after costs."""
    last_day = max(d.index[-1] for d in segs.values())
    days, cash, qty, mark, curve = pd.date_range(start, last_day, freq="D"), c.START_CASH, {}, {}, []
    O = {a: segs[a].open.to_dict() for a in {a for t in days for a in members(t)}}
    C = {a: segs[a].close.to_dict() for a in O}
    for t in days:
        for a in list(qty):
            if t > segs[a].index[-1]:
                cash += qty.pop(a) * mark[a] * 0.9 * (1 - slip_v2(a)) * (1 - c.FEE)
        if t.day == 1 or t == days[0]:
            now = members(t)
            px = {a: O[a].get(t, mark.get(a)) for a in {*now, *qty}}
            now = [a for a in now if px[a]]
            eq = cash + sum(q * px[a] for a, q in qty.items())
            target = {a: eq * 0.997 / len(now) / px[a] for a in now}
            for a in {*target, *qty}:
                d = target.get(a, 0.0) - qty.get(a, 0.0)
                cash -= d * px[a] + abs(d * px[a]) * (c.FEE + slip_v2(a))
            qty, mark = target, {a: px[a] for a in target}
        for a in qty:
            mark[a] = C[a].get(t, mark[a])
        curve.append(cash + sum(q * mark[a] for a, q in qty.items()))
    return pd.Series(curve, days)
