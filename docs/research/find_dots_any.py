"""As find_dots.py and find_dots_bend.py, for any photo of a drawing. Usage: find_dots_any.py PHOTO DOTS PALETTE OUT x0 y0 x1 y1 x2 y2 x3 y3 (corners: top left, top right, bottom right, bottom left)"""
import sys,os; a=sys.argv; T=os.path.dirname(os.path.abspath(__file__)); PH,DO,PA,OUT=a[1:5]; COR=list(map(float,a[5:13])); sys.argv=a[:1]
s=open(T+'/find_dots.py').read().replace("/tulips_photo.jpg","/"+PH).replace("/tulips_V.dots","/"+DO).replace("/palette_v1_A.json","/"+PA); main=s.index("if __name__=='__main__':"); exec(s[:main])
p=np.r_[COR,np.zeros(8)]; co=np.arange(8); al=np.arange(16); K=np.hypot(COR[2]-COR[0],COR[3]-COR[1])/400
_bl=bl; fit_src=s[s.index("def fit("):main].replace("bl(lin,s*3.4)","bl(lin,s*K)"); exec(fit_src)
for sg,free,it,hold in ((6,co,8,.002),(3,co,8,.003),(1.6,al,8,.01),(.8,al,8,.01)): p,c=fit(p,sg,free,it,hold); print('blur',sg,'match RGB',c,p[:8].round(0).tolist(),flush=True)
np.savez(T+'/align.npz.tmp.npz',p=p); t2=open(T+'/find_dots_bend.py').read(); t2=t2[t2.index("X0,Y0="):].replace("s*3.2","s*K").replace("/align2.npz","/"+OUT+"_align.npz").replace("/tulips_dots_rgb.npy","/"+OUT+"_rgb.npy").replace("/align_check.png","/"+OUT+"_check.png"); exec(t2)
