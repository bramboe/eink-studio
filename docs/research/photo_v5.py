"""Offline, fifth version, palette v2: as photo_v4.py, but W18 K18 instead of W11 K11 (its colours are predicted). As in version 3, black inside red only in real shadow and orange-red only in real light. Like version 2, with the lightness the shades have in a drawn photo, no light ink inside red, and more drawing in the reds.
Usage: photo_v5.py NAME PICTURE [DETAIL, 1 = none extra]. The other eight pulses are the same
Writes NAME_{OUT}.dots, NAME_{OUT}.png and src/firmware/pulses_V.bin, and replays the result. Which shades a dot may take comes from the best
mixture for its colour, because PAPERBOI's ladders know no shades that start from black ink. The shift beside other shades was not
measured for the new pulses: PAPERBOI's value for the nearest shade is used."""
import os,sys,json,hashlib,time; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src',T+'/../pkg']
import numpy as np, encode, picpak
from epdlut import bwry, lint
name,pic=sys.argv[1:3]; src=open(T+'/more_colour.py').read(); exec(src[src.index('def mix('):src.index('def sample(')])
lab0,pair=encode.frame('A'); lab=lab0.copy(); VL=bwry.rail_v(0x2c); VOLT={'K':15,'W':-15,'0':0,'L':VL}
PULSE={'K4 W4':[('K',4),('W',4)],'W6 K6':[('W',6),('K',6)],'W18 K18':[('W',18),('K',18)],'W8 L16':[('W',8),('L',16)],'W4 24 L8':[('W',4),('0',24),('L',8)],'(W4 L8)x4':[('W',4),('L',8)]*4,
 'K8 60 W8':[('K',8),('0',60),('W',8)],'W10 60 K10':[('W',10),('0',60),('K',10)],'W3 24 W3 24 K3 24 K3':[('W',3),('0',24),('W',3),('0',24),('K',3),('0',24),('K',3)]}
ORDER=list(PULSE); INKNR={'black':0,'white':1,'yellow':2,'red':3}; INKSHADE={0:15,1:0,2:32,3:16}; pal=json.load(open(T+'/palette_v2_predicted_A.json')); use={}
for q in pal:
    if q['pulse'] is None: use[INKSHADE[INKNR[q['ink']]]]=(INKNR[q['ink']],0)
for q in pal:
    if q['pulse'] is None: continue
    i=min((i for i in range(64) if i not in use and i!=48),key=lambda i:np.linalg.norm(lab0[i]-q['lab'])); use[i]=(INKNR[q['ink']],ORDER.index(q['pulse'])+1); lab[i]=q['lab']
lab[15]=encode.BLACK_INK; assert len(use)==16; encode.frame=lambda kind:(lab,pair); ids=np.array(sorted(use)); at={v:k for k,v in use.items()}
L_=lambda ink,p=None:at[ink,0 if p is None else ORDER.index(p)+1]; by=lambda l:np.array(sorted(l,key=lambda i:-lab[i,0]))
encode.GREY=by([L_(1),L_(1,'W3 24 W3 24 K3 24 K3'),L_(0,'K4 W4'),L_(1,'W6 K6'),L_(0)]); encode.YELLOW=by([i for i,(k,_) in use.items() if k==2]); encode.REDS=by([i for i,(k,_) in use.items() if k==3])
DETAIL=float(sys.argv[3]) if len(sys.argv)>3 else 1.2; BLACK=float(sys.argv[4]) if len(sys.argv)>4 else 14; LIGHT=float(sys.argv[5]) if len(sys.argv)>5 else 36; OUT=sys.argv[6] if len(sys.argv)>6 else 'N'
def redness(L,ab): c=np.hypot(ab[...,0],ab[...,1]); h=np.degrees(np.arctan2(ab[...,1],ab[...,0])); x=np.clip((c-18)/10,0,1)*np.clip((48-abs(h-12))/12,0,1); return encode.unwiden(encode.blur(encode.widen(x[...,None]),1.2))[...,0]
aim0=encode.aim
def aim(lb,L,ab):                                          # pinkish reds: ask for the hue the red ink has, instead of white and grey dots
    w=redness(L,ab)[...,None]; q=ab.copy(); q[...,1]=np.maximum(q[...,1],.5*q[...,0]); return aim0(lb,L,ab*(1-w)+q*w)
