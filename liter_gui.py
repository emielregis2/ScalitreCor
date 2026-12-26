"""Scalitre – offline Tkinter interface for the upstream litert scripts."""
from pathlib import Path
import datetime as dt
import json
import hashlib
import os
import queue
import re
import time
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog
from themed_dialogs import Dialogs
from tkinter.scrolledtext import ScrolledText
from rounded_theme import use_rounded_theme
import zipfile
import raporty_lokalne as R

ROOT = Path(__file__).resolve().parent
SCAL = ROOT / "litert" / "scripts"
ROZDZIEL = ROOT / "litert-rozdziel" / "scripts"
DICT = ROOT / "litert-rozdziel" / "poprawki_deepl.txt"
VERSION = "2026.12.26.6-pre"
WORKFLOW = ROZDZIEL / "przebieg_gui.py"
DIAGNOSTYKA = ROOT / "diagnostyka" / "diagnostyka_lokalna.py"
KOREKTA = ROOT / "korekta_llm.py"
from diagnostyka_runtime import python_diagnostyki
from llm_runtime import probe as probe_llm
from korekta_llm import report_scope, latest_retry, retry_candidates, polish_summary
ICON = ROOT / "scalitre.ico"
sys.dont_write_bytecode = True

# Only these deliberately reserved, timestamped technical names are auto-removed.
ARTIFACT = re.compile(r"^_Scalitre_(?:log|widok|kopia|kopia_nadpisania|slownik)_\d{8}-\d{6}-\d{6}\.(?:log|zip|bak)$",re.I)

def stage_button_result(rc,stats):
    """Report the actual outcome, not the presence of informational warnings."""
    stage=Path(stats["script"])
    if stage.name=="scal.py":
        return "scal_btn","Card.Success.TButton" if rc==0 else "Card.Error.TButton"
    if stage==WORKFLOW and ("--rozdziel" in stats["args"] or "--wczytaj" in stats["args"]):
        return "sep_btn","Card.Success.TButton" if rc==0 and stats.get("verified") else "Card.Error.TButton"
    if stage==KOREKTA:
        ok=rc==0 and stats.get("llm_complete") and not stats.get("llm_summary",{}).get("publication_failed")
        return "llm_btn","Success.TButton" if ok else "Error.TButton"
    return None


def retry_available(raw):
    """Read-only check for the current diagnostic snapshot; safe on a worker."""
    try:
        if not raw:return False
        folder=Path(raw).expanduser().resolve(strict=True)
        if not folder.is_dir() or folder==ROOT or ROOT in folder.parents or folder in ROOT.parents:return False
        digest=hashlib.sha256(R.diagnostic(folder).read_bytes()).hexdigest()
        _,report=latest_retry(folder,digest)
        return bool(retry_candidates(report))
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return False


def artifact_path(folder, kind, stamp, suffix):
    return Path(folder).resolve(strict=True) / f"_Scalitre_{kind}_{stamp}.{suffix}"

def cleanup_completed(folder):
    removed=[]
    for p in Path(folder).iterdir():
        if ARTIFACT.fullmatch(p.name) and p.is_file() and not p.is_symlink() and not getattr(p,"is_junction",lambda:False)():
            p.unlink()
            removed.append(p.name)
    # This state is no longer needed after a verified full split.
    marker=Path(folder)/"_triplex_kontrola.json"
    if marker.is_file() and not marker.is_symlink():
        marker.unlink()
    return removed

PYTHON = Path(sys.executable)
if PYTHON.name.lower() == "pythonw.exe":
    PYTHON = PYTHON.with_name("python.exe")
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

def open_path(path):
    if os.name == "nt":
        os.startfile(str(path))
    else:
        subprocess.Popen(["xdg-open", str(path)])

def backup_folder(folder, destination):
    """Snapshot input/output TXT, ZIP and Markdown including original/archive subfolders."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
        for directory in (folder, folder / "org", folder / "_nowe_tlumaczenia", folder / "_zastapione", folder / "_naprawa_deepl"):
            if not directory.is_dir():
                continue
            if directory.is_symlink() or getattr(directory, "is_junction", lambda: False)():
                raise RuntimeError("Katalog jest dowiązaniem: " + str(directory))
            for p in sorted(directory.iterdir()):
                if p.is_file() and not p.is_symlink() and not ARTIFACT.fullmatch(p.name) and p.suffix.lower() in {".txt", ".zip", ".md", ".json"}:
                    archive.write(p, p.relative_to(folder))
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Niepoprawne archiwum kopii zapasowej")
    return destination

def command(script, folder, args):
    return [python_diagnostyki() if script in (DIAGNOSTYKA,KOREKTA) else str(PYTHON), "-B", "-u", str(script), str(folder), *args]

TOOLS = {
    "Analiza kopii _copy (bez zmian)": (SCAL / "scal.py", ["--tylko-analiza-kopii"], False),
    "Wykrywanie duplikatów (raport)": (SCAL / "duplikaty.py", [], False),
    "Sprawdzenie kodowania (raport)": (SCAL / "napraw_kodowanie.py", [], False),
    "Naprawa kodowania": (SCAL / "napraw_kodowanie.py", ["--zapisz"], True),
    "Słownik: policz zmiany w istniejących PL": (ROZDZIEL / "rozdziel.py", ["--tylko-poprawki", "--sucho"], False),
    "Słownik: popraw istniejące PL": (ROZDZIEL / "rozdziel.py", ["--tylko-poprawki"], True),
    "Czkawka DeepL: raport": (ROZDZIEL / "czkawka_przeglad.py", [], False),
    "Czkawka DeepL: bezpieczne poprawki": (ROZDZIEL / "czkawka_przeglad.py", ["--napraw"], True),
    "Ponowne tłumaczenie pętli: przygotuj TXT": (ROZDZIEL / "dlugie_linie.py", ["--petle", "--przygotuj"], True),
    "Ponowne tłumaczenie pętli: sprawdź wynik": (ROZDZIEL / "dlugie_linie.py", ["--petle", "--zastosuj", "--sucho"], False),
    "Ponowne tłumaczenie pętli: zastosuj wynik": (ROZDZIEL / "dlugie_linie.py", ["--petle", "--zastosuj"], True),
    "Pakiet naprawczy DeepL: przygotuj serie": (WORKFLOW, ["--przygotuj"], True),
    "Pakiet naprawczy DeepL: wczytaj tłumaczenia": (WORKFLOW, ["--wczytaj"], True),
    "Naprawa pętli – tryb oczekiwania na plik": (ROZDZIEL / "napraw_auto.py", [], True),
    "Kontrola i sprzątanie po rozdzieleniu": (ROZDZIEL / "rozdziel.py", ["--tylko-sprzatanie"], True),
    "Akapity: przebuduj istniejące PL": (ROZDZIEL / "rozdziel.py", ["--tylko-akapity"], True),
    "Dialogi: podziel istniejące PL": (ROZDZIEL / "rozdziel.py", ["--tylko-tury-pl"], True),
    "Diagnostyka EN–PL (bez LLM)": (DIAGNOSTYKA, [], False),
    "Raport tłumaczeń katalogu": (ROZDZIEL / "rozdziel.py", ["--tylko-raport"], True),
}

def windows_dark_mode():
    """Follow the Windows app theme, not the taskbar/system UI theme."""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except OSError:
            pass
    return False


def set_windows_titlebar(root, dark):
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        hwnd = user32.GetAncestor(root.winfo_id(), 2) or root.winfo_id()
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        dwm.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        dwm.restype = ctypes.c_long
        value = ctypes.c_int(int(dark))
        for attribute in (20, 19):
            if dwm(hwnd, attribute, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except (OSError, AttributeError, tk.TclError):
        pass


def windows_frame(root, remove_caption=True):
    """Strip only WS_CAPTION, retaining the native resize frame and taskbar entry."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetAncestor.restype = wintypes.HWND
    hwnd = u.GetAncestor(root.winfo_id(), 2) or root.winfo_id()
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.GetWindowLongW.restype = ctypes.c_long
    u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    u.SetWindowLongW.restype = ctypes.c_long
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                               ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u.SetWindowPos.restype = wintypes.BOOL
    style = u.GetWindowLongW(hwnd, -16)
    caption = 0x00C00000
    if not remove_caption:
        return bool(style & caption == 0)
    if style & caption:
        u.SetWindowLongW(hwnd, -16, style & ~caption)
        # SWP_FRAMECHANGED | NOMOVE | NOSIZE | NOZORDER | NOACTIVATE
        u.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x37)
    return bool(u.GetWindowLongW(hwnd, -16) & caption == 0)


