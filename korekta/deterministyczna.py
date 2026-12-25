'''Deterministic, local pre-correction. No model and no writes to input documents.'''
import re
from collections import defaultdict, Counter
import baza_regul as B

WORD=re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)*")
NUMBER=re.compile(r"(?<![\w.,:/+\-])\d{1,4}(?![\w.,:/+\-])")
QUOTES='"'+'\u201e\u201c\u201d\u00ab\u00bb'
PAIR={'"':'"', '\u201e':'\u201d', '\u201c':'\u201d','\u00ab':'\u00bb'}
# Narrow, unambiguous spelling-only fixes. No change of tense, gender, lexical sense.
FORMS={'wcisnij':'wci\u015bnij','przycisnij':'przyci\u015bnij','nacisnij':'naci\u015bnij',
        'ucisnij':'uci\u015bnij','zasnij':'za\u015bnij','wycisnij':'wyci\u015bnij',
        'odcisnij':'odci\u015bnij','rosnij':'ro\u015bnij','znalezili':'znale\u017ali'}

def case_like(old,new):
    if old.isupper():return new.upper()
    if old.islower():return new
    if old==old[:1].upper()+old[1:].lower():return new[:1].upper()+new[1:]
    return None

class Dictionary:
    def __init__(self, rows=None):
        if rows is None:rows=B.load()[0]['reguly']
        grouped=defaultdict(set)
        for r in rows:
            if r.get('aktywna') and r.get('tryb')=='auto' and r.get('klasa')=='A':
                grouped[r['zle'].casefold()].add(r['dobrze'])
        pairs={k:next(iter(v)) for k,v in grouped.items() if len(v)==1}
        # Never introduce another active trigger; no chains/cycles.
        conflict=set()
        for k,v in pairs.items():
            if any(B.pattern(x).search(v) for x in grouped):conflict.add(k)
        self.pairs={k:v for k,v in pairs.items() if k not in conflict}
        self.rx=re.compile(r'(?<![^\W\d_])(?:'+'|'.join(re.escape(x) for x in sorted(self.pairs,key=len,reverse=True))+r')(?![^\W\d_])',re.I) if self.pairs else None
    def edits(self,t):
        if not self.rx:return []
        out=[]
        for m in self.rx.finditer(t):
            new=case_like(m.group(),self.pairs.get(m.group().casefold(),''))
            if new and new!=m.group():out.append((m.start(),m.end(),new,'SLOWNIK_A'))
        return out

def safe_quote(t,en):
    # No nested quotations or alternative possible insertion points.
    s=t.strip();e=en.strip()
    if not s or not e or e[0] not in '"\u201c' or sum(c in QUOTES for c in e)!=2:return None
    if s[0] not in PAIR or len(s)<3:return None
    positions=[i for i,c in enumerate(s) if c in QUOTES]
    start=len(t)-len(t.lstrip())
    full=e[-1] in '"\u201d'
    if full and positions==[0,len(s)-1] and s[-1]==s[0] and s[0]!=PAIR[s[0]]:
        return (len(t.rstrip())-1,len(t.rstrip()),PAIR[s[0]],'CUDZYSLOW_ORIENTACJA')
    if full and s[0]=='"' and len(positions)==3 and s[-1]=='"':
        if positions[1]==1:return (start,start+1,'','CUDZYSLOW_DUPLIKAT')
        if positions[1]==len(s)-2:return (start+positions[1],start+positions[1]+1,'','CUDZYSLOW_DUPLIKAT')
    if positions!=[0]:return None
    if full and s[-1] in '.!?\u2026':
        end=len(t.rstrip());where=end-1 if s.endswith('.') and not s.endswith('...') else end
        return (where,where,PAIR[s[0]],'CUDZYSLOW_PELNA_WYPOWIEDZ')
    if not full:
        quotes=[i for i,c in enumerate(e) if c in QUOTES]
        tail=e[quotes[-1]+1:]
        if not re.match(r'\s*,?\s*(?:he|she|I|we|they)\s+(?:said|asked|replied|answered|whispered|shouted|added|murmured)\b',tail,re.I):return None
        # A unique punctuation + reporting verb, supported by the EN reporting clause.
        matches=list(re.finditer(r'([,!?])\s+(?:(?:on|ona|ja|my|oni|one)\s+)?(?:powiedzia\u0142a?|zapyta\u0142a?|odpowiedzia\u0142a?|odpar\u0142a?|szepn\u0105\u0142|szepn\u0119\u0142a|doda\u0142a?|mrukn\u0105\u0142|mrukn\u0119\u0142a)\b',s,re.I))
        if len(matches)==1:
            m=matches[0];where=start+(m.start(1) if m.group(1)==',' else m.end(1))
            return (where,where,PAIR[s[0]],'CUDZYSLOW_ATRYBUCJA')
    return None


