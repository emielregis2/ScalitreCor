"""ScalitreCor pre-release: targeted correction using the local diagnostic report."""
import argparse, csv, datetime, difflib, hashlib, json, os, re, sys, tempfile, time
import llm_runtime
import raporty_lokalne as R
import codecs
from pathlib import Path
from collections import Counter
from korekta.deterministyczna import Dictionary, deterministic
DEFAULT_MODEL="gemma-4-26b-a4b-heretic"
SIGNATURE="ScalitreCor.DIAGNOSTYKA"
REPORT="raport_diagnostyczny.json"
SAFE_ERRORS=("Report changed during processing","Document safety threshold triggered","Unflagged text modification","Invalid line modification","Input changed during processing","Unexpected output alteration","Unknown failed task","Failed task modified its line")

def atomic_replace_retry(src,dst,replace=None,sleep=None):
    """Retry transient Windows/Dropbox sharing violations without touching input files."""
    replace=replace or os.replace
    sleep=sleep or time.sleep
    delays=(.10,.25,.5,1,2,3,4)
    for attempt in range(len(delays)+1):
        try:
            replace(src,dst)
            return
        except OSError as exc:
            if not (isinstance(exc,PermissionError) or getattr(exc,"winerror",None) in (5,32,33)) or attempt==len(delays):
                raise
            if attempt==0:print("Zapis raportu chwilowo zablokowany; ponawiam probe.",flush=True)
            sleep(delays[attempt])

def publish_report(src,dst):
    try:
        atomic_replace_retry(src,dst)
        return dst
    except PermissionError:
        # Existing report can remain locked by sync/preview; keep it intact and
        # publish a new, clearly dated report rather than losing correction progress.
        if not dst.is_file():raise
        alternate=dst.with_name(dst.stem+"_wznowiony_"+datetime.datetime.now().strftime("%H%M%S-%f")+dst.suffix)
        atomic_replace_retry(src,alternate)
        print("Zapisano raport pod nowa nazwa: "+alternate.name,flush=True)
        return alternate

def plain(p):
    return not p.is_symlink() and not getattr(p,"is_junction",lambda:False)()

def checked_path(folder, value, kind):
    p=Path(value)
    if p.is_absolute() or ".." in p.parts or len(p.parts)>2: raise ValueError("Invalid report path")
    if len(p.parts)==2 and (kind!="en" or p.parts[0]!="org"):raise ValueError("Invalid source folder")
    q=folder/p
    if not q.is_file() or not plain(q) or not plain(q.parent):raise ValueError("Source unavailable")
    return q

def read_document(folder, d, previous=None):
    f=d["pliki"]
    en=checked_path(folder,f["en"]["sciezka"],"en")
    pl=checked_path(folder,f["pl"]["sciezka"],"pl")
    if not pl.name.lower().endswith(" pl.txt") or en.name.casefold()!=(pl.name[:-7]+".txt").casefold():
        raise ValueError("Invalid EN/PL pair")
    a,b=en.read_bytes(),pl.read_bytes()
    if hashlib.sha256(a).hexdigest()!=f["en"]["sha256"]:raise ValueError("Stale diagnostic report")
    if hashlib.sha256(b).hexdigest()!=f["pl"]["sha256"]:
        # Published PL may differ from the diagnostic snapshot. Only the exact
        # recorded CORE output and byte-identical archived snapshot qualify.
        previous=previous or {}
        if hashlib.sha256(b).hexdigest()!=previous.get("output_sha256"):raise ValueError("Stale diagnostic report")
        backup=technical_backup(folder,pl,f["pl"]["sha256"])
        if not backup.is_file() or not plain(backup):raise ValueError("Missing original PL backup")
        b=backup.read_bytes()
        if hashlib.sha256(b).hexdigest()!=f["pl"]["sha256"]:raise ValueError("Stale diagnostic report")
    return en,pl,a,b

def technical_backup(folder,pl,digest,create=False):
    tech=folder/"tech"
    if not plain(tech) or (tech.exists() and not tech.is_dir()):raise ValueError("Invalid tech folder")
    if create:tech.mkdir(exist_ok=True)
    simple=tech/pl.name
    if not plain(simple):raise ValueError("Invalid technical backup")
    if not simple.exists() or (simple.is_file() and hashlib.sha256(simple.read_bytes()).hexdigest()==digest):
        return simple
    version=tech/(pl.stem+"_"+digest+".txt")
    if not plain(version) or (version.exists() and not version.is_file()):raise ValueError("Invalid technical backup")
    return version

def replace_translation(folder,pl,baseline,current,corrected):
    """Archive the diagnostic PL bytes before an atomic, validated publication."""
    if not plain(pl) or not pl.is_file() or pl.read_bytes()!=current:raise ValueError("Input changed during processing")
    if current==corrected:return None
    digest=hashlib.sha256(baseline).hexdigest()
    backup=technical_backup(folder,pl,digest,create=True)
    if not backup.exists():
        with backup.open("xb") as f:
            try:f.write(baseline);f.flush();os.fsync(f.fileno())
            except BaseException:
                f.close();backup.unlink(missing_ok=True);raise
    if backup.read_bytes()!=baseline:raise ValueError("Invalid technical backup")
    tmp=None
    try:
        # Same volume; never truncate the live file.
        with tempfile.NamedTemporaryFile(dir=folder,prefix=".Scalitre_publish_",suffix=".tmp",delete=False) as f:
            tmp=Path(f.name);f.write(corrected);f.flush();os.fsync(f.fileno())
        if not plain(pl) or pl.read_bytes()!=current:raise ValueError("Input changed during processing")
        def checked_replace(src,dst):
            if not plain(dst) or dst.read_bytes()!=current:raise ValueError("Input changed during processing")
            os.replace(src,dst)
        atomic_replace_retry(tmp,pl,replace=checked_replace)
        if pl.read_bytes()!=corrected:raise ValueError("Unexpected output alteration")
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)
    return backup.name

