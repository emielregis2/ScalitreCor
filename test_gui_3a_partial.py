
"""Local UI test with synthetic partial result; no corpus."""
import sys,os,ctypes
from pathlib import Path
import tkinter as tk
from liter_gui import App,KOREKTA
def main():
    root=tk.Tk();print('TK_OK',flush=True);app=App(root);print('APP_OK',flush=True)
    root.deiconify();root.lift()
    def complete():
        app.events.put(("done",(2,{"warnings":[],"seconds":12,"files":None,"corrections":None,"czkawka":None,"series":None,"repair":"Korekta LLM zakonczona czesciowo. Propozycje i raport w katalogu roboczym.","llm_complete":True,"script":str(KOREKTA),"folder":""})))
        app.poll();root.update_idletasks();print('STATE_OK',flush=True)
        assert app.status.get()=="Zako\u0144czono cz\u0119\u015bciowo"
        assert not app.busy
        root.after(1000,capture)
    def capture():
        # Capture only the test window, never the entire desktop.
        import struct,zlib
        from ctypes import wintypes
        u,g=ctypes.windll.user32,ctypes.windll.gdi32
        u.GetAncestor.restype=wintypes.HWND;u.GetWindowDC.restype=wintypes.HDC
        g.CreateCompatibleDC.restype=wintypes.HDC;g.CreateCompatibleBitmap.restype=wintypes.HBITMAP
        g.SelectObject.restype=wintypes.HANDLE
        u.GetAncestor.argtypes=[wintypes.HWND,wintypes.UINT]
        u.GetWindowDC.argtypes=[wintypes.HWND]
        u.GetWindowRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
        u.PrintWindow.argtypes=[wintypes.HWND,wintypes.HDC,wintypes.UINT]
        g.CreateCompatibleDC.argtypes=[wintypes.HDC]
        g.CreateCompatibleBitmap.argtypes=[wintypes.HDC,ctypes.c_int,ctypes.c_int]
        g.SelectObject.argtypes=[wintypes.HDC,wintypes.HANDLE]
        g.GetDIBits.argtypes=[wintypes.HDC,wintypes.HBITMAP,wintypes.UINT,wintypes.UINT,ctypes.c_void_p,ctypes.c_void_p,wintypes.UINT]
        g.DeleteObject.argtypes=[wintypes.HANDLE]
        g.DeleteDC.argtypes=[wintypes.HDC]
        u.ReleaseDC.argtypes=[wintypes.HWND,wintypes.HDC]
        hwnd=u.GetAncestor(wintypes.HWND(root.winfo_id()),2)
        rect=wintypes.RECT();u.GetWindowRect(hwnd,ctypes.byref(rect));w,h=rect.right-rect.left,rect.bottom-rect.top
        dc=u.GetWindowDC(hwnd);mem=g.CreateCompatibleDC(dc);bmp=g.CreateCompatibleBitmap(dc,w,h);old=g.SelectObject(mem,bmp)
        try:
            assert u.PrintWindow(hwnd,mem,2),"PrintWindow failed"
            class BI(ctypes.Structure):
                _fields_=[("size",wintypes.DWORD),("width",wintypes.LONG),("height",wintypes.LONG),("planes",wintypes.WORD),("bits",wintypes.WORD),("compression",wintypes.DWORD),("image_size",wintypes.DWORD),("x",wintypes.LONG),("y",wintypes.LONG),("used",wintypes.DWORD),("important",wintypes.DWORD)]
            bi=BI(ctypes.sizeof(BI),w,-h,1,32,0,w*h*4,0,0,0,0);buf=ctypes.create_string_buffer(w*h*4)
            g.SelectObject(mem,old)
            assert g.GetDIBits(mem,bmp,0,h,buf,ctypes.byref(bi),0)==h,"GetDIBits failed"
            out=Path(os.environ["LOCALAPPDATA"])/"ScalitreCorAI"/"gui_3a_partial.png"
            raw=buf.raw;rows=[]
            for y in range(h):
                r=raw[y*w*4:(y+1)*w*4];rgb=bytearray(w*3);rgb[0::3]=r[2::4];rgb[1::3]=r[1::4];rgb[2::3]=r[0::4];rows.append(b"\0"+rgb)
            def chunk(k,d):return struct.pack(">I",len(d))+k+d+struct.pack(">I",zlib.crc32(k+d)&0xffffffff)
            out.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(b"".join(rows)))+chunk(b"IEND",b""))
            print("GUI_PARTIAL_OK",out,w,h)
        finally:
            g.DeleteObject(bmp);g.DeleteDC(mem);u.ReleaseDC(hwnd,dc);root.destroy()
    root.after(350,complete)
    root.after(12000,root.destroy)
    root.mainloop()
if __name__=="__main__":main()

