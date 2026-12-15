"""Run two independent official verification paths on all published coordinates.
Usage from this folder: python check.py <path to upstream checkout>
"""
import hashlib, json, subprocess, sys
from pathlib import Path
from generate import cases, certify, ideal_faces

def demand(ok,msg):
    if not ok: raise ValueError(msg)

def test_certificate(family,m):
    faces=list(ideal_faces(family,m))
    boundary=certify(family,m,faces)
    for bad in [faces[:-1],faces[:-1]+[faces[0]],faces[:-1]+[faces[-1][::-1]],
                faces[:-1]+[tuple((x+100,y) for x,y in faces[-1])]]:
        try: certify(family,m,bad)
        except ValueError: continue
        raise AssertionError("damaged tiling accepted")
    return boundary

def run(repo):
    sys.path.insert(0,str(repo/'src'))
    from shape_packing.catalog import inverse_friedman_metric
    from shape_packing.solution_tools import load_solution, verify_solution_obj
    reports=[]
    for pid,m,data in cases():
        path=Path(__file__).resolve().parent/'solutions'/(pid+'.json')
        d=json.loads(path.read_bytes())
        demand(d==data,pid+" differs from generator")
        edges=test_certificate(d["container_token"],m)
        tool=repo/'scripts/verify_exact.py'
        ret=subprocess.run([sys.executable,"-B",str(tool),str(path)],text=True,capture_output=True,timeout=150)
        line=ret.stdout.strip()
        demand(ret.returncode==0 and line.startswith("[EXACT-RATIONAL] mp60=True rational=True"),str((pid,line,ret.stderr)))
        sol=load_solution(str(path))
        sol.S=inverse_friedman_metric(sol.final_metric,sol.inner_token,sol.container_token)
        sat=verify_solution_obj(sol,problem_str=pid,check_record=False)
        demand(sat.valid and abs(sat.metric-m)<1e-8, pid+' '+sat.message)
        sol.values[3:6]=sol.values[:3]
        demand(not verify_solution_obj(sol,problem_str=pid,check_record=False).valid,pid+" accepted overlap")
        reports.append(dict(id=pid,m=m,ideal_metric=m,submitted_metric=d['final_metric'],
                     boundary_segments=edges,solver_S=d["S"],exact=line,coordinator_sat=sat.valid,
                     overlap_rejected=True,negative_tiling_tests=4,
                     sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        print(pid,line,'sat=True',flush=True)
    return reports

if __name__=='__main__':
    rep=run(Path(sys.argv[1]).resolve())
    print("Verified",len(rep),"layouts")
    if '--write' in sys.argv[2:]:
        (Path(__file__).resolve().parent/'verified.json').write_bytes((json.dumps(rep,indent=2)+'\n').encode())