def recover_publication(folder, row):
    pl=folder/row["file"]
    old=row.get("publication_before_sha256")
    new=row.get("output_sha256")
    if Path(row["file"]).name!=row["file"] or not row["file"].lower().endswith(" pl.txt") or not plain(pl):raise ValueError("Invalid publication path")
    name=row["output"]
    if Path(name).name!=name or not name.endswith("_core.txt"):raise ValueError("Invalid publication output")
    core=folder/"core"/name
    if not plain(core) or not plain(core.parent):raise ValueError("Invalid CORE")
    out=core.read_bytes()
    if hashlib.sha256(out).hexdigest()!=new:raise ValueError("Invalid CORE hash")
    before=pl.read_bytes();h=hashlib.sha256(before).hexdigest()
    digest=row["publication_original_sha256"]
    backup=technical_backup(folder,pl,digest)
    if h==new:
        if not backup.is_file() or hashlib.sha256(backup.read_bytes()).hexdigest()!=digest:raise ValueError("Missing publication backup")
        return backup.name
    if h!=old:raise ValueError("Input changed during processing")
    baseline=before if h==digest else backup.read_bytes()
    if hashlib.sha256(baseline).hexdigest()!=digest:raise ValueError("Invalid technical backup")
    return replace_translation(folder,pl,baseline,before,out)

def encoding_for(raw,declared=None):
    """Use the diagnostic codec and exact BOM. Never decode with replacement."""
    if raw.startswith(codecs.BOM_UTF32_LE):return "utf-32-le",codecs.BOM_UTF32_LE
    if raw.startswith(codecs.BOM_UTF32_BE):return "utf-32-be",codecs.BOM_UTF32_BE
    if raw.startswith(codecs.BOM_UTF16_LE):return "utf-16-le",codecs.BOM_UTF16_LE
    if raw.startswith(codecs.BOM_UTF16_BE):return "utf-16-be",codecs.BOM_UTF16_BE
    if raw.startswith(codecs.BOM_UTF8):return "utf-8",codecs.BOM_UTF8
    name=(declared or "utf-8-sig").lower().replace("_","-")
    if name not in ("utf-8","utf-8-sig","cp1250","cp1252","windows-1250","windows-1252","utf-16-le","utf-16-be","utf-32-le","utf-32-be"):
        raise ValueError("Unsupported or lossy diagnostic encoding")
    if name=="utf-8-sig":name="utf-8"
    return name,b""

def text_lines(raw,declared=None):
    codec,bom=encoding_for(raw,declared)
    return raw[len(bom):].decode(codec,errors="strict").split("\n")

def encode_lines(lines,raw,declared=None):
    codec,bom=encoding_for(raw,declared)
    value="\n".join(lines)
    try:return bom+value.encode(codec,errors="strict"),codec
    except UnicodeEncodeError:
        # Only the new CORE may be upgraded to lossless UTF-8. Inputs stay byte-identical.
        return codecs.BOM_UTF8+value.encode("utf-8"),"utf-8-sig"

def latest_retry(folder,report_hash):
    """Pick only a completed report for the exact same diagnostic snapshot."""
    candidates=R.correction_reports(folder,report_hash)
    candidates=[(p,r) for p,r in candidates if r.get("status") in ("PRE_RELEASE_PARTIAL","PRE_RELEASE_COMPLETE","NO_NEW_DOCUMENTS") or (r.get("schema")==2 and r.get("status")=="PRE_RELEASE")]
    if candidates:
        rows=[]
        for p,r in candidates:rows=R.merge_rows(rows,r.get("documents",[]))
        p,r=candidates[-1]
        return p,{**r,"documents":rows}
    raise ValueError("Brak zakonczonego raportu korekty zgodnego z aktualna diagnostyka.")

def retry_candidates(report):
    result={}
    for row in report.get("documents",[]):
        name=row.get("file")
        if not isinstance(name,str) or not name:continue
        status=row.get("status")
        terminal={x["line"] for x in row.get("failed_details",[]) if isinstance(x,dict) and x.get("terminal") and type(x.get("line")) is int and x["line"]>0}
        failed={x["line"] for x in row.get("failed_details",[]) if isinstance(x,dict) and type(x.get("line")) is int and x["line"]>0}-terminal
        if row.get("publication") in ("PREPARED","FAILED"):
            result[name.casefold()]=(row,failed or None)
        elif status in ("ERROR","WAITING_LLM") and row.get("task_lines") and not row.get("output"):
            # No CORE was published: the entire previously selected transaction failed.
            lines={x for x in row["task_lines"] if type(x) is int and x>0}-terminal
            if lines:result[name.casefold()]=(row,lines)
        elif status in ("RETRY","REVIEW","ERROR","WAITING_LLM") and failed:
            result[name.casefold()]=(row,failed)
        elif status=="SKIPPED" and (row.get("reason")=="ENCODING_INVALID" or (row.get("reason")=="INVALID_OR_STALE_PAIR" and "codec can't decode" in str(row.get("error")))):
            # Failed before any model task was started.
            result[name.casefold()]=(row,None)
    return result

def result_summary(rows):
    reasons=Counter()
    for x in rows:
        if x.get("status") in ("SKIPPED","ERROR","WAITING_LLM"):
            reasons[x.get("reason") or x.get("error") or "UNKNOWN"]+=1
        for detail in x.get("failed_details",[]):reasons[detail.get("code","UNKNOWN")]+=1
    return {"core":sum(bool(x.get("output")) for x in rows),
            "changes":sum(x.get("changes",0) for x in rows if x.get("output")),
            "no_tasks":sum(x.get("status")=="NO_CONFIRMED_TASKS" for x in rows),
            "existing":sum(x.get("status")=="EXISTS" for x in rows),
            "blocked":sum(x.get("status") in ("SKIPPED","ERROR","WAITING_LLM") for x in rows),
            "failed":sum(x.get("failed_tasks",0) for x in rows),
            "terminal":sum(bool(d.get("terminal")) for x in rows for d in x.get("failed_details",[])),
            "pending":sum(x.get("propozycje_odlozone",0) for x in rows),
            "published":sum(x.get("publication")=="PUBLISHED" for x in rows),"publication_failed":sum(x.get("publication") in ("FAILED","PREPARED") for x in rows),"retry_docs":len(retry_candidates({"documents":rows})),"reasons":dict(reasons)}

