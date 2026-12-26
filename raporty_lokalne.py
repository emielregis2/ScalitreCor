"""Shared report storage. Read legacy paths, write exclusively to org."""
from pathlib import Path
import json, re

DIAGNOSTIC = "raport_diagnostyczny.json"
CORRECTION = "raport_korekty_llm.json"
LEGACY = re.compile(r"raport_korekty_llm_(?:[0-9]{8}-[0-9]{6}-[0-9]{6}|wznowiony_[0-9]{6}-[0-9]{6})[.]json")
LOG = re.compile(r"_Scalitre_log_[0-9]{8}-[0-9]{6}-[0-9]{6}[.]log", re.I)

def plain(p):
    return not p.is_symlink() and not getattr(p,"is_junction",lambda:False)()

def org(folder, create=False):
    p=Path(folder)/"org"
    if not plain(p) or (p.exists() and not p.is_dir()):
        raise ValueError("Invalid org folder")
    if create:p.mkdir(exist_ok=True)
    return p

def diagnostic(folder):
    p=org(folder)/DIAGNOSTIC
    return p if p.exists() or p.is_symlink() else Path(folder)/DIAGNOSTIC

def known(p, signature):
    if not plain(p) or not p.is_file():return None
    try:
        r=json.loads(p.read_bytes())
        return r if isinstance(r,dict) and r.get("program")==signature else None
    except (OSError,ValueError):return None

def correction_reports(folder, digest):
    matches=[]
    for parent in (Path(folder),org(folder)):
        if not parent.is_dir():continue
        for p in parent.iterdir():
            if p.name!=CORRECTION and not LEGACY.fullmatch(p.name):continue
            r=known(p,"ScalitreCor.KOREKTA")
            if r and r.get("diagnostic_sha256")==digest:
                matches.append((p,r))
    return sorted(matches,key=lambda item:(item[0].stat().st_mtime_ns,item[0].name))

def merge_rows(old,new):
    rows={r["file"].casefold():r for r in old if isinstance(r.get("file"),str)}
    for r in new:
        if not isinstance(r.get("file"),str):continue
        key=r["file"].casefold()
        if r.get("status")=="EXISTS" and key in rows and rows[key].get("output"):continue
        prior=rows.get(key,{})
        if prior.get("output") and prior.get("publication")=="PUBLISHED" and (r.get("output")==prior.get("output") or not r.get("output")):
            if r.get("status")=="NO_CONFIRMED_TASKS":continue
            for k in ("output","output_sha256","output_encoding","publication","publication_before_sha256","publication_original_sha256","tech_backup"):
                if k in prior and k not in r:r={**r,k:prior[k]}
        # Final failed lines are retained in the current diagnostic snapshot,
        # even if a different line in the same document is processed later.
        closed=[d for d in prior.get("failed_details",[]) if d.get("terminal")]
        if closed:
            details={d["line"]:d for d in r.get("failed_details",[]) if "line" in d}
            for d in closed:details[d["line"]]=d
            r={**r,"failed_details":list(details.values()),"failed_tasks":len(details)}
        rows[key]=r
    return list(rows.values())

def remove_logs(folder):
    for parent in (Path(folder),org(folder)):
        if not parent.is_dir():continue
        for p in parent.iterdir():
            if LOG.fullmatch(p.name) and plain(p) and p.is_file():
                try:p.unlink()
                except OSError:pass
