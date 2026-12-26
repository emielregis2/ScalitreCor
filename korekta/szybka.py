"""Fast targeted correction. Orchestration derived from frozen autonom 2.4;
the original validator, proof checks, parser, client and judges are imported unchanged.
Different proposal batching is experimental and needs local quality validation.
"""
import collections, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from .autonom import (bramka, JA_PLEC, DOWOD_K_MN, DOWOD_M_MN,
    kontrola_wstepna, ocen_plec, osadz, sprawdzalny_dowod, kontrola_samodzielna,
    proponuj, sygnaly, dowody_widoczne, z_json, KOREKTA, DOWODY_OPIS)

def plan_paczek(items, slow=250):
    """Only active items; each request holds at most 4 segments and 250 PL words,
    except an individually permitted longer segment. Inactive segments are context."""
    out=[]; batch=[]; count=0
    for x in items:
        if not x.get("aktywny",True) or not bramka.SLOWO.search(x["pl"]):
            continue
        w=len(x["pl"].split())
        if batch and (len(batch)>=4 or count+w>slow):
            out.append(batch);batch=[];count=0
        batch.append(x);count+=w
    if batch:out.append(batch)
    return out

def proponuj_szybko(k,model,paczka,e,idx,limit):
    """Each separated fragment keeps its own read-only local EN/PL context.
    Invalid multi-item output falls back to smaller batches, eventually to the
    original single-item 2.4 proposal path."""
    pub=lambda x: {key:x[key] for key in ("id","en","pl","context_type") if key in x}
    def neighbors(x):
        i=idx[x["id"]]
        return e[max(0,i-1):i],e[i+1:i+2]
    if len(paczka)==1:
        before,after=neighbors(paczka[0])
        return proponuj(k,model,paczka,before,after,limit)
    d={"kontekst_przed":[],"do_korekty":[],"kontekst_po":[]}
    for item in paczka:
        x=pub(item);before,after=neighbors(item)
        x["kontekst_przed"]=[pub(y) for y in before]
        x["kontekst_po"]=[pub(y) for y in after]
        hints=sorted(set(sygnaly(item["pl"]))|set(item.get("sygnal",[])))
        if hints:x["sygnal"]=hints[:4]
        proof=dowody_widoczne(item)
        if proof:x["dowody"]=proof
        d["do_korekty"].append(x)
    system=KOREKTA+(DOWODY_OPIS if any("dowody" in x for x in d["do_korekty"]) else "")
    system+="\nKażdy wpis do_korekty jest niezależnym fragmentem. Jego własne pola kontekst_przed i kontekst_po są tylko do odczytu. Nie łącz fragmentów i proponuj zmiany wyłącznie w polu pl danego id."
    try:
        r=z_json(k.pytaj(model,system,d,limit),True)
        if not isinstance(r,list):raise ValueError("to nie jest tablica")
        return [x if isinstance(x,list) and len(x)==4 and all(isinstance(v,str) for v in x) else ["?","","","?"] for x in r],[]
    except (ValueError,KeyError,TypeError):
        h=len(paczka)//2
        a,b=proponuj_szybko(k,model,paczka[:h],e,idx,limit),proponuj_szybko(k,model,paczka[h:],e,idx,limit)
        return a[0]+b[0],a[1]+b[1]

