import re,sys
import numpy as np
for r in sys.argv[1:]:
    R=[];d=None;lv='';f=0
    for l in open(r+'/torchlight.log',errors='replace'):
        m=re.search(r'^ *([\d.]+).* ([\d.]+) fps over',l)
        if m:t,f=map(float,m.groups())
        m=re.search(r'graph; (\d+) entities',l)
        if m: ent=int(m[1])
        m=re.search(r'input ([\d.]+) ms.*update ([\d.]+) ms, render ([\d.]+) ms',l)
        if m: u=list(map(float,m.groups()))
        m=re.search(r'animate ([\d.]+), draw calls ([\d.]+) ms',l)
        if m and 'submit' in l: c,d=map(float,m.groups()); pc=float(re.search(r'controllers ([\d.]+)',l)[1])
        m=re.search(r'light map (\d+); shadow map (\d+); other texture (\d+); view (\d+); minimap (\d+); of the view, interface (\d+)',l)
        if m and d: g=list(map(int,m.groups())); R.append((t,f,ent,*u,pc,c,d,sum(g[:5]),g[5],g[3]))
    A=np.array(R)
    for n,s in (('town',A[:,2]<900),('mines',A[:,2]>900)):
        for k,q in (('play',A[:,4]>4.5),('menu/still',A[:,4]<=4.5)):
            x=A[s&q]
            if len(x)<2: continue
            print(r,n,k,len(x),'fps %.1f in %.1f up %.1f ren %.1f | pc %.1f cull %.1f draw %.1f | batches %.0f ui %.0f us/batch %.0f'%(*x[:,[1,3,4,5,6,7,8,9,10]].mean(0),(x[:,8]/x[:,9]).mean()*1000))
    x=A[A[:,2]>900]; c=np.linalg.lstsq(np.c_[x[:,9]-x[:,10],x[:,10],np.ones(len(x))],x[:,8],rcond=None)[0]; print('  draw ms = %.3f*scene + %.3f*ui + %.1f'%tuple(c))
