"""ScalitreCor modal messages, using the existing responsive ttk theme."""
import os
import tkinter as tk
from tkinter import ttk, font as tkfont

class Dialogs:
    """Modal messages with safe defaults, nested grab restoration, and theme tracking."""
    KINDS = {
        "info": ("i", "#397bc8", "#72a8ff"),
        "question": ("?", "#4758c7", "#929cfb"),
        "warning": ("!", "#b16b14", "#f0ac48"),
        "error": ("×", "#bd3441", "#f07880"),
    }

    def __init__(self, root, palette, dark=lambda: True, frame=None, titlebar=None, move=None, icon=None):
        self.root=root
        self.palette=palette
        self.dark=dark
        self.frame=frame
        self.titlebar=titlebar
        self.move=move
        self.icon=icon
        self.open_windows={}
        self.decorated=set()

    def decorate_window(self, window):
        """Keep ordinary form windows native, but follow the system titlebar theme."""
        if self.icon and os.name=="nt":
            try: window.iconbitmap(str(self.icon))
            except tk.TclError: pass
        if self.titlebar:
            try: self.titlebar(window,self.dark())
            except (OSError,AttributeError,tk.TclError): pass
            window.bind("<Map>",lambda e: self.titlebar(window,self.dark()) if e.widget is window else None,add="+")
        self.decorated.add(window)
        window.bind("<Destroy>",lambda e: self.decorated.discard(window) if e.widget is window else None,add="+")

    def refresh(self):
        for callback in list(self.open_windows.values()):
            try: callback()
            except tk.TclError: pass
        if self.titlebar:
            for window in list(self.decorated):
                try: self.titlebar(window,self.dark())
                except (OSError,AttributeError,tk.TclError): pass

    def showinfo(self,title,message,parent=None): return self._show("info",title,message,parent)
    def showwarning(self,title,message,parent=None): return self._show("warning",title,message,parent)
    def showerror(self,title,message,parent=None): return self._show("error",title,message,parent)
    def askyesno(self,title,message,parent=None): return bool(self._show("question",title,message,parent))

    def _show(self,kind,title,message,parent):
        parent=(parent or self.root).winfo_toplevel()
        # A rule-edit form may own the grab even if its editor was passed as parent.
        previous_grab=parent.grab_current()
        previous_status=previous_grab.grab_status() if previous_grab else None
        previous_focus=parent.focus_get()
        if previous_grab:
            active=previous_grab.winfo_toplevel()
            if active is not parent and str(active).startswith(str(parent).rstrip(".")+"."):
                parent=active
        win=tk.Toplevel(parent)
        win.withdraw()
        win.title(str(title))
        win.transient(parent)
        win.resizable(False,False)
        if self.icon and os.name=="nt":
            try: win.iconbitmap(str(self.icon))
            except tk.TclError: pass
        win._scalitre_dialog_kind=kind
        answer=False
        finished=False

        def finish(value=False):
            nonlocal answer,finished
            if finished:return
            answer=value
            finished=True
            try:
                if win.grab_current() is win:win.grab_release()
                win.destroy()
            except tk.TclError:pass

        p=self.palette()
        border=tk.Frame(win,bg=p["border"],padx=1,pady=1)
        border.pack(fill="both",expand=True)
        surface=tk.Frame(border,bg=p["bg"])
        surface.pack(fill="both",expand=True)
        header=tk.Frame(surface,bg=p["header"],padx=15,pady=6)
        header.pack(fill="x")
        title_label=tk.Label(header,text=str(title),bg=p["header"],fg=p["text"],font=("Segoe UI",13,"bold"),anchor="w")
        title_label.pack(side="left",fill="x",expand=True)
        close=ttk.Button(header,text="×",style="Close.TButton",width=3,command=finish)
        close.pack(side="right")
        if self.move:
            for widget in (header,title_label):
                widget.bind("<ButtonPress-1>",lambda e:self.move(win))
        content=tk.Frame(surface,bg=p["bg"],padx=20,pady=18)
        content.pack(fill="both",expand=True)
        glyph,light_accent,dark_accent=self.KINDS[kind]
        icon=tk.Canvas(content,width=42,height=42,highlightthickness=0,borderwidth=0,bg=p["bg"])
        icon.pack(side="left",anchor="n",padx=(0,16))
        circle=icon.create_oval(2,2,40,40,outline="",fill=dark_accent if self.dark() else light_accent)
        mark=icon.create_text(21,21,text=glyph,font=("Segoe UI",19,"bold"),fill="#ffffff")
        # Use the same Segoe UI font as the main window; cap and scroll longer messages.
        text_font=tkfont.Font(root=win,family="Segoe UI",size=11)
        available=max(240,min(500,win.winfo_screenwidth()-180))
        char_width=max(1,text_font.measure("0"))
        cols=max(25,min(70,available//char_width))
        import textwrap
        lines=sum(max(1,len(textwrap.wrap(line,width=cols,break_long_words=True,break_on_hyphens=False))) for line in str(message).split("\n"))
        height=max(2,min(15,lines+1))
        text_frame=tk.Frame(content,bg=p["bg"])
        text_frame.pack(side="left",fill="both",expand=True)
        text=tk.Text(text_frame,width=cols,height=height,font=text_font,wrap="word",relief="flat",borderwidth=0,highlightthickness=0,
                     bg=p["bg"],fg=p["text"],padx=0,pady=1,selectbackground=p["select"],selectforeground=p["select_text"],cursor="arrow")
        text.insert("1.0",str(message))
        text.configure(state="disabled")
        # Show a scrollbar only when needed, including unexpectedly wrapped text.
        scroll=ttk.Scrollbar(text_frame,orient="vertical",command=text.yview)
        def scroll_changed(first,last):
            scroll.set(first,last)
            needed=float(first)>0 or float(last)<0.99999
            if needed and not scroll.winfo_manager():
                scroll.pack(side="right",fill="y",padx=(6,0))
            elif not needed and scroll.winfo_manager():
                scroll.pack_forget()
        text.configure(yscrollcommand=scroll_changed)
        text.pack(side="left",fill="both",expand=True)
        footer=tk.Frame(surface,bg=p["bg"],padx=20,pady=14)
        footer.pack(fill="x")
        if kind=="question":
            yes=ttk.Button(footer,text="Tak",style="Primary.TButton",width=10,command=lambda:finish(True))
            no=ttk.Button(footer,text="Nie",style="TButton",width=10,command=finish)
            yes.pack(side="right",padx=(8,0))
            no.pack(side="right")
            default=no
            win._scalitre_buttons={"yes":yes,"no":no}
        else:
            ok=ttk.Button(footer,text="OK",style="Primary.TButton",width=10,command=lambda:finish(True))
            ok.pack(side="right")
            default=ok
            win._scalitre_buttons={"ok":ok}

        def refresh():
            p=self.palette()
            win.configure(bg=p["bg"])
            border.configure(bg=p["border"])
            for widget in (surface,content,text_frame,footer,icon):
                widget.configure(bg=p["bg"])
            header.configure(bg=p["header"])
            title_label.configure(bg=p["header"],fg=p["text"])
            text.configure(bg=p["bg"],fg=p["text"],selectbackground=p["select"],selectforeground=p["select_text"])
            icon.itemconfigure(circle,fill=dark_accent if self.dark() else light_accent)
            icon.itemconfigure(mark,fill="#182231" if self.dark() else "#ffffff")
            if self.titlebar:self.titlebar(win,self.dark())
        self.open_windows[win]=refresh
        refresh()
        win.protocol("WM_DELETE_WINDOW",finish)
        win.bind("<Escape>",lambda e:(finish(),"break")[1])
        def enter(event):
            focused=win.focus_get()
            if focused in win._scalitre_buttons.values():focused.invoke()
            else:default.invoke()
            return "break"
        win.bind("<Return>",enter)
        win.bind("<KP_Enter>",enter)

        try:
            win.update_idletasks()
            w,h=win.winfo_reqwidth(),win.winfo_reqheight()
            if parent.winfo_viewable():
                x=parent.winfo_rootx()+(parent.winfo_width()-w)//2
                y=parent.winfo_rooty()+(parent.winfo_height()-h)//2
            else:
                x=(win.winfo_screenwidth()-w)//2;y=(win.winfo_screenheight()-h)//2
            # Keep the header visible on the primary display; center relative to other monitors.
            if 0<=parent.winfo_rootx()<win.winfo_screenwidth():
                x=max(0,min(x,win.winfo_screenwidth()-w))
                y=max(0,min(y,win.winfo_screenheight()-h-40))
            win.geometry(f"+{x}+{y}" if x>=0 and y>=0 else f"{x:+d}{y:+d}")
            win.deiconify()
            win.wait_visibility()
            if self.frame:
                try:self.frame(win)
                except (OSError,AttributeError,tk.TclError):pass
            win.lift(parent)
            win.grab_set()
            default.focus_force()
            win.wait_window()
        except tk.TclError:
            finish()
        finally:
            self.open_windows.pop(win,None)
            if previous_grab:
                try:
                    if previous_grab.winfo_exists():
                        if previous_status=="global":previous_grab.grab_set_global()
                        else:previous_grab.grab_set()
                except tk.TclError:pass
            if previous_focus:
                try:
                    if previous_focus.winfo_exists():previous_focus.focus_set()
                except tk.TclError:pass
        return answer if kind=="question" else "ok"
