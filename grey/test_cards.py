import unittest
from datetime import date
from cards import assess,form,update_results

class Tests(unittest.TestCase):
    def setUp(self):
        self.r=dict(track='Monmore',grade='D2',dist=264)
        self.dogs={i:dict(count=3,avg=16-i*.05,spread=.25,ep=2/3,outs=2/3,
                          ins=0,priorhit=0,early=None,name='Dog '+str(i)) for i in range(1,7)}
        self.draw={'Monmore 264':{'6':[100,21,500]}}
    def picks(self):
        assess(self.r,self.dogs,self.draw)
        return [p['rule'] for p in self.r['picks']]
    def test_both(self):
        self.assertEqual(self.picks(),['A','B'])
        self.assertTrue(self.r['dogs'][-1]['wide'])
        self.assertTrue(0<self.r['dogs'][-1]['risk']<100)
    def test_gap(self):
        del self.dogs[5]
        self.assertEqual(self.picks(),['A','B'])
    def test_missing(self):
        self.dogs[2]['count']=2
        self.assertEqual(self.picks(),[])
    def test_range(self):
        self.dogs[6]['spread']=.251
        self.assertEqual(self.picks(),[])
    def test_draw(self):
        self.draw['Monmore 264']['6'][0]=99
        self.assertEqual(self.picks(),['A'])
    def test_trip(self):
        self.r.update(grade='A1',dist=480)
        self.assertEqual(self.picks(),[])
    def test_dates(self):
        block='\n'.join(s+' 264 5 EPace,Wide D3 *15.25' for s in ['01.Jan','31.Dec','25.Dec','01.Sep'])
        self.assertEqual(form(block,264,date(2026,1,1))['count'],2)
    def test_settle(self):
        raw='event_id,menu_hint,event_name,event_dt,selection_name,win_lose,bsp\n'+''.join(
            f'{i},Romford 1st Jan,A1 400m,01-01-2026 14:30,{j}. Dog{i},{int(j==2)},3.00\n'
            for i in range(10) for j in range(1,6))
        draw={'stats':{}}
        ledger=[dict(date='2026-01-01',track='Romford',dist=400,grade='A1',trap=2,name=n)
                for n in ('Dog1','Dog99')]
        update_results(date(2026,1,1),draw,ledger,raw.encode())
        self.assertEqual(ledger[0]['net'],1.96)
        self.assertNotIn('net',ledger[1])
        self.assertEqual(draw['stats']['Romford 400']['2'],[10,10,60])

if __name__=='__main__':
    unittest.main()
