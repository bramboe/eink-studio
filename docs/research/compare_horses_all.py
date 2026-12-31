"""Versions 3, 4 and 5 of the horse as photographed, against the asked picture. Also: leftovers of the picture before, and how the photo fits the calculation."""
from compare_horses import *
P={'v3':P['v3 photo'],'v4':P['v4 photo'],'v5':photo('/h5_rgb.npy','/portrait_N.dots')}; t4=LAB(b(want,4)); m=np.s_[16:-10,14:-14]
for k,q in P.items(): e=(LAB(b(q,4))-t4)[m]; print(k,'colour error',round(float(np.linalg.norm(e,axis=-1).mean()),1),'lightness error',round(float(abs(e[...,0]).mean()),1),'mean shift',e.mean((0,1)).round(1))
hp=lambda a,s=3:a-b(a[...,None],s)[...,0]
for n,(y0,y1,x0,x1) in parts.items(): s=np.s_[y0:y1,x0:x1]; print(f"{n:16} asked {LAB(want[s].mean((0,1))[None])[0].round(0).astype(int)}",' | '.join(f"{k} {LAB(q[s].mean((0,1))[None])[0].round(0).astype(int)} dot contrast {hp(LAB(q)[...,0])[s].std():.1f}" for k,q in P.items()))
# ghost: does what version 4 had and version 5 has not still show? (coarse differences, in places where both asked the same)
import judge_long as JL; m5,m4=JL.shown(T+'/portrait_L.dots')[0],J.shown(T+'/portrait_Z.dots')[0]; c=lambda q:LAB(b(q,4))[...,0]; res=c(P['v5'])-c(m5); y,x=np.mgrid[0:300,0:400]; A=np.stack([np.ones(res[m].size),c(m5)[m].ravel(),c(m5)[m].ravel()**2,x[m].ravel()/200,y[m].ravel()/150,(x[m].ravel()/200)**2,(y[m].ravel()/150)**2,(c(m4)-c(m5))[m].ravel()],1); w=np.linalg.lstsq(A,res[m].ravel(),rcond=None)[0]; print('left of version 4 in version 5:',f'{w[-1]:.0%}','(0% = nothing)')
from PIL import Image,ImageDraw,ImageFont
F=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc',22); s=lambda l:np.where(l<=.0031308,12.92*l,1.055*np.maximum(l,1e-9)**(1/2.4)-.055); im=lambda a:Image.fromarray((s(a.clip(0,1))*255).astype(np.uint8)).resize((800,600),0); o=Image.new('RGB',(1640,1310),'white'); d=ImageDraw.Draw(o)
for i,(a,t) in enumerate(((im(np.load(T+'/h3_rgb.npy')),'Versie 3: jouw foto, rechtgezet'),(im(np.load(T+'/h4_rgb.npy')),'Versie 4: jouw foto, rechtgezet'),(im(np.load(T+'/h5_rgb.npy')),'Versie 5: jouw foto, rechtgezet'),(im(encode.tone(encode.load(T+'/portrait.png'))*1.6),'Doel: de foto, binnen het bereik van het frame'))):
    X,Y=10+(i%2)*820,(i//2)*655; o.paste(a,(X,Y+40)); d.text((X,Y+10),t,fill='black',font=F)
o.save(T+'/horse_versions.png')
