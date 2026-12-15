"""Extract the submitted 2-page PDF layout. Requires PyMuPDF; no runtime dependency."""
import json, re, sys
from pathlib import Path
import fitz

# First text line of each cell, checked against the PDF grid. Cells in this PDF
# sometimes extend over their borders, so use the actual text starts.
STARTS = [
    [('1.1',56.75),('1.2',88.06),('1.3',109.25),('2.1',142.91),('2.2',157.92),('2.3',208.21),
     ('3.1',235.91),('3.2',254.70),('3.3',298.80),('4.1',351.13),('4.2',384.28),
     ('4.3',434.90),('4.4',459.52),('5.1',471.44),('5.2',535.41)],
    [('5.3',17.48),('6.1',33.19),('6.2',51.30),('6.3',76.92)],
]
def extract(path):
    doc=fitz.open(path)
    if len(doc)!=2: raise ValueError('PDF layout changed; verify row coordinates')
    times={}; addresses={}
    for page, starts in zip(doc,STARTS):
        ls=[]
        for b in page.get_text('dict')['blocks']:
            for l in b.get('lines',[]):
                t=''.join(s['text'] for s in l['spans']).strip()
                x,y,*_=l['bbox']; ls.append((x,y,t))
        parents=sorted((y,t) for x,y,t in ls if x<67 and re.fullmatch('[1-6]',t))
        for x,y,t in ls:
            if x<55 and re.fullmatch(r'\d\d:\d\d-\d\d:\d\d',t):
                q=min(parents,key=lambda p:abs(p[0]-y))[1]
                times.setdefault(q,[]).append((y,t))
        for i,(q,start) in enumerate(starts):
            end=starts[i+1][1] if i+1<len(starts) else page.rect.height
            lines=[(y,t) for x,y,t in ls if 80<x<90 and start-.025<=y<end-.025]
            if not lines or abs(min(y for y,t in lines)-start)>.03:
                raise ValueError(f'PDF layout changed for {q}')
            raw=' '.join(t for _,t in sorted(lines))
            addresses[q]=[s.strip() for s in raw.split(';') if s.strip()]
    if set(times)!=set('123456'): raise ValueError('Missing queue times')
    return {q:{'time':' '.join(t for _,t in sorted(times[q[0]])), 'addresses':a} for q,a in addresses.items()}

if __name__=='__main__':
    print(json.dumps(extract(sys.argv[1]),ensure_ascii=False,indent=2))
