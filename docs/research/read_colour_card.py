"""Reads a photo of the colour card. Usage: colourscan.py IMAGE x1,y1 x2,y2 x3,y3 x4,y4 (centres of patches 1, 12, 96, 85), or: colourscan.py selftest
Prints for every treatment the colour, how far it lies OUTSIDE the mixtures of the four inks, and what it would win per photo on top of the
16 shades of now. Repeated patches and references left out in turn show how far the numbers can be trusted."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']; args=sys.argv[1:]; sys.argv=['x','paperboi','horse']
import numpy as np, encode
from PIL import Image
src=open(T+'/more_colour.py').read(); exec(src[:src.index('def search(')])
card=json.load(open(T+'/colour2_card.json')); mid=lambda p:(p['box'][0]+13.5,p['box'][1]+12); NAME={0:'black',1:'white',2:'yellow',3:'red'}
truth=None
if args[0]=='selftest':                                # a made-up photo: tilted, warm, vignetted, noisy, with made-up colours for the treatments
    rng=np.random.default_rng(3); truth={}; n0=np.zeros((300,400,3)); n0[:]=encode.n_from_lab(lab0[0])
    for p in card:
        x,y,w,h=p['box']; c=lab0[p['shade']] if 'shade' in p else truth.setdefault((p['ink'],p['t']),lab0[{0:15,1:5,2:37,3:52}[p['ink']]]+rng.normal(0,6,3)); n0[y:y+h,x:x+w]=encode.n_from_lab(c)
    light=np.clip(n0*encode.D65@encode.XYZ_TO_RGB.T,0,1)*np.array([.95,.85,.7])*(1-.25*np.linspace(-1,1,400)[None,:,None]**2)*(.9+.1*np.linspace(0,1,300)[:,None,None])
    s8=lambda l:np.where(l<=.0031308,12.92*l,1.055*np.maximum(l,1e-9)**(1/2.4)-.055); big=Image.fromarray((s8(np.clip(light,0,1))*255).round().astype(np.uint8)).resize((1600,1200),Image.LANCZOS)
    quad=[(120,90),(1530,140),(1480,1190),(70,1120)]; A=[];b=[]
    for (X,Y),(x,y) in zip(quad,[(0,0),(1600,0),(1600,1200),(0,1200)]): A+=[[X,Y,1,0,0,0,-x*X,-x*Y],[0,0,0,X,Y,1,-y*X,-y*Y]]; b+=[x,y]
    h=np.linalg.solve(np.array(A,float),np.array(b,float)); ph=np.asarray(big.transform((1600,1280),Image.PERSPECTIVE,h,Image.BICUBIC),float)+rng.normal(0,3,(1280,1600,3)); im=Image.fromarray(ph.clip(0,255).astype(np.uint8))
    back=np.linalg.inv(np.append(h,1).reshape(3,3)); to=[]
    for i in (1,12,96,85): q=back@np.array([mid(card[i-1])[0]*4,mid(card[i-1])[1]*4,1]); to.append(q[:2]/q[2])
    to=np.array(to)
else: im=Image.open(args[0]).convert('RGB'); to=np.array([[float(v) for v in a.split(',')] for a in args[1:5]])
A=[];b=[]
for (x,y),(X,Y) in zip([mid(card[i-1]) for i in (1,12,96,85)],to): A+=[[x,y,1,0,0,0,-X*x,-X*y],[0,0,0,x,y,1,-Y*x,-Y*y]]; b+=[X,Y]
f=4; H=np.append(np.linalg.solve(np.array(A),np.array(b)),1).reshape(3,3)@np.diag([1/f,1/f,1]); H/=H[2,2]
r=im.transform((400*f,300*f),Image.PERSPECTIVE,H.ravel()[:8],Image.BICUBIC); r.save(T+'/colour2_rect.png')
a=np.asarray(r)/255.; lin=np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4); reg=lambda x0,y0,x1,y1:np.median(lin[int(y0*f):int(y1*f),int(x0*f):int(x1*f)].reshape(-1,3),0)
px=np.array([reg(x+6,y+5,x+w-6,y+h-5)/((reg(x-3,y+4,x-1,y+h-4)+reg(x+w+1,y+4,x+w+3,y+h-4))/2) for x,y,w,h in (p['box'] for p in card)])   # relative to the white beside it
n=encode.n_from_lab(lab0); Kn=np.array([i for i,p in enumerate(card) if p['kind']!='test']); sh=np.array([card[i]['shade'] for i in Kn])
# calibration: what the photo says, plus a gentle straight correction, plus a smooth one that fades away from the references (see calib.py)
seen=encode.lab_from_n(np.maximum(px@encode.RGB_TO_XYZ.T/encode.D65*n[0],1e-4)); err=[]
def est(k,q,to):
    g=lambda z:np.concatenate([np.ones((len(z),1)),(z-[45,5,15])/30],1); A,V=seen[k],seen[to]; F=g(A); c=np.linalg.solve(F.T@F+np.diag([.1,1,1,1]),F.T@(lab0[q]-A))
    kk=lambda x,y:np.exp(-((x[:,None]-y[None])**2).sum(-1)/2/25**2); return V+g(V)@c+kk(V,A)@np.linalg.solve(kk(A,A)+.3*np.eye(len(A)),lab0[q]-A-F@c)
for q in sorted(set(sh)): err.append((round(float(np.linalg.norm(est(Kn[sh!=q],sh[sh!=q],Kn[sh==q]).mean(0)-lab0[q])),1),int(q)))
print('calibration, each reference left out in turn (dE, shade):',sorted(err,reverse=True)[:6],'median',round(float(np.median([e for e,_ in err])),1))
L=est(Kn,sh,np.arange(len(card))); ink4={k:L[[i for i,p in enumerate(card) if p['kind']=='ink' and p['ink']==k]].mean(0) for k in range(4)}; group={}
for i,p in enumerate(card):
    if p['kind']=='test': group.setdefault((p['ink'],p['t']),[]).append(i)
rep=[float(np.linalg.norm(L[g[0]]-L[g[1]])) for g in group.values() if len(g)>1]; noise=float(np.median(rep)); print('repeated patches differ: median',round(noise,1),'worst',round(max(rep),1))
C={k:L[g].mean(0) for k,g in group.items()}; ks=list(C); out=mix(np.array([ink4[i] for i in range(4)]),np.array([C[k] for k in ks]),grain=0,steps=400)[0]
base=[tuple(q['shade']) for q in json.load(open(T+'/photo16_A.json'))]; al=shades(D0,D1); P16=[al[q] for q in base]; want={p:sample([p],160) for p in PICS}; e0={p:float(mix(np.array(P16),want[p],grain=0,steps=250)[0].mean()) for p in PICS}
win={k:{p:e0[p]-float(mix(np.array(P16+[C[k]]),want[p],grain=0,steps=250)[0].mean()) for p in PICS} for k in ks}; nm={p['t']:(p['name'],p['pulses']) for p in card if p['kind']=='test'}
print('error from range with the 16 of now:',{p:round(v,2) for p,v in e0.items()}); print('trust a colour as new only if it lies clearly further outside than',round(float(np.median([e for e,_ in err])),1)); print('ink    treatment      pulses                  Lab                  outside  win per photo')
for o,k in sorted(zip(out,ks),key=lambda z:-z[0]): print(f"{NAME[k[0]]:6} {nm[k[1]][0]:13} {nm[k[1]][1]:22} {str(C[k].round(1)):22} {o:5.1f}  "+' '.join(f'{p} {v:.2f}' for p,v in win[k].items()))
if truth:
    free=lambda c:float((encode.n_from_lab(c)*encode.D65@encode.XYZ_TO_RGB.T).min())>.004                      # can a photo hold this colour at all?
    for say,want_free in (('a photo can hold',True),('outside sRGB',False)):
        d=sorted(((round(float(np.linalg.norm(C[k]-truth[k])),1),NAME[k[0]],truth[k].round(0).tolist(),C[k].round(0).tolist()) for k in ks if free(truth[k])==want_free),reverse=True); print('SELFTEST made-up colours',say+':',len(d),'median',np.median([q[0] for q in d]).round(1),'worst',d[:4])
else: json.dump([dict(ink=k[0],name=nm[k[1]][0],pulses=nm[k[1]][1],lab=[round(float(v),1) for v in C[k]],outside=round(float(o),1)) for k,o in zip(ks,out)],open(T+'/measured_colour_card_A.json','w'))
