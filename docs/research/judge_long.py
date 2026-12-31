"""Fair comparison: every drawing is judged with the shades as they look on the frame, against the untouched photo."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']
import numpy as np, encode
from PIL import Image,ImageDraw,ImageFont
ORDER=['K4 W4','W6 K6','W18 K18','W8 L16','W4 24 L8','(W4 L8)x4','K8 60 W8','W10 60 K10','W3 24 W3 24 K3 24 K3']; I=['black','white','yellow','red']; load=lambda f:{(I.index(q['ink']),0 if q['pulse'] is None else ORDER.index(q['pulse'])+1):q['lab'] for q in json.load(open(T+f))}
USE=load('/palette_v2_predicted_A.json'); lab0,pair=encode.frame('A'); near={k:int(np.argmin([np.linalg.norm(lab0[i]-v) for i in range(64)])) for k,v in USE.items()}; near.update({(0,0):15,(1,0):0,(2,0):32,(3,0):16})
def dots(f): D=np.frombuffer(open(f,'rb').read(),np.uint8).reshape(300,400)[::-1]; return ((D>>4)&3)^(D>>6),D&15
def shown(f,P=USE):
    ink,lev=dots(f); N=np.zeros((300,400,3)); idx=np.zeros((300,400),int)
    for (a,b),v in P.items(): m=(ink==a)&(lev==b); N[m]=encode.without_glass(encode.n_from_lab(np.array(v,float)[None]))[0]; idx[m]=near[a,b]
    q=np.pad(idx,1,mode='edge'); return encode.through_glass(np.clip(N+sum(pair[idx,x] for x in (q[:-2,1:-1],q[2:,1:-1],q[1:-1,:-2],q[1:-1,2:])),1e-4,1)),ink,lev
b=lambda a,s:encode.unwiden(encode.blur(encode.widen(a),s)); LAB=encode.lab_from_n
def judge(f,pic,P=USE):
    n,ink,lev=shown(f,P); w=(encode.tone(encode.load(pic))@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65; red=b((ink==3).astype(float)[...,None],2)[...,0]>.8; T4,G4=LAB(b(w,4)),LAB(b(n,4)); T1,G1=LAB(b(w,1.2))[...,0],LAB(b(n,1.2))[...,0]; hp=lambda a:a-b(a[...,None],6)[...,0]; t,g=hp(T1)[red],hp(G1)[red]
    L=LAB(n)[...,0]; med=b(L[...,None],1.5)[...,0]; sp=((L-med>14)&red).sum()/max(red.sum(),1)*1e4; dk=((L-med<-10)&red).sum()/max(red.sum(),1)*1e4; mm=LAB(n[red].mean(0)[None])[0] if red.sum()>500 else [0,1,0]; grain=(LAB(b(n,1.6))[...,0]-LAB(b(b(n,1.6),2.5))[...,0]).std()
    return dict(error=round(float(np.linalg.norm(T4-G4,axis=-1).mean()),2),light=round(float(abs(T4-G4)[...,0].mean()),2),shading_match=round(float(np.corrcoef(t,g)[0,1]),2) if red.sum()>500 else None,shading_strength=round(float((t@g)/(t@t)),2) if red.sum()>500 else None,light_specks=round(float(sp)),dark_specks=round(float(dk)),red_hue=round(float(np.degrees(np.arctan2(mm[2],mm[1])))),red_dots=int(red.sum()))
if __name__=='__main__':
    for a in sys.argv[2:]: print(a,judge(T+'/'+a,T+'/'+sys.argv[1]))
