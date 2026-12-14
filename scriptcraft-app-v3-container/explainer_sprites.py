"""Cut-out pictures of the 3D library's models, for 2D scenes.

User, 2026-12-14, of a 2D interview set drawn from rectangles ("the 2D chairs don't look like
chairs -- the 2D scenes must have much more fidelity"), then chose: every thing in a 2D scene is a
picture of a real 3D model from the library, and Claude no longer draws things from shapes.

A model's picture is drawn once by headless Chrome with three.js (the same packed mesh and
texture the 3D scenes use), on nothing, seen a little from the side and from above, cropped to
the thing, and kept beside the model as <key>.sprite.png. A scene asks for one with
data-model="the model's name" on an <img> or an svg <image>; the compile puts the picture in.
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import tempfile
import threading
from pathlib import Path
from typing import Optional

SPRITE_PX = 1024            # the square it is drawn in
SPRITE_MAX = 720            # the kept picture's longest side
YAW, PITCH = 24.0, 9.0      # degrees: from the front, a little to its right and above
_LOCK = threading.Lock()
_FAILED: set = set()


def _m3d():
    import explainer_models3d as m
    return m


def _xv():
    import explainer_video as xv
    return xv


def sprite_path(key: str) -> Path:
    return _m3d().library_dir() / f"{key}.sprite.png"


def mesh_key(name: str) -> str:
    """The library mesh that is `name` ('' when the library has no Meshy model of it)."""
    m3d = _m3d()
    try:
        rec = m3d.load(name)
        who = (m3d.person_parts(name)[0] or "").strip().lower()
        if not (rec or {}).get("mesh") and who:
            # A named person: their own figure, whatever look this text gives them.
            for row in m3d.library():
                if row.get("mesh") and (m3d.person_parts(row.get("name") or "")[0] or "").strip().lower() == who:
                    rec = m3d.load(row["name"])
                    break
    except Exception:  # noqa: BLE001
        rec = None
    k = (rec or {}).get("mesh") or ""
    return k if k and m3d.mesh_data(k) else ""


_PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>html,body{margin:0;background:transparent}</style></head>
<body><canvas id="c" width="%(px)d" height="%(px)d"></canvas>
<script src="%(three)s"></script>
<script>
var DATA = %(data)s, T = THREE, PX = %(px)d;
function b64u8(s){var b=atob(s||''),n=b.length,u=new Uint8Array(n);for(var i=0;i<n;i++)u[i]=b.charCodeAt(i);return u;}
function geo(p, box){
  var n=p.n,k,q=new Int16Array(b64u8(p.pos).buffer),pos=new Float32Array(n*3);
  var lo=[box[0],box[1],box[2]],ext=[box[3]-box[0],box[4]-box[1],box[5]-box[2]];
  for(k=0;k<n*3;k++)pos[k]=lo[k%%3]+((q[k]+32767)/65534)*ext[k%%3];
  var g=new T.BufferGeometry();g.setAttribute('position',new T.BufferAttribute(pos,3));
  if(p.nrm){var qn=new Int8Array(b64u8(p.nrm).buffer),nr=new Float32Array(n*3);for(k=0;k<n*3;k++)nr[k]=qn[k]/127;g.setAttribute('normal',new T.BufferAttribute(nr,3));}
  if(p.uv&&p.uvbox){var qu=new Uint16Array(b64u8(p.uv).buffer),ub=p.uvbox,uv=new Float32Array(n*2);
    for(k=0;k<n*2;k++)uv[k]=k%%2?ub[1]+(qu[k]/65535)*(ub[3]-ub[1]):ub[0]+(qu[k]/65535)*(ub[2]-ub[0]);
    g.setAttribute('uv',new T.BufferAttribute(uv,2));}
  var ib=b64u8(p.idx).buffer;g.setIndex(new T.BufferAttribute(p.i32?new Uint32Array(ib):new Uint16Array(ib),1));
  if(!p.nrm)g.computeVertexNormals();return g;
}
function lin(hex){var c=new T.Color(hex);if(c.convertSRGBToLinear)c.convertSRGBToLinear();return c;}
function tex(uri, linear){return new Promise(function(res){
  if(!uri){res(null);return;}
  var img=new Image();img.onload=function(){var t=new T.Texture(img);t.flipY=false;
    if(!linear&&T.sRGBEncoding)t.encoding=T.sRGBEncoding;t.anisotropy=8;t.needsUpdate=true;res(t);};
  img.onerror=function(){res(null);};img.src=uri;});}
window.__ready = (async function(){
  var r=new T.WebGLRenderer({canvas:document.getElementById('c'),antialias:true,alpha:true,preserveDrawingBuffer:true});
  r.setSize(PX,PX,false);r.setClearColor(0x000000,0);
  if(T.sRGBEncoding)r.outputEncoding=T.sRGBEncoding;
  if(T.ACESFilmicToneMapping!=null){r.toneMapping=T.ACESFilmicToneMapping;r.toneMappingExposure=1.0;}
  var sc=new T.Scene(),body=new T.Group();sc.add(body);
  for(var i=0;i<DATA.prims.length;i++){var p=DATA.prims[i];
    var map=p.uv?await tex(p.tex,false):null,nm=p.uv&&p.nmap?await tex(p.nmap,true):null;
    var m=new T.MeshStandardMaterial({color:map?0xffffff:lin(p.color||'#cfcfcf'),map:map,metalness:+p.metal||0,
      roughness:p.rough==null?0.7:+p.rough,side:p.two?T.DoubleSide:T.FrontSide});
    if(nm)m.normalMap=nm;body.add(new T.Mesh(geo(p,DATA.box),m));}
  var bb=new T.Box3().setFromObject(body),c=bb.getCenter(new T.Vector3()),s=bb.getSize(new T.Vector3());
  body.position.set(-c.x,-c.y,-c.z);
  sc.add(new T.HemisphereLight(0xffffff,0xb9b4aa,1.15));
  var key=new T.DirectionalLight(0xffffff,1.7);key.position.set(2.2,3.4,3.0);sc.add(key);
  var fill=new T.DirectionalLight(0xffffff,0.55);fill.position.set(-3,1.2,2);sc.add(fill);
  var rad=0.5*Math.sqrt(s.x*s.x+s.y*s.y+s.z*s.z),fov=22,dist=rad/Math.sin(fov*Math.PI/360)*1.04;
  var cam=new T.PerspectiveCamera(fov,1,dist/50,dist*4),ya=%(yaw)f*Math.PI/180,pi=%(pitch)f*Math.PI/180;
  cam.position.set(Math.sin(ya)*Math.cos(pi)*dist,Math.sin(pi)*dist,Math.cos(ya)*Math.cos(pi)*dist);cam.lookAt(0,0,0);
  r.render(sc,cam);
  window.__sprite=document.getElementById('c').toDataURL('image/png');
  return true;
})();
</script></body></html>"""


