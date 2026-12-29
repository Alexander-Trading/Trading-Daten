"""Three independent runs; strategy engine imported unchanged from dividend-strict."""
import argparse, copy, json, re, sys, time, urllib.request
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'dividend-strict'))
# Local workspace uses an underscore; GitHub uses a hyphen.
sys.path.insert(1,str(Path(__file__).resolve().parents[1]/'dividend_strict'))
import backtest as b
b.START_HISTORY='2008-01-01'
YEARS=(2023,2024,2025)

def settings(y,cli):
    return argparse.Namespace(**vars(cli),start=f'{y}-01-01',end=f'{y}-12-31',
        capital=2500,min_yield=.01,max_avg=3,min_previous=12,max_previous=10,
        trend=True,max_volatility=.03,min_turnover=1_000_000,spread=.002,
        fee=1.,require_confirmation=False,next_day=False)

def fetch_nasdaq(ticker):
    """Official exchange historical dividend calendar; no fabricated dates."""
    url=f'https://api.nasdaq.com/api/quote/{ticker}/dividends?assetclass=stocks'
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; dividend research)','Accept':'application/json','Origin':'https://www.nasdaq.com'})
    with urllib.request.urlopen(req,timeout=12) as res: data=json.load(res)
    rows=((data.get('data') or {}).get('dividends') or {}).get('rows') or []
    return url,rows

def verified_payments(prices, infos, supplied):
    confirmed=dict(supplied); audit=[]; blocked=False
    for isin,h in prices.items():
        info=infos[isin]; t=info['ticker']; events=h[(h.index.year>=2023)&(h.index.year<=2025)&h.div_native.gt(0)]
        if info['currency']!='USD' or info.get('exchange') not in {'NMS','NGM','NCM','NYQ','ASE','PCX','BTS','NASDAQ','NYSE','AMEX'} or not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,9}',t):
            audit.append(dict(isin=isin,ticker=t,status='Nicht unterstützter Börsenplatz/Währung; Einzelprüfung nötig'));continue
        if blocked:
            audit.append(dict(isin=isin,ticker=t,status='Anbieter blockiert Abruf; Einzelprüfung nötig'));continue
        if events.empty:continue
        try:
            url,rows=fetch_nasdaq(t)
            for row in rows:
                try:
                    ex=pd.Timestamp(row['exOrEffDate']).normalize()
                    if ex not in events.index:continue
                    cash=float(re.sub(r'[^0-9.]','',str(row['amount'])))
                    pay=pd.Timestamp(row['paymentDate']).normalize()
                    if pd.isna(pay) or pay<ex or abs(cash-float(events.at[ex,'div_native']))>max(.0001,cash*.0001):continue
                    ann=pd.to_datetime(row.get('declarationDate'),errors='coerce')
                    key=(isin,ex.date().isoformat())
                    if key not in confirmed:
                        confirmed[key]=dict(isin=isin,ex_date=key[1],payment_date=pay.date().isoformat(),announced_on='' if pd.isna(ann) else ann.date().isoformat(),dividend_native=str(cash),source=url)
                except (KeyError,ValueError,TypeError):continue
            audit.append(dict(isin=isin,ticker=t,status=f'{len(rows)} Kalenderzeilen; nur Datum+Betrag-Matches übernommen',source=url))
        except Exception as e:
            audit.append(dict(isin=isin,ticker=t,status=str(e)[:250]))
            if getattr(e,'code',None) in (401,403,429):blocked=True
        time.sleep(.5)
    return confirmed,audit

