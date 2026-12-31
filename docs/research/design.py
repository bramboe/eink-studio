# Search for a short pulse series for the 16-shade photo mode, and check its charge.
# Offline only: nothing here talks to a frame. Results: docs/Photo mode with 16 shades.md
# Usage: python design.py FOLDER A|B, with numpy. FOLDER holds, downloaded by hand:
#   pkg/epdlut/  tools/epdlut from github.com/jonasniesner/epaper-lut-research (MIT)
#   pb/          pulses_A.bin, pulses_B.bin and frames/*.npz as frames_A.npz, frames_B.npz from github.com/tjp/paperboi (MIT)
#   mine/        the tables found are written here
import sys, itertools as it, numpy as np
S,name=sys.argv[1:3]; sys.path.insert(0,S+'/pkg')
from epdlut import bwry, lint
CH={'A':[15,0,32,16,2,4,5,7,10,27,22,19,37,40,43,60],'B':[15,0,32,16,1,2,3,6,10,27,22,19,35,38,42,60]}[name]
def de00(a,b):
    a=a[:,None];b=b[None]; C=(np.hypot(a[...,1],a[...,2])+np.hypot(b[...,1],b[...,2]))/2
    G=.5*(1-np.sqrt(C**7/(C**7+25**7))); a1=a[...,1]*(1+G);b1=b[...,1]*(1+G)
    c1=np.hypot(a1,a[...,2]);c2=np.hypot(b1,b[...,2]);h1=np.degrees(np.arctan2(a[...,2],a1))%360;h2=np.degrees(np.arctan2(b[...,2],b1))%360
    dL=b[...,0]-a[...,0];dC=c2-c1;dh=(h2-h1+180)%360-180;dH=2*np.sqrt(c1*c2)*np.sin(np.radians(dh/2))
    L=(a[...,0]+b[...,0])/2;Cm=(c1+c2)/2;hm=np.where(abs(h1-h2)>180,(h1+h2+360)/2,(h1+h2)/2)%360
    T=1-.17*np.cos(np.radians(hm-30))+.24*np.cos(np.radians(2*hm))+.32*np.cos(np.radians(3*hm+6))-.2*np.cos(np.radians(4*hm-63))
    Sl=1+.015*(L-50)**2/np.sqrt(20+(L-50)**2);Sc=1+.045*Cm;Sh=1+.015*Cm*T
    R=-2*np.sqrt(Cm**7/(Cm**7+25**7))*np.sin(np.radians(60*np.exp(-((hm-275)/25)**2)))
    return np.sqrt((dL/Sl)**2+(dC/Sc)**2+(dH/Sh)**2+R*dC/Sc*dH/Sh)
lab=np.load(f'{S}/pb/frames_{name}.npz')['lab']/100
D=de00(lab,lab)
assert abs(de00(np.array([[50,2.6772,-79.7751]]),np.array([[50,0,-82.7485]]))[0,0]-2.0425)<1e-3
def score(p):
    p=list(p); m=D[:,p].min(1); q=D[np.ix_(p,p)]+99*np.eye(len(p)); g=sorted(lab[[x for x in p if x<16],0])
    return dict(mean=round(m.mean(),2),worst=round(m.max(),1),minpair=round(q.min(),1),grey_gap=round(max(np.diff(g)),1),n=len(p))
def shades(d0,d1): return [0,15,16,32]+[b+l for b in (0,32,48) for l in d0]+[16+l for l in d1]
def trim(p):   # keep the native inks; black ink stands in as grey 15
    p=list(dict.fromkeys(p))
    while len(p)>16:
        best=min((x for x in p if x not in(0,15,16,32)),key=lambda x:D[:,[y for y in p if y!=x]].min(1).mean()+.05*D[:,[y for y in p if y!=x]].min(1).max())
        p.remove(best)
    return p
print('##',name,'Chroma16 reference',score(CH),'four inks',score([0,15,16,32]))
raw=open(f'{S}/pb/pulses_{name}.bin','rb').read();P=[]
for i in range(raw[5]):
    p=raw[6+i*553:6+(i+1)*553];P.append((p[0],[x&3 for x in p[1:17]],bwry.decode(bytes(p[17:552]))))
def segs(d,l):
    return bwry.merge([s for a,lv,q in P if a==d for s in q.blocks[1+lv[l]].segments() if s[0]!='0'])
for passes in (2,3):
    k=3*passes; res=[]
    for n1 in range(1,min(4,k)):
        n0=k-n1
        if passes==3 and n0>6: continue
        d1s=list(it.combinations(range(2,16),n1)); M1=np.array([D[:,[16+l for l in d]].min(1) for d in d1s])
        for d0 in it.combinations(range(1,16),n0):
            b=D[:,shades(d0,())].min(1); m=np.minimum(M1,b); c=m.mean(1)+.05*m.max(1)
            j=int(c.argmin()); res.append((c[j],d0,d1s[j]))
    res.sort(); done=[]
    for _,d0,d1 in res[:150]:
        p=trim(shades(d0,d1)); s=score(p); done.append((s['mean']+.05*s['worst'],d0,d1,p,s))
    done.sort(key=lambda x:x[0]); _,d0,d1,p,s=done[0]
    print(passes,'extra passes: dir0',d0,'dir1',d1,s); print('  shades',sorted(p))
    tr=sorted([(sum(n for _,n in segs(0,l)),0,l) for l in d0]+[(sum(n for _,n in segs(1,l)),1,l) for l in d1])
    tot=0
    for i in range(passes):
        g=tr[3*i:3*i+3]; T=g[-1][0]
        e=bwry.build(bytes([0,0x2c,0x78,0x14,0x2c,0,7]),{c+2:[('0',T-n)]*(T>n)+segs(d,l) for c,(n,d,l) in enumerate(g)})
        r=lint.lint_bwry(e); f=bwry.decode(e).duration_frames(); tot+=f
        print('  pass',i+1,[(d,l,segs(d,l)) for _,d,l in g],'frames',f,'lint',r['pass'],r['fail'],r['info'][0])
        open(f'{S}/mine/short_{name}_{passes}p_{i+1}.bin','wb').write(e)
    print('  drive s',round(tot*8.38e-3,2))
