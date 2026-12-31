"""Offline: chooses 16 shades for three short passes from everything measured, and checks how the choice stands when the measured colours are wrong.
Passes 1 and 2 stay S2,S4,O4 and S6,S11,S20 (chosen earlier). Pass 3 gets three of the new treatments. 4 inks + 12 (ink, treatment) shades."""
import io,contextlib,os,sys,itertools as it
T=os.path.dirname(os.path.abspath(__file__)); ARG=sys.argv[1:]
with contextlib.redirect_stdout(io.StringIO()): src0=open(T+'/read_colour_card_clean.py').read(); exec(src0.split("if __name__=='__main__'")[0])
base=[tuple(q['shade']) for q in json.load(open(T+'/photo16_A.json'))]; al=dict(shades(D0,D1)); true=[INK['ink',i] for i in range(4)]
old=[(i,0,m) for i in (1,2,3) for m in (2,4,6,11,20)]+[(3,1,4)]; new={}
for k in ks: new.setdefault(nm[k[1]][0],{})[k[0]]=C[k]+(true[k[0]]-ink4[k[0]])
W={p:sample([p],70) for p in PICS}
W['reds']=np.array([[l,a,b] for l in (22,28,34) for a in (32,40) for b in (16,24,32)],float); W['oranges']=np.array([[l,a,b] for l in (32,40,48) for a in (22,32) for b in (28,38,48)],float)
W['skin']=np.array([[l,a,b] for l in (28,38,48,57) for a in (8,14) for b in (10,17)],float); W['greens']=np.array([[l,a,b] for l in (22,32,42) for a in (-4,2) for b in (12,24)],float)
allw=np.concatenate(list(W.values())); cutp=np.cumsum([len(w) for w in W.values()])[:-1]; wt=dict(horse=1,tulips=1,canal=1,reds=.001,oranges=.001,skin=1,greens=.001) if os.environ.get('ONLY')=='photos' else dict(horse=1,tulips=1,canal=1,reds=.6,oranges=.6,skin=1,greens=.6)
def errs(pal,g=.02,steps=90): return {k:float(e.mean()) for k,e in zip(W,np.split(mix(np.array(pal),allw,grain=g,steps=steps)[0],cutp))}
ref=errs([al[b] for b in base]); APART=6.; score=lambda e:sum(wt[k]*e[k]/ref[k] for k in W)/sum(wt.values())
def pool(tr): return {**{('ink',i):true[i] for i in range(4)},**{o:al[o] for o in old},**{('new',i,t):c for t in tr for i,c in new[t].items()}}
def prune(P):                                                   # drop the least used shades until 16 are left
    P=dict(P)
    while True:                                                 # no two shades closer than the measuring error can tell apart; inks stay
        nz=list(P); c=np.array([P[k] for k in nz]); d=np.linalg.norm(c[:,None]-c[None],axis=2)+99*np.tri(len(nz)); i,j=np.unravel_index(d.argmin(),d.shape)
        if d[i,j]>=APART or len(P)<=16: break
        P.pop(nz[j])
    while len(P)>16:
        nmz=list(P); e,x=mix(np.array(list(P.values())),allw,grain=.02,steps=90); w=np.concatenate([np.full(len(v),wt[k]/ref[k]/len(v)) for k,v in W.items()]); u=(x*w[:,None]).sum(0); u[:4]=9; drop=np.argsort(u)[:max(1,(len(P)-16)//2)]
        for d in drop: P.pop(nmz[d])
    return P
def one(tr): P=prune(pool(tr)); return score(errs(list(P.values()))),tr,P
if __name__=='__main__':
    import multiprocessing as mp
    with mp.get_context('fork').Pool(6) as po: res=po.map(one,list(it.combinations(sorted(new),3)),chunksize=20)
    res.sort(key=lambda z:z[0]); print('score 1 = the 16 of now; lower is better. best of',len(res)); [print(round(s,3),tr) for s,tr,_ in res[:10]]
    r=np.random.default_rng(1); top=res[:10]; M={x[1]:[] for x in top}; first=[]
    for _ in range(12):                                         # measured colours moved at random by the measuring error (about 7.6 dE for new, 5 for old)
        jit={}; J=lambda k,c:c if k[0]=='ink' else c+jit.setdefault(k,r.normal(0,(7.6 if k[0]=='new' else 5)/np.sqrt(3),3)); b=score(errs([J(q,al[q]) for q in base],steps=60)); s=[score(errs([J(k,c) for k,c in P.items()],steps=60))/b for _,_,P in top]
        for x,v in zip(top,s): M[x[1]].append(v)
    print('with measuring errors: mean, worst, share better than now'); [print(' ',t,round(float(np.mean(v)),3),round(max(v),3),f'{np.mean(np.array(v)<1):.0%}') for t,v in sorted(M.items(),key=lambda z:np.mean(z[1]))]
    s,tr,P=res[0]; print('best set:',tr); print([str(k) for k in P]); e=errs(list(P.values())); print({k:(round(ref[k],2),round(e[k],2)) for k in W})
    json.dump([[list(map(str,k)),np.round(c,1).tolist()] for k,c in P.items()],open(T+'/choose_set_best.json','w'))
    cnt={}
    for s,tr,_ in res[:30]:
        for t in tr: cnt[t]=cnt.get(t,0)+1
    print('how often in the best 30:',dict(sorted(cnt.items(),key=lambda z:-z[1])))
