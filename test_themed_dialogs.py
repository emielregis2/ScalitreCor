"""UI regression for themed modal dialogs. Never reads or edits translation files."""
import tkinter as tk
from tkinter import ttk
import liter_gui as g
import time

def main():
    g.probe_llm=lambda *args: (False,"Local dialog test")
    root=tk.Tk()
    app=g.App(root)
    root.title("ScalitreCor - dialog test")
    root.update()
    errors=[]
    durations=[]
    def exercise(fn,kind,action,expect,parent=None):
        def do_action():
            try:
                assert len(app.dialogs.open_windows)==1
                window=next(iter(app.dialogs.open_windows))
                assert window._scalitre_dialog_kind==kind
                assert window.grab_current() is window
                if kind=="question":
                    assert window.focus_get() is window._scalitre_buttons["no"],"Unsafe default"
                if action=="escape":window.event_generate("<Escape>")
                elif action=="return":window.event_generate("<Return>")
                elif action=="close":window.tk.call(window.protocol("WM_DELETE_WINDOW"))
                else:window._scalitre_buttons[action].invoke()
            except Exception as exc:
                errors.append(str(exc))
                for window in list(app.dialogs.open_windows):window.destroy()
        root.after(350,do_action)
        start=time.perf_counter()
        result=fn("Test komunikatu","To komunikat testowy z polskimi znakami: ąęłżźć.\n"+("Długi tekst testowy. "*160 if kind=="warning" else ""),parent=parent)
        durations.append(time.perf_counter()-start)
        assert not errors,errors
        assert result==expect,(kind,action,result,expect)
        assert not app.dialogs.open_windows
    exercise(app.dialogs.showinfo,"info","ok","ok")
    exercise(app.dialogs.showwarning,"warning","ok","ok")
    exercise(app.dialogs.showerror,"error","ok","ok")
    exercise(app.dialogs.askyesno,"question","yes",True)
    exercise(app.dialogs.askyesno,"question","no",False)
    exercise(app.dialogs.askyesno,"question","escape",False)
    exercise(app.dialogs.askyesno,"question","return",False)
    exercise(app.dialogs.askyesno,"question","close",False)
    editor=tk.Toplevel(root);editor.transient(root);editor.title("Test nested")
    nested=tk.Toplevel(editor);nested.transient(editor);nested.title("Test form")
    field=ttk.Entry(nested);field.pack();nested.update();nested.grab_set();field.focus_force()
    exercise(app.dialogs.askyesno,"question","no",False,parent=editor)
    assert root.grab_current() is nested,"Nested grab was not restored"
    nested.grab_release();nested.destroy();editor.destroy()
    app.apply_theme(not app.dark)
    exercise(app.dialogs.showinfo,"info","ok","ok")
    app.apply_theme(not app.dark)
    print("THEMED_DIALOGS_OK 10/10", "max_seconds",round(max(durations),2),flush=True)
    root.destroy()

if __name__=="__main__":main()
