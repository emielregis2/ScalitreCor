"""Rounded, DPI-aware ttk surfaces using only the Python standard library."""
import base64
import struct
import zlib
import tkinter as tk

def _rgb(value):
    return tuple(int(value[i:i+2],16) for i in (1,3,5))

def _image(root, fill, radius, outline=None, stroke=1, surface=None, tile=(16,4)):
    n = 2*radius+3
    fg = _rgb(fill)
    edge = _rgb(outline or fill)
    back = _rgb(surface) if surface else None
    def inside(x,y,inset):
        r = max(0,radius-inset)
        cx = min(max(x,inset+r),n-inset-r)
        cy = min(max(y,inset+r),n-inset-r)
        return inset<=x<n-inset and inset<=y<n-inset and (x-cx)**2+(y-cy)**2<=r*r
    pixels=bytearray()
    for y in range(n):
        pixels.append(0)
        for x in range(n):
            outer=inner=0
            for sy in range(4):
                for sx in range(4):
                    px=x+(sx+.5)/4; py=y+(sy+.5)/4
                    if inside(px,py,0):
                        outer+=1
                        inner+=inside(px,py,stroke) if outline else 1
            color=tuple(round((fg[i]*inner+edge[i]*(outer-inner))/outer) for i in range(3)) if outer else (0,0,0)
            if back is not None:
                color=tuple(round((fg[i]*inner+edge[i]*(outer-inner)+back[i]*(16-outer))/16) for i in range(3))
                pixels.extend((*color,255))
            else:
                pixels.extend((*color,round(255*outer/16)))
    # Match the original rounded corners; enlarge only the uniform center.
    tile_x,tile_y = tile
    border = radius+1
    row_size = 1+n*4
    rows = []
    for y in range(n):
        row = pixels[y*row_size:(y+1)*row_size]
        cut = 1+border*4
        rows.append(bytes(row[:cut]+row[cut:cut+4]*tile_x+row[cut+4:]))
    pixels = b"".join(rows[:border]+[rows[border]]*tile_y+rows[border+1:])
    width,height = 2*border+tile_x,2*border+tile_y
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",width,height,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(pixels))+chunk(b"IEND",b"")
    return tk.PhotoImage(master=root,data=base64.b64encode(png))

def use_rounded_theme(root, style, p, dark):
    cache=getattr(root,"_rounded_surfaces",None)
    if cache is None:
        cache=root._rounded_surfaces={}
    ratio=max(1.,float(root.tk.call("tk","scaling"))/(96/72))
    name="scalitre_dark" if dark else "scalitre_light"
    if name in cache:
        if style.theme_use()!=name:
            style.theme_use(name)
        return
    style.theme_create(name,parent="clam")
    style.theme_use(name)
    refs=cache[name]=[]
    def image(fill,radius,outline=None,stroke=1,surface=None,tile=(16,4)):
        obj=_image(root,fill,radius,outline,stroke,surface,tile);refs.append(obj);return obj
    def element(kind,fill,radius,outline=None,states=(),surface=None):
        if kind=="Rounded.card":
            tile=(192,96)
        elif "Primary" in kind or "Split" in kind or "Success" in kind or "Error" in kind:
            tile=(96,12)
        elif "Window" in kind or "Close" in kind:
            tile=(12,3)
        elif kind=="Rounded.TButton":
            tile=(40,6)
        else:
            tile=(16,4)
        normal=image(fill,radius,outline,surface=surface,tile=tile)
        variants=[(state,image(color,radius,border,width,surface,tile)) for state,color,border,width in states]
        style.element_create(kind,"image",normal,*variants,border=radius+1,padding=0,sticky="nsew")
    radius=max(9,round(12*ratio))
    for label,normal,hover,surface in (
        ("TButton",p["button"],p["hover"],p["bg"]),
        ("Primary.TButton",p["accent"],p["accent_hover"],p["bg"]),
        ("Card.Primary.TButton",p["accent"],p["accent_hover"],p["field"]),
        ("Split.TButton",p["split"],p["split_hover"],p["bg"]),
        ("Success.TButton","#207b43","#298e51",p["bg"]),
        ("Card.Success.TButton","#207b43","#298e51",p["field"]),
        ("Error.TButton","#b53a38","#ca4947",p["bg"]),
        ("Card.Error.TButton","#b53a38","#ca4947",p["field"]),
        ("Window.TButton",p["header"],p["hover"],p["header"]),
        ("Close.TButton",p["header"],"#c42b1c",p["header"]),
    ):
        kind="Rounded."+label.replace(".","_")
        element(kind,normal,radius,states=(
            ("disabled",p["disabled"],None,1),
            ("pressed",hover,p["progress"],1),
            ("active focus",hover,p["progress"],2),
            ("focus",normal,p["progress"],2),
            ("active",hover,None,1),
        ),surface=surface)
        style.layout(label,[(kind,{"sticky":"nsew","children":[("Button.padding",{"sticky":"nsew","children":[("Button.label",{"sticky":""})]})]})])
    element("Rounded.card",p["field"],max(10,round(14*ratio)),p["border"])
    style.layout("Card.TFrame",[("Rounded.card",{"sticky":"nsew"})])
    for key,bg,fg in (
        ("Active", "#293b2b" if dark else "#e2f2e5", "#88cf8b" if dark else "#226c35"),
        ("Neutral",p["button"],p["muted"]),
        ("Context","#403629" if dark else "#fff0d6","#eac17b" if dark else "#885b15"),
    ):
        kind="Rounded."+key
        element(kind,bg,max(7,round(10*ratio)),surface=p["field"])
        label=key+".Badge.TLabel"
        style.layout(label,[(kind,{"sticky":"nsew","children":[("Label.padding",{"sticky":"nsew","children":[("Label.label",{"sticky":""})]})]})])
        style.configure(label,foreground=fg,background=p["field"],font=("Segoe UI",10,"bold"),padding=(8,3))

