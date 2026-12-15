"""Neighbourhood moves for circle packings. Single core, no service calls.
Only best solutions are retained. --resume uses a completed cycle boundary.
"""
from pathlib import Path
import time, hashlib, json, sys, argparse, math
import numpy as np
from scipy.spatial import cKDTree
from find import get_grad, check, pack, solve, feasible, TAG, HERE, write
LO = 51
HI = 100
SEED = 406613
SCHEDULE=[(.095,460),(.012,420),(.0012,380),(.000008,510),(.00000004,730)]

def pid(n,q):
    return f"{n}_CIRCLE_in_{TAG[q]}"

def xyz(doc):
    return np.array(doc['values']).reshape(-1,3)[:,:2]

def insert(y,q,rng,n,k=1):
    # Sample the largest holes including gaps at the boundary. A larger arc
    # creates new ways to insert a disk outside a locked outer ring.
    r=np.linalg.norm(y,axis=1).max()+rng.uniform(.05,.82)
    lo=math.asin(1./r)
    extent=math.pi/2 if q else math.pi
    ang=rng.uniform(lo,extent-lo,1100)
    radius=r*np.sqrt(rng.uniform(.0,1.,len(ang)))
    radius[:320]=r
    pts=np.c_[radius*np.cos(ang),radius*np.sin(ang)]
    pts[320:470,1]=1.0
    if q:pts[470:620,0]=1.0
    pts=pts[(pts[:,1]>=1)&(pts[:,0]>=(1. if q else -r))]
    for rep in range(k):
        d=cKDTree(y).query(pts,k=1)[0]
        merit=d+rng.uniform(-.06,.06,len(pts))
        y=np.vstack([y,pts[np.argmax(merit)]])
    return y

def vary(pool,n,q,cycle,kind):
    r=np.random.default_rng([SEED,n,int(q),cycle,kind])
    other=n
    if kind<=2 and n<HI:
        other=n+1
    elif kind<=5 and n>LO:
        other=n-1
    z=xyz(pool[pid(other,q)]['solution'])
    length=np.linalg.norm(z,axis=1)
    angle=np.arctan2(z[:,1],z[:,0])
    t=math.pi/2 if q else math.pi
    if other>n:
        if kind==0:
            # boundary disk with few near contacts
            nb=(cKDTree(z).query(z,k=5)[0][:,3])
            k=np.argmax(np.maximum(0.,length-length.max()+.25)+nb*.1+r.uniform(0,.3,len(z)))
        elif kind==1:k=r.choice(np.flatnonzero(length>length.max()-1.8))
        else:k=r.integers(len(z))
        z=np.delete(z,k,axis=0)
    elif other<n:
        z=insert(z,q,r,n)
    elif kind==6 or kind==7:
        m=1 if kind==6 else 3
        z=insert(np.delete(z,r.choice(n,m,replace=False),axis=0),q,r,n,m)
    elif kind==8:
        # rotate a sector of the perimeter, leaving the interior undisturbed
        mask=length>length.max()-r.uniform(.7,3.0)
        angle[mask]+=r.choice([-1.,1.])*r.uniform(.38,1.6)/length[mask]
        z=np.c_[length*np.cos(angle),length*np.sin(angle)]
    else:
        c=z[r.integers(n)]; mask=np.linalg.norm(z-c,axis=1)<r.uniform(3.,6.2)
        z[mask]+=r.normal(0,r.uniform(.38,1.4),(int(mask.sum()),2))
    z+=r.normal(0,r.choice([.02,.08,.18]),z.shape)
    z[:,1]=np.maximum(z[:,1],1.)
    if q:z[:,0]=np.maximum(z[:,0],1.)
    return z

def initial():
    out={}
    for q in (True,False):
        for n in range(LO,HI+1):
            file=HERE/'trials'/(pid(n,q)+'.json')
            d=json.loads(file.read_bytes())
            out[d['id']]=dict(solution=d['solution'],cycle=-1,origin=dict(start_index=d['index']))
    return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('library')
    ap.add_argument('--cycles',type=int,default=8)
    ap.add_argument('--resume',action='store_true')
    args=ap.parse_args()
    k=get_grad(args.library);check(k)
    out=HERE/'evolved'
    out.mkdir(exist_ok=True)
    state=out/'state.json'
    if state.exists():
        if not args.resume:raise SystemExit('existing state')
        doc=json.loads(state.read_bytes());step=doc['completed'];pool=doc['pool']
    else:
        pool=initial();step=0
    t0=time.perf_counter()
    for cycle in range(step,args.cycles):
        changed=0; gain=0.;improvements=0
        for q in (True,False):
            for n in (range(LO,HI+1) if cycle%2 else range(HI,LO-1,-1)):
                name=pid(n,q)
                old=pool[name]['solution']['S']
                for kind in range(12):
                    z=vary(pool,n,q,cycle,kind)
                    y,s=solve(z,q,k,SCHEDULE)
                    if s+1.e-10<pool[name]['solution']['S']:
                        pool[name]=dict(solution=pack(y,s,q),cycle=cycle,
                                        origin=dict(kind=kind,initial_xy=z.ravel().tolist()))
                        improvements+=1
                better=old-pool[name]['solution']['S']
                changed+=int(better>1.e-5);gain+=better
            print(TAG[q],cycle,'changed so far in cycle',changed,'cumulative gains',round(gain,7),'elapsed',round(time.perf_counter()-t0),flush=True)
        write(state,dict(completed=cycle+1,pool=pool))
        with (out/'steps.jsonl').open('a') as f:
            f.write(json.dumps(dict(cycle=cycle,changes=changed,updates=improvements,gain=gain,
                 sha256=hashlib.sha256(state.read_bytes()).hexdigest()))+'\n')
if __name__=='__main__':main()
