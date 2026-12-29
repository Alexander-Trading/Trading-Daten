import unittest,pandas as pd,numpy as np
import ultra
class Test(unittest.TestCase):
    def data(self):
        idx=pd.bdate_range('2020-01-01','2023-12-31')
        raw=pd.DataFrame({'Close':100+np.arange(len(idx))*.01,'Volume':100000,'Dividends':0.,'Stock Splits':0.},index=idx)
        for i in range(50,len(idx),50):raw.iloc[i,raw.columns.get_loc('Dividends')]=2.
        h=ultra.b.convert(raw,{'unit':1},None)
        events=ultra.edge.screen(h,'X','X',{'ticker':'X','currency':'EUR'})
        return h,next(e for e in events if e['screen']=='Strict')
    def test_numeric(self):
        h,e=self.data();r,reason=ultra.extra(h,e);self.assertEqual(reason,'OK');self.assertGreaterEqual(r['wins'],10)
    def test_volatility(self):
        h,e=self.data();h.loc[e['buy'],'volatility']=.02;actual,why=ultra.extra(h,e);self.assertIsNone(actual);self.assertEqual(why,'Volatilität')
    def test_calendar(self):
        h,e=self.data();self.assertEqual(ultra.calendar_status(h,e,[]),'Nicht verfügbar')
        self.assertIn('Quartalszahlen',ultra.calendar_status(h,e,[e['ex']]))
if __name__=='__main__':unittest.main()
