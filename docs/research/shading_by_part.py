"""Shading in the red, per part of the picture: how well does each photo follow the asked picture and its own calculation? Same places for all."""
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open('compare_tulips.py').read())
import judge as J, judge_long as JL
md={1:J.shown(T+'/tulips_V.dots')[0],2:J.shown(T+'/tulips_U.dots')[0],5:JL.shown(T+'/tulips_N.dots')[0]}; c=lambda q:hp(LAB(bl(q,1.2))[...,0]); t=c(want); y,x=np.mgrid[0:300,0:400]
regs={'all':sel,'far field, left (x<200, y<100)':sel&(x<200)&(y<100),'far field, right':sel&(x>=200)&(y<100),'middle rows':sel&(y>=100)&(y<200),'flowers in front':sel&(y>=200)}
for n,s in regs.items():
    print(f'{n:32}{int(s.sum()):6} dots',' | '.join(f"v{v}: photo-asked {np.corrcoef(t[s],c(out[v]['N'])[s])[0,1]:.2f}, calculated-asked {np.corrcoef(t[s],c(md[v])[s])[0,1]:.2f}, photo-calculated {np.corrcoef(c(md[v])[s],c(out[v]['N'])[s])[0,1]:.2f}, strength {(t[s]@c(out[v]['N'])[s])/(t[s]@t[s]):.2f}" for v in (1,2,5)))
from PIL import Image,ImageDraw,ImageFont
F=ImageFont.truetype('/System/Library/Fonts/Helvetica.ttc',22); im=lambda a:Image.fromarray((s8(a.clip(0,1))*255).astype(np.uint8)); o=Image.new('RGB',(1640,1310),'white'); d=ImageDraw.Draw(o)
for i,(a,tt,cr) in enumerate(((np.load(T+'/tulips_dots_rgb.npy'),'Versie 1: jouw foto, rechtgezet',None),(np.load(T+'/t2_rgb.npy'),'Versie 2: jouw foto, rechtgezet',None),(np.load(T+'/t5_rgb.npy'),'Versie 5: jouw foto, rechtgezet',None),(None,'Bloemen vooraan, uitvergroot: links versie 2, rechts versie 5',None))):
    X,Y=10+(i%2)*820,(i//2)*655; d.text((X,Y+10),tt,fill='black',font=F)
    if a is not None: o.paste(im(a).resize((800,600),0),(X,Y+40))
    else:
        for j,f in enumerate(('t2_rgb.npy','t5_rgb.npy')): o.paste(im(np.load(T+'/'+f)).crop((200,185,298,335-37)).resize((395,455),0),(X+j*405,Y+40))
o.save(T+'/tulip_versions.png')
