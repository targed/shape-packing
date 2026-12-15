"""Draw the two largest absolute changes in the frozen comparison."""
from pathlib import Path
import json
import math

HERE = Path(__file__).resolve().parent


def render():
    old = json.loads((HERE / 'baseline.json').read_bytes())['best_s']
    best = {}
    for case, prev in old.items():
        if prev is None:
            continue
        sol = json.loads((HERE / 'solutions' / (case+'.json')).read_bytes())
        family = sol['container_token']
        delta = prev-sol['S']
        if family not in best or best[family][0] < delta:
            best[family] = delta, case, sol
    elements = ['<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="694" viewBox="0 0 1280 694" role="img" aria-labelledby="title desc">',
                '<title id="title">Two improvements for packing unit disks</title>',
                '<desc id="desc">The dashed orange arcs show the former radii. The dark boundaries contain every circle.</desc>',
                '<rect width="1280" height="694" rx="26" fill="#f6f7f2"/>',
                '<g font-family="DejaVu Sans,Arial,sans-serif">']
    def label(x,y,s,size,color='#17353e',weight=400,anchor='start'):
        elements.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{s}</text>')
    label(50,53,'Unit disks in circular sectors',32,weight=700)
    label(1228,50,'Largest radius reduction in each series',18,anchor='end')
    elements.append('<path d="M50 78 H1230 M578 108 V608 M50 619 H1230" fill="none" stroke="#c2d1cd" stroke-width="1.4"/>')
    for q, family in enumerate(['QUADRANT','SEMICIRCLE']):
        delta, case, sol = best[family]
        N, S, a = sol['N'], sol['S'], sol['values']
        cx, cy, k = ((92,594,18.2),(921,548,18.0))[q]
        x0=(50,620)[q]
        label(x0,126,f'{N} circles in a {family.lower()}',23,weight=700)
        label(x0,159,f'Radius   {old[case]:.6f}   →   {S:.6f}',19)
        label(x0+(470,608)[q],159,f'−{100*delta/old[case]:.2f}%',20,'#067567',700,'end')
        def sector(size):
            r=size*k
            start=f'M{cx+r:.6f} {cy}'
            end=f'{cx-r:.6f} {cy}' if q else f'{cx} {cy-r:.6f}'
            return f'{start} A{r:.6f} {r:.6f} 0 0 0 {end}'
        elements.append(f'<path d="{sector(S)} L{cx} {cy} Z" fill="#e1ebe8" stroke="#193d42" stroke-width="2.5"/>')
        elements.append(f'<path d="{sector(old[case])}" fill="none" stroke="#cc582a" stroke-width="2.4" stroke-dasharray="7 5"/>')
        for i in range(N):
            x,y,_ = a[3*i:3*i+3]
            u,v=cx+k*x,cy-k*y
            fill = '#128679' if S-1-math.hypot(x,y)<1e-5 else '#315966'
            elements.append(f'<circle cx="{u:.5f}" cy="{v:.5f}" r="{k}" stroke="#f6f7f2" stroke-width="1.25" fill="{fill}"/>')
            elements.append(f'<circle cx="{u:.5f}" cy="{v:.5f}" r="1.45" fill="#d1ede4"/>')
        if q:
            label(921,590,'All centers lie at least one radius inside the container.',17,'#52696b',anchor='middle')
    elements.extend(['<path d="M52 655 H99" fill="none" stroke="#cc582a" stroke-width="2.7" stroke-dasharray="7 5"/>',
                     '<path d="M383 655 H429" fill="none" stroke="#193d42" stroke-width="2.5"/>',
                     '<circle cx="716" cy="655" r="9" fill="#128679"/>'])
    label(113,661,'Earlier best_s (15 Dec 2026)',16)
    label(441,661,'Submitted radius',16)
    label(736,661,'Gap to the curved wall below 0.00001',16)
    elements.extend(['</g>', '</svg>'])
    return '\n'.join(elements)+'\n'


if __name__=='__main__':
    (HERE/'sectors.svg').write_bytes(render().encode('utf8'))
