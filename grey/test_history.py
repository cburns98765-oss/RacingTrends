import unittest
from datetime import date,timedelta
from cards import form
from history import figures,identity,northern,results,filename_date,north_guides
from unittest.mock import patch, Mock

class HistoryTests(unittest.TestCase):
    def test_filename_calendar_date(self):
        day=date(2027,1,1)
        for name in ('1-01-2027-afternoon-racecard.pdf','01-01-2027-racecard.pdf','sunderland-1-1-2027-racecard.pdf'):
            self.assertEqual(filename_date('/downloads/'+name),day)
        self.assertEqual(filename_date('/downloads/11-01-2027-racecard.pdf'),date(2027,1,11))
        self.assertIsNone(filename_date('/downloads/31-02-2027-racecard.pdf'))
        self.assertIsNone(filename_date('/downloads/111-01-2027-racecard.pdf'))

    def test_filename_and_pdf_date_must_match(self):
        day=date(2027,1,1)
        html='<a href="/downloads/1-01-2027-afternoon-racecard.pdf">Card</a><a href="/downloads/11-01-2027-racecard.pdf">Later</a>'
        get=Mock(return_value=b'pdf')
        make=Mock()
        page=Mock()
        page.extract_text.return_value='NEWCASTLE\n01 January 2027\nRace 1 14:36 480m Flat (A4)\n'
        with patch('history.PdfReader',return_value=Mock(pages=[page])):
            found=north_guides('Newcastle',[day],html,'https://example.org',get,make)
            self.assertIn('14:36',found[day])
            get.assert_called_once_with('https://example.org/downloads/1-01-2027-afternoon-racecard.pdf')
            page.extract_text.return_value=page.extract_text.return_value.replace('01 January','11 January')
            self.assertEqual(north_guides('Newcastle',[day,date(2027,1,11)],html.split('<a href="/downloads/11')[0],'https://example.org',get,make),{})

    def test_time(self):
        text="""OFF 14:36:29 Trainer -10
Race 1 14.36 450m Flat (A2)
Example Runner 3 5.12 1122 2nd 1 EP,Rails 32.1 5/2 27.60"""
        self.assertEqual(results(text)[identity('EXAMPLE RUNNER',450)], [27.5,5.12,1,0,1,0])
        self.assertEqual(results(text.replace('14:36','14:56')), {})
        self.assertEqual(results(text.replace('A2','Hcp')), {})

    def test_merge(self):
        day=date(2026,12,16)
        history={identity('Runner',450):{day-timedelta(days=n):figures(27.6,'EP,Wide') for n in (0,1,2,91)}}
        self.assertEqual(form('',450,day,history,'Runner')['count'],2)
        self.assertEqual(form('',480,day,history,'Runner')['count'],0)
        self.assertEqual(form('',450,day,history,'Other')['count'],0)
        block="15.Dec 450 1 EP A2 27.30\n13.Dec 450 2 EP A2 27.60"
        result=form(block,450,day,history,'RUNNER')
        self.assertEqual(result['recovered'],1)
        self.assertAlmostEqual(result['avg'],27.5)

    def test_traps(self):
        text="Race 2 14:20 480m Flat (A5)\n1 VACANT\n"+''.join(f'{i} DOG {i} (M) Test Trainer\n' for i in range(2,7))
        r,dogs=next(northern(text,'Newcastle'))
        self.assertEqual(dogs[2],'Dog 2')
        self.assertNotIn(1,dogs)
        self.assertIsNone(next(northern(text.replace('2 DOG','3 DOG'),'Newcastle'))[1])

if __name__=='__main__':
    unittest.main()
