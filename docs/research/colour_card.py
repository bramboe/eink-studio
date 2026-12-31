"""Offline: a card with 96 patches that looks for colours OUTSIDE the mixtures of the four inks, kind A. 24 treatments, one pass each.
 A  towards white, rest, back to black   (rest 0, 15, 60 or 120 frames, or split in bursts): olive and green-grey
 E  towards black first, rest, then white (whole or in single frames with rests, as the maker draws yellow): a greener yellow
 C  short strong white, then long weak black (7.3 V, as the maker draws red): a purer red
Every treatment is balanced by itself. Writes colour2_S.dots, pulses_C.bin, colour2_card.json, a preview, and replays the result."""
import os,sys,json,hashlib,random
T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src',T+'/../pkg']
import numpy as np, encode, picpak
from epdlut import bwry, lint
from PIL import Image,ImageDraw
raw=picpak.read('firmware','pulses_A.bin'); PASS=553; VL=bwry.rail_v(0x2c); VOLT={'K':15,'W':-15,'0':0,'L':VL}
P=[raw[6+i*PASS:6+(i+1)*PASS] for i in range(raw[5])]
def s(t):                                                             # 'W6 60 K6' -> segments, a bare number is rest, (..)x4 repeats
    out=[]
    for part in t.replace('(','|(').split('|'):
        n=1
        if part.startswith('('): body,rest=part[1:].split(')'); w=rest.split(); n=int(w[0][1:]); tail=' '.join(w[1:])
        else: body,tail=part,''
        for _ in range(n): out+=[(x[0],int(x[1:])) if x[0] in 'WKL' else ('0',int(x)) for x in body.split()]
        out+=[(x[0],int(x[1:])) if x[0] in 'WKL' else ('0',int(x)) for x in tail.split()]
    while out[-1][0]=='0': out.pop()
    return bwry.merge(out)
K,W,Y,R=0,1,2,3
#      name   pulses                on these inks
TREAT=[('A0','W6 K6',[Y,W,R]),('A15','W6 15 K6',[Y,W]),('A60','W6 60 K6',[Y,W,R,K]),('A120','W6 120 K6',[Y,W]),('A60 4','W4 60 K4',[Y,W]),('A60 10','W10 60 K10',[Y,W,R]),
 ('A60 2','W2 60 K2',[Y,W]),('A split','W3 24 W3 24 K3 24 K3',[Y,W,R]),('A twice','(W2 60 K2 60)x2',[Y,W]),
 ('E0','K4 W4',[Y,W,R,K]),('E60','K4 60 W4',[Y,W,R,K]),('E24','K4 24 W4',[Y]),('E60 2','K2 60 W2',[Y,W]),('E60 8','K8 60 W8',[Y,W,K]),
 ('E back split','K4 (24 W1)x4',[Y,W,R,K]),('E push split','(K1 24)x4 W4',[Y,R]),('E split 2','K2 (24 W1)x2',[Y,W]),
 ('C1','W4 L8',[R,Y,W]),('C2','(W4 L8)x2',[R,Y]),('C4','(W4 L8)x4',[R,Y,W,K]),('C long','W8 L16',[R,Y,W]),('C longer','W12 L24',[R,Y,W,K]),('C rest','W4 24 L8',[R,Y]),('C turned','L8 W4',[R,Y,W])]
SEG=[s(t) for _,t,_ in TREAT]; ln=lambda q:sum(n for _,n in q); net=lambda q:sum(VOLT[a]*n for a,n in q); assert len(TREAT)==24 and all(abs(net(q))<=5.5 for q in SEG)
REF={1:(0,3),2:(0,6),3:(0,9),4:(1,4),5:(1,8)}; out=[]
for p in P:                                                          # PAPERBOI's own passes, for shades we know: program direction 1
    lv=[0]*16
    for l,(d,pl) in REF.items():
        if d==p[0]: lv[l]=p[1+pl]&3
    if any(lv): out.append(bytes([1]+lv)+p[17:])
nref=len(out); order=sorted(range(24),key=lambda i:ln(SEG[i])); WHERE={}; new=[]   # like lengths together, so no pass is longer than needed
for g in range(8):
    ids=order[3*g:3*g+3]; d=0 if g%8<5 else 1; first=1+3*g if d==0 else 6+3*(g-5); lv=[0]*16; top=max(ln(SEG[i]) for i in ids)
    for c,i in enumerate(ids): lv[first+c]=c+1; WHERE[i]=(d,first+c)
    e=bwry.build(bytes([0,0x2c,0x78,0x14,0x2c,0,7]),{c+2:([('0',top-ln(SEG[i]))] if top>ln(SEG[i]) else [])+SEG[i] for c,i in enumerate(ids)})
    r=lint.lint_bwry(e); assert r['pass'],r; new.append(bytes([d]+lv)+e+b'\xff')
