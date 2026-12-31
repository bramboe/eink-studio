"""Offline: replays the frame's loop (oneshot.c send_dots) on the final image and compares every patch with what it should get."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src',T+'/../pkg']
import numpy as np, picpak
from epdlut import bwry
img=picpak.program(open(T+'/measure_S.dots','rb').read(),'M'); at=img.find(picpak.MAGIC)+len(picpak.MAGIC)
pul=img[at+4:at+12004]; D=np.frombuffer(img[at+12004:at+132004],np.uint8).reshape(300,400)[::-1]
assert pul[:4]==b'PS1\0' and pul[4]==7 and pul[5]<=(12000-6)//553
ink=(D>>4)&3; start=ink^(D>>6); lv=D&15; dr=((ink==0)|(ink==3)).astype(int)
tot=np.zeros(D.shape); mx=0; fr=0; hist={}; N=pul[5]
key=np.unique(D); acc={k:[] for k in key}
for i in range(N):
    p=pul[6+i*553:6+(i+1)*553]; v=np.where(dr==p[0],np.frombuffer(p[1:17],np.uint8)[lv]&3,0); q=bwry.decode(p[17:552]); fr+=q.duration_frames()
    assert all(b.segments()[-1][0]=='0' for b in q.blocks) and not any(x=='L' for b in q.blocks for x,_ in b.segments())
    assert all(x=='0' for x,_ in q.blocks[0].segments()+q.blocks[1].segments()+q.blocks[5].segments())
    segs=[[s for s in q.blocks[1+k].segments() if s[0]!='0'] for k in range(4)]
    net=np.array([sum({'K':15,'W':-15}[a]*c for a,c in s) for s in segs]); peak=[]
    for s in segs:
        run=[0]
        for a,c in s: run.append(run[-1]+{'K':15,'W':-15}[a]*c)
        peak.append(run)
    for k in range(4):
        m=v==k
        if m.any(): mx=max(mx,max(abs(tot[m]+r).max() for r in peak[k]))
    tot+=net[v]
    if i>=N-5: assert (net==0).all(); print('short pass',i+1,'frames',q.duration_frames(),segs[1:])
    for k in key: acc[k]+=segs[v[D==k][0]]
assert (tot==0).all(); print('all 120000 dots net 0 | most open at any moment',mx,'V x frames | drive s',round(fr*8.38e-3,2),'| passes',N)
raw=picpak.read('firmware','pulses_A.bin')
def pb(d,l):
    s=[]
    for i in range(raw[5]):
        p=raw[6+i*553:6+(i+1)*553]; c=p[1+l]&3 if p[0]==d else 0
        s+=[x for x in bwry.decode(p[17:552]).blocks[1+c].segments() if x[0]!='0'] if c else []
    return bwry.merge(s)
for q in json.load(open(T+'/measure_card.json')):
    x,y,w,h=q['box']; c=D[y:y+h,x:x+w]; assert len(set(c.ravel()))==1 and (start[y:y+h,x:x+w]==q['ink']).all(); g=bwry.merge(acc[c[0,0]])
    if q['kind']=='short': want=[('W',q['n']),('K',q['n'])] if q['dir']==0 else [('K',q['n']),('W',q['n'])]
    elif q['kind']=='ink': want=[]
    else: want=pb(1 if 16<=q['shade']<32 else 0,q['shade']%16)
    assert [tuple(s) for s in g]==[tuple(s) for s in want],(q,g,want)
print('all 70 patches get the ink and pulses meant for them')
