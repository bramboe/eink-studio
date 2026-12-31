"""Reads a scan or photo of the measuring card. Usage: measurescan.py IMAGE x1,y1 x2,y2 x3,y3 x4,y4
The four points: the centres of patches 1, 10, 70 and 61 in the image. Prints Lab of every short pulse, the calibration error
(each reference left out in turn) and how far repeated patches differ. Writes measured_short_A.json."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0,T+'/src')
import numpy as np, encode
from PIL import Image
card=json.load(open(T+'/measure_card.json')); im=Image.open(sys.argv[1]).convert('RGB')
to=np.array([[float(v) for v in a.split(',')] for a in sys.argv[2:6]]); mid=lambda p:(p['box'][0]+16.5,p['box'][1]+13.5)
A=[];b=[]
for (x,y),(X,Y) in zip([mid(card[i-1]) for i in (1,10,70,61)],to): A+=[[x,y,1,0,0,0,-X*x,-X*y],[0,0,0,x,y,1,-Y*x,-Y*y]]; b+=[X,Y]
f=4; H=np.append(np.linalg.solve(np.array(A),np.array(b)),1).reshape(3,3)@np.diag([1/f,1/f,1]); H/=H[2,2]
r=im.transform((400*f,300*f),Image.PERSPECTIVE,H.ravel()[:8],Image.BICUBIC); r.save(T+'/measured_rect.png')
a=np.asarray(r)/255.; lin=np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4)
reg=lambda x0,y0,x1,y1:np.median(lin[int(y0*f):int(y1*f),int(x0*f):int(x1*f)].reshape(-1,3),0)
px=[]
for p in card:                                     # relative to the white strips left and right of the patch
    x,y,w,h=p['box']; white=(reg(x-3,y+5,x-1,y+h-5)+reg(x+w+1,y+5,x+w+3,y+h-5))/2; px.append(reg(x+7,y+6,x+w-7,y+h-6)/white)
px=np.array(px); lab=encode.frame('A')[0]; n=encode.n_from_lab(lab)
K=[i for i,p in enumerate(card) if p['kind']!='short']; s=np.array([card[i]['shade'] for i in K])
feat=lambda v:np.concatenate([np.cbrt(np.maximum(v,0)),np.maximum(v,0),np.ones((len(v),1))],1)
def fit(k,sh):
    F,Q=feat(px[k]),np.cbrt(n[sh]); return np.linalg.solve(F.T@F+1e-4*np.eye(F.shape[1]),F.T@Q)
est=lambda v,M:encode.lab_from_n(np.maximum(feat(v)@M,.01)**3)
K=np.array(K); err=[]
for q in sorted(set(s)):
    M=fit(K[s!=q],s[s!=q]); err.append((round(float(np.linalg.norm(est(px[K[s==q]],M).mean(0)-lab[q])),1),int(q)))
print('calibration error, left out in turn (dE76, shade):',sorted(err,reverse=True)); print('median',np.median([e for e,_ in err]))
L=est(px,fit(K,s)); group={}
for i,p in enumerate(card):
    if p['kind']=='short': group.setdefault((p['ink'],p['dir'],p['n']),[]).append(i)
rep=[float(np.linalg.norm(L[g[0]]-L[g[1]])) for g in group.values() if len(g)>1]; print('repeats differ: median',round(float(np.median(rep)),1),'worst',round(max(rep),1))
res=[]
for k,g in sorted(group.items()): m=L[g].mean(0); res.append(dict(ink=k[0],dir=k[1],n=k[2],lab=[round(float(v),1) for v in m])); print({1:'white',2:'yellow',3:'red'}[k[0]],'-> orange' if k[1] else '',k[2],m.round(1))
json.dump(res,open(T+'/measured_short_A.json','w'))
if '--all' in sys.argv:
    raw=encode.lab_from_n(px@encode.RGB_TO_XYZ.T/encode.D65)
    for i,p in enumerate(card): print(p['nr'],p['kind'],p['ink'],p.get('dir',''),p.get('n',p.get('shade')),'photo',raw[i].round(1),'est',L[i].round(1),'known' if p['kind']!='short' else '',lab[p['shade']].round(1) if p['kind']!='short' else '')
