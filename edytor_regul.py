"""Edytor lokalnych reguł – nie przetwarza plików korpusu."""
import tkinter as tk
from tkinter import ttk,filedialog
from themed_dialogs import Dialogs
import baza_regul as B
import copy
class Editor:
    def __init__(self,parent,palette,on_change,dialogs=None):
        self.p=palette;self.on_change=on_change;self.win=tk.Toplevel(parent)
        self.dialogs=dialogs or Dialogs(parent,lambda:self.p)
        self.dialogs.decorate_window(self.win)
        self.win.title("Baza błędów DeepL");self.win.transient(parent);self.win.geometry("1000x740");self.win.minsize(760,680)
        self.win.configure(bg=palette["bg"]);self.win.grab_set()
        self.q=tk.StringVar();self.filter=tk.StringVar(value="Wszystkie");self.count=tk.StringVar();self.selected=None
        body=ttk.Frame(self.win,padding=18);body.pack(fill="both",expand=True)
        ttk.Label(body,text="Baza błędów DeepL",font=("Segoe UI",22,"bold")).pack(anchor="w",pady=(0,8))
        top=ttk.Frame(body);top.pack(fill="x",pady=(0,8))
        ttk.Label(top,text="Szukaj").pack(side="left",padx=(0,8));ttk.Entry(top,textvariable=self.q).pack(side="left",fill="x",expand=True)
        ttk.Combobox(top,textvariable=self.filter,values=("Wszystkie","Automatyczne","Kontekstowe","Wyłączone"),state="readonly",width=17).pack(side="left",padx=8)
        ttk.Label(top,textvariable=self.count).pack(side="right")
        frame=ttk.Frame(body);frame.pack(fill="both",expand=True)
        self.tree=ttk.Treeview(frame,columns=("zle","dobrze","klasa","tryb","status"),show="headings",height=6,selectmode="browse")
        for col,label,w in zip(self.tree["columns"],("Forma błędna","Forma poprawna","Klasa","Tryb","Status"),(230,230,110,130,80)):
            self.tree.heading(col,text=label);self.tree.column(col,width=w,minwidth=60)
        bar=ttk.Scrollbar(frame,orient="vertical",command=self.tree.yview);self.tree.configure(yscrollcommand=bar.set);bar.pack(side="right",fill="y");self.tree.pack(fill="both",expand=True)
        card=ttk.Frame(body,style="Card.TFrame",padding=(16,12));card.pack(fill="x",pady=(12,12));self.info=[]
        for i,k in enumerate(("Forma błędna","Forma poprawna","Typ reguły","Status")):
            row=ttk.Frame(card,style="Detail.TFrame");row.pack(fill="x",pady=6)
            ttk.Label(row,text=k,style="DetailKey.TLabel").pack(side="left")
            value=ttk.Label(row,text="—",style="DetailValue.TLabel",wraplength=550,justify="right");value.pack(side="right");self.info.append(value)
            if i<3:ttk.Separator(card).pack(fill="x",pady=3)
        buttons=ttk.Frame(body);buttons.pack(fill="x",pady=(0,8))
        for i,(label,fn) in enumerate((("Dodaj regułę",lambda:self.edit(None)),("Edytuj",lambda:self.edit(self.current()) if self.current() else None),("Testuj",self.test))):
            buttons.columnconfigure(i,weight=1);ttk.Button(buttons,text=label,command=fn,style="Primary.TButton" if i==0 else "TButton").grid(row=0,column=i,sticky="nsew",padx=(0 if i==0 else 5,0),ipady=4)
        more=ttk.Frame(body);more.pack(fill="x")
        for i,(label,fn) in enumerate((("Importuj słownik…",self.import_dictionary),("Włącz / wyłącz",self.toggle),("Historia",self.history),("Odśwież",self.reload))):
            more.columnconfigure(i,weight=1);ttk.Button(more,text=label,command=fn).grid(row=0,column=i,sticky="ew",padx=(0 if i==0 else 5,0))
        self.tree.bind("<<TreeviewSelect>>",lambda e:self.detail());self.tree.bind("<Double-1>",lambda e:self.edit(self.current()) if self.current() else None)
        self.q.trace_add("write",lambda *a:self.populate());self.filter.trace_add("write",lambda *a:self.populate())
        self.reload()
    def import_dictionary(self):
        path=filedialog.askopenfilename(parent=self.win,title="Importuj s\u0142ownik DeepL",filetypes=[("S\u0142owniki TXT i JSON","*.txt *.json"),("Pliki TXT","*.txt"),("Bazy ScalitreCor","*.json")])
        if not path:return
        try:
            rows,duplicates,conflicts=B.import_preview(path,self.data["reguly"])
            msg=f"Nowe regu\u0142y: {len(rows)}\nIdentyczne (pomini\u0119te): {duplicates}\nKonflikty (pomini\u0119te): {len(conflicts)}"
            if conflicts:msg+="\nPrzyk\u0142ady konflikt\u00f3w: "+", ".join(conflicts[:5])
            if not rows:
                self.dialogs.showinfo("Import s\u0142ownika",msg+"\nNie zmieniono bazy.",parent=self.win);return
            msg+="\n\nNowe regu\u0142y zostan\u0105 dodane jako kontekstowe (do weryfikacji). Istniej\u0105ce regu\u0142y pozostan\u0105 bez zmian.\n\nZaimportowa\u0107?"
            if not self.dialogs.askyesno("Import s\u0142ownika",msg,parent=self.win):return
            B.commit_import(B.DB,self.rev,rows);self.reload();self.on_change()
            self.dialogs.showinfo("Import zako\u0144czony",f"Dodano {len(rows)} regu\u0142.",parent=self.win)
        except Exception as e:
            self.dialogs.showerror("Nie zaimportowano s\u0142ownika",str(e),parent=self.win)
    def reload(self):
        try:self.data,self.rev=B.load();self.populate()
        except Exception as e:self.dialogs.showerror("Baza błędów",str(e),parent=self.win)
    def populate(self):
        if not hasattr(self,"data"):return
        selected=self.tree.selection();self.tree.delete(*self.tree.get_children())
        q=self.q.get().casefold();f=self.filter.get()
        for r in self.data["reguly"]:
            if q and q not in " ".join((r["zle"],r["dobrze"],r.get("uwaga",""),r["klasa"])).casefold():continue
            if f=="Automatyczne" and (r["tryb"]!="auto" or not r["aktywna"]):continue
            if f=="Kontekstowe" and (r["tryb"]!="context" or not r["aktywna"]):continue
            if f=="Wyłączone" and r["aktywna"]:continue
            self.tree.insert("","end",iid=r["id"],values=(r["zle"],r["dobrze"],r["klasa"]+" · "+B.CLASSES[r["klasa"]], "Automatyczna" if r["tryb"]=="auto" else "Kontekstowa","Aktywna" if r["aktywna"] else "Wyłączona"))
        ids=self.tree.get_children();self.count.set(f"{len(ids)} / {len(self.data['reguly'])}")
        if ids:self.tree.selection_set(selected[0] if selected and selected[0] in ids else ids[0])
        self.detail()
    def current(self):
        s=self.tree.selection()
        return next((r for r in self.data["reguly"] if s and r["id"]==s[0]),None)
    def detail(self):
        r=self.current()
        vals=("—",)*4 if not r else (r["zle"],r["dobrze"],B.CLASSES[r["klasa"]]+" • "+B.MODES[r["tryb"]],"Aktywna" if r["aktywna"] else "Wyłączona")
        for w,v in zip(self.info,vals):w.configure(text=v)
        self.info[2].configure(style=("Active.Badge.TLabel" if r and r["tryb"]=="auto" else "Context.Badge.TLabel" if r else "Neutral.Badge.TLabel"))
        self.info[3].configure(style="Active.Badge.TLabel" if r and r["aktywna"] else "Neutral.Badge.TLabel")
    def save(self,r):
        try:
            ws=B.warnings(self.data["reguly"],r)
            if ws and not self.dialogs.askyesno("Możliwy konflikt","\n".join(ws[:8])+"\nZapisz mimo to?",parent=self.win):return False
            if r["tryb"]=="auto" and r["klasa"]!="A" and not self.dialogs.askyesno("Reguła kontekstowa","Ta klasa wymaga kontekstu. Automatyczna zamiana może uszkodzić poprawny tekst. Zapisać w tym trybie?",parent=self.win):return False
            B.commit(B.DB,self.rev,r);self.reload();self.on_change()
            if self.tree.exists(r["id"]):self.tree.selection_set(r["id"]);self.tree.see(r["id"])
            return True
        except Exception as e:self.dialogs.showerror("Nie zapisano reguły",str(e),parent=self.win);return False
    def edit(self,old):
        r=copy.deepcopy(old) if old else B.new_rule();w=tk.Toplevel(self.win);w.title("Edytuj regułę" if old else "Dodaj regułę");w.transient(self.win);w.grab_set();self.dialogs.decorate_window(w)
        f=ttk.Frame(w,padding=18);f.pack(fill="both",expand=True);v={}
        for i,(k,label) in enumerate((("zle","Forma błędna"),("dobrze","Forma poprawna"),("klasa","Klasa"),("tryb","Tryb"),("uwaga","Uzasadnienie / kontekst"))):
            ttk.Label(f,text=label).grid(row=i,column=0,sticky="w",pady=6,padx=(0,12))
            v[k]=tk.StringVar(value=r.get(k,""))
            if k in ("klasa","tryb"):
                options=[x+" — "+y for x,y in (B.CLASSES if k=="klasa" else B.MODES).items()];v[k].set(r[k]+" — "+(B.CLASSES if k=="klasa" else B.MODES)[r[k]])
                ttk.Combobox(f,textvariable=v[k],values=options,width=38,state="readonly").grid(row=i,column=1,sticky="ew")
            else:ttk.Entry(f,textvariable=v[k],width=53).grid(row=i,column=1,sticky="ew")
        active=tk.BooleanVar(value=r["aktywna"]);ttk.Checkbutton(f,text="Aktywna",variable=active).grid(row=5,column=1,sticky="w")
        def close():w.destroy();self.win.grab_set()
        def commit():
            for k,x in v.items():r[k]=x.get().strip().split(" — ",1)[0] if k in ("klasa","tryb") else x.get().strip()
            r["aktywna"]=active.get()
            if self.save(r):close()
        ttk.Button(f,text="Zapisz",style="Primary.TButton",command=commit).grid(row=6,column=1,sticky="e",pady=10);ttk.Button(f,text="Anuluj",command=close).grid(row=6,column=0,sticky="w");w.protocol("WM_DELETE_WINDOW",close)
    def toggle(self):
        r=self.current()
        if r:
            x=copy.deepcopy(r);x["aktywna"]=not x["aktywna"];self.save(x)
    def test(self):
        r=self.current()
        if not r:return
        w=tk.Toplevel(self.win);w.title("Test reguły – bez zapisu");w.transient(self.win);self.dialogs.decorate_window(w)
        f=ttk.Frame(w,padding=16);f.pack(fill="both",expand=True)
        ttk.Label(f,text=f'{r["zle"]} → {r["dobrze"]}',font=("Segoe UI",13,"bold")).pack(anchor="w")
        t=tk.Text(f,height=5,width=65,bg=self.p["field"],fg=self.p["text"],insertbackground=self.p["text"],wrap="word");t.pack(fill="both",expand=True,pady=8)
        t.insert("1.0",f"Przykład: {r['zle']}.")
        v=tk.StringVar(value="Wpisz przykładowy tekst. Żaden plik nie zostanie zmieniony.");ttk.Label(f,textvariable=v,wraplength=650).pack(anchor="w")
        out=tk.Text(f,height=5,width=65,bg=self.p["field"],fg=self.p["text"],wrap="word",state="disabled");out.pack(fill="both",expand=True,pady=8)
        def run():
            s,n=B.preview(r,t.get("1.0","end-1c"));out.configure(state="normal");out.delete("1.0","end");out.insert("1.0",s);out.configure(state="disabled")
            v.set(f"{n} trafień. Podgląd hipotetyczny – {'reguła kontekstowa nie zmienia automatycznie tekstu' if r['tryb']=='context' else 'bez zapisu plików'}.")
        ttk.Button(f,text="Sprawdź",style="Primary.TButton",command=run).pack(anchor="e");run()
    def history(self):
        w=tk.Toplevel(self.win);w.title("Historia zmian bazy");w.transient(self.win);w.geometry("720x450");self.dialogs.decorate_window(w)
        from tkinter.scrolledtext import ScrolledText
        v=ScrolledText(w,bg=self.p["field"],fg=self.p["text"],wrap="word");v.pack(fill="both",expand=True,padx=12,pady=12)
        for h in reversed(self.data["historia"]):
            before=h.get("przed") or {};after=h.get("po") or {}
            v.insert("end",f'{h["data"]}  {h["operacja"]}\n')
            if before:v.insert("end",f'  Przed: {before["zle"]} → {before["dobrze"]} | {before["tryb"]} | {before["aktywna"]}\n')
            if after:v.insert("end",f'  Po: {after["zle"]} → {after["dobrze"]} | {after["tryb"]} | {after["aktywna"]}\n')
            if h.get("liczba"):v.insert("end",f'  Reguł: {h["liczba"]}\n')
            v.insert("end","\n")
        v.configure(state="disabled")
