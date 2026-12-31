"""Finds every dot of the drawn tulips in the photo: first only the four corners, then a slight bend that is held small. All three colours are used."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']
import numpy as np, encode
from PIL import Image
im=np.asarray(Image.open(T+'/tulips_photo.jpg').convert('RGB'),float)/255; lin=np.where(im<=.04045,im/12.92,((im+.055)/1.055)**2.4); H,W_=lin.shape[:2]; print('photo',W_,H)
D=np.frombuffer(open(T+'/tulips_V.dots','rb').read(),np.uint8).reshape(300,400)[::-1]; ink=((D>>4)&3)^(D>>6); lev=D&15
ORDER=['K4 W4','W6 K6','W11 K11','W8 L16','W4 24 L8','(W4 L8)x4','K8 60 W8','W10 60 K10','W3 24 W3 24 K3 24 K3']; pal={(['black','white','yellow','red'].index(q['ink']),0 if q['pulse'] is None else ORDER.index(q['pulse'])+1):q['lab'] for q in json.load(open(T+'/palette_v1_A.json'))}
col={k:encode.light_from_n(encode.n_from_lab(np.array([v]))) [0] for k,v in pal.items()}; guess=np.zeros((300,400,3))
for k,c in col.items(): guess[(ink==k[0])&(lev==k[1])]=c
def bl(a,s):
    r=int(3*s+1); k=np.exp(-np.arange(-r,r+1)**2/2/s/s); k/=k.sum(); f=lambda v:np.convolve(np.pad(v,r,mode='edge'),k,'valid'); return np.apply_along_axis(f,1,np.apply_along_axis(f,0,a))
def sample(img,X,Y):
    X=np.clip(X,0,W_-1.001); Y=np.clip(Y,0,H-1.001); x=X.astype(int); y=Y.astype(int); a=(X-x)[...,None]; b=(Y-y)[...,None]; return (img[y,x]*(1-a)+img[y,x+1]*a)*(1-b)+(img[y+1,x]*(1-a)+img[y+1,x+1]*a)*b
yy,xx=np.mgrid[0:300,0:400]
def place(p,cx=xx+.5,cy=yy+.5):
    A=[];b=[]
    for (x,y),(X,Y) in zip([(0,0),(400,0),(400,300),(0,300)],p[:8].reshape(4,2)): A+=[[x,y,1,0,0,0,-X*x,-X*y],[0,0,0,x,y,1,-Y*x,-Y*y]]; b+=[X,Y]
    h=np.linalg.solve(np.array(A),np.array(b)); u=(cx-200)/200; v=(cy-150)/150; x=cx+(1-u*u)*(p[8]+p[10]*v)+(1-v*v)*(p[12]+p[14]*u); y=cy+(1-u*u)*(p[9]+p[11]*v)+(1-v*v)*(p[13]+p[15]*u); w=h[6]*x+h[7]*y+1; return (h[0]*x+h[1]*y+h[2])/w,(h[3]*x+h[4]*y+h[5])/w
nz=lambda z:(z-z.mean((0,1)))/z.std((0,1))
def fit(p,s,free,it,hold):
    t=nz(bl(guess,s)); P=bl(lin,s*3.4); st=np.r_[np.full(8,1.),np.full(8,.2)][free]; n=t.size; p0=p.copy()
    def res(q): return np.r_[((nz(sample(P,*place(q)))-t)*np.array([.6,1,.6])).ravel()/np.sqrt(n),((q-p0)[free]*hold)]
    r=res(p); c=r@r; lam=1e-2
    for _ in range(it):
        J=np.stack([(res(p+np.eye(16)[i]*d)-r)/d for i,d in zip(free,st)],1); A=J.T@J; done=True
        for _ in range(6):
            q=p.copy(); q[free]-=np.linalg.solve(A+lam*np.diag(np.diag(A)),J.T@r); r2=res(q)
            if r2@r2<c: done=c-r2@r2<1e-5*c; p,r,c,lam=q,r2,r2@r2,lam/4; break
            lam*=5
        if done: break
    z=nz(sample(P,*place(p))); return p,[round(float((z[...,i]*t[...,i]).mean()),3) for i in range(3)]
if __name__=='__main__':
    p=np.r_[[172,44,1521,203,1688,1188,204,1180],np.zeros(8)].astype(float); co=np.arange(8); al=np.arange(16)
    for s,free,it,hold in ((6,co,10,.002),(3,co,10,.003),(1.6,co,10,.005),(1.6,al,8,.01),(.8,al,10,.01),(.5,al,8,.01)): p,c=fit(p,s,free,it,hold); print('blur',s,'match RGB',c,p.round(1).tolist(),flush=True)
    np.savez(T+'/align.npz',p=p); r=sample(lin,*place(p)); np.save(T+'/tulips_dots_rgb.npy',r); s8=lambda l:np.where(l<=.0031308,12.92*l,1.055*np.maximum(l,1e-9)**(1/2.4)-.055)
    z=nz(bl(r,.5)); t=nz(bl(guess,.5))
    for y0 in range(0,300,100): print('local match',[round(float(np.corrcoef(z[y0:y0+100,x0:x0+100,1].ravel(),t[y0:y0+100,x0:x0+100,1].ravel())[0,1]),2) for x0 in range(0,400,100)])
    a=Image.fromarray((s8(r.clip(0,1))*255).astype(np.uint8)); b=Image.fromarray((s8((guess*1.6).clip(0,1))*255).astype(np.uint8)); o=Image.new('RGB',(1610,1210)); 
    for i,(bx) in enumerate(((0,0,200,150),(200,150,400,300))): o.paste(a.crop(bx).resize((800,600),0),(0,i*610)); o.paste(b.crop(bx).resize((800,600),0),(810,i*610))
    o.save(T+'/align_check.png')
