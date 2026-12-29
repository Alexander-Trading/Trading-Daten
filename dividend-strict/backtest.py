#!/usr/bin/env python3
"""Dividend-capture research; never sends orders. Dates/prices are proxies."""
from __future__ import annotations
import argparse, csv, gzip, hashlib, io, json, math, re, sys, time, urllib.request
from pathlib import Path
import numpy as np
import pandas as pd

PDF_URL='https://assets.traderepublic.com/assets/files/DE/Instrument_Universe_DE_de.pdf'
START_HISTORY='2013-01-01'
ISIN_RE=re.compile(r'^([A-Z]{2}[A-Z0-9]{9}[0-9])\s+(.+)$')

def valid_isin(s):
    if not re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]',str(s)): return False
    z=''.join(str(ord(c)-55) if c.isalpha() else c for c in s)
    return sum(int(c)* (2 if i%2 else 1)//10 + int(c)*(2 if i%2 else 1)%10 for i,c in enumerate(z[::-1]))%10==0

def parse_universe(pdf):
    from pypdf import PdfReader
    found={}; active=False; stopped=False; rejected=[]
    for i,p in enumerate(PdfReader(pdf).pages):
        txt=p.extract_text() or ''
        if re.search(r'HANDELSUNIVERSUM\s*[-–]\s*Aktien\b',txt,re.I): active=True
        if active and re.search(r'HANDELSUNIVERSUM\s*[-–]\s*(ETF|ETP|Anleihen|Fonds|Derivate)\b',txt,re.I):
            stopped=True; break
        if not active: continue
        for line in txt.splitlines():
            line=line.strip().replace('\u00a0',' ')
            m=ISIN_RE.match(line)
            if m:
                isin,name=m.groups(); name=name.replace('HANDELSUNIVERSUM','').strip()
                if valid_isin(isin): found[isin]=name
                else: rejected.append((i+1,line))
            elif re.match(r'^[A-Z]{2}[A-Z0-9]{6}',line): rejected.append((i+1,line))
    if not active or not stopped or not found: raise ValueError('Aktien- oder ETF-Abschnitt nicht zuverlässig erkannt; PDF prüfen.')
    return pd.DataFrame(sorted(found.items()),columns=['isin','name']),rejected

def load_universe(args, directory):
    if args.universe_csv:
        u=pd.read_csv(args.universe_csv,dtype=str).fillna(''); assert {'isin','name'}<=set(u.columns)
        u=u.drop_duplicates('isin'); u=u[u['isin'].map(valid_isin)].copy()
        return u, [], 'Benutzer-CSV; historischer Stand nur bei nachgewiesener Gültigkeit'
    p=Path(args.pdf) if args.pdf else directory/'TR_Handelsuniversum.pdf'
    if not p.exists():
        if args.offline: raise ValueError('PDF fehlt im Offline-Modus; --pdf oder --universe-csv angeben.')
        req=urllib.request.Request(PDF_URL,headers={'User-Agent':'Mozilla/5.0 (personal research)'})
        with urllib.request.urlopen(req,timeout=60) as f: content=f.read()
        if not content.startswith(b'%PDF'): raise ValueError('Offizielle URL lieferte kein PDF; PDF manuell speichern und --pdf angeben.')
        p.write_bytes(content)
    u,rejected=parse_universe(p)
    return u,rejected,f'Aktuelle TR-PDF {p.name}; SHA256 {hashlib.sha256(p.read_bytes()).hexdigest()}; kein historisches Listing-Archiv'

def normalize_currency(c):
    c=str(c or '').strip()
    return {'GBp':('GBP',0.01),'GBX':('GBP',0.01),'ZAc':('ZAR',0.01),'ZAC':('ZAR',0.01),'ILA':('ILS',0.01),'ILa':('ILS',0.01)}.get(c,(c.upper(),1.0))

def canonical_frame(h):
    h=h.copy(); idx=pd.DatetimeIndex(h.index)
    if idx.tz is not None: idx=idx.tz_localize(None)
    h.index=idx.normalize(); h=h[~h.index.duplicated(keep='last')].sort_index()
    for c in ['Close','Volume','Dividends','Stock Splits']:
        if c not in h: h[c]=0.0 if c in ['Dividends','Stock Splits'] else np.nan
    return h[['Close','Volume','Dividends','Stock Splits']].apply(pd.to_numeric,errors='coerce')

class Downloader:
    def __init__(self,directory,args):
        import yfinance as yf
        self.yf=yf; self.d=directory; self.args=args; self.fx={}; self.last=0
        self.end=(pd.Timestamp(args.end)+pd.Timedelta(days=1)).date().isoformat()
    def pause(self):
        delta=self.args.delay-(time.monotonic()-self.last)
        if delta>0: time.sleep(delta)
        self.last=time.monotonic()
    def call(self,fn):
        for n in range(3):
            self.pause()
            try:return fn()
            except Exception as e:
                if 'rate limit' in str(e).lower() or 'too many' in str(e).lower() or '429' in str(e):
                    raise RuntimeError('Datenanbieter begrenzt Abrufe. Programm stoppen, später mit Cache erneut starten.') from e
                if n==2: raise
                time.sleep(2**n)
    def get(self,isin,manual=''):
        cache=self.d/'cache'/f'{isin}_{self.end}.csv.gz'; meta=cache.with_suffix('.json')
        if cache.exists() and meta.exists():
            info=json.loads(meta.read_text(encoding='utf-8')); h=pd.read_csv(cache,index_col=0,parse_dates=True)
            if not manual or info['ticker']==manual: return h,info
        if self.args.offline: raise ValueError('Kurs-Cache fehlt oder passt nicht zur Ticker-Zuordnung')
        if manual: ticker=manual; method='manuell vorgegeben'
        else:
            # yfinance akzeptiert ISIN und löst sie über die Yahoo-Suche auf.
            q=self.call(lambda:self.yf.Ticker(isin)); ticker=q.ticker; method='Yahoo-ISIN-Suche (Zuordnung nicht unabhängig verifiziert)'
            if not ticker or ticker.upper()==isin: raise ValueError('Keine eindeutige Yahoo-Ticker-Zuordnung')
        q=self.yf.Ticker(ticker)
        h=self.call(lambda:q.history(start=START_HISTORY,end=self.end,auto_adjust=False,actions=True,raise_errors=True))
        if h.empty: raise ValueError('Keine Kursdaten')
        if 'Dividends' not in h.columns: raise ValueError('Dividendenspalte fehlt; keine Null unterstellen')
        md=q.get_history_metadata(); cur,unit=normalize_currency(md.get('currency'))
        if not cur: raise ValueError('Währung fehlt')
        kind=md.get('instrumentType','')
        if kind and kind not in ['EQUITY','PREFERRED','TRUST']: raise ValueError(f'Kein Aktieninstrument: {kind}')
        h=canonical_frame(h)
        info={'ticker':ticker,'currency':cur,'unit':unit,'mapping':method,'exchange':md.get('exchangeName',''),'instrument_type':kind}
        cache.parent.mkdir(parents=True,exist_ok=True); h.to_csv(cache,compression='gzip');meta.write_text(json.dumps(info),encoding='utf-8')
        return h,info
    def rate(self,c):
        if c=='EUR':return None
        if c in self.fx:return self.fx[c]
        for t,inverse in [(c+'EUR=X',False),('EUR'+c+'=X',True)]:
            p=self.d/'cache'/f'FX_{t}_{self.end}.csv'
            try:
                if p.exists(): s=pd.read_csv(p,index_col=0,parse_dates=True)['Close']
                else:
                    if self.args.offline: continue
                    h=self.call(lambda:self.yf.Ticker(t).history(start=START_HISTORY,end=self.end,auto_adjust=False,raise_errors=True)); s=canonical_frame(h)['Close'].dropna()
                    if s.empty: continue
                    p.parent.mkdir(parents=True,exist_ok=True); s.to_csv(p)
                if inverse:s=1/s
                self.fx[c]=s;return s
            except RuntimeError:raise
            except Exception:continue
        raise ValueError(f'Kein EUR-Wechselkurs für {c}')

def convert(h,info,fx):
    h=canonical_frame(h); h=h[h.Close.gt(0)].copy()
    h['fx']=1.0 if fx is None else fx.sort_index().reindex(h.index,method='ffill',tolerance=pd.Timedelta(days=5))
    h['eur']=h.Close*info['unit']*h.fx
    h['div_native']=h.Dividends*info['unit']
    h['div_eur']=h.div_native*h.fx
    h['turnover']=h.eur*h.Volume
    h['volatility']=h.eur.pct_change(fill_method=None).rolling(20,min_periods=15).std()
    h['liquidity']=h.turnover.rolling(20,min_periods=15).median()
    h['sma200']=h.eur.rolling(200,min_periods=200).mean()
    h['momentum126']=h.eur.pct_change(126,fill_method=None)
    return h

def previous_recovery(h,idx,asof):
    if idx<=0: return None
    entry=h.eur.iloc[idx-1]
    if not np.isfinite(entry):return None
    window=h.eur.iloc[idx:asof+1]
    if window.isna().any():return None
    hits=np.flatnonzero(window.to_numpy()>=entry)
    return int(hits[0]) if len(hits) else None

def candidates(h,isin,name,info,args,payments):
    out=[]; rejects=[]; events=np.flatnonzero(h.Dividends.fillna(0).to_numpy()>0)
    for j,k in enumerate(events):
        ex=h.index[k]
        if ex<pd.Timestamp(args.start) or ex>pd.Timestamp(args.end) or k==0:continue
        buy=h.index[k-1]; row=h.iloc[k-1]
        def reject(reason):rejects.append({'isin':isin,'name':name,'ex':ex.date(),'reason':reason})
        if buy<pd.Timestamp(args.start):reject('Kauftag vor Testbeginn');continue
        p=payments.get((isin,ex.date().isoformat()),{})
        if args.require_confirmation and (not p or not p.get('announced_on') or pd.Timestamp(p['announced_on'])>buy):reject('Keine vor Kauf bestätigte Ankündigung');continue
        if not np.isfinite(row.eur) or not np.isfinite(h.div_eur.iloc[k]):reject('Kurs- oder FX-Lücke');continue
        nprev=getattr(args,'min_previous',3)
        if j<nprev:reject(f'Weniger als {nprev} frühere Ex-Tage');continue
        rec=[previous_recovery(h,int(z),k-1) for z in events[j-nprev:j]]
        if any(z is None for z in rec):reject('Vorherige Erholung offen oder nicht nachweisbar');continue
        avg=sum(rec)/len(rec)
        maxprev=getattr(args,'max_previous',None)
        if maxprev is not None and max(rec)>maxprev:reject('Eine frühere Erholung dauerte zu lange');continue
        if getattr(args,'trend',False) and (not np.isfinite(row.sma200) or not np.isfinite(row.momentum126) or row.eur<row.sma200 or row.momentum126<0):reject('Kein positiver Langfristtrend');continue
        maxvol=getattr(args,'max_volatility',None)
        if maxvol is not None and (not np.isfinite(row.volatility) or row.volatility>maxvol):reject('Volatilität zu hoch');continue
        if args.max_avg is not None and avg>args.max_avg:reject('Erholung im Mittel zu langsam');continue
        div_native=float(p.get('dividend_native') or h.div_native.iloc[k]); y=div_native*float(row.fx)/float(row.eur)
        if y<args.min_yield:reject('Einzelrendite unter Mindestwert');continue
        if not np.isfinite(row.liquidity) or row.liquidity<args.min_turnover:reject('Liquiditätsfilter');continue
        if not np.isfinite(row.volatility):reject('Volatilität fehlt');continue
        pay=pd.Timestamp(p['payment_date']) if p.get('payment_date') else None
        if pay is not None and pay<ex: reject('Ungültiger Zahlungstag');continue
        out.append({'isin':isin,'name':name,'ticker':info['ticker'],'buy':buy,'ex':ex,'pay':pay,'native_div':div_native,'yield':y,'avg':avg,'r1':rec[-3],'r2':rec[-2],'r3':rec[-1],'previous_events':len(rec),'max_previous_recovery':max(rec),'liquidity':float(row.liquidity),'volatility':float(row.volatility),'confirmed':bool(p.get('announced_on') and pd.Timestamp(p['announced_on'])<=buy),'currency':info['currency']})
    return out,rejects

def simulate(events,prices,args,payments=None):
    payments=payments or {}
    cash=float(args.capital); position=None; receivables=[]; trades=[]; equity=[]; dividends_paid=0.; fees=0.; realized_stock=0.; rejected_cash=0
    byday={}
    for e in events:byday.setdefault(e['buy'],[]).append(e)
    # All source sessions, plus confirmed pay days (for accounting only).
    dates=set(byday)
    for h in prices.values():dates.update(h.index[(h.index>=pd.Timestamp(args.start))&(h.index<=pd.Timestamp(args.end))])
    for e in events:
        if e['pay'] is not None and pd.Timestamp(args.start)<=e['pay']<=pd.Timestamp(args.end):dates.add(e['pay'])
    for p in payments.values():
        if p.get('payment_date'):
            pay=pd.Timestamp(p['payment_date'])
            if pd.Timestamp(args.start)<=pay<=pd.Timestamp(args.end): dates.add(pay)
    dates.add(pd.Timestamp(args.start)); dates.add(pd.Timestamp(args.end))
    def rate_on(h,d):
        s=h.fx.loc[:d].dropna()
        return float(s.iloc[-1]) if len(s) and (d-s.index[-1]).days<=5 else None
    def settle(d):
        nonlocal cash,dividends_paid
        for p in receivables:
            if p['paid'] or p['pay'] is None or p['pay']>d:continue
            fx=rate_on(prices[p['isin']],p['pay'])
            if fx is None:continue
            value=p['qty']*p['native_div']*fx; cash+=value;dividends_paid+=value;p['paid']=True;p['amount']=value;p['trade']['dividend_paid_eur']+=value
    for d in sorted(dates):
        settle(d); sold=False
        if position is not None:
            t=position; h=prices[t['isin']]
            if not t['entitled'] and d>=t['ex']:
                t['entitled']=True; t['dividend_events']+=1
                receivables.append({'isin':t['isin'],'qty':t['qty'],'native_div':t['native_div'],'pay':t['pay'],'paid':False,'trade':t});settle(d)
            elif d>t['ex'] and d in h.index and h.at[d,'div_native']>0:
                # A position still held across another ex-date earns that distribution too,
                # even if this event would fail the candidate screen.
                p=payments.get((t['isin'],d.date().isoformat()),{})
                amount=float(p.get('dividend_native') or h.at[d,'div_native'])
                pay=pd.Timestamp(p['payment_date']) if p.get('payment_date') else None
                if pay is not None and pay<d:pay=None
                t['dividend_events']+=1
                receivables.append({'isin':t['isin'],'qty':t['qty'],'native_div':amount,'pay':pay,'paid':False,'trade':t});settle(d)
            if d in h.index and d>=t['ex']:
                price=float(h.at[d,'eur'])*(1-args.spread/2)
                if np.isfinite(price) and price>=t['target']:
                    # exact break-even, conservative limit-price model; close can be higher.
                    proceeds=t['qty']*t['target']-args.fee;cash+=proceeds;fees+=args.fee
                    realized_stock+=proceeds-t['cost'];t['sell']=d;t['sell_eur']=t['target'];t['reference_close_eur']=price
                    t['hold_sessions']=int(((h.index>t['buy'])&(h.index<=d)).sum());t['cash_after_sale']=cash
                    position=None;sold=True
        group=byday.get(d,[])
        if group and (position is not None or (sold and args.next_day)):
            rejected_cash+=len(group)
        if position is None and not (sold and args.next_day):
            # Explicit, deterministic ranking: shorter recovery, then gross yield, then liquidity/volatility.
            for e in sorted(group,key=lambda e:(e['avg'],-e['yield'],-e['liquidity'],e['volatility'],e['isin'])):
                h=prices[e['isin']]; px=float(h.at[d,'eur'])*(1+args.spread/2)
                if not np.isfinite(px) or px<=0:continue
                qty=math.floor((cash-args.fee)/px)
                if qty<=0:continue
                cost=qty*px+args.fee;cash-=cost;fees+=args.fee
                position=dict(e,qty=qty,buy_eur=px,cost=cost,target=(cost+args.fee)/qty,entitled=False,sell=None,dividend_paid_eur=0.0,dividend_events=0)
                trades.append(position);break
        mv=0.; stale=False
        if position:
            q=prices[position['isin']].eur.loc[:d].dropna()
            if len(q):mv=position['qty']*float(q.iloc[-1])*(1-args.spread/2);stale=(d-q.index[-1]).days>5
            else:mv=float('nan');stale=True
        pending=0.
        for p in receivables:
            if p['paid']:continue
            fx=rate_on(prices[p['isin']],d)
            if fx is not None:pending+=p['qty']*p['native_div']*fx
            else:pending=float('nan')
        equity.append({'date':d,'cash':cash,'market_value':mv,'unpaid_dividend_claims':pending,'equity':cash+mv+pending,'stale_open_quote':stale})
    df=pd.DataFrame(equity); dd=df.equity/df.equity.cummax()-1
    last=df.iloc[-1]; summary={'start_eur':args.capital,'end_cash_eur':cash,'end_open_position_eur':last.market_value,'end_unpaid_claims_eur':last.unpaid_dividend_claims,'end_equity_eur':last.equity,'return_pct':(last.equity/args.capital-1)*100,'paid_dividends_eur':dividends_paid,'fees_eur':fees,'realized_stock_net_eur':realized_stock,'max_drawdown_pct':dd.min()*100,'trades':len(trades),'closed':sum(t['sell'] is not None for t in trades),'not_bought_capital_bound':rejected_cash,'end_quote_stale':bool(last.stale_open_quote)}
    return summary,pd.DataFrame(trades),df

def read_payments(path):
    if not path:return {}
    d=pd.read_csv(path,dtype=str).fillna(''); required={'isin','ex_date','payment_date','announced_on','dividend_native','source'}
    if not required<=set(d.columns):raise ValueError('Zahlungsdatei: Spalten isin,ex_date,payment_date,announced_on,dividend_native,source erforderlich')
    return {(r['isin'],r['ex_date']):r for r in d.to_dict('records') if r['source']}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start',default='2026-01-01');p.add_argument('--end',default='2026-12-28');p.add_argument('--capital',type=float,default=2500)
    p.add_argument('--min-yield',type=float,default=.01);p.add_argument('--max-avg',type=float);p.add_argument('--min-previous',type=int,default=3);p.add_argument('--max-previous',type=int);p.add_argument('--trend',action='store_true');p.add_argument('--max-volatility',type=float);p.add_argument('--min-turnover',type=float,default=1_000_000);p.add_argument('--spread',type=float,default=.002);p.add_argument('--fee',type=float,default=1)
    p.add_argument('--max-minutes',type=float,default=0,help='Graceful stop before runner time limit; 0 means no limit');p.add_argument('--delay',type=float,default=1.0);p.add_argument('--out',default='backtest_ergebnis');p.add_argument('--limit',type=int);p.add_argument('--pdf');p.add_argument('--universe-csv');p.add_argument('--payments');p.add_argument('--require-confirmation',action='store_true');p.add_argument('--next-day',action='store_true');p.add_argument('--offline',action='store_true',help='Nur bereits gespeicherte Kurs- und FX-Dateien; keine Anbieterabfragen')
    args=p.parse_args(); directory=Path(args.out);directory.mkdir(parents=True,exist_ok=True)
    if pd.Timestamp(args.start)>pd.Timestamp(args.end) or pd.Timestamp(args.end)>pd.Timestamp.now().normalize():p.error('Zeitraum ungültig oder in der Zukunft')
    if args.min_previous<3:p.error('Mindestens drei vorherige Ausschüttungen erforderlich')
    if args.capital<=0 or args.fee<0 or not 0<=args.spread<1:p.error('Kapital/Gebühren/Spread ungültig')
    u,rejected,source=load_universe(args,directory); full_n=len(u);
    if full_n==0:raise ValueError('Leeres Aktienuniversum')
    print(f'Offizielle Liste: {full_n} eindeutige ISINs',flush=True);u.to_csv(directory/'universum.csv',index=False)
    if args.limit:u=u.head(args.limit)
    payments=read_payments(args.payments); dl=Downloader(directory,args); started=time.monotonic(); prices={}; all_e=[]; all_r=[]; statuses=[]; used_tickers={}; aborted=False
    for k,r in enumerate(u.to_dict('records'),1):
        isin,name=r['isin'],r['name']; info={}; e=[]; attempted=''
        try:
            if args.offline:
                cache=directory/'cache'/f'{isin}_{dl.end}.csv.gz'
                if not cache.exists() or not cache.with_suffix('.json').exists():raise ValueError('Nicht im lokalen Cache')
            h,info=dl.get(isin,r.get('ticker','')); ticker=info['ticker']
            if ticker in used_tickers and used_tickers[ticker]!=isin:raise ValueError(f'Ticker bereits anderer ISIN zugeordnet: {used_tickers[ticker]}')
            used_tickers[ticker]=isin
            if args.offline and info['currency']!='EUR' and not any((directory/'cache'/f'FX_{t}_{dl.end}.csv').exists() for t in [info['currency']+'EUR=X','EUR'+info['currency']+'=X']):raise ValueError('FX nicht im Cache')
            h=convert(h,info,dl.rate(info['currency']))
            if not ((h.index>=pd.Timestamp(args.start))&(h.index<=pd.Timestamp(args.end))).any():raise ValueError('Keine Kurse im Testzeitraum')
            e,rej=candidates(h,isin,name,info,args,payments);all_r.extend(rej)
            all_e.extend(e)
            if e: prices[isin]=h
            status='Kandidaten' if e else 'Keine passenden Kandidaten (Yahoo-Daten)'
            if h.empty:status='FEHLER: kein gültiger Kurs'
            statuses.append({'isin':isin,'name':name,**info,'status':status,'first_price':h.index.min(),'last_price':h.index.max(),'days_in_test':int(((h.index>=pd.Timestamp(args.start))&(h.index<=pd.Timestamp(args.end))).sum()),'fx_gaps':int(h.fx.isna().sum()),'candidate_count':len(e),'split_events':int(h['Stock Splits'].ne(0).sum())})
        except Exception as err:
            statuses.append({'isin':isin,'name':name,**info,'status':'FEHLER: '+str(err)[:300],'candidate_count':0})
            if isinstance(err,RuntimeError) and 'Datenanbieter begrenzt' in str(err):aborted=True
        if args.max_minutes and (time.monotonic()-started)/60>=args.max_minutes:
            aborted=True; print('Zeitlimit erreicht: Teilresultat wird gespeichert.',flush=True)
        if k%25==0 or aborted:
            pd.DataFrame(statuses).to_csv(directory/'abdeckung_zwischenstand.csv',index=False); print(f'{k}/{len(u)} | Kandidaten: {len(all_e)}',flush=True)
        if aborted:print('Abruf gestoppt; Teilresultat, nicht vollständiger Backtest.',flush=True);break
    if not all_e:print('Keine geeigneten Kandidaten mit verfügbaren Daten. Ergebnis kann nicht als Markt-Rendite gelten.')
    summ,trades,equity=simulate(all_e,prices,args,payments)
    status_df=pd.DataFrame(statuses); n_ok=int((~status_df.status.str.startswith('FEHLER')).sum()) if len(status_df) else 0
    summ.update({'universe_count':full_n,'attempted':len(statuses),'data_ok':n_ok,'coverage_pct':100*n_ok/full_n if full_n else 0,'universe_scan_complete':len(statuses)==full_n and not aborted,'usable_data_for_all':n_ok==full_n and not aborted,'candidate_events':len(all_e),'aborted':aborted,'source':source,'payment_source':'Nur optionale bestätigte Zahlungsdatei; sonst Forderung ohne Wiederanlage','classification':'REFERENZKURS-PROXY — kein exakter TR-Backtest','min_yield':args.min_yield,'max_avg':args.max_avg,'min_previous':args.min_previous,'max_previous':args.max_previous,'trend_filter':args.trend,'max_volatility':args.max_volatility,'source_full_scan_isins':11458,'source_full_scan_data_ok':11102,'min_turnover_eur':args.min_turnover,'spread_assumption':args.spread,'fee_each':args.fee,'same_day_reentry':not args.next_day,'strict_announcement':args.require_confirmation})
    def save(name,df):df.to_csv(directory/(name+'.csv'),index=False);return df
    frames={'Zusammenfassung':save('zusammenfassung',pd.DataFrame([summ])),'Trades':save('trades',trades),'Depot':save('depot',equity),'Kandidaten':save('kandidaten',pd.DataFrame(all_e)),'Ausschluesse':save('ausschluesse',pd.DataFrame(all_r)),'Abdeckung':save('abdeckung',status_df),'Universum':u,'PDF_Pruefung':pd.DataFrame(rejected,columns=['page','text'])}
    with pd.ExcelWriter(directory/'Dividenden_Backtest_2026.xlsx',engine='openpyxl') as w:
        for name,df in frames.items():df.to_excel(w,sheet_name=name,index=False)
        for s in w.book.worksheets:s.freeze_panes='A2';s.auto_filter.ref=s.dimensions
    print(json.dumps(summ,ensure_ascii=False,default=str,indent=2)); print('Bericht:',directory/'Dividenden_Backtest_2026.xlsx')
if __name__=='__main__':main()
