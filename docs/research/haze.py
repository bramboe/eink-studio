"""Takes the haze (a reflection) out of the photo of the colour card, and measures the patches. Haze adds light: seen = light x ink + haze.
One smooth haze field over the card, one tone curve and matrix for the camera, fitted together on: the known patches, the black digits
(they turn grey under haze) and patches that were drawn twice. Every known shade and every pair is also left out in turn, as an honest check."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']
import numpy as np, encode
from PIL import Image
card=json.load(open(T+'/colour2_card.json')); lab0=encode.frame('A')[0].copy(); n=encode.n_from_lab(lab0); W=n[0]; f=4
a=np.asarray(Image.open(T+'/colour2_rect.png').convert('RGB'))/255.; lin=np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4)
cut=lambda x0,y0,x1,y1:lin[int(y0*f):int(y1*f),int(x0*f):int(x1*f)].reshape(-1,3); med=lambda *b:np.median(cut(*b),0)
box=np.array([p['box'] for p in card]); pos=np.c_[box[:,0]+13.5,box[:,1]+12]; dpos=np.c_[box[:,0]+6,box[:,1]-5.]
px=np.array([med(x+6,y+5,x+w-6,y+h-5)/((med(x-3,y+4,x-1,y+h-4)+med(x+w+1,y+4,x+w+3,y+h-4))/2) for x,y,w,h in box])
dig=[]
for x,y,w,h in box:
    c=cut(x-1,y-10,x+14,y-1); g=c.sum(1); k=np.argsort(g); dig.append(c[k[:max(8,len(k)//50)]].mean(0)/np.median(c[k[len(k)//2:]],0))
dig=np.array(dig); known=np.array([i for i,p in enumerate(card) if p['kind']!='test']); sh=np.array([card[i].get('shade',-1) for i in range(96)])
group={}
for i,p in enumerate(card):
    if p['kind']=='test': group.setdefault((p['ink'],p['t']),[]).append(i)
pairs=[tuple(g) for g in group.values() if len(g)>1]
gx,gy=np.meshgrid(np.linspace(20,380,7),np.linspace(20,285,5)); knots=np.c_[gx.ravel(),gy.ravel()]; NK=len(knots); LS=75.
kern=lambda A,B:np.exp(-((A[:,None]-B[None])**2).sum(-1)/2/LS**2); Ki=np.linalg.inv(kern(knots,knots)+1e-3*np.eye(NK)); Bp,Bd=kern(pos,knots)@Ki,kern(dpos,knots)@Ki
WD=float(os.environ.get('WD','.6')); soft=lambda z:np.log1p(np.exp(np.clip(z,-30,30)*6))/6
M0=(encode.RGB_TO_XYZ.T/encode.D65*W)
def unpack(q): return q[:NK],np.exp(np.r_[q[NK],0,q[NK+1]]),q[NK+2],M0+q[NK+3:NK+12].reshape(3,3)*.3,q[NK+12:NK+15]
def under(q,at,B,v): z,col,g,M,d=unpack(q); u=soft(B[at]@z)[:,None]*col; return np.minimum(v[at]*(1+u)-u-2e-3,0)
def clean(q,at,B,v): z,col,g,M,d=unpack(q); u=soft(B[at]@z)[:,None]*col; return np.maximum(v[at]*(1+u)-u,1e-3)
def labs(q,at): z,col,g,M,d=unpack(q); return encode.lab_from_n(np.maximum(clean(q,at,Bp,px)**np.exp(g)@M,3e-4))
def resid(q,kn,pr):
    z,col,g,M,d=unpack(q); r=[((labs(q,kn)-lab0[sh[kn]])/4).ravel()]
    if len(pr): r.append(((labs(q,[i for i,_ in pr])-labs(q,[j for _,j in pr]))/4).ravel())
    r.append(((dig*(1+(uu:=soft(Bd@z)[:,None]*col))-uu-.015*np.exp(d))/.03).ravel()*WD); r.append((under(q,np.arange(96),Bp,px)/.01).ravel())                    # digits: weak, thin strokes blur
    L=np.linalg.cholesky(Ki); r.append(L.T@(z+.35)/1.0); r.append(q[NK:NK+2]/.25); r.append([g/.25]); r.append(q[NK+3:NK+12]/1.0); r.append(d); return np.concatenate([np.ravel(x) for x in r])
def fit(kn,pr,q=None,it=14):
    q=np.r_[np.full(NK,-.3),np.zeros(15)] if q is None else q.copy(); lam=1.; r=resid(q,kn,pr); c=r@r
    for _ in range(it):
        J=np.empty((len(r),len(q)))
        for i in range(len(q)): h=np.zeros(len(q)); h[i]=1e-4; J[:,i]=(resid(q+h,kn,pr)-r)/1e-4
        A,b=J.T@J,J.T@r
        for _ in range(8):
            s=q-np.linalg.solve(A+lam*np.diag(np.diag(A)+1e-6),b); r2=resid(s,kn,pr); c2=r2@r2
            if c2<c: q,r,lam=s,r2,lam/4; done=c-c2<1e-3*c; c=c2; break
            lam*=4
        else: break
        if done: break
    return q
def smooth(L,k,at):                                                     # what is left: a small correction that fades away from the known shades
    kk=lambda x,y:np.exp(-((x[:,None]-y[None])**2).sum(-1)/2/25**2); return L[at]+kk(L[at],L[k])@np.linalg.solve(kk(L[k],L[k])+.5*np.eye(len(k)),lab0[sh[k]]-L[k])
if __name__=='__main__':
    q=fit(known,pairs); L=labs(q,np.arange(96)); z,col,g,M,d=unpack(q); u=soft(Bp@z)
    print('haze as part of the white, per patch:'); print((u.reshape(8,12)*100).round().astype(int)); print('haze colour',col.round(2),'tone power',round(float(np.exp(g)),2))
    print('known patches after the fit: median',round(float(np.median(np.linalg.norm(smooth(L,known,known)-lab0[sh[known]],axis=1))),1))
    e=[]
    for s in sorted(set(sh[known])):
        k=known[sh[known]!=s]; o=known[sh[known]==s]; q2=fit(k,pairs,q,6); L2=labs(q2,np.arange(96)); m=smooth(L2,k,o); e.append((round(float(np.linalg.norm(m.mean(0)-lab0[s])),1),int(s),(m.mean(0)-lab0[s]).round(1).tolist()))
    print('each known shade left out in turn: median',np.median([x[0] for x in e]),'rms',round(float(np.sqrt(np.mean([x[0]**2 for x in e]))),1)); [print('  ',x) for x in sorted(e,reverse=True)]
    d2=[]
    for pr in pairs: q3=fit(known,[p for p in pairs if p!=pr],q,6); L3=smooth(labs(q3,np.arange(96)),known,list(pr)); d2.append((round(float(np.linalg.norm(L3[0]-L3[1])),1),[card[i]['nr'] for i in pr],card[pr[0]]['name']))
    print('each pair left out in turn, difference:',sorted(d2,reverse=True)); np.save(T+'/veil_q.npy',q)
