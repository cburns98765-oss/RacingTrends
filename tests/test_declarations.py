import unittest
from trends.declarations import penalty, withdrawals, refresh
from trends.shortlist import assess

class DeclarationTests(unittest.TestCase):
    def setUp(self):
        self.r=dict(region='gb',type='flat',hcap=True,course='Southwell (AW)',date='2026-12-16',off='15:40',renewals=[])
        self.r['runners']=[dict(horse='Runner '+str(i),number=i,or_dummy=0,age=4,lbs=65+n,form='21',days=4,**{'or':n}) for i,n in enumerate([70,67,63,61,61],1)]
        self.x=self.r['runners'][3]
        self.x['lbs']=131
    def test_mark(self):
        self.assertEqual(penalty(self.r,self.x),5)
        refresh(self.r,None,set())
        self.assertEqual(self.x['or'],66)
        self.assertFalse(refresh(self.r,None,set()))
    def test_no_inference(self):
        for k,v in [('form','12'),('days',10),('lbs',126),('age',3)]:
            self.assertFalse(penalty(self.r,dict(self.x,**{k:v})))
    def test_withdrawal(self):
        html='<div class="NonRunners__Row-a"><a href="/racing/racecards/2026-12-16/southwell/racecard/123/x">15:40</a><span class="NonRunners__Horse-x">1 <a href="/a">Runner 1</a></span></div>'
        nr=withdrawals(html)
        self.r['off']='16:10'
        refresh(self.r,None,nr)
        self.assertEqual(len(self.r['runners']),5)
        self.r['off']='15:40'
        refresh(self.r,None,nr)
        self.assertEqual(self.r['withdrawn'],['Runner 1'])
        self.assertEqual(len(self.r['runners']),4)
    def test_full_match(self):
        p=dict(ages=[4],band=[66,71],rules=dict(runs=[1,3,26],days=[1,28,22],last=[1,10,28]))
        v=dict(mark=66,age=4,runs=4,days=4,last=1)
        self.assertNotEqual(assess(p,v),'Match')
        v['runs']=3
        self.assertEqual(assess(p,v),'Match')
        del p['rules']['last']
        self.assertNotEqual(assess(p,v),'Match')
