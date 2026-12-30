"""Offline: which colours widen what the panel can show? Mixtures of the four inks are free already (dots), so only a colour outside
their mixtures adds range. Per photo: how much of the error is range, and how much one new colour, or purer inks, would win."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']; sys.argv=['x','paperboi','horse']+sys.argv[1:]
import numpy as np, encode
src=open(T+'/more_colour.py').read(); exec(src[:src.index('def search(')])
def refl(L): return encode.without_glass(encode.n_from_lab(np.atleast_2d(L)))
def err(pal,want): return mix(np.array(pal),want,grain=0,steps=400)[0]
inks=[INK['ink',i] for i in range(4)]
if sys.argv[3]=='outside':
    al={('short',)+k:v for k,v in M.items()}; al.update({('paperboi',int(i)):lab0[i] for i in range(64)})
    e=err(inks,np.array(list(al.values()))); o=sorted(zip(e,al),key=lambda z:-z[0])
    print('furthest outside mixtures of the four inks (dE):')
    for d,k in o[:16]: print('  ',k,al[k].round(1),round(float(d),1))
    print('PAPERBOI mean by ladder',[round(float(np.mean([d for d,k in o if k[0]=='paperboi' and k[1]//16==j])),1) for j in range(4)],'short: white',round(float(np.mean([d for d,k in o if k[:3]==('short',1,0)])),1),'yellow',round(float(np.mean([d for d,k in o if k[:3]==('short',2,0)])),1),'red',round(float(np.mean([d for d,k in o if k[:3]==('short',3,0)])),1),'orange',round(float(np.mean([d for d,k in o if k[:3]==('short',3,1)])),1))
else:
    pic=sys.argv[3]; want=sample([pic],260); base=[tuple(q['shade']) for q in json.load(open(T+'/photo16_A.json'))]; al=shades(D0,D1); P16=[al[n] for n in base]
    f=lambda p:round(float(err(p,want).mean()),2); r=dict(four=f(inks),now16=f(P16),paperboi64=f(list(lab0)+[INK['ink',0]]))
    print(pic,r,'wanted Lab mean',want.mean(0).round(1),'chroma 95%',round(float(np.percentile(np.hypot(want[:,1],want[:,2]),95)),1))
    new={'olive 36,3,36':(36,3,36),'olive dark 24,1,20':(24,1,20),'greener yellow 53,6,62':(53,6,62),'green-grey 40,-8,15':(40,-8,15),'cream 60,3,22':(60,3,22),'pink 42,24,8':(42,24,8),'salmon 45,25,28':(45,25,28),
         'bright red 27,40,28':(27,40,28),'deep red 22,38,26':(22,38,26),'bright orange 45,32,52':(45,32,52),'blue-grey 35,-3,-12':(35,-3,-12),'neutral grey 40,0,0':(40,0,0),'brown 25,12,18':(25,12,18)}
    g=sorted(((r['now16']-f(P16+[np.array(v,float)]),k) for k,v in new.items()),reverse=True); print('   win of one extra colour:',', '.join(f'{k}: {d:.2f}' for d,k in g[:7]))
    def purer(L,dl,c): return np.array([L[0]+dl,L[1]*c,L[2]*c])
    pur={'white +3 L':(1,3,1),'black -3 L':(0,-3,1),'yellow 15% more chroma':(2,0,1.15),'red 25% more chroma':(3,0,1.25)}
    for k,(i,dl,c) in pur.items():
        q=[x.copy() for x in P16]; j=base.index(('ink',i)); q[j]=purer(q[j],dl,c); print('   purer ink,',k,': win',round(r['now16']-f(q),2))
