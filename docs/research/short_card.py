"""Kept as a record; expects the folders of the trial (PAPERBOI in src, short tables in ../mine). Offline: a card with every shade twice: left by PAPERBOI's measured passes, right by the two-pass series.
Every dot is in the program's direction 0; `change` picks the ink it starts from, `level` picks its pulses in each pass."""
import os,sys,zlib,hashlib
T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src',T+'/../pkg']
import numpy as np, encode, picpak
from epdlut import bwry, lint
from PIL import Image,ImageDraw
raw=picpak.read('firmware','pulses_A.bin'); PASS=553
P=[raw[6+i*PASS:6+(i+1)*PASS] for i in range(raw[5])]
S=[open(f'{T}/../mine/short_A_2p_{i}.bin','rb').read() for i in (1,2)]
for e in S: assert lint.lint_bwry(e)['pass']
# treatments: level -> (direction, PAPERBOI level) or short (pass, code)
REF={1:(0,3),2:(0,6),3:(0,9),4:(0,12),5:(1,4),6:(1,8)}
SHORT={7:(0,1),8:(0,3),9:(1,2),10:(1,3),11:(0,2),12:(1,1)}   # same order as REF
out=[]
for p in P:
    lv=[0]*16
    for l,(d,pl) in REF.items():
        if d==p[0]: lv[l]=p[1+pl]&3
    if any(lv): out.append(bytes([0]+lv)+p[17:])
nref=len(out)
for i,e in enumerate(S):
    lv=[0]*16
    for l,(q,c) in SHORT.items():
        if q==i: lv[l]=c
    out.append(bytes([0]+lv)+e+b'\xff')
pul=raw[:5]+bytes([len(out)])+b''.join(out)
assert all(len(o)==PASS for o in out) and len(pul)<=picpak.PULSE_ROOM
open(T+'/src/firmware/pulses_S.bin','wb').write(pul)
# ---- check what each level really gets, as the frame's program reads it
def treat(l):
    segs=[]; per=[]
    for o in out:
        c=o[1+l]&3 if o[0]==0 else 0
        s=[x for x in bwry.decode(o[17:552]).blocks[1+c].segments() if x[0]!='0'] if c else []
        segs+=s; per.append(sum({'K':1,'W':-1}[a]*n for a,n in s))
    return bwry.merge(segs),per
V=15
for r,s in zip(range(1,7),range(7,13)):
    (a,pa),(b,pb)=treat(r),treat(s); assert a==b,(r,a,b); assert sum(pa)==0 and all(x==0 for x in pb)
    print('level',r,'/',s,'same pulses',a,'net',sum(pa)*V,'| short net per pass',{x*V for x in pb},'| passes used',sum(1 for o in out if o[1+r]&3),'vs',sum(1 for o in out if o[1+s]&3))
for l in (0,13,14,15): assert treat(l)[0]==[]
for o in out:
    q=bwry.decode(o[17:552]); fr=q.frames(); assert len(set(fr))==1 and fr[0]<=31 and all(b.terminated() for b in q.blocks)
    assert all(b.segments()[-1][0]=='0' for b in q.blocks) and all(x=='0' for x,_ in q.blocks[0].segments()+q.blocks[5].segments())
    assert not any(x=='L' for b in q.blocks for x,_ in b.segments())
print('passes',nref,'reference +',len(S),'short =',len(out),'; bytes',len(pul))
# ---- the card (upright). ink: 0 black 1 white 2 yellow 3 red
ink=np.ones((300,400),int); lev=np.zeros((300,400),int); shade=np.zeros((300,400),int)
base={1:0,2:32,3:48}; dose=[3,6,9,12]
cells=[[(k,j+1,base[k]+dose[j]) for j in range(4)] for k in (1,2,3)]+[[(3,5,20),(3,6,24),None,None]]
for r,row in enumerate(cells):
    for c,cell in enumerate(row):
        y,x=r*75,c*100; ys=slice(y+14,y+71)
        halves=(slice(x+4,x+50),slice(x+50,x+96))
        if cell:
            k,l,sh=cell
            for h,q in zip(halves,(l,l+6)): ink[ys,h]=k; lev[ys,h]=q; shade[ys,h]=sh
        else:
            for h,(k,sh) in zip(halves,(((0,15),(1,0)) if c==2 else ((2,32),(3,16)))): ink[ys,h]=k; shade[ys,h]=sh
im=Image.new('1',(400,300),0); d=ImageDraw.Draw(im); d.fontmode='1'
for i in range(16): d.text((i%4*100+5,i//4*75+1),str(i+1),fill=1,font_size=12)
t=np.array(im); ink[t]=0; lev[t]=0; shade[t]=15
b=((ink^1)<<6|1<<4|lev).astype(np.uint8)          # field ink=1 -> direction 0; starts as 1 ^ change
assert ((((b>>4)&3)^(b>>6))==ink).all() and ((b&15)==lev).all() and set(np.unique(lev))==set(range(13))
data=b[::-1].tobytes(); assert len(data)==picpak.DOTS
open(T+'/short_S.dots','wb').write(data); img=picpak.program(data,'S'); assert len(img)==262400
encode.preview(shade.astype(np.uint8),'A').save(T+'/short_card_preview.png'); np.save(T+'/short_card_shade.npy',shade)
print('dots sha',hashlib.sha256(data).hexdigest(),'\npulses sha',hashlib.sha256(pul).hexdigest())
