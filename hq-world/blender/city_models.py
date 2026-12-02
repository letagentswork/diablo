"""Tempest HQ city landmarks, modelled in Blender (headless) and exported as small .glb files.

    "C:\\Program Files\\Blender Foundation\\Blender 5.3\\blender.exe" -b -P hq-world/blender/city_models.py -- <out_dir>

Low-poly, in the city's look (dark facades, lit windows, white trim), 1 unit = 1 metre-ish (an Orbit robot is ~1.2).
Each landmark is one GLB; the hospital's helicopter rotor and the police light bar carry baked animations.
Original designs (no logos or real brands).
"""
import math
import sys
from pathlib import Path

import bpy

OUT = Path(sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else ".").resolve()
OUT.mkdir(parents=True, exist_ok=True)
FPS = 24


def clear():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps = FPS
    _mats.clear()


_mats = {}


def mat(name, rgb, emit=0.0, rough=0.8, metal=0.0):
    key = (name, rgb, emit)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    _mats[key] = m
    return m


def hexc(h):
    return tuple(((h >> s) & 255) / 255 for s in (16, 8, 0))


INK, DARK, MID, LIGHT, WHITE = hexc(0x2b2d33), hexc(0x3a3d45), hexc(0x6a6e78), hexc(0xd9d6cf), hexc(0xf4f2ec)
WIN, RED, BLUE, GOLD, STONE = hexc(0xffd98a), hexc(0xe0394f), hexc(0x3a7bff), hexc(0xf2c14e), hexc(0xe6e0d2)


