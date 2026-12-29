import unittest
from argparse import Namespace
import pandas as pd
import backtest_years as m

class TestYears(unittest.TestCase):
    def test_year_reset_and_filters(self):
        for y in m.YEARS:
            s=m.settings(y,Namespace(offline=True))
            self.assertEqual((s.start,s.end,s.capital),(f'{y}-01-01',f'{y}-12-31',2500))
            self.assertEqual((s.min_previous,s.max_avg,s.max_previous,s.max_volatility,s.trend),(12,3,10,.03,True))
            self.assertEqual(m.b.simulate([],{},s)[0]['end_equity_eur'],2500)
    def test_payment_audit(self):
        idx=pd.bdate_range('2023-01-03','2023-01-06')
        h=pd.DataFrame({'div_native':[1.,0.,1.,0.]},index=idx)
        trades=pd.DataFrame([dict(isin='A',name='A',ticker='A',ex=idx[0],sell=idx[-1],qty=10,currency='USD')])
        payments={('A','2023-01-03'):dict(payment_date='2023-01-05',source='https://example.com',dividend_native='1')}
        a=m.dividend_audit(trades,{'A':h},payments,2023)
        self.assertEqual(len(a),2)
        self.assertEqual(a[0]['status'],'Zahlungstag belegt')
        self.assertEqual(a[1]['status'],'Zahlungstag offen – keine Wiederanlage')
if __name__=='__main__':unittest.main()