def polish_summary(stats):
    labels={"ENCODING_INVALID":"kodowanie tekstu","INVALID_OR_STALE_PAIR":"nieaktualna lub niepoprawna para",
            "NO_ORIGINAL":"brak oryginalu","DIAGNOSTIC_HOLD":"wstrzymanie diagnostyczne","SCOPE_LIMIT":"limit zakresu",
            "OUTPUT_TRUNCATED":"ucięta odpowiedź LLM","MULTIPLE_JSON_VALUES":"kilka odpowiedzi JSON",
            "INVALID_JSON":"niepoprawny JSON","TEXT_AFTER_JSON":"tekst po JSON","DUPLICATE_KEY":"powtórzony klucz JSON",
            "UNEXPECTED_CHANNEL":"nieoczekiwany kanal","NOT_A_LIST":"nieprawidłowy format",
            "OTHER_FORMAT_ERROR":"inny błąd formatu","RESIDUAL_TASKS_NOT_PUBLISHED":"oczekuje na LLM",
            "RETRY_BASE_MISMATCH":"zmieniony CORE lub pozycja zadania","RETRY_LINE_UNAVAILABLE":"brak pozycji zadania"}
    text=f"CORE: {stats['core']} | Poprawki: {stats['changes']} | Bez zadań: {stats['no_tasks']} | Gotowe wcześniej: {stats['existing']} | Wstrzymane: {stats['blocked']} | Nieudane zadania: {stats['failed']} | Propozycje: {stats['pending']}."
    if stats.get("terminal"):text+=f" Pozostawiono bez zmian po ostatniej probie: {stats['terminal']} zadan."
    if stats.get("published"):text+=f" Zaktualizowano tlumaczenia: {stats['published']}."
    if stats.get("publication_failed"):text+=f" Nieudana publikacja: {stats['publication_failed']}."
    if stats["reasons"]:text+=" Przyczyny: "+", ".join(f"{labels.get(k,k)}: {v}" for k,v in sorted(stats["reasons"].items()))+"."
    if stats["retry_docs"]:text+=f" Do ponowienia: {stats['retry_docs']} dokumentów."
    return text


def confirmed_findings(job, findings):
    """Only confirmed repairable findings; no speculative omission insertion."""
    out=[]
    for ident in job.get("wyniki",[]):
        w=findings.get(ident,{})
        if w.get("status")!="POTWIERDZONY":continue
        action=w.get("dzialanie")
        if action=="POPRAWKA_LLM" or (action=="UZUPELNIENIE_LLM" and w.get("detektor")=="nieprzetlumaczone" and w.get("typ")=="fragment_skopiowany_z_EN") or (action=="PONOWNE_TLUMACZENIE_AKAPITU" and w.get("detektor")=="petle" and w.get("typ")=="petla_frazy"):
            out.append(w)
    return out

def targets(d, en, pl):
    jobs={}; skipped=0
    findings={x["id"]:x for x in d["wyniki"]}
    for j in d["zadania_llm"]:
        actions=j.get("dzialania",[])
        related=confirmed_findings(j,findings)
        if not related:continue
        ln=j["linia_pl"]; ens=j["linie_en"]
        if not isinstance(ln,int) or not 1<=ln<=len(pl) or not ens or any(not isinstance(n,int) or not 1<=n<=len(en) for n in ens):
            skipped+=1;continue
        if not pl[ln-1].strip() or len(pl[ln-1].split())>500:skipped+=1;continue
        source="\n".join(en[n-1].rstrip("\r") for n in ens)
        if not source.strip() or len(source.split())>700:skipped+=1;continue
        line=pl[ln-1].rstrip("\r")
        ordinary=[w for w in related if w.get("dzialanie")=="POPRAWKA_LLM"]
        proofs=[];spans=[];verified=list(ordinary)
        for w in related:
            action=w.get("dzialanie")
            if action=="POPRAWKA_LLM":continue
            pos=w.get("pl") or {}
            lo,hi=pos.get("od"),pos.get("do")
            if pos.get("linia")!=ln or type(lo) is not int or type(hi) is not int or not 0<=lo<hi<=len(line):
                skipped+=1;continue
            fragment=line[lo:hi]
            # Confirm the reference is still visible in the hash-verified input.
            if action=="UZUPELNIENIE_LLM":
                norm=lambda v:re.findall(r"[^\W_]+",v.casefold())
                fw,ew=norm(fragment),norm(source)
                if len(fw)<4 or not any(ew[i:i+len(fw)]==fw for i in range(len(ew)-len(fw)+1)):
                    skipped+=1;continue
                op="PRZETLUMACZ_FRAGMENT";ref=fragment
            else:
                if not w.get("dowody",{}).get("powtorzen",0)>=4:
                    skipped+=1;continue
                op="USUN_POWTORZENIE";ref=source
            proofs.append({"typ":w["typ"],"pl":[fragment],"en":[ref],"oczekiwane":{"operacja":op}})
            spans.append((lo,hi));verified.append(w)
        if not verified:continue
        hints=[w["detektor"]+"."+w["typ"] for w in verified]
        jobs[ln]={"id":str(ln),"en":source,"pl":line,"aktywny":True,"sygnal":hints,"en_lines":ens,"priority":0}
        if proofs:jobs[ln]["dowody"]=proofs[:4]
        if not ordinary:jobs[ln]["strict_spans"]=spans
    return jobs,skipped

