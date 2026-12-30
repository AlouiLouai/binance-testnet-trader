"""One-shot backtest. Rules and gates were agreed before it was run (docs/STRATEGY.md)."""
import json
import numpy as np
import pandas as pd
from bot import config as c
from bot.data import candles
from bot.strategy import signals, weight


def run(data, entry_days=c.ENTRY_DAYS, exit_days=c.EXIT_DAYS, cost_mult=1):
    fee, slip = c.FEE * cost_mult, c.SLIPPAGE * cost_mult
    sig = {s: signals(d, entry_days, exit_days) for s, d in data.items()}
    idx = sig[next(iter(sig))].index
    assert all(s.index.equals(idx) for s in sig.values())
    # Same start for every variant: the slowest neighbour's warm-up.
    start = 71
    cash, pos, trades, curve, invested = c.START_CASH, {}, [], [], []

    def sell(s, price, day, why):
        nonlocal cash
        p = pos.pop(s)
        got = p["qty"] * price * (1 - slip) * (1 - fee)
        cash += got
        trades.append(dict(symbol=s, entry=p["day"], exit=day, pnl=got - p["cost"],
                           ret=got / p["cost"] - 1, why=why))

    for i in range(start, len(idx)):
        day, prev = idx[i], {s: x.iloc[i - 1] for s, x in sig.items()}
        bar = {s: x.iloc[i] for s, x in sig.items()}
        equity = cash + sum(p["qty"] * bar[s].open for s, p in pos.items())
        for s in list(pos):
            if prev[s].exit:
                sell(s, bar[s].open, day, "exit")
        for s in sig:
            if s not in pos and prev[s].entry:
                spend = min(equity * weight(prev[s].vol), cash)
                if spend > 5:
                    fill = bar[s].open * (1 + slip)
                    pos[s] = dict(qty=spend * (1 - fee) / fill, cost=spend, day=day,
                                  stop=fill * (1 - c.STOP_PCT))
                    cash -= spend
        for s in list(pos):
            if bar[s].low <= pos[s]["stop"]:
                sell(s, min(pos[s]["stop"], bar[s].open), day, "stop")
        held = sum(p["qty"] * bar[s].close for s, p in pos.items())
        curve.append(cash + held)
        invested.append(held / (cash + held))
    for s in list(pos):
        sell(s, bar[s].close, day, "end")
    curve[-1] = cash
    return pd.Series(curve, idx[start:]), pd.DataFrame(trades), float(np.mean(invested))


def hold(data):
    out = 0
    for d in data.values():
        d = d.iloc[71:]
        qty = c.START_CASH / len(data) * (1 - c.FEE) / (d.open.iloc[0] * (1 + c.SLIPPAGE))
        out = out + qty * d.close
    return out


def stats(curve):
    full = np.concatenate([[c.START_CASH], curve.values])
    r = full[1:] / full[:-1] - 1
    return dict(total=full[-1] / full[0] - 1, cagr=(full[-1] / full[0]) ** (365 / len(r)) - 1,
                sharpe=r.mean() / r.std() * np.sqrt(365),
                maxdd=float((1 - full / np.maximum.accumulate(full)).max()))


def main():
    raw = {s: candles(s) for s in c.SYMBOLS}
    common = raw[c.SYMBOLS[0]].index.intersection(raw[c.SYMBOLS[1]].index)
    data = {s: d.loc[common] for s, d in raw.items()}
    curve, trades, exposure = run(data)
    bh_curve = hold(data)
    st, bh = stats(curve), stats(bh_curve)
    total = lambda **k: stats(run(**k)[0])["total"]
    alone = {s: total(data={s: data[s]}) for s in data}
    doubled = total(data=data, cost_mult=2)
    grid = {f"{e}/{x}": total(data=data, entry_days=e, exit_days=x)
            for e in (40, 55, 70) for x in (15, 20, 25)}
    gates = {
        "beats cash at 3%/yr": st["cagr"] > 0.03,
        "sharpe >= buy-and-hold": st["sharpe"] >= bh["sharpe"],
        "maxdd <= 60% of buy-and-hold": st["maxdd"] <= 0.6 * bh["maxdd"],
        "maxdd < 30%": st["maxdd"] < 0.30,
        "profitable at doubled costs": doubled > 0,
        "each coin profitable alone": min(alone.values()) > 0,
        "profitable without best trade": trades.pnl.sum() - trades.pnl.max() > 0,
        ">=7/9 neighbours profitable": sum(v > 0 for v in grid.values()) >= 7,
    }
    yearly = lambda s: {str(y): float(g.iloc[-1] / p - 1) for (y, g), p in zip(
        s.groupby(s.index.year), [c.START_CASH] + list(s.groupby(s.index.year).last()[:-1]))}
    report = dict(period=[str(curve.index[0].date()), str(curve.index[-1].date())], strategy=st,
                  buy_hold=bh, trades=len(trades), win_rate=float((trades.pnl > 0).mean()),
                  exits=trades.why.value_counts().to_dict(), avg_exposure=exposure,
                  best_trade_share=float(trades.pnl.max() / trades.pnl.sum()),
                  doubled_costs=doubled, alone=alone, neighbours=grid,
                  yearly=yearly(curve), yearly_buy_hold=yearly(bh_curve),
                  gates={k: bool(v) for k, v in gates.items()}, passed=bool(all(gates.values())))
    text = json.dumps(report, indent=1, default=float)
    c.DATA.mkdir(exist_ok=True)
    (c.DATA / "backtest.json").write_text(text)
    trades.to_csv(c.DATA / "backtest_trades.csv", index=False)
    print(text)


if __name__ == "__main__":
    main()
