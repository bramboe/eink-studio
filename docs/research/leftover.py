"""Is there a leftover of the picture before? Control: the same sum with a picture that was drawn only later must give 0%. If not, the method sees differences between shades and no leftover."""
from compare_horses import *
import judge_long as JL
ph={3:P['v3 photo'],4:P['v4 photo'],5:photo('/h5_rgb.npy','/portrait_N.dots')}; md={3:J.shown(T+'/portrait_X.dots')[0],4:J.shown(T+'/portrait_Z.dots')[0],5:JL.shown(T+'/portrait_L.dots')[0]}; tu=J.shown(T+'/tulips_U.dots')[0]
y,x=np.mgrid[0:300,0:400]; m=np.zeros((300,400),bool); m[16:-10,14:-14]=1; U,V=x/200-1,y/150-1
def left(now,other,s=4):
    c=lambda q:LAB(b(q,s))[...,0]; f=c(md[now]); ab=LAB(b(md[now],s))[...,1:]; base=[np.ones_like(f),f,f*f,f**3,ab[...,0],ab[...,1],U,V,U*U,V*V,U*V]; r=c(ph[now]); d=c(other)-f; B=np.stack([q[m] for q in base],1); pr=lambda z:z-B@np.linalg.lstsq(B,z,rcond=None)[0]; a,e=pr(d[m]),pr(r[m]); k=(a@e)/(a@a); blk=(y//50*8+x//50)[m]; ks=[]
    for q in np.unique(blk): g=blk!=q; ks.append((a[g]@e[g])/(a[g]@a[g]))
    n=len(ks); return f'{k:+.0%} +- {np.sqrt((n-1)/n*((np.array(ks)-np.mean(ks))**2).sum()):.0%}'
print('real order: tulips 2 -> horse 3 -> horse 4 -> horse 5')
print('BEFORE   in 3: tulips',left(3,tu),'| in 4: horse 3',left(4,md[3]),'| in 5: horse 4',left(5,md[4])); print('CONTROL  in 3: horse 4',left(3,md[4]),'| in 4: horse 5',left(4,md[5]),'| in 3: horse 5',left(3,md[5]))
print('tulips in later ones: in 4',left(4,tu),'in 5',left(5,tu))
