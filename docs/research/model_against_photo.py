"""Model against photo, dot by dot: predicts the light of every drawn dot (neighbours and glass included), fits the camera on everything but red, and reads the reds back."""
import numpy as np; from find_dots import *
r=np.load(T+'/tulips_dots_rgb.npy'); key=ink*10+lev; ok=np.zeros((300,400),bool); ok[14:-6,16:-8]=1; lab0,pair=encode.frame('A')
near={k:(encode_id:=int(np.argmin([np.linalg.norm(lab0[i]-v) for i in range(64)]))) for k,v in pal.items()}; near[(0,0)]=15; near[(1,0)]=0; near[(2,0)]=32; near[(3,0)]=16; idx=np.zeros((300,400),int)
for (a,b),i in near.items(): idx[(ink==a)&(lev==b)]=i
def model(pal_):
    N=np.zeros((300,400,3))
    for (a,b),v in pal_.items(): N[(ink==a)&(lev==b)]=encode.without_glass(encode.n_from_lab(np.array(v)[None]))[0]
    q=np.pad(idx,1,mode='edge'); N=np.clip(N+sum(pair[idx,x] for x in (q[:-2,1:-1],q[2:,1:-1],q[1:-1,:-2],q[1:-1,2:])),1e-4,1); return encode.light_from_n(encode.through_glass(N))
s=.5; M=bl(model(pal),s); isred=(ink==3); redshare=bl(isred.astype(float)[...,None],2)[...,0]
yy_,xx_=np.mgrid[0:300,0:400]; U=(xx_-200)/200; V=(yy_-150)/150
# camera: colour matrix, then one curve per channel, and slow brightness changes over the photo; fitted on places without red
fitm=ok&(redshare<.02); print('dots without red around them',int(fitm.sum())); A=np.concatenate([M,np.ones(M.shape[:2]+(1,))],-1)
def camfit(m):
    out=[]
    for ch in range(3):
        y=np.maximum(r[...,ch][m],0)**(1/2.2); x=M[m]; X=np.concatenate([np.maximum(x,1e-4)**(1/2.2),x,np.stack([U[m],V[m],U[m]**2,V[m]**2,U[m]*V[m]],-1)*np.maximum(x[:,1:2],0)**(1/2.2),np.ones((m.sum(),1))],1); w=np.linalg.solve(X.T@X+1e-2*np.eye(X.shape[1]),X.T@y); out.append(w)
    return out
C=camfit(fitm)
def cam(Mx): x=Mx; X=np.concatenate([np.maximum(x,1e-4)**(1/2.2),x,np.stack([U,V,U*U,V*V,U*V],-1)*np.maximum(x[...,1:2],0)**(1/2.2),np.ones(x.shape[:2]+(1,))],-1); return np.stack([X@w for w in C],-1)
p=cam(M); g=np.maximum(r,0)**(1/2.2); print('camera fit without red: error per channel',np.sqrt(((p-g)[fitm]**2).mean(0)).round(3))
from numpy.lib.stride_tricks import sliding_window_view as sw
w=sw(np.pad(key,1,constant_values=-1),(3,3)).reshape(300,400,9); allred=np.isin(w,[30,33,34,35,36]).all(-1)&ok; n=(w==33).sum(-1); L=lambda a:encode.lab_from_n(encode.n_from_lab(np.array([[50,0,0]]))*0+np.maximum(a,1e-6)@encode.RGB_TO_XYZ.T/encode.D65)
Lm=L(M.reshape(-1,3)).reshape(300,400,3); Lr=L(r.reshape(-1,3)).reshape(300,400,3)
print('W11 K11 dots of 9 | model L | camera L'); base=None
for k in range(10):
    m=allred&(n==k)
    if m.sum()>10: print(k,int(m.sum()),np.median(Lm[m],0).round(1),np.median(Lr[m],0).round(1))
# camera steepness for the same change: grey ladder, black mixed with other things
for nm_,sel in (('no red, model L 15-35',fitm&(Lm[...,0]>15)&(Lm[...,0]<35)),('red beside black',ok&~fitm&(np.isin(w,[0,33,34,35,36]).all(-1)))):
    a=Lm[...,0][sel]; b=Lr[...,0][sel]; k=np.polyfit(a,b,1); print(nm_,int(sel.sum()),'camera L per model L',k.round(2),'corr',np.corrcoef(a,b)[0,1].round(3))
# white specks: single white dots in red
c=w[...,4]; specks=ok&(c==10)&(np.isin(np.delete(w,4,-1),[30,33,34,35,36]).all(-1)); print('single white dots in pure red:',int(specks.sum()),'camera L',np.median(Lr[specks],0).round(1),'model L',np.median(Lm[specks],0).round(1))
light=encode.load(T+'/tulips.jpg'); tgt=encode.lab_from_n((encode.tone(light)@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65); print('asked colour at those dots, 10/50/90%:',np.percentile(tgt[specks],[10,50,90],axis=0).round(0).tolist())
big=redshare>.9; print('asked in the red areas 5/25/50/75/95%: L',np.percentile(tgt[big][:,0],[5,25,50,75,95]).round(0),'a',np.percentile(tgt[big][:,1],[5,25,50,75,95]).round(0),'b',np.percentile(tgt[big][:,2],[5,25,50,75,95]).round(0))
bb=lambda a:bl(a,1.5); T1=L(bb(encode.light_from_n(encode.n_from_lab(tgt))).reshape(-1,3)).reshape(300,400,3)[...,0]; M1=L(bb(M).reshape(-1,3)).reshape(300,400,3)[...,0]; R1=L(bb(r).reshape(-1,3)).reshape(300,400,3)[...,0]; hp=lambda a:a-bl(a[...,None],6)[...,0]; m=big&ok
print('drawing inside the red (local light changes, sd): asked',hp(T1)[m].std().round(2),'model',hp(M1)[m].std().round(2),'photo (camera L)',hp(R1)[m].std().round(2),'| agrees with asked: model',np.corrcoef(hp(T1)[m],hp(M1)[m])[0,1].round(2),'photo',np.corrcoef(hp(T1)[m],hp(R1)[m])[0,1].round(2))
