#!/usr/bin/env python3
"""Bakes the room (room.py) into web/public/lab/: geometry, lightmaps, reflection panoramas, the view outside.

    python bake.py WORKDIR STEP [quality]

Steps, each reading what the earlier ones left in WORKDIR/bake (see README.md):
    scene      build the room, lay out the lightmap charts, save scene.blend
    lightA lightB vertex      irradiance: two atlases, and per vertex for bars, tubes and small things
    panowet panoisle          HDR panoramas the glass and metal reflect
    export     room.glb (uncompressed), lightmaps and panoramas as webp, meta.json
"""
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import bpy
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import light  # noqa: E402
from room import P, Room  # noqa: E402

WORK = Path(sys.argv[1]).resolve()
OUT = WORK / "bake"
WEB = Path(__file__).resolve().parents[2] / "web/public/lab"
SIZE = 2048
PAD = 3
PANOS = {"wet": (4, 24, 14), "isle": (52, 46, 292)}


# ---------------------------------------------------------------------------------------------------- lightmap charts
def charts(ob):
    """Groups the faces of a box by the axis they face and measures each group: [(faces, axes, lo, size)]."""
    me = ob.data
    n = np.empty(len(me.polygons) * 3)
    me.polygons.foreach_get("normal", n)
    n = n.reshape(-1, 3)
    ax = np.abs(n + 1e-4 * np.array([1, 2, 3])).argmax(1)
    side = ax * 2 + (n[np.arange(len(n)), ax] > 0)
    co = np.array([v.co for v in me.vertices])
    res = []
    for s in np.unique(side):
        faces = np.nonzero(side == s)[0]
        axes = [i for i in range(3) if i != s // 2]
        idx = np.unique(np.concatenate([list(me.polygons[f].vertices) for f in faces]))
        p = co[idx][:, axes]
        res.append([ob, faces, axes, p.min(0), np.ptp(p, 0)])
    return res


def pack(rects, width):
    """Skyline packing (bottom-left); rects [(w, h)] -> positions, height."""
    order = sorted(range(len(rects)), key=lambda i: (-rects[i][1], -rects[i][0]))
    sky = np.zeros(width, np.int32)
    pos = [None] * len(rects)
    for i in order:
        w, h = rects[i]
        win = np.lib.stride_tricks.sliding_window_view(sky, w).max(1)
        x = int(win.argmin())
        pos[i] = (x, int(win[x]))
        sky[x:x + w] = win[x] + h
    return pos, int(sky.max())


def layout_charts(parts):
    cs = [c + [d] for o, _, d in parts for c in charts(o)]
    lo, hi = 0.3, 4.0
    for _ in range(12):
        k = math.sqrt(lo * hi)
        rects = []
        for _, _, _, _, size, d in cs:
            w, h = (max(2, math.ceil(s * d * k)) + 2 * PAD for s in size)
            rects.append((w, h) if w >= h else (h, w))
        if max(r[0] for r in rects) > SIZE:
            hi = k
            continue
        pos, top = pack(rects, SIZE)
        if top <= SIZE:
            lo, best = k, (pos, rects)
        else:
            hi = k
    pos, rects = best
    for (ob, faces, axes, org, size, d), (x, y) in zip(cs, pos):
        me = ob.data
        lm = me.uv_layers.get("LM") or me.uv_layers.new(name="LM")
        w, h = (max(2, math.ceil(s * d * lo)) for s in size)
        for f in faces:
            for li in me.polygons[f].loop_indices:
                c = me.vertices[me.loops[li].vertex_index].co
                u = (c[axes[0]] - org[0]) / max(size[0], 1e-6) * (w - 1) + 0.5
                v = (c[axes[1]] - org[1]) / max(size[1], 1e-6) * (h - 1) + 0.5
                if w < h:
                    u, v = v, u
                lm.data[li].uv = ((x + PAD + u) / SIZE, (y + PAD + v) / SIZE)
    print(f"{len(cs)} charts, {lo:.2f} of the asked density, fill {sum(a * b for a, b in rects) / SIZE ** 2:.2f}")


def join(obs, name):
    bpy.ops.object.select_all(action="DESELECT")
    for o in obs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.join()
    o = bpy.context.view_layer.objects.active
    o.name = o.data.name = name
    return o


def scene():
    r = Room(WORK).build()
    groups = {k: [p for p in r.parts if p[1] == k] for k in "ABV"}
    for k in "AB":
        layout_charts(groups[k])
    for k, ps in groups.items():
        join([p[0] for p in ps], "room" + k)
    rest = [p[0] for p in r.parts if p[1] == "none"]
    join(rest, "roomN")
    r.add_instruments()
    light.sky(WORK)
    OUT.mkdir(exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / "scene.blend"), compress=False)


