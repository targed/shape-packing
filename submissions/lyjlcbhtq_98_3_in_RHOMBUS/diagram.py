"""Plot the integer proof directly as standalone SVG."""
import math
from pathlib import Path
from generate import ideal_faces, certify

def graphic():
    items = ['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="464" viewBox="0 0 1200 464" role="img" aria-labelledby="t d">',
             '<title id="t">Two exact tilings by congruent equilateral triangles</title>',
             '<desc id="d">The 60 degree rhombus uses a 7 by 7 lattice of paired triangles. The trapezoid uses five rows with 19, 17, 15, 13 and 11 triangles.</desc>',
             '<rect width="1200" height="464" rx="14" fill="#f7f6f1"/>',
             '<path d="M600 34V430" stroke="#c6c8be"/>']
    def label(x,y,sz,txt,col='#142f32',weight=400,face='Arial, sans-serif'):
        items.append(f'<text x="{x}" y="{y}" font-family="{face}" font-size="{sz}" font-weight="{weight}" fill="{col}">{txt}</text>')
    for t,(family,m,name,count,foot) in enumerate([
        ('RHOMBUS',7,'Rhombus',98,'7 × 7 cells, each split into two triangles'),
        ('TRAPEZOID',5,'Trapezoid',75,'Five strips with 19, 17, 15, 13 and 11 triangles')]):
        left=t*600
        label(left+34,47,16,'01   /   TRIANGULAR LATTICE' if not t else '02   /   DECREASING ROWS','#486663',700)
        label(left+34,92,34,f'{name}  ·  {count} triangles','#123336',700)
        faces=list(ideal_faces(family,m))
        certify(family,m,faces)
        a,b=(1.5,math.sqrt(3)/2) if not t else (math.sqrt(3)/2,.75)
        scale=(462/(m*3)) if not t else (488/(2*m*math.sqrt(3)))
        cx,cy=left+300,246
        pal=('#156968','#3b9085','#8bc1aa','#cd6338','#ebaa64')
        items.append('<g stroke="#f7f6f1" stroke-width="1.8" stroke-linejoin="round">')
        for k,pts in enumerate(faces):
            xy=' '.join(f'{cx+x*a*scale:.3f},{cy-y*b*scale:.3f}' for x,y in pts)
            if not t:
                color=pal[3+(k%2)] if k//2==24 else pal[(k//2//7+k%2)%3]
            else:
                i=(min(y for x,y in pts)+m)//2
                direction=int(pts[0][1]==pts[1][1])
                color=pal[3+direction] if i==4 else pal[(i+direction)%3]
            items.append(f'<polygon fill="{color}" points="{xy}"/>')
        items.append('</g>')
        label(left+34,428,21,foot,'#27484b')
    items.append('</svg>')
    return '\n'.join(items)+'\n'

if __name__=='__main__':
    Path(__file__).with_name('tilings.svg').write_bytes(graphic().encode('utf-8'))
