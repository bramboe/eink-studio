"""Version 3 and 4 of the horse as photographed, against the asked picture, per part. Light balanced on the white ink; grain = leftover light differences that are not in the picture."""
import sys; sys.argv=['x']; import judge as J, numpy as np, encode; T=J.T; b=J.b; LAB=J.LAB
want=(encode.tone(encode.load(T+'/portrait.png'))@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65; parts={'cheek (coat)':(130,185,125,195),'barn, bottom':(225,285,140,280),'barn, top right':(12,45,285,380),'neck, dark':(190,280,300,385),'wall, left':(60,180,45,80),'white stripe':(60,120,120,140)}
def photo(rgb,dots):
    r=np.load(T+rgb); ink,lev=J.dots(T+dots); ok=np.zeros((300,400),bool); ok[16:-10,14:-14]=1; key=ink*10+lev; ks=np.unique(key); F=np.stack([b((key==k).astype(float)[...,None],.3)[...,0] for k in ks],-1)[ok]; c=dict(zip(ks,np.linalg.solve(F.T@F+3*np.eye(len(ks)),F.T@r[ok]))); X=lambda a:np.maximum(a,1e-5)@encode.RGB_TO_XYZ.T; W,K=X(c[10]),X(c[0]); w,k=[encode.n_from_lab(np.array([v]))[0] for v in ([62,-1,1.],[8.6,3,-1.])]; return np.clip((X(r)-K)/(W-K)*(w-k)+k,1e-4,1)   # white and black ink at their own values
P={'v3 photo':photo('/h3_rgb.npy','/portrait_X.dots'),'v4 photo':photo('/h4_rgb.npy','/portrait_Z.dots'),'v3 model':J.shown(T+'/portrait_X.dots')[0],'v4 model':J.shown(T+'/portrait_Z.dots')[0]}
def table(P):
    t4,t1=LAB(b(want,4)),LAB(b(want,1.2))[...,0]; hp=lambda a:a-b(a[...,None],4)[...,0]
    for n,(y0,y1,x0,x1) in parts.items():
        s=np.s_[y0:y1,x0:x1]; print(f"{n:16} asked {LAB(want[s].mean((0,1))[None])[0].round(0).astype(int)}",' | '.join(f"{k}: {LAB(q[s].mean((0,1))[None])[0].round(0).astype(int)} grain {(hp(LAB(b(q,1.2))[...,0])-hp(t1))[s].std():.1f}" for k,q in P.items()))
if __name__=='__main__':
    table(P); t4=LAB(b(want,4)); m=np.s_[16:-10,14:-14]
    for k,q in P.items(): e=LAB(b(q,4))-t4; print(k,'whole picture: colour error',round(float(np.linalg.norm(e[m],axis=-1).mean()),1),'lightness error',round(float(abs(e[m][...,0]).mean()),1),'mean shift L a b',e[m].mean((0,1)).round(1))
