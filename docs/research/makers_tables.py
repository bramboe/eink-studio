"""Decodes the maker's own 5 s and 10 s tables. Run in firmware/picpak/main, with Niesner's epdlut package on the Python path."""
import re
from epdlut import bwry
V=lambda c:round(2.975+.0991*c,1)
def show(name,b):
    q=bwry.decode(b); print('##',name,'header',b[:7].hex(' '),'volts: VSPL0',V(b[1]),'r2',V(b[2]),'r3',V(b[3]),'r4',V(b[4]),'frames',q.frames(),'term',[x.terminated() for x in q.blocks])
    m5=q.per_frame(5)
    for k in range(1,5):
        # levels with mode: w = W in mode 1 (weak white), W strong
        out=[]
        for i,lv in enumerate(q.per_frame(k)):
            m=m5[i] in('K','L') if i<len(m5) else False; s={'0':'.','K':'K','W':'w' if m else 'W','L':'l' if m else 'L'}[lv]
            if out and out[-1][0]==s: out[-1][1]+=1
            else: out.append([s,1])
        # fold repeats
        txt=[f'{a}{n}' for a,n in out]; r=[];i=0
        while i<len(txt):
            best=(1,1)
            for p in range(1,9):
                c=1
                while txt[i+c*p:i+(c+1)*p]==txt[i:i+p] and len(txt[i:i+p])==p: c+=1
                if c*p>best[0]*best[1] and c>1: best=(p,c)
            p,c=best; r.append(('('+' '.join(txt[i:i+p])+f')x{c}') if c>1 else txt[i]); i+=p*c
        print(' code',k-1,' '.join(r))
    print(' VCOM',q.blocks[0].segments()[:6],'| DC A',bwry.dc(b,'A'),'B',bwry.dc(b,'B'))
for n in ('5s','10s'):
    t=open(f'epd_lut_{n}.h').read(); t=re.sub(r'/\*.*?\*/|//[^\n]*','',t,flags=re.S)
    b=bytes(int(x,0) for x in re.findall(r'0x[0-9a-fA-F]{1,2}',t[t.index('{'):])); print(n,'trailer',b[528:].hex(' '))
    w=b[528:535]+bytes(b[r+48*c] for r in range(48) for c in range(11)); show(n,w[:535])