def repeated_source(en,n):
    words=[m.group().casefold() for m in WORD.finditer(en)]
    for p in range(1,min(16,len(words)//n)+1):
        for i in range(len(words)-p*n+1):
            if words[i:i+p]*n==words[i:i+p*n]:return True
    return False

def safe_loop(fragment,en,n):
    if type(n) is not int or n<4 or n>100:return None
    words=list(WORD.finditer(fragment))
    if len(words)%n:return None
    k=len(words)//n
    if not 2<=k<=16 or not en.strip():return None
    chunks=[fragment[words[i*k].start():words[(i+1)*k-1].end()] for i in range(n)]
    if not all(x.casefold()==chunks[0].casefold() for x in chunks):return None
    if words[0].start()!=0 or words[-1].end()!=len(fragment):return None
    seps=[fragment[words[i*k-1].end():words[i*k].start()] for i in range(1,n)]
    if len(set(seps))!=1 or not re.fullmatch(r',?\s+',seps[0]):return None
    if repeated_source(en,n):return None
    return chunks[0]

def safe_number(t,en,lo,hi):
    a,b=list(NUMBER.finditer(en)),list(NUMBER.finditer(t))
    if len(a)!=1 or len(b)!=1 or b[0].span()!=(lo,hi):return None
    if len(re.findall(r'\d+',en))!=1 or len(re.findall(r'\d+',t))!=1:return None
    if re.search(r'[%$\u20ac\u00a3\u00b0]|\b(?:km|cm|kg|mph|feet|miles?|pounds?|inches|metres?|meters?)\b',en+' '+t,re.I):return None
    if a[0].group()==b[0].group():return None
    return a[0].group()

def deterministic(d,es,ps,dictionary):
    '''Apply exact edits in original coordinates, once; conflicts are skipped.'''
    candidates=defaultdict(list);blocked=set();resolved=set();report=[]
    findings=d.get('wyniki',[])
    for w in findings:
        pos=w.get('pl') or {};n=pos.get('linia')
        if type(n) is not int or not 1<=n<=len(ps):continue
        if w.get('detektor')=='nieprzetlumaczone':blocked.add(n)
        if w.get('status')!='POTWIERDZONY':continue
        t=ps[n-1].rstrip('\r');lo,hi=pos.get('od'),pos.get('do')
        if type(lo) is not int or type(hi) is not int or not 0<=lo<=hi<=len(t):continue
        ens=[x.get('linia') for x in w.get('en',[]) if isinstance(x,dict)]
        if not ens or any(type(x) is not int or not 1<=x<=len(es) for x in ens):continue
        en=' '.join(es[x-1].rstrip('\r') for x in ens);old=t[lo:hi];typ=w.get('typ');det=w.get('detektor');new=None;kind=None
        if det=='petle' and typ=='petla_frazy':
            new=safe_loop(old,en,w.get('dowody',{}).get('powtorzen'));kind='PETLA_DOKLADNA'
        elif det=='liczby_nazwy' and typ=='liczba_zmieniona' and len(ens)==1:
            new=safe_number(t,en,lo,hi);kind='LICZBA_JEDNOZNACZNA'
        elif det=='dialogi' and typ=='niedomkniety_cudzyslow':
            x=safe_quote(t,en) if len(ens)==1 else None
            if x:candidates[n].append((*x,w.get('id')))
        elif det=='fleksja':
            if typ=='forma_nieistniejaca' and old.casefold() in FORMS:new=case_like(old,FORMS[old.casefold()]);kind='PISOWNIA'
            elif typ=='wokalizacja_przyimka' and re.fullmatch(r'w[ \u00a0]+mnie',old,re.I):new=('W' if old[0].isupper() else 'w')+'e'+old[1:];kind='PRZYIMEK'
            elif typ=='podwojone_sie' and re.fullmatch(r'si\u0119[ \u00a0]+si\u0119',old,re.I):new=old.split()[0];kind='PODWOJONE_SIE'
        if new is not None and new!=old:candidates[n].append((lo,hi,new,kind,w.get('id')))
    for n,line in enumerate(ps,1):
        if n not in blocked:
            candidates[n].extend((*e,None) for e in dictionary.edits(line.rstrip('\r')))
    out=list(ps)
    for n,edits in candidates.items():
        if not edits:continue
        old=ps[n-1].rstrip('\r')
        # Identical edits from more than one detector are merged; other overlaps are not guessed.
        grouped=defaultdict(list)
        for a,b,v,kind,ident in edits:grouped[(a,b,v)].append((kind,ident))
        keys=sorted(grouped)
        for a,b,v in reversed(keys):
            if any((a,b,v)!=(c,d,z) and (max(a,c)<min(b,d) or (a==b and c<=a<=d) or (c==d and a<=c<=b)) for c,d,z in keys):continue
            base=out[n-1].rstrip('\r')
            out[n-1]=base[:a]+v+base[b:]+('\r' if ps[n-1].endswith('\r') else '')
            kinds=grouped[(a,b,v)];resolved.update(i for _,i in kinds if i is not None)
            report.append({'line':n,'type':kinds[0][0],'start':a,'old':old[a:b],'new':v})
    return out,report,resolved