def report_scope(report):
    """Estimate scope relative to the diagnosed corpus, not held documents' tasks."""
    if report.get("program")!=SIGNATURE or report.get("format")!="1.0":raise ValueError("Unsupported diagnostic report")
    if report.get("stan") not in ("DIAGNOSTYKA_ZAKONCZONA","NIEPELNY"):raise ValueError("Invalid diagnostic status")
    docs=report["dokumenty"]
    words=report["podsumowanie"]["slow_pl"]
    if type(words) is not int or words<=0 or not isinstance(docs,list):raise ValueError("Invalid diagnostic totals")
    passed=[d for d in docs if d.get("kwalifikacja_llm")=="KANDYDAT_DO_WERYFIKACJI"]
    requested=0
    for d in passed:
        unique={}
        findings={x["id"]:x for x in d.get("wyniki",[])}
        for j in d.get("zadania_llm",[]):
            if type(j.get("linia_pl")) is int and confirmed_findings(j,findings):unique[j["linia_pl"]]=j.get("slow_pl",0)
        requested+=sum(unique.values())
    eligible_words=sum(d.get("podsumowanie",{}).get("slow_pl",0) for d in passed)
    if type(requested) is not int or requested<0:raise ValueError("Invalid eligible totals")
    return {"words":words,"requested":requested,"pct":100*requested/max(1,eligible_words),
            "corpus_pct":100*requested/words,"eligible_words":eligible_words,"eligible_pct":100*requested/max(1,eligible_words),
            "eligible_docs":len(passed),"held_docs":len(docs)-len(passed)+len(report.get("brakujace_pary",[]))}

def failure_code(reason):
    """Fixed code for a failed model task; never copies model or document text into the report."""
    s=str(reason)
    for key,code in (("ucięta","OUTPUT_TRUNCATED"),("więcej niż jedna","MULTIPLE_JSON_VALUES"),("tekst po wartości","TEXT_AFTER_JSON"),("nieoczekiwany kanał","UNEXPECTED_CHANNEL"),("nie jest tablica","NOT_A_LIST"),("powtórzony klucz","DUPLICATE_KEY"),("niedozwolona stała","INVALID_CONSTANT")):
        if key in s:return code
    return "INVALID_JSON" if any(k in s for k in ("Expecting","Extra data","Unterminated","Invalid")) else "OTHER_FORMAT_ERROR"

def doc_name(d):
    return d.get("pliki",{}).get("pl",{}).get("sciezka") or d.get("nazwa","?")

def prepare(d,es,ps,dictionary):
    updated,edits,_=deterministic(d,es,ps,dictionary)
    if edits:
        # Re-run the same diagnostic framework only for changed documents.
        from diagnostyka import diagnostyka as diag
        fresh=diag.diagnozuj("\n".join(es),"\n".join(updated),d.get("nazwa",""))
        previous=d.get("detektory",{})
        if any(v.get("stan")=="OK" and fresh["detektory"].get(k,{}).get("stan")!="OK" for k,v in previous.items()):
            raise ValueError("Re-diagnosis unavailable")
        if fresh["dopasowanie"]["wymaga_uwagi"]:raise ValueError("Re-diagnosis alignment requires review")
        jobs,skipped=targets(fresh,es,updated)
    else:
        jobs,skipped=targets(d,es,updated)
    return updated,edits,jobs,skipped

