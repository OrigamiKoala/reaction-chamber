#!/usr/bin/env python3
"""Downloads the CC0 source assets of the lab room (Poly Haven, ambientCG) into a work folder.

Usage: python3 pipeline/visual/fetch_assets.py WORKDIR
Nothing downloaded here is committed: room.py turns it into web/public/lab/.
"""
import io
import json
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

UA = {"User-Agent": "lab-room-builder/1.0"}
TEXTURES = {"oak_veneer_02": "1k", "painted_plaster_wall": "1k"}
MODELS = ["industrial_microscope", "potted_plant_04", "fire_alarm", "clipboard"]
HDRI = ("killesberg_park", "4k")
AMBIENT = ["Terrazzo001_1K-JPG", "OfficeCeiling001_1K-JPG", "SurfaceImperfections013_1K-JPG", "Smear004_1K-JPG", "Scratches003_1K-JPG"]


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        return r.read()


def save(path: Path, url: str):
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(get(url))


def main(work: Path):
    jobs = []
    for name, res in TEXTURES.items():
        files = json.loads(get(f"https://api.polyhaven.com/files/{name}"))
        for kind in ("Diffuse", "nor_gl", "Rough"):
            f = files[kind][res]["jpg"]
            jobs.append((work / name / f"{kind}.jpg", f["url"]))
    for name in MODELS:
        g = json.loads(get(f"https://api.polyhaven.com/files/{name}"))["gltf"]["1k"]["gltf"]
        jobs.append((work / name / f"{name}.gltf", g["url"]))
        for rel, inc in g["include"].items():
            jobs.append((work / name / rel, inc["url"]))
    h = json.loads(get(f"https://api.polyhaven.com/files/{HDRI[0]}"))["hdri"][HDRI[1]]["hdr"]
    jobs.append((work / "outside.hdr", h["url"]))
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda j: save(*j), jobs))

    def ambient(a):
        d = work / a.split("_")[0]
        if d.exists():
            return
        z = zipfile.ZipFile(io.BytesIO(get(f"https://ambientcg.com/get?file={a}.zip")))
        d.mkdir(parents=True)
        for n in z.namelist():
            if n.endswith(".jpg"):
                (d / Path(n).name).write_bytes(z.read(n))

    with ThreadPoolExecutor(5) as ex:
        list(ex.map(ambient, AMBIENT))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