# ---------------------------------------------------------------------------------------------------- light
def hide_glass():
    """Glass is left out of the light transport: split from the lamps and removed."""
    o = bpy.data.objects["roomN"]
    me = o.data
    gl = [i for i, m in enumerate(me.materials) if m.name == "glass"]
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in gl], context="FACES")
    bm.to_mesh(me)


def matte():
    """Diffuse-only, without relief: what the irradiance bake should see."""
    for m in bpy.data.materials:
        if not m.use_nodes or "Principled BSDF" not in m.node_tree.nodes:
            continue
        b = m.node_tree.nodes["Principled BSDF"]
        for k in ("Metallic", "Normal"):
            for ln in list(b.inputs[k].links):
                m.node_tree.links.remove(ln)
        b.inputs["Metallic"].default_value = 0


def bake_setup(samples):
    sc = light.cycles(samples, False, 7)
    sc.cycles.use_adaptive_sampling = False
    bk = sc.render.bake
    bk.use_pass_direct = bk.use_pass_indirect = True
    bk.use_pass_color = False
    bk.use_clear = True
    hide_glass()
    matte()
    return sc, bk


def select(o):
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o


def write_pfm(path, a):
    with open(path, "wb") as f:
        f.write(b"PF\n%d %d\n-1.0\n" % (a.shape[1], a.shape[0]))
        f.write(a.astype("<f4").tobytes())


def read_pfm(path):
    with open(path, "rb") as f:
        f.readline()
        w, h = map(int, f.readline().split())
        f.readline()
        return np.frombuffer(f.read(), "<f4").reshape(h, w, 3).copy()


def denoise(a, lightmap=False):
    tool = next(WORK.parent.glob("oidn/*/bin/oidnDenoise"), "oidnDenoise")
    write_pfm(OUT / "n.pfm", a)
    subprocess.run([str(tool), "-f", "RTLightmap" if lightmap else "RT", "--hdr", str(OUT / "n.pfm"), "-o", str(OUT / "d.pfm")], check=True, stdout=subprocess.DEVNULL)
    return read_pfm(OUT / "d.pfm")


def light_atlas(k, samples):
    sc, bk = bake_setup(samples)
    o = bpy.data.objects["room" + k]
    im = bpy.data.images.new("LM" + k, SIZE, SIZE, float_buffer=True, alpha=True)
    im.generated_color = (0, 0, 0, 0)
    for m in o.data.materials:
        nt = m.node_tree
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = im
        nt.nodes.active = t
    o.data.uv_layers.active = o.data.uv_layers["LM"]
    select(o)
    bk.target = "IMAGE_TEXTURES"
    bk.margin, bk.margin_type = PAD + 1, "EXTEND"
    bpy.ops.object.bake(type="DIFFUSE")
    a = np.empty(SIZE * SIZE * 4, np.float32)
    im.pixels.foreach_get(a)
    np.save(OUT / f"lm{k}_raw.npy", a.reshape(SIZE, SIZE, 4)[..., :3])


