"""Naprawa minimalna petli DeepL (wariant B, bez ponownego tlumaczenia) w GOTOWYCH wynikach `... pl.txt` katalogu po rozdziel.
Uzycie: python naprawa_minimalna.py KATALOG            (tylko raport: plik, linia, dlugosc przed -> po)
        python naprawa_minimalna.py KATALOG --zapisz   (zapis w miejscu; zrob wczesniej kopie zapasowa zip)
Wymaga podkatalogu org z oryginalami. Petle znaku (>= 60 takich samych znakow) skraca do 6, petle slow/fraz (>= 10 powtorzen) do 2 powtorzen;
gdy linia konczy sie bez znaku konca zdania, dopisuje '...' (i zamykajacy cudzyslow, gdy otwarty). Liczba linii pliku sie nie zmienia.
Detektory sa te same co w kontroli rozdziel.py, wiec po naprawie kontrola nie zglasza juz tych petli."""
import re,os,sys,json,zipfile,tempfile
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
import rozdziel as R, dlugie_linie as D
d=sys.argv[1]; zapis=len(sys.argv)>2 and sys.argv[2]=='--zapisz'
zm=[]; log=[]
for f in sorted(os.listdir(d)):
    if not f.endswith(' pl.txt'): continue
    t=open(os.path.join(d,f),encoding='utf-8',newline='').read()
    o=open(os.path.join(d,'org',f[:-7]+'.txt'),'rb').read()
    try:o=o.decode('utf-8-sig')
    except: o=o.decode('cp1252',errors='replace')
    ol=o.replace('\r\n','\n').split('\n')
    # baza: najdluzsze powtorzenia w calym oryginale
    zt=R._norm_slowa(o); b=max(R._najdl_ciag(zt)[0],R._najdl_fraza(zt,2)[0]) if zt else 0
    maxrun={}
    L=t.split('\n'); zmiany=0
    for i,l in enumerate(L):
        if len(l)<40: continue
        orig=l
        # 1) petle znaku >=60
        for m in list(re.finditer(r'([^\s])\1{59,}',l)):
            c=m.group(1)
            base=max((len(x.group(0)) for x in re.finditer(re.escape(c)+'+',o)),default=0)
            if len(m.group(0))>2*base:
                pass
        def fix_char(l):
            def rep(m):
                c=m.group(1)
                base=max((len(x.group(0)) for x in re.finditer(re.escape(c)+'+',o)),default=0)
                return c*6 if len(m.group(0))>2*base else m.group(0)
            return re.sub(r'([^\s])\1{59,}',rep,l)
        l=fix_char(l)
        # 2) petle slow/fraz (detektor jak w rozdziel)
        w=R.znajdz_petle_slow(l,'',baza=b,min_run=10)
        if w:
            slowa=[re.escape(x) for x in w[1].split()]
            unit=r'[\W_]*'.join(slowa)
            rx=re.compile(r'(?:'+unit+r')(?:[\W_]*(?:'+unit+r')){2,}[\W_]*',re.I)
            m=max(rx.finditer(l),key=lambda x:len(x.group(0)),default=None)
            if m and len(m.group(0))>=40:
                reps=list(re.finditer(unit,m.group(0),re.I))
                keep=m.group(0)[:reps[1].end()]
                tail=re.match(r'[\W_]*',m.group(0)[reps[-1].end():]).group(0)
                # zachowaj koncowy separator tylko gdy za petla jest dalszy tekst
                rest=l[m.end():]
                new=l[:m.start()]+keep+(tail if rest else '')+rest
                l=new
        if l!=orig:
            # domkniecie, gdy petla byla na koncu linii
            if not re.search(r'[.!?…”"»]$',l):
                l=l.rstrip(' -–—')
                l+='…'+('”' if l.count('„')>l.count('”') else '')
            L[i]=l; zmiany+=1
            log.append((f,i+1,len(orig),len(l)))
    if zmiany:
        zm.append(f)
        if zapis: open(os.path.join(d,f),'w',encoding='utf-8',newline='').write('\n'.join(L))
for x in log: print(x[0][:30],x[1],x[2],'->',x[3])
print('pliki',len(zm),'linie',len(log))
with open(os.path.join(d,"_Scalitre_naprawa_pliki.json"),"w",encoding="utf-8") as fh:
    json.dump(zm,fh,ensure_ascii=False)
