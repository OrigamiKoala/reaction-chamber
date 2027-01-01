#!/usr/bin/env python3
"""Procedural maps of the lab room that no scan covers: glazed wall tiles, epoxy-resin worktop, rolled paint, signs, poster.

Usage: python3 pipeline/visual/textures.py WORKDIR   (needs numpy, scipy, pillow)
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import distance_transform_edt, gaussian_filter, zoom

rng = np.random.default_rng(7)


def noise(n, sigma, mode="wrap"):
    """Tileable smooth noise, zero mean and unit deviation."""
    a = gaussian_filter(rng.standard_normal((n, n)), sigma, mode=mode)
    a -= a.mean()
    return a / (a.std() + 1e-9)


def normal_map(height, px_per_cm):
    """OpenGL tangent-space normals of a height field in cm (row 0 = top of the image)."""
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * 0.5 * px_per_cm
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * 0.5 * px_per_cm
    n = np.dstack([-dx, dy, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return Image.fromarray(np.uint8(np.clip(n * 0.5 + 0.5, 0, 1) * 255 + 0.5))


def grey(a):
    return Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255 + 0.5))


def rgb(a):
    return Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255 + 0.5))


def tiles(out: Path):
    """15 x 7.5 cm glazed metro tiles in running bond, 60 x 60 cm per repeat: every tile is tilted and shaded a little
    differently and its glaze is slightly wavy, which is what makes a real tiled wall glitter unevenly."""
    N = 2048
    ppc = N / 60
    cols, rows = 4, 8
    tw, th = N / cols, N / rows
    yy, xx = np.mgrid[0:N, 0:N].astype(np.float64)
    row = (yy // th).astype(int)
    xs = (xx + (row % 2) * tw / 2) % N
    col = (xs // tw).astype(int)
    u, v = xs % tw, yy % th
    edge = np.minimum(np.minimum(u, tw - u), np.minimum(v, th - v)) / ppc  # cm to the cell border
    grout = 0.11
    inside = np.clip((edge - grout) / 0.16, 0, 1)
    dome = 1 - (1 - inside) ** 2.4
    tid = row * cols + col
    tx = rng.normal(0, 0.0042, 32)[tid]
    ty = rng.normal(0, 0.0048, 32)[tid]
    wav = noise(N, 42) * 0.0022 + noise(N, 130) * 0.005
    h = dome * 0.12 + (tx * (u - tw / 2) + ty * (v - th / 2)) / ppc * (inside > 0) + wav * inside
    h += (1 - inside) * noise(N, 1.2) * 0.004
    normal_map(h, ppc).resize((1024, 1024), Image.LANCZOS).save(out / "tile_n.png")
    shade = (0.865 + rng.normal(0, 0.011, 32)[tid])[..., None] * np.array([1.0, 0.995, 0.975])
    shade = shade + (noise(N, 60) * 0.006)[..., None]
    gcol = (0.60 + noise(N, 3) * 0.02 + noise(N, 90) * 0.035)[..., None] * np.array([1.0, 0.985, 0.95])
    k = np.clip(inside * 3, 0, 1)[..., None]
    rgb(gcol * (1 - k) + shade * k).resize((1024, 1024), Image.LANCZOS).save(out / "tile_c.png")
    grey(np.where(inside > 0.35, 0.10 + np.clip(noise(N, 25), 0, 3) * 0.018, 0.85)).resize((1024, 1024), Image.LANCZOS).save(out / "tile_r.png")


def worktop(out: Path, work: Path):
    """Charcoal epoxy resin, 90 x 90 cm per repeat: faint mineral speckle; wiped smears and fine scratches in the gloss."""
    N = 1024
    base = 0.155 + noise(N, 60) * 0.004 + noise(N, 0.7) * 0.007
    spk = rng.random((N, N))
    base = np.where(spk > 0.9965, base + 0.06, base)
    base = gaussian_filter(base, 0.55, mode="wrap")
    rgb(base[..., None] * np.array([0.97, 1.0, 1.04])).save(out / "top_c.png")
    load = lambda p: np.asarray(Image.open(p).convert("L").resize((N, N)), np.float64) / 255
    smear = load(next((work / "Smear004").glob("*Roughness.jpg")))
    imp = load(next((work / "SurfaceImperfections013").glob("*Color.jpg")))
    scr = load(next((work / "Scratches003").glob("*Color.jpg")))
    z = lambda a: (a - a.mean()) / (a.std() + 1e-9)
    r = 0.36 + z(smear) * 0.022 + z(imp) * 0.035 + np.clip(z(scr), 0, 3) * 0.03
    grey(r).save(out / "top_r.png")
    h = noise(N, 1.4) * 0.0006 + noise(N, 5) * 0.0009 - np.clip(z(scr), 0, 3) * 0.0004
    normal_map(h, N / 90).save(out / "top_n.png")


def paint(out: Path):
    """Short-nap roller stipple of a painted wall, 40 x 40 cm per repeat."""
    N = 512
    h = noise(N, 1.6) * 0.006 + noise(N, 4.5) * 0.008 + noise(N, 40) * 0.01
    normal_map(h, N / 40).save(out / "paint_n.png")


def floor(out: Path, work: Path):
    """Pale terrazzo from the scan: greyed, lightly polished, the chips a little glossier than the binder."""
    d = work / "Terrazzo001"
    c = np.asarray(Image.open(next(d.glob("*Color.jpg"))).convert("RGB"), np.float64) / 255
    l = c.mean(axis=2, keepdims=True)
    c = (l + (c - l) * 0.3) * np.array([0.99, 0.985, 0.955]) * 0.94
    rgb(c).save(out / "floor_c.png")
    imp = np.asarray(Image.open(next((work / "SurfaceImperfections013").glob("*Color.jpg"))).convert("L"), np.float64) / 255
    z = (imp - imp.mean()) / imp.std()
    grey(0.34 + z * 0.05 + (l[..., 0] - l.mean()) * 0.12).save(out / "floor_r.png")


def oak(out: Path, work: Path):
    """The veneer scan, oiled: a little deeper and more golden."""
    c = np.asarray(Image.open(work / "oak_veneer_02/Diffuse.jpg").convert("RGB"), np.float64) / 255
    c = np.clip(c, 0, 1) ** np.array([1.2, 1.32, 1.44])
    rgb(c).save(out / "oak_c.png")


def font(size, bold=True):
    for f in (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"]):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def centred(d, xy, text, size, fill, bold=True, width=None):
    f = font(size, bold)
    while width and d.textlength(text, font=f) > width and size > 8:
        size -= 1
        f = font(size, bold)
    d.text(xy, text, font=f, fill=fill, anchor="mm")


SYMBOLS = """H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh
Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U
Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og""".split()


def cell_of(z):
    """(row, column) of element z in the 18-column table; the f block sits in rows 8 and 9."""
    if z == 1:
        return 0, 0
    if z == 2:
        return 0, 17
    for r, start in ((1, 3), (2, 11)):
        if start <= z < start + 8:
            k = z - start
            return r, k if k < 2 else k + 10
    for r, start in ((3, 19), (4, 37)):
        if start <= z < start + 18:
            return r, z - start
    for r, start in ((5, 55), (6, 87)):
        k = z - start
        if 0 <= k < 32:
            if k < 2:
                return r, k
            if k < 17:
                return r + 2.35, k + 0.5
            return r, k - 14
    raise ValueError(z)


def poster(out: Path):
    W, H = 1536, 1024
    im = Image.new("RGB", (W, H), "#f4f2ec")
    d = ImageDraw.Draw(im)
    centred(d, (W / 2, 66), "PERIODIC TABLE OF THE ELEMENTS", 50, "#1d2730")
    cw, ch, x0, y0 = 80, 82, 48, 128
    hues = {"s": "#e7b08c", "p": "#a9c8a4", "d": "#9db9d6", "f": "#cbb2d6", "n": "#c9c5ba"}
    for z, s in enumerate(SYMBOLS, 1):
        r, c = cell_of(z)
        blk = "f" if r > 7 else "s" if c < 2 else "n" if c == 17 else "d" if c < 12 else "p"
        x, y = x0 + c * cw, y0 + r * ch
        d.rectangle([x + 2, y + 2, x + cw - 3, y + ch - 3], fill=hues[blk])
        d.text((x + 8, y + 6), str(z), font=font(15, False), fill="#2a333b")
        centred(d, (x + cw / 2, y + ch * 0.58), s, 33, "#131b22")
    im.save(out / "poster_c.png")


def signs(out: Path):
    im = Image.new("RGB", (384, 512), "#f2c900")
    d = ImageDraw.Draw(im)
    d.rectangle([10, 10, 373, 501], outline="#111", width=8)
    d.polygon([(192, 36), (330, 256), (54, 256)], fill="#111")
    d.polygon([(192, 72), (300, 236), (84, 236)], fill="#f2c900")
    d.arc([154, 136, 230, 212], 180, 360, fill="#111", width=18)
    d.rectangle([154, 172, 172, 214], fill="#111")
    d.rectangle([212, 172, 230, 214], fill="#111")
    d.rectangle([154, 206, 172, 222], fill="#b92020")
    d.rectangle([212, 206, 230, 222], fill="#1a5fb4")
    for y, t, s in ((304, "STRONG MAGNETIC FIELD", 36), (360, "Pacemaker and implant wearers", 24), (388, "keep out", 24),
                    (428, "No watches, cards or steel tools", 24), (456, "beyond the 5 gauss line", 24)):
        centred(d, (192, y), t, s, "#111", width=330)
    im.save(out / "sign_magnet_c.png")
    im = Image.new("RGB", (440, 280), "#143a6b")
    d = ImageDraw.Draw(im)
    centred(d, (220, 90), "NMR FACILITY", 60, "#fff", width=400)
    centred(d, (220, 180), "Strong magnetic field", 34, "#fff", width=400)
    centred(d, (220, 236), "Authorised users only", 34, "#fff", width=400)
    im.save(out / "sign_nmr_c.png")
    im = Image.new("RGB", (512, 200), "#0d7a48")
    d = ImageDraw.Draw(im)
    centred(d, (256, 100), "EXIT", 130, "#fff")
    im.save(out / "sign_exit_c.png")
    im = Image.new("RGB", (400, 560), "#f4f4f0")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 400, 86], fill="#1a5fb4")
    centred(d, (200, 44), "LABORATORY RULES", 34, "#fff", width=360)
    for i, t in enumerate(["Wear eye protection", "Wear a lab coat and gloves", "No food or drink", "Label every container", "Use the fume hood for vapours",
                           "Know the exits and the shower", "Wash hands before leaving"]):
        y = 132 + i * 58
        d.ellipse([28, y - 17, 62, y + 17], fill="#1a5fb4")
        centred(d, (45, y), str(i + 1), 20, "#fff")
        d.text((78, y), t, font=font(20, False), fill="#1c242b", anchor="lm")
    im.save(out / "sign_rules_c.png")


if __name__ == "__main__":
    work = Path(sys.argv[1])
    out = work / "gen"
    out.mkdir(parents=True, exist_ok=True)
    tiles(out)
    worktop(out, work)
    paint(out)
    floor(out, work)
    oak(out, work)
    poster(out)
    signs(out)
