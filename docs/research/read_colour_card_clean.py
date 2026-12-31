"""Measures only the patches of the colour card without haze (digits above and below stay black), and says how sure each number is."""
import os,sys,json; sys.argv=['x','paperboi','horse']; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']
exec(open(T+'/haze.py').read().split("def resid(")[0]); src=open(T+'/more_colour.py').read(); exec(src[:src.index('def search(')])
D=dig[:,1].reshape(8,12); below=np.vstack([D[1:],D[-1:]*1.2]); hz=np.maximum(D-.03,0)+0; haze=np.maximum(np.where(np.arange(8)[:,None]>=4,(D+below)/2,0)-.005,0).ravel(); ok=haze<.025; ok[89:95]=False                    # the bottom row: the plain red and yellow ink there have 5 times too much blue
print('left out because of haze:',[card[i]['nr'] for i in range(96) if not ok[i]])
kn=np.array([i for i in known if ok[i]]); u=haze[:,None]; v=np.maximum(px*(1+u)-u,1e-3)
def curve(k,q,g): p=v**g; w=1/np.cbrt(n[q][:,1:2])**2; F=p[k]*w; M=M0+np.linalg.solve(F.T@F+3e-3*np.eye(3),F.T@((n[q]-p[k]@M0)*w)); return encode.lab_from_n(np.maximum(p@M,3e-4))
def affine(k,q,g): L=curve(k,q,1.) if g is None else encode.lab_from_n(np.maximum(v**g@M0,3e-4)); G=lambda z:np.concatenate([np.ones((len(z),1)),(z-[45,5,15])/30],1); return L+G(L)@np.linalg.solve(G(L[k]).T@G(L[k])+np.diag([.1,1,1,1]),G(L[k]).T@(lab0[q]-L[k]))
def soft25(L,k,q,s): kk=lambda x,y:np.exp(-((x[:,None]-y[None])**2).sum(-1)/2/25**2); return L+kk(L,L[k])@np.linalg.solve(kk(L[k],L[k])+s*np.eye(len(k)),lab0[q]-L[k])
ways={(m.__name__,g,s):(lambda k,q,m=m,g=g,s=s:soft25(m(k,q,g),k,q,s)) for m in (curve,affine) for g in (.8,1.,1.2,1.4) for s in (.3,1.)}
def loo(w): return {int(s):(w(kn[sh[kn]!=s],sh[kn[sh[kn]!=s]])[kn[sh[kn]==s]].mean(0)-lab0[s]) for s in sorted(set(sh[kn]))}
sc=sorted((float(np.sqrt(np.mean([(e**2).sum() for e in loo(w).values()]))),k) for k,w in ways.items()); print('left-out error rms per way:',[(round(a,1),b) for a,b in sc[:4]],'...',round(sc[-1][0],1))
best=ways[sc[0][1]]; e=loo(best); print({s:(round(float(np.linalg.norm(x)),1),x.round(0).tolist()) for s,x in e.items()}); print('median',round(float(np.median([np.linalg.norm(x) for x in e.values()])),1))
allL=np.array([ways[k](kn,sh[kn]) for _,k in sc[:6]]); L=allL.mean(0); spread=np.linalg.norm(allL-L,axis=2).max(0)
print('pairs without haze:',[(card[i]['name'],round(float(np.linalg.norm(L[i]-L[j])),1)) for i,j in pairs if ok[i] and ok[j]])
NAME='black white yellow red'.split(); ink4=np.array([L[[i for i in kn if card[i]['kind']=='ink' and card[i]['ink']==k]].mean(0) for k in range(4)]); print('inks',dict(zip(NAME,ink4.round(1).tolist())))
C={k:L[[i for i in g if ok[i]]].mean(0) for k,g in group.items() if any(ok[i] for i in g)}; ks=list(C); o=mix(ink4,np.array([C[k] for k in ks]),grain=0,steps=600)[0]
nm={p['t']:(p['name'],p['pulses']) for p in card if p['kind']=='test'}; print('ink    treatment     pulses                 Lab                    outside  method spread')
for d,k in sorted(zip(o,ks),key=lambda z:(z[1][0],-z[0])): print(f"{NAME[k[0]]:6} {nm[k[1]][0]:13} {nm[k[1]][1]:22} {str(C[k].round(1)):22} {d:5.1f}   {max(spread[i] for i in group[k] if ok[i]):.1f}")
if __name__=='__main__': json.dump([dict(ink=k[0],name=nm[k[1]][0],pulses=nm[k[1]][1],lab=[round(float(x),1) for x in C[k]],outside=round(float(d),1)) for d,k in zip(o,ks)]+[dict(ink=i,name='ink',lab=ink4[i].round(1).tolist()) for i in range(4)],open(T+'/measured_colour_card_A.json','w'))
