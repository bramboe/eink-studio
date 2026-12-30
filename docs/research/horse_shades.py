"""Colour of each shade in the photo of the horse, light balanced on the white ink; big even patches separately. Beside the values that were used."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']
import numpy as np, encode
from numpy.lib.stride_tricks import sliding_window_view as sw
ORDER=['K4 W4','W6 K6','W11 K11','W8 L16','W4 24 L8','(W4 L8)x4','K8 60 W8','W10 60 K10','W3 24 W3 24 K3 24 K3']; I=['black','white','yellow','red']; bl=lambda a,s:encode.unwiden(encode.blur(encode.widen(a),s))
used={I.index(q['ink'])*10+(0 if q['pulse'] is None else ORDER.index(q['pulse'])+1):q['lab'] for q in json.load(open(T+'/palette_v1_in_use_A.json'))}
r=np.load(T+'/h3_rgb.npy'); D=np.frombuffer(open(T+'/portrait_X.dots','rb').read(),np.uint8).reshape(300,400)[::-1]; key=(((D>>4)&3)^(D>>6))*10+(D&15); ok=np.zeros((300,400),bool); ok[16:-10,14:-14]=1; ks=np.unique(key); best=None
for s in (.3,.4,.5,.6):
    F=np.stack([bl((key==k).astype(float)[...,None],s)[...,0] for k in ks],-1); A=F[ok]; c=np.linalg.solve(A.T@A+3*np.eye(len(ks)),A.T@r[ok]); e=((A@c-r[ok])**2).mean(); best=min(best or (9,),(e,s,c),key=lambda z:z[0])
c=dict(zip(ks,best[2])); X=lambda a:np.maximum(np.atleast_2d(a),1e-5)@encode.RGB_TO_XYZ.T; gain=encode.n_from_lab(np.array([[62,-1,1.]]))[0]/X(c[10])[0]; lab=lambda a:encode.lab_from_n(X(a)*gain).round(0).astype(int); print('blur',best[1])
w=sw(np.pad(key,1,constant_values=-1),(3,3)).reshape(300,400,9); pure=(w==w[...,4:5]).all(-1)&ok
print(f"{'shade':26}{'dots':>6}  photo L*a*b*   used L*a*b*   even patches (dots)")
for k in ks:
    m=(key==k)&ok
    if m.sum()>60: p=pure&(key==k); print(f"{'KWYR'[k//10]+' '+('ink' if k%10==0 else ORDER[k%10-1]):26}{int(m.sum()):6}  {lab(c[k])[0]}   {np.round(used[k]).astype(int)}   {str(lab(np.median(r[p],0))[0])+' ('+str(int(p.sum()))+')' if p.sum()>12 else '-'}")