def dividend_audit(trades,prices,payments,year):
    rows=[]
    for trade_id,t in enumerate(trades.to_dict('records'),1):
        h=prices[t['isin']]; stop=t['sell'] if pd.notna(t['sell']) else pd.Timestamp(f'{year}-12-31')
        events=h[(h.index>=t['ex'])&(h.index<=stop)&h.div_native.gt(0)]
        for ex,r in events.iterrows():
            p=payments.get((t['isin'],ex.date().isoformat()),{})
            rows.append(dict(year=year,trade=trade_id,isin=t['isin'],name=t['name'],ticker=t['ticker'],ex_date=ex.date(),quantity=t['qty'],currency=t['currency'],dividend_native=p.get('dividend_native') or r.div_native,payment_date=p.get('payment_date',''),announced_on=p.get('announced_on',''),source=p.get('source',''),status='Zahlungstag belegt' if p.get('payment_date') and p.get('source') else 'Zahlungstag offen – keine Wiederanlage'))
    return rows

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',default='ergebnis');p.add_argument('--pdf');p.add_argument('--universe-csv');p.add_argument('--payments')
    p.add_argument('--delay',type=float,default=.6);p.add_argument('--max-minutes',type=float,default=325)
    p.add_argument('--limit',type=int);p.add_argument('--offline',action='store_true')
    cli=p.parse_args();d=Path(cli.out);d.mkdir(parents=True,exist_ok=True)
    opt={y:settings(y,cli) for y in YEARS}
    u,pdf_rejects,source=b.load_universe(cli,d);n=len(u)
    if not n:raise ValueError('Leeres Universum')
    u.to_csv(d/'universum.csv',index=False)
    if cli.limit:u=u.head(cli.limit)
    supplied=b.read_payments(cli.payments);dl=b.Downloader(d,opt[2025])
    all_e={y:[] for y in YEARS}; all_r={y:[] for y in YEARS}; coverage=[]; prices={};infos={}; seen={};aborted=False;start=time.monotonic()
    print(f'{n} ISINs in Eingabeliste; drei unabhängige Jahre',flush=True)
    for k,r in enumerate(u.to_dict('records'),1):
        isin,name=r['isin'],r['name']; info={}
        try:
            h,info=dl.get(isin,r.get('ticker',''));ticker=info['ticker']
            if ticker in seen and seen[ticker]!=isin:raise ValueError(f'Ticker bereits anderer ISIN zugeordnet: {seen[ticker]}')
            seen[ticker]=isin;h=b.convert(h,info,dl.rate(info['currency']))
            for y in YEARS:
                mask=h.index.year==y
                days=int(mask.sum());priced=int(h.loc[mask,'eur'].notna().sum())
                pre=h.index<pd.Timestamp(opt[y].start)
                prediv=int(h.loc[pre,'Dividends'].gt(0).sum())
                e,reject=b.candidates(h,isin,name,info,opt[y],supplied)
                all_e[y].extend(e);all_r[y].extend(dict(year=y,**x) for x in reject)
                if e:prices[isin]=h;infos[isin]=info
                coverage.append(dict(year=y,isin=isin,name=name,**info,days=days,eur_days=priced,prior_dividends=prediv,prior_price_days=int(pre.sum()),first_price=h.index.min(),last_price=h.index.max(),fx_gaps=int(h.loc[mask,'fx'].isna().sum()),candidate_events=len(e),status='Kurse verfügbar' if priced else 'Keine EUR-Kurse im Jahr'))
        except Exception as err:
            # Remove incomplete records for this ISIN and flag the failure in each year.
            coverage=[x for x in coverage if x['isin']!=isin]
            for y in YEARS:
                all_e[y]=[x for x in all_e[y] if x['isin']!=isin]
                coverage.append(dict(year=y,isin=isin,name=name,**info,days=0,eur_days=0,prior_dividends=0,prior_price_days=0,candidate_events=0,status='FEHLER: '+str(err)[:250]))
            prices.pop(isin,None);infos.pop(isin,None)
            if isinstance(err,RuntimeError) and 'Datenanbieter begrenzt' in str(err):aborted=True
        if cli.max_minutes and (time.monotonic()-start)/60>=cli.max_minutes:aborted=True
        if k%100==0 or aborted:
            pd.DataFrame(coverage).to_csv(d/'abdeckung_zwischenstand.csv',index=False)
            print(f'{k}/{len(u)} | Kandidaten: '+', '.join(f'{y}: {len(all_e[y])}' for y in YEARS),flush=True)
        if aborted:break
    print('Kursabruf beendet. Zahlungstage für Kandidaten werden separat geprüft.',flush=True)
    payments,audit=verified_payments(prices,infos,supplied) if not cli.offline else (supplied,[])
    # Re-evaluate the exact unchanged filter with verified dividend amounts where available.
    for y in YEARS:
        e=[]
        for isin,h in prices.items():
            name=u.loc[u['isin']==isin,'name'].iloc[0]
            x,_=b.candidates(h,isin,name,infos[isin],opt[y],payments);e.extend(x)
        all_e[y]=e
    cov=pd.DataFrame(coverage);summaries=[];trades_all=[];equity_all=[];candidate_all=[];divs=[]
    def save(name,df):df.to_csv(d/(name+'.csv'),index=False);return df
    for y in YEARS:
        e=all_e[y];px={x['isin']:prices[x['isin']] for x in e}
        s,t,eq=b.simulate(e,px,opt[y],payments)
        a=dividend_audit(t,px,payments,y);divs.extend(a)
        cy=cov[cov.year==y];ok=int(cy.eur_days.gt(0).sum());prior=int((cy.prior_dividends.ge(12)&cy.prior_price_days.ge(200)&cy.eur_days.gt(0)).sum())
        missing=sum(x['status']!='Zahlungstag belegt' for x in a)
        s.update(year=y,universe_count=n,attempted=len(cy),data_ok=ok,coverage_pct=100*ok/n,with_12_prior_dividends_and_200_prices_at_year_start=prior,scan_complete=len(cy)==n and not aborted,candidate_events=len(e),payment_events=len(a),payment_dates_verified=len(a)-missing,payment_dates_missing=missing,source=source,classification='VORLÄUFIG – offene Zahlungstage' if missing else 'Referenzkurs-Modell',history_start=b.START_HISTORY)
        summaries.append(s);trades_all.append(t.assign(year=y));equity_all.append(eq.assign(year=y));candidate_all.extend(dict(year=y,**x) for x in e)
    frames={'Vergleich':save('jahresvergleich',pd.DataFrame(summaries)),'Trades':save('trades',pd.concat(trades_all,ignore_index=True)),'Depot':save('depot',pd.concat(equity_all,ignore_index=True)),'Kandidaten':save('kandidaten',pd.DataFrame(candidate_all)),'Zahlungstage':save('zahlungstage',pd.DataFrame(divs)),'Zahlungsquellen':save('zahlungsquellen',pd.DataFrame(audit)),'Belegte_Zahlungen':save('belegte_zahlungen',pd.DataFrame(list(payments.values()))),'Abdeckung':save('abdeckung',cov),'Ausschluesse':save('ausschluesse',pd.DataFrame([x for y in YEARS for x in all_r[y]])),'PDF_Pruefung':pd.DataFrame(pdf_rejects,columns=['page','text'])}
    # Avoid distributing raw vendor time series; only research result tables.
    with pd.ExcelWriter(d/'Dividenden_Backtest_2023_2025.xlsx',engine='openpyxl') as w:
        for name,df in frames.items():
            if len(df)>=1048576:df=df.head(1048575)
            df.to_excel(w,sheet_name=name,index=False)
        for s in w.book.worksheets:s.freeze_panes='A2';s.auto_filter.ref=s.dimensions
    print(json.dumps(summaries,default=str,ensure_ascii=False,indent=2),flush=True)
if __name__=='__main__':main()
