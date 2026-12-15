"""Generate equilateral triangle tilings in both canonical 60-degree containers.

Only Python's standard library is needed. Run from this directory. The integers
used by ideal_faces are coordinates in an anisotropic drawing grid. The proof
check is independent of trigonometry, binary floating point and solver tolerances.
"""
from collections import Counter
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT3 = math.sqrt(3.)
# Separate touching copies by ~1e-10 to allow interval-safe serialization.
DILATION = 1.0 + 2.0**-34

def ideal_faces(family, m):
    if family == "RHOMBUS":
        # One drawing unit = (3/2, sqrt(3)/2), respectively along x and y.
        # u=(1,1), v=(1,-1) on that integer grid.
        for i in range(m):
            for j in range(m):
                a,b = i+j-m, i-j
                yield ((a,b),(a+1,b-1),(a+1,b+1))
                yield ((a+2,b),(a+1,b+1),(a+1,b-1))
    elif family == "TRAPEZOID":
        # One unit = (sqrt(3)/2, 3/4). Each row loses one edge.
        for j in range(m):
            w,y = 2*m-j, 2*j-m
            for i in range(w):
                x = 2*i-w
                yield ((x,y),(x+2,y),(x+1,y+2))
            for i in range(w-1):
                x = 2*i-w+1
                yield ((x,y+2),(x+1,y),(x+2,y+2))
    else:
        raise ValueError(family)

def contour(family,m):
    v = ([(-m,0),(0,-m),(m,0),(0,m)] if family=="RHOMBUS" else
         [(-2*m,-m),(2*m,-m),(m,m),(-m,m)])
    for (x,y),(a,b) in zip(v,v[1:]+v[:1]):
        n=math.gcd(abs(a-x),abs(b-y))
        if y==b and family=="TRAPEZOID": n//=2
        dx,dy=(a-x)//n,(b-y)//n
        for k in range(n):
            yield ((x+k*dx,y+k*dy),(x+(k+1)*dx,y+(k+1)*dy))

def certify(family,m,faces):
    # Signed edges form an oriented chain. The leftover boundary has winding
    # number one on the container and zero outside it. A positively oriented
    # face contributes +1 in its interior. This rules out overlaps and holes.
    rh = family=="RHOMBUS"
    need=(2 if rh else 3)*m*m
    if len(faces)!=need: raise ValueError("wrong count")
    edges=Counter()
    for face in faces:
        (x,y),(a,b),(c,d)=face
        if (a-x)*(d-y)-(c-x)*(b-y)<=0: raise ValueError("orientation")
        for p,q in zip(face,face[1:]+face[:1]):
            dx,dy=q[0]-p[0],q[1]-p[1]
            edge_ok = (3*dx*dx+dy*dy==4) if rh else (4*dx*dx+3*dy*dy==16)
            if not edge_ok:
                raise ValueError("edge is not a side of an equilateral tile")
            edges[p,q]+=1
    if max(edges.values())!=1: raise ValueError("duplicated directed edge")
    boundary=Counter({(p,q):1 for p,q in edges if not edges[q,p]})
    if boundary != Counter(contour(family,m)):raise ValueError("incorrect boundary")
    return len(boundary)

def solve(family,m):
    faces=list(ideal_faces(family,m))
    certify(family,m,faces)
    rh=family=="RHOMBUS"
    values=[]
    for tri in faces:
        xx,yy=map(sum,zip(*tri))
        cx,cy=(xx/2,yy*ROOT3/6) if rh else (xx*ROOT3/6,yy/4)
        if rh: angle=math.pi/3 if tri[0][0]<tri[1][0] else 0.
        else: angle=math.pi/2 if tri[0][1]==tri[1][1] else -math.pi/2
        values.extend((cx*DILATION,cy*DILATION,angle))
    return dict(N=len(faces),inner_token='3',container_token=family,
                S=(m*DILATION)*ROOT3,final_metric=m*DILATION,values=values)

def cases():
    for fam,count in [('RHOMBUS',7),('TRAPEZOID',5)]:
        for m in range(1,count+1):
            doc=solve(fam,m)
            yield f"{doc['N']}_3_in_{fam}",m,doc

if __name__=='__main__':
    out=HERE/'solutions'
    out.mkdir(exist_ok=True)
    for pid,m,doc in cases():
        path=out/(pid+'.json')
        path.write_bytes((json.dumps(doc,allow_nan=False,separators=(',',':'))+'\n').encode('ascii'))
        print(pid,doc['final_metric'])
