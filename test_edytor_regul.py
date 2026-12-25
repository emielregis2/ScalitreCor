from pathlib import Path
import tempfile,sys,json,shutil,hashlib,copy
import baza_regul as B
import liter_gui as g
import importlib.util
p=Path(__file__).parent
spec=importlib.util.spec_from_file_location('rz',p/'litert-rozdziel/scripts/rozdziel.py');rz=importlib.util.module_from_spec(spec);spec.loader.exec_module(rz)
assert B.active_pairs()==B.txt_pairs(p/'litert-rozdziel/poprawki_deepl.txt')==rz.wczytaj_poprawki()
original=hashlib.sha256(B.DB.read_bytes()).hexdigest()
with tempfile.TemporaryDirectory() as t:
    db=Path(t)/'baza.json';shutil.copy2(B.DB,db);j,h=B.load(db)
    fake=B.new_rule();fake.update(zle='prubny',dobrze='próbny',klasa='A',tryb='auto')
    new=B.commit(db,h,fake);assert ('prubny','próbny') in B.active_pairs(db)
    assert B.preview(fake,'Prubny PRUBNY prubnyx')==('Próbny PRÓBNY prubnyx',2)
    try:B.commit(db,h,fake);raise AssertionError('stale accepted')
    except ValueError:pass
    dup=B.new_rule();dup.update(zle='PRUBNY',dobrze='inna')
    try:B.commit(db,new,dup);raise AssertionError('duplicate accepted')
    except ValueError:pass
    fake['tryb']='context';fake['klasa']='B';new=B.commit(db,new,fake)
    assert ('prubny','próbny') not in B.active_pairs(db) and len(B.contextual(db))==1
    fake['aktywna']=False;new=B.commit(db,new,fake);assert not B.contextual(db)
    assert len(B.load(db)[0]['historia'])==4
    assert len(B.active_pairs(db))==359
    sys.path.insert(0,str(p/'diagnostyka'))
    import diagnostyka as D,d_reguly
    fake['aktywna']=True
    old=d_reguly.B.contextual
    try:
        d_reguly.B.contextual=lambda:[fake]
        q=D.diagnozuj("A test text.","To jest prubny tekst.",detektory=["reguly_uzytkownika"])
        w=q["wyniki"][0];assert w["status"]=="PODEJRZENIE" and w["dowody"]["regula_id"]==fake["id"]
        assert D.bez_tresci(q)["wyniki"][0]["dowody"]["regula_id"]==fake["id"]
        assert len(q["zadania_llm"])==1
    finally:d_reguly.B.contextual=old
assert hashlib.sha256(B.DB.read_bytes()).hexdigest()==original
import tkinter as tk
r=tk.Tk();a=g.App(r);r.update();a.edit_dict();r.update()
ed=a.rules_editor;assert ed.win.winfo_ismapped() and len(ed.tree.get_children())==359
ed.q.set('polizaj');r.update();assert len(ed.tree.get_children())>0
ed.q.set('no-such-rule-XYZ');r.update();assert len(ed.tree.get_children())==0
ed.q.set('');ed.win.destroy();r.destroy()
print("RULE_STORE_EDITOR_CONTEXT_AND_GUI_OK")