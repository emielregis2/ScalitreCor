"""Synthetic tests: no model or real documents are used."""
from pathlib import Path
import tempfile,hashlib,json,time,tkinter as tk
from unittest.mock import patch
import liter_gui as g

def test():
    with tempfile.TemporaryDirectory() as t:
        temp=Path(t);pending=temp/"pending";final=temp/"final";empty=temp/"empty"
        def report(folder,terminal):
            org=folder/"org";org.mkdir(parents=True,exist_ok=True)
            data=b'{"program":"ScalitreCor.DIAGNOSTYKA"}'
            (org/"raport_diagnostyczny.json").write_bytes(data)
            row={"file":"Example pl.txt","status":"RETRY_EXHAUSTED" if terminal else "RETRY","failed_details":[{"line":1,"code":"INVALID_JSON","terminal":terminal}]}
            (org/"raport_korekty_llm.json").write_text(json.dumps({"program":"ScalitreCor.KOREKTA","status":"PRE_RELEASE_PARTIAL","diagnostic_sha256":hashlib.sha256(data).hexdigest(),"documents":[row]}),encoding="utf-8")
        report(pending,False);report(final,True);empty.mkdir()
        assert g.retry_available(str(pending))
        assert not g.retry_available(str(final))
        assert not g.retry_available(str(empty))
        assert not g.retry_available("")
        with patch.object(g,"probe_llm",return_value=(False,"Test")):
            root=tk.Tk();root.withdraw();app=g.App(root)
            try:
                def wait(ready):
                    deadline=time.monotonic()+4
                    while time.monotonic()<deadline:
                        root.update()
                        if app.retry_probe_timer is None and app.retry_probe_running is None and app.retry_btn.instate(["!disabled"])==ready:return
                        time.sleep(.025)
                    raise AssertionError("Wrong retry button state")
                app.folder.set(str(pending));wait(True)
                previous_token=app.retry_probe_token
                app.folder.set(str(final));assert app.retry_btn.instate(["disabled"])
                app.events.put(("retry_capability",(previous_token,True)))
                wait(False)
                app.folder.set(str(pending));wait(True)
                app.busy=True;app.update_llm_button();assert app.retry_btn.instate(["disabled"])
                report(pending,True);app.busy=False;app.schedule_retry_probe();wait(False)
                app.folder.set(str(empty));wait(False)
                assert app.llm_btn.instate(["!disabled"])
            finally:root.destroy()
    print("GUI_RETRY_BUTTON_OK")
if __name__=="__main__":test()
