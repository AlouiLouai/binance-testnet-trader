"""Funding-carry backtest. Rules and checks: docs/STRATEGY_CARRY.md."""
import json
import numpy as np
import pandas as pd
from bot import config as c
from .backtest import stats
from .portfolio import slip_v2
from bot.universe import monthly_top, segments

SPOT_FEE, PERP_FEE, SLOT, SLOTS = 0.001, 0.0005, 0.10, 10


def simulate(spot, perp, members, start, end, enter=.10, leave=.05, cost_mult=1, exclude=()):
    """Equal coin amounts long spot and short perp, so only the price gap and funding matter."""
    days = pd.date_range(start, end, freq="D")
    names = {a for t in days for a in members(t)} - set(exclude)
    M = {}
    for a in names:
        p = perp.get(a.split("#")[0])
        if p is None:
            continue
        j = p.join(spot[a][["open", "close"]].add_prefix("s_"), how="inner")
        if j.empty:
            continue
        j["apr"] = j.funding.fillna(0).rolling(7).mean().shift(1) * 365  # known at the day's open
        M[a] = (j.reindex(days).to_dict("list"), j.index[-1])
    cash, pos, curve, pnl, liq, trades, on = c.START_CASH, {}, [], {}, 0, 0, []
    cost = lambda a: (SPOT_FEE + PERP_FEE + 2 * slip_v2(a)) * cost_mult

    def book(a, x):
        nonlocal cash
        cash += x
        pnl[a] = pnl.get(a, 0.0) + x

    for i, t in enumerate(days):
        now, equity = set(members(t)), cash
        for a in list(pos):
            m, last = M[a]
            q = pos[a]
            if t > last:  # market ended: out at the last close
                book(a, -q["qty"] * q["mark"] * cost(a))
                del pos[a]
                continue
            if not np.isfinite(m["open"][i]):
                continue
            # overnight: spot gain minus perp gain, from yesterday's closes to today's opens
            book(a, q["qty"] * ((m["s_open"][i] - q["spot"]) - (m["open"][i] - q["mark"])))
            q["spot"], q["mark"] = m["s_open"][i], m["open"][i]
            if not m["apr"][i] >= leave:
                book(a, -q["qty"] * q["mark"] * cost(a))
                del pos[a]
            elif q["mark"] > q["ref"] * 1.25:
                book(a, -q["qty"] * q["mark"] * cost(a))
                q["qty"] = equity * SLOT * 2 / 3 / q["mark"]
                q["ref"] = q["mark"]
                book(a, -q["qty"] * q["mark"] * cost(a))
        for a in members(t):
            if a in M and a not in pos and len(pos) < SLOTS:
                m = M[a][0]
                if np.isfinite(m["open"][i]) and m["apr"][i] > enter:
                    qty = equity * SLOT * 2 / 3 / m["open"][i]
                    pos[a] = dict(qty=qty, mark=m["open"][i], spot=m["s_open"][i], ref=m["open"][i])
                    book(a, -qty * m["open"][i] * cost(a))
                    trades += 1
        for a, q in pos.items():
            m = M[a][0]
            if not np.isfinite(m["close"][i]):
                continue
            if m["high"][i] > q["ref"] * 1.45:
                liq += 1
                book(a, -0.05 * q["qty"] * q["mark"])
                q["ref"] = m["close"][i]
            book(a, q["qty"] * ((m["s_close"][i] - q["spot"]) - (m["close"][i] - q["mark"])))
            q["spot"], q["mark"] = m["s_close"][i], m["close"][i]
            f = m["funding"][i]
            book(a, q["qty"] * q["mark"] * (f if np.isfinite(f) else 0))
        curve.append(cash)
        on.append(len(pos))
    for a, q in pos.items():
        curve[-1] -= q["qty"] * q["mark"] * cost(a)
    return pd.Series(curve, days), pnl, dict(liquidations=liq, trades=trades, avg_positions=float(np.mean(on)))


def main():
    hist, perp = pd.read_pickle(c.DATA / "history.pkl"), pd.read_pickle(c.DATA / "funding.pkl")
    segs = segments(hist)
    top = monthly_top(segs)
    members = lambda t: top.get(t.normalize().replace(day=1), [])
    end = min(perp["BTCUSDT"].index[-1], segs["BTCUSDT"].index[-1])
    start = perp["BTCUSDT"].index[0] + pd.Timedelta(days=10)
    sim = lambda s=start, **k: simulate(segs, perp, members, s, end, **k)
    ts = lambda x: pd.Timestamp(x, tz="UTC")
    curve, pnl, info = sim()
    st, best = stats(curve), max(pnl, key=pnl.get)
    since22, last24 = stats(sim(ts("2022-01-01"))[0]), stats(sim(end - pd.DateOffset(months=24))[0])
    doubled, nobest = stats(sim(cost_mult=2)[0]), stats(sim(exclude=(best,))[0])
    grid = {f"{e}/{x}": stats(sim(enter=e, leave=x)[0])["total"] if x < e else None
            for e in (.05, .10, .15) for x in (0, .05, .08)}
    checks = {"over 5%/yr": st["cagr"] > .05, "drop < 10%": st["maxdd"] < .10,
              "profitable at doubled costs": doubled["total"] > 0, "2022+ over 3%/yr": since22["cagr"] > .03,
              "last 24 months over 3%/yr": last24["cagr"] > .03, "profitable without best coin": nobest["total"] > 0,
              ">=7/9 neighbours": sum(v is not None and v > 0 for v in grid.values()) >= 7}
    last = curve.groupby(curve.index.year).last()
    rep = dict(period=[str(start.date()), str(end.date())], strategy=st, **info, best_coin=best, since_2022=since22,
               last_24m=last24, doubled=doubled, without_best=nobest, neighbours=grid,
               yearly=(last / last.shift(1).fillna(c.START_CASH) - 1).round(4).to_dict(),
               no_perp=sorted({a for l in top.values() for a in l if a.split("#")[0] not in perp}),
               checks={k: bool(v) for k, v in checks.items()}, passed=bool(all(checks.values())))
    (c.DATA / "backtest_carry.json").write_text(json.dumps(rep, indent=1, default=float))
    print(json.dumps(rep, indent=1, default=float))


if __name__ == "__main__":
    main()
