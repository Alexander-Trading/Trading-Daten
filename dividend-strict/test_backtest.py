import unittest
from types import SimpleNamespace
import pandas as pd
import numpy as np
import backtest as b

def opts(**kw):
    return SimpleNamespace(**(dict(start='2026-01-01',end='2026-01-12',capital=2500,fee=1,spread=0,next_day=False,min_yield=.01,max_avg=None,min_turnover=1,require_confirmation=False)|kw))
def frame():
    idx=pd.bdate_range('2025-11-03','2026-01-12')
    h=pd.DataFrame({'Close':100.,'Volume':100000.,'Dividends':0.,'Stock Splits':0.},index=idx)
    for d in ['2025-11-10','2025-12-01','2025-12-15','2026-01-05']:
        h.loc[d,'Dividends']=2.;h.loc[d,'Close']=98.
    h.loc['2026-01-06','Close']=99.;h.loc['2026-01-07','Close']=101.
    return b.convert(h,{'unit':1},None)
class Test(unittest.TestCase):
    def test_isin(self):
        self.assertTrue(b.valid_isin('US0378331005'));self.assertFalse(b.valid_isin('US0378331006'));self.assertFalse(b.valid_isin('bad'))
    def test_candidate(self):
        e,r=b.candidates(frame(),'A','A',{'ticker':'A','currency':'EUR'},opts(),{})
        self.assertEqual(len(e),1);self.assertEqual(e[0]['avg'],1);self.assertEqual(e[0]['buy'],pd.Timestamp('2026-01-02'));self.assertIsNone(e[0]['pay'])
        e,_=b.candidates(frame(),'A','A',{'ticker':'A','currency':'EUR'},opts(require_confirmation=True),{});self.assertEqual(e,[])
    def test_cash_and_pending(self):
        h=frame();info={'ticker':'A','currency':'EUR'}; e,_=b.candidates(h,'A','A',info,opts(),{})
        s,t,d=b.simulate(e,{'A':h},opts());self.assertEqual(s['closed'],1);self.assertEqual(t.iloc[0]['sell'],pd.Timestamp('2026-01-07'));self.assertAlmostEqual(s['end_cash_eur'],2500);self.assertEqual(s['end_unpaid_claims_eur'],48);self.assertAlmostEqual(s['end_equity_eur'],2548);self.assertEqual(s['fees_eur'],2)
        e,_=b.candidates(h,'A','A',info,opts(),{('A','2026-01-05'):{'payment_date':'2026-01-09','announced_on':'2025-12-01'}})
        s,t,d=b.simulate(e,{'A':h},opts());self.assertAlmostEqual(s['end_cash_eur'],2548);self.assertEqual(s['end_unpaid_claims_eur'],0)
    def test_open_loss(self):
        h=frame();h.loc['2026-01-07':,'eur']=95
        e,_=b.candidates(h,'A','A',{'ticker':'A','currency':'EUR'},opts(),{})
        s,t,d=b.simulate(e,{'A':h},opts());self.assertEqual(s['closed'],0);self.assertLess(s['end_equity_eur'],2500)
    def test_additional_dividends_on_open_position(self):
        h=frame();h.loc['2026-01-07':,'eur']=95
        h.loc['2026-01-09','div_native']=2
        e,_=b.candidates(h,'A','A',{'ticker':'A','currency':'EUR'},opts(),{('A','2026-01-05'):{'payment_date':'2026-01-06'}})
        s,t,d=b.simulate(e,{'A':h},opts(),{('A','2026-01-09'):{'payment_date':'2026-01-12'}})
        self.assertEqual(s['closed'],0);self.assertEqual(t.iloc[0]['dividend_events'],2);self.assertAlmostEqual(s['paid_dividends_eur'],96);self.assertAlmostEqual(t.iloc[0]['dividend_paid_eur'],96)
    def test_stricter_recovery_filter(self):
        h=frame();info={'ticker':'A','currency':'EUR'}
        e,r=b.candidates(h,'A','A',info,opts(min_previous=12),{})
        self.assertEqual(e,[]);self.assertIn('12',r[0]['reason'])
        e,r=b.candidates(h,'A','A',info,opts(min_previous=3,max_previous=0),{})
        self.assertEqual(e,[]);self.assertIn('zu lange',r[0]['reason'])
    def test_same_day_reentry(self):
        h=frame();e,_=b.candidates(h,'A','A',{'ticker':'A','currency':'EUR'},opts(),{}); extra=dict(e[0],isin='B',ticker='B',buy=pd.Timestamp('2026-01-07'),ex=pd.Timestamp('2026-01-08'))
        h2=h.copy();h2.loc['2026-01-08','eur']=102
        s,t,d=b.simulate(e+[extra],{'A':h,'B':h2},opts());self.assertEqual(len(t),2);self.assertEqual(t.iloc[0]['sell'],t.iloc[1]['buy'])
        s,t,d=b.simulate(e+[extra],{'A':h,'B':h2},opts(next_day=True));self.assertEqual(len(t),1)
    def test_missing_previous_recovery(self):
        h=frame();h.loc['2025-12-15':'2026-01-02','eur']=90
        e,r=b.candidates(h,'A','A',{'ticker':'A','currency':'EUR'},opts(),{});self.assertFalse(e);self.assertIn('Vorherige Erholung offen',r[0]['reason'])
if __name__=='__main__':unittest.main()
