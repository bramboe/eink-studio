"""Calibrates the photo of the measuring card better, and chooses the pulses again from what was measured. Offline.
Usage: choose.py IMAGE and the four points of measurescan.py (read_measure_card.py), then the path of design.py"""
import os,sys,io,itertools as it,contextlib,json
T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src',T+'/../pkg']
import numpy as np
src=open(T+'/measurescan.py').read()
with contextlib.redirect_stdout(io.StringIO()): exec(src)
from epdlut import bwry,lint
photo=encode.lab_from_n(px@encode.RGB_TO_XYZ.T/encode.D65)
rel=lambda L:encode.lab_from_n(encode.n_from_lab(L)/encode.n_from_lab(lab[[0]]))       # relative to the panel's white, as the photo is
R=rel(lab); back=lambda L:encode.lab_from_n(encode.n_from_lab(L)*encode.n_from_lab(lab[[0]]))
def model(k,sh,ls,sn,X):                                     # photo + affine correction + smooth correction
    A,B=photo[k],R[sh]-photo[k]; sc=np.array([25,30,35.])
    Kf=lambda a,b:np.exp(-(((a[:,None]-b[None])/sc)**2).sum(-1)/2/ls**2)
    F=lambda a:np.c_[np.ones(len(a)),a/50]
    pr=np.diag([1,1,1,1.]) if True else 0
    G=lambda a,b:144*Kf(a,b)+100*(F(a)@pr@F(b).T)
    return X+G(X,A)@np.linalg.solve(G(A,A)+sn**2*np.eye(len(k)),B)
def loo(ls,sn):
    e=[]
    for q in sorted(set(s)):
        e.append(np.linalg.norm(back(model(K[s!=q],s[s!=q],ls,sn,photo[K[s==q]])).mean(0)-lab[q]))
    return np.array(e)
best=min(((np.sqrt((loo(l,n)**2).mean()),l,n) for l in (.5,.8,1.2,2,4) for n in (2,3,5))); e=loo(*best[1:])
print('calibration: length',best[1],'noise',best[2],'| left-out error rms',round(best[0],1),'median',round(float(np.median(e)),1),'worst',round(e.max(),1),'shade',sorted(set(s))[int(e.argmax())])
old=np.array([x for x,_ in err]); print('before: rms',round(float(np.sqrt((old**2).mean())),1),'median',np.median(old))
est2=back(model(K,s,*best[1:],photo))
rep=[np.linalg.norm(est2[g[0]]-est2[g[1]]) for g in group.values() if len(g)>1]; print('repeats: median',round(float(np.median(rep)),1),'worst',round(float(max(rep)),1))
# smooth over pulse length, with the ink itself at 0
M={}; ink0={1:0,2:32,3:16}
for ink,d in ((1,0),(2,0),(3,0),(3,1)):
    ns=sorted(n for a,b,n in group if (a,b)==(ink,d)); X=[0.]; Yv=[lab[ink0[ink]]]; sn=[.5]
    for n in ns:
        for i in group[ink,d,n]: X.append(np.log1p(n)); Yv.append(est2[i]); sn.append(3.)
    X=np.array(X);Yv=np.array(Yv); C=lambda a,b:15**2*np.exp(-(a[:,None]-b[None])**2/2/.8**2)+30**2
    m0=Yv.mean(0); q=np.log1p(np.array(ns)); Z=m0+C(q,X)@np.linalg.solve(C(X,X)+np.diag(np.array(sn)**2),Yv-m0)
    for n,z in zip(ns,Z): M[ink,d,n]=z; print({1:'white',2:'yellow',3:'red'}[ink],'->orange' if d else '',n,z.round(1))
ds=open(sys.argv[6]).read(); a=ds.index('def de00'); exec(ds[a:ds.index("lab=np.load")])
base=[(('ink',0),lab[15]),(('ink',1),lab[0]),(('ink',2),lab[32]),(('ink',3),lab[16])]
D0=[1,2,3,4,6,8,11,15,20]; D1=[2,4,6,8,11,15]
def pick(M,passes):
    names=[x for x,_ in base]+list(M); pal=np.array([x for _,x in base]+list(M.values())); at={x:i for i,x in enumerate(names)}; DT=de00(lab,pal); PP=de00(pal,pal)+99*np.eye(len(pal)); L=pal[:,0]
    greys=np.array([x in(('ink',0),('ink',1)) or x[0]==1 for x in names]); res=[]
    def cost(p):
        m=DT[:,p].min(1); g=np.sort(L[[x for x in p if greys[x]]]); return m.mean()+.05*m.max()+.02*np.diff(g).max()
    near=lambda p:cost(p)+.03*np.maximum(0,5-PP[np.ix_(p,p)].min(1)).sum()   # no places lost to shades that look the same
    for n1 in (1,2,3):
        for d1 in it.combinations(D1,n1):
            for d0 in it.combinations(D0,3*passes-n1):
                p=[0,1,2,3]+[at[i,0,n] for i in (1,2,3) for n in d0]+[at[3,1,n] for n in d1]; res.append((cost(p),d0,d1,p))
    res.sort(key=lambda r:r[0]); done=[]
    for _,d0,d1,p in res[:200]:
        p=list(p)
        while len(p)>16: p.remove(min(p[4:],key=lambda x:near([y for y in p if y!=x])))
        done.append((near(p),d0,d1,p))
    c,d0,d1,p=min(done,key=lambda r:r[0]); m=DT[:,p].min(1); g=np.sort(L[[x for x in p if greys[x]]]); q=de00(pal[p],pal[p])+99*np.eye(len(p))
    return d0,d1,[names[x] for x in p],pal[p],dict(mean=round(m.mean(),2),worst=round(m.max(),1),grey_gap=round(np.diff(g).max(),1),minpair=round(q.min(),1))
for ps in (2,3): d0,d1,nm,pal,sc=pick(M,ps); print(ps,'passes',d0,d1,sc)
d0,d1,nm,pal,sc=pick(M,2)
rng=np.random.default_rng(0); from collections import Counter; c=Counter()
for _ in range(40):
    a,b,*_x=pick({k:v+rng.normal(0,3,3)/np.sqrt(3)*1.2 for k,v in M.items()},2); c.update([(0,x) for x in a]+[(1,x) for x in b])
print('chosen in 40 noisy repeats:',sorted(c.items()))
for x,z in zip(nm,pal): print('  ',x,z.round(1))
tr=sorted([(n,0) for n in d0]+[(n,1) for n in d1]); tot=0; tab=[]
for i in (0,1):
    g=tr[3*i:3*i+3]; top=2*max(n for n,_ in g)
    e_=bwry.build(bytes([0,0x2c,0x78,0x14,0x2c,0,7]),{c_+2:([('0',top-2*n)] if top>2*n else [])+([('W',n),('K',n)] if d==0 else [('K',n),('W',n)]) for c_,(n,d) in enumerate(g)})
    r_=lint.lint_bwry(e_); f_=bwry.decode(e_).duration_frames(); tot+=f_; print('pass',i+1,g,'frames',f_,'lint',r_['pass'],r_['info'][:1]); open(f'{T}/../mine/photo16_A_{i+1}.bin','wb').write(e_)
print('drive s',round(tot*8.38e-3,2)); json.dump([dict(shade=list(x),lab=[round(float(v),1) for v in z]) for x,z in zip(nm,pal)],open(T+'/photo16_A.json','w'))