def box(name, size, loc, m, parent=None, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    if bevel:
        mod = o.modifiers.new("bevel", "BEVEL")
        mod.width, mod.segments = bevel, 2
        bpy.ops.object.modifier_apply(modifier="bevel")
    o.data.materials.append(m)
    if parent:
        o.parent = parent
    return o


def cyl(name, r, h, loc, m, verts=16, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, vertices=verts, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    o.data.materials.append(m)
    if parent:
        o.parent = parent
    return o


def windows(prefix, w, d, floors, floor_h, z0, x0=0.0, y0=0.0, cols=None, lit=0.6):
    """Rows of lit window panes on the front (-y) and back faces of a block."""
    cols = cols or max(2, int(w / 1.1))
    for f in range(floors):
        z = z0 + floor_h * (f + 0.55)
        for c in range(cols):
            x = x0 - w / 2 + (c + 0.5) * w / cols
            on = (f * 7 + c * 3) % 5 != 0  # a few dark windows, like a real building at night
            m = mat("win" if on else "winoff", WIN if on else hexc(0x4a4e58), emit=1.6 if on else 0, rough=0.3)
            for side in (-1, 1):
                box(f"{prefix}w{f}{c}{side}", (w / cols * 0.55, 0.05, floor_h * 0.5), (x, y0 + side * (d / 2 + 0.02), z), m)


def sign(name, text_mat, size, loc):
    return box(name, size, loc, text_mat)


def _animated(o):
    while o:
        if o.animation_data and o.animation_data.action:
            return True
        o = o.parent
    return False


def export(name):
    """Static parts are joined into one mesh (small file, one draw call per material); animated parts stay apart."""
    still = [o for o in bpy.context.scene.objects if o.type == "MESH" and not _animated(o) and not o.children]
    if len(still) > 1:
        bpy.ops.object.select_all(action="DESELECT")
        for o in still:
            o.select_set(True)
        bpy.context.view_layer.objects.active = still[0]
        bpy.ops.object.join()
        bpy.context.active_object.name = name
    for o in bpy.context.scene.objects:
        o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(OUT / f"{name}.glb"), export_format="GLB", use_selection=True,
                              export_apply=True, export_animations=True, export_yup=True)
    print("exported", name)


def spin(obj, axis_index, turns_per_sec, seconds=2.0):
    """Baked looping rotation (exported as a glTF animation)."""
    scn = bpy.context.scene
    frames = int(seconds * FPS)
    scn.frame_start, scn.frame_end = 0, frames
    obj.rotation_mode = "XYZ"
    for f, ang in ((0, 0.0), (frames, turns_per_sec * seconds * 2 * math.pi)):
        r = list(obj.rotation_euler)
        r[axis_index] = ang
        obj.rotation_euler = r
        obj.keyframe_insert("rotation_euler", index=axis_index, frame=f)
    for fc in obj.animation_data.action.fcurves if hasattr(obj.animation_data.action, "fcurves") else []:
        for k in fc.keyframe_points:
            k.interpolation = "LINEAR"


def blink(obj, seconds=1.0):
    """Baked on/off pulse via scale (glTF can animate transforms, not emission)."""
    scn = bpy.context.scene
    frames = int(seconds * FPS)
    scn.frame_end = max(scn.frame_end, frames)
    for f, s in ((0, 1.0), (frames // 2, 0.35), (frames, 1.0)):
        obj.scale = (s, s, s)
        obj.keyframe_insert("scale", frame=f)


# ---------------------------------------------------------------- hospital (Valkyrie, the doctor)
def hospital():
    clear()
    box("base", (9, 6, 0.3), (0, 0, 0.15), mat("plinth", LIGHT))
    box("main", (8, 5, 6), (0, 0, 3.3), mat("hosp", WHITE), bevel=0.05)
    box("wing", (3.5, 4, 3.5), (5.2, 0.3, 2.05), mat("hosp", WHITE), bevel=0.05)
    box("band", (8.05, 5.05, 0.25), (0, 0, 6.3), mat("hospred", RED))
    windows("m", 8, 5, 4, 1.35, 0.5)
    windows("w", 3.5, 4, 2, 1.4, 0.4, x0=5.2, y0=0.3, cols=3)
    red = mat("cross", RED, emit=1.2)
    for z, y in ((5.0, -2.56),):  # the red cross on the front, lit
        box("cx1", (1.2, 0.08, 0.36), (0, y, z), red)
        box("cx2", (0.36, 0.08, 1.2), (0, y, z), red)
    box("canopy", (3.2, 1.6, 0.15), (0, -3.2, 1.6), mat("hosp", WHITE))
    for x in (-1.4, 1.4):
        box(f"pole{x}", (0.12, 0.12, 1.5), (x, -3.9, 0.85), mat("ink", INK))
    # helipad + helicopter with a spinning rotor
    cyl("pad", 1.7, 0.1, (0, 0.2, 6.5), mat("pad", INK), verts=24)
    box("H1", (0.18, 1.0, 0.02), (-0.35, 0.2, 6.56), mat("padline", WHITE))
    box("H2", (0.18, 1.0, 0.02), (0.35, 0.2, 6.56), mat("padline", WHITE))
    box("H3", (0.7, 0.18, 0.02), (0, 0.2, 6.56), mat("padline", WHITE))
    heli = box("heli", (1.3, 0.6, 0.55), (0, 0.2, 6.95), mat("heli", RED), bevel=0.15)
    box("tail", (1.3, 0.14, 0.14), (-1.2, 0.2, 7.05), mat("heli", RED))
    rotor = box("rotor", (2.6, 0.12, 0.03), (0, 0.2, 7.33), mat("ink", INK))
    spin(rotor, 2, 2.0)
    export("hospital")


# ---------------------------------------------------------------- police station (security: Strix / CISO)
def police():
    clear()
    box("base", (8, 5.5, 0.3), (0, 0, 0.15), mat("plinth", LIGHT))
    box("main", (7.2, 4.6, 4.2), (0, 0, 2.4), mat("pol", hexc(0x2a3550)), bevel=0.05)
    box("trim", (7.3, 4.7, 0.3), (0, 0, 4.6), mat("trim", WHITE))
    windows("p", 7.2, 4.6, 3, 1.3, 0.4, cols=6, lit=0.5)
    box("door", (1.6, 0.1, 2.0), (0, -2.35, 1.3), mat("door", INK))
    box("signband", (4.0, 0.1, 0.6), (0, -2.36, 3.7), mat("polsign", BLUE, emit=1.4))
    # roof light bar: red and blue, pulsing
    bar = box("bar", (1.6, 0.35, 0.2), (0, 0, 4.95), mat("ink", INK))
    lr = box("lr", (0.6, 0.3, 0.22), (-0.45, 0, 5.15), mat("lred", RED, emit=4.0))
    lb = box("lb", (0.6, 0.3, 0.22), (0.45, 0, 5.15), mat("lblue", BLUE, emit=4.0))
    blink(lr, 0.8)
    blink(lb, 0.8)
    # a parked patrol car
    box("car", (1.8, 0.9, 0.5), (2.6, -3.6, 0.55), mat("car", WHITE), bevel=0.12)
    box("carroof", (1.0, 0.8, 0.35), (2.5, -3.6, 0.95), mat("pol", hexc(0x2a3550)), bevel=0.08)
    box("carlight", (0.5, 0.25, 0.1), (2.5, -3.6, 1.17), mat("lblue", BLUE, emit=4.0))
    export("police")


# ---------------------------------------------------------------- courthouse (legal: CLO)
def courthouse():
    clear()
    st = mat("stone", STONE, rough=0.9)
    for i, (w, d) in enumerate(((10, 7.4), (9.4, 6.8), (8.8, 6.2))):  # steps
        box(f"step{i}", (w, d, 0.25), (0, 0, 0.125 + i * 0.25), st)
    box("hall", (8, 5, 4.4), (0, 0.4, 2.95), st, bevel=0.04)
    for i in range(6):  # the portico columns
        x = -3.3 + i * 1.32
        cyl(f"col{i}", 0.26, 4.0, (x, -2.6, 2.75), mat("col", WHITE), verts=12)
    box("archi", (8.4, 1.6, 0.45), (0, -2.0, 4.95), st)
    # the pediment: a low triangular prism
    bpy.ops.mesh.primitive_cone_add(vertices=3, radius1=4.6, depth=1.6, location=(0, -2.0, 5.65), rotation=(math.pi / 2, 0, 0))
    ped = bpy.context.active_object
    ped.scale = (1, 1, 0.33)
    ped.data.materials.append(st)
    cyl("dome", 1.6, 1.4, (0, 0.8, 5.9), st, verts=20)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.6, location=(0, 0.8, 6.6), segments=20, ring_count=10)
    dome = bpy.context.active_object
    dome.scale = (1, 1, 0.75)
    dome.data.materials.append(mat("domecap", hexc(0x9aa3b2), rough=0.4, metal=0.3))
    box("scale_pole", (0.08, 0.08, 1.0), (0, 0.8, 8.3), mat("gold", GOLD, rough=0.3, metal=0.8))
    box("scale_beam", (1.0, 0.06, 0.06), (0, 0.8, 8.8), mat("gold", GOLD, rough=0.3, metal=0.8))
    windows("c", 8, 5.0, 2, 1.8, 0.8, y0=0.4, cols=5)
    export("courthouse")


# ---------------------------------------------------------------- engineer's workshop (Diablo's engineer)
def workshop():
    clear()
    box("base", (9, 6, 0.3), (0, 0, 0.15), mat("plinth", LIGHT))
    box("hall", (8, 5, 3.4), (0, 0, 2.0), mat("shop", DARK), bevel=0.04)
    for i in range(4):  # saw-tooth roof with lit north lights
        x = -3 + i * 2
        box(f"tooth{i}", (2.0, 5.0, 0.2), (x, 0, 3.95), mat("roof", MID))
        box(f"light{i}", (1.6, 4.6, 0.6), (x + 0.4, 0, 4.25), mat("skylight", hexc(0x9fe8ff), emit=1.0, rough=0.2))
    box("door", (3.0, 0.1, 2.4), (-1.5, -2.55, 1.5), mat("rollup", hexc(0x8d939e)))
    for i in range(6):
        box(f"slat{i}", (3.0, 0.12, 0.05), (-1.5, -2.6, 0.5 + i * 0.4), mat("ink", INK))
    windows("s", 3.0, 5, 2, 1.3, 0.5, x0=2.3, cols=2)
    # a big gear sign that turns
    gear = cyl("gear", 0.9, 0.18, (2.3, -2.7, 3.0), mat("gearc", hexc(0x3dffb3), emit=1.2), verts=12, rot=(math.pi / 2, 0, 0))
    for k in range(8):
        a = k * math.pi / 4
        t = box(f"tooth_g{k}", (0.3, 0.18, 0.3), (2.3 + math.cos(a) * 1.0, -2.7, 3.0 + math.sin(a) * 1.0),
                mat("gearc", hexc(0x3dffb3), emit=1.2))
        t.parent = gear
        t.matrix_parent_inverse = gear.matrix_world.inverted()
    spin(gear, 1, 0.25, seconds=4.0)
    cyl("antenna", 0.05, 2.2, (-3.2, 1.8, 4.8), mat("ink", INK), verts=6)
    box("crate1", (0.8, 0.8, 0.8), (3.6, -3.4, 0.7), mat("crate", hexc(0xc89a5b)))
    box("crate2", (0.6, 0.6, 0.6), (3.0, -3.6, 0.6), mat("crate", hexc(0xc89a5b)))
    export("workshop")


# ---------------------------------------------------------------- bank (finance: Senna, Monza)
def bank():
    clear()
    st = mat("bankstone", hexc(0xdcd5c4), rough=0.85)
    box("base", (8, 6, 0.4), (0, 0, 0.2), st)
    box("main", (7, 5, 5.0), (0, 0, 2.9), st, bevel=0.04)
    for i in range(4):
        cyl(f"col{i}", 0.3, 4.4, (-2.4 + i * 1.6, -2.75, 2.6), mat("col", WHITE), verts=12)
    box("cornice", (7.6, 5.6, 0.4), (0, 0, 5.6), st)
    coin = cyl("coin", 0.8, 0.15, (0, -2.6, 6.6), mat("gold", GOLD, emit=0.6, rough=0.3, metal=0.8), verts=24,
               rot=(math.pi / 2, 0, 0))
    spin(coin, 2, 0.3, seconds=4.0)
    windows("b", 7, 5, 2, 2.0, 0.8, cols=4)
    export("bank")


# ---------------------------------------------------------------- a family home (homes street)
def house():
    clear()
    box("lot", (5, 5, 0.15), (0, 0, 0.075), mat("lawn", hexc(0xe9e6de)))
    box("walls", (3.4, 3.0, 2.2), (0, 0, 1.25), mat("houseW", hexc(0xf1eee6)), bevel=0.03)
    bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=2.75, depth=1.6, location=(0, 0, 3.15), rotation=(0, 0, math.pi / 4))
    roof = bpy.context.active_object
    roof.scale = (1.0, 0.85, 1)
    roof.data.materials.append(mat("houseR", DARK))
    box("chimney", (0.35, 0.35, 1.0), (0.8, 0.5, 3.4), mat("houseR", DARK))
    box("door", (0.6, 0.08, 1.2), (0, -1.52, 0.75), mat("hdoor", hexc(0x6b4630)))
    for x in (-1.0, 1.0):
        box(f"win{x}", (0.6, 0.08, 0.6), (x, -1.52, 1.5), mat("win", WIN, emit=1.2, rough=0.3))
    bpy.ops.mesh.primitive_ico_sphere_add(radius=0.7, subdivisions=1, location=(-1.8, -1.6, 0.9))
    tree = bpy.context.active_object
    tree.data.materials.append(mat("tree", WHITE))
    cyl("trunk", 0.08, 0.6, (-1.8, -1.6, 0.3), mat("ink", INK), verts=6)
    export("house")


if __name__ == "__main__":
    for build in (hospital, police, courthouse, workshop, bank, house):
        build()
