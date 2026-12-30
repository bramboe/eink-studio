"""Offline: which way gives a photo the most colour with pulses that were already measured? Prints the predicted error.
Usage: morecolour.py VARIANT PICTURE   or   morecolour.py choose"""
import os,sys,json,itertools as it; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']
import numpy as np, encode
from PIL import Image
lab0,pair=encode.frame('A'); M={tuple(k):np.array(v) for k,v in json.load(open(T+'/measured_all_A.json'))}
D0=[1,2,3,4,6,8,11,15,20]; D1=[2,4,6,8,11,15]; PICS={'horse':'portrait.png','tulips':'tulips.jpg','canal':'canal.jpg'}
INK={('ink',0):np.array(encode.BLACK_INK),('ink',1):lab0[0],('ink',2):lab0[32],('ink',3):lab0[16]}
def shades(d0,d1): return {**INK,**{(i,0,n):M[i,0,n] for i in (1,2,3) for n in d0},**{(3,1,n):M[3,1,n] for n in d1}}
def target(pic): return encode.lab_from_n((encode.tone(encode.load(T+'/'+PICS[pic]))@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65)
def mix(pal,want,grain=.02,steps=120):
    """The best mixture of shades for each wanted colour: colour error of the mix + a little for shades that differ much from it."""
    A=encode.without_glass(encode.n_from_lab(pal)); tn=encode.without_glass(encode.n_from_lab(want)); w=np.array([1,1,1.])
    J=np.zeros((len(want),3,3)); h=1e-4; f=lambda n:encode.lab_from_n(encode.through_glass(n))
    for c in range(3): J[:,:,c]=(f(tn+h*np.eye(3)[c])-f(tn-h*np.eye(3)[c]))/2/h
    B=np.einsum('nij,npj->npi',J,A[None]-tn[:,None]); G=np.einsum('npi,nqi->npq',B,B); g=grain*((pal[None]-want[:,None])**2).sum(-1)
    x=np.full((len(want),len(pal)),1/len(pal)); L=2.02*np.linalg.eigvalsh(np.einsum('npi,npj->nij',B,B))[:,-1:]+1e-9; y=x; t=1.
    for _ in range(steps):                                # projected gradient on the simplex, with momentum
        v=y-(2*np.einsum('npq,nq->np',G,y)+g)/L; u=-np.sort(-v,1); cs=np.cumsum(u,1)-1; k=np.arange(1,v.shape[1]+1); r=(u-cs/k>0).sum(1)
        z=np.maximum(v-(cs[np.arange(len(v)),r-1]/r)[:,None],0); t2=(1+np.sqrt(1+4*t*t))/2; y=z+(t-1)/t2*(z-x); x=z; t=t2
    return np.sqrt((np.einsum('np,npq,nq->n',x,G,x)+(g*x).sum(1)).clip(0)),x
def sample(pics,n=90):
    r=np.random.default_rng(0); o=[]
    for p in pics:
        t=encode.lab_from_n(encode.unwiden(encode.blur(encode.widen(encode.n_from_lab(target(p))),1.5))).reshape(-1,3); o.append(t[r.choice(len(t),n,False)])
    return np.concatenate(o)
def search(want,passes,limit=None):
    slots=3*passes; al=[(0,n) for n in D0]+[(1,n) for n in D1]
    def cost(sel,full=False):
        sh=shades([n for d,n in sel if d==0],[n for d,n in sel if d]); nm=list(sh); e,x=mix(np.array(list(sh.values())),want)
        if limit and len(nm)>limit: keep=list(range(4))+sorted(4+np.argsort(-x[:,4:].sum(0))[:limit-4]); nm=[nm[i] for i in keep]; e,_=mix(np.array([sh[k] for k in nm]),want)
        return (e.mean(),nm) if full else e.mean()
    best=None
    for st in ([(0,2),(0,4),(0,6),(0,11),(0,20),(1,4),(0,3),(0,8),(1,8)],[(0,1),(0,3),(0,8),(0,15),(1,2),(1,6),(0,4),(0,11),(1,15)]):
        s=st[:slots]; c=cost(s)
        while True:
            o=min(((cost(q),q) for i in range(slots) for a in al if a not in s for q in [s[:i]+[a]+s[i+1:]]),key=lambda z:z[0])
            if o[0]>=c-1e-6: break
            c,s=o
        if best is None or c<best[0]: best=(c,s)
    c,nm=cost(best[1],True); return round(float(c),2),sorted(best[1]),nm
if sys.argv[1]=='choose':
    o={}; what=sys.argv[2]
    J_={'own2':(2,16),'own3':(3,16),'fix2_16':(2,16),'fix2_all':(2,None),'fix3_16':(3,16),'fix3_all':(3,None)}; w=sys.argv[3]
    o[w+('_'+what if what in PICS else '')]=search(sample([what] if what in PICS else PICS),*J_[w]); what=what+'_'+w
    json.dump({k:[list(x) for x in v[2]] for k,v in o.items()},open(f'{T}/sets_{what}.json','w'))
    for k,v in o.items(): print(k,'model error',v[0],'pulses',v[1],'shades',len(v[2]))
    sys.exit()
# what if: pulses with a rest between push and return, with the colours PAPERBOI measured for them ('pb', its shade)
I4=list(INK); sh=lambda *a:[(i,0,n) for i,n in a]
REST={'rest23':(I4+[(i,0,n) for i in (1,2,3) for n in (2,4,11,20)]+[(3,1,4)],[6,9,38,41,54,57]),            # 3 passes, all shades they make
      'rest16':(I4+sh((1,2),(1,4),(1,11),(2,4),(2,11),(2,20),(3,20))+[(3,1,4)],[9,38,41,6]),                   # 3 passes, 16 shades
      'rest16_1':(I4+sh((1,2),(1,4),(1,6),(1,11),(2,2),(2,4),(2,11),(2,20),(3,20))+[(3,1,4)],[38,41])}         # the 16 of now, olive for two
var,pic=sys.argv[1:3]; tab={}; import glob; [tab.update(json.load(open(x))) for x in glob.glob(T+'/sets_*_*.json')]
if var=='old16': names=[tuple(q['shade']) for q in json.load(open(T+'/photo16_A.json'))]
elif var=='full20': names=list(shades([2,3,4,6,8],[4]))
elif var=='olive20':   # what if: PAPERBOI's own olives (its shades 35, 38, 41, 44) next to the 16; not possible in two passes as known today
    names=[tuple(q['shade']) for q in json.load(open(T+'/photo16_A.json'))]
elif var in REST: names=[tuple(x) for x in REST[var][0]]
elif var=='every37': names=list(shades(D0,D1))
elif var in('own2','own3'): names=[tuple(x) for x in tab[f'{var}_{pic}']]
elif var in tab: names=[tuple(x) for x in tab[var]]
light=encode.load(T+'/'+PICS[pic]); lab=lab0.copy()
if var!='paperboi':
    al=shades(D0,D1); lad={(1,0):range(1,15),(2,0):range(33,48),(3,0):range(49,64),(3,1):range(17,32)}; idx={0:15,1:0,2:32,3:16}; use={}
    for n in names:
        if n[0]=='ink': i=idx[n[1]]
        else: i=min((i for i in lad[n[0],n[1]] if i not in use and not(i in ((35,38,41,44) if var=='olive20' else REST[var][1] if var in REST else ()))),key=lambda i:abs(lab0[i,0]-al[n][0]))
        use[i]=n; lab[i]=al[n]
    if var=='olive20':
        for i in (35,38,41,44):
            if i in use: raise SystemExit('clash %d'%i)
            use[i]=('pb',i)
    if var in REST:
        for i in REST[var][1]: assert i not in use; use[i]=('pb',i)
    by=lambda a:np.array(sorted([i for i in use if i in a],key=lambda i:-lab[i,0])); encode.GREY,encode.YELLOW,encode.REDS=by(range(16)),by(range(32,48)),by(list(range(16,32))+list(range(48,64)))
    encode.frame=lambda k:(lab,pair)
s=encode.encode(light,'A'); encode.preview(s,'A').save(f'{T}/mc_{var}_{pic}.png')
ink=encode.without_glass(encode.n_from_lab(lab)); q=np.pad(s,1,mode='edge'); r=np.clip(ink[s]+sum(pair[s,x] for x in (q[:-2,1:-1],q[2:,1:-1],q[1:-1,:-2],q[1:-1,2:])),1e-4,1)
raw=(encode.tone(light)@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65; F=lambda a,b:encode.lab_from_n(encode.unwiden(encode.blur(encode.widen(a),b)))
b=lambda a,z:encode.unwiden(encode.blur(encode.widen(a),z)); got=encode.lab_from_n(encode.through_glass(b(r,4))); want=F(raw,4); d=got-want
fine=encode.lab_from_n(encode.through_glass(b(r,1.2)))[...,0]-F(raw,1.2)[...,0]; ch=lambda a:np.hypot(a[...,1],a[...,2]).mean()
print(f"{pic:7}{var:9} shades {len(set(s.ravel().tolist())):3} error {np.linalg.norm(d,axis=-1).mean():.2f} colour part {np.hypot(d[...,1],d[...,2]).mean():.2f} chroma {ch(got)/ch(want)*100:.0f}% grain {fine.std():.2f}")
