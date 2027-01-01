"""Light of the room: an overcast sky through the windows and the ceiling panels (emissive geometry, room.py)."""
import math
from pathlib import Path

import bpy

SKY_STRENGTH = 4.2
SKY_TURN = math.radians(200)  # which way the panorama faces the windows; the app's outside view uses the same number


def sky(work: Path, strength=SKY_STRENGTH):
    w = bpy.data.worlds.new("sky")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes["Background"]
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(str(work / "outside.hdr"))
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Rotation"].default_value = (0, 0, SKY_TURN)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(tc.outputs["Generated"], mp.inputs[0])
    nt.links.new(mp.outputs[0], env.inputs[0])
    nt.links.new(env.outputs[0], bg.inputs[0])
    bg.inputs[1].default_value = strength
    return w


def cycles(samples, denoise=True, bounces=8):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    c = sc.cycles
    c.device = "CPU"
    c.samples = samples
    c.use_denoising = denoise
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.02
    c.max_bounces = bounces
    c.diffuse_bounces = bounces
    c.glossy_bounces = 3
    c.sample_clamp_indirect = 12
    c.caustics_reflective = False
    c.caustics_refractive = False
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    return sc
