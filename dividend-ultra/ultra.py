"""Very strict subset of the predeclared Strict full-universe screen."""
import argparse,sys,math,json,time
from pathlib import Path
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
for f in ('dividend-edge','dividend_edge','dividend-strict','dividend_strict','dividend-multi','dividend_multi'):sys.path.append(str(ROOT/f))
import edge
from edge import b,replay,Rule,YEARS,END
b.START_HISTORY='2008-01-01'

def extra(h,e):
    """Uses only information at entry or historical completed ex-day outcomes."""
    buy=pd.Timestamp(e['buy']);ex=pd.Timestamp(e['ex'])
    if buy not in h.index or ex not in h.index:return None,'Kurs/Ex-Tag fehlt'
    k=h.index.get_loc(ex);row=h.loc[buy]
    if k==0 or h.index[k-1]!=buy:return None,'Kauftag stimmt nicht überein'
    if e['estimated_mean']<.0075 or e['wins']<10:return None,'Plausibilitaet: vorheriger Edge-Filter'
    if not np.isfinite(row.volatility) or row.volatility>.015:return None,'Volatilität'
    if not np.isfinite(row.liquidity) or row.liquidity<5_000_000:return None,'Umsatz'
    sma50=h.eur.loc[:buy].tail(50).mean()
    if len(h.eur.loc[:buy].tail(50).dropna())<50 or row.eur<sma50 or row.eur<row.sma200:return None,'SMA50/200'
    events=np.flatnonzero(h.Dividends.fillna(0).to_numpy()>0)
    prior=events[events<k][-12:]
    if len(prior)!=12:return None,'Historie'
    ret=[]
    for i in prior:
        if i<1:return None,'Historie'
        entry=float(h.eur.iloc[i-1]);exit=float(h.eur.iloc[i]);div=float(h.div_eur.iloc[i])
        if not np.isfinite([entry,exit,div]).all() or entry<=0:return None,'Kurs/FX'
        qty=math.floor(2499/(entry*1.001))
        if qty<=0:return None,'Aktienpreis'
        cost=qty*entry*1.001+1
        ret.append((qty*exit*.999-1+qty*div*.75)/cost-1)
    if np.mean(ret)<.0075 or sum(x>0 for x in ret)<10 or np.median(ret)<.0025 or min(ret)<-.02:return None,'Historische Rendite/Verlust'
    native=float(h.div_native.iloc[k]);y=native*float(row.fx)/float(row.eur)
    if not np.isfinite(y) or y<.01:return None,'Dividendenrendite'
    # This flags unusually large distributions, but does NOT prove special/regular status.
    amounts=h.div_native.iloc[prior[-4:]]
    unusual=bool(native>2*amounts.median()) if amounts.notna().all() and amounts.median()>0 else True
    e=dict(e,buy=buy,ex=ex,native_div=native,avg=-float(np.mean(ret)),estimated_mean=float(np.mean(ret)),estimated_median=float(np.median(ret)),wins=int(sum(x>0 for x in ret)),worst=float(min(ret)),liquidity=float(row.liquidity),volatility=float(row.volatility),sma50=float(sma50),sma200=float(row.sma200),unusual_dividend_proxy=unusual,actual_spread_status='Nicht verfügbar; modelliert 0,2%',official_dividend_type_status='Nicht unabhängig bestätigt')
    e['yield']=y
    return e,'OK'
def calendar_status(h,e,dates):
    """Retrospective earnings dates; coverage must bracket the event."""
    if not dates:return 'Nicht verfügbar'
    ex=e['ex'];buy=e['buy'];idx=h.index
    if not any(d<buy and (buy-d).days<=400 for d in dates) or not any(d>ex and (d-ex).days<=400 for d in dates):
        # If calendar has a nearby release, reject even if wider coverage is missing.
        covered=False
    else:covered=True
    k=idx.get_loc(ex);lo=idx[max(0,k-2)];hi=idx[min(len(idx)-1,k+2)]
    if any(lo<=d<=hi for d in dates):return 'Quartalszahlen binnen 2 Handelstagen'
    return 'Kein Termin im Fenster (historischer Proxy)' if covered else 'Abdeckung nicht nachweisbar'

def load_earnings(dl,ticker):
    try:
        table=dl.call(lambda:dl.yf.Ticker(ticker).get_earnings_dates(limit=100))
        if table is None or table.empty:return []
        idx=pd.DatetimeIndex(table.index)
        if idx.tz is not None:idx=idx.tz_localize(None)
        return sorted(set(idx.normalize()))
    except Exception:return []

