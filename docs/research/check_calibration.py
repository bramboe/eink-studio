"""Which way of calibrating a photo of a card is best? On the real photo of the measuring card (each reference shade left out in turn),
and on made-up phone photos of that card with known colours for all other patches."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']
import numpy as np, encode
from PIL import Image
lab0=encode.frame('A')[0]; n=encode.n_from_lab(lab0); card=json.load(open(T+'/measure_card.json')); f=4
a=np.asarray(Image.open(T+'/measured_rect.png').convert('RGB'))/255.; tolin=lambda a:np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4)
def patches(lin):
    reg=lambda x0,y0,x1,y1:np.median(lin[int(y0*f):int(y1*f),int(x0*f):int(x1*f)].reshape(-1,3),0)
    return np.array([reg(x+7,y+6,x+w-7,y+h-6)/((reg(x-3,y+5,x-1,y+h-5)+reg(x+w+1,y+5,x+w+3,y+h-5))/2) for x,y,w,h in (p['box'] for p in card)])
real=patches(tolin(a)); K=np.array([i for i,p in enumerate(card) if p['kind']!='short']); S=np.array([card[i]['shade'] for i in K]); W=n[0]
lab_=lambda v:encode.lab_from_n(np.maximum(v@encode.RGB_TO_XYZ.T/encode.D65*W,1e-4))
def ridge(F,Y,l): return np.linalg.solve(F.T@F+np.diag(l),F.T@Y)
def m0(v,q,V):
    g=lambda v:np.concatenate([np.cbrt(np.maximum(v,0)),np.maximum(v,0),np.ones((len(v),1))],1); return encode.lab_from_n(np.maximum(g(V)@ridge(g(v),np.cbrt(n[q]),[1e-4]*7),.01)**3)
def matrix(v,q,V):                                    # straight 3x3 matrix, weighted for equal visible steps
    w=1/np.cbrt(n[q][:,1:2])**2; M=ridge(v*w,n[q]*w,[1e-3]*3); return encode.lab_from_n(np.maximum(V@M,1e-4))
def affine(l):                                        # photo Lab plus a gentle straight correction, pulled towards "no correction"
    def m(v,q,V):
        g=lambda z:np.concatenate([np.ones((len(z),1)),(z-[45,5,15])/30],1); L=lab_(v); return lab_(V)+g(lab_(V))@ridge(g(L),lab0[q]-L,[l/10]+[l]*3)
    return m
def smooth(l,ls,s):                                   # the same, plus a smooth correction that fades away from the references
    def m(v,q,V):
        b=affine(l); L,L2=lab_(v),lab_(V); r=lab0[q]-b(v,q,v); k=lambda A,B:np.exp(-((A[:,None]-B[None])**2).sum(-1)/2/ls**2); return b(v,q,V)+k(L2,L)@np.linalg.solve(k(L,L)+s*np.eye(len(L)),r)
    return m
def curve(v,q,V):                                     # one tone curve (power) and then a matrix: how a phone works
    best=None
    for g in np.arange(.6,1.61,.05):
        vg,Vg=v**g,V**g; w=1/np.cbrt(n[q][:,1:2])**2; M=ridge(vg*w,n[q]*w,[1e-3]*3); e=np.linalg.norm(encode.lab_from_n(np.maximum(vg@M,1e-4))-lab0[q],axis=1).mean()
        if best is None or e<best[0]: best=(e,encode.lab_from_n(np.maximum(Vg@M,1e-4)))
    return best[1]
MODELS={'now':m0,'matrix':matrix,'curve+matrix':curve,'affine .1':affine(.1),'affine 1':affine(1),'smooth 25':smooth(1,25,.3),'smooth 40':smooth(1,40,.3),'smooth 25 firm':smooth(1,25,1.),'smooth 15':smooth(1,15,.3)}
def loo(px,m): return np.array([np.linalg.norm(m(px[K[S!=q]],S[S!=q],px[K[S==q]]).mean(0)-lab0[q]) for q in sorted(set(S))])
s8=lambda l:np.where(l<=.0031308,12.92*l,1.055*np.maximum(l,1e-9)**(1/2.4)-.055)
def phone(seed,kind):
    r=np.random.default_rng(seed); truth={}; img=np.zeros((300,400,3)); img[:]=n[0]
    for i,p in enumerate(card):
        x,y,w,h=p['box']
        if 'shade' in p: c=lab0[p['shade']]
        else:
            while True:
                c=lab0[{1:6,2:37,3:52}[p['ink']]]+r.normal(0,8,3); q=(encode.n_from_lab(c)*encode.D65)@encode.XYZ_TO_RGB.T
                if q.min()>.004 and q.max()<.9: break
            truth[i]=c
        img[y:y+h,x:x+w]=encode.n_from_lab(c)
    l=np.clip(img*encode.D65@encode.XYZ_TO_RGB.T,0,1)
    if kind: g=l@np.array([.21,.72,.07]); l=np.clip(g[...,None]+(l-g[...,None])*1.15,0,1); l=l**(1.12 if seed%2 else .9)          # more colour and another tone curve
    l=l*np.array([.95,.87,.75])*(1-.2*np.linspace(-1,1,400)[None,:,None]**2); im=np.asarray(Image.fromarray((s8(np.clip(l,0,1))*255).astype(np.uint8)).resize((1600,1200),Image.LANCZOS),float)
    return patches(tolin((im+r.normal(0,3,im.shape)).clip(0,255)/255)),truth
ph=[(phone(s,k),k) for k in (0,1) for s in range(4)]
print(f"{'method':16} real photo, left out: median worst rms | made-up plain: median 90% worst | made-up phone: median 90% worst")
for name,m in MODELS.items():
    e=loo(real,m); row=[f'{np.median(e):5.1f} {e.max():5.1f} {np.sqrt((e**2).mean()):5.1f}']
    for kind in (0,1):
        d=np.concatenate([[np.linalg.norm(z-t[i]) for z,i in zip(m(px[K],S,px[list(t)]),t)] for (px,t),k in ph if k==kind]); row.append(f'{np.median(d):5.1f} {np.percentile(d,90):5.1f} {d.max():5.1f}')
    print(f'{name:16}','      |      '.join(row))
if len(sys.argv)>1:
    T_=[i for i,p in enumerate(card) if p['kind']=='short']; A,B=MODELS['now'](real[K],S,real[T_]),MODELS[sys.argv[1]](real[K],S,real[T_])
    for i,x,y in zip(T_,A,B): print(card[i]['ink'],card[i]['dir'],card[i]['n'],'was',x.round(1),'now',y.round(1),'dE',round(float(np.linalg.norm(x-y)),1))
M={tuple(k):np.array(v) for k,v in json.load(open(T+'/measured_all_A.json'))}; NEW=smooth(1,25,.3); g={}
for i,p in enumerate(card):
    if p['kind']=='short': g.setdefault((p['ink'],p['dir'],p['n']),[]).append(i)
print('\nused for the 16 shades vs smooth 25 vs the reader:')
D=[]
for k,ix in sorted(g.items()):
    new=NEW(real[K],S,real[ix]).mean(0); old=m0(real[K],S,real[ix]).mean(0); D.append((np.linalg.norm(M[k]-new),np.linalg.norm(M[k]-old))); print(k,'used',M[k].round(1),'smooth',new.round(1),'reader',old.round(1),'| dE used-smooth',round(float(D[-1][0]),1),'used-reader',round(float(D[-1][1]),1))
print('median dE used-smooth, used-reader',np.median(D,0).round(1),'worst',np.max(D,0).round(1))
