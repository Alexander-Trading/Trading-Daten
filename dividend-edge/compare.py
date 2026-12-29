"""Replays frozen 2023–25 entry events with predeclared exit/position rules."""
import argparse, sys, json, math, time
from pathlib import Path
from dataclasses import dataclass
import pandas as pd
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
for folder in ('dividend-strict','dividend_strict','dividend-multi','dividend_multi'):
    sys.path.append(str(ROOT/folder))
import backtest as b
import backtest_years as m
b.START_HISTORY='2022-12-01' # entries frozen, only execution paths necessary
@dataclass(frozen=True)
class Rule:
    name:str
    max_days:int=0
    stop:float=0.
    total_be:bool=False
    slots:int=1
    ex_close:bool=False

RULES=[
    Rule('Baseline'),
    Rule('Max_10',max_days=10),
    Rule('Max_5',max_days=5),
    Rule('Stop_5pct',stop=.05),
    Rule('Max10_Stop5',max_days=10,stop=.05),
    Rule('Total_BE_Max10',max_days=10,total_be=True),
    Rule('Total_BE_Max5_Stop5',max_days=5,stop=.05,total_be=True),
    Rule('Ex_Tag_Schluss',ex_close=True),
    Rule('5_Positionen',slots=5),
    Rule('5_Pos_Max10_Stop5',max_days=10,stop=.05,slots=5),
]
SCENARIOS=[('Brutto',0.,.002),('Dividendenabschlag25',.25,.002),('Stress',.25,.005)]

def replay(events, prices, year, rule, haircut=0., spread=.002, payments=None,end_date=None):
    payments=payments or {};fee=1.;cash=2500.;positions=[];claims=[];trades=[];eq=[];paid=0.;missed=0
    start=pd.Timestamp(f'{year}-01-01');end=pd.Timestamp(end_date or f'{year}-12-31')
    group={}
    for e in events:group.setdefault(e['buy'],[]).append(e)
    dates={start,end,*group}
    for h in prices.values():dates.update(h.index[(h.index>=start)&(h.index<=end)])
    for p in payments.values():
        if p.get('payment_date'):
            d=pd.Timestamp(p['payment_date'])
            if start<=d<=end:dates.add(d)
    def rate(h,d):
        s=h.fx.loc[:d].dropna()
        return float(s.iloc[-1]) if len(s) and (d-s.index[-1]).days<=5 else None
    def settle(d):
        nonlocal cash,paid
        for c in claims:
            if c['paid'] or c['pay'] is None or c['pay']>d:continue
            f=rate(prices[c['isin']],c['pay'])
            if f is None:continue
            val=c['native']*f*(1-haircut);cash+=val;paid+=val;c['paid']=True;c['paid_eur']=val
    def claim(t,d,amt):
        h=prices[t['isin']];p=payments.get((t['isin'],d.date().isoformat()),{})
        pay=pd.Timestamp(p['payment_date']) if p.get('payment_date') else None
        if pay is not None and pay<d:pay=None
        c=dict(isin=t['isin'],trade=t['trade'],ex=d,native=t['qty']*amt,pay=pay,paid=False,paid_eur=0.,source=p.get('source',''))
        claims.append(c);t['div_events']+=1
    def claim_value(c,d):
        if c['paid']:return c['paid_eur']
        f=rate(prices[c['isin']],d)
        return c['native']*f*(1-haircut) if f is not None else float('nan')
    for d in sorted(dates):
        settle(d)
        for t in positions[:]:
            h=prices[t['isin']]
            if d not in h.index or d<t['ex']:continue
            if d==t['ex']:
                claim(t,d,t['native_div'])
            elif h.at[d,'div_native']>0:
                claim(t,d,float(h.at[d,'div_native']))
            settle(d)
            px=float(h.at[d,'eur'])*(1-spread/2)
            if not np.isfinite(px):continue
            sessions=int(((h.index>=t['ex'])&(h.index<=d)).sum())
            # Only already-earned dividends enter total-return break-even; no advance credit to cash.
            entitled=sum(claim_value(c,d) for c in claims if c['trade']==t['trade'])
            target=(t['cost']+fee-(entitled if rule.total_be and np.isfinite(entitled) else 0))/t['qty']
            # Stop and time exits use observed close, not the stop threshold. Gaps can exceed stop.
            if rule.ex_close:reason='Ex-Schluss';execution=px
            elif px>=target:reason='Total-BE' if rule.total_be else 'Kurs-BE';execution=target
            elif rule.stop and (px*t['qty']-fee)/t['cost']-1<=-rule.stop:reason='Stop';execution=px
            elif rule.max_days and sessions>=rule.max_days:reason='Zeitlimit';execution=px
            else:continue
            proceeds=t['qty']*execution-fee;cash+=proceeds
            t.update(sell=d,sell_eur=execution,reason=reason,hold_sessions=sessions,stock_pnl=proceeds-t['cost'])
            positions.remove(t)
        for e in sorted(group.get(d,[]),key=lambda e:(e['avg'],-e['yield'],-e['liquidity'],e['volatility'],e['isin'])):
            if len(positions)>=rule.slots or any(t['isin']==e['isin'] for t in positions):missed+=1;continue
            h=prices[e['isin']];px=float(h.at[d,'eur'])*(1+spread/2)
            # Fixed 500 EUR allocation in the five-position model; do not lever.
            budget=cash if rule.slots==1 else min(cash,2500/rule.slots)
            qty=math.floor((budget-fee)/px) if np.isfinite(px) and px>0 else 0
            if qty<=0:missed+=1;continue
            cost=qty*px+fee;cash-=cost
            t=dict(e,trade=len(trades)+1,qty=qty,cost=cost,buy_eur=px,sell=None,reason='Offen',stock_pnl=0.,div_events=0)
            trades.append(t);positions.append(t)
        mv=0.
        for t in positions:
            h=prices[t['isin']];s=h.eur.loc[:d].dropna()
            mv+=t['qty']*float(s.iloc[-1])*(1-spread/2) if len(s) else float('nan')
        pending=sum(claim_value(c,d) for c in claims if not c['paid'])
        eq.append(dict(date=d,cash=cash,open_value=mv,pending=pending,equity=cash+mv+pending))
    df=pd.DataFrame(eq);last=df.iloc[-1]
    result=dict(year=year,rule=rule.name,start_eur=2500,end_eur=last.equity,return_pct=100*(last.equity/2500-1),cash=last.cash,open_value=last.open_value,pending=last.pending,dividends_paid=paid,claims_missing=sum(c['pay'] is None for c in claims),claims=len(claims),trades=len(trades),closed=len(trades)-len(positions),open=len(positions),missed=missed,max_drawdown_pct=100*(df.equity/df.equity.cummax()-1).min(),stock_pnl=sum(t['stock_pnl'] for t in trades))
    return result,trades,claims

