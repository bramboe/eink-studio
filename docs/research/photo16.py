"""Offline: a photo in the 16 measured shades of the two-pass series, kind A, with PAPERBOI's own search.
Usage: photo16.py NAME PICTURE. Writes NAME_P.dots, NAME_P.png and src/firmware/pulses_P.bin.
How a shade shifts beside its neighbours was not measured for the short pulses: PAPERBOI's value for the nearest shade is used."""
import os,sys,json,hashlib,time; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src',T+'/../pkg']
import numpy as np, encode, picpak
from epdlut import bwry, lint
name,pic=sys.argv[1:3]
lab0,pair=encode.frame('A'); lab=lab0.copy(); ladder={(1,0):range(1,15),(2,0):range(33,48),(3,0):range(49,64),(3,1):range(17,32)}
LEVEL={(0,2):1,(0,4):2,(1,4):3,(0,6):4,(0,11):5,(0,20):6}
INKSHADE={0:15,1:0,2:32,3:16}; use={}                       # shade number -> (ink it starts from, level)
lab[15]=encode.BLACK_INK
for k,i in INKSHADE.items(): use[i]=(k,0)
for q in json.load(open(T+'/photo16_A.json')):
    sh=q['shade']
    if sh[0]=='ink': continue
    ink,d,n=sh; free=[i for i in ladder[ink,d] if i not in use]; i=min(free,key=lambda i:abs(lab0[i,0]-q['lab'][0])); use[i]=(ink,LEVEL[d,n]); lab[i]=q['lab']
assert len(use)==16
encode.frame=lambda kind:(lab,pair); by=lambda a:np.array(sorted([i for i in use if i in a],key=lambda i:-lab[i,0]))
encode.GREY=by(range(16)); encode.YELLOW=by(range(32,48)); encode.REDS=by(list(range(16,32))+list(range(48,64)))
print('ladders',[[round(float(lab[i,0]),1) for i in l] for l in (encode.GREY,encode.YELLOW,encode.REDS)])
light=encode.load(pic); t=time.time(); s=encode.encode(light,'A'); print('search s',round(time.time()-t,1))
assert set(np.unique(s))<=set(use); print('share %',{str(use[int(i)]):round(float((s==i).mean()*100),1) for i in np.unique(s)})
start=np.vectorize(lambda i:use[i][0])(s); lev=np.vectorize(lambda i:use[i][1])(s)
data=((start^1)<<6|1<<4|lev).astype(np.uint8)[::-1].tobytes()
raw=picpak.read('firmware','pulses_A.bin'); out=[]
for i in (1,2):
    e=open(f'{T}/../mine/photo16_A_{i}.bin','rb').read(); assert lint.lint_bwry(e)['pass']; lv=[0]*16
    for l in range(1,7):
        if (l-1)//3==i-1: lv[l]=(l-1)%3+1
    out.append(bytes([0]+lv)+e+b'\xff')
pul=raw[:5]+bytes([2])+b''.join(out); open(T+'/src/firmware/pulses_P.bin','wb').write(pul); open(f'{T}/{name}_P.dots','wb').write(data)
encode.preview(s,'A').save(f'{T}/{name}_P.png'); assert len(picpak.program(data,'P'))==262400
def err(s,L):                                              # how far the blurred picture is from what was asked
    ink=encode.without_glass(encode.n_from_lab(L)); b=lambda a:encode.unwiden(encode.blur(encode.widen(a),4))
    want=encode.lab_from_n(b((encode.tone(light)@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65)); q=np.pad(s,1,mode='edge')
    r=np.clip(ink[s]+sum(pair[s,x] for x in (q[:-2,1:-1],q[2:,1:-1],q[1:-1,:-2],q[1:-1,2:])),1e-4,1); got=encode.lab_from_n(encode.through_glass(b(r)))
    d=np.linalg.norm(got-want,axis=-1); return round(float(d.mean()),2),round(float(np.percentile(d,95)),1),(got-want).reshape(-1,3).mean(0).round(1)
print('predicted error, 16 shades (mean, 95%, mean L a b):',*err(s,lab))
old=f'{T}/{name}_A.dots'
if os.path.exists(old):
    b=np.frombuffer(open(old,'rb').read(),np.uint8).reshape(300,400)[::-1]; f=(b>>4)&3; c=b>>6; l=b&15
    s0=np.where(c==1,48,np.choose(f,[0,0,32,16]))+l; print('PAPERBOI, 64 shades:',*err(s0,lab0))
# replay, as the frame does it
img=picpak.program(data,'P'); at=img.find(picpak.MAGIC)+len(picpak.MAGIC); p6=img[at+4:at+12004]; D=np.frombuffer(img[at+12004:at+132004],np.uint8)
fi=(D>>4)&3; tot=np.zeros(120000); got=[[] for _ in range(256)]; assert p6[5]==2 and (((fi==0)|(fi==3))==0).all()
for i in range(2):
    p=p6[6+i*553:6+(i+1)*553]; q=bwry.decode(p[17:552]); seg=[[x for x in q.blocks[1+k].segments() if x[0]!='0'] for k in range(4)]
    v=np.frombuffer(p[1:17],np.uint8)[D&15]&3; net=np.array([sum({'K':15,'W':-15}[a]*n for a,n in g) for g in seg]); assert (net==0).all() and not seg[0]; tot+=net[v]
    for k in np.unique(D): got[k]+=seg[v[D==k][0]]
inv={l:dn for dn,l in LEVEL.items()}
for k in np.unique(D):
    l=int(k)&15; w=[] if l==0 else [('W',inv[l][1]),('K',inv[l][1])] if inv[l][0]==0 else [('K',inv[l][1]),('W',inv[l][1])]; assert [tuple(x) for x in got[k]]==w; assert ((fi^(D>>6))[D==k]<4).all()
assert ((fi^(D>>6)).reshape(300,400)[::-1]==start).all() and (tot==0).all(); print('replay: every dot its own ink and pulses, net 0')
print(hashlib.sha256(data).hexdigest()[:16],hashlib.sha256(pul).hexdigest()[:16])
