"""Optional accelerated banded alignment. Same scoring and transitions as rdzen.py.
Numba is optional; the reference implementation remains available."""
import math
import numpy as np
from numba import njit

@njit(cache=True)
def popcount(x):
    n=0
    while x:
        x=x & (x-np.uint64(1))
        n+=1
    return n

@njit(cache=True)
def masks_for_band(eoff, ekeys, ebits, poff, pkeys, starts, ends, width):
    n=len(eoff)-1
    out=np.zeros((n,width),np.uint64)
    for i in range(n):
        for j in range(starts[i],ends[i]+1):
            a=eoff[i]; b=poff[j]; w=np.uint64(0)
            while a<eoff[i+1] and b<poff[j+1]:
                if ekeys[a]<pkeys[b]: a+=1
                elif ekeys[a]>pkeys[b]: b+=1
                else:
                    w=w|ebits[a]; a+=1; b+=1
            out[i,j-starts[i]]=w
    return out

@njit(cache=True)
def lexical(i,j,a,b,masks,ms,me,known):
    hits=0; total=0
    for q in range(i,i+a):
        w=np.uint64(0)
        for r in range(j,j+b):
            if r<ms[q] or r>me[q]:
                raise ValueError("outside lexical band")
            w=w|masks[q,r-ms[q]]
        hits+=popcount(w); total+=known[q]
    return max(-4.0,min(5.0,1.0*hits-0.5*(total-hits)))

@njit(cache=True)
def cost(i,j,a,b,se,sp,scale,eo,ek,ev,et,po,pk,pv,pt,masks,ms,me,known):
    x=se[i+a]-se[i]; y=sp[j+b]-sp[j]
    z=math.log((y+4)/(x*scale+4))/math.sqrt(0.035+3.0/(x+8))
    if z*z/2>9 and a+b>2: return 9.0
    ai=i*3+a-1; bi=j*3+b-1
    p=eo[ai]; q=po[bi]; wsp=0
    while p<eo[ai+1] and q<po[bi+1]:
        if ek[p]<pk[q]: p+=1
        elif ek[p]>pk[q]: q+=1
        else:
            wsp+=min(ev[p],pv[q]); p+=1; q+=1
    roz=et[ai]+pt[bi]-2*wsp
    return min(12.0,z*z/2)-min(3.0,0.9*wsp)+min(2.5,0.35*roz)-lexical(i,j,a,b,masks,ms,me,known)

@njit(cache=True)
def solve(le,lp,se,sp,scale,starts,ends,width,eo,ek,ev,et,po,pk,pv,pt,masks,ms,me,known):
    A=(1,1,0,2,1,3,1,2); B=(1,0,1,1,2,1,3,2); P=(0.,5.5,5.5,2.6,2.6,4.2,4.2,4.)
    n=len(le); m=len(lp)
    D=np.full((n+1,width),np.inf,np.float64)
    T=np.full((n+1,width),255,np.uint8); D[0,0]=0.0
    for i in range(n+1):
        for j in range(starts[i],ends[i]+1):
            k=j-starts[i]; best=D[i,k]; move=255
            for t in range(8):
                a=A[t]; b=B[t]
                if i<a or j<b: continue
                ri=i-a; rj=j-b
                if rj<starts[ri] or rj>ends[ri]: continue
                prev=D[ri,rj-starts[ri]]
                if math.isinf(prev): continue
                if a and b:
                    c=prev+P[t]+cost(ri,rj,a,b,se,sp,scale,eo,ek,ev,et,po,pk,pv,pt,masks,ms,me,known)
                else:
                    c=prev+P[t]+min(2.0,(le[i-1] if a else lp[j-1])/200)
                if c<best: best=c; move=t
            if not math.isinf(best):
                D[i,k]=best
                if move!=255: T[i,k]=move
    i=n; j=m; steps=[]
    while i or j:
        k=j-starts[i]; t=T[i,k]
        if t==255: raise ValueError("alignment backtrace unavailable")
        a=A[t]; b=B[t]; ri=i-a; rj=j-b
        steps.append((ri,i,rj,j,D[i,k]-D[ri,rj-starts[ri]]))
        i=ri; j=rj
    return steps