def main():
    p=argparse.ArgumentParser();p.add_argument('--baseline',required=True);p.add_argument('--out',default='ultra_result');a=p.parse_args()
    base=Path(a.baseline);d=Path(a.out);d.mkdir(exist_ok=True,parents=True)
    summ=pd.read_csv(base/'summary.csv');cov=summ[summ.screen.eq('Strict')&summ.scenario.eq('gross')].copy()
    if set(cov.year)!=set(YEARS):raise ValueError('Basisjahre fehlen')
    if not cov.scan_complete.all():print('WARNUNG: Basisuniversum nur teilweise geprüft',flush=True)
    try:src=pd.read_csv(base/'candidates.csv')
    except pd.errors.EmptyDataError:src=pd.DataFrame(columns=['screen','isin','ticker','estimated_mean','wins','year','ex'])
    c=src[src.screen.eq('Strict')].copy()
    # Very strict is a mathematical subset of Strict; no new entry events introduced.
    c=c[c.estimated_mean.ge(.0075)&c.wins.ge(10)]
    print(f'{len(c)} der strengen Ereignisse für die Zusatzprüfung; keine erneute Vollabfrage.',flush=True)
    dl=b.Downloader(d,argparse.Namespace(end=END,delay=.6,offline=False))
    payments=b.read_payments(ROOT/'dividend-variants'/'payments.csv') if (ROOT/'dividend-variants'/'payments.csv').exists() else {}
    prices={};infos={};candidates=[];audit=[]
    for isin,group in c.groupby('isin'):
        try:
            t=group.iloc[0].ticker;h,info=dl.get(isin,t);h=b.convert(h,info,dl.rate(info['currency']))
            # Recalculate original strict screen after reloading to detect data revisions.
            prior=edge.screen(h,isin,group.iloc[0]['name'],info)
            lookup={(int(e['year']),e['ex'].date().isoformat()):e for e in prior if e['screen']=='Strict'}
            accepted=[]
            for row in group.to_dict('records'):
                key=(int(row['year']),pd.Timestamp(row['ex']).date().isoformat())
                e=lookup.get(key)
                if e is None or abs(e['estimated_mean']-row['estimated_mean'])>.0001 or e['wins']!=row['wins'] or abs(e['native_div']-row['native_div'])>max(.0001,abs(e['native_div'])*.001):
                    audit.append(dict(isin=isin,year=key[0],ex=key[1],status='Basisdaten nicht reproduziert'));continue
                event,why=extra(h,e)
                audit.append(dict(isin=isin,year=key[0],ex=key[1],status=why))
                if event:accepted.append(event)
            if accepted:
                dates=load_earnings(dl,t)
                for e in accepted:
                    e['earnings_status']=calendar_status(h,e,dates)
                    e['calendar_proxy_pass']=not e['unusual_dividend_proxy'] and e['earnings_status'].startswith('Kein Termin')
                    candidates.append(e)
                prices[isin]=h.loc['2022-12-01':].copy();infos[isin]=info
        except Exception as err:
            for row in group.to_dict('records'):audit.append(dict(isin=isin,year=row['year'],ex=row['ex'],status='Datenfehler: '+str(err)[:200]))
    out=[];trades=[];claims=[]
    for label in ('Sehr_streng_numerisch','Sehr_streng_Kalenderproxy'):
        for year in YEARS:
            es=[e for e in candidates if e['year']==year and (label.endswith('numerisch') or e['calendar_proxy_pass'])]
            px={i:prices[i] for i in {e['isin'] for e in es}}
            cov_y=cov[cov.year.eq(year)].iloc[0]
            failed=sum(int(x['year'])==year and (x['status'].startswith('Datenfehler') or x['status'].startswith('Basisdaten nicht')) for x in audit)
            for scenario,haircut,spread in [('gross',0,.002),('haircut25',.25,.002),('stress',.25,.005)]:
                s,t,cl=replay(es,px,year,Rule(label,ex_close=True),haircut,spread,payments,end_date=END if year==2026 else None)
                s.update(scenario=scenario,screen=label,events=len(es),universe_count=int(cov_y.universe_count),attempted=int(cov_y.attempted),data_ok=int(cov_y.data_ok),scan_complete=bool(cov_y.scan_complete) and failed==0,reload_failures=failed,actual_spread_verified=False,special_dividend_verified=False)
                out.append(s);trades.extend(dict(x,year=year,screen=label,scenario=scenario) for x in t);claims.extend(dict(x,year=year,screen=label,scenario=scenario) for x in cl)
    for name,obj in [('summary',out),('trades',trades),('claims',claims),('candidates',candidates),('audit',audit)]:pd.DataFrame(obj).to_csv(d/f'{name}.csv',index=False)
    print('RESULT_JSON:'+json.dumps(out,default=str),flush=True)
if __name__=='__main__':main()
