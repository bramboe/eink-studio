# PAPERBOI's pulses: charge per shade, next to the measured colours.
# Offline only: nothing here talks to a frame. Results: docs/Photo mode with 16 shades.md
# Usage: python charge_colour.py FOLDER, with numpy. FOLDER holds, downloaded by hand:
#   pkg/epdlut/  tools/epdlut from github.com/jonasniesner/epaper-lut-research (MIT)
#   pb/          pulses_A.bin, pulses_B.bin and frames/*.npz as frames_A.npz, frames_B.npz from github.com/tjp/paperboi (MIT)
import sys
S=sys.argv[1]; sys.path.insert(0,S+'/pkg')
from epdlut import bwry
V={'K':15.0,'W':-15.0,'L':bwry.rail_v(0x2C),'0':0.0}  # PWR 07 00 2C 14 78 2C: L on 0x2C, Mode 0
print('L rail V',round(V['L'],2))
try:
    import numpy as np
except ImportError: np=None
for name in 'AB':
    d=open(f'{S}/pb/pulses_{name}.bin','rb').read(); P=[]
    for i in range(d[5]):
        p=d[6+i*553:6+(i+1)*553]; q=bwry.decode(bytes(p[17:552]))
        P.append((p[0],[x&3 for x in p[1:17]],q,all((not b) or b[4].segments()[-1][0]=='0' for b in [q.blocks])))
    print('##',name,'active frames total',sum(p[2].duration_frames() for p in P),'drive s',round(sum(p[2].duration_frames() for p in P)*8.38e-3,2))
    for dr in (0,1):
        out=[]
        for lv in range(16):
            run=peak=first=0.0; n1=n2=0
            for a,l,q,_ in P:
                if a!=dr: continue
                for s,c in q.blocks[1+l[lv]].segments():
                    run+=V[s]*c; peak=max(peak,abs(run))
                    if s!='0':
                        if first==0: first=s
                        if s==first: n1+=c
                        else: n2+=c
            out.append((lv,first,n1,n2,round(run,1),round(peak)))
        print('dir',dr,'(level, first, frames out, frames back, net V*fr, peak V*fr)');print(out)
        print(' worst single-table net',max(abs(sum(V[s]*c for s,c in q.blocks[k].segments())) for a,l,q,_ in P if a==dr for k in range(1,5)))
    if np is not None:
        z=np.load(f'{S}/pb/frames_{name}.npz'); lab=z['lab']/100
        for nm,r in (('white>dark',0),('red>orange',16),('yellow>olive',32),('red>dark',48)):
            print(nm,[tuple(round(float(x),1) for x in lab[r+i]) for i in range(16)])
