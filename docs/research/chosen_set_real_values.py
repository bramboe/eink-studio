"""Offline: same nine pulses, but with the shades as they look in drawn photos. Which 16 (ink, pulse) pairs are best now, and what do more than 16 bring? Usage: chosen_set_real_values.py N"""
import os,sys; N=int(sys.argv[1]) if len(sys.argv)>1 else 16; T=os.path.dirname(os.path.abspath(__file__)); exec(open(T+'/choose_set_free.py').read().split("if __name__=='__main__'")[0])
SET=('E0','S6','S11','C long','C rest','C4','E60 8','A60 10','A split'); P=poolof(SET); inks=[k for k in P if k[0]=='ink']; cand=[k for k in P if k[0]!='ink']
if N==0:
    for k in cand: print('KWYR'[k[0]],k[1],np.round(P[k]).astype(int))
    sys.exit()
USE={(1,'S6'):[35,0,-6],(1,'A split'):[41,-3,-5],(2,'A60 10'):[39,6,24],(0,'E0'):[30,1,1],(3,'S11'):[22,24,13],(2,'S11'):[34,12,25]}
for k,v in USE.items(): assert k in P,k; P[k]=np.array(v,float)
apart=lambda ks:all(np.linalg.norm(P[a]-P[b])>=APART for a,b in it.combinations(ks,2)); val=lambda ks:score(errs([P[k] for k in inks+ks],steps=120)); M=N-4
def climb(st):
    cur=[]
    for k in st+cand:
        if len(cur)<M and k not in cur and apart(inks+cur+[k]): cur.append(k)
    c=val(cur)
    while True:
        o=[(val(q),q) for i in range(len(cur)) for k in cand if k not in cur for q in [cur[:i]+[k]+cur[i+1:]] if apart(inks+q)]; m=min(o,key=lambda z:z[0],default=(9,None))
        if m[0]>=c-2e-4: return c,cur
        c,cur=m
now=[(0,'E0'),(0,'C4'),(0,'E60 8'),(1,'A split'),(1,'S6'),(2,'A split'),(2,'A60 10'),(2,'S11'),(3,'C4'),(3,'C rest'),(3,'C long'),(3,'S11')]
if N==16: print('now used, with the real values',round(val(now),3),{k:round(v,1) for k,v in errs([P[k] for k in inks+now],steps=120).items()})
c,cur=climb(now); print(N,'shades: best',round(c,3),{k:round(v,1) for k,v in errs([P[k] for k in inks+cur],steps=120).items()}); print('  out:',[('KWYR'[a],b) for a,b in now if (a,b) not in cur],'in:',[('KWYR'[a],b,np.round(P[a,b]).astype(int).tolist()) for a,b in cur if (a,b) not in now],'count',len(cur)+4)
