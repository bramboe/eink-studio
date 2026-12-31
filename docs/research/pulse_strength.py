"""How much weaker do the W K pulses work in a photo than on the card, and which length gives the old dark shades back? Then: the horse with those shades."""
import os,sys,json; T=os.path.dirname(os.path.abspath(__file__)); exec(open(T+'/choose_set_free.py').read().split("if __name__=='__main__'")[0])
print('card, W n K n: lightness by length'); tab={}
for ink in (1,2,3):
    v={k[2]:round(float(al[k][0]),1) for k in al if len(k)==3 and k[0]==ink and k[1]==0 and k[2]>0}; tab[ink]=dict(sorted(v.items())); print(' ','KWYR'[ink],tab[ink])
for ink,n,seen in ((1,6,35),(1,6,37),(2,11,34),(2,11,38),(3,11,22)):
    x=np.array([0]+list(tab[ink])); y=np.array([{1:62.,2:52.4,3:22.4}[ink]]+list(tab[ink].values())); o=np.argsort(y); eq=np.interp(seen,y[o],x[o]); print('KWYR'[ink],f'W{n} K{n} looks in the photo like a pulse of {eq:.1f} on the card: strength {eq/n:.0%}')