async def _shoot(page: Path) -> str:
    xv = _xv()
    chrome = xv.find_chrome()
    if not chrome:
        raise RuntimeError("Model pictures need Chrome or Chromium installed.")
    async with xv._Chrome(*chrome) as ch:
        await ch.open(page, 1.0, transparent=True)
        return await ch.evaluate("window.__sprite || ''")


def _crop(png: bytes) -> bytes:
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    box = im.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if not box:
        raise RuntimeError("the picture came out empty")
    im = im.crop(box)
    im.thumbnail((SPRITE_MAX, SPRITE_MAX), Image.LANCZOS)
    out = io.BytesIO()
    im.save(out, "PNG", optimize=True)
    return out.getvalue()


def make(key: str) -> Optional[Path]:
    """Draw the picture of library mesh `key` (once). None when it cannot be drawn."""
    dest = sprite_path(key)
    if dest.is_file():
        return dest
    if key in _FAILED:
        return None
    with _LOCK:
        if dest.is_file():
            return dest
        data = _m3d().mesh_data(key)
        if not data:
            return None
        three = Path(__file__).resolve().parent / "static" / "explainer" / "three.min.js"
        try:
            with tempfile.TemporaryDirectory() as tmp:
                page = Path(tmp) / "sprite.html"
                page.write_text(_PAGE % {"px": SPRITE_PX, "three": three.as_uri(), "data": json.dumps(data),
                                         "yaw": YAW, "pitch": PITCH}, encoding="utf-8")
                box: dict = {}

                def run():                      # (its own thread: the caller may be inside an event loop)
                    try:
                        box["uri"] = asyncio.run(_shoot(page))
                    except Exception as e:  # noqa: BLE001
                        box["err"] = e
                th = threading.Thread(target=run, name="model-picture", daemon=True)
                th.start()
                th.join(120)
                if box.get("err"):
                    raise box["err"]
                uri = box.get("uri") or ""
            if not uri.startswith("data:image/png;base64,"):
                raise RuntimeError("no picture came back")
            dest.write_bytes(_crop(base64.b64decode(uri.split(",", 1)[1])))
            return dest
        except Exception as e:  # noqa: BLE001 - the scene shows its stand-in
            _FAILED.add(key)
            import logging
            logging.getLogger(__name__).warning("⚠️ Model picture of %s not drawn: %s", key, str(e)[:160])
            return None


def picture(name: str) -> Optional[Path]:
    """The cut-out picture of the library model named `name` (drawn on first use)."""
    k = mesh_key(name)
    return make(k) if k else None


def size(path: Path) -> tuple:
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.size
    except Exception:  # noqa: BLE001
        return (1, 1)


def catalog(limit: int = 160) -> list:
    """The library's Meshy models a 2D scene can show: [{name, aspect}] (width over height of the
    picture, when it is drawn already)."""
    m3d = _m3d()
    out = []
    for rec in m3d.library():
        if not rec.get("mesh"):
            continue
        name = re.sub(r"\s+", " ", str(rec.get("name") or "")).strip()
        if not name or name.lower().startswith(("screen audience", "living room")):
            continue
        k = mesh_key(name)
        if not k:
            continue
        p = sprite_path(k)
        w, h = size(p) if p.is_file() else (0, 0)
        out.append({"name": name, "aspect": round(w / h, 2) if h else 0})
    return out[:limit]


def placeholder_uri(name: str) -> str:
    """What stands where a model's picture will be: an outline with nothing in it."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 260"><rect x="6" y="6" width="188" height="248" rx="14" '
           'fill="#9aa8c0" fill-opacity="0.10" stroke="#9aa8c0" stroke-opacity="0.75" stroke-width="3" stroke-dasharray="10 9"/></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
