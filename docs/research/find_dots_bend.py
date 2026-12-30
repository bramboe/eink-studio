"""Refines the match: finds the leftover shift per small block, then a smooth bend through all blocks. Repeats."""
import numpy as np, sys; from find_dots import *
p=np.load(T+'/align.npz')['p']; X0,Y0=xx+.5,yy+.5; dx=np.zeros((300,400)); dy=np.zeros((300,400)); u=(X0-200)/200; v=(Y0-150)/150; B=lambda u,v,n:np.stack([u**i*v**j for i in range(n+1) for j in range(n+1-i)],-1)
def loc(a,b):
    a=a-a.mean((0,1)); b=b-b.mean((0,1)); return float((a*b).sum()/np.sqrt((a*a).sum()*(b*b).sum()+1e-12))
w=np.array([.5,1,1.])
for rnd,(size,reach,step,s,deg) in enumerate(((50,4,1.,1.2,3),(40,2,.5,.8,4),(30,1.,.25,.5,5),(25,.75,.25,.4,6),(25,.5,.125,.4,6))):
    P=bl(lin,s*3.2); t=nz(bl(guess,s))*w; sh=np.arange(-reach,reach+1e-9,step); st={}
    for a in sh:
        for b in sh: st[a,b]=nz(sample(P,*place(p,X0+dx+a,Y0+dy+b)))*w
    pts=[]
    for y0 in range(0,300-size+1,size//2):
        for x0 in range(0,400-size+1,size//2):
            sl=np.s_[y0:y0+size,x0:x0+size]; c={k:loc(z[sl],t[sl]) for k,z in st.items()}; k=max(c,key=c.get); pts.append((x0+size/2,y0+size/2,k[0],k[1],c[k],c[k]-np.median(list(c.values()))))
    q=np.array(pts); W=np.clip(q[:,5],0,None)*np.clip(q[:,4],0,None); good=(abs(q[:,2])<reach)&(abs(q[:,3])<reach); W=W*np.where(good,1,.1); A=B((q[:,0]-200)/200,(q[:,1]-150)/150,deg); M=A.T@(A*W[:,None])+1e-3*np.eye(A.shape[1])
    f=[np.linalg.solve(M,A.T@(W*q[:,i])) for i in (2,3)]; dx+=B(u,v,deg)@f[0]; dy+=B(u,v,deg)@f[1]; z=nz(sample(P,*place(p,X0+dx,Y0+dy)))*w
    print('round',rnd,'blocks at the limit',int((~good).sum()),'of',len(q),'match',[[round(loc(z[y0:y0+100,x0:x0+100],t[y0:y0+100,x0:x0+100]),2) for x0 in range(0,400,100)] for y0 in range(0,300,100)],flush=True)
np.savez(T+'/align2.npz',p=p,dx=dx,dy=dy); X,Y=place(p,X0+dx,Y0+dy)
off=[(a,b) for a in (-.2,0,.2) for b in (-.2,0,.2)]; r=np.mean([sample(lin,*place(p,X0+dx+a,Y0+dy+b)) for a,b in off],0); np.save(T+'/tulips_dots_rgb.npy',r)
s8=lambda l:np.where(l<=.0031308,12.92*l,1.055*np.maximum(l,1e-9)**(1/2.4)-.055); a=Image.fromarray((s8(r.clip(0,1))*255).astype(np.uint8)); b=Image.fromarray((s8((guess*1.6).clip(0,1))*255).astype(np.uint8)); o=Image.new('RGB',(1610,1220))
for i,bx in enumerate(((0,60,133,160),(260,200,393,300))): o.paste(a.crop(bx).resize((800,600),0),(0,i*610)); o.paste(b.crop(bx).resize((800,600),0),(810,i*610))
o.save(T+'/align_check.png'); print('corners',[(round(float(X[i]),0),round(float(Y[i]),0)) for i in ((0,0),(0,-1),(-1,-1),(-1,0))])
