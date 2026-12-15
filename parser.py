"""Public Telegram HTML → telegram.json. Python 3.12+, standard library only."""
import argparse
import json
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

CHANNEL = 'yaroslavshanko'
URL = f'https://t.me/s/{CHANNEL}'
KYIV = ZoneInfo('Europe/Kyiv')
PATH = Path(__file__).with_name('telegram.json')
KEEP_DAYS = 7
TARGETS = tuple(str(q) for q in range(1,7)) + tuple(f'{q}.{sub}' for q in range(1,7) for sub in range(1,5 if q==4 else 4))
MAX_PAGES = 30

class TelegramHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.post = None
        self.root_depth = self.text_depth = None
        self.posts = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'div':
            self.depth += 1
            match = re.fullmatch(CHANNEL + r'/(\d+)', a.get('data-post', ''))
            if match and self.post is None:
                self.root_depth = self.depth
                self.post = {'id': int(match[1]), 'text': '', 'posted': None}
            if self.post and 'tgme_widget_message_text' in a.get('class', '').split():
                self.text_depth = self.depth
        if self.post and tag == 'time' and a.get('datetime'):
            self.post['posted'] = a['datetime']
        if self.text_depth is not None and tag == 'br':
            self.post['text'] += '\n'

    def handle_data(self, data):
        if self.text_depth is not None:
            self.post['text'] += data

    def handle_endtag(self, tag):
        if tag != 'div':
            return
        if self.text_depth == self.depth:
            self.text_depth = None
        if self.root_depth == self.depth and self.post is not None:
            if self.post['posted']:
                self.post['text'] = self.post['text'].strip()
                self.posts.append(self.post)
            self.post = None
            self.root_depth = None
        self.depth -= 1

def posted(p):
    return datetime.fromisoformat(p['posted'].replace('Z', '+00:00')).astimezone(KYIV)

def download(url):
    req = Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; Svitlo52/1.0)', 'Accept': 'text/html'})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=25) as response:
                html = response.read(5_000_001)
                if len(html) > 5_000_000:
                    raise ValueError('Telegram page exceeds size limit')
                parser = TelegramHTML()
                parser.feed(html.decode('utf-8'))
                if not parser.posts:
                    raise ValueError('No Telegram post timestamps found (HTML changed or access blocked)')
                return parser.posts
        except (OSError, ValueError) as exc:
            if attempt == 2:
                raise
            print(f'Retry {attempt + 1}: {exc}', file=sys.stderr)
            time.sleep(3 * (attempt + 1))

def collect(old, now):
    # Check recent pages plus catch up if a run was missed. Keep edited posts by ID.
    cutoff = now.date() - timedelta(days=KEEP_DAYS)
    known = {p['id']: p for p in old.get('posts', [])}
    last = old.get('last_seen_id', 0) if old.get('schema') == 2 else 0
    # Today and yesterday on the initial run; catch up after missed runs within retention.
    recent = now.date() - timedelta(days=1)
    before = None
    seen = {}
    complete = False
    for _ in range(MAX_PAGES):
        page = download(URL + (f'?before={before}' if before else ''))
        ids = [p['id'] for p in page]
        minimum = min(ids)
        if before is not None and minimum >= before:
            raise ValueError('Telegram pagination did not advance')
        seen.update({p['id']: p for p in page})
        oldest = min(posted(p).date() for p in page)
        if oldest <= recent and (not last or minimum <= last):
            complete = True
            break
        if oldest < cutoff:
            complete = True
            break
        before = minimum
    if not complete:
        raise ValueError('Page limit reached before catching up; previous data preserved')
    known.update(seen)
    return sorted((p for p in known.values() if posted(p).date() >= cutoff and POWER.search(p['text']) and QUEUE.search(normalize(p['text']))), key=lambda p:p['id']), max(last, max(seen))

