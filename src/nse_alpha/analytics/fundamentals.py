"""Best-effort current financial-quality and valuation snapshot via yfinance.
These are point-in-time *current snapshots*, not historical fundamentals."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor, as_completed
import logging
import numpy as np
import pandas as pd
LOG=logging.getLogger(__name__)

def _get(d,*keys):
    for k in keys:
        v=d.get(k)
        try:
            if v is not None and np.isfinite(float(v)): return float(v)
        except (TypeError,ValueError): pass
    return np.nan

def _one(symbol):
    import yfinance as yf
    try:
        t=yf.Ticker(f"{symbol}.NS")
        info=t.get_info() or {}
        # yfinance fields are vendor estimates; missing values intentionally stay null.
        revenue=_get(info,"totalRevenue"); gross=_get(info,"grossProfits"); ebitda=_get(info,"ebitda"); opinc=_get(info,"operatingIncome")
        netinc=_get(info,"netIncomeToCommon","netIncome")
        equity=_get(info,"bookValue")
        roe=_get(info,"returnOnEquity"); roa=_get(info,"returnOnAssets")
        debt=_get(info,"totalDebt"); cash=_get(info,"totalCash"); shares=_get(info,"sharesOutstanding")
        marketcap=_get(info,"marketCap")
        return {"symbol":symbol,"financial_data_status":"ok" if info else "missing_vendor_data",
          "financial_fetched_at":pd.Timestamp.utcnow().isoformat(),"revenue_cr":revenue/1e7 if np.isfinite(revenue) else np.nan,
          "gross_profit_cr":gross/1e7 if np.isfinite(gross) else np.nan,"ebitda_cr":ebitda/1e7 if np.isfinite(ebitda) else np.nan,
          "operating_income_cr":opinc/1e7 if np.isfinite(opinc) else np.nan,"net_income_cr":netinc/1e7 if np.isfinite(netinc) else np.nan,
          "roe_pct":roe*100 if np.isfinite(roe) else np.nan,"roa_pct":roa*100 if np.isfinite(roa) else np.nan,
          "revenue_growth_pct":_get(info,"revenueGrowth")*100 if np.isfinite(_get(info,"revenueGrowth")) else np.nan,
          "earnings_growth_pct":_get(info,"earningsGrowth")*100 if np.isfinite(_get(info,"earningsGrowth")) else np.nan,
          "gross_margin_pct":_get(info,"grossMargins")*100 if np.isfinite(_get(info,"grossMargins")) else np.nan,
          "operating_margin_pct":_get(info,"operatingMargins")*100 if np.isfinite(_get(info,"operatingMargins")) else np.nan,
          "net_margin_pct":_get(info,"profitMargins")*100 if np.isfinite(_get(info,"profitMargins")) else np.nan,
          "debt_to_equity":_get(info,"debtToEquity"),"current_ratio":_get(info,"currentRatio"),
          "quick_ratio":_get(info,"quickRatio"),
          "free_cash_flow_cr":_get(info,"freeCashflow")/1e7 if np.isfinite(_get(info,"freeCashflow")) else np.nan,
          "operating_cash_flow_cr":_get(info,"operatingCashflow")/1e7 if np.isfinite(_get(info,"operatingCashflow")) else np.nan,
          "debt_cr":debt/1e7 if np.isfinite(debt) else np.nan,"cash_cr":cash/1e7 if np.isfinite(cash) else np.nan,
          "net_debt_cr":(debt-cash)/1e7 if np.isfinite(debt) and np.isfinite(cash) else np.nan,
          "pe_ratio":_get(info,"trailingPE"),"forward_pe":_get(info,"forwardPE"),"price_to_book":_get(info,"priceToBook"),
          "ev_to_ebitda":_get(info,"enterpriseToEbitda"),"price_to_sales":_get(info,"priceToSalesTrailing12Months"),
          "dividend_yield_pct":_get(info,"dividendYield")*100 if np.isfinite(_get(info,"dividendYield")) else np.nan,
          "market_cap_vendor_cr":marketcap/1e7 if np.isfinite(marketcap) else np.nan,
          "shares_outstanding":shares}
    except Exception as exc:
        return {"symbol":symbol,"financial_data_status":f"failed:{str(exc)[:180]}","financial_fetched_at":pd.Timestamp.utcnow().isoformat()}

def fetch_financial_snapshots(symbols, output_csv="data/cache/financial_snapshots.csv", workers=4, refresh=False):
    from pathlib import Path
    path=Path(output_csv); path.parent.mkdir(parents=True,exist_ok=True)
    old=pd.DataFrame()
    if path.exists() and not refresh:
        try: old=pd.read_csv(path)
        except Exception: pass
    known=set(old.get("symbol",pd.Series(dtype=str)).astype(str))
    todo=[s for s in sorted(set(symbols)) if s not in known]
    rows=[]
    if todo:
        with ThreadPoolExecutor(max_workers=max(1,min(workers,8))) as ex:
            futures={ex.submit(_one,s):s for s in todo}
            for f in as_completed(futures): rows.append(f.result())
    combined=pd.concat([old,pd.DataFrame(rows)],ignore_index=True).drop_duplicates("symbol",keep="last") if not old.empty or rows else old
    if not combined.empty: combined.to_csv(path,index=False)
    return combined
