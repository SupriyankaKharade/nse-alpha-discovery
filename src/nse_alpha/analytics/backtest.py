"""Auditable research backtest requiring point-in-time input snapshots.
Input CSV contract: as_of_date,symbol,score,sector,market_cap_segment and optional factor columns.
Each row must contain information genuinely available on as_of_date."""
from __future__ import annotations
from pathlib import Path
import numpy as np
import pandas as pd

REQUIRED={"as_of_date","symbol","score"}

def run_point_in_time_backtest(snapshots_csv, prices, output_dir, rebalance_days=63, top_n=20,
                               transaction_cost_bps=20, slippage_bps=10, max_participation=0.05,
                               portfolio_capital_cr=10.0):
    snaps=pd.read_csv(snapshots_csv,parse_dates=["as_of_date"])
    missing=REQUIRED-set(snaps.columns)
    if missing: raise ValueError(f"PIT snapshots missing columns: {sorted(missing)}")
    snaps["symbol"]=snaps["symbol"].astype(str).str.upper().str.strip()
    snaps["score"]=pd.to_numeric(snaps["score"],errors="coerce")
    px=prices.copy(); px["date"]=pd.to_datetime(px["date"]); px["symbol"]=px["symbol"].astype(str).str.upper()
    close=px.pivot_table(index="date",columns="symbol",values="close",aggfunc="last").sort_index()
    volume=px.pivot_table(index="date",columns="symbol",values="volume",aggfunc="last").sort_index()
    traded_value=(close*volume)/1e7
    avg_traded_value=traded_value.rolling(20,min_periods=5).mean()
    dates=close.index
    if len(dates)<2: raise ValueError("Insufficient price dates for backtest")
    snapshots=sorted(snaps["as_of_date"].dropna().unique())
    rows=[]; factor_rows=[]; last_exit_date=None
    for asof in snapshots:
        if last_exit_date is not None and pd.Timestamp(asof) <= last_exit_date:
            continue  # avoid overlapping holding-period returns / equity-curve double counting
        # Do not use snapshots dated after the selected trading date.
        eligible=snaps[snaps["as_of_date"].eq(asof)].dropna(subset=["score"]).sort_values("score",ascending=False)
        if eligible.empty: continue
        future=dates[dates>pd.Timestamp(asof)]
        if len(future) <= rebalance_days: continue
        entry=future[0]; exit_pos=dates.get_loc(entry)+rebalance_days; exit_date=dates[exit_pos]
        picks=eligible.head(top_n)
        allocation=portfolio_capital_cr/max(len(picks),1)
        valid=[]
        for symbol in picks.symbol:
            if symbol not in close or pd.isna(close.at[entry,symbol]) or pd.isna(close.at[exit_date,symbol]):
                continue
            prior_dates=dates[dates<entry]
            adv=float(avg_traded_value.loc[prior_dates[-1],symbol]) if len(prior_dates) and symbol in avg_traded_value else np.nan
            # Position must not exceed the chosen fraction of recent average traded value.
            if np.isfinite(adv) and allocation <= adv*max_participation:
                valid.append(symbol)
        if not valid: continue
        gross=(close.loc[exit_date,valid]/close.loc[entry,valid]-1).dropna()
        # Conservative flat-weight portfolio; costs charged on entry and exit turnover.
        cost=(transaction_cost_bps+slippage_bps)*2/10000
        net=gross-cost
        rows.append({"signal_date":pd.Timestamp(asof),"entry_date":entry,"exit_date":exit_date,"selected":len(picks),"investable":len(valid),"capacity_excluded":len(picks)-len(valid),"gross_return":gross.mean(),"estimated_cost":cost,"net_return":net.mean(),"benchmark_return":close.loc[exit_date].div(close.loc[entry]).sub(1).median(),"turnover_assumption":1.0,"portfolio_capital_cr":portfolio_capital_cr,"max_participation_rate":max_participation,"capacity_pass_count":len(valid)})
        last_exit_date=pd.Timestamp(exit_date)
        for col in eligible.columns:
            if col in {"as_of_date","symbol","score","sector","market_cap_segment"}: continue
            vals=pd.to_numeric(eligible.set_index("symbol")[col],errors="coerce")
            fwd=close.loc[exit_date].div(close.loc[entry]).sub(1)
            aligned=pd.concat([vals.rename("factor"),fwd.rename("forward_return")],axis=1).dropna()
            if len(aligned)>=10: factor_rows.append({"signal_date":pd.Timestamp(asof),"factor":col,"n":len(aligned),"rank_ic":aligned.corr(method="spearman").iloc[0,1]})
    out=Path(output_dir); out.mkdir(parents=True,exist_ok=True)
    result=pd.DataFrame(rows); result.to_csv(out/"pit_backtest_returns.csv",index=False)
    factors=pd.DataFrame(factor_rows); factors.to_csv(out/"factor_contribution.csv",index=False)
    if not result.empty:
        result["equity_curve"]=(1+result["net_return"]).cumprod()
        result.to_csv(out/"pit_backtest_returns.csv",index=False)
        result["peak"]=result["equity_curve"].cummax(); result["drawdown"]=result["equity_curve"]/result["peak"]-1
        split=max(1,int(len(result)*0.7))
        oos=result.iloc[split:]
        oos_std=oos.net_return.std(ddof=1) if len(oos)>1 else np.nan
        annualizer=np.sqrt(252/max(rebalance_days,1))
        summary={"periods":len(result),"mean_net_return":result.net_return.mean(),"median_net_return":result.net_return.median(),"win_rate_pct":100*(result.net_return>0).mean(),"mean_benchmark_return":result.benchmark_return.mean(),"mean_excess_return":(result.net_return-result.benchmark_return).mean(),"max_drawdown":result.drawdown.min(),"annualized_sharpe_approx":(result.net_return.mean()/result.net_return.std(ddof=1))*annualizer if result.net_return.std(ddof=1)>0 else None,"in_sample_periods":len(result.iloc[:split]),"out_of_sample_periods":len(oos),"out_of_sample_mean_net_return":oos.net_return.mean() if len(oos) else None,"out_of_sample_win_rate_pct":100*(oos.net_return>0).mean() if len(oos) else None,"out_of_sample_mean_excess_return":(oos.net_return-oos.benchmark_return).mean() if len(oos) else None,"out_of_sample_sharpe_approx":(oos.net_return.mean()/oos_std)*annualizer if len(oos)>1 and oos_std>0 else None,"transaction_cost_bps_per_side":transaction_cost_bps,"slippage_bps_per_side":slippage_bps,"max_participation_rate":max_participation,"portfolio_capital_cr":portfolio_capital_cr,"warning":"Research framework only. Confirm snapshots are genuinely point-in-time and add survivorship-free historical constituents, delistings, corporate actions, actual turnover and capacity data before interpreting results."}
    else: summary={"periods":0,"warning":"No valid rebalance periods. Verify snapshot dates overlap price history and include eligible symbols."}
    pd.Series(summary).to_json(out/"pit_backtest_summary.json",indent=2)
    return result,factors,summary