def main():
    p=argparse.ArgumentParser();p.add_argument('--out',default='ergebnis_varianten');a=p.parse_args()
    d=Path(a.out);d.mkdir(exist_ok=True,parents=True);base=Path(__file__).parent
    original=pd.read_csv(base/'candidates.csv')
    supplied=b.read_payments(base/'payments.csv')
    dl=b.Downloader(d,argparse.Namespace(end='2025-12-31',delay=.6,offline=False))
    prices={};infos={};coverage=[]
    for row in original.drop_duplicates('isin').to_dict('records'):
        try:
            h,info=dl.get(row['isin'],row['ticker']);h=b.convert(h,info,dl.rate(info['currency']))
            prices[row['isin']]=h;infos[row['isin']]=info
        except Exception as e:coverage.append(dict(isin=row['isin'],ticker=row['ticker'],status=str(e)))
    verified,audit=m.verified_payments(prices,infos,supplied)
    es={y:[] for y in m.YEARS}
    for e in original.to_dict('records'):
        i=e['isin'];e['buy']=pd.Timestamp(e['buy']);e['ex']=pd.Timestamp(e['ex'])
        h=prices.get(i);status='OK'
        if h is None or e['buy'] not in h.index or e['ex'] not in h.index:status='Kurse fehlen'
        else:
            actual=float(h.at[e['ex'],'div_native'])
            if not np.isfinite(actual) or abs(actual-e['native_div'])>max(.0001,abs(e['native_div'])*.001):status='Dividendenabweichung'
            else:
                fx=float(h.at[e['buy'],'fx']);px=float(h.at[e['buy'],'eur'])
                if not np.isfinite(px) or not np.isfinite(fx) or abs(actual*fx/px-e['yield'])>max(.00005,e['yield']*.01):status='Kurs/FX-Abweichung'
        coverage.append(dict(isin=i,ticker=e['ticker'],year=e['year'],ex=e['ex'],status=status))
        if status!='OK':continue
        e['pay']=None;e['currency']=infos[i]['currency'];es[e['year']].append(e)
    summary=[];trades=[];claims=[]
    for scenario,haircut,spread in SCENARIOS:
        for rule in RULES:
            for y in m.YEARS:
                s,t,c=replay(es[y],prices,y,rule,haircut,spread,verified)
                s['scenario']=scenario;s['events_used']=len(es[y]);s['events_expected']=int((original.year==y).sum())
                summary.append(s);trades.extend(dict(x,year=y,rule=rule.name,scenario=scenario) for x in t);claims.extend(dict(year=y,rule=rule.name,scenario=scenario,**x) for x in c)
    df=pd.DataFrame(summary)
    for name,obj in [('comparison',df),('trades',pd.DataFrame(trades)),('claims',pd.DataFrame(claims)),('coverage',pd.DataFrame(coverage)),('payment_audit',pd.DataFrame(audit)),('verified_payments',pd.DataFrame(list(verified.values())))]:obj.to_csv(d/f'{name}.csv',index=False)
    # Select only using 2023–24; 2025 is an additional historical check, not a blind test.
    score=df[df.year.isin([2023,2024])&df.scenario.eq('Dividendenabschlag25')].groupby('rule').return_pct.agg(['mean','min']).sort_values(['mean','min'],ascending=False)
    print('Training ranking 2023–2024 (25% illustrative dividend haircut):',flush=True);print(score.to_string(),flush=True)
    view=df[['scenario','rule','year','return_pct','max_drawdown_pct','trades','open','claims_missing','events_used','events_expected']]
    print(view.to_string(index=False),flush=True)
    print('RESULT_JSON:'+df.to_json(orient='records'),flush=True)
if __name__=='__main__':main()
