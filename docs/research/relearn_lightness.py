"""Improves the 16 shades from the photo of the drawn tulips: which colours (near the old values, sd 5) and which camera explain all dots best?
The three inks keep their value. Tested on parts of the photo that were left out."""
import numpy as np, json, sys; from find_dots import *
r=np.load(T+'/tulips_dots_rgb.npy'); key=ink*10+lev; ok=np.zeros((300,400),bool); ok[14:-6,16:-8]=1; lab0,pair=encode.frame('A'); PRIOR=float(sys.argv[1]) if len(sys.argv)>1 else 5.
near={k:int(np.argmin([np.linalg.norm(lab0[i]-v) for i in range(64)])) for k,v in pal.items()}; near.update({(0,0):15,(1,0):0,(2,0):32,(3,0):16}); idx=np.zeros((300,400),int)
for (a,b),i in near.items(): idx[(ink==a)&(lev==b)]=i
q_=np.pad(idx,1,mode='edge'); SH=sum(pair[idx,x] for x in (q_[:-2,1:-1],q_[2:,1:-1],q_[1:-1,:-2],q_[1:-1,2:])); ks=[k for k in pal if k[1]>0 and ((ink==k[0])&(lev==k[1])&ok).sum()>400]; print('shades that can be improved',len(ks)); masks={k:(ink==k[0])&(lev==k[1]) for k in pal}
yy_,xx_=np.mgrid[0:300,0:400]; U=(xx_-200)/200; V=(yy_-150)/150; g=np.maximum(r,1e-5)**(1/2.2)
def model(P):
    N=np.zeros((300,400,3))
    for k,v in P.items(): N[masks[k]]=encode.without_glass(encode.n_from_lab(np.array(v,float)[None]))[0]
    return bl(encode.light_from_n(encode.through_glass(np.clip(N+SH,1e-4,1))),.5)
def feats(M,m): x=np.maximum(M[m],1e-4); return np.concatenate([x**(1/2.2),x,x**(1/4.4),np.stack([U,V,U*U,V*V,U*V],-1)[m]*x[:,1:2]**(1/2.2),np.ones((len(x),1))],1)
def camera(M,m): X=feats(M,m); return np.linalg.solve(X.T@X+3e-2*np.eye(X.shape[1]),X.T@g[m])
def learn(m,it=4):
    d=np.zeros((len(ks),3)); 
    for _ in range(it):
        P=dict(pal); P.update({k:np.array(pal[k])+d[i] for i,k in enumerate(ks)}); M=model(P); c=camera(M,m); X=feats(M,m); Q=np.linalg.cholesky(X.T@X+3e-2*np.eye(X.shape[1])); proj=lambda y:y-X@np.linalg.solve(Q.T,np.linalg.solve(Q,X.T@y)); r0=proj(g[m]); J=[]
        for i,k in enumerate(ks):
            for j in range(1): P2=dict(P); v=np.array(P[k],float); v[j]+=1.; P2[k]=v; J.append(proj((feats(model(P2),m)-X)@c).ravel())
        J=np.array(J); sig=.06; nd=60.                       # neighbouring dots err together: count one in 60
        A=J@J.T/sig**2/nd+np.eye(len(J))/PRIOR**2; b=J@r0.ravel()/sig**2/nd-d[:,0]/PRIOR**2; d=d+np.linalg.solve(A,b)[:,None].clip(-4,4)*np.array([1,0,0])
    return d
def test(d,mfit,mtest): P=dict(pal); P.update({k:np.array(pal[k])+d[i] for i,k in enumerate(ks)}); M=model(P); c=camera(M,mfit); return float(((feats(M,mtest)@c-g[mtest])**2).mean()**.5),float(((feats(M,mtest&(ink==3))@c-g[mtest&(ink==3)])**2).mean()**.5)
if __name__=='__main__':
    parts=[((xx_//50+yy_//50)%4==i) for i in range(4)]; ds=[]
    for i,h in enumerate(parts):
        tr=ok&~h; te=ok&h; d=learn(tr,3); ds.append(d); print('left-out part',i,'error all, red: old',np.round(test(0*d,tr,te),4),'new',np.round(test(d,tr,te),4),flush=True)
    d=learn(ok,4); sp=np.std(ds,0); print('all: old',np.round(test(0*d,ok,ok),4),'new',np.round(test(d,ok,ok),4)); out=[]
    for i,k in enumerate(ks): print(f"{'KWYR'[k[0]]} {ORDER[k[1]-1]:24} old {np.round(pal[k]).astype(int)} new {np.round(np.array(pal[k])+d[i]).astype(int)} spread {sp[i].round(1)}"); out.append(dict(ink=['black','white','yellow','red'][k[0]],pulse=ORDER[k[1]-1],lab=(np.array(pal[k])+d[i]).round(1).tolist()))
    json.dump(out,open(f'{T}/relearnL_{PRIOR:g}.json','w'),indent=0)
