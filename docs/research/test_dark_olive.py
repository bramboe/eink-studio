"""Does the new value explain the photo of the horse better? Camera fitted on 3/4 of the photo, tested on the rest."""
import json,judge_first_values as a,numpy as np; from judge_first_values import *
P0=a.load('/palette_v1_in_use_A.json'); P1=a.load('/palette_v1_in_use2_A.json'); f=T+'/portrait_X.dots'; g=np.maximum(np.load(T+'/h3_rgb.npy'),1e-5)**(1/2.2); yy,xx=np.mgrid[0:300,0:400]; U=(xx-200)/200; V=(yy-150)/150; ok=np.zeros((300,400),bool); ok[16:-10,14:-14]=1; ink,lev=dots(f); ol=(ink==2)&(lev==3)
def test(P):
    n=shown(f,P)[0]; M=np.maximum(encode.light_from_n(encode.unwiden(encode.blur(encode.widen(n),.35))),1e-4); X=np.concatenate([M**(1/2.2),M,np.stack([U,V,U*U,V*V,U*V],-1)*M[...,1:2]**(1/2.2),np.ones((300,400,1))],-1); o=[]
    for i in range(4):
        h=((xx//50+yy//50)%4==i); tr=ok&~h; te=ok&h; A=X[tr]; w=np.linalg.solve(A.T@A+.03*np.eye(A.shape[1]),A.T@g[tr]); e=((X@w-g)**2).mean(-1); o.append((e[te].mean()**.5,e[te&ol].mean()**.5))
    return np.round(o,4).tolist()
print('left-out error (all, dark olive), 4 parts\n old',test(P0),'\n new',test(P1))
