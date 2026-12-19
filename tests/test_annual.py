import unittest
from datetime import date
from trends.shortlist import annual_rows,rank_field

def row(d,**kw):
    return dict(dict(date=d,id=d,off='14:00',limit=70,kinds=[],dist=10),**kw)

class AnnualTests(unittest.TestCase):
    def select(self,rows,when=date(2026,12,17),assumed=False):
        return annual_rows(rows,when,dict(dist_f=10,kinds=[],**{'class':5}),70,assumed)
    def test_anniversary(self):
        first=row('2025-12-03')
        self.assertEqual(self.select([first,row('2024-12-02'),row('2026-12-16')]),[first])
        self.assertEqual(self.select([first,row('2025-12-17'),row('2025-12-16')]),[row('2025-12-17')])
    def test_reject(self):
        for change in (dict(limit=80),dict(kinds=['conditional']),dict(dist=10.2)):
            self.assertFalse(self.select([row('2025-12-17',**change)]))
        self.assertFalse(self.select([row('2025-12-17')],assumed=True))
    def test_new_year(self):
        self.assertEqual(self.select([row('2024-12-30'),row('2025-01-02'),row('2025-12-31')],date(2026,1,1)),[row('2025-01-02')])
    def test_priority(self):
        bad={'reason':'Too few renewals'}
        p=dict(ages=[4],band=[66,71],rules=dict(runs=[1,3,26],days=[1,28,22],last=[1,10,28]))
        field=[dict(horse='Test',age=4,mark=70,styles='',days=10,runs=2,last=1)]
        def check(a,b,c):
            return rank_field(field,a,c,True,0,None,b)
        self.assertEqual(check(p,p,p),'exact')
        self.assertEqual(check(bad,dict(p,ages=[5]),p),'annual')
        self.assertEqual(field[0]['status'],'Pass')
        self.assertEqual(check(bad,bad,p),'wider')
        self.assertIsNone(check(bad,bad,bad))
        self.assertEqual(field[0]['status'],'Pass')

    def test_yard_boundary(self):
        for gap in (-31,-30,-6,0,6,30,31):
            self.assertEqual(bool(self.select([row('2025-12-19',dist=10+gap/220)])),abs(gap)<=30)
    def test_holiday(self):
        self.assertFalse(self.select([row('2025-12-26')]))
        self.assertEqual(self.select([row('2025-12-26'),row('2025-12-27')],date(2026,12,26)),[row('2025-12-26')])
    def test_weekday(self):
        saturday=row('2025-12-20')
        self.assertEqual(self.select([row('2025-12-19'),saturday],date(2026,12,19)),[saturday])
    def test_divisions(self):
        one=row('2025-12-20',title='Old Name Handicap (Div 1)',name='oldname',id='1')
        two=dict(one,title='Old Name Handicap (Div 2)',id='2')
        third=dict(two,title='Other Handicap (Div 2)',name='other',id='3')
        self.assertEqual(self.select([one,third,two,two]),[one,two])