NUM = r'[1-6](?:[.,][1-9])?(?!\d|[.,]\d|:\d)'
SEP = r'(?:\s*[,;/]\s*|\s+(?:та|і|й|або)\s+)'
LIST = rf'{NUM}(?:{SEP}{NUM})*'
QUEUE = re.compile(rf'(?<!\w)(?P<kind>під\s*черг\w*|черг\w*)\s*(?:№\s*)?[:–-]?\s*(?P<nums>{LIST})(?:\s*\((?P<sub>[^)]*)\))?', re.I)
POWER = re.compile(r'електро(?:енергі|постач|живлен)|знеструм|світл|відключен|вимкнен', re.I)
RESTORE = re.compile(r'відновлен[оаі]|відновил[ио]|відновлено\s+електро|заживлен[оаі]|електропостачання\s+відновлено|світло\s+(?:є|повернулось)', re.I)
CANCEL = re.compile(r'скасован[оаі]|скасувал[и]|не\s+(?:буде\s+відключення|планується\s+відключення)|відключення\s+не\s+буде', re.I)
EXTEND = re.compile(r'продовжен[оаі]|продовжили|подовжен[оаі]|триватиме\s+до|продовжується', re.I)
OUTAGE = re.compile(r'відключ|вимкнен|знеструм|без\s+(?:світла|електроенергії)', re.I)
CLOCK = r'(?:[01]?\d|2[0-3])[:.][0-5]\d|24:00'
RANGE = re.compile(rf'(?<![\d.])(?P<a>{CLOCK})\s*(?:до|[-–—−])\s*(?P<b>{CLOCK})(?!\d|\.\d)', re.I)
UNTIL = re.compile(rf'\bдо\s*(?P<b>{CLOCK})(?!\d|\.\d)', re.I)
AT = re.compile(rf'\b(?:о|об|з|станом\s+на)\s*(?P<b>{CLOCK})(?!\d|\.\d)', re.I)
DATE = re.compile(r'(?<![\d.])([0-3]?\d)[./]([01]?\d)(?:[./](\d{4}|\d{2}))?(?![\d.:])')
MONTHS = 'січня лютого березня квітня травня червня липня серпня вересня жовтня листопада грудня'.split()

def normalize(text):
    return re.sub(r'[^\S\n]+', ' ', text.replace('\u200b', '').replace('\xa0',' ')).strip().lower()

def numbers(s):
    return [m.group().replace(',', '.') for m in re.finditer(NUM, s)]

def matches_queue(text, target='5.2'):
    """A generic parent applies to each of its subqueues; explicit subqueues
    constrain that parent. A parent-only view never marks partial outages
    as affecting the entire parent."""
    parent = target.split('.')[0]
    generic = False
    explicit = set()
    for m in QUEUE.finditer(text):
        nums = numbers(m['nums'])
        if m['kind'].startswith('під'):
            explicit.update(n for n in nums if n.startswith(parent + '.'))
            continue
        explicit.update(n for n in nums if n.startswith(parent + '.'))
        subs = set(numbers(m['sub'] or ''))
        if nums == [parent] and m['sub'] and 'під' in m['sub']:
            subs.update(parent + '.' + n for n in list(subs) if '.' not in n)
        explicit.update(n for n in subs if n.startswith(parent + '.'))
        if parent in nums:
            generic = True
    if '.' not in target:
        return generic and not explicit
    return target in explicit or (generic and not explicit)

def selected_date(text, p):
    base = posted(p).date()
    # Remove queue mentions and clock ranges first, so 5.2 or 11.30 is not a date.
    clean = QUEUE.sub(' ', text)
    clean = RANGE.sub(' ', clean)
    clean = UNTIL.sub(' ', clean)
    clean = AT.sub(' ', clean)
    for m in DATE.finditer(clean):
        d, mo = int(m[1]), int(m[2])
        if m[3]:
            y = int(m[3]); y += 2000 if y < 100 else 0
            try: return date(y, mo, d)
            except ValueError: continue
        candidates = []
        for y in (base.year-1, base.year, base.year+1):
            try: candidates.append(date(y,mo,d))
            except ValueError: pass
        if candidates:
            return min(candidates, key=lambda x:abs(x-base))
    for i, month in enumerate(MONTHS,1):
        m = re.search(rf'\b(\d{{1,2}})\s+{month}\b', clean)
        if m:
            candidates = []
            for y in (base.year-1,base.year,base.year+1):
                try: candidates.append(date(y,i,int(m[1])))
                except ValueError: pass
            if candidates: return min(candidates,key=lambda x:abs(x-base))
    if 'завтра' in clean: return base + timedelta(days=1)
    if 'вчора' in clean: return base - timedelta(days=1)
    return base

