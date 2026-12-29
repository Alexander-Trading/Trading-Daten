"""Full-universe test of predeclared ex-day net-return entry screen."""
import argparse,sys,time,json
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
for f in ('dividend-strict','dividend_strict','dividend-multi','dividend_multi','dividend-variants','dividend_variants'):sys.path.append(str(ROOT/f))
import backtest as b
import backtest_years as m
from compare import replay,Rule
b.START_HISTORY='2008-01-01'
YEARS=(2023,2024,2025,2026)
END='2026-12-28'
# Fixed before seeing the full-universe results. Fees model based on 2,500 EUR budget.
PARAMS={'Moderate':(.003,0.0,8),'Strict':(.005,.0025,9)}
def screen(h,isin,name,info):
    events=np.flatnonzero(h.Dividends.fillna(0).to_numpy()>0);out=[]
    for j,k in enumerate(events):
        if j<12 or k<1:continue
        ex=h.index[k];buy=h.index[k-1];y=ex.year
        if y not in YEARS or buy.year!=y:continue
        row=h.iloc[k-1]
        if not (np.isfinite(row.eur) and row.eur>0 and np.isfinite(row.fx) and np.isfinite(row.sma200) and row.eur>=row.sma200 and np.isfinite(row.momentum126) and row.momentum126>=0 and np.isfinite(row.volatility) and row.volatility<=.03 and np.isfinite(row.liquidity) and row.liquidity>=1_000_000):continue
        # The prior dividend must already have recovered by this buy date.
        if b.previous_recovery(h,int(events[j-1]),k-1) is None:continue
        if not np.isfinite(h.div_native.iloc[k]) or h.div_native.iloc[k]*row.fx/row.eur<.005:continue
        previous=[]
        for i in events[j-12:j]:
            if i<1:break
            entry=float(h.eur.iloc[i-1]);exit=float(h.eur.iloc[i]);div=float(h.div_eur.iloc[i])
            if not np.isfinite([entry,exit,div]).all() or entry<=0:break
            q=math.floor(2499/(entry*1.001))
            if q<=0:break
            cost=q*entry*1.001+1
            r=(q*exit*.999-1+q*div*.75)/cost-1
            previous.append(r)
        if len(previous)!=12:continue
        avg=float(np.mean(previous));median=float(np.median(previous));wins=sum(x>0 for x in previous)
        for label,(minimum,med,win) in PARAMS.items():
            if avg>=minimum and median>=med and wins>=win:
                out.append(dict(year=y,screen=label,isin=isin,name=name,ticker=info['ticker'],buy=buy,ex=ex,pay=None,native_div=float(h.div_native.iloc[k]),currency=info['currency'],yield_=float(h.div_native.iloc[k]*row.fx/row.eur),avg=-avg,estimated_mean=avg,estimated_median=median,wins=wins,liquidity=float(row.liquidity),volatility=float(row.volatility)))
                out[-1]['yield']=out[-1].pop('yield_')
    return out
import math
def main():
    p=argparse.ArgumentParser();p.add_argument('--out',default='edge_result');p.add_argument('--pdf');p.add_argument('--universe-csv');p.add_argument('--offline',action='store_true');p.add_argument('--delay',type=float,default=.6);p.add_argument('--max-minutes',type=float,default=315);p.add_argument('--limit',type=int)
    a=p.parse_args();d=Path(a.out);d.mkdir(exist_ok=True,parents=True)
    u,rejected,source=b.load_universe(a,d);total=len(u);u.to_csv(d/'universe.csv',index=False)
    if a.limit:u=u.head(a.limit)
    a.end=END;dl=b.Downloader(d,a);seen={};cov=[];events=[];prices={};infos={};start=time.monotonic();aborted=False
    for k,r in enumerate(u.to_dict('records'),1):
        try:
            h,info=dl.get(r['isin'],r.get('ticker',''));t=info['ticker']
            if t in seen and seen[t]!=r['isin']:raise ValueError('Ticker-Duplikat')
            seen[t]=r['isin'];h=b.convert(h,info,dl.rate(info['currency']))
            e=screen(h,r['isin'],r['name'],info)
            if e:events.extend(e);prices[r['isin']]=h.loc['2022-12-01':].copy();infos[r['isin']]=info
            for y in YEARS:cov.append(dict(isin=r['isin'],year=y,eur_days=int(h.loc[h.index.year==y,'eur'].notna().sum()),status='OK'))
        except Exception as err:
            for y in YEARS:cov.append(dict(isin=r['isin'],year=y,eur_days=0,status=str(err)[:200]))
            if isinstance(err,RuntimeError) and 'Datenanbieter begrenzt' in str(err):aborted=True
        if a.max_minutes and (time.monotonic()-start)/60>=a.max_minutes:aborted=True
        if k%100==0 or aborted:
            pd.DataFrame(cov).to_csv(d/'coverage_partial.csv',index=False);print(f'{k}/{total} events={len(events)}',flush=True)
        if aborted:break
    payment=b.read_payments(ROOT/'dividend-variants'/'payments.csv') if (ROOT/'dividend-variants'/'payments.csv').exists() else {}
    # Reuse known dates only; avoid unbounded external requests. Missing dates never become cash.
    summaries=[];tt=[];cc=[]
    for label in PARAMS:
        for y in YEARS:
            es=[e for e in events if e['screen']==label and e['year']==y]
            px={i:prices[i] for i in {e['isin'] for e in es}}
            for scenario,haircut,spread in [('gross',0,.002),('haircut25',.25,.002),('stress',.25,.005)]:
                s,t,c=replay(es,px,y,Rule(label,ex_close=True),haircut,spread,payment,end_date=END if y==2026 else None)
                cov_y=[x for x in cov if x['year']==y];ok=sum(x['eur_days']>0 for x in cov_y)
                s.update(scenario=scenario,screen=label,events=len(es),attempted=len(cov_y),data_ok=ok,universe_count=total,scan_complete=len(cov_y)==total and not aborted,source=source)
                summaries.append(s);tt.extend(dict(x,year=y,screen=label,scenario=scenario) for x in t);cc.extend(dict(x,year=y,screen=label,scenario=scenario) for x in c)
    for name,obj in [('summary',summaries),('trades',tt),('claims',cc),('coverage',cov),('candidates',events)]:pd.DataFrame(obj).to_csv(d/f'{name}.csv',index=False)
    print('RESULT_JSON:'+json.dumps(summaries,default=str),flush=True)
if __name__=='__main__':main()