out+=new; pul=raw[:5]+bytes([len(out)])+b''.join(out); assert all(len(o)==PASS for o in out) and len(pul)<=picpak.PULSE_ROOM and len(out)<=21
open(T+'/src/firmware/pulses_C.bin','wb').write(pul)
t=lambda i,k:dict(kind='test',ink=k,t=i,name=TREAT[i][0],pulses=TREAT[i][1]); nr={n:i for i,(n,_,_) in enumerate(TREAT)}; base={W:0,Y:32,R:48}
patches=[t(i,k) for i,(_,_,ks) in enumerate(TREAT) for k in ks]
patches+=[dict(kind='ref',ink=k,level=j+1,shade=base[k]+q) for k in (W,Y,R) for j,q in enumerate((3,6,9))]+[dict(kind='ref',ink=R,level=4,shade=20),dict(kind='ref',ink=R,level=5,shade=24)]
patches+=[dict(kind='ink',ink=k,shade=q) for k,q in ((K,15),(W,0),(Y,32),(R,16))]*3
again=[('A60',Y),('E back split',Y),('C4',R),('A60',W),('A0',Y),('E60',Y),('C longer',R),('A60 10',Y),('A split',Y),('C2',R),('A120',W),('A0',W)]; n0=len(patches)
patches+=[t(nr[a],k) for a,k in again][:96-n0]; print('patches',len(patches),'repeats',len(patches)-n0); assert len(patches)==96; random.Random(5).shuffle(patches)
ink=np.ones((300,400),int); lev=np.zeros((300,400),int); fdir=np.zeros((300,400),int); view=np.zeros((300,400),np.uint8); lab=[]; guess={W:6,Y:38,R:54,K:15}
for i,p in enumerate(patches):
    x,y=14+i%12*31,8+i//12*36+10; q=(slice(y,y+24),slice(x,x+27)); p=patches[i]=dict(p,box=[x,y,27,24],nr=i+1); ink[q]=p['ink']; lev[q]=p.get('level',0)
    if p['kind']=='ref': fdir[q]=1
    if p['kind']=='test': fdir[q],lev[q]=WHERE[p['t']]
    view[q]=p.get('shade',guess[p['ink']]); lab.append((x,y-10,str(i+1)))
im=Image.new('1',(400,300),0); d=ImageDraw.Draw(im); d.fontmode='1'
for x,y,n in lab: d.text((x,y),n,fill=1,font_size=9)
m=np.array(im); assert not lev[m].any(); ink[m]=0; view[m]=15
field=np.where(fdir==1,0,1); data=((ink^field)<<6|field<<4|lev).astype(np.uint8)[::-1].tobytes(); assert len(data)==picpak.DOTS
open(T+'/colour2_S.dots','wb').write(data); json.dump(patches,open(T+'/colour2_card.json','w')); encode.preview(view,'A').save(T+'/colour2_preview.png')
def trim(g):
    g=list(g)
    while g and g[0][0]=='0': g.pop(0)
    while g and g[-1][0]=='0': g.pop()
    return g
# ---- replay from the final image, as the frame does it
img=picpak.program(data,'C'); assert len(img)==262400; at=img.find(picpak.MAGIC)+len(picpak.MAGIC); pp=img[at+4:at+12004]; D=np.frombuffer(img[at+12004:at+132004],np.uint8).reshape(300,400)[::-1]
f=(D>>4)&3; dr=((f==0)|(f==3)).astype(int); tot=np.zeros(D.shape); mx=0; keys=np.unique(D); acc={k:[] for k in keys}; ms=0
for i in range(pp[5]):
    p=pp[6+i*553:6+(i+1)*553]; q=bwry.decode(p[17:552]); segs=[q.blocks[1+k].segments() for k in range(4)]; v=np.where(dr==p[0],np.frombuffer(p[1:17],np.uint8)[D&15]&3,0)
    assert all(x=='0' for x,_ in segs[0]+q.blocks[0].segments()+q.blocks[5].segments()) and all(g[-1][0]=='0' for g in segs) and (i>=nref or not any(x=='L' for g in segs for x,_ in g))
    for k in range(4):
        h=v==k
        if h.any():
            c=0
            for a,n in segs[k]: c+=VOLT[a]*n; mx=max(mx,abs(tot[h]+c).max())
            tot[h]+=c
    for k in keys:
        g=trim(segs[v[D==k][0]])
        if g: acc[k].append(g)
    ms+=q.duration_frames()*8.38
    if i>=nref: print('new pass',i+1,'dir',p[0],'frames',q.duration_frames(),'ms',round(q.duration_frames()*8.38),[TREAT[j][0] for j in order[3*(i-nref):3*(i-nref)+3]])
print('net per treatment (V x frames):',{n:round(net(q),1) for (n,_,_),q in zip(TREAT,SEG) if abs(net(q))>1e-9}); print('largest net over all 120,000 dots',round(abs(tot).max(),1),'| most open',round(mx),'| passes',nref,'+',len(new),'| pulses',round(ms),'ms | bytes',len(pul))
for p in patches:
    x,y,w,h=p['box']; c=D[y:y+h,x:x+w]; assert len(set(c.ravel()))==1; k=c[0,0]; assert (k>>4&3)^(k>>6)==p['ink']
    if p['kind']=='test': assert acc[k]==[SEG[p['t']]],(p,acc[k])
    if p['kind']=='ink': assert acc[k]==[]
    if p['kind']=='ref':
        dd,pl=REF[p['level']]; assert acc[k]==[trim(bwry.decode(o[17:552]).blocks[1+(o[1+pl]&3)].segments()) for o in P if o[0]==dd and o[1+pl]&3]   # exactly PAPERBOI's own passes
print('every patch gets the ink and pulses meant for it'); print(hashlib.sha256(data).hexdigest()[:16],hashlib.sha256(pul).hexdigest()[:16])
