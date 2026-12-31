"""Offline: the same choice, but all nine pulses of the three passes are free. Local search from several starts, then the test against measuring errors."""
import os,sys,json,multiprocessing as mp
T=os.path.dirname(os.path.abspath(__file__)); exec(open(T+'/choose_set.py').read().split("def one(tr)")[0])
OLD={**{f'S{m}':{i:al[i,0,m] for i in (1,2,3)} for m in D0},**{f'O{m}':{3:al[3,1,m]} for m in D1}}; ALL={**OLD,**new}
def poolof(tr): return {**{('ink',i):true[i] for i in range(4)},**{(i,t):c for t in tr for i,c in ALL[t].items()}}
def one(tr): P=prune(poolof(tr)); return score(errs(list(P.values()))),tuple(tr),P
def frames(t): return 2*int(t[1:]) if t in OLD else sum(int(x.lstrip('WKL')) for x in {nm[k][0]:nm[k][1] for k in nm}[t].replace('(','').replace(')x4','').replace(')x2','').split())*(4 if ')x4' in {nm[k][0]:nm[k][1] for k in nm}[t] else 2 if ')x2' in {nm[k][0]:nm[k][1] for k in nm}[t] else 1)
if __name__=='__main__':
    starts=[('A15','A60 10','C long','C rest','C4','E0','E60 8','S4','S2')]; best=[]
    with mp.get_context('fork').Pool(4) as po:
        for s0 in starts:
            cur=po.map(one,[s0])[0]
            for _ in range(8):
                c=po.map(one,[cur[1][:i]+(a,)+cur[1][i+1:] for i in range(9) for a in ALL if a not in cur[1]],chunksize=8); m=min(c,key=lambda z:z[0])
                if m[0]>=cur[0]-1e-4: break
                cur=m
            best.append(cur); print(round(cur[0],3),sorted(cur[1]),flush=True)
    six=('S2','S4','O4','S6','S11','S20'); cand={'search '+str(i+1):b for i,b in enumerate(best)}; cand['old six + A60 10, C rest, C4']=one(six+('A60 10','C rest','C4')); cand['start 1']=one(starts[0])
    r=np.random.default_rng(2); M={k:[] for k in cand}
    for _ in range(16):
        jit={}; inkof=lambda k:k[0]=='ink'; newk=lambda k:len(k)==2 and k[1] in new
        def J(k,c):
            if inkof(k): return c
            kk=(k[1],k[0]) if len(k)==2 else (('S' if k[1]==0 else 'O')+str(k[2]),k[0]); return c+jit.setdefault(kk,r.normal(0,(7.6 if kk[0] in new else 5)/np.sqrt(3),3))
        b=score(errs([J(q,al[q]) for q in base],steps=60))
        for n_,(_,_,P) in cand.items(): M[n_].append(score(errs([J(k,c) for k,c in P.items()],steps=60))/b)
    print('set, plain score, with measuring errors: mean, worst')
    for n_,(s,tr,P) in cand.items(): print(' ',n_,round(s,3),round(float(np.mean(M[n_])),3),round(max(M[n_]),3)); e=errs(list(P.values())); print('     ',{k:(round(ref[k],1),round(e[k],1)) for k in W}); print('     ',[('KWYR'[k[1]] if k[0]=='ink' else 'KWYR'[k[0]]+' '+k[1])+' '+str(np.round(c).astype(int).tolist()) for k,c in P.items()])