def light_vertex(samples):
    sc, bk = bake_setup(samples)
    o = bpy.data.objects["roomV"]
    me = o.data
    while me.color_attributes:
        me.color_attributes.remove(me.color_attributes[0])
    at = me.color_attributes.new("light", "FLOAT_COLOR", "CORNER")
    me.color_attributes.active_color = at
    select(o)
    bk.target = "VERTEX_COLORS"
    bpy.ops.object.bake(type="DIFFUSE")
    a = np.empty(len(me.loops) * 4, np.float32)
    me.color_attributes["light"].data.foreach_get("color", a)
    np.save(OUT / "lv_raw.npy", a.reshape(-1, 4)[:, :3])


def pano(name, samples):
    sc = light.cycles(samples, False, 5)
    hide_glass()
    if name == "wet":  # the instruments of the wet bench stand around the camera
        for o in bpy.data.objects:
            if o.name.startswith("occ_") and o.name.split("_")[1].split(".")[0] in ("hotplate", "phmeter", "balance", "burner", "electrochem", "titration"):
                o.hide_render = True
    else:
        for o in bpy.data.objects:
            if o.name.startswith("occ_") and o.name.split("_")[1].split(".")[0] in ("ms", "monitor1"):
                o.hide_render = True
    cam = bpy.data.cameras.new("pano")
    cam.type = "PANO"
    cam.panorama_type = "EQUIRECTANGULAR"
    cam.clip_end = 1e5
    co = bpy.data.objects.new("pano", cam)
    sc.collection.objects.link(co)
    sc.camera = co
    co.location = P(*PANOS[name])
    co.rotation_euler = (math.pi / 2, 0, -math.pi / 2)  # toward +x, as three.js reads an equirectangular map
    sc.render.resolution_x, sc.render.resolution_y = 2048, 1024
    sc.render.image_settings.file_format = "OPEN_EXR"
    sc.render.image_settings.color_depth = "32"
    sc.render.filepath = str(OUT / f"pano_{name}.exr")
    bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load(sc.render.filepath)
    a = np.empty(2048 * 1024 * 4, np.float32)
    im.pixels.foreach_get(a)
    np.save(OUT / f"pano_{name}.npy", a.reshape(1024, 2048, 4)[..., :3])


# ---------------------------------------------------------------------------------------------------- export
def webp(a, path, q):
    """a: rows bottom-up in 0..1."""
    rng = np.random.default_rng(1)
    b = np.clip(a * 255 + rng.random(a.shape) - 0.5 + 0.5, 0, 255).astype(np.uint8)
    Image.fromarray(b[::-1]).save(path, quality=q, method=6)
    print(path.name, path.stat().st_size // 1024, "kB")


def srgb(x):
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.maximum(x, 1e-9) ** (1 / 2.4) - 0.055)


def outside():
    """The part of the sky panorama the windows look at, as seen from the room, log coded like the reflection maps."""
    im = bpy.data.images.load(str(WORK / "outside.hdr"))
    w, h = im.size
    a = np.empty(w * h * 4, np.float32)
    im.pixels.foreach_get(a)
    a = a.reshape(h, w, 4)[..., :3] * light.SKY_STRENGTH
    # directions: azimuth from -x toward -z .. +z (+-85 deg), elevation -45 .. 55 deg
    W, H = 2048, 1205
    az = np.radians(np.linspace(-85, 85, W))[None, :]
    el = np.radians(np.linspace(-45, 55, H))[:, None]
    x, y, z = -np.cos(el) * np.cos(az), np.sin(el) + 0 * az, np.cos(el) * np.sin(az)
    # three -> blender, the mapping node's rotation about z, blender's equirectangular lookup
    bx, by, bz = x, -z, y
    c, s = math.cos(light.SKY_TURN), math.sin(light.SKY_TURN)
    bx, by = c * bx - s * by, s * bx + c * by
    u = (np.arctan2(by, -bx) / (2 * np.pi) + 0.5) % 1 * w - 0.5
    v = np.clip((np.arctan2(bz, np.hypot(bx, by)) / np.pi + 0.5) * h - 0.5, 0, h - 1.001)
    i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    fu, fv = (u - i)[..., None], (v - j)[..., None]
    g = lambda di, dj: a[np.clip(j + dj, 0, h - 1), (i + di) % w]
    return (g(0, 0) * (1 - fu) + g(1, 0) * fu) * (1 - fv) + (g(0, 1) * (1 - fu) + g(1, 1) * fu) * fv