def run(folder,model,limit=5.0,watki=2,engine=None,audit=False,python_only=False,plan_only=False,retry_only=False,publish=False):
    folder=Path(folder).resolve(strict=True)
    rp=R.diagnostic(folder)
    if not rp.is_file() or not plain(rp):raise ValueError("Missing diagnostic report; run DIAGNOSTYKA first.")
    if not plan_only and rp.parent==folder and R.known(rp,SIGNATURE):
        dest=R.org(folder,create=True)/REPORT
        if not dest.exists():
            atomic_replace_retry(rp,dest)
            rp=dest
    raw=rp.read_bytes()
    report_hash=hashlib.sha256(raw).hexdigest()
    report=json.loads(raw)
    estimate=report_scope(report)
    if not 0<limit<=20:raise ValueError("Invalid threshold")
    docs=report["dokumenty"];words=estimate["words"]
    retry_report=None;retry={};retry_base={};previous_rows=[]
    previous_reports=R.correction_reports(folder,report_hash)
    for _,old in previous_reports:previous_rows=R.merge_rows(previous_rows,old.get('documents',[]))
    publish=publish and not audit
    recovered_publications=0
    if publish and not plan_only:
        for old_row in previous_rows:
            if old_row.get("publication") not in ("PREPARED","FAILED"):continue
            try:
                old_row["tech_backup"]=recover_publication(folder,old_row)
                old_row["publication"]="PUBLISHED"
                recovered_publications+=1
            except (OSError,ValueError,KeyError) as exc:
                old_row["publication"]="FAILED"
                print("UWAGA: ponowienie publikacji zablokowane: "+type(exc).__name__,flush=True)
    if recovered_publications:print(f"PUBLIKACJA: wznowiono {recovered_publications} plikow bez modelu.",flush=True)
    previous_by_name={r["file"].casefold():r for r in previous_rows if isinstance(r.get("file"),str)}
    if retry_only:
        retry_report,previous=latest_retry(folder,report_hash)
        retry=retry_candidates({**previous,"documents":previous_rows})
        print(f"PONOWIENIE: {len(retry)} dokumentow z raportu {retry_report.name}",flush=True)
    core=folder/"core"
    if (core.exists() or core.is_symlink()) and (not core.is_dir() or not plain(core)):raise ValueError("Invalid core folder")
    results=[r for r in previous_rows if any(d.get("terminal") for d in r.get("failed_details",[]))] if retry_only and not retry else []
    stamp=datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    report_dir=R.org(folder,create=not plan_only)
    output_report=report_dir/R.CORRECTION
    if output_report.exists() and not R.known(output_report,"ScalitreCor.KOREKTA"):raise ValueError("Unknown correction report")
    portion=0.0;actual=0;eligible_words=0;requested_actual=0;overall="PRE_RELEASE";deferred_by_doc={};short_exceptions=0
    journal_path=None;connection_lost=False
    suggestions=[];audit_rows=[];py_counts=Counter()
    proposal_path=report_dir/f"propozycje_korekty_llm_{stamp}.json"
    audit_path=report_dir/f"ocena_korekty_llm_{stamp}.csv"
    def save_private():
        nonlocal proposal_path,audit_path
        if suggestions:
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=report_dir,prefix=".propozycje_",suffix=".tmp",delete=False) as f:
                tmp=Path(f.name);json.dump({"program":"ScalitreCor.PROPOZYCJE","model":model,"diagnostic_sha256":report_hash,"propozycje":suggestions},f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
            try:proposal_path=publish_report(tmp,proposal_path)
            finally:tmp.unlink(missing_ok=True)
        if audit and audit_rows:
            fields=["nr","plik","linia","en","pl_przed","pl_po","fragment_przed","fragment_po","dowod","ocena"]
            with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8-sig",newline="",dir=report_dir,prefix=".ocena_",suffix=".tmp",delete=False) as f:
                tmp=Path(f.name);writer=csv.DictWriter(f,fieldnames=fields,delimiter=";");writer.writeheader()
                def cell(v):return chr(39)+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
                for i,r in enumerate(audit_rows,1):writer.writerow({"nr":i,**{k:cell(v) for k,v in r.items()}})
                f.flush();os.fsync(f.fileno())
            try:audit_path=publish_report(tmp,audit_path)
            finally:tmp.unlink(missing_ok=True)
    def save_report():
        nonlocal output_report
        aggregate=R.merge_rows(previous_rows,results)
        payload={"schema":2,"run_id":stamp,"program":"ScalitreCor.KOREKTA","status":overall,"model":model,"diagnostic_sha256":report_hash,
                 "scope_pct":round(portion,4),"scope_words":actual,"diagnosed_words":words,"eligible_words":eligible_words,
                 "corpus_scope_pct":round(100*actual/max(1,words),4),"requested_words":requested_actual,
                 "deferred_tasks":sum(deferred_by_doc.values()),"short_document_exceptions":short_exceptions,
                 "changed_words":sum(x.get("changed_words",0) for x in results if x.get("output")),
                 "context_words_pl":sum(x.get("context_words_pl",0) for x in results),
                 "context_words_en":sum(x.get("context_words_en",0) for x in results),
                 "estimated_scope_pct":round(estimate["pct"],4),"estimated_corpus_pct":round(estimate["corpus_pct"],4),
                 "resume_journal":journal_path.name if journal_path and journal_path.exists() else None,
                 "tryb":"PYTHON_NAJPIERW_2.4",
                 "python_plan":dict(py_counts),
                 "python_changes":sum(x.get("python_changes",0) for x in results if x.get("output")),
                 "python_only":python_only,"retry_only":retry_only,"retry_from":retry_report.name if retry_report else None,"summary":result_summary(aggregate),"last_run_summary":result_summary(results),"propozycje_odlozone":len(suggestions),
                 "plik_propozycji":proposal_path.name if proposal_path.exists() else None,
                 "failed_tasks":sum(x.get("failed_tasks",0) for x in results),
                 "plik_oceny_lokalnej":audit_path.name if audit_path.exists() else None,
                 "documents":aggregate,"previous_report_files":[p.name for p,_ in previous_reports]}
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=report_dir,prefix=".raport_korekty_",suffix=".tmp",delete=False) as f:
            tmp=Path(f.name);json.dump(payload,f,ensure_ascii=False,indent=2);f.flush();os.fsync(f.fileno())
        try:output_report=publish_report(tmp,report_dir/R.CORRECTION)
        finally:tmp.unlink(missing_ok=True)
        if output_report==report_dir/R.CORRECTION and overall!="PRE_RELEASE":
            for old_path,old_report in R.correction_reports(folder,report_hash):
                if old_path==output_report:continue
                if old_report.get("plik_propozycji") or old_report.get("plik_oceny_lokalnej"):continue
                try:old_path.unlink()
                except OSError:pass
    for name in ([] if retry_only else report.get("brakujace_pary",[])):
        results.append({"file":name,"status":"SKIPPED","reason":"NO_ORIGINAL","tasks":0,"changes":0})
    verified=[];root_bytes={}
    dictionary=Dictionary()
    seen=set()
    for d in docs:
        row={"file":doc_name(d),"status":"SKIPPED","tasks":0,"changes":0}
        selection=retry.get(str(row["file"]).casefold()) if retry_only else None
        if retry_only and selection is None:continue
        if d.get("kwalifikacja_llm")!="KANDYDAT_DO_WERYFIKACJI":
            row["reason"]="DIAGNOSTIC_HOLD";results.append(row);continue
        try:
            old_row=previous_by_name.get(str(row["file"]).casefold(),{})
            if not retry_only and any(x.get("terminal") for x in old_row.get("failed_details",[])) and old_row.get("publication") not in ("PREPARED","FAILED"):
                results.append(old_row);continue
            if old_row.get("publication") in ("PREPARED","FAILED"):
                results.append(old_row);continue
            en,pl,a,b=read_document(folder,d,old_row)
            root_bytes[pl.name]=pl.read_bytes()
            # Recheck the live snapshot after reading the archived baseline.
            if root_bytes[pl.name]!=b and hashlib.sha256(root_bytes[pl.name]).hexdigest()!=old_row.get("output_sha256"):
                raise ValueError("Input changed during processing")
            key=pl.name.casefold()
            if key in seen:raise ValueError("Duplicate diagnostic pair")
            seen.add(key)
            output=core/(pl.stem+"_core.txt")
            prior,only=selection if selection else ({},None)
            base_path=None
            if prior.get("output"):
                old=prior["output"]
                if not isinstance(old,str) or Path(old).name!=old or not re.fullmatch(re.escape(pl.stem)+r"(?:_ponowienie_\d{8}-\d{6}-\d{6})?_core\.txt",old,re.I):
                    raise ValueError("Invalid previous CORE path")
                base_path=core/old
                if not base_path.is_file() or not plain(base_path):raise ValueError("Previous CORE unavailable")
            if not plan_only and not base_path and (output.exists() or output.is_symlink()):
                row.update(status="EXISTS",reason="CORE_ALREADY_EXISTS");results.append(row);continue
            enc_en=d["pliki"]["en"].get("kodowanie")
            enc_pl=d["pliki"]["pl"].get("kodowanie")
            es,original_ps=text_lines(a,enc_en),text_lines(b,enc_pl)
            ps,pyedits,jobs,skipped=prepare(d,es,original_ps,dictionary)
            if selection and only is not None:
                # The previous report determines exactly which model lines may be retried.
                missing=only-set(jobs)
                if missing:
                    row.update(reason="RETRY_LINE_UNAVAILABLE",failed_details=[{"line":n,"code":"RETRY_LINE_UNAVAILABLE"} for n in sorted(missing)])
                    results.append(row);continue
                jobs={n:j for n,j in jobs.items() if n in only}
                skipped=0
                pyedits=[e for e in pyedits if e["line"] in only]
                ps=[v if n in only else original_ps[n-1] for n,v in enumerate(ps,1)]
            if base_path:
                base=base_path.read_bytes()
                if prior.get("output_sha256") and hashlib.sha256(base).hexdigest()!=prior["output_sha256"]:
                    row["reason"]="RETRY_BASE_MISMATCH";results.append(row);continue
                base_enc=prior.get("output_encoding") or enc_pl
                old_lines=text_lines(base,base_enc)
                if len(old_lines)!=len(original_ps) or any(old_lines[n-1].rstrip("\r")!=j["pl"] for n,j in jobs.items()):
                    row["reason"]="RETRY_BASE_MISMATCH";results.append(row);continue
                ps=list(old_lines);pyedits=[]
                retry_base[pl.name]=(base_path,base,base_enc,list(old_lines))

            if not jobs and not pyedits:
                row.update(status="NO_CONFIRMED_TASKS",reason="NO_SAFE_CONFIRMED_TARGETS")
                results.append(row);continue
            verified.append((d,en,pl,a,b,es,ps,jobs,skipped,pyedits))
        except (OSError,ValueError,TypeError,KeyError) as exc:
            row["reason"]="ENCODING_INVALID" if isinstance(exc,UnicodeError) or str(exc)=="Unsupported or lossy diagnostic encoding" else "INVALID_OR_STALE_PAIR"
            row["error"]=str(exc);results.append(row)
    # Prioritize confirmed -> high -> medium. Enforce both budgets without
    # sending any line twice. A short document may get one task only if the
    # whole eligible-folder budget still permits it; the report records this.
    doc_words=[sum(len(l.split()) for l in x[6]) for x in verified]
    eligible_words=sum(doc_words)
    requested_actual=sum(len(j["pl"].split()) for x in verified for j in x[7].values())
    folder_budget=int(eligible_words*limit/100)
    doc_budgets=[int(n*limit/100) for n in doc_words]
    doc_used=[0]*len(verified); chosen=[set() for _ in verified]
    all_jobs=sorted((j["priority"],i,n,len(j["pl"].split())) for i,x in enumerate(verified) for n,j in x[7].items())
    for _,i,n,cost in all_jobs:
        if actual+cost>folder_budget:continue
        exception=doc_used[i]+cost>doc_budgets[i]
        if exception and (chosen[i] or doc_words[i]>=200):continue
        chosen[i].add(n);doc_used[i]+=cost;actual+=cost
        if exception:short_exceptions+=1
    selected=[]
    for i,x in enumerate(verified):
        original_jobs=x[7];keep={n:j for n,j in original_jobs.items() if n in chosen[i]}
        deferred=len(original_jobs)-len(keep)
        if deferred:deferred_by_doc[x[2].name]=deferred
        if original_jobs and not keep and not x[9]:
            results.append({"file":x[2].name,"status":"SKIPPED","reason":"SCOPE_LIMIT","tasks":0,"deferred_tasks":deferred,"changes":0})
            continue
        selected.append(x[:7]+(keep,x[8]+deferred,x[9]))
    verified=selected
    portion=100*actual/max(1,eligible_words)
    py_counts=Counter(e["type"] for x in verified for e in x[9])
    print("PYTHON PLAN: "+json.dumps({"edits":sum(py_counts.values()),"types":dict(py_counts),"llm_lines":sum(len(x[7]) for x in verified)},ensure_ascii=True),flush=True)
    print(f"LLM PLAN: {len(verified)} qualified documents, {actual}/{eligible_words} eligible words ({portion:.2f}%), {100*actual/max(1,words):.2f}% of diagnosed corpus, {sum(deferred_by_doc.values())} deferred tasks, {sum(x['status']=='SKIPPED' for x in results)} blocked",flush=True)
    if plan_only:return 0
    if not verified:
        overall="NO_NEW_DOCUMENTS";save_report()
        print("LLM SUMMARY: "+json.dumps(result_summary(results),ensure_ascii=True),flush=True)
        print("PODSUMOWANIE: "+polish_summary(result_summary(results)),flush=True)
        print(f"LLM COMPLETE: no new documents. Report: {output_report.name}",flush=True)
        return 2 if any(x["status"] in ("SKIPPED","ERROR","REVIEW","RETRY","RETRY_EXHAUSTED","WAITING_LLM") or x.get("publication") in ("FAILED","PREPARED") for x in results) else 0
    real_engine=engine is None
    if real_engine and not python_only and any(x[7] for x in verified):
        from korekta import autonom, szybka
        ready,reason=llm_runtime.ensure_model(model,lambda msg:print(msg,flush=True))
        python_only=not ready
        if python_only:print("PYTHON ONLY: "+reason+" Dokumenty z pozostalymi zadaniami poczekaja na LLM.",flush=True)
        if not python_only and any(x[7] for x in verified):
            engine_hash=hashlib.sha256(Path(autonom.__file__).read_bytes()+Path(szybka.__file__).read_bytes()+Path(__file__).with_name("korekta").joinpath("deterministyczna.py").read_bytes()).hexdigest()
            journal_key=hashlib.sha256((report_hash+"|"+model+"|"+engine_hash+("|retry|"+retry_report.name if retry_report else "")).encode()).hexdigest()[:24]
            journal_path=report_dir/f"_Scalitre_llm_dziennik_{journal_key}.jsonl"
            legacy_journal=folder/journal_path.name
            if not journal_path.exists() and legacy_journal.is_file() and plain(legacy_journal):atomic_replace_retry(legacy_journal,journal_path)
            if not plain(journal_path) or (journal_path.exists() and not journal_path.is_file()):raise ValueError("Invalid local LLM journal")
        client=autonom.Klient("http://127.0.0.1:1234",dziennik=journal_path)
        def engine(items,document_words):
            return szybka.koryguj(client,items,model,[model],watki=watki,postep=f"Dokument {i}/{len(verified)}",slowa_dokumentu=document_words,tylko_dowod=True,ostatnia_proba=retry_only)
    core.mkdir(exist_ok=True)
    save_report()
    for i,(d,en,pl,a,b,es,ps,jobs,skipped,pyedits) in enumerate(verified,1):
        previous_base=retry_base.get(pl.name)
        output=core/(f"{pl.stem}_ponowienie_{stamp}_core.txt" if previous_base else pl.stem+"_core.txt")
        row={"file":pl.name,"task_lines":sorted(jobs),"tasks":len(jobs),"unhandled_tasks":skipped,"deferred_tasks":deferred_by_doc.get(pl.name,0),"changes":0,"changed_words":0}
        row["python_changes"]=len(pyedits)
        row["python_types"]=dict(Counter(e["type"] for e in pyedits))
        row["python_lines"]=sorted({e["line"] for e in pyedits})
        row["changes"]=len(row["python_lines"])
        if python_only and (jobs or skipped):
            row.update(status="WAITING_LLM",reason="RESIDUAL_TASKS_NOT_PUBLISHED",changes=0)
            if previous_base:
                row["failed_details"]=[{"line":n,"code":"WAITING_LLM"} for n in sorted(jobs)]
                row["output"]=previous_base[0].name
                row["output_sha256"]=hashlib.sha256(previous_base[1]).hexdigest()
                row["output_encoding"]=previous_base[2]
            results.append(row);save_report();continue
        if output.exists() or output.is_symlink():
            row["status"]="EXISTS";results.append(row);save_report();continue
        try:
            if hashlib.sha256(rp.read_bytes()).hexdigest()!=report_hash:raise ValueError("Report changed during processing")
            if jobs:
                # Supply adjacent context only; only report-selected lines are active.
                ctx={}
                for n,j in jobs.items():
                    lo=min(j["en_lines"]);hi=max(j["en_lines"])
                    for m,k in ((n-1,lo-1),(n+1,hi+1)):
                        if 1<=m<=len(ps) and m not in jobs:
                            ctx[m]={"id":str(m),"pl":ps[m-1].rstrip("\r"),"en":es[k-1].rstrip("\r") if 1<=k<=len(es) else "","aktywny":False,"context_type":"adjacent EN and PL, not aligned"}
                row["context_words_pl"]=sum(len(x["pl"].split()) for x in ctx.values())
                row["context_words_en"]=sum(len(x["en"].split()) for x in ctx.values())
                combined={**ctx,**jobs}
                items=[combined[n] for n in sorted(set(ctx)|set(jobs))]
                document_words=sum(len(line.split()) for line in ps)
                corrected,decisions,failed,stats=engine(items,document_words) if real_engine else engine(items)
                if stats.get("hamulec_dokumentu"):raise ValueError("Document safety threshold triggered")
                if any(corrected.get(str(n),x["pl"])!=x["pl"] for n,x in ctx.items()):raise ValueError("Unflagged text modification")
                for n,j in jobs.items():
                    value=corrected.get(str(n),j["pl"])
                    if not isinstance(value,str) or "\n" in value or "\r" in value:raise ValueError("Invalid line modification")
                    if value!=j["pl"]:
                        ps[n-1]=value+("\r" if ps[n-1].endswith("\r") else "")
                        row["changes"]+=1
                        row["changed_words"]+=sum(max(i2-i1,j2-j1) for tag,i1,i2,j1,j2 in difflib.SequenceMatcher(None,j["pl"].split(),value.split(),autojunk=False).get_opcodes() if tag!="equal")
                row["unhandled_tasks"]+=len(failed)
                row["failed_tasks"]=len(failed)
                # A failed task leaves its own line untouched. Verified changes in other
                # lines do not depend on it. Lost connections raise OSError and never get here.
                failed_ids=set()
                for x in failed:
                    ln=x.get("id")
                    if not isinstance(ln,str) or not ln.isdigit() or int(ln) not in jobs:raise ValueError("Unknown failed task")
                    if corrected.get(ln,jobs[int(ln)]["pl"])!=jobs[int(ln)]["pl"]:raise ValueError("Failed task modified its line")
                    failed_ids.add(int(ln))
                if failed:row["failed_details"]=[{"line":int(x["id"]),"code":failure_code(x.get("powod")),"words":len(jobs[int(x["id"])]["pl"].split()),**({"terminal":True} if retry_only and x.get("terminal") else {})} for x in failed]
                row["engine_stats"]={k:stats[k] for k in ("slowa_hamulca","hamulec_dokumentu","zapisane","propozycje") if k in stats}
                row["engine_stats"]["model"]={k:v for k,v in stats.get("model",{}).items() if isinstance(v,(int,float))}
                pending=[];accepted=[]
                for w in decisions:
                    ln=w.get("id")
                    if not isinstance(ln,str) or not ln.isdigit() or int(ln) not in jobs:continue
                    j=jobs[int(ln)]
                    if not isinstance(w.get("old"),str) or not isinstance(w.get("new"),str):continue
                    if w.get("propozycja") is True and w.get("stan")=="ZOSTAW":
                        pending.append({"plik":pl.name,"linia":int(ln),"en":j["en"],"pl":j["pl"],"old":w["old"],"new":w["new"],"od":w.get("start"),"typ":w.get("typ"),"powod":w.get("powod")})
                    elif audit and w.get("stan")=="ZAPISZ":
                        accepted.append({"plik":pl.name,"linia":int(ln),"en":j["en"],"pl_przed":j["pl"],"pl_po":corrected.get(ln,j["pl"]),"fragment_przed":w["old"],"fragment_po":w["new"],"dowod":w.get("dowod") or "kontrola formy","ocena":""})
                row["propozycje_odlozone"]=len(pending)
                row["decisions"]=[{"line":w.get("id"),"type":w.get("typ"),"status":w.get("stan")} for w in decisions]
            if en.read_bytes()!=a or pl.read_bytes()!=root_bytes[pl.name]:raise ValueError("Input changed during processing")
            original=text_lines(b,d["pliki"]["pl"].get("kodowanie"))
            base_bytes=b;base_encoding=d["pliki"]["pl"].get("kodowanie")
            if previous_base:
                base_path,base_bytes,base_encoding,original=previous_base
                if not plain(base_path) or base_path.read_bytes()!=base_bytes:raise ValueError("Previous CORE changed during processing")
            pairs=[(u,v) for u,v in zip(original,ps) if u!=v]
            row["changes"]=len(pairs)
            row["changed_words"]=sum(max(i2-i1,j2-j1) for u,v in pairs for tag,i1,i2,j1,j2 in difflib.SequenceMatcher(None,u.split(),v.split(),autojunk=False).get_opcodes() if tag!="equal")
            if audit and pyedits:
                python_audit=list({"plik":pl.name,"linia":e["line"],"en":"","pl_przed":original[e["line"]-1],"pl_po":ps[e["line"]-1],"fragment_przed":e["old"],"fragment_po":e["new"],"dowod":e["type"],"ocena":""} for e in pyedits)
            else:python_audit=[]
            if jobs and pending:
                suggestions.extend(pending)
                save_private()
            if jobs and failed_ids and not row["changes"] and not previous_base:
                # Nothing to keep: publish no CORE, so the document can be tried again.
                row["status"]="RETRY_EXHAUSTED" if all(x.get("terminal") for x in row["failed_details"]) else "RETRY";row["reason"]="MODEL_TASKS_FAILED_NO_CHANGES"
                results.append(row);save_report()
                print(f"LLM {i}/{len(verified)}: {row['status']}; 0 changes, {row['unhandled_tasks']} unhandled",flush=True)
                continue
            out,out_encoding=encode_lines(ps,base_bytes,base_encoding)
            # No reformatting, even when there are no accepted corrections.
            if not row["changes"] and out!=base_bytes:raise ValueError("Unexpected output alteration")
            if previous_base and not row["changes"]:
                output=base_path
            else:
                with output.open("xb") as f:
                    try:f.write(out);f.flush();os.fsync(f.fileno())
                    except BaseException:
                        f.close();output.unlink(missing_ok=True);raise
            row["output_encoding"]=out_encoding
            row["output_sha256"]=hashlib.sha256(out).hexdigest()
            if previous_base:row["previous_core"]=base_path.name
            if python_audit or (jobs and accepted):
                audit_rows.extend(python_audit)
                if jobs:audit_rows.extend(accepted)
                save_private()
            row["status"]="REVIEW" if row["unhandled_tasks"] or row.get("propozycje_odlozone",0) else ("CORE_PYTHON" if not jobs else "CORE_PRE_RELEASE")
            row["output"]=output.name
            if publish and row["changes"] and out!=root_bytes[pl.name]:
                row.update(publication="PREPARED",
                           publication_before_sha256=hashlib.sha256(root_bytes[pl.name]).hexdigest(),
                           publication_original_sha256=hashlib.sha256(b).hexdigest())
                # Persist the verified CORE before changing the live translation,
                # so an interruption can be recovered without a model call.
                results.append(row)
                try:
                    save_report()
                    row["tech_backup"]=replace_translation(folder,pl,b,root_bytes[pl.name],out)
                    row["publication"]="PUBLISHED"
                except (OSError,ValueError) as exc:
                    row["publication"]="FAILED"
                    row["publication_error"]=type(exc).__name__
                finally:results.pop()
        except Exception as exc:
            connection_lost=connection_lost or isinstance(exc,OSError)
            row["status"]="ERROR";row["error"]=type(exc).__name__
            if previous_base:
                row["failed_details"]=[{"line":n,"code":"RETRY_DOCUMENT_ERROR"} for n in sorted(jobs)]
                row["output"]=previous_base[0].name
                row["output_sha256"]=hashlib.sha256(previous_base[1]).hexdigest()
                row["output_encoding"]=previous_base[2]
                row["changes"]=0
            if type(exc) is ValueError and str(exc) in SAFE_ERRORS:row["reason"]=str(exc)
        results.append(row);save_report()
        print(f"LLM {i}/{len(verified)}: {row['status']}; {row['changes']} changes, {row['unhandled_tasks']} unhandled",flush=True)
    unmatched=sum(x["status"]=="SKIPPED" for x in results)
    incomplete=unmatched or any(x["status"] in ("ERROR","REVIEW","RETRY","RETRY_EXHAUSTED","WAITING_LLM") or x.get("publication") in ("FAILED","PREPARED") for x in results)
    overall="PRE_RELEASE_PARTIAL" if incomplete else "PRE_RELEASE_COMPLETE"
    # Keep the cache only if the run was interrupted before reaching this point.
    # A completed run can include invalid cached responses, so retry afresh.
    if journal_path is not None and plain(journal_path) and not connection_lost:journal_path.unlink(missing_ok=True)
    save_report()
    print("LLM SUMMARY: "+json.dumps(result_summary(results),ensure_ascii=True),flush=True)
    print("PODSUMOWANIE: "+polish_summary(result_summary(results)),flush=True)
    print(f"LLM COMPLETE: {len(results)} documents, {sum(x['changes'] for x in results if x.get('output'))} changes, {unmatched} blocked. Report: {output_report.name}",flush=True)
    return 2 if incomplete else 0

def main():
    a=argparse.ArgumentParser();a.add_argument("folder");a.add_argument("--model",default=DEFAULT_MODEL);a.add_argument("--limit",type=float,default=5);a.add_argument("--threads",type=int,choices=(1,2,4),default=2)
    a.add_argument("--audit",action="store_true",help="Local CSV of accepted changes; use only in a local test folder.")
    a.add_argument("--python-only",action="store_true");a.add_argument("--plan",action="store_true",help="Read-only plan, includes existing CORE documents")
    a.add_argument("--retry",action="store_true",help="Retry only failed tasks from last completed report")
    x=a.parse_args()
    try:return run(x.folder,x.model,x.limit,x.threads,audit=x.audit,python_only=x.python_only,plan_only=x.plan,retry_only=x.retry,publish=True)
    except (OSError,ValueError,RuntimeError,KeyError) as e:
        print("UWAGA: "+str(e),flush=True);return 2

if __name__=="__main__":sys.exit(main())