def clock(s):
    h,m = map(int,s.replace('.',':').split(':'))
    return h*60+m

def stamp(day, minute):
    return datetime.combine(day, datetime.min.time(), KYIV) + timedelta(minutes=minute)

def parse(p, target='5.2'):
    text = normalize(p['text'])
    if not POWER.search(text) or not (matches_queue(text,target) or any(matches_queue(l,target) for l in text.splitlines())):
        # Multi-line lists may have explicit subqueues for another queue as well.
        return []
    # Separate self-contained lines with different queues and different intervals.
    lines = [l for l in text.splitlines() if QUEUE.search(l) and RANGE.search(l)]
    groups = lines if len(lines) > 1 else [text]
    if len(groups) == 1 and len(list(RANGE.finditer(text))) > 1 and len(list(QUEUE.finditer(text))) > 1:
        # Ambiguous mapping; don't assign all intervals to 5.2.
        return []
    events = []
    for part in groups:
        if not matches_queue(part,target):
            continue
        day = selected_date(part,p) if len(groups)==1 else selected_date(QUEUE.sub(' ',text.splitlines()[0]) + '\n' + part,p)
        if abs((day-posted(p).date()).days)>7:
            continue
        kinds = [k for k,rx in [('cancel',CANCEL),('restore',RESTORE),('extend',EXTEND)] if rx.search(part)]
        if len(kinds)>1: continue
        if kinds == ['restore'] and re.search(r'буде\s+відновлено|планується\s+віднов|очікується\s+віднов|не\s+відновлено',part): continue
        kind = kinds[0] if kinds else 'outage'
        if not kinds and not OUTAGE.search(text): continue
        if kind == 'outage' and re.search(r'\b(?:можлив[еі]|можуть|ймовірн\w*)\s+(?:бути\s+)?відключ',text):
            continue
        ranges = list(RANGE.finditer(part))
        if ranges:
            for r in ranges:
                a,b = clock(r['a']),clock(r['b'])
                if a >= 1440 or a == b: continue
                if b < a: b += 1440
                events.append((kind, stamp(day,a),stamp(day,b)))
        elif kind == 'extend' and (m:=UNTIL.search(part)):
            events.append((kind,None,stamp(day,clock(m['b']))))
        elif kind in ('restore','cancel'):
            m=AT.search(part)
            at=stamp(day,clock(m['b'])) if m else (posted(p).replace(second=0,microsecond=0) if day==posted(p).date() else stamp(day,0))
            events.append((kind,at,None))
    return events

