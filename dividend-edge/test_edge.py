import unittest,pandas as pd,numpy as np
import edge
class Test(unittest.TestCase):
    def test_only_past_events(self):
        idx=pd.bdate_range('2020-01-01','2023-12-31')
        raw=pd.DataFrame({'Close':100+np.arange(len(idx))*.01,'Volume':100000,'Dividends':0.,'Stock Splits':0.},index=idx)
        for i in range(50,len(idx),50):raw.iloc[i,raw.columns.get_loc('Dividends')]=2.
        h=edge.b.convert(raw,{'unit':1},None)
        e=edge.screen(h,'X','X',{'ticker':'X','currency':'EUR'})
        self.assertTrue(e)
        self.assertTrue(all(x['wins']==12 and x['year']==2023 for x in e))
    def test_empty(self):
        h=pd.DataFrame({'Dividends':[]})
        self.assertEqual(edge.screen(h,'X','X',{}),[])
if __name__=='__main__':unittest.main()