def _csr(rows, bits=False):
    off=[0]; keys=[]; values=[]
    for row in rows:
        for k,v in sorted(row.items()):
            keys.append(k); values.append(v)
        off.append(len(keys))
    return (np.asarray(off,dtype=np.int64),np.asarray(keys,dtype=np.int32),
            np.asarray(values,dtype=np.uint64 if bits else np.int32))
def _anchors(rows,ids):
    group=[]; totals=[]
    for i in range(len(rows)):
        c={}
        for a in range(1,4):
            q=i+a-1
            if q<len(rows):
                for k,v in rows[q].items():
                    z=ids[k]; c[z]=c.get(z,0)+v
            group.append(c.copy()); totals.append(sum(c.values()))
    return (*_csr(group),np.asarray(totals,dtype=np.int32))

def align(en,pl,skala,pasmo,core):
    n,m=len(en),len(pl)
    if not n or not m: return core._dopasuj_ref(en,pl,skala,pasmo)
    le=np.asarray([len(x) for x in en],dtype=np.int64); lp=np.asarray([len(x) for x in pl],dtype=np.int64)
    scale=skala or min(1.6,max(0.7,sum(map(int,lp))/max(1,sum(map(int,le)))))
    band=max(pasmo,abs(n-m)+40)
    starts=np.asarray([max(0,int(i*m/n-band)) for i in range(n+1)],dtype=np.int64)
    ends=np.asarray([min(m,int(i*m/n+band)) for i in range(n+1)],dtype=np.int64)
    width=int(np.max(ends-starts))+1
    ext=band+math.ceil(3*m/n)+4
    ms=np.asarray([max(0,int(i*m/n-ext)) for i in range(n)],dtype=np.int64)
    me=np.asarray([min(m-1,int(i*m/n+ext)) for i in range(n)],dtype=np.int64)
    mw=int(np.max(me-ms))+1
    if (n+1)*width>25_000_000 or n*mw>25_000_000:
        return core._dopasuj_ref(en,pl,skala,pasmo)
    ke=[core._kotwice(x) for x in en]; kp=[core._kotwice(x) for x in pl]
    ids={k:i for i,k in enumerate(sorted(set().union(*(set(x) for x in ke+kp))))}
    eo,ek,ev,et=_anchors(ke,ids); po,pk,pv,pt=_anchors(kp,ids)
    S=core.slownik()
    known_lists=[[S[w] for w in core.rdzenie_en(x) if w in S][:60] for x in en]
    rp=[core.rdzenie_pl(x) for x in pl]
    rootids={r:i for i,r in enumerate(sorted(set().union(*rp)))}
    enc=[]
    for lst in known_lists:
        d={}
        for q,roots in enumerate(lst):
            for r in roots:
                if r in rootids:
                    k=rootids[r]; d[k]=d.get(k,0)|(1<<q)
        enc.append(d)
    eoff,ekeys,ebits=_csr(enc,True)
    poff,pkeys,_=_csr([{rootids[r]:1 for r in row} for row in rp])
    masks=masks_for_band(eoff,ekeys,ebits,poff,pkeys,ms,me,mw)
    known=np.asarray([len(x) for x in known_lists],dtype=np.int32)
    se=np.concatenate((np.array([0],np.int64),np.cumsum(le))); sp=np.concatenate((np.array([0],np.int64),np.cumsum(lp)))
    steps=solve(le,lp,se,sp,scale,starts,ends,width,eo,ek,ev,et,po,pk,pv,pt,masks,ms,me,known)
    return [(tuple(range(i0,i1)),tuple(range(j0,j1)),float(c)) for i0,i1,j0,j1,c in reversed(steps)]
