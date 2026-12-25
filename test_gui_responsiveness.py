"""Manual Windows GUI regression: synthetic UI events only, no documents or LLM."""
import time
import statistics
import tkinter as tk
import liter_gui as g

def test():
    g.probe_llm=lambda *args: (False,"Local GUI test")
    root=tk.Tk()
    root.withdraw()
    app=g.App(root)
    root.title("ScalitreCor - responsiveness test")
    root.geometry("950x680+60+60")
    root.deiconify()
    after=time.perf_counter()
    intervals=[]
    count=0
    line="Synthetic diagnostic result: "+"x"*180+"\n"
    def tick():
        nonlocal after,count
        now=time.perf_counter()
        intervals.append((now-after)*1000)
        after=now
        count+=1
        if count%4==1:
            app.scal_btn.state(["active"]);app.tools_btn.state(["active"])
        elif count%4==3:
            app.scal_btn.state(["!active"]);app.tools_btn.state(["!active"])
        if count in (12,24):
            root.geometry(f"{950+count}x{680+count}+60+60")
        if count==30:
            for _ in range(1000):app.events.put(("line",line))
        if count>=55:
            root.quit()
        else:root.after(50,tick)
    root.after(50,tick)
    root.mainloop()
    assert app.events.empty(), "Log events not drained"
    txt=app.log.get("1.0","end")
    assert txt.count("Synthetic diagnostic result: ")==1000
    print("GUI_RESPONSE", "median_ms",round(statistics.median(intervals),1), "max_ms",round(max(intervals),1), "synthetic_lines",1000,flush=True)
    print("GUI_REQUESTED_SIZES",app.scal_btn.winfo_reqheight(),app.tools_btn.winfo_reqheight(),app.max_button.winfo_reqheight(),flush=True)
    root.destroy()
    assert max(intervals)<1000,"GUI stalled for >= 1 second"
    print("GUI_RESPONSIVENESS_OK",flush=True)
if __name__=="__main__":
    test()