def proponuj_ostatnia(k,model,paczka,e,idx,limit):
    """One flagged segment, one final proposal call, strictly one JSON array."""
    if len(paczka)!=1:raise ValueError("Final retry requires one segment")
    item=paczka[0];i=idx[item["id"]]
    pub=lambda x:{key:x[key] for key in ("id","en","pl","context_type") if key in x}
    x=pub(item)
    hints=sorted(set(sygnaly(item["pl"]))|set(item.get("sygnal",[])))
    if hints:x["sygnal"]=hints[:4]
    proof=dowody_widoczne(item)
    if proof:x["dowody"]=proof
    d={"kontekst_przed":[pub(y) for y in e[max(0,i-1):i]],"do_korekty":[x],"kontekst_po":[pub(y) for y in e[i+1:i+2]]}
    system=KOREKTA+(DOWODY_OPIS if proof else "")
    system+=("\nOSTATNIA PROBA FORMATU: Obslugujesz dokladnie jeden fragment do_korekty. "
             "Wypisz jedna kompletna tablice JSON i zakoncz odpowiedz natychmiast po zamykajacym ]. "
             "Bez drugiej tablicy, bez komentarza, bez Markdown, bez powtarzania odpowiedzi. "
             "Kazdy wpis ma dokladnie 4 napisy [id,old,new,typ] i id jedynego fragmentu. "
             "Jesli nie masz pewnej poprawki, odpowiedz tylko [].")
    try:
        raw=k.pytaj(model,system,d,limit)
        try:r=z_json(raw,False)
        except ValueError:
            # Classify multiple JSON values using the frozen parser, but never
            # accept a response which failed the strict parse.
            z_json(raw,True)
            raise
        if not raw.lstrip().startswith("[") or not isinstance(r,list):raise ValueError("to nie jest tablica")
        if any(not isinstance(c,list) or len(c)!=4 or not all(isinstance(v,str) for v in c) or c[0]!=item["id"] for c in r):
            raise ValueError("Invalid proposal format")
        return r,[]
    except (ValueError,KeyError,TypeError) as exc:
        with k.blok:k.stat["zly_format"]+=1
        return [],[{"id":item["id"],"powod":str(exc),"terminal":True}]