def build(old, posts, now, last_seen, target='5.2'):
    # Rebuild from source posts so edits/dedup are deterministic. Initial seed only
    # represents the three intervals from the supplied HTML until their posts arrive.
    by_id={p['id']:p for p in posts}
    seed=[s for s in old.get('seed',[]) if int(s['post'].rsplit('/',1)[1]) not in by_id and date.fromisoformat(s['date'])>=now.date()-timedelta(days=KEEP_DAYS)]
    sequence=[]
    for s in seed:
        a=stamp(date.fromisoformat(s['date']),clock(s['from']))
        b=stamp(a.date(),clock(s['to']))
        if b<=a:b+=timedelta(days=1)
        sequence.append((int(s['post'].rsplit('/',1)[1]),None,[('outage',a,b)]))
    for p in posts:
        events=parse(p,target)
        if events: sequence.append((p['id'],p,events))
    intervals=[]
    latest=old.get('seed_latest') if seed else None
    for ident,p,events in sorted(sequence,key=lambda x:x[0]):
        link=f'https://t.me/{CHANNEL}/{ident}'
        for kind,a,b in events:
            when=posted(p) if p else a
            applied=False
            if kind=='outage':
                intervals.append((a,b,link)); applied=True
            elif kind=='extend':
                # A full interval is an explicit new window. A bare "до" extends
                # the latest nearby interval, never creates a start time.
                if a is not None:
                    intervals.append((a,b,link)); applied=True
                else:
                    candidates=[(i,x) for i,x in enumerate(intervals) if x[0]<=when and x[1]>=when-timedelta(hours=3)]
                    if candidates:
                        i,(start,end,_)=max(candidates,key=lambda t:t[1][1])
                        if b<=start or (b<when and end.date()>b.date()): b+=timedelta(days=1)
                        if b>end:intervals[i]=(start,b,link);applied=True
            elif kind in ('restore','cancel'):
                new=[]
                for start,end,source in intervals:
                    if b is not None:
                        # Remove only overlap with the explicitly cancelled/restored range.
                        if start<b and end>a:
                            applied=True
                            if start<a:new.append((start,a,source))
                            if end>b:new.append((b,end,source))
                        else:new.append((start,end,source))
                    elif kind=='restore' and start<=a<end:
                        if start<a:new.append((start,a,source))
                        applied=True
                    elif kind=='cancel' and start.date()==a.date() and end>a:
                        # A generic cancellation removes the next/ongoing window only
                        # when unambiguous (see guard below).
                        new.append((start,end,source))
                    else:new.append((start,end,source))
                if kind=='cancel' and b is None:
                    candidates=[x for x in new if (x[0].date()==a.date() or x[0]<=a<x[1]) and x[1]>a]
                    if len(candidates)==1:
                        x=candidates[0];new.remove(x)
                        if x[0]<a:new.append((x[0],a,x[2]))
                        applied=True
                intervals=new
            if p and (applied or kind in ('cancel','restore','extend')):
                latest={'post':link,'posted':p['posted'],'date':(a or b).date().isoformat(),'from':a.strftime('%H:%M') if a else None,'to':b.strftime('%H:%M') if b else None,'text':p['text'],'kind':kind,'applied':applied}
    # Split across midnight, merge overlapping/identical windows for each day.
    days={}
    for a,b,link in sorted(intervals):
        while a<b:
            end=min(b,stamp(a.date()+timedelta(days=1),0))
            if a.date()>=now.date()-timedelta(days=KEEP_DAYS):
                days.setdefault(a.date(),[]).append((clock(a.strftime('%H:%M')),1440 if end.date()!=a.date() else clock(end.strftime('%H:%M')),link))
            a=end
    sure=[]
    for day,rows in sorted(days.items()):
        merged=[]
        for a,b,link in sorted(rows):
            if merged and a<=merged[-1][1]:
                merged[-1]=(merged[-1][0],max(b,merged[-1][1]),link)
            else:merged.append((a,b,link))
        for a,b,link in merged:
            fmt=lambda m:f'{m//60:02d}:{m%60:02d}'
            sure.append({'date':day.isoformat(),'from':fmt(a),'to':fmt(b),'post':link})
    return {'checked':now.astimezone(timezone.utc).isoformat(timespec='seconds'),'channel':URL,'latest':latest,'sure':sure,'posts':posts,'seed':seed,'seed_latest':old.get('seed_latest') if seed else None,'last_seen_id':last_seen}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--file',type=Path,default=PATH)
    args=ap.parse_args()
    old=json.loads(args.file.read_text(encoding='utf-8'))
    now=datetime.now(KYIV)
    posts,last=collect(old,now)
    # Preserve the original 5.2 seed during migration; all other queues
    # start with verified channel posts only. Keep internal archive once.
    old_queues=old.get('queues', {})
    result={'schema':2,'checked':now.astimezone(timezone.utc).isoformat(timespec='seconds'),
            'channel':URL,'posts':posts,'last_seen_id':last,'queues':{}}
    for target in TARGETS:
        previous=old_queues.get(target, old if target=='5.2' and not old_queues else {})
        data=build(previous,posts,now,last,target)
        result['queues'][target]={k:data[k] for k in ('latest','sure','seed','seed_latest')}
    # Preserve the legacy frontend format for a safe rolling upgrade.
    result.update({k:result['queues']['5.2'][k] for k in ('latest','sure')})
    temp=args.file.with_suffix('.tmp')
    temp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    temp.replace(args.file)
    print(f'Checked {len(posts)} retained posts across {len(TARGETS)} queue selections.')

if __name__=='__main__':
    try: main()
    except Exception as exc:
        print(f'Telegram update failed; data unchanged: {exc}',file=sys.stderr)
        sys.exit(1)
