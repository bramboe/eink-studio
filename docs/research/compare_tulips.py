"""Compares the photos of version 1 and version 2: colour of each shade, how orange the reds are, shading and specks. Light is balanced on the white ink; the red case is the check."""
import os,sys,json,io; T=os.path.dirname(os.path.abspath(__file__)); sys.path[:0]=[T+'/src']
import numpy as np, encode
from PIL import Image,ImageCms
from numpy.lib.stride_tricks import sliding_window_view as sw
ORDER=['K4 W4','W6 K6','W11 K11','W8 L16','W4 24 L8','(W4 L8)x4','K8 60 W8','W10 60 K10','W3 24 W3 24 K3 24 K3']; bl=lambda a,s:encode.unwiden(encode.blur(encode.widen(a),s)); LAB=encode.lab_from_n
P3=np.array([[.4866,.2657,.1982],[.2290,.6917,.0793],[0,.0451,1.0439]]); lin=lambda c:np.where(c<=.04045,c/12.92,((c+.055)/1.055)**2.4); s8=lambda l:np.where(l<=.0031308,12.92*l,1.055*np.maximum(l,1e-9)**(1/2.4)-.055)
want=(encode.tone(encode.load(T+'/tulips.jpg'))@np.linalg.inv(encode.XYZ_TO_RGB).T)/encode.D65; T1=LAB(bl(want,1.2))[...,0]; hp=lambda a:a-bl(a[...,None],6)[...,0]
out={}
for v,ph,dots,rgb,case in ((1,'tulips_photo.jpg','tulips_V.dots','tulips_dots_rgb.npy',((60,300,130,900),(700,1210,1400,1280))),(2,'tulips2_photo.jpg','tulips_U.dots','t2_rgb.npy',((210,300,290,1200),(700,1320,1500,1420))),(5,'tulips5_photo.jpg','tulips_N.dots','t5_rgb.npy',((20,300,90,1100),(500,1290,1500,1400)))):
    ORDER[2]='W18 K18' if v==5 else 'W11 K11'
    im=Image.open(T+'/'+ph); prof=ImageCms.ImageCmsProfile(io.BytesIO(im.info['icc_profile'])); M=(P3 if 'P3' in ImageCms.getProfileDescription(prof) else encode.RGB_TO_XYZ); r=np.load(T+'/'+rgb)
    D=np.frombuffer(open(T+'/'+dots,'rb').read(),np.uint8).reshape(300,400)[::-1]; ink=((D>>4)&3)^(D>>6); lev=D&15; key=ink*10+lev; ok=np.zeros((300,400),bool); ok[16:-10,18:-12]=1; keys=[k for k in np.unique(key) if ((key==k)&ok).sum()>300]
    best=None
    for s in (.35,.45,.55,.65,.8):
        F=np.stack([bl((key==k).astype(float)[...,None],s)[...,0] for k in np.unique(key)],-1); A=F[ok]; c=np.linalg.solve(A.T@A+3*np.eye(A.shape[1]),A.T@r[ok]); e=((A@c-r[ok])**2).mean()
        if best is None or e<best[0]: best=(e,s,dict(zip(np.unique(key),c)))
    c=best[2]; X=lambda a:np.maximum(np.atleast_2d(a),1e-5)@M.T; W=X(c[10])[0]; gain=np.array(encode.n_from_lab(np.array([[62,-1,1.]]))[0])/W; n=lambda a:X(a.reshape(-1,3)).reshape(a.shape if a.ndim>1 else (1,3))*gain          # white ink = its own value
    hue=lambda q:(round(float(np.hypot(q[1],q[2])),0),round(float(np.degrees(np.arctan2(q[2],q[1]))),0))
    im_=lin(np.asarray(im.convert('RGB'),float)/255); cs=[np.median(im_[y0:y1,x0:x1].reshape(-1,3),0) for x0,y0,x1,y1 in case]; print(f'\nphoto {v}:',ImageCms.getProfileDescription(prof).strip(),'| blur kept',best[1],'| case (L*, chroma, hue):',[(round(float(LAB(n(q))[0,0])),)+hue(LAB(n(q))[0]) for q in cs],'case camera RGB',[(s8(q)*255).round().astype(int).tolist() for q in cs])
    for k in keys: q=LAB(n(c[k]))[0]; print(f"  {'KWYR'[k//10]} {'ink' if k%10==0 else ORDER[k%10-1]:24}{int(((key==k)&ok).sum()):6}  L*a*b* {q.round(0).astype(int)}  chroma, hue {hue(q)}")
    N=np.maximum(n(r),1e-5); redshare=bl((ink==3).astype(float)[...,None],2)[...,0]; red=(redshare>.8)&ok; out[v]=dict(N=N,red=red,ink=ink,key=key)
redp=out[1]['red']; sel=redp.copy(); sel[:16]=0; sel[-10:]=0; sel[:,:18]=0; sel[:,-12:]=0; print('\nsame red places used for all:',int(sel.sum()))
for v in (1,2,5):
    N=out[v]['N']; m=LAB(N[sel].mean(0)[None])[0]; G=LAB(bl(N,1.2))[...,0]; t,g=hp(T1)[sel],hp(G)[sel]; L=LAB(N)[...,0]; d=L-bl(L[...,None],1.5)[...,0]; print(f"version {v}: mean red {m.round(0)} hue {np.degrees(np.arctan2(m[2],m[1])):.0f} | shading matches the photo {np.corrcoef(t,g)[0,1]:.2f}, light changes sd {g.std():.1f} | light specks (>14 lighter) {(d[sel]>14).mean()*1e4:.0f}, dark specks {(d[sel]<-14).mean()*1e4:.0f} per 10,000")
m=LAB(want[sel].mean(0)[None])[0]; print('asked by the photo: mean',m.round(0),'hue',round(float(np.degrees(np.arctan2(m[2],m[1])))))

for v in (1,2,5):                                          # pure even patches of the reds, and the steps between them
    key=out[v]['key']; w=sw(np.pad(key,1,constant_values=-1),(3,3)).reshape(300,400,9); L=LAB(out[v]['N'])[...,0]; o={}
    for k in (30,33,34,35,36):
        m=(w==k).all(-1); m[:16]=0; m[-10:]=0; m[:,:18]=0; m[:,-12:]=0
        if m.sum()>15: o['ink' if k==30 else ('W18 K18' if v==5 and k==33 else ORDER[k%10-1] if k!=33 else 'W11 K11')]=(round(float(np.median(L[m])),1),int(m.sum()))
    allred=np.isin(w,[30,33,34,35,36]).all(-1); allred[:16]=0; allred[-10:]=0; allred[:,:18]=0; allred[:,-12:]=0; n=(w==33).sum(-1); print('version',v,'even patches of red, L*:',o,'| in red only, L* by how many of 9 dots are the dark red:',{int(q):round(float(np.median(L[allred&(n==q)])),1) for q in range(0,10,1) if (allred&(n==q)).sum()>15})