def koryguj(k, e, model, sedziowie, watki=4, slow=250, limit=1200, prog=15.0, plec=None, postep=False, slowa_dokumentu=None, paczka_sedzi=4, kontrola=False, tylko_dowod=True, ostatnia_proba=False):
    """e: lista {"id","en","pl","aktywny"}. Zwraca teksty, dziennik decyzji i podsumowanie.
    slowa_dokumentu: liczba słów całego PL, gdy e zawiera tylko wskazane linie; od niej liczy się hamulec.
    Element może mieć pole dowody: [{"typ", "pl": [fragmenty], "en": [fragmenty], "oczekiwane": {}}]. Widzi je korektor, a sędzia nie."""
    t0, idx = time.perf_counter(), {x["id"]: i for i, x in enumerate(e)}
    if len(idx) != len(e): raise ValueError("powtórzone identyfikatory")
    dowody = [m.group(0) for x in e for m in JA_PLEC.finditer(x["en"])][:12]
    if not tylko_dowod:
        raise ValueError("Fast mode requires verifiable evidence")
    paczki = [[x] for batch in plan_paczek(e,slow) for x in batch] if ostatnia_proba else plan_paczek(e, slow)
    if ostatnia_proba:watki=1;paczka_sedzi=1
    licz = collections.Counter()
    def zad(p):
        r = (proponuj_ostatnia if ostatnia_proba else proponuj_szybko)(k, model, p, e, idx, limit)
        if postep:
            with k.blok:
                licz["p"] += 1
                prefix = postep if isinstance(postep,str) else "Korekta"
                print(f"{prefix} | paczki {licz['p']}/{len(paczki)} ({100*licz['p']/len(paczki):.1f}%)",file=sys.stderr,flush=True)
        return p, r
    dz, nieudane = [], []
    with ThreadPoolExecutor(watki) as ex:
        for p, (prop, zle) in ex.map(zad, paczki):
            nieudane += zle; dozw = {x["id"] for x in p}
            for c in prop:
                if c[0] not in dozw: dz.append({"id": c[0], "old": c[1], "new": c[2], "typ": c[3], "stan": "ZOSTAW", "powod": "segment spoza paczki"}); continue
                item=e[idx[c[0]]]
                w = kontrola_wstepna(item, c)
                if w["stan"] != "ZOSTAW" and item.get("strict_spans"):
                    start,stop=w["start"],w["start"]+len(w["old"])
                    if not any(lo<=start<stop<=hi for lo,hi in item["strict_spans"]):
                        w.update(stan="ZOSTAW",powod="zmiana poza potwierdzonym fragmentem")
                if w["stan"] != "ZOSTAW" and any(x["stan"] != "ZOSTAW" and (x["id"], x["start"], x["old"], x["new"]) == (w["id"], w["start"], w["old"], w["new"]) for x in dz): w.update(stan="ZOSTAW", powod="powtórzona propozycja")
                dz.append(w)
        for n, w in enumerate(dz, 1):
            w["id_poprawki"] = f"Z{n}"
            # A judge cannot manufacture Python evidence. Reject these before
            # asking the model, while retaining the suggestion for local review.
            if w["stan"]=="SEDZIA" and not sprawdzalny_dowod(e[idx[w["id"]]],w):
                w.update(stan="ZOSTAW",powod="propozycja bez sprawdzalnego dowodu",propozycja=True)
        def pl(w):
            i = idx[w["id"]]; ok, pow_ = ocen_plec(k, sedziowie[0], e[i], w, e[max(0, i - 3):i], dowody, plec)
            if not ok: w.update(stan="ZOSTAW", powod=pow_)
            else: w["dowod_plci"] = pow_
        list(ex.map(pl, [w for w in dz if w["stan"] == "SEDZIA" and w.get("plec")]))
        for w in dz:
            if w["stan"] == "SEDZIA" and w.get("plec_mn"):
                i = idx[w["id"]]; en = " ".join(x["en"] for x in e[max(0, i - 1):i + 1]); kob, mez = DOWOD_K_MN.search(en), DOWOD_M_MN.search(en)
                if not (kob and not mez if w["plec_mn"] == "K" else mez): w.update(stan="ZOSTAW", powod="brak dowodu płci grupy w EN")
        do = [w for w in dz if w["stan"] == "SEDZIA"]
        def dane(w):
            i = idx[w["id"]]; return {"en": e[i]["en"], "kontekst_en": [x["en"] for x in e[max(0, i - 1):i]], "stary": e[i]["pl"]}
        if postep and do:
            print(f"{postep if isinstance(postep,str) else 'Korekta'} | walidacja {len(do)} propozycji",file=sys.stderr,flush=True)
        # Keep both blind comparison orders, with at most four independent pairs.
        size=max(1,min(4,paczka_sedzi))
        list(ex.map(lambda g: osadz(k, sedziowie, g, dane), [do[i:i + size] for i in range(0, len(do), size)]))
        for w in dz:
            if w["stan"] == "ZAPISZ": w["dowod"] = sprawdzalny_dowod(e[idx[w["id"]]], w)
            if tylko_dowod and w["stan"] == "ZAPISZ" and not w["dowod"]: w.update(stan="ZOSTAW", powod="propozycja bez sprawdzalnego dowodu", propozycja=True)
        if kontrola: list(ex.map(lambda w: kontrola_samodzielna(k, sedziowie[0], w, dane), [w for w in do if w["stan"] == "ZAPISZ"]))
    teksty = {x["id"]: x["pl"] for x in e}; grupy = collections.defaultdict(list)
    for w in dz:
        if w["stan"] == "ZAPISZ": grupy[w["id"]].append(w)
    for i, g in grupy.items():
        kon, wyb = -1, []
        for w in sorted(g, key=lambda w: w["start"]):
            if w["start"] < kon: w.update(stan="ZOSTAW", powod="nakłada się na przyjętą zmianę"); continue
            kon = w["start"] + len(w["old"]); wyb.append(w)
        for w in reversed(wyb): teksty[i] = teksty[i][:w["start"]] + w["new"] + teksty[i][w["start"] + len(w["old"]):]
    slowa = sum(len(x["pl"].split()) for x in e); zap = sum(w["stan"] == "ZAPISZ" for w in dz); baza = max(slowa, slowa_dokumentu or 0); na1000 = 1000 * zap / max(1, baza)
    hamulec = baza >= 1000 and na1000 > prog
    if hamulec: teksty = {x["id"]: x["pl"] for x in e}
    for w in dz: w.pop("po", None)
    pods = {"slowa_pl": slowa, "slowa_hamulca": baza, "propozycje": len(dz), "zapisane": 0 if hamulec else zap, "pozostawione": len(dz) - (0 if hamulec else zap), "zmiany_na_1000_slow": round(na1000, 2), "hamulec_dokumentu": hamulec,
            "nieudane_segmenty": len(nieudane), "nieaktywne_segmenty": sum(not x.get("aktywny", True) for x in e), "sekundy": round(time.perf_counter() - t0, 2), "powody": dict(collections.Counter(re.sub(r":.*", "", w["powod"]) for w in dz)), "model": dict(k.stat)}
    pods["paczki_planowane"]=len(paczki)
    return teksty, dz, nieudane, pods