LOG = (-9.0, 5.0)


def logcode(a):
    return np.clip((np.log2(np.maximum(a, 1e-6)) - LOG[0]) / (LOG[1] - LOG[0]), 0, 1)


def export():
    WEB.mkdir(parents=True, exist_ok=True)
    meta = {"log2": LOG, "panos": {k: v for k, v in PANOS.items()}, "outside": {"az": 85, "elMin": -45, "elMax": 55}}
    for k in "AB":
        a = np.load(OUT / f"lm{k}_raw.npy")
        hole = a.sum(2) == 0
        a = np.maximum(denoise(a, True), 0) * math.pi  # irradiance, the unit of three.js lightMaps
        top = float(np.quantile(a.max(2)[~hole], 0.985))
        a[hole] = np.median(a[~hole], axis=0)
        meta["lightmap" + k] = top
        webp(srgb(np.clip(a / top, 0, 1)), WEB / f"light_{k.lower()}.webp", 90)
    for k in PANOS:
        webp(logcode(denoise(np.load(OUT / f"pano_{k}.npy"))), WEB / f"reflect_{k}.webp", 88)
    webp(logcode(outside()), WEB / "outside.webp", 82)
    # light per vertex, averaged over the corners that share a position and a normal
    o = bpy.data.objects["roomV"]
    me = o.data
    L = np.load(OUT / "lv_raw.npy") * math.pi
    vi = np.empty(len(me.loops), np.int64)
    me.loops.foreach_get("vertex_index", vi)
    nr = np.array([c.vector for c in me.corner_normals])
    key = np.column_stack([vi, np.round(nr * 50).astype(np.int64)])
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    cnt = np.bincount(inv)
    mean = np.column_stack([np.bincount(inv, L[:, c]) / cnt for c in range(3)])
    top = float(np.quantile(mean.max(1), 0.998))
    meta["vertexLight"] = top
    col = np.ones((len(vi), 4), np.float32)
    col[:, :3] = np.clip(mean / top, 0, 1)[inv]
    while me.color_attributes:
        me.color_attributes.remove(me.color_attributes[0])
    at = me.color_attributes.new("light", "FLOAT_COLOR", "CORNER")
    at.data.foreach_set("color", col.ravel())
    me.color_attributes.active_color = at
    for m in bpy.data.materials:
        m.use_backface_culling = True
    for n in ("roomV", "roomN"):
        uv = bpy.data.objects[n].data.uv_layers
        for l in [l for l in uv if l.name != "UVMap"]:
            uv.remove(l)
    bpy.ops.object.select_all(action="DESELECT")
    for n in ("roomA", "roomB", "roomV", "roomN"):
        bpy.data.objects[n].select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(OUT / "room.glb"), use_selection=True, export_format="GLB", export_yup=True, export_tangents=False, export_animations=False,
                              export_vertex_color="ACTIVE", export_all_vertex_colors=True, export_extras=False, export_image_format="AUTO")
    (WEB / "meta.json").write_text(json.dumps(meta))
    print("room.glb", (OUT / "room.glb").stat().st_size // 1024, "kB")


if __name__ == "__main__":
    step, q = sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 1.0
    t = time.time()
    if step == "scene":
        scene()
    else:
        bpy.ops.wm.open_mainfile(filepath=str(OUT / "scene.blend"))
        {"lightA": lambda: light_atlas("A", int(160 * q)), "lightB": lambda: light_atlas("B", int(160 * q)), "vertex": lambda: light_vertex(int(320 * q)),
         "panowet": lambda: pano("wet", int(160 * q)), "panoisle": lambda: pano("isle", int(160 * q)), "export": export}[step]()
    print(step, f"{time.time() - t:.0f} s")
