"""Offline: checks the finds straight in the camera values, without colour calibration. Known shades are the control."""
import io,contextlib,os
T=os.path.dirname(os.path.abspath(__file__))
with contextlib.redirect_stdout(io.StringIO()): src0=open(T+'/read_colour_card_clean.py').read(); exec(src0.split("if __name__=='__main__'")[0])
# mixtures are straight lines in light, also in a camera's own (linear) values: no calibration needed, only a guess of the tone curve g
def raw_out(g,at):
    p=v**g; ik=np.array([np.mean([p[i] for i in kn if card[i]['kind']=='ink' and card[i]['ink']==c],0) for c in range(4)]); f=lambda z:encode.lab_from_n(np.maximum(z@M0,3e-4))
    return mix(f(ik),f(p[at]),grain=0,steps=600)[0],f(p[at]),f(ik)
G=(.8,1.,1.25,1.5); print('control: known shades, distance outside the ink mixtures as PAPERBOI measured it, and as seen directly in this photo for tone curves',G)
ki=mix(np.array([INK['ink',i] for i in range(4)]),lab0,grain=0,steps=600)[0]
for i in kn:
    if card[i]['kind']=='ref': print('  shade',sh[i],NAME[card[i]['ink']],'known',round(float(ki[sh[i]]),1),'photo',[round(float(raw_out(g,[i])[0][0]),1) for g in G])
print('treatments: smallest and largest distance over the tone curves; compared with the ink itself: lighter (dL) and more colour (dC)')
rows=[]
for k in ks:
    at=[i for i in group[k] if ok[i]]; r=[raw_out(g,at) for g in G]; d=[float(x[0].mean()) for x in r]; ch=lambda z:np.hypot(z[...,1],z[...,2]); rows.append((min(d),max(d),k,round(float(r[1][1].mean(0)[0]-r[1][2][k[0]][0]),1),round(float(ch(r[1][1]).mean()-ch(r[1][2][k[0]])),1)))
for a,b,k,dl,dc in sorted(rows,reverse=True)[:16]: print(f"  {NAME[k[0]]:6} {nm[k[1]][0]:12} {nm[k[1]][1]:18} {a:5.1f} .. {b:4.1f}   dL {dl:5.1f} dC {dc:5.1f}")
