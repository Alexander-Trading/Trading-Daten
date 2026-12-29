import unittest,pandas as pd
from compare import replay,Rule
class Test(unittest.TestCase):
    def setup_data(self):
        idx=pd.bdate_range('2025-01-02','2025-01-15')
        h=pd.DataFrame(dict(eur=[100,98,97,96,94,93,92,92,92,92],fx=1.,div_native=[0,2,0,0,0,0,0,0,0,0]),index=idx)
        e=dict(isin='A',buy=idx[0],ex=idx[1],native_div=2,avg=1.,yield_=0.02,liquidity=10000,volatility=.01)
        e['yield']=.02
        return [e],{'A':h}
    def test_time_exit(self):
        e,h=self.setup_data(); s,t,c=replay(e,h,2025,Rule('time',max_days=3))
        self.assertEqual(t[0]['hold_sessions'],3); self.assertEqual(t[0]['reason'],'Zeitlimit');self.assertEqual(s['open'],0)
        self.assertEqual(s['claims_missing'],1);self.assertEqual(s['dividends_paid'],0)
    def test_base_no_recovery(self):
        e,h=self.setup_data();s,t,c=replay(e,h,2025,Rule('base'));self.assertEqual(s['open'],1)
    def test_stop_real_close(self):
        e,h=self.setup_data();s,t,c=replay(e,h,2025,Rule('stop',stop=.05));self.assertEqual(t[0]['reason'],'Stop');self.assertLess(t[0]['stock_pnl'],0)
if __name__=='__main__':unittest.main()