def windows_begin_move(root):
    """Let Windows handle dragging and edge snapping."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetAncestor.restype = wintypes.HWND
    hwnd = u.GetAncestor(root.winfo_id(), 2) or root.winfo_id()
    u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    point = wintypes.POINT()
    u.GetCursorPos(ctypes.byref(point))
    u.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.SendMessageW.restype = wintypes.LPARAM
    u.ReleaseCapture()
    u.SendMessageW(hwnd, 0x00A1, 2, (point.x & 0xFFFF) | ((point.y & 0xFFFF) << 16))


PALETTES = {
    True: dict(bg="#191919", header="#202020", text="#f4f4f4", muted="#b2b2b2",
               field="#232323", button="#3d3d3d", hover="#505050", border="#383838",
               disabled="#262626", disabled_text="#989898", log="#1f1f1f",
               select="#414fc7", select_text="#ffffff", accent="#404fc7",
               accent_hover="#505fd5", split="#276a5a", split_hover="#347c68", progress="#818cf8"),
    False: dict(bg="#f5f5f5", header="#ffffff", text="#232323", muted="#666666",
                field="#ffffff", button="#e5e5e5", hover="#d4d4d4", border="#d0d0d0",
                disabled="#ececec", disabled_text="#8b8b8b", log="#ffffff",
                select="#dbe0ff", select_text="#222222", accent="#404fc7",
                accent_hover="#3541ad", split="#276a5a", split_hover="#347c68", progress="#404fc7"),
}


class App:
    def __init__(self, root):
        self.root = root
        root.title("ScalitreCor")
        # Footer must stay visible on a high-DPI laptop, even at smaller heights.
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1050,int(sw*0.88))}x{min(740,int(sh*0.86))}")
        root.minsize(min(790,int(sw*0.88)), min(580,int(sh*0.86)))
        try:
            if os.name == "nt":
                root.iconbitmap(str(ICON))
            else:
                self.icon_image = tk.PhotoImage(file=str(ROOT/"scalitre.png"))
                root.iconphoto(True,self.icon_image)
        except tk.TclError:
            pass
        self.dark = windows_dark_mode()
        self.dialogs = Dialogs(root,lambda:PALETTES[self.dark],lambda:self.dark,windows_frame,set_windows_titlebar,windows_begin_move if os.name=="nt" else None,ICON)
        self.events = queue.Queue()
        self.busy = False
        self.llm_available=False
        self.llm_checked_model=None
        self.llm_probe_running=False
        self.retry_ready=False
        self.retry_probe_token=0
        self.retry_probe_timer=None
        self.retry_probe_running=None
        self.pending_llm=None
        self.last_log = None
        self.recent = []
        initial = sys.argv[1] if len(sys.argv)>1 and Path(sys.argv[1]).is_dir() else ""
        self.folder = tk.StringVar(value=initial)
        self.org = tk.BooleanVar(value=False)
        self.keep = tk.BooleanVar(value=False)
        self.tolerance = tk.StringVar(value="1,0")
        self.overwrite = tk.BooleanVar(value=True)
        self.limit = tk.StringVar(value="900000")
        self.tool = tk.StringVar(value=next(iter(TOOLS)))
        self.status = tk.StringVar(value="Gotowy")
        self.repair_status = tk.StringVar(value="Po udanym rozdzieleniu zostają tłumaczenia, oryginały i raporty. Kopie i logi są tymczasowe.")
        self.summary = tk.StringVar(value="Wynik ostatniej operacji pojawi się tutaj.")
        self.warning_lines = []
        self.dict_status = tk.StringVar()
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self.apply_theme(self.dark)
        self.head = tk.Frame(root, padx=20, pady=10)
        self.head.pack(fill="x")
        if os.name == "nt":
            self.window_controls = tk.Frame(self.head)
            self.window_controls.pack(side="right", anchor="n")
            ttk.Button(self.window_controls, text="—", width=3, style="Window.TButton",
                       command=self.minimize_window).pack(side="left")
            self.max_button = ttk.Button(self.window_controls, text="□", width=3, style="Window.TButton",
                                         command=self.toggle_maximize)
            self.max_button.pack(side="left", padx=2)
            ttk.Button(self.window_controls, text="×", width=3, style="Close.TButton",
                       command=self.close).pack(side="left")
            for target in (self.head,):
                target.bind("<ButtonPress-1>", self.drag_window)
        self.heading = tk.Label(self.head, text="ScalitreCor", font=("Segoe UI", 23, "bold"))
        self.heading.pack(anchor="w")
        self.subtitle = tk.Label(self.head, text=f"Tłumaczenia lokalne  ·  {VERSION}", font=("Segoe UI", 10))
        self.subtitle.pack(anchor="w")
        if os.name == "nt":
            for target in (self.heading, self.subtitle):
                target.bind("<ButtonPress-1>", self.drag_window)
        body = ttk.Frame(root, padding=(16,10))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Katalog roboczy", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        line = ttk.Frame(body)
        line.pack(fill="x", pady=(4, 8))
        self.combo = ttk.Combobox(line, textvariable=self.folder, values=self.recent, font=("Segoe UI", 10))
        self.combo.pack(side="left", fill="x", expand=True)
        ttk.Button(line, text="Wybierz…", command=self.choose).pack(side="left", padx=5)
        ttk.Button(line, text="Otwórz", command=lambda: self.safe_open(self.folder.get())).pack(side="left")
        options = ttk.Frame(body)
        options.pack(fill="x")
        options.columnconfigure(0, weight=1)
        options.columnconfigure(1, weight=1)
        left = ttk.Frame(options, padding=(14, 12), style="Card.TFrame")
        left.grid(row=0, column=0, sticky="nsew")
        right = ttk.Frame(options, padding=(14, 12), style="Card.TFrame")
        right.grid(row=0, column=1, sticky="nsew", padx=(10,0))
        self.scal_btn = ttk.Button(left, text="SCAL  →  pliki do DeepL", style="Card.Primary.TButton", command=self.scal)
        self.scal_btn.pack(fill="x")
        ttk.Label(left, text="Limit pliku (bajty):", style="Card.TLabel").pack(anchor="w", pady=(8, 2))
        ttk.Entry(left, textvariable=self.limit, width=14).pack(anchor="w")
        ttk.Checkbutton(left, text="Uwzględnij także oryginały w org", variable=self.org, style="Card.TCheckbutton").pack(anchor="w", pady=5)
        self.sep_btn = ttk.Button(right, text="ROZDZIEL  →  pliki PL", style="Card.Primary.TButton", command=self.split)
        self.sep_btn.pack(fill="x")
        ttk.Checkbutton(right, text="Nadpisz istniejące tłumaczenia", variable=self.overwrite, style="Card.TCheckbutton").pack(anchor="w")
        tolerance_row = ttk.Frame(right, style="Card.TFrame", relief="flat", borderwidth=0)
        tolerance_row.pack(anchor="w", pady=(3,0))
        ttk.Label(tolerance_row, text="Próg rozbieżności (%; 0 = rygorystyczny):", style="Card.TLabel").pack(side="left")
        ttk.Combobox(tolerance_row, textvariable=self.tolerance, width=5, state="readonly",
            values=("0","0,5","1,0","2,0","3,0","5,0")).pack(side="left",padx=4)
        ttk.Label(right, textvariable=self.dict_status, style="Card.TLabel").pack(anchor="w", pady=4)
        self.refresh_dict()
        llm_row = ttk.Frame(body)
        llm_row.pack(fill="x", pady=(5,2))
        self.llm_model=tk.StringVar(value="gemma-4-26b-a4b-heretic")
        self.llm_limit=tk.StringVar(value="5")
        self.llm_btn=ttk.Button(llm_row,text="KOREKTA PYTHON + LLM  →  PL",style="Primary.TButton",command=self.correct_llm,state="disabled")
        self.llm_btn.pack(side="left",fill="x",expand=True)
        self.retry_btn=ttk.Button(llm_row,text="Pon\u00f3w nieudane",command=self.retry_llm,state="disabled")
        self.retry_btn.pack(side="left",padx=(5,0))
        ttk.Label(llm_row,text="LM Studio:").pack(side="left",padx=(8,4))
        ttk.Entry(llm_row,textvariable=self.llm_model,width=25).pack(side="left")
        ttk.Label(llm_row,text="Limit %:").pack(side="left",padx=(8,4))
        ttk.Combobox(llm_row,textvariable=self.llm_limit,values=("2","3","5","10","20"),width=4,state="readonly").pack(side="left")

        self.llm_status=tk.StringVar(value="Sprawdzanie lokalnego środowiska LLM…")
        ttk.Label(body,textvariable=self.llm_status,wraplength=950).pack(anchor="w",pady=(0,4))
        self.llm_model.trace_add("write",self.llm_model_changed)
        tools = ttk.Frame(body)
        tools.pack(fill="x", pady=(7, 5))
        ttk.Label(tools, text="Narzędzia:").pack(side="left")
        ttk.Combobox(tools, state="readonly", textvariable=self.tool, values=list(TOOLS), width=43).pack(side="left", fill="x", expand=True, padx=6)
        self.tools_btn = ttk.Button(tools, text="Uruchom", command=self.extra)
        self.tools_btn.pack(side="left")
        ttk.Button(tools, text="Baza błędów DeepL", command=self.edit_dict).pack(side="left", padx=(5, 0))
        ttk.Separator(body).pack(fill="x", pady=4)
        ttk.Label(body, text="Przebieg i raport", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        summary_row = ttk.Frame(body)
        summary_row.pack(fill="x", pady=(3, 0))
        ttk.Label(summary_row, textvariable=self.summary, wraplength=670, justify="left").pack(side="left", fill="x", expand=True)
        self.repair_btn = ttk.Button(summary_row, text="Przygotuj pakiet", command=self.prepare_repair)
        self.repair_btn.pack(side="right", padx=(5, 0))
        self.issues_btn = ttk.Button(summary_row, text="Ostrzeżenia", command=self.show_issues)
        self.issues_btn.pack(side="right")
        repair_row = ttk.Frame(body)
        repair_row.pack(fill="x", pady=(5, 0))
        self.open_repair_btn = ttk.Button(repair_row, text="Otwórz pakiet DeepL", command=self.open_repair)
        self.open_repair_btn.pack(side="left")
        self.import_btn = ttk.Button(repair_row, text="Wczytaj poprawione…", command=self.import_repair)
        self.import_btn.pack(side="left", padx=5)
        ttk.Label(body, textvariable=self.repair_status, wraplength=750, justify="left").pack(anchor="w", pady=(3, 0))
        footer = ttk.Frame(body)
        footer.pack(side="bottom", fill="x", pady=(5,0))
        self.progress = ttk.Progressbar(footer, mode="indeterminate", length=80)
        self.progress.pack(side="left", padx=(0, 8))
        ttk.Label(footer, textvariable=self.status).pack(side="left")
        self.storage_btn = ttk.Button(footer, text="Otwórz raporty", command=self.open_state)
        self.storage_btn.pack(side="right")
        ttk.Button(footer,text="Otwórz diagnostykę",command=self.open_diagnosis).pack(side="right",padx=5)
        self.log = ScrolledText(body, wrap="word", height=3, font=("Consolas", 10), relief="flat", padx=8, pady=8)
        self.log.pack(side="top", fill="both", expand=True, pady=(4,0))
        self.log.configure(state="disabled")
        self.apply_theme(self.dark)
        self.folder.trace_add('write',self.reset_stage_colors)
        self.schedule_retry_probe()
        root.after_idle(self.refresh_window_frame)
        root.bind("<Map>", self.on_window_map, add="+")
        root.bind("<Configure>", self.on_window_configure, add="+")
        root.after(1000, self.check_theme)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)
        root.after(200,self.check_llm_runtime)
        self.add("Wybierz katalog roboczy, następnie SCAL lub ROZDZIEL.\nTłumaczenie w DeepL wykonujesz osobno.\n")

    def reset_stage_colors(self,*_):
        self.scal_btn.configure(style='Card.Primary.TButton')
        self.sep_btn.configure(style='Card.Primary.TButton')
        self.llm_btn.configure(style='Primary.TButton')
        self.schedule_retry_probe()

    def refresh_window_frame(self):
        if os.name == "nt" and self.root.state() != "iconic":
            try:
                removed = windows_frame(self.root)
                if removed:
                    self.window_controls.pack(side="right", anchor="n")
                else:
                    self.window_controls.pack_forget()
            except (OSError, AttributeError, tk.TclError):
                self.window_controls.pack_forget()

    def on_window_map(self, event):
        if event.widget is self.root:
            self.root.after_idle(self.refresh_window_frame)

    def on_window_configure(self, event):
        if event.widget is self.root and hasattr(self, "max_button"):
            icon = "❐" if self.root.state() == "zoomed" else "□"
            if self.max_button.cget("text") != icon:
                self.max_button.configure(text=icon)

    def minimize_window(self):
        self.root.iconify()

    def toggle_maximize(self):
        self.root.state("normal" if self.root.state() == "zoomed" else "zoomed")
        self.root.after_idle(self.refresh_window_frame)

    def drag_window(self, event):
        if os.name == "nt":
            windows_begin_move(self.root)

    def apply_theme(self, dark):
        self.dark = dark
        p = PALETTES[dark]
        root, style = self.root, self.style
        use_rounded_theme(root, style, p, dark)
        root.configure(bg=p["bg"])
        for option, value in (("background", p["field"]), ("foreground", p["text"]),
                              ("selectBackground", p["select"]), ("selectForeground", p["select_text"])):
            root.option_add("*TCombobox*Listbox." + option, value)
        style.configure(".", background=p["bg"], foreground=p["text"], fieldbackground=p["field"],
                        bordercolor=p["border"], lightcolor=p["border"], darkcolor=p["border"],
                        troughcolor=p["field"], arrowcolor=p["text"],
                        selectbackground=p["select"], selectforeground=p["select_text"])
        style.configure("TFrame", background=p["bg"])
        style.configure("TLabel", background=p["bg"], foreground=p["text"], font=("Segoe UI", 10))
        style.configure("TEntry", fieldbackground=p["field"], foreground=p["text"], insertcolor=p["text"])
        style.configure("TCombobox", fieldbackground=p["field"], foreground=p["text"],
                        background=p["button"], arrowcolor=p["text"], insertcolor=p["text"])
        style.map("TCombobox", fieldbackground=[("readonly", p["field"])],
                  foreground=[("readonly", p["text"])], selectbackground=[("readonly", p["field"])],
                  selectforeground=[("readonly", p["text"])])
        style.configure("TProgressbar", background=p["progress"], troughcolor=p["field"])
        style.configure("Vertical.TScrollbar", background=p["button"], troughcolor=p["log"], arrowcolor=p["text"])
        style.configure("TSeparator", background=p["border"])
        style.configure("TCheckbutton", background=p["bg"], foreground=p["text"], font=("Segoe UI", 10),
                        indicatorforeground=p["text"], indicatorbackground=p["field"], bordercolor=p["border"])
        style.map("TCheckbutton", background=[("active", p["bg"])],
                  foreground=[("active", p["text"])], indicatorcolor=[("selected", p["progress"]), ("!selected", p["field"])], indicatorforeground=[("selected", "#142235"),("!selected",p["text"])])
        style.configure("Treeview", background=p["field"], fieldbackground=p["field"], foreground=p["text"], rowheight=29, borderwidth=0, font=("Segoe UI",10))
        style.configure("Treeview.Heading", background=p["button"], foreground=p["text"], font=("Segoe UI",10,"bold"), padding=(6,6))
        style.map("Treeview", background=[("selected",p["select"])], foreground=[("selected",p["select_text"])])
        style.configure("Card.TFrame", background=p["field"], borderwidth=1, relief="solid")
        style.configure("Detail.TFrame", background=p["field"], borderwidth=0, relief="flat")
        style.configure("DetailKey.TLabel", background=p["field"], foreground=p["muted"], font=("Segoe UI", 10))
        style.configure("DetailValue.TLabel", background=p["field"], foreground=p["text"], font=("Segoe UI", 11, "bold"))
        style.configure("Card.TLabel", background=p["field"], foreground=p["text"], font=("Segoe UI", 10))
        style.configure("Card.TCheckbutton", background=p["field"], foreground=p["text"], font=("Segoe UI", 10))
        style.map("Card.TCheckbutton", background=[("active",p["field"])], indicatorcolor=[("selected",p["progress"]),("!selected",p["field"])])
        style.configure("TButton", background=p["bg"], foreground=p["text"], bordercolor=p["border"], borderwidth=0, font=("Segoe UI", 10), padding=(12, 8))
        style.map("TButton", background=[("disabled", p["bg"]), ("active", p["bg"])],
                  foreground=[("disabled", p["disabled_text"])])
        p.update(success="#207b43",success_hover="#298e51",error="#b53a38",error_hover="#ca4947")
        for name, color, hover in (("Primary.TButton","accent","accent_hover"),("Split.TButton","split","split_hover"),("Success.TButton","success","success_hover"),("Error.TButton","error","error_hover")):
            style.configure(name, background=p["bg"], foreground="#ffffff", bordercolor=p[color],
                            font=("Segoe UI", 12, "bold"), padding=(16, 9))
            style.map(name, background=[("disabled",p["bg"]),("active",p["bg"])],
                      foreground=[("disabled",p["disabled_text"]),("!disabled","#ffffff")])
        style.configure("Card.Primary.TButton",background=p["field"])
        style.map("Card.Primary.TButton",background=[("disabled",p["field"]),("active",p["field"])])
        style.configure("Card.Success.TButton",background=p["field"])
        style.map("Card.Success.TButton",background=[("disabled",p["field"]),("active",p["field"])])
        style.configure("Card.Error.TButton",background=p["field"])
        style.map("Card.Error.TButton",background=[("disabled",p["field"]),("active",p["field"])])
        style.configure("Window.TButton", background=p["header"], foreground=p["text"],
                        font=("Segoe UI", 13), padding=(7, 3), borderwidth=0)
        style.map("Window.TButton", background=[("active", p["header"])])
        style.configure("Close.TButton", background=p["header"], foreground=p["text"],
                        font=("Segoe UI", 13), padding=(7, 3), borderwidth=0)
        style.map("Close.TButton", background=[("active", p["header"])], foreground=[("active", "#ffffff")])
        if hasattr(self, "window_controls"):
            self.window_controls.configure(bg=p["header"])
        if hasattr(self, "head"):
            self.head.configure(bg=p["header"])
            self.heading.configure(bg=p["header"], fg=p["text"])
            self.subtitle.configure(bg=p["header"], fg=p["muted"])
        if hasattr(self, "log"):
            self.log.configure(bg=p["log"], fg=p["text"], insertbackground=p["text"],
                               selectbackground=p["select"], selectforeground=p["select_text"])
            self.log.vbar.configure(bg=p["button"], troughcolor=p["log"], activebackground=p["hover"],
                                    relief="flat", highlightthickness=0)
        # Existing dropdowns retain their original options; update them too.
        def update_dropdowns(widget):
            if isinstance(widget, ttk.Combobox):
                try:
                    pop = root.tk.call("ttk::combobox::PopdownWindow", str(widget))
                    root.tk.call(pop + ".f.l", "configure", "-background", p["field"],
                                 "-foreground", p["text"], "-selectbackground", p["select"],
                                 "-selectforeground", p["select_text"])
                except tk.TclError:
                    pass
            for child in widget.winfo_children():
                update_dropdowns(child)
        update_dropdowns(root)
        if hasattr(self, "rules_editor") and self.rules_editor.win.winfo_exists():
            self.rules_editor.p = p
            self.rules_editor.win.configure(bg=p["bg"])
            self.rules_editor.detail()
        set_windows_titlebar(root, dark)
        self.dialogs.refresh()

    def check_theme(self):
        dark = windows_dark_mode()
        if dark != self.dark:
            self.apply_theme(dark)
        self.root.after(1000, self.check_theme)

    def refresh_dict(self):
        try:
            from baza_regul import load
            j,_=load()
            auto=sum(r["aktywna"] and r["tryb"]=="auto" for r in j["reguly"])
            ctx=sum(r["aktywna"] and r["tryb"]=="context" for r in j["reguly"])
            self.dict_status.set(f"Reguły: {auto} autom. · {ctx} kontekst.")
        except Exception:
            self.dict_status.set("UWAGA: baza reguł niedostępna")

    def edit_dict(self):
        if self.busy:
            self.dialogs.showinfo("ScalitreCor", "Poczekaj na zakończenie operacji.")
            return
        from edytor_regul import Editor
        if hasattr(self,"rules_editor") and self.rules_editor.win.winfo_exists():
            self.rules_editor.win.lift()
            return
        self.rules_editor=Editor(self.root,PALETTES[self.dark],self.refresh_dict,self.dialogs)

    def choose(self):
        value = filedialog.askdirectory(initialdir=self.folder.get() if Path(self.folder.get()).is_dir() else str(Path.home()))
        if value:
            self.folder.set(value)
            self.org.set(False)

    def safe_open(self, path):
        try:
            if not path or not Path(path).exists():
                raise ValueError("Ścieżka nie istnieje.")
            open_path(path)
        except (OSError, ValueError) as exc:
            self.dialogs.showerror("ScalitreCor", str(exc))

    def selected_folder(self):
        raw = self.folder.get().strip().strip('"')
        if not raw:
            raise ValueError("Najpierw wybierz katalog roboczy.")
        folder = Path(raw).expanduser().resolve(strict=True)
        if not folder.is_dir() or folder == ROOT or ROOT in folder.parents or folder in ROOT.parents:
            raise ValueError("Wybierz katalog roboczy poza katalogiem programu.")
        return folder

    def open_state(self):
        try:
            folder=self.selected_folder()
            self.safe_open(R.org(folder,create=True))
        except (OSError,ValueError) as exc:
            self.dialogs.showerror("ScalitreCor",str(exc))

    def save_log(self):
        try:
            stamp=dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            path=artifact_path(self.selected_folder(),"widok",stamp,"log")
            path.write_text(self.log.get("1.0", "end-1c"), encoding="utf-8")
            self.add(f"\nZapisano log: {path}\n")
        except (OSError,ValueError) as exc:
            self.dialogs.showerror("ScalitreCor",str(exc))

    def add(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def scal(self):
        try:
            n = int(self.limit.get())
            if not 1000 <= n <= 900000:
                raise ValueError
        except ValueError:
            self.dialogs.showerror("ScalitreCor", "Wprowadź limit od 1000 do 900000 bajtów.")
            return
        args = ["--limit", str(n)]
        if self.org.get():
            args.append("--z-org")
        self.run(SCAL / "scal.py", args, True, "Scalanie")

    def split(self):
        if not DICT.is_file():
            self.dialogs.showerror("ScalitreCor", "Brak oryginalnego słownika korekt. Operacja wstrzymana.")
            return
        self.run(WORKFLOW, ["--rozdziel", *self.split_options()], True, "Rozdzielanie")

    def diagnose(self):
        self.run(DIAGNOSTYKA, [], False, "Diagnostyka EN–PL")

    def llm_model_changed(self,*args):
        self.llm_available=False
        self.llm_checked_model=None
        self.llm_status.set("Sprawdzanie wybranego modelu…")
        self.update_llm_button()

    def update_llm_button(self):
        for button,ready in ((self.llm_btn,not self.busy),(self.retry_btn,not self.busy and self.retry_ready)):
            if button.instate(["disabled"]) == bool(ready):
                button.configure(state="normal" if ready else "disabled")

    def schedule_retry_probe(self,invalidate=True):
        # Never hash or parse reports on the GUI thread. Ignore stale results
        # after a directory change or completed operation.
        if invalidate:
            self.retry_ready=False
            self.retry_probe_token+=1
            if self.retry_probe_timer is not None:
                self.root.after_cancel(self.retry_probe_timer)
                self.retry_probe_timer=None
            self.update_llm_button()
        if self.busy or self.retry_probe_timer is not None or self.retry_probe_running==self.retry_probe_token:return
        token=self.retry_probe_token
        raw=self.folder.get().strip().strip('"')
        if not raw:return
        self.retry_probe_timer=self.root.after(200,lambda:self.start_retry_probe(token,raw))

    def start_retry_probe(self,token,raw):
        self.retry_probe_timer=None
        if self.busy or token!=self.retry_probe_token:return
        self.retry_probe_running=token
        def check():
            self.events.put(("retry_capability",(token,retry_available(raw))))
        threading.Thread(target=check,daemon=True).start()

    def check_llm_runtime(self):
        self.schedule_retry_probe(invalidate=False)
        if not self.llm_probe_running:
            model=self.llm_model.get().strip()
            self.llm_probe_running=True
            def check():
                try: result=probe_llm(model,python_diagnostyki(),ROOT)
                except Exception: result=(False,"Nie udało się sprawdzić lokalnego środowiska LLM.")
                self.events.put(("llm_capability",(model,*result)))
            threading.Thread(target=check,daemon=True).start()
        self.root.after(5000,self.check_llm_runtime)

    def correct_llm(self,confirmed=False,folder=None):
        if self.busy:return
        llm_inactive=not self.llm_available or self.llm_checked_model!=self.llm_model.get().strip()
        try:
            folder=folder if folder is not None else self.selected_folder()
            report=R.diagnostic(folder)
            model=self.llm_model.get().strip()
            limit=float(self.llm_limit.get())
            if not report.is_file():
                if confirmed:raise ValueError("Diagnostyka nie utworzyła raportu.")
                if self.dialogs.askyesno("Korekta LLM","Brak raportu. Program wykona najpierw diagnostykę, a następnie korektę wskazanych fragmentów w granicach limitu. Zaktualizuje tylko poprawione PL, zachowując kopie w tech. Wersja eksperymentalna - tylko testy, jakość korekty niezatwierdzona. Kontynuować?"):
                    self.pending_llm=(folder,model,limit)
                    self.run(DIAGNOSTYKA,[],False,"Diagnostyka przed korektą",folder_override=folder)
                    if not self.busy:self.pending_llm=None
                return
            j=json.loads(report.read_text(encoding="utf-8"))
            scope=report_scope(j)
            pct=scope["pct"]
            note=f"Model: {model}\nSzacowany zakres: {pct:.2f}% słów zakwalifikowanych dokumentów; {scope['corpus_pct']:.2f}% całego korpusu\nWstrzymane lub brakujące pary: {scope['held_docs']}\nLimit: {limit:g}% (kolejka priorytetowa, sprawdzana na aktualnych plikach).\n\nTylko potwierdzone problemy z raportu, maksymalnie 4 fragmenty w zapytaniu. Podejrzenia pozostają w raporcie. EN pozostaje bez zmian. Zweryfikowane poprawki zastąpią PL; kopia DeepL trafi do tech. CORE pozostaje kopią kontrolną. Wersja przedpremierowa.\n\nUruchomić?"
            note=("Najpierw bezpieczne poprawki Python i ponowna diagnostyka. Tylko pozostałe potwierdzone problemy trafiają do LLM.\n\n"+note)
            if llm_inactive:note="Program spr\u00f3buje automatycznie uruchomi\u0107 LM Studio i lokalny model tylko w razie potrzeby. Bez modelu wykona sam\u0105 korekt\u0119 Python.\n\n"+note
            if not confirmed and not self.dialogs.askyesno("Korekta",note):return
            self.run(KOREKTA,["--model",model,"--limit",str(limit)],False,"Korekta Python + LLM",folder_override=folder)
        except (OSError,ValueError,KeyError) as exc:
            self.dialogs.showerror("Korekta LLM",str(exc))

    def retry_llm(self):
        if self.busy:return
        try:
            folder=self.selected_folder()
            raw=R.diagnostic(folder).read_bytes()
            p,r=latest_retry(folder,hashlib.sha256(raw).hexdigest())
            work=retry_candidates(r)
            if not work:
                self.schedule_retry_probe()
                self.dialogs.showinfo("Pon\u00f3w nieudane","Brak zada\u0144 do ponowienia w ostatnim raporcie. Zadania po ostatniej nieudanej pr\u00f3bie pozostaj\u0105 bez zmian.")
                return
            note=f"Dokumenty do ponowienia: {len(work)}.\n\nTylko nieudane zadania i dokumenty z b\u0142\u0119dem kodowania przed korekt\u0105. Orygina\u0142y EN i kopia DeepL pozostan\u0105 bez zmian. Udana korekta zaktualizuje PL. Je\u015bli poprzedni CORE wymaga uzupe\u0142nienia, powstanie jego nowa wersja kontrolna.\n\nKontynuowa\u0107?"
            if self.dialogs.askyesno("Pon\u00f3w nieudane",note):
                self.run(KOREKTA,["--model",self.llm_model.get().strip(),"--limit",str(float(self.llm_limit.get())),"--retry"],False,"Ponowienie nieudanych zada\u0144",folder_override=folder)
        except (OSError,ValueError,TypeError,KeyError) as exc:
            self.dialogs.showerror("Pon\u00f3w nieudane",str(exc))

    def open_diagnosis(self):
        try:
            self.safe_open(R.diagnostic(self.selected_folder()))
        except (OSError, ValueError) as exc:
            self.dialogs.showerror("ScalitreCor", str(exc))

    def split_options(self):
        args = ["--tolerancja", self.tolerance.get().replace(",",".")]
        if self.keep.get():
            args.append("--zachowaj-techniczne")
        if not self.overwrite.get():
            args.append("--nie-nadpisuj")
        return args

    def repair_path(self):
        raw = self.folder.get().strip().strip('"')
        if not raw:
            return None
        return Path(raw).expanduser().resolve() / "_naprawa_deepl"

    def open_repair(self):
        pack = self.repair_path()
        if not pack or not (pack / "manifest.json").is_file():
            self.dialogs.showinfo("ScalitreCor", "Brak aktywnego pakietu. Uruchom ROZDZIEL lub Przygotuj pakiet.")
            return
        self.safe_open(pack)

    def import_repair(self):
        if self.busy:
            return
        pack = self.repair_path()
        if not pack or not (pack / "manifest.json").is_file():
            self.dialogs.showinfo("ScalitreCor", "Najpierw przygotuj pakiet naprawczy.")
            return
        if not self.overwrite.get():
            self.dialogs.showinfo("ScalitreCor", "Włącz opcję nadpisywania tłumaczeń, aby ponowić kontrolę po imporcie.")
            return
        files = filedialog.askopenfilenames(title="Wybierz wszystkie poprawione tłumaczenia DeepL (TXT lub ZIP)",
            initialdir=str(pack), filetypes=[("Tłumaczenia DeepL", "*.txt *.zip"), ("Wszystkie pliki", "*.*")])
        if files:
            self.run(WORKFLOW, ["--wczytaj", *self.split_options(), "--pliki", *files], True,
                     "Import naprawy i ponowne rozdzielanie")

    def prepare_repair(self):
        self.tool.set("Pakiet naprawczy DeepL: przygotuj serie")
        self.extra()

    def show_issues(self):
        if not self.warning_lines:
            self.dialogs.showinfo("ScalitreCor", "Brak ostrzeżeń z ostatniej operacji.")
            return
        self.dialogs.showwarning("Ostrzeżenia z ostatniej operacji","\n\n".join(self.warning_lines))

    def extra(self):
        script, args, mutates = TOOLS[self.tool.get()]
        args = list(args)
        if script.name == "napraw_auto.py":
            args += ["--bez-sprzatania"]
        if script == WORKFLOW and "--wczytaj" in args:
            self.import_repair()
            return
        if "--tylko-sprzatanie" in args and self.keep.get():
            args += ["--zachowaj-techniczne"]
        self.run(script, args, mutates, self.tool.get())

    def run(self, script, args, mutates, label, folder_override=None):
        if self.busy:
            return
        self.refresh_dict()
        raw = str(folder_override) if folder_override is not None else self.folder.get().strip().strip('"')
        if not raw:
            self.dialogs.showerror("ScalitreCor", "Wybierz katalog roboczy.")
            return
        folder = Path(raw).expanduser().resolve()
        if not folder.is_dir() or folder == ROOT or ROOT in folder.parents or folder in ROOT.parents:
            self.dialogs.showerror("ScalitreCor", "Wskaż istniejący katalog z tekstami, poza katalogiem programu.")
            return
        if not script.is_file():
            self.dialogs.showerror("ScalitreCor", f"Brak skryptu:\n{script}")
            return
        if mutates:
            note = "Program wykona kopię TXT/ZIP/MD z katalogu i podkatalogów technicznych.\n"
            if script.name == "scal.py":
                note += "Skrypt może nadpisać poprzednie scalenia i zmienić nazwy różnych kopii _copy."
                if "--z-org" in args:
                    note += "\nUWAGA: wybrano również oryginały z org."
            elif script == WORKFLOW and "--wczytaj" in args:
                note += "Program sprawdzi komplet plików, zachowa poprzednie wersje i sam powtórzy rozdzielanie."
            elif script == WORKFLOW and "--przygotuj" in args:
                note += "Program przygotuje lub ponownie wykorzysta pakiet do DeepL."
            elif script.name == "rozdziel.py" or script == WORKFLOW:
                note += "Skrypt może zapisać/zmienić tłumaczenia i przenieść oryginały do org."
            else:
                note += "Narzędzie zapisuje zmiany zgodnie z oryginalną procedurą."
            if not self.dialogs.askyesno("Potwierdź operację", f"{label}\n{folder}\n\n{note}\n\nKontynuować?"):
                return
        self.org.set(False)
        self.recent = [str(folder)] + [x for x in self.recent if x != str(folder)][:11]
        self.combo["values"] = self.recent
        self.busy = True
        if script.name=="scal.py":self.scal_btn.configure(style="Card.Primary.TButton")
        if script==WORKFLOW and ("--rozdziel" in args or "--wczytaj" in args):self.sep_btn.configure(style="Card.Primary.TButton")
        if script==KOREKTA:self.llm_btn.configure(style="Primary.TButton")
        for b in (self.scal_btn, self.sep_btn, self.llm_btn, self.retry_btn, self.tools_btn, self.repair_btn, self.import_btn):
            b.configure(state="disabled")
        self.warning_lines = []
        self.repair_status.set("Operacja w toku…")
        self.summary.set("Operacja w toku…")
        self.status.set("W toku…")
        self.progress.start(50)
        self.add(f"\n===== {label} | {folder} =====\n")
        threading.Thread(target=self.worker, args=(script, folder, args, mutates), daemon=True).start()

    def worker(self, script, folder, args, mutates):
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        log_path = None
        rc = 1
        started = time.monotonic()
        stats = {"script":str(script),"folder":str(folder),"args":list(args),"verified": False, "files": None, "corrections": None, "warnings": [], "czkawka": None, "repair": None, "series": None}
        try:
            log_path = artifact_path(R.org(folder,create=True) if script in (DIAGNOSTYKA,KOREKTA) else folder,"log",stamp,"log")
            with log_path.open("w", encoding="utf-8") as log:
                def emit(s):
                    for row in s.splitlines():
                        m = re.search(r"Zapisano plikow: (\d+)|scalono plikow: (\d+)", row)
                        if m:
                            stats["files"] = int(m.group(1) or m.group(2))
                        m = re.search(r"POPRAWKI SLOWNIKOWE: (\d+) zamian", row)
                        if m:
                            stats["corrections"] = int(m.group(1))
                        m = re.search(r"CZKAWKA: (\d+) miejsc: autopoprawiono (\d+), do przegladu (\d+)", row)
                        if m:
                            stats["czkawka"] = (int(m.group(2)), int(m.group(3)))
                        if row == "SCALITRE: POTWIERDZONO ZAKONCZENIE":
                            stats["verified"] = True
                        if row.startswith("TOLERANCJA: zaakceptowano"):
                            stats["repair"] = "Rozbieżności zaakceptowane. Raport i tłumaczenia są w katalogu roboczym."
                        if row.startswith("LLM SUMMARY: "):
                            try:stats["llm_summary"]=json.loads(row[len("LLM SUMMARY: "):])
                            except (ValueError,TypeError):pass
                        if row.startswith("LLM COMPLETE:"):
                            stats["llm_complete"] = True
                        if row.startswith("NAPRAWA:"):
                            stats["repair"] = row[len("NAPRAWA: "):]
                        m = re.search(r"PAKIET NAPRAWCZY: (\d+) serii", row)
                        if m:
                            stats["series"] = int(m.group(1))
                        if row.startswith(("UWAGA:", "BLAD:", "BŁĄD:", "POMINIETO ", "BLOKADA", "ROZJAZD UKLADU:")):
                            stats["warnings"].append(row)
                    log.write(s)
                    log.flush()
                    self.events.put(("line", s))
                emit(f"Katalog: {folder}\nSkrypt: {script.name} {' '.join(args)}\n")
                if mutates:
                    emit("Tworzę i weryfikuję kopię zapasową…\n")
                    dest = backup_folder(folder, artifact_path(folder,"kopia",stamp,"zip"))
                    emit(f"Kopia: {dest}\n")
                env = os.environ.copy()
                env["PYTHONIOENCODING"] = "utf-8"
                env["PYTHONUTF8"] = "1"
                env["PYTHONDONTWRITEBYTECODE"] = "1"
                tmp = folder
                env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
                with subprocess.Popen(command(script, folder, args), cwd=str(folder), env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                    text=True, encoding="utf-8", errors="replace", creationflags=FLAGS) as proc:
                    for line in proc.stdout:
                        emit(line)
                    rc = proc.wait()
                emit(f"\nKod zakończenia: {rc}\nLog roboczy: {log_path}\n")
            if rc == 0 and stats["verified"] and script == WORKFLOW and ("--rozdziel" in args or "--wczytaj" in args):
                removed = cleanup_completed(folder)
                self.events.put(("line",f"SPRZĄTANIE: usunięto {len(removed)} tymczasowych logów i kopii. Raporty rozdzielenia zachowano w org, diagnostykę w katalogu roboczym.\n"))
                stats["repair"]="Zakończono: tłumaczenia w katalogu, oryginały i raport rozdzielenia w org. Raport diagnostyczny w org, jeśli powstał."
            elif rc == 0 and script == DIAGNOSTYKA:
                if log_path is not None:
                    log_path.unlink(missing_ok=True)
                stats["repair"]="Diagnostyka zakończona: org/raport_diagnostyczny.json. Teksty bez zmian."
            elif rc in (0, 2) and script == KOREKTA and stats.get("llm_complete"):
                if log_path is not None:log_path.unlink(missing_ok=True)
                R.remove_logs(folder)
                stats["repair"]=("Korekta LLM zako\u0144czona. Poprawione PL w katalogu, kopie w tech, raport w org." if rc == 0 else "Korekta LLM zako\u0144czona cz\u0119\u015bciowo. Pomini\u0119te zadania i przyczyny opisano w automatycznym raporcie.")
                if stats.get("llm_summary"):
                    stats["repair"]=polish_summary(stats["llm_summary"])
            elif script == WORKFLOW and ("--rozdziel" in args or "--wczytaj" in args):
                self.events.put(("line","Kopie i log pozostają do czasu potwierdzenia pełnego zakończenia.\n"))
        except Exception as exc:
            self.events.put(("line", f"\nBŁĄD: {exc}\n"))
            stats["warnings"].append(str(exc))
            rc = 1
        stats["seconds"] = round(time.monotonic() - started)
        self.events.put(("done", (rc, stats)))

    def poll(self):
        lines=[]
        def flush_lines():
            if lines:
                self.add("".join(lines))
                lines.clear()
        try:
            for _ in range(250):
                event, value = self.events.get_nowait()
                if event == "line":
                    lines.append(value)
                    continue
                flush_lines()
                if event == "retry_capability":
                    token,ready=value
                    if self.retry_probe_running==token:self.retry_probe_running=None
                    if token==self.retry_probe_token:
                        self.retry_ready=ready
                        self.update_llm_button()
                elif event == "llm_capability":
                    model,available,summary=value
                    self.llm_probe_running=False
                    if model==self.llm_model.get().strip():
                        self.llm_available=available
                        self.llm_checked_model=model
                        if not available:summary += " Python nadal dostępny."
                        if self.llm_status.get()!=summary:
                            self.llm_status.set(summary)
                        self.update_llm_button()
                else:
                    self.busy = False
                    self.progress.stop()
                    rc, stats = value
                    self.warning_lines = stats["warnings"]
                    parts = [f"Czas: {stats['seconds']} s", f"Ostrzeżenia: {len(self.warning_lines)}"]
                    if stats["files"] is not None:
                        parts.append(f"Pliki: {stats['files']}")
                    if stats["corrections"] is not None:
                        parts.append(f"Słownik: {stats['corrections']} zamian")
                    if stats["czkawka"] is not None:
                        a, b = stats["czkawka"]
                        parts.append(f"Czkawka: {a} poprawiono, {b} do przeglądu")
                    if stats["series"] is not None:
                        parts.append(f"Do DeepL: {stats['series']} serii")
                    if stats.get("llm_summary"):
                        ls=stats["llm_summary"]
                        parts=[f"Czas: {stats['seconds']} s",f"CORE: {ls['core']}",f"Poprawki: {ls['changes']}",f"Wstrzymane: {ls['blocked']}",f"Nieudane zadania: {ls['failed']}"]
                        if ls["reasons"]:self.warning_lines.append(polish_summary(ls))
                    self.summary.set("  |  ".join(parts))
                    self.repair_status.set(stats["repair"] or ("Operacja zakończona." if rc == 0 else
                        "Sprawdź ostrzeżenia. Jeśli posiadasz poprawione pliki, wczytaj je ponownie."))
                    self.status.set("Zako\u0144czono cz\u0119\u015bciowo" if rc == 2 and stats.get("llm_complete") else ("Zako\u0144czono z ostrze\u017ceniami (0)" if self.warning_lines else "Zako\u0144czono (0)") if rc == 0 else f"Wymaga uwagi (kod {rc})")
                    for b in (self.scal_btn, self.sep_btn, self.tools_btn, self.repair_btn, self.import_btn):
                        b.configure(state="normal")
                    self.schedule_retry_probe()
                    try:same_folder=self.selected_folder()==Path(stats["folder"])
                    except (OSError,ValueError):same_folder=False
                    if same_folder:
                        outcome=stage_button_result(rc,stats)
                        if outcome:
                            button,sty=outcome
                            getattr(self,button).configure(style=sty)
                    if self.pending_llm is not None:
                        folder,model,limit=self.pending_llm
                        self.pending_llm=None
                        if rc in (0,2) and stats.get("script")==str(DIAGNOSTYKA) and stats.get("folder")==str(folder) and R.diagnostic(folder).is_file():
                            if model==self.llm_model.get().strip() and limit==float(self.llm_limit.get()):
                                self.root.after_idle(lambda f=folder:self.correct_llm(confirmed=True,folder=f))
                            else:self.add("\nKorekta LLM nieuruchomiona: zmieniono model, limit lub dostępność.\n")
        except queue.Empty:
            pass
        finally:
            flush_lines()
        self.root.after(100, self.poll)

    def close(self):
        if self.busy:
            self.dialogs.showwarning("ScalitreCor", "Operacja trwa. Poczekaj na jej zakończenie, aby nie przerwać zapisu plików.")
        else:
            self.root.destroy()

if __name__ == "__main__":
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ScalitreCor.Desktop")
        except (AttributeError,OSError):
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()
