"""Offline: a card to measure the short pulses (push and return in one pass, no rest), kind A.
70 numbered patches in shuffled places: 33 short ones, 14 PAPERBOI shades and the four inks to calibrate the scan, 19 repeats.
Needs PAPERBOI in ./src and epdlut in ../pkg. Writes measure_S.dots, src/firmware/pulses_M.bin, measure_card.json, a preview."""
import os,sys,json,hashlib,random
T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src',T+'/../pkg']
import numpy as np, encode, picpak
from epdlut import bwry, lint
from PIL import Image,ImageDraw
raw=picpak.read('firmware','pulses_A.bin'); PASS=553
P=[raw[6+i*PASS:6+(i+1)*PASS] for i in range(raw[5])]
GROUPS=[(0,(1,2,3)),(0,(4,6,8)),(0,(11,15,20)),(1,(2,4,6)),(1,(8,11,15))]      # direction, frames each way
REF={1:(0,3),2:(0,6),3:(0,9),4:(0,12),5:(1,4),6:(1,8)}                          # level -> PAPERBOI's direction, level
out=[]
for p in P:                                       # reference: dots in the program's direction 1
    lv=[0]*16
    for l,(d,pl) in REF.items():
        if d==p[0]: lv[l]=p[1+pl]&3
    if any(lv): out.append(bytes([1]+lv)+p[17:])
nref=len(out); LEVEL={}
for g,(d,ns) in enumerate(GROUPS):                # short: dots in the program's direction 0
    a,b=('W','K') if d==0 else ('K','W'); top=2*max(ns); lv=[0]*16
    for c,n in enumerate(ns): LEVEL[d,n]=3*g+c+1; lv[3*g+c+1]=c+1
    e=bwry.build(bytes([0,0x2c,0x78,0x14,0x2c,0,7]),{c+2:([('0',top-2*n)] if top>2*n else [])+[(a,n),(b,n)] for c,n in enumerate(ns)})
    r=lint.lint_bwry(e); assert r['pass'],r; out.append(bytes([0]+lv)+e+b'\xff')
pul=raw[:5]+bytes([len(out)])+b''.join(out); assert all(len(o)==PASS for o in out) and len(pul)<=picpak.PULSE_ROOM
open(T+'/src/firmware/pulses_M.bin','wb').write(pul)
W,Y,R=1,2,3
patches=[dict(kind='short',ink=k,dir=0,n=n) for k in (W,Y,R) for n in (1,2,3,4,6,8,11,15,20)]+[dict(kind='short',ink=R,dir=1,n=n) for n in (2,4,6,8,11,15)]
base={W:0,Y:32,R:48}
patches+=[dict(kind='ref',ink=k,level=j+1,shade=base[k]+s) for k in (W,Y,R) for j,s in enumerate((3,6,9,12))]+[dict(kind='ref',ink=R,level=5,shade=20),dict(kind='ref',ink=R,level=6,shade=24)]
INK=[dict(kind='ink',ink=k,shade=s) for k,s in ((0,15),(W,0),(Y,32),(R,16))]; patches+=INK
patches+=[dict(kind='short',ink=k,dir=d,n=n) for k,d,ns in ((W,0,(1,2,3,4,6)),(Y,0,(3,6,11)),(R,0,(3,8)),(R,1,(4,8))) for n in ns]+[INK[0]]*2+[INK[1]]*3+[INK[2],INK[3]]
assert len(patches)==70; random.Random(3).shuffle(patches)
ink=np.ones((300,400),int); lev=np.zeros((300,400),int); fdir=np.zeros((300,400),int); view=np.zeros((300,400),np.uint8); lab=[]
PL={0:{1:1,2:2,3:3,4:4,6:6,8:8,11:10,15:12,20:14},1:{2:2,4:4,6:6,8:8,11:11,15:13}}   # the PAPERBOI shade with the same length, for the preview
for i,p in enumerate(patches):
    x,y=15+i%10*37,10+i//10*40+11; s=(slice(y,y+27),slice(x,x+33)); p=patches[i]=dict(p,box=[x,y,33,27],nr=i+1)
    ink[s]=p['ink']
    if p['kind']=='short': lev[s]=LEVEL[p['dir'],p['n']]; p['like']=(16 if p['dir'] else base[p['ink']])+PL[p['dir']][p['n']]
    if p['kind']=='ref': lev[s]=p['level']; fdir[s]=1
    view[s]=p.get('shade',p.get('like',0)); lab.append((x,y-11,str(i+1)))
im=Image.new('1',(400,300),0); d=ImageDraw.Draw(im); d.fontmode='1'
for x,y,t in lab: d.text((x,y),t,fill=1,font_size=10)
t=np.array(im); assert not lev[t].any(); ink[t]=0; view[t]=15
field=np.where(fdir==1,0,1)                       # ink field 0 -> direction 1, ink field 1 -> direction 0
b=((ink^field)<<6|field<<4|lev).astype(np.uint8); data=b[::-1].tobytes(); assert len(data)==picpak.DOTS
open(T+'/measure_S.dots','wb').write(data); assert len(picpak.program(data,'M'))==262400
json.dump(patches,open(T+'/measure_card.json','w')); np.save(T+'/measure_view.npy',view)
encode.preview(view,'A').save(T+'/measure_card_preview.png')
print('passes',nref,'+',len(GROUPS),'=',len(out),'bytes',len(pul))
print(hashlib.sha256(data).hexdigest()[:16],hashlib.sha256(pul).hexdigest()[:16])
