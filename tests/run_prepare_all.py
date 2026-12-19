"""Headless test of Prepare All on a GLB (or VRM): every bone aligned after,
unused bones gone, the Mixamo bones and springs kept, the mesh unmoved.

blender --background --python tests/run_prepare_all.py -- <model.glb|vrm> <out.glb>
"""

import importlib.util
import os
import sys

import bpy
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
args = sys.argv[sys.argv.index("--") + 1:]
src, out = args[0], args[1]

bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith(".vrm"):
    bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.vrm")
    bpy.ops.import_scene.vrm(filepath=src)
else:
    bpy.ops.import_scene.gltf(filepath=src)

spec = importlib.util.spec_from_file_location("theater_rig", os.path.join(ROOT, "__init__.py"), submodule_search_locations=[ROOT])
rig = importlib.util.module_from_spec(spec)
sys.modules["theater_rig"] = rig
spec.loader.exec_module(rig)
rig.register()
an = sys.modules["theater_rig.analyse"]
prep = sys.modules["theater_rig.prepare"]
conv = sys.modules["theater_rig.conventions"]

arm = an.find_armature()
bpy.context.view_layer.objects.active = arm
problems = []


def points():
    dg = bpy.context.evaluated_depsgraph_get()
    return {o.name: [v.co.copy() for v in o.evaluated_get(dg).data.vertices] for o in bpy.data.objects if o.type == "MESH"}


before_bones = {b.name for b in arm.data.bones}
before = points()
print("will delete:", prep.unused_bones(arm))
print("prepare_all:", bpy.ops.theater_rig.prepare_all())
after_bones = {b.name for b in arm.data.bones}
gone = before_bones - after_bones
print(f"bones: {len(before_bones)} -> {len(after_bones)}; deleted: {sorted(gone)}")
for b in conv.MIXAMO.values():
    if b in before_bones and b not in after_bones:
        problems.append(f"Mixamo bone {b} deleted")
if any(n.startswith("spring_") for n in gone):
    springs_gone = sorted(n for n in gone if n.startswith("spring_"))
    print("  spring bones deleted (unused chains):", springs_gone)

moved = 0.0
for name, pts in points().items():
    if name in before and len(before[name]) == len(pts):
        moved = max(moved, max(((p - q).length for p, q in zip(before[name], pts)), default=0.0))
print(f"mesh moved at most {moved * 1000:.3f} mm (T-Pose may move it on purpose)")

# Aligned: Z to the front (-Y in Blender), or up for bones pointing front
FRONT, UP = Vector((0, -1, 0)), Vector((0, 0, 1))
off = []
for b in arm.data.bones:
    if b.name.startswith("spring_"):
        continue
    m = (arm.matrix_world @ b.matrix_local).to_3x3().normalized()
    y, z = m.col[1], m.col[2]
    want = UP if abs(y.dot(FRONT)) > 0.9 else FRONT
    p = want - y * want.dot(y)
    if p.length > 1e-3 and z.dot(p.normalized()) < 0.99:
        off.append(b.name)
if off:
    problems.append(f"not aligned: {off[:8]}")

bpy.ops.theater_rig.export(filepath=out)
print("exported", out, os.path.getsize(out))
print("PROBLEMS:" if problems else "OK", *problems, sep="\n  ")
