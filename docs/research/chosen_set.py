"""Offline: with the nine pulses fixed, finds the best 12 (ink, pulse) shades by swapping until nothing helps, and tests that exact list."""
import os,sys; T=os.path.dirname(os.path.abspath(__file__)); exec(open(T+'/choose_set_free.py').read().split("if __name__=='__main__'")[0])
SET=('E0','S6','S11','C long','C rest','C4','E60 8','A60 10','A split'); pool_=poolof(SET); inks=[k for k in pool_ if k[0]=='ink']; cand=[k for k in pool_ if k[0]!='ink']
apart=lambda ks:all(np.linalg.norm(pool_[a]-pool_[b])>=APART for a,b in it.combinations(ks,2)); val=lambda ks:score(errs([pool_[k] for k in inks+ks],steps=200))
def climb(start):
    cur=[]; 
    for k in start+cand:
        if len(cur)<12 and k not in cur and apart(inks+cur+[k]): cur.append(k)
    c=val(cur)
    while True:
        o=[(val(q),q) for i in range(len(cur)) for k in cand if k not in cur for q in [cur[:i]+[k]+cur[i+1:]] if apart(inks+q)]; m=min(o,key=lambda z:z[0],default=(9,None))
        if m[0]>=c-1e-4: return c,cur
        c,cur=m
res=[climb(s) for s in ([(3,'C rest'),(3,'C4'),(2,'A60 10')],list(reversed(cand)))]; print('from two starts:',[(round(c,4),len(k)) for c,k in res],'same set:',set(res[0][1])==set(res[1][1])); c,cur=min(res,key=lambda z:z[0])
cur=sorted(cur,key=lambda k:(k[0],-pool_[k][0])); r0=errs([al[b] for b in base],steps=200); e=errs([pool_[k] for k in inks+cur],steps=200); print('score',round(c,3)); print({k:(round(r0[k],1),round(e[k],1)) for k in W})
use=mix(np.array([pool_[k] for k in inks+cur]),allw,grain=.02,steps=200)[1].mean(0); [print('  ','KWYR'[k[1]]+' ink' if k[0]=='ink' else 'KWYR'[k[0]]+' '+k[1],np.round(pool_[k]).astype(int).tolist(),round(float(u)*100,1),'%') for k,u in zip(inks+cur,use)]
r=np.random.default_rng(7); v=[]
for _ in range(40):
    j={}; J=lambda k,c:c if k[0]=='ink' else c+j.setdefault(k,r.normal(0,(7.6 if k[1] in new else 5)/np.sqrt(3),3)); o=lambda q:al[q] if q[0]=='ink' else J((q[0],('O' if q[1] else 'S')+str(q[2])),al[q])
    v.append(score(errs([J(k,pool_[k]) for k in inks+cur]))/score(errs([o(q) for q in base])))
print('40 draws with measuring errors: mean',round(float(np.mean(v)),3),'worst',round(max(v),3),'better than before in',f'{np.mean(np.array(v)<1):.0%}')
h=lambda c,k:c+(true[k[0]]-c)*.5; print('reds half as different:',round(score(errs([h(pool_[k],k) if k[0]==3 else pool_[k] for k in inks+cur],steps=200)),3))
PULSE={'E0':'K4 W4','S6':'W6 K6','S11':'W11 K11',**{nm[t][0]:nm[t][1] for t in nm}}; P0={'S2':'W2 K2'}
json.dump([dict(ink=NAME[k[1]] if k[0]=='ink' else NAME[k[0]],pulse=None if k[0]=='ink' else PULSE[k[1]],lab=np.round(pool_[k],1).tolist()) for k in inks+cur],open(T+'/palette_v1_A.json','w'),indent=0)
