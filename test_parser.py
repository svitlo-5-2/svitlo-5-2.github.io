import unittest
from datetime import datetime
from parser import KYIV, TelegramHTML, parse, matches_queue, build

NOW = datetime(2026,12,14,17,0,tzinfo=KYIV)
def post(text, id=1, when='2026-12-14T09:08:21Z'):
    return {'id':id,'posted':when,'text':text}

class ParserTests(unittest.TestCase):
    def test_queues(self):
        cases = {
            'черга 5':True, 'черги 2 та 5':True, 'черги 1, 3, 5':True,
            'черга 5 (підчерга 5.2)':True, 'підчерга 5.2':True,
            'черга 5 (підчерги 5.1 та 5.2)':True,
            'черга 5 (підчерга 5.1)':False, 'черга 5 (підчерга 5.3)':False,
            'черга 2 (підчерга 2.3)':False, 'черга 5 (усі підчерги)':True,
            'черга 5 (підчерги 1, 3)':False, 'черга 5.1':False,
            'черги 2 (підчерга 2.3) та черги 5 (підчерга 5.2).':True,
            'черга 5.2.':True, 'черга 5.':True, 'черга 15':False,
            'черга 5, підчерга 5.1':False, 'черга 5 (підчерги 5.2, 5.3)':True,
        }
        for text,expected in cases.items():
            with self.subTest(text=text): self.assertEqual(matches_queue(text),expected)
    def test_all_queues(self):
        text='Відключення черги 2 (підчерга 2.3) та черги 5 з 11:30 до 14:30'
        p=post(text)
        for q in ('2.3','5','5.1','5.2','5.3'):
            self.assertEqual(len(parse(p,q)),1,q)
        for q in ('2','2.1','2.2','4.4','6.1'):
            self.assertFalse(parse(p,q),q)

    def test_isolated_cancellation(self):
        posts=[post('Відключення черги 5 з 11:30 до 14:30'),
               post('Скасовано відключення підчерги 5.1 з 11:30 до 14:30',2)]
        self.assertFalse(build({},posts,NOW,2,'5.1')['sure'])
        self.assertEqual(len(build({},posts,NOW,2,'5.2')['sure']),1)

    def test_actual_sample(self):
        p=post('За інформацією АТ "Херсонобленерго" сьогодні, 14.12, планується відключення електроенергії черги 2 (підчерга 2.3) та черги 5 (підчерга 5.2). Орієнтовний час відключення: з 11:30 до 14:30.')
        [(kind,a,b)]=parse(p)
        self.assertEqual((kind,a.isoformat(),b.isoformat()),('outage','2026-12-14T11:30:00+02:00','2026-12-14T14:30:00+02:00'))
    def test_date_kyiv(self):
        p=post('Сьогодні відключення черги 5 з 8:00 до 10:00',when='2026-12-14T22:30:00Z')
        self.assertEqual(parse(p)[0][1].day,15)
    def test_tomorrow_and_midnight(self):
        p=post('Завтра відключення черги 5 з 23:00 до 01:00')
        r=build({},[p],NOW,1)
        self.assertEqual([(s['date'],s['from'],s['to']) for s in r['sure']], [('2026-12-15','23:00','24:00'),('2026-12-16','00:00','01:00')])
    def test_year_rollover(self):
        p=post('1 січня відключення черги 5 з 9:00 до 11:00',when='2026-12-31T15:00:00Z')
        self.assertEqual(parse(p)[0][1].year,2027)
    def test_extension_and_restore(self):
        ps=[post('Відключення черги 5 з 11:30 до 14:30'),post('Відключення черги 5 продовжено до 16:00',2,'2026-12-14T12:10:00Z'),post('Електропостачання черги 5.2 відновлено о 15:00',3,'2026-12-14T13:01:00Z')]
        r=build({},ps,NOW,3)
        self.assertEqual(r['sure'][0]['to'],'15:00')
        self.assertEqual(r['latest']['kind'],'restore')
    def test_cancel_future(self):
        ps=[post('Відключення черги 5 з 17:00 до 19:00'),post('Відключення черги 5 скасовано',2,'2026-12-14T12:00:00Z')]
        self.assertEqual(build({},ps,NOW,2)['sure'],[])
    def test_partial_cancel(self):
        ps=[post('Відключення черги 5 з 11:30 до 16:30'),post('Відключення черги 5 з 13:00 до 14:00 скасовано',2,'2026-12-14T10:00:00Z')]
        self.assertEqual([(s['from'],s['to']) for s in build({},ps,NOW,2)['sure']],[('11:30','13:00'),('14:00','16:30')])
    def test_duplicate(self):
        ps=[post('Відключення черги 5 з 11:30 до 14:30'),post('Відключення черги 5 з 11:30 до 14:30',2)]
        self.assertEqual(len(build({},ps,NOW,2)['sure']),1)
    def test_other_queue(self):
        self.assertFalse(parse(post('Відключення черги 5 (підчерга 5.3) з 11:30 до 14:30')))
    def test_irrelevant(self):
        self.assertFalse(parse(post('Черга 5.2 отримала гуманітарну допомогу з 11:30 до 14:30')))
    def test_ambiguous_cancel(self):
        ps=[post('Відключення черги 5 з 17:00 до 19:00 та 21:00–23:00'),post('Відключення черги 5 скасовано',2,'2026-12-14T12:00:00Z')]
        r=build({},ps,NOW,2)
        self.assertEqual(len(r['sure']),2)
        self.assertFalse(r['latest']['applied'])
    def test_html(self):
        h=TelegramHTML()
        h.feed('<div class="tgme_widget_message" data-post="yaroslavshanko/1"><div class="tgme_widget_message_text">Відключення <b>черги 5</b><br>11:30–14:30 &amp; інше</div><div><time datetime="2026-12-14T09:08:21Z"></time></div></div>')
        self.assertEqual(h.posts[0]['text'],'Відключення черги 5\n11:30–14:30 & інше')
        self.assertTrue(parse(h.posts[0]))
    def test_multi_line(self):
        p=post('Відключення електроенергії сьогодні:\nчерга 2: 09:00–12:00\nчерга 5.2: 11:30–14:30')
        self.assertEqual(parse(p)[0][1].hour,11)
    def test_no_end(self):
        self.assertFalse(parse(post('Відключення черги 5 з 11:30')))
    def test_24(self):
        r=build({},[post('Відключення черги 5 з 21:00 до 24:00')],NOW,1)
        self.assertEqual(r['sure'][0]['to'],'24:00')
if __name__=='__main__':unittest.main()
