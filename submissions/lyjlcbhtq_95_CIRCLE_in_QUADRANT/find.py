"""Low-memory multi-start compression for CIRCLE in QUADRANT or SEMICIRCLE."""
import argparse, ctypes, time, math, json
from pathlib import Path
import numpy as np
from scipy.optimize import minimize
from scipy.spatial.distance import pdist
HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'reference'
SEED = 156038
TAG = {True:'QUADRANT',False:'SEMICIRCLE'}
LOADS = [(0.60,340),(.06,450),(.0018,420),(.00001,450),(.00000004,640)]
arr = np.ctypeslib.ndpointer(dtype=np.float64,ndim=1,flags='C_CONTIGUOUS')

def get_grad(filename):
    f=ctypes.CDLL(str(Path(filename).resolve())).work
    f.restype=ctypes.c_double
    f.argtypes=(ctypes.c_int,ctypes.c_double,arr,arr)
    return f

def objective(x,force,kernel):
    g=np.empty_like(x)
    y=kernel(len(x)//2,force,x,g)
    return y,g

def check(kernel):
    rg=np.random.default_rng(31)
    for n in (7,18):
        v=rg.uniform(-4,4,size=n*2+1);v[-1]=4
        e,grad=objective(v,.07,kernel)
        d=np.linalg.norm(v[:-1].reshape(-1,2),axis=1)
        ref=.07*v[-1]+.5*(np.maximum(0,1+d-v[-1])**2).sum()+.5*(np.maximum(0,2-pdist(v[:-1].reshape(-1,2)))**2).sum()
        assert abs(e-ref)<1.e-10
        for i in range(v.size):
            u=np.zeros_like(v);u[i]=1.e-5
            g=(objective(v+u,.07,kernel)[0]-objective(v-u,.07,kernel)[0])/2.e-5
            assert abs(g-grad[i])<1.e-6

def start(n,quarter,i):
    rg=np.random.default_rng([SEED,n,int(quarter),i])
    angle=math.pi*(.5 if quarter else 1.)
    R=(n*(8 if quarter else 4)*math.sqrt(3)/math.pi)**.5+1.15
    if i%7==6:
        t=rg.uniform(0,angle,n)
        u=rg.uniform(0,1,n)**.5*(R-1.)
        return np.column_stack([u*np.cos(t)+int(quarter),u*np.sin(t)+1])
    if i%4==2:
        z=[]; r=R-1
        while r>1.5:
            trim=math.asin(1./r)
            count=max(2,int((angle-2*trim)/(2*trim)+1.1+rg.uniform(-.3,.7)))
            a=np.linspace(trim,angle-trim,count)
            z.extend(zip(r*np.cos(a),r*np.sin(a)))
            r-=rg.uniform(1.65,1.94)
        z.append((1.,1.) if quarter else (0.,1.))
        while len(z)<n:
            a=rg.uniform(.1,angle-.1);r=rg.uniform(1.,R-1.)
            z.append((r*math.cos(a),r*math.sin(a)))
        z=np.array(z)
        if len(z)>n:z=np.delete(z,rg.choice(len(z),len(z)-n,replace=False),axis=0)
        return z+rg.normal(0,.08,size=(n,2))
    grid=np.mgrid[-26:27,-26:27].reshape(2,-1).T @ np.array([[2.,0.],[1.,math.sqrt(3)]])
    theta=(i%5)*math.pi/24 if i<5 else rg.uniform(0,math.pi/3)
    a,b=math.cos(theta),math.sin(theta)
    p=grid @ np.array([[a,b],[-b,a]])
    if i:p+=rg.uniform(-1.,1.,size=2)
    p+=np.array([1. if quarter else 0.,1.])
    bound=1.-1.e-8 if i==0 else rg.uniform(.05,1.12)
    p=p[p[:,1]>=bound]
    if quarter:p=p[p[:,0]>=bound]
    order=np.argsort(np.linalg.norm(p,axis=1)+(0. if i==0 else rg.uniform(-.25,.25,len(p))))
    return p[order[:n]]+rg.normal(0,.04 if i<5 else .20,size=(n,2))

def feasible(points,quarter):
    # Compensate residual penetrations by uniform expansion about the centre of the arc.
    scale=max(1.,2./np.min(pdist(points)),1./points[:,1].min(),1./points[:,0].min() if quarter else 0.)
    y=points*(scale+2.e-11)
    s=float(np.max(np.linalg.norm(y,axis=1))+1.+3.e-10)
    return y,s

def solve(seed,quarter,fn,loads=LOADS):
    n=len(seed)
    pos=np.r_[seed.ravel(),np.max(np.linalg.norm(seed,axis=1))+1.]
    bounds=[(1. if quarter else None,None),(1.,None)]*n+[(2.,None)]
    for force,cap in loads:
        result=minimize(objective,pos,args=(force,fn),method='L-BFGS-B',jac=True,bounds=bounds,
                        options=dict(maxiter=cap,ftol=1.e-15,gtol=min(1.e-6,force*.0002),maxcor=18))
        pos=result.x
    return feasible(pos[:-1].reshape(-1,2),quarter)

def pack(y,s,quarter):
    return dict(N=len(y),inner_token='CIRCLE',container_token=TAG[quarter],S=s,final_metric=s,
                values=np.column_stack([y,np.zeros(len(y))]).ravel().tolist())

def write(file,data):
    tmp=file.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,allow_nan=False,separators=(',',':'))+'\n',encoding='utf8')
    tmp.replace(file)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('library')
    ap.add_argument('--count',type=int,default=30)
    ap.add_argument('--only')
    ap.add_argument('--all',action='store_true', help="Include unfilled problems and established smaller reference cases")
    ap.add_argument('--series',action='store_true',help='Only N=51..100 in each family. No catalog files needed')
    a=ap.parse_args()
    fn=get_grad(a.library)
    check(fn)
    out=HERE/'trials'
    out.mkdir(exist_ok=True)
    if a.series:
        todo=[(q,dict(id=f'{n}_CIRCLE_in_{TAG[q]}',n=n,best_s=None))
              for q in (True,False) for n in range(51,101)]
        if a.only:todo=[v for v in todo if v[1]['id']==a.only]
    else:
        meta={q:json.loads((BASE/(TAG[q].lower()+'.json')).read_bytes())['items'] for q in (True,False)}
        todo=[(q,x) for q,vals in meta.items() for x in vals
              if (a.all and x['n']>=3 or x['n']>50 and x['best_s']) and (not a.only or x['id']==a.only)]
    todo.sort(key=lambda z:(-z[1]['n'], z[1]['id']))
    best={}; done={}
    for q,x in todo:
        f=out/(x['id']+'.json')
        if f.exists():
            y=json.loads(f.read_bytes());best[x['id']]=y['solution']['S']
        else: best[x['id']]=math.inf
    journal=out/'search.jsonl'
    if journal.exists():
        for row in journal.read_text().splitlines():
            rec=json.loads(row);done[(rec['id'],rec['index'])]=True
    started=time.perf_counter()
    with journal.open('a',encoding='utf8') as f:
        for index in range(a.count):
            for q,x in todo:
                pid,n=x['id'],x['n']
                if (pid,index) in done:continue
                t0=time.perf_counter()
                y,s=solve(start(n,q,index),q,fn)
                r=dict(id=pid,index=index,metric=s,previous=x['best_s'],seconds=round(time.perf_counter()-t0,3))
                if s<best[pid]:
                    best[pid]=s
                    write(out/(pid+'.json'),dict(**r,solution=pack(y,s,q)))
                f.write(json.dumps(r)+'\n'); f.flush()
            if index%5==0:
                count=sum(bool(x['best_s']) and best[x['id']] < x['best_s']-1.e-5 for _,x in todo)
                print(index,'finished',len(todo),'beat recorded values',count,'elapsed',round(time.perf_counter()-started,1),flush=True)

if __name__=='__main__':main()
