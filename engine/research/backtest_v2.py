"""The single agreed v2 run. Rules and gates: docs/STRATEGY_V2.md."""
import json
from concurrent.futures import ProcessPoolExecutor
import numpy as np
import pandas as pd
from bot import config as c
from .backtest import stats
from bot.history import load
from .portfolio import basket, simulate, without_trades
from bot.universe import monthly_top, segments

START = pd.Timestamp("2018-01-01", tz="UTC")
_w = {}


def _init():
    segs = segments(load())
    top = monthly_top(segs)
    names = {a for l in top.values() for a in l}
    _w.update(segs={a: segs[a] for a in names}, top=top)


def _members(t):
    return _w["top"].get(t.normalize().replace(day=1), [])


def _sim(kw):
    return simulate(_w["segs"], _members, **{"start": START, **kw})


def hold(symbols):
    out = 0
    for s in symbols:
        d = _w["segs"][s].loc[START:]
        out = out + c.START_CASH / len(symbols) * (1 - c.FEE) / (d.open.iloc[0] * 1.0005) * d.close
    return out


def main():
    _init()
    curve, trades, contrib = _sim({})
    st = stats(curve)
    by_coin = trades.groupby("symbol").pnl.sum().sort_values(ascending=False)
    best3 = set(trades.nlargest(3, "pnl").id)
    jobs = {"doubled": dict(cost_mult=2), "no_best_coin": dict(exclude=(by_coin.index[0],)),
            "from_2022": dict(start=pd.Timestamp("2022-01-01", tz="UTC"))}
    jobs.update({f"{e}/{x}": dict(entry_days=e, exit_days=x) for e in (40, 55, 70) for x in (15, 20, 25)})
    with ProcessPoolExecutor(4, initializer=_init) as pool:
        res = {k: stats(r[0]) for k, r in zip(jobs, pool.map(_sim, jobs.values()))}
    bench = {"BTC": hold(["BTCUSDT"]), "50/50": hold(c.SYMBOLS), "top10 basket": basket(_w["segs"], _members, START)}
    bs = {k: stats(v) for k, v in bench.items()}
    grid = {k: v["total"] for k, v in res.items() if "/" in k}
    no3 = without_trades(curve, contrib, best3)
    gates = {
        "beats 3%/yr": st["cagr"] > .03,
        "sharpe >= all three benchmarks": all(st["sharpe"] >= b["sharpe"] for b in bs.values()),
        "maxdd < 30%": st["maxdd"] < .30,
        "maxdd <= 60% of 50/50": st["maxdd"] <= .6 * bs["50/50"]["maxdd"],
        "profitable at doubled costs": res["doubled"]["total"] > 0,
        "profitable without best 3 trades": no3 > 0,
        "profitable without best coin": res["no_best_coin"]["total"] > 0,
        "2022 onward beats 3%/yr": res["from_2022"]["cagr"] > .03,
        ">=7/9 neighbours profitable": sum(v > 0 for v in grid.values()) >= 7,
    }

    def yearly(s):
        last = s.groupby(s.index.year).last()
        return (last / last.shift(1).fillna(c.START_CASH) - 1).round(3).to_dict()

    report = dict(period=[str(curve.index[0].date()), str(curve.index[-1].date())], strategy=st, benchmarks=bs,
                  trades=len(trades), coins=len(by_coin), win_rate=float((trades.pnl > 0).mean()),
                  exits=trades.why.value_counts().to_dict(), without_best3=no3, variants=res,
                  best_coins=by_coin.head(5).to_dict(), worst_coins=by_coin.tail(5).to_dict(),
                  yearly=yearly(curve), yearly_5050=yearly(bench["50/50"]),
                  dd_bottom=str((1 - curve / curve.cummax()).idxmax().date()),
                  gates={k: bool(v) for k, v in gates.items()}, passed=bool(all(gates.values())))
    (c.DATA / "backtest_v2.json").write_text(json.dumps(report, indent=1, default=float))
    trades.to_csv(c.DATA / "backtest_v2_trades.csv", index=False)
    r = lambda d: {k: round(float(v), 3) for k, v in d.items()}
    for k, v in report.items():
        print(k, {a: r(b) for a, b in v.items()} if k in ("benchmarks", "variants") else r(v) if k == "strategy" else v)


if __name__ == "__main__":
    main()