encode.aim=aim
def offered(lb,L,ab):
    w=redness(L,ab); q=ab.copy(); q[...,1]=np.maximum(q[...,1],.5*q[...,0]); b=offered0(lb,L,ab*(1-w[...,None])+q*w[...,None]); bit=lambda *k:sum(1<<int(i) for i in k); m=(w>.5)&(L<48)
    b=np.where(m,b&np.uint64(~bit(L_(1),L_(2),L_(0,'K8 60 W8'))&(2**64-1)),b); no=lambda b,w_,*k:np.where(w_,b&np.uint64(~bit(*k)&(2**64-1)),b); b=np.where(m,b|np.uint64(bit(L_(3,'W18 K18'),L_(3,'W8 L16'))),b); b=np.where(m&(L>27),b|np.uint64(bit(L_(3,'W4 24 L8'))),b); b=np.where(m&(L>LIGHT),b|np.uint64(bit(L_(3,'(W4 L8)x4'))),b); b=no(b,m&(L<=LIGHT),L_(3,'(W4 L8)x4')); b=np.where(m&(L<=BLACK),b|np.uint64(bit(L_(0))),b); b=no(b,m&(L>BLACK),L_(0),L_(1,'W6 K6'),L_(0,'K4 W4')); print('red places',f'{m.mean():.0%}'); return b
def offered0(lb,L,ab):
    y,x=np.mgrid[0:300,0:400]; sc=lambda s:2*((52.9829189*((0.06711056*(x+s)+0.00583715*(y+3*s))%1))%1)-1; step=np.array([1.5,2,2.])
    g=np.round(np.stack([L+1.5*sc(0),ab[...,0]+1.5*sc(17),ab[...,1]+1.5*sc(41)],-1)/step).astype(int).reshape(-1,3); u,inv=np.unique(g,axis=0,return_inverse=True); X=mix(lb[ids],np.maximum(u*step,[3,-99,-99]),grain=.02,steps=150)[1]
    b=(((X>.04)|(X>=np.sort(X,1)[:,-2:-1]))*(np.uint64(1)<<ids.astype(np.uint64))).sum(1).astype(np.uint64); print('colours looked up',len(u),'shades offered per dot',round(float(((X>.04).sum(1))[inv.ravel()].mean()),1)); return b[inv.ravel()].reshape(300,400)
