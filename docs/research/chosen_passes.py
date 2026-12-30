"""Builds and checks the three extra passes of the new choice: table lint, charge, length. Draws nothing, writes nothing."""
import os,sys; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src',T+'/../pkg']
from epdlut import bwry,lint
VL=bwry.rail_v(0x2c); V={'K':15,'W':-15,'0':0,'L':VL}
A={'W6 K6':[('W',6),('K',6)],'K4 W4':[('K',4),('W',4)],'W11 K11':[('W',11),('K',11)],'W8 L16':[('W',8),('L',16)],'W3 24 W3 24 K3 24 K3':[('W',3),('0',24),('W',3),('0',24),('K',3),('0',24),('K',3)],'W4 24 L8':[('W',4),('0',24),('L',8)],
 '(W4 L8)x4':[('W',4),('L',8)]*4,'K8 60 W8':[('K',8),('0',60),('W',8)],'W10 60 K10':[('W',10),('0',60),('K',10)]}
tot=0
for g in (('K4 W4','W6 K6','W11 K11'),('W8 L16','W4 24 L8','(W4 L8)x4'),('K8 60 W8','W10 60 K10','W3 24 W3 24 K3 24 K3')):
    ln=lambda s:sum(n for _,n in s); top=max(ln(A[t]) for t in g); e=bwry.build(bytes([0,0x2c,0x78,0x14,0x2c,0,7]),{c+2:([('0',top-ln(A[t]))] if top>ln(A[t]) else [])+A[t] for c,t in enumerate(g)})
    r=lint.lint_bwry(e); assert r['pass'],r; tot+=top; print(g,'frames',top,'ms',round(top*8.38),'net V x frames',[round(sum(V[a]*n for a,n in A[t]),1) for t in g],'lint ok')
print('all three',tot,'frames',round(tot*8.38),'ms')
