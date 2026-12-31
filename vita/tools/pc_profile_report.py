import sys,struct,subprocess,collections
b=open(sys.argv[1],'rb').read(); a=struct.unpack('<%dI'%(len(b)//4),b); root=sys.argv[2]; N=int(sys.argv[3]); top=int(sys.argv[4]) if len(sys.argv)>4 else 45
st=[];i=0
while i<len(a): n=a[i]; st.append(a[i+1:i+1+n]); i+=1+n
ad=sorted({x-(k>0) for s in st for k,x in enumerate(s) if x!=0xffffffff})
o=subprocess.run(['addr2line','-Cfipe','bgl/torchlight']+[] ,input='\n'.join(hex(x) for x in ad),capture_output=True,text=True).stdout.split('\n')
names={};cur=[];k=-1
for l in o:
    if l.startswith(' (inlined by) '): names[ad[k]].append(l[14:])
    elif l: k+=1; names[ad[k]]=[l]
def nm(l): 
    f,_,w=l.rpartition(' at '); return f[:110]+' '+w.split('/')[-1].split(' ')[0]
inc=collections.Counter();slf=collections.Counter();line=collections.Counter();tot=0
for s in st:
    fr=[]
    for k,x in enumerate(s):
        if x==0xffffffff: fr.append('?outside'); continue
        fr+= [nm(z) for z in names[x-(k>0)]]
    fn=[z.rsplit(' ',1)[0] if ' ' in z else z for z in fr]
    j=[q for q,z in enumerate(fn) if root in z]
    if not j: continue
    tot+=1; fn=fn[:j[0]+1]; fr=fr[:j[0]+1]
    for z in set(fn): inc[z]+=1
    slf[next((z for z in fn if z!='?outside'),fn[0])]+=1
    if j[0]>=1: line[fr[j[0]]]+=1
    else: line[fr[0]]+=1
L2=collections.Counter()
print(len(st),'samples; root',tot,'= %.3f ms a frame'%(tot*.5/N))
for t,c in (('inclusive',inc),('self',slf),('by line in root',line)):
    print('---',t)
    for z,n in c.most_common(top): print('%.3f %5.1f%% %s'%(n*.5/N,100*n/tot,z))