encode.offered=offered; tone0=encode.tone
def tone(light):
    x=tone0(light); q=encode.lab_from_n((x@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65); w=redness(q[...,0],q[...,1:]); L=q[...,0]; b=encode.unwiden(encode.blur(encode.widen(L[...,None]),7))[...,0]; q=q.copy(); q[...,0]=np.clip(L+(DETAIL-1)*w*(L-b),8.7,63); return encode.light_from_n(encode.n_from_lab(q)).astype(np.float32)
encode.tone=tone; light=encode.load(pic); t=time.time(); s=encode.encode(light,'A'); print('search s',round(time.time()-t,1)); assert set(np.unique(s))<=set(use)
print('share %',{'KWYR'[use[int(i)][0]]+' '+(ORDER[use[int(i)][1]-1] if use[int(i)][1] else 'ink'):round(float((s==i).mean()*100),1) for i in np.unique(s)})
start=np.vectorize(lambda i:use[i][0])(s); lev=np.vectorize(lambda i:use[i][1])(s); data=((start^1)<<6|1<<4|lev).astype(np.uint8)[::-1].tobytes(); raw=picpak.read('firmware','pulses_A.bin'); out=[]
for g in range(3):
    ln=lambda q:sum(n for _,n in q); q=[PULSE[p] for p in ORDER[3*g:3*g+3]]; top=max(map(ln,q)); lv=[0]*16
    for c in range(3): lv[3*g+c+1]=c+1
    e=bwry.build(bytes([0,0x2c,0x78,0x14,0x2c,0,7]),{c+2:([('0',top-ln(z))] if top>ln(z) else [])+z for c,z in enumerate(q)}); r=lint.lint_bwry(e); assert r['pass'],r; out.append(bytes([0]+lv)+e+b'\xff')
pul=raw[:5]+bytes([3])+b''.join(out); open(T+'/src/firmware/pulses_N.bin','wb').write(pul); print('lint and net per pass',[lint.lint_bwry(o[17:-1])['pass'] for o in out],'frames',[max(sum(n for _,n in PULSE[p]) for p in ORDER[3*g:3*g+3]) for g in range(3)]); open(f'{T}/{name}_{OUT}.dots','wb').write(data); encode.preview(s,'A').save(f'{T}/{name}_{OUT}.png')
def err(s,L):
    ink=encode.without_glass(encode.n_from_lab(L)); b=lambda a:encode.unwiden(encode.blur(encode.widen(a),4)); want=encode.lab_from_n(b((encode.tone(light)@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65)); q=np.pad(s,1,mode='edge')
    r=np.clip(ink[s]+sum(pair[s,x] for x in (q[:-2,1:-1],q[2:,1:-1],q[1:-1,:-2],q[1:-1,2:])),1e-4,1); d=np.linalg.norm(encode.lab_from_n(encode.through_glass(b(r)))-want,axis=-1); return round(float(d.mean()),2),round(float(np.percentile(d,95)),1)
print('predicted error palette v1 (mean, 95%):',*err(s,lab)); np.save(f'{T}/{name}_{OUT}_ids.npy',s); json.dump({str(k):list(map(int,v)) for k,v in use.items()},open(T+'/use_N.json','w')); b=np.frombuffer(open(f'{T}/{name}_A.dots','rb').read(),np.uint8).reshape(300,400)[::-1]; f=(b>>4)&3; c=b>>6; print('PAPERBOI 64 shades:',*err(np.where(c==1,48,np.choose(f,[0,0,32,16]))+(b&15),lab0))
# ---- replay from the final image, as the frame does it
img=picpak.program(data,'N'); assert len(img)==262400; a0=img.find(picpak.MAGIC)+len(picpak.MAGIC); pp=img[a0+4:a0+12004]; D=np.frombuffer(img[a0+12004:a0+132004],np.uint8); f=(D>>4)&3; tot=np.zeros(120000); acc={k:[] for k in np.unique(D)}; assert pp[5]==3 and (f==1).all()
for i in range(3):
    p=pp[6+i*553:6+(i+1)*553]; q=bwry.decode(p[17:552]); segs=[q.blocks[1+k].segments() for k in range(4)]; v=np.frombuffer(p[1:17],np.uint8)[D&15]&3; assert p[0]==0 and all(x=='0' for x,_ in segs[0]+q.blocks[0].segments()+q.blocks[5].segments()) and all(z[-1][0]=='0' for z in segs)
    tot+=np.array([sum(VOLT[a]*n for a,n in z) for z in segs])[v]
    for k in acc:
        z=list(segs[v[D==k][0]])
        while z and z[0][0]=='0': z.pop(0)
        while z and z[-1][0]=='0': z.pop()
        if z: acc[k].append(z)
for k in acc: l=int(k)&15; assert acc[k]==([PULSE[ORDER[l-1]]] if l else []),(k,acc[k])
assert ((f^(D>>6)).reshape(300,400)[::-1]==start).all() and ((D&15).reshape(300,400)[::-1]==lev).all(); print('replay: every dot its own ink and pulse | largest net',round(float(abs(tot).max()),1)); print('hashes',hashlib.sha256(data).hexdigest()[:16],hashlib.sha256(pul).hexdigest()[:16])
