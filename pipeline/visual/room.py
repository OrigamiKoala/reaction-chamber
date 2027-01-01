#!/usr/bin/env python3
"""The laboratory as geometry: builds the room in Blender (module `bpy`) from the app's own layout constants.

bake.py runs this, bakes the light and writes web/public/lab/. Everything is written in the app's frame (three.js: x right,
y up, z toward the viewer, cm, bench top y = 0); `P` converts to Blender's z-up frame.
"""
import json
import math
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector


def P(x, y, z):
    return Vector((x, -z, y))


class Room:
    def __init__(self, work: Path):
        self.work = work
        data = json.loads((work / "instruments.json").read_text())
        self.L = data["layout"]
        self.instruments = data["meshes"]
        self.mats = {}
        self.parts = []  # (object, atlas, texels per cm)
        self.density = 2.0
        self.atlas = "A"
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.materials()

    # ------------------------------------------------------------------------------------------------ materials
    def img(self, path, colour=True):
        im = bpy.data.images.load(str(path), check_existing=True)
        if not colour:
            im.colorspace_settings.name = "Non-Color"
        return im

    def mat(self, name, color=(0.5, 0.5, 0.5), rough=0.5, metal=0.0, cmap=None, rmap=None, nmap=None, nstr=1.0, cm=100.0, emit=None, tint=None):
        """`cm` = size of one texture repeat; `emit` = emitted radiance (linear rgb); `tint` multiplies the colour map."""
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*color, 1)
        b.inputs["Roughness"].default_value = rough
        b.inputs["Metallic"].default_value = metal
        uv = nt.nodes.new("ShaderNodeUVMap")
        uv.uv_map = "UVMap"

        def tex(path, colour):
            t = nt.nodes.new("ShaderNodeTexImage")
            t.image = self.img(path, colour)
            nt.links.new(uv.outputs[0], t.inputs[0])
            return t

        if cmap:
            nt.links.new(tex(cmap, True).outputs[0], b.inputs["Base Color"])
        if rmap:
            nt.links.new(tex(rmap, False).outputs[0], b.inputs["Roughness"])
        if nmap:
            n = nt.nodes.new("ShaderNodeNormalMap")
            n.uv_map = "UVMap"
            n.inputs["Strength"].default_value = nstr
            nt.links.new(tex(nmap, False).outputs[0], n.inputs["Color"])
            nt.links.new(n.outputs[0], b.inputs["Normal"])
        if emit:
            k = max(emit)
            b.inputs["Emission Color"].default_value = (*[e / k for e in emit], 1)
            b.inputs["Emission Strength"].default_value = k
        m["cm"] = cm
        self.mats[name] = m
        return m

    def materials(self):
        w = self.work
        g = w / "gen"
        one = lambda d, pat: next((w / d).glob(pat))
        self.mat("worktop", cmap=g / "top_c.png", rmap=g / "top_r.png", nmap=g / "top_n.png", cm=90)
        self.mat("tiles", cmap=g / "tile_c.png", rmap=g / "tile_r.png", nmap=g / "tile_n.png", cm=60)
        self.mat("paint", (0.80, 0.795, 0.765), 0.82, nmap=g / "paint_n.png", nstr=0.5, cm=40)
        self.mat("oak", cmap=g / "oak_c.png", rmap=w / "oak_veneer_02/Rough.jpg", nmap=w / "oak_veneer_02/nor_gl.jpg", nstr=0.5, cm=120)
        self.mat("floor", cmap=w / "gen/floor_c.png", rmap=w / "gen/floor_r.png", cm=70)
        self.mat("ceiling", cmap=one("OfficeCeiling001", "*_Color.jpg"), nmap=one("OfficeCeiling001", "*_NormalGL.jpg"), rough=0.95, cm=360)
        self.mat("white", (0.78, 0.78, 0.76), 0.42)  # powder coat, trunking, radiators
        self.mat("frame", (0.62, 0.63, 0.63), 0.38, 0.25)  # window and door frames
        self.mat("steel", (0.63, 0.635, 0.63), 0.27, 1.0)
        self.mat("chrome", (0.75, 0.75, 0.75), 0.09, 1.0)
        self.mat("alu", (0.72, 0.73, 0.74), 0.4, 1.0)
        self.mat("brass", (0.71, 0.49, 0.20), 0.3, 1.0)
        self.mat("copper", (0.80, 0.42, 0.28), 0.3, 1.0)
        self.mat("dark", (0.022, 0.023, 0.025), 0.62)
        self.mat("gap", (0.03, 0.022, 0.015), 0.9)
        self.mat("rubber", (0.03, 0.031, 0.033), 0.8)
        self.mat("seat", (0.035, 0.037, 0.04), 0.5)
        self.mat("yellow", (0.72, 0.46, 0.01), 0.42)
        self.mat("red", (0.52, 0.02, 0.014), 0.25)
        self.mat("blue", (0.02, 0.10, 0.36), 0.4)
        self.mat("cyl_he", (0.16, 0.055, 0.02), 0.35)
        self.mat("cyl_n2", (0.02, 0.021, 0.023), 0.35)
        self.mat("fabric", (0.60, 0.60, 0.57), 0.9)
        self.mat("hoodwhite", (0.74, 0.755, 0.76), 0.35)
        self.mat("socketdark", (0.01, 0.01, 0.01), 0.7)
        self.mat("ldpe", (0.80, 0.81, 0.80), 0.38)
        self.mat("washcap", (0.03, 0.16, 0.48), 0.4)
        self.mat("dial", (0.85, 0.85, 0.82), 0.5)
        self.mat("glass", (0.9, 0.95, 0.93), 0.03)  # not baked and no occluder; the app gives it its own material
        self.mat("led", (0.8, 0.8, 0.8), 0.6, emit=(9.6, 9.4, 8.8))
        self.mat("strip", (0.8, 0.8, 0.8), 0.6, emit=(9.0, 9.4, 9.6))
        for s in ("poster", "sign_magnet", "sign_nmr", "sign_exit", "sign_rules"):
            self.mat(s, cmap=g / f"{s}_c.png", rough=0.35, cm=0)
        self.mats["sign_exit"]["glow"] = 1

    # ------------------------------------------------------------------------------------------------ primitives
    def emit(self, bm, mat, fit=None, grain="h", origin=(0, 0), flat=False):
        """Turns a bmesh (Blender frame) into a part with world-scaled box-projected texture coordinates."""
        m = self.mats[mat]
        cm = m["cm"]
        lay = bm.loops.layers.uv.new("UVMap")
        for f in bm.faces:
            f.smooth = True
            n = f.normal
            ax = max(range(3), key=lambda i: abs(n[i]))
            for lp in f.loops:
                x, y, z = lp.vert.co.x, lp.vert.co.z, -lp.vert.co.y
                if fit:  # picture: stretched over the given rectangle
                    (a0, a1), (b0, b1), horiz = fit
                    a = (x if horiz == "x" else z)
                    lp[lay].uv = ((a - a0) / (a1 - a0), (y - b0) / (b1 - b0))
                    continue
                u, v = ((x, -z) if ax == 2 else (z, y) if ax == 0 else (x, y))
                if grain == "v":
                    u, v = v, u
                lp[lay].uv = ((u - origin[0]) / cm, (v - origin[1]) / cm)
        for e in bm.edges:
            e.smooth = len(e.link_faces) == 2 and e.calc_face_angle(0) < math.radians(38)
        me = bpy.data.meshes.new(mat)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(m)
        ob = bpy.data.objects.new(mat, me)
        bpy.context.scene.collection.objects.link(ob)
        kind = "none" if mat in ("glass", "led", "strip") else self.atlas if flat else "V"
        self.parts.append((ob, kind, self.density))
        return ob

    def box(self, x0, x1, y0, y1, z0, z1, mat, bevel=0.15, skip="", grain="h", seg=2, fit=None, origin=(0, 0), rot=None):
        """Axis-aligned box. `skip`: faces never seen, letters of l r d u b f (-x +x -y +y -z +z). rot = (angle about y, pivot)."""
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        c = P((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
        for v in bm.verts:
            v.co = Vector((v.co.x * (x1 - x0), v.co.y * (z1 - z0), v.co.z * (y1 - y0))) + c
        dirs = {"l": (-1, 0, 0), "r": (1, 0, 0), "d": (0, 0, -1), "u": (0, 0, 1), "b": (0, 1, 0), "f": (0, -1, 0)}
        if skip:
            bm.normal_update()
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if any(f.normal.dot(Vector(dirs[s])) > 0.9 for s in skip)], context="FACES")
        if bevel > 0:
            es = [e for e in bm.edges if len(e.link_faces) == 2]
            bmesh.ops.bevel(bm, geom=es, offset=min(bevel, 0.45 * min(x1 - x0, y1 - y0, z1 - z0)), segments=seg, profile=0.5, affect="EDGES")
        if rot:
            bmesh.ops.rotate(bm, verts=bm.verts, cent=P(*rot[1]), matrix=Matrix.Rotation(rot[0], 3, "Z"))
        bm.normal_update()
        size = sorted((x1 - x0, y1 - y0, z1 - z0))  # slats, bars and small things take their light per vertex, the rest from an atlas
        return self.emit(bm, mat, fit, grain, origin, flat=not (size[1] < 4 or size[2] < 14))

    def picture(self, x0, x1, y0, y1, z, mat, face=1, thick=0.3):
        """A flat print on a wall at z looking along +z (face = 1) or -z."""
        fit = ((x0, x1) if face > 0 else (x1, x0), (y0, y1), "x")
        return self.box(x0, x1, y0, y1, z if face > 0 else z - thick, z + thick if face > 0 else z, mat, 0, "b" if face > 0 else "f", fit=fit)

    def sweep(self, pts, r, mat, n=12, smooth=True, caps=True):
        """Tube of radius r (number or one per point) along a path in the app's frame."""
        V = [P(*p) for p in pts]
        if smooth and len(V) > 2:
            out = []
            for i in range(len(V) - 1):
                p0, p1, p2, p3 = V[max(i - 1, 0)], V[i], V[i + 1], V[min(i + 2, len(V) - 1)]
                for k in range(8):
                    t = k / 8
                    out.append(0.5 * ((2 * p1) + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3))
            V = out + [V[-1]]
        bm = bmesh.new()
        t0 = (V[1] - V[0]).normalized()
        nrm = t0.orthogonal().normalized()
        rings = []
        for i, v in enumerate(V):
            t = (V[min(i + 1, len(V) - 1)] - V[max(i - 1, 0)]).normalized()
            nrm = (nrm - t * nrm.dot(t)).normalized()
            bi = t.cross(nrm)
            rr = r[min(i, len(r) - 1)] if isinstance(r, (list, tuple)) else r
            rings.append([bm.verts.new(v + (nrm * math.cos(a) + bi * math.sin(a)) * rr) for a in (2 * math.pi * k / n for k in range(n))])
        for a, b in zip(rings, rings[1:]):
            for k in range(n):
                bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]))
        if caps:
            bm.faces.new(list(reversed(rings[0])))
            bm.faces.new(rings[-1])
        bm.normal_update()
        return self.emit(bm, mat)

    def rod(self, a, b, r, mat, n=16):
        return self.sweep([a, b], r, mat, n, smooth=False)

    def lathe(self, prof, at, mat, n=40, axis="y"):
        """Solid of revolution, profile [(radius, height)] bottom to top, about a vertical (or z / x) axis through `at`."""
        bm = bmesh.new()
        rings = []
        for r, h in prof:
            ring = []
            for k in range(n if r > 1e-6 else 1):
                a = 2 * math.pi * k / n
                c, s = r * math.cos(a), r * math.sin(a)
                q = {"y": (at[0] + c, at[1] + h, at[2] - s), "z": (at[0] + c, at[1] + s, at[2] + h), "x": (at[0] + h, at[1] + c, at[2] + s)}[axis]
                ring.append(bm.verts.new(P(*q)))
            rings.append(ring)
        for a, b in zip(rings, rings[1:]):
            for k in range(n):
                q = [a[k % len(a)], a[(k + 1) % len(a)], b[(k + 1) % len(b)], b[k % len(b)]]
                q = list(dict.fromkeys(q))
                if len(q) > 2:
                    bm.faces.new(q)
        bm.normal_update()
        return self.emit(bm, mat)

    def torus(self, at, R, r, mat, n=40, m=10, axis="y", stretch=1.0):
        pts = []
        for k in range(n + 1):
            a = 2 * math.pi * k / n
            c, s = R * math.cos(a), R * math.sin(a) * stretch
            pts.append({"y": (at[0] + c, at[1], at[2] + s), "z": (at[0] + c, at[1] + s, at[2]), "x": (at[0], at[1] + s, at[2] + c)}[axis])
        return self.sweep(pts, r, mat, m, smooth=False, caps=False)

    # ------------------------------------------------------------------------------------------------ casework
    def handle(self, x, y, z, face, vertical=False, length=15.0):
        o = 3.0 * face
        h = length / 2
        if vertical:
            self.sweep([(x, y - h, z), (x, y - h, z + o * 0.85), (x, y - h + 0.6, z + o), (x, y + h - 0.6, z + o), (x, y + h, z + o * 0.85), (x, y + h, z)], 0.5, "steel", 10, smooth=False)
        else:
            self.sweep([(x - h, y, z), (x - h, y, z + o * 0.85), (x - h + 0.6, y, z + o), (x + h - 0.6, y, z + o), (x + h, y, z + o * 0.85), (x + h, y, z)], 0.5, "steel", 10, smooth=False)

    def casework(self, x0, x1, zf, face, kinds, floor, top=-4.0):
        """A run of oak fronts at z = zf looking along `face`, one module per letter: d = drawer over two doors, w = drawers."""
        n = len(kinds)
        W = (x1 - x0) / n
        t = 1.9 * face
        kick = floor + 10
        za, zb = sorted((zf, zf - t))
        skip = "b" if face > 0 else "f"
        g = 0.18
        # dark carcass seen through the gaps, and the recessed plinth
        self.box(x0 + 1.9, x1 - 1.9, kick + 0.5, top + 0.6, *sorted((zf - t, zf - t - 0.6 * face)), "gap", 0, skip)
        self.box(x0 + 2, x1 - 2, floor, kick + 0.3, *sorted((zf - 7 * face, zf - 9 * face)), "dark", 0, skip)
        for i, kind in enumerate(kinds):
            a, b = x0 + i * W + g, x0 + (i + 1) * W - g
            H = top - kick
            off = (37.0 * i, 11.0 * i)
            if kind == "w":
                hs = [0.2, 0.26, 0.27, 0.27]
                y = top
                for j, f in enumerate(hs):
                    y1, y = y, y - H * f
                    self.box(a, b, y + g, y1 - g, za, zb, "oak", 0.12, skip, origin=(off[0], off[1] + 23 * j))
                    self.handle((a + b) / 2, y1 - min(6.5, H * f / 2), zf, face)
            else:
                yd = top - H * 0.2
                self.box(a, b, yd + g, top - g, za, zb, "oak", 0.12, skip, origin=off)
                self.handle((a + b) / 2, (yd + top) / 2, zf, face)
                m = (a + b) / 2
                for s, (p, q) in enumerate(((a, m - g), (m + g, b))):
                    self.box(p, q, kick + g, yd - g, za, zb, "oak", 0.12, skip, grain="v", origin=(off[1] + 31 * s, off[0]))
                    self.handle(m + (-4.5 if s == 0 else 4.5), yd - 13, zf, face, vertical=True)

    def sockets(self, x, y, z, face=1):
        """A duplex outlet plate."""
        s = "b" if face > 0 else "f"
        zz = lambda a, b: sorted((z + a * face, z + b * face))
        self.box(x - 5.6, x + 5.6, y - 3.5, y + 3.5, *zz(0, 0.7), "white", 0.3, s)
        for dx in (-2.5, 2.5):
            self.box(x + dx - 1.9, x + dx + 1.9, y - 2.1, y + 2.1, *zz(0.6, 0.95), "white", 0.25, s)
            for px, py, w, h in ((-0.7, 0.45, 0.22, 0.9), (0.7, 0.45, 0.22, 0.75), (0, -0.95, 0.5, 0.5)):
                self.box(x + dx + px - w / 2, x + dx + px + w / 2, y + py - h / 2, y + py + h / 2, *zz(0.9, 0.97), "socketdark", 0, s)

    def door(self, x, z, face, sign=True):
        """A 92 x 204 cm oak door with steel frame, vision panel, lever and closer on a wall at z."""
        fy = self.floor
        s = "b" if face > 0 else "f"
        zz = lambda a, b: sorted((z + a * face, z + b * face))
        for a, b, y0, y1 in ((-52, -46.3, fy, fy + 204.5), (46.3, 52, fy, fy + 204.5), (-52, 52, fy + 204.5, fy + 210)):
            self.box(x + a, x + b, y0, y1, *zz(0, 5), "frame", 0.3, s)
        # leaf around the vision panel
        for a, b, y0, y1 in ((-46, 8, 0.6, 204), (30, 46, 0.6, 204), (8, 30, 0.6, 96), (8, 30, 176, 204)):
            self.box(x + a, x + b, fy + y0, fy + y1, *zz(0, 3.4), "oak", 0, s, grain="v")
        self.box(x + 8, x + 30, fy + 96, fy + 176, *zz(0.4, 1.2), "gap", 0, s)
        self.box(x + 9, x + 29, fy + 97, fy + 175, *zz(2.0, 2.4), "glass", 0, s)
        for a, b, y0, y1 in ((8, 9.6, 96, 176), (28.4, 30, 96, 176), (8, 30, 96, 97.6), (8, 30, 174.4, 176)):
            self.box(x + a, x + b, fy + y0, fy + y1, *zz(0.5, 4.1), "frame", 0.15, s)
        self.box(x - 46, x + 46, fy + 1, fy + 24, *zz(3.4, 3.6), "steel", 0, s)  # kick plate
        lx = x - 39
        self.lathe([(0, 0), (2.6, 0), (2.6, 0.7), (0, 0.9)], (lx, fy + 103, z + 3.4 * face) if face > 0 else (lx, fy + 103, z - 4.3), "steel", 24, "z")
        self.sweep([(lx, fy + 103, z + 3.6 * face), (lx, fy + 103, z + 7.5 * face), (lx + 1.5, fy + 103, z + 8.4 * face), (lx + 12, fy + 103, z + 8.4 * face)], 0.95, "steel", 14, smooth=False)
        self.box(x - 34, x - 8, fy + 190, fy + 197, *zz(3.4, 8), "frame", 0.5, s)

    def hood(self, x0, x1, zb, face):
        """A walk-up fume hood, 85 cm deep, its back on the wall at z = zb."""
        fy = self.floor
        D = 82
        z = lambda a: zb + a * face
        bx = lambda a, b, y0, y1, d0, d1, m, bev=0.4, skip="", **k: self.box(a, b, y0, y1, *sorted((z(d0), z(d1))), m, bev, skip, **k)
        front, back = ("f", "b") if face > 0 else ("b", "f")
        bx(x0, x1, fy + 10, -7, 0, D - 6, "hoodwhite", 0.5, back + "d")
        bx(x0 + 3, x1 - 3, fy, fy + 10.3, 0, D - 12, "dark", 0, back + "d")
        n = 3
        w = (x1 - x0 - 2) / n
        for i in range(n):
            a = x0 + 1 + i * w
            bx(a + 0.3, a + w - 0.3, fy + 12, -9, D - 6, D - 4.2, "hoodwhite", 0.3, back)
            self.handle(a + w - 5 if i % 2 == 0 else a + 5, -24, z(D - 4.2), face, True)
        bx(x0 - 1, x1 + 1, -7, -3, 0, D, "worktop", 0.5, back)
        # side walls, back baffle with slots, top box
        for a, b in ((x0, x0 + 11), (x1 - 11, x1)):
            bx(a, b, -3, 118, 0, D - 2, "hoodwhite", 0.5, back + "d")
        bx(x0 + 11, x1 - 11, 0, 62, 12, 13, "hoodwhite", 0, back)
        bx(x0 + 11, x1 - 11, 64.5, 112, 12, 13, "hoodwhite", 0, back)
        bx(x0 + 11, x1 - 11, -3, 118, 1, 2, "gap", 0, back)
        # (a little proud of the side walls: coplanar faces would speckle in the light bake)
        bx(x0 - 0.3, x1 + 0.3, 92, 126, D - 8, D - 1.5, "hoodwhite", 0.5, "")
        bx(x0 - 0.3, x1 + 0.3, 116, 126, 0, D - 7, "hoodwhite", 0.4, back)
        bx(x0 + 25, x1 - 25, 110.5, 111.2, 40, 52, "strip", 0)
        # sash: raised half way, glass is added by the app
        for y0, y1 in ((36, 39.5), (88, 91)):
            bx(x0 + 11, x1 - 11, y0, y1, D - 7, D - 4, "alu", 0.3)
        mid = (x0 + x1) / 2
        bx(mid - 1, mid + 1, 39, 89, D - 6.6, D - 4.4, "alu", 0.2)
        for a, b in ((x0 + 11, mid - 1), (mid + 1, x1 - 11)):
            bx(a, b, 39.5, 88, D - 5.7, D - 5.2, "glass", 0)
        bx(x1 - 9, x1 - 2, 30, 46, D - 2, D - 1, "dark", 0.3, back)
        for k in range(4):
            self.lathe([(0, 0), (1.5, 0), (1.3, 1.6), (0, 1.8)] if face > 0 else [(0, -1.8), (1.3, -1.6), (1.5, 0), (0, 0)], (x0 + 5.5, 8 + k * 8, z(D - 2)), ["blue", "red", "yellow", "white"][k], 20, "z")
        self.lathe([(13, 126), (13, self.ceil)], (mid, 0, z(38)), "alu", 36)
        for y in (150, 185):
            self.torus((mid, y, z(38)), 13, 0.6, "alu", 36, 8)

    def stool(self, x, z, turn=0.0):
        fy = self.floor
        self.lathe([(0, 0), (16.5, 0), (18, 1.2), (18.2, 3.6), (17, 5.2), (13, 5.9), (0, 5.4)], (x, fy + 58, z), "seat", 44)
        self.lathe([(4.5, 0), (4.5, 2), (2.3, 3), (2.3, 30)], (x, fy + 28, z), "chrome", 24)
        self.lathe([(3.1, 0), (3.1, 22)], (x, fy + 8, z), "dark", 24)
        self.torus((x, fy + 30, z), 17, 0.9, "chrome", 44, 10)
        for k in range(5):
            a = turn + k * 2 * math.pi / 5
            c, s = math.cos(a), math.sin(a)
            self.sweep([(x + 2 * c, fy + 10.5, z + 2 * s), (x + 12 * c, fy + 8.5, z + 12 * s), (x + 27 * c, fy + 4.5, z + 27 * s)], [1.9] * 9 + [1.5] * 9, "chrome", 12)
            self.lathe([(0, 0), (2.2, 0), (2.4, 0.8), (1.6, 3.6), (0, 3.8)], (x + 27 * c, fy, z + 27 * s), "rubber", 18)
            self.rod((x + 2.2 * c, fy + 30, z + 2.2 * s), (x + 17 * c, fy + 30, z + 17 * s), 0.6, "chrome", 10)

    # ------------------------------------------------------------------------------------------------ the room
    def build(self):
        L = self.L
        R = L["ROOM"]
        self.floor, self.ceil = R["floorY"], R["ceilingY"]
        self.shell(R)
        self.windows(R)
        self.wet_bench(L["BENCH"], L["SHELF"])
        self.island(L["ANALYTICAL_BENCH"])
        self.bay(L, R)
        self.gas(L)
        self.props(L)
        return self

    def shell(self, R):
        x0, x1, zb, zf, fy, cy = R["xMin"], R["xMax"], R["zBack"], R["zFront"], self.floor, self.ceil
        bay, bx = R["zBay"], R["bayXMin"]
        self.density = 1.6
        self.box(x0, x1, fy - 2, fy, zb, zf, "floor", 0, "lrdbf")
        self.density = 0.8
        # the ceiling grid of the scan is 6 x 6 tiles; its lines run through x = 0 and z = 15
        self.box(x0, x1, cy, cy + 2, zb, zf, "ceiling", 0, "lrubf", origin=(0, -15))
        self.density = 1.2
        W = lambda a, b, y0, y1, z0, z1, skip: self.box(a, b, y0, y1, z0, z1, "paint", 0, skip)
        W(x0, x1, fy, 0, zb - 2, zb, "lrdub")
        W(160, x1, 0, 75, zb - 2, zb, "lrdub")
        W(x0, x1, 75, cy, zb - 2, zb, "lrdub")
        W(x1, x1 + 2, fy, cy, zb, zf, "rdubf")
        W(x0, x1, fy, cy, zf, zf + 2, "lrduf")
        W(bx, x1, fy, cy, bay - 12, bay, "rdu")
        self.density = 3.0
        self.box(x0, 160, 0, 75, zb - 2, zb, "tiles", 0, "lrdub")
        self.box(x0, 160, 75, 75.9, zb - 0.1, zb + 0.9, "alu", 0.2, "b")  # edge trim of the tiled splash
        self.density = 1.5
        for a, b, c, d in ((x0, x1, zb, zb + 1.2), (bx, x1, bay, bay + 1.2), (bx, x1, bay - 13.2, bay - 12), (x0, x1, zf - 1.2, zf)):
            self.box(a, b, fy, fy + 9, c, d, "rubber", 0.3, "d")
        for a, b in ((x0, x0 + 1.2), (x1 - 1.2, x1)):
            self.box(a, b, fy, fy + 9, zb, zf, "rubber", 0.3, "d")
        self.box(bx - 1.2, bx, fy, fy + 9, bay - 12, bay, "rubber", 0.3, "d")
        # recessed LED panels (60 x 120) on the ceiling grid
        self.panels = [(x, z) for z in (45, 165, 285, 405) for x in (-60, 120, 300)]
        for x, z in self.panels:
            self.box(x - 58.6, x + 58.6, cy - 0.5, cy, z - 28.6, z + 28.6, "led", 0, "u")
            for a, b, c, d in ((-60, 60, -30, -28.4), (-60, 60, 28.4, 30), (-60, -58.4, -30, 30), (58.4, 60, -30, 30)):
                self.box(x + a, x + b, cy - 0.9, cy, z + c, z + d, "white", 0.1, "u")
        # air diffusers, smoke detectors, sprinklers
        for x, z in ((-30, 105), (150, 225), (-30, 345), (270, 105)):
            for k in range(4):
                h = 28 - k * 6.5
                for a, b, c, d in ((-h, h, -h, -h + 4.5), (-h, h, h - 4.5, h), (-h, -h + 4.5, -h, h), (h - 4.5, h, -h, h)):
                    self.box(x + a, x + b, cy - 1.4 + 0.25 * k, cy - 1.0 + 0.25 * k, z + c, z + d, "white", 0.05, "u")
            self.box(x - 27, x + 27, cy - 0.3, cy, z - 27, z + 27, "dark", 0, "u")
        for x, z in ((30, 105), (-90, 225), (210, 345)):
            self.lathe([(0, -4.6), (3.6, -4.4), (5.0, -2.8), (5.4, 0)], (x, cy, z), "white", 28)
        for x, z in ((90, 105), (-90, 345), (210, 225)):
            self.lathe([(0, -3.6), (1.7, -3.6), (1.7, -3.2), (0.5, -3.0), (0.5, -0.5), (2.8, -0.4), (2.8, 0)], (x, cy, z), "chrome", 20)

    def windows(self, R):
        x = R["xMin"]
        zb, zf, fy, cy = R["zBack"], R["zFront"], self.floor, self.ceil
        bays = [(-20, 110), (150, 280), (320, 450)]
        self.bays = bays
        y0, y1, t = 5, 176, 24
        self.density = 1.3
        P_ = lambda a, b, c, d: self.box(x - t, x, a, b, c, d, "paint", 0, "ldubf")
        P_(fy, y0, zb, zf)
        P_(y1, cy, zb, zf)
        edges = [zb] + [e for b in bays for e in b] + [zf]
        for a, b in zip(edges[::2], edges[1::2]):
            P_(y0, y1, a, b)
        for a, b in bays:
            # reveals, sill board, frame with transom and mullion, roller blind, radiator
            self.box(x - t, x, y1, y1 + 1, a, b, "paint", 0, "lrubf")
            self.box(x - t, x, y0, y1, a - 1, a, "paint", 0, "lrdub")
            self.box(x - t, x, y0, y1, b, b + 1, "paint", 0, "lrduf")
            self.density = 2.5
            self.box(x - t, x + 3.5, y0 - 2.5, y0, a - 2, b + 2, "white", 0.5, "l")
            m = (a + b) / 2
            fx0, fx1 = x - t, x - t + 7
            for c, d, e, f in ((y0, y0 + 6, a, b), (y1 - 6, y1, a, b), (y0 + 6, y1 - 6, a, a + 6), (y0 + 6, y1 - 6, b - 6, b), (y0 + 6, y1 - 6, m - 4, m + 4)):
                self.box(fx0, fx1, c, d, e, f, "frame", 0.5, "l")
            for e, f in ((a + 6, m - 4), (m + 4, b - 6)):
                self.box(fx0 + 0.4, fx1 - 0.6, 128, 135, e, f, "frame", 0.5, "l")
                self.box(fx0 + 2.4, fx0 + 3, y0 + 6.5, 128, e + 0.5, f - 0.5, "glass", 0, "udfb")
                self.box(fx0 + 2.4, fx0 + 3, 135, y1 - 6, e, f, "glass", 0, "udfb")
                for c, d, g, h in ((y0 + 6, y0 + 7.5, e, f), (126.5, 128, e, f), (y0 + 7.5, 126.5, e, e + 1.5), (y0 + 7.5, 126.5, f - 1.5, f)):
                    self.box(fx0 + 1, fx1 - 2.5, c, d, g, h, "rubber", 0.2, "l")
            self.rod((fx1 + 2.5, 66, m + 1.5), (fx1 + 2.5, 54, m + 1.5), 0.9, "steel", 12)
            self.rod((fx1 - 0.5, 66, m + 1.5), (fx1 + 2.7, 66, m + 1.5), 0.8, "steel", 12)
            self.box(x - 10, x - 1, y1 - 9, y1, a + 0.5, b - 0.5, "white", 0.8, "u")
            self.box(x - 6, x - 5.7, y1 - 34, y1 - 8, a + 2, b - 2, "fabric", 0, "u")
            self.box(x - 6.6, x - 5.1, y1 - 35.5, y1 - 33.8, a + 2, b - 2, "alu", 0.4)
            ra, rb = a + 12, b - 12
            self.box(x + 3, x + 9, fy + 16, fy + 72, ra, rb, "white", 0.8, "l")
            k = ra + 3
            while k < rb - 3:
                self.box(x + 8.8, x + 9.7, fy + 20, fy + 68, k, k + 2.6, "white", 0.4, "l")
                k += 5
            for c in (ra + 6, rb - 6):
                self.rod((x + 6, fy, c), (x + 6, fy + 17, c), 1.0, "white", 12)
            self.lathe([(0, 0), (2.2, 0), (2.4, 1), (2.4, 5.5), (2, 6.4), (0, 6.6)], (x + 6, fy + 64, rb + 1.4), "white", 24, "z")
            self.density = 1.3

    def wet_bench(self, B, S):
        x0, x1, z0, z1, t = B["xMin"], B["xMax"], B["zMin"], B["zMax"], B["thickness"]
        self.atlas = "B"
        self.density = 5.0
        self.box(x0, x1, -t, 0, z0, z1, "worktop", 0.35, "b", seg=3)
        self.density = 3.0
        self.box(x0, x1, -0.2, 9.5, z0, z0 + 1.9, "worktop", 0.3, "bd", seg=3)
        self.density = 2.2
        self.casework(x0 + 1.5, x1 - 1.5, z1 - 2.5, 1, "dwdw", self.floor)
        for a, b in ((x0 + 1.5, x0 + 3.4), (x1 - 3.4, x1 - 1.5)):
            self.box(a, b, self.floor, -t, z0, z1 - 4.5, "oak", 0.12, "bd", grain="v")
        # reagent shelf
        self.density = 4.0
        w = S["slots"] * S["spacing"] + 4
        d = 13
        a, b, z = S["xCenter"] - w / 2, S["xCenter"] + w / 2, S["z"]
        for i, y in enumerate(S["tiers"]):
            self.box(a, b, y - 1.8 if i else 0.0, y, z - d / 2, z + d / 2, "oak", 0.12, "", origin=(17 * i, 29 * i))
            self.rod((a + 0.4, y + 3.0, z + d / 2 - 0.4), (b - 0.4, y + 3.0, z + d / 2 - 0.4), 0.32, "steel", 14)
            for e in (a + 0.4, b - 0.4):
                self.sweep([(e, y, z + d / 2 - 0.4), (e, y + 3.0, z + d / 2 - 0.4)], 0.3, "steel", 12, smooth=False)
        top = S["tiers"][-1] + 24
        for ux in (a + 0.9, b - 0.9):
            for uz in (z - d / 2 + 0.9, z + d / 2 - 0.9):
                self.rod((ux, 0, uz), (ux, top, uz), 0.75, "steel", 20)
                self.lathe([(0, 0), (1.7, 0), (1.7, 0.35), (0.9, 0.7), (0, 0.7)], (ux, S["tiers"][0], uz), "steel", 20)
                self.lathe([(0.75, 0), (0.95, 0.1), (0.95, 0.5), (0, 0.8)], (ux, top, uz), "dark", 20)
            self.rod((ux, top - 3, z - d / 2 + 0.9), (ux, top - 3, z + d / 2 - 0.9), 0.5, "steel", 12)
        # service trunking on the tiles, left and right of the shelf
        self.density = 3.0
        for a, b in ((x0 + 2, -62), (62, x1 - 2)):
            self.box(a, b, 15, 27, z0, z0 + 4.6, "white", 0.5, "b")
            self.box(a + 0.4, b - 0.4, 16.2, 16.5, z0 + 4.5, z0 + 4.75, "gap", 0, "b")
            self.box(a + 0.4, b - 0.4, 25.5, 25.8, z0 + 4.5, z0 + 4.75, "gap", 0, "b")
            for k in (0.25, 0.75):
                self.sockets(a + (b - a) * k, 21, z0 + 4.6)
        # wash bottle
        wx, wz = -104, -20
        self.lathe([(0, 0), (3.5, 0), (3.9, 0.5), (3.95, 1.4), (3.95, 13.6), (3.7, 15), (2.9, 16.2), (1.6, 17.1), (1.45, 17.6), (1.45, 18.2)], (wx, 0, wz), "ldpe", 44)
        self.lathe([(1.75, 17.5), (1.85, 17.7), (1.85, 19.5), (1.6, 19.9), (0.5, 20.1), (0.5, 21)], (wx, 0, wz), "washcap", 36)
        self.sweep([(wx, 20, wz), (wx, 23.5, wz), (wx + 1.2, 25.2, wz - 0.7), (wx + 4.6, 24.6, wz - 2.6)], [0.3] * 16 + [0.28, 0.25, 0.22, 0.2, 0.17, 0.15, 0.13, 0.11, 0.1], "ldpe", 12)

    def island(self, B):
        x0, x1, z0, z1, t = B["xMin"], B["xMax"], B["zMin"], B["zMax"], B["thickness"]
        self.density = 4.0
        self.box(x0, x1, -t, 0, z0, z1, "worktop", 0.35, "", seg=3)
        self.density = 2.0
        self.casework(x0 + 1.5, x1 - 1.5, z1 - 2.5, 1, "wdwd", self.floor)
        self.casework(x0 + 1.5, x1 - 1.5, z0 + 2.5, -1, "dddd", self.floor)
        for a, b in ((x0 + 1.5, x0 + 3.4), (x1 - 3.4, x1 - 1.5)):
            self.box(a, b, self.floor, -t, z0 + 4.5, z1 - 4.5, "oak", 0.12, "d", grain="v")
        self.density = 2.5
        self.box(x0 + 1, x1 - 1, 0, 6.4, z0 + 0.2, z0 + 3.1, "white", 0.4, "d")
        x = x0 + 14
        while x < x1 - 6:
            self.sockets(x, 3.2, z0 + 3.1)
            x += 48

    def chain(self, a, b, sag):
        a, b = Vector(a), Vector(b)
        n = int((b - a).length * 1.06 / 2.6)
        pt = lambda t: a.lerp(b, t) - Vector((0, 4 * sag * t * (1 - t), 0))
        for i in range(n):
            p, q = pt(i / n), pt((i + 1) / n)
            c = (p + q) / 2
            d = (q - p).normalized()
            side = d.cross(Vector((0, 1, 0))).normalized() if i % 2 else d.cross(d.cross(Vector((0, 1, 0)))).normalized()
            pts = []
            for k in range(11):
                an = 2 * math.pi * k / 10
                pts.append(tuple(c + d * 1.75 * math.cos(an) + side * 0.95 * math.sin(an)))
            self.sweep(pts, 0.3, "yellow", 5, smooth=False, caps=False)

    def bay(self, L, R):
        cx, fy, cz = (L["NMR_CRYO_POS"][k] for k in "xyz")
        rg = L["NMR_FIVE_GAUSS_R"]
        zb = R["zBay"]
        self.atlas = "A"
        self.density = 1.5
        for r0, r1, m, h in ((rg - 1.8, rg, "yellow", 0.06), (rg - 3.1, rg - 2.2, "rubber", 0.06)):
            self.lathe([(r0, 0), (r0, h), (r1, h), (r1, 0)], (cx, fy, cz), m, 96)
        n, a0, span = 7, math.pi + 0.6, 2 * math.pi - 1.2
        posts = [(cx + (rg + 2.5) * math.cos(a0 + i * span / (n - 1)), cz + (rg + 2.5) * math.sin(a0 + i * span / (n - 1))) for i in range(n)]
        for x, z in posts:
            self.lathe([(0, 0), (14, 0), (14.3, 0.6), (14, 1.3), (4, 3.2), (1.6, 3.6), (1.6, 4.2)], (x, fy, z), "rubber", 36)
            self.lathe([(1.6, 3.8), (1.6, 90), (2.2, 90.4), (2.2, 91.6), (1.4, 92.4), (2.3, 94), (2.5, 95.4), (1.9, 97), (0, 97.8)], (x, fy, z), "yellow", 20)
        for (ax, az), (bx, bz) in zip(posts, posts[1:]):
            self.chain((ax, fy + 86, az), (bx, fy + 86, bz), 11)
        # quench pipe
        vx, vz, pb = cx - 22, cz - 26, fy + 168
        self.lathe([(4.2, pb), (4.2, self.ceil)], (vx, 0, vz), "steel", 32)
        for y in (pb + 4, 120, 190):
            self.lathe([(4.2, y - 1.6), (5.1, y - 1.4), (5.1, y + 1.4), (4.2, y + 1.6)], (vx, 0, vz), "steel", 32)
        self.lathe([(4.2, self.ceil - 1.2), (8, self.ceil - 1), (8, self.ceil)], (vx, 0, vz), "steel", 32)
        self.sweep([(cx - 9.5, fy + 160, cz - 8), (cx - 12, fy + 171, cz - 14), (cx - 17, fy + 168, cz - 22), (vx, pb + 0.5, vz)], 1.4, "rubber", 14)
        self.density = 2.5
        self.picture(cx - 66.5, cx - 33.5, 40, 84, zb + 0.05, "sign_magnet")
        dx = R["xMax"] - 54
        self.density = 1.8
        self.door(dx, zb, 1)
        self.density = 2.5
        self.picture(dx - 42, dx - 20, fy + 150, fy + 164, zb + 3.45, "sign_nmr")
        # carbon dioxide extinguisher on its bracket
        ex, ey, ez = 205, fy + 58, zb + 8
        self.lathe([(0, 0), (5.6, 0), (6.0, 0.8), (6.0, 38), (5.4, 42), (3.6, 45), (2.1, 46), (2.1, 48)], (ex, ey, ez), "red", 36)
        self.lathe([(6.05, 20), (6.05, 31)], (ex, ey, ez), "white", 36)
        self.lathe([(6.1, 26.2), (6.1, 29)], (ex, ey, ez), "rubber", 36)
        self.lathe([(0, 47.6), (2.3, 47.6), (2.3, 51.5), (0, 52)], (ex, ey, ez), "brass", 20)
        self.box(ex - 1.2, ex + 10, ey + 52.5, ey + 54, ez - 1.1, ez + 1.1, "dark", 0.4)
        self.box(ex - 1.2, ex + 9, ey + 50, ey + 51.2, ez - 1, ez + 1, "dark", 0.3)
        self.sweep([(ex - 2, ey + 49.5, ez), (ex - 8, ey + 47, ez + 1), (ex - 9.5, ey + 36, ez + 2), (ex - 8.4, ey + 24, ez + 2)], 0.9, "rubber", 12)
        self.lathe([(0, 0), (3.6, 0), (3.4, 1), (1.6, 15), (1.1, 17)], (ex - 8.4, ey + 7, ez + 2), "dark", 24)
        self.box(ex - 2, ex + 2, ey + 4, ey + 44, zb, zb + 2.2, "dark", 0.3, "b")
        # cryogen dewar on a wheeled base
        px, pz = cx + 30, cz - rg - 30
        self.lathe([(0, 0), (20, 0), (21.5, 1.5), (21.8, 6), (21.8, 80), (21, 87), (17, 93), (10, 97), (6.5, 99.5), (6.5, 108)], (px, fy + 14, pz), "steel", 56)
        self.lathe([(6.5, 0), (7.2, 0.3), (7.2, 3.4), (6, 5), (0, 5.4)], (px, fy + 121, pz), "blue", 32)
        for s in (-1, 1):
            self.sweep([(px + s * 13, fy + 107, pz), (px + s * 21, fy + 112, pz), (px + s * 21, fy + 121, pz), (px + s * 14, fy + 122, pz), (px + s * 9, fy + 114, pz)], 0.8, "steel", 12)
        self.lathe([(0, 0), (24, 0), (25, 0.8), (25, 2), (24, 2.6), (0, 2.6)], (px, fy + 10, pz), "dark", 48)
        for i in range(5):
            a = 2 * math.pi * i / 5 + 0.3
            wx, wz = px + 20 * math.cos(a), pz + 20 * math.sin(a)
            self.lathe([(0, -1.3), (3.4, -1.3), (3.9, -0.7), (3.9, 0.7), (3.4, 1.3), (0, 1.3)], (wx, fy + 3.9, wz), "rubber", 24, "x")
            self.box(wx - 2.2, wx - 1.6, fy + 3.4, fy + 10.5, wz - 1.5, wz + 1.5, "steel", 0.1)
            self.box(wx + 1.6, wx + 2.2, fy + 3.4, fy + 10.5, wz - 1.5, wz + 1.5, "steel", 0.1)
        # aluminium step stool at the magnet
        sx, sz = cx - 10, cz + 38
        for h, za, zc in ((25, 2, 24), (50, -21, 3)):
            self.box(sx - 23, sx + 23, fy + h - 1.6, fy + h + 0.6, sz - zc, sz - za, "alu", 0.4)
            for k in range(6):
                zz = sz - zc + 2 + k * (zc - za - 4) / 5
                self.box(sx - 21.5, sx + 21.5, fy + h + 0.5, fy + h + 1.0, zz - 0.8, zz + 0.8, "rubber", 0.15)
        for s in (-21, 21):
            self.sweep([(sx + s, fy, sz - 27), (sx + s, fy + 24, sz - 22)], 1.3, "alu", 14, smooth=False)
            self.sweep([(sx + s, fy, sz + 22), (sx + s, fy + 49, sz + 19)], 1.3, "alu", 14, smooth=False)
            self.sweep([(sx + s, fy, sz - 2), (sx + s, fy + 49, sz - 1)], 1.3, "alu", 14, smooth=False)
            self.rod((sx + s, fy + 12, sz - 24), (sx + s, fy + 12, sz + 21), 0.9, "alu", 10)
            for zz in (-27, 22, -2):
                self.lathe([(0, 0), (1.9, 0), (1.9, 2), (1.4, 3)], (sx + s, fy, sz + zz), "rubber", 16)

    def gauge(self, x, y, z):
        self.lathe([(0, 0), (3.2, 0), (3.4, 0.3), (3.4, 2.2), (3.0, 2.4)], (x, y, z), "chrome", 36, "z")
        self.lathe([(0, 2.15), (3.05, 2.15)], (x, y, z), "dial", 36, "z")
        for k in range(11):
            a = math.radians(225 - 27 * k)
            c, s = math.cos(a), math.sin(a)
            self.sweep([(x + 2.2 * c, y + 2.2 * s, z + 2.18), (x + 2.75 * c, y + 2.75 * s, z + 2.18)], 0.07, "dark", 4, smooth=False)
        self.sweep([(x + 0.5, y - 0.5, z + 2.3), (x - 1.5, y + 1.5, z + 2.3)], 0.09, "red", 5, smooth=False)
        self.lathe([(0, 2.1), (0.35, 2.1), (0.3, 2.45), (0, 2.5)], (x, y, z), "dark", 14, "z")

    def gas(self, L):
        self.density = 2.0
        pos = L["GAS_CYLINDER_POS"]
        IB = L["ANALYTICAL_BENCH"]
        ms = L["MASS_SPEC_POS"]
        prof = [(0, 0.6), (9, 0), (10.6, 0.2), (11.4, 1.5), (11.6, 5), (11.6, 112), (11.3, 119), (10.2, 125.5), (8.2, 130.5), (5.6, 134), (4.0, 135.5), (3.6, 138), (3.6, 141), (0, 141)]
        for p, m in zip(pos, ("cyl_he", "cyl_n2")):
            x, y, z = p["x"], p["y"], p["z"]
            self.lathe(prof, (x, y, z), m, 48)
            self.lathe([(11.66, 92), (11.66, 104)], (x, y, z), "white", 48)
            self.lathe([(0, 140), (1.9, 140), (1.9, 143), (2.6, 143.4), (2.6, 147), (1.7, 147.6), (1.7, 151), (0, 151)], (x, y, z), "brass", 28)
            self.lathe([(0, 151), (3.0, 151), (3.5, 151.6), (3.5, 153.6), (3.0, 154.2), (0, 154.2)], (x, y, z), "dark", 24)
            # regulator: nut, body, bonnet with knob, two gauges
            self.lathe([(0, 1.6), (1.7, 1.6), (1.7, 4.4), (0, 4.4)], (x, y + 145.3, z), "brass", 6, "z")
            self.lathe([(0, 4.2), (3.2, 4.2), (3.5, 4.7), (3.5, 8.3), (3.2, 8.8), (0, 8.8)], (x, y + 145.3, z), "brass", 36, "z")
            self.lathe([(0, 8.6), (2.4, 8.6), (2.4, 11), (2.0, 11.4), (2.0, 14), (1.6, 14.5), (0, 14.5)], (x, y + 145.3, z), "dark", 28, "z")
            for s in (-1, 1):
                self.rod((x + s * 3, y + 147, z + 6), (x + s * 5.4, y + 150.5, z + 6), 0.55, "brass", 12)
                self.gauge(x + s * 6.2, y + 152.6, z + 5.2)
            self.rod((x + 3.3, y + 144, z + 6.5), (x + 6.5, y + 144, z + 6.5), 0.6, "brass", 12)
        a, b = pos
        zc = (a["z"] + b["z"]) / 2
        fy = a["y"]
        # wall-less floor stand: back plate, straps
        self.box(a["x"] + 13.5, a["x"] + 15.5, fy, fy + 112, a["z"] - 14, b["z"] + 14, "white", 0.5, "d")
        self.box(a["x"] - 13, a["x"] + 15, fy, fy + 1.2, a["z"] - 15, b["z"] + 15, "dark", 0.3, "d")
        for p in pos:
            for h in (62, 98):
                x, z = p["x"], p["z"]
                pts = [(x + 14, fy + h, z - 11.9)] + [(x - 11.9 * math.sin(t), fy + h, z - 11.9 * math.cos(t)) for t in np.linspace(0, math.pi, 13)] + [(x + 14, fy + h, z + 11.9)]
                for dy in (-1, 0, 1):
                    self.sweep([(q[0], q[1] + dy, q[2]) for q in pts], 0.55, "blue", 6, smooth=False)
        gx = ms["x"] - 21
        z0 = IB["zMin"]
        x = a["x"]
        self.sweep([(x + 6.5, fy + 144, a["z"] + 6.5), (x + 9, fy + 144, a["z"] + 6), (x + 10.5, fy + 142, a["z"] - 4), (x + 8, fy + 120, a["z"] - 15), (x + 3, 20, z0 - 2.5), (x - 4, 9.5, z0 + 1),
                    (IB["xMax"] - 4, 7.3, z0 + 1.6), (gx + 18, 7.3, z0 + 1.6), (gx + 2, 7.3, z0 + 1.8), (gx, 9, z0 + 3), (gx, 14, ms["z"] - 27.8)], 0.32, "copper", 10)
        # rotary-vane pump on the floor behind the island
        px, pz = ms["x"] + 20, z0 - 14
        self.box(px - 17, px + 15, fy + 3, fy + 25, pz - 10, pz + 10, "blue", 2.2, seg=4)
        self.lathe([(0, -24), (6.6, -24), (7.6, -23), (7.6, -1), (6.6, 0), (0, 0)], (px - 17, fy + 14, pz), "dark", 36, "x")
        for k in range(9):
            self.lathe([(7.6, -22 + k * 2.3), (8.3, -21.8 + k * 2.3), (8.3, -21.0 + k * 2.3), (7.6, -20.8 + k * 2.3)], (px - 17, fy + 14, pz), "dark", 36, "x")
        self.lathe([(0, 0), (2.5, 0), (2.5, 0.8), (1.9, 1.0), (0, 1.0)], (px + 4, fy + 10, pz + 10), "steel", 28, "z")
        self.lathe([(0, 0), (1.8, 0), (1.8, 5), (2.3, 5.2), (2.3, 6.4), (0, 6.6)], (px + 8, fy + 25, pz), "steel", 24)
        for s in (-13, 11):
            for t in (-7, 7):
                self.lathe([(0, 0), (1.8, 0), (1.5, 3.2), (0, 3.2)], (px + s, fy, pz + t), "rubber", 16)

    def gltf(self, name, at, scale=1.0, turn=0.0):
        """Places a downloaded CC0 model (metres) with its base centre at `at`."""
        before = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(self.work / name / f"{name}.gltf"))
        new = [o for o in bpy.data.objects if o not in before]
        M = Matrix.Translation(P(*at)) @ Matrix.Rotation(turn, 4, "Z") @ Matrix.Scale(100 * scale, 4)
        meshes = [o for o in new if o.type == "MESH"]
        mats = {o: o.matrix_world.copy() for o in meshes}
        for o in meshes:
            o.parent = None
            o.matrix_world = Matrix.Identity(4)
            o.data = o.data.copy()
            o.data.transform(M @ mats[o])
            o.data.uv_layers[0].name = "UVMap"
            if o.data.materials:
                o.data.materials[0]["cm"] = 0
            o.name = name
            self.parts.append((o, "V", self.density))
        for o in new:
            if o.type != "MESH":
                bpy.data.objects.remove(o)
        return meshes

    def props(self, L):
        R = L["ROOM"]
        fy = self.floor
        self.atlas = "A"
        self.density = 2.0
        self.hood(172, 352, R["zBack"], 1)
        self.hood(-30, 150, R["zFront"], -1)
        self.density = 1.8
        self.door(-96, R["zFront"], -1)
        self.density = 2.5
        self.picture(-112, -80, fy + 218, fy + 230.5, R["zFront"] - 0.05, "sign_exit", -1, 2)
        # periodic table and rules over the tiled splash
        for a, b, y0, y1, m in ((66, 156, 84, 144, "poster"), (-112, -82, 84, 126, "sign_rules")):
            self.picture(a, b, y0, y1, R["zBack"] + 0.6, m, 1, 0.3)
            for c, d, e, f in ((a - 1.2, b + 1.2, y0 - 1.2, y0), (a - 1.2, b + 1.2, y1, y1 + 1.2), (a - 1.2, a, y0, y1), (b, b + 1.2, y0, y1)):
                self.box(c, d, e, f, R["zBack"], R["zBack"] + 1.6, "alu", 0.15, "b")
        # wall clock over the bench
        cx, cy, cz = -6, 128, R["zBack"]
        self.lathe([(0, 0), (16, 0), (17, 1), (17, 3.4), (16.2, 4.2), (15.6, 3.6)], (cx, cy, cz), "steel", 64, "z")
        self.lathe([(0, 2.4), (15.9, 2.4)], (cx, cy, cz), "dial", 64, "z")
        for k in range(60):
            a = math.radians(6 * k)
            r0 = 12.2 if k % 5 == 0 else 14.0
            w = 0.34 if k % 5 == 0 else 0.12
            self.sweep([(cx + r0 * math.sin(a), cy + r0 * math.cos(a), cz + 2.45), (cx + 14.8 * math.sin(a), cy + 14.8 * math.cos(a), cz + 2.45)], w, "dark", 4, smooth=False)
        for ang, r, w, m in ((305, 8, 0.5, "dark"), (52, 12.5, 0.36, "dark"), (190, 13.5, 0.14, "red")):
            a = math.radians(ang)
            self.sweep([(cx - 2.5 * math.sin(a), cy - 2.5 * math.cos(a), cz + 2.9), (cx + r * math.sin(a), cy + r * math.cos(a), cz + 2.9)], w, m, 6, smooth=False)
        self.lathe([(0, 2.4), (0.9, 2.4), (0.8, 3.3), (0, 3.4)], (cx, cy, cz), "dark", 20, "z")
        self.density = 2.0
        self.stool(-128, 78, 0.4)
        self.stool(-20, 300, 1.1)
        self.stool(78, 304, 2.0)
        # storage cabinet beside the hood on the far wall
        x0, x1, zf = 186, 306, R["zFront"]
        self.box(x0, x1, fy + 8, fy + 190, zf - 42, zf, "white", 0.5, "f")
        self.box(x0 + 2, x1 - 2, fy, fy + 8.2, zf - 38, zf, "dark", 0, "f")
        m = (x0 + x1) / 2
        for a, b, s in ((x0 + 0.4, m - 0.2, -1), (m + 0.2, x1 - 0.4, 1)):
            self.box(a, b, fy + 9, fy + 189, zf - 44, zf - 42, "white", 0.3, "f")
            self.handle(m + 5 * s, fy + 100, zf - 44, -1, True, 20)
        self.density = 3.0
        self.gltf("fire_alarm", (-36, fy + 125, R["zFront"] - 3), 1.0, 0.0)
        x = R["xMin"]
        self.gltf("potted_plant_04", (x - 9, 5, 86), 1.0, 0.7)
        self.gltf("industrial_microscope", (-16, 0, L["ANALYTICAL_BENCH"]["zMin"] + 22), 1.0, 0.35)

    def add_instruments(self):
        """The app's instruments as occluders of the bake (not exported)."""
        col = []
        cache = {}
        for m in self.instruments:
            key = (tuple(m["color"]), round(m["rough"], 2), m["metal"] > 0.5)
            if key not in cache:
                mt = bpy.data.materials.new("occ")
                mt.use_nodes = True
                b = mt.node_tree.nodes["Principled BSDF"]
                b.inputs["Base Color"].default_value = (*m["color"], 1)
                b.inputs["Roughness"].default_value = m["rough"]
                b.inputs["Metallic"].default_value = m["metal"]
                cache[key] = mt
            p = np.array(m["pos"], np.float32).reshape(-1, 3)
            me = bpy.data.meshes.new("occ")
            me.from_pydata([(x, -z, y) for x, y, z in p], [], np.array(m["idx"]).reshape(-1, 3).tolist())
            me.materials.append(cache[key])
            o = bpy.data.objects.new("occ_" + m["group"], me)
            bpy.context.scene.collection.objects.link(o)
            col.append(o)
        return col
