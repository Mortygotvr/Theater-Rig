"""Prepare All: every Prepare step in order, on the selected avatar, so every
model comes out the same (Mixamo names, one bone convention, a T-pose):

Detoonify, Rename Bones (Mixamo), Rename Springs, Delete Unused Spring
Chains, Delete Unused Bones, Align Bones, T-Pose.

Delete Unused Bones: a bone goes when it bends nothing (no weight on the
avatar's meshes) and nothing needs it. Kept: the Mixamo bones (eyes,
shoulders… even without weight) and their end bones (HeadTop_End, toe and
finger ends: they mark where the bone before ends), the spring chains left (their end bones set
the bone before's length), bones an object hangs on, and bones a constraint
aims at. What hung under a deleted bone moves to its parent, where it stays
(the rest pose doesn't move): an extra Root above the Hips goes, the Hips
become the top bone, as on every other model."""

import bpy

from . import analyse as an
from . import align
from . import conventions
from . import detoon
from . import rename
from . import spring_preview
from . import springs
from . import tpose

# Mixamo's end bones too: no weight, but they mark where the bone before ends
# (Puppet sizes the head's spring collider up to HeadTop_End)
KEEP = set(conventions.MIXAMO.values()) | {"HeadTop_End"} | {
    f"{S}{end}" for S in ("Left", "Right")
    for end in ["Toe_End"] + [f"Hand{F}4" for F in ("Thumb", "Index", "Middle", "Ring", "Pinky")]
}


def _needed_by_others(arm):
    """Bones an object hangs on, or a constraint aims at (any object's)."""
    out = set()
    for o in bpy.data.objects:
        if o.parent == arm and o.parent_type == "BONE" and o.parent_bone:
            out.add(o.parent_bone)
        cons = list(o.constraints)
        if o.pose is not None:
            cons += [c for pb in o.pose.bones for c in pb.constraints]
        for c in cons:
            if getattr(c, "target", None) == arm and getattr(c, "subtarget", ""):
                out.add(c.subtarget)
            if getattr(c, "pole_target", None) == arm and getattr(c, "pole_subtarget", ""):
                out.add(c.pole_subtarget)
    return out


def unused_bones(arm):
    """The bones Delete Unused Bones would delete, parents first."""
    keep = KEEP | spring_preview.weighted_bones(arm) | _needed_by_others(arm)
    return [b.name for b in arm.data.bones if b.name not in keep and not b.name.startswith("spring_")]


def delete_unused_bones(arm):
    """Deletes them (their children move to the nearest kept parent) and their
    vertex groups (empty: they bent nothing). Returns their names."""
    gone = unused_bones(arm)
    if not gone:
        return []
    doomed = set(gone)
    view = bpy.context.view_layer
    active = view.objects.active
    if active is not None and active.mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    view.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        ebs = arm.data.edit_bones
        for name in gone:
            eb = ebs.get(name)
            if eb is None:
                continue
            parent = eb.parent
            while parent is not None and parent.name in doomed:
                parent = parent.parent
            for child in eb.children:
                if child.name not in doomed:
                    child.use_connect = False
                    child.parent = parent
        for name in gone:
            eb = ebs.get(name)
            if eb is not None:
                ebs.remove(eb)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
        if active is not None:
            view.objects.active = active
    for o in spring_preview._avatar_meshes(arm):
        for name in gone:
            vg = o.vertex_groups.get(name)
            if vg is not None:
                o.vertex_groups.remove(vg)
    return gone


def prepare_all(context=None):
    """Runs every step. Returns (armature, [one line per step]); armature None
    when there is none."""
    arm = an.find_armature(context)
    if arm is None:
        return None, []
    if spring_preview.running():
        spring_preview.stop()
    lines = []
    converted, removed = detoon.detoonify()
    lines.append(f"Detoonify: {converted} material(s), {removed} outline(s) removed")
    _, done = rename.rename_to_mixamo(context)
    lines.append(f"Rename Bones: {len(done)} renamed")
    _, chains = springs.rename_springs(context)
    spring_preview.ensure_settings(arm)
    lines.append(f"Rename Springs: {len(chains)} chain(s)")
    dead = spring_preview.delete_unused(arm)
    lines.append(f"Unused spring chains deleted: {len(dead)}" + (f" ({', '.join(dead)})" if dead else ""))
    gone = delete_unused_bones(arm)
    lines.append(f"Unused bones deleted: {len(gone)}" + (f" ({', '.join(gone[:12])}{' …' if len(gone) > 12 else ''})" if gone else ""))
    _, n = align.align_bones(context)
    lines.append(f"Align Bones: {n} bone(s)")
    _, off = tpose.t_pose(context)
    if off:
        worst = max(off, key=lambda x: x[1])
        lines.append(f"T-Pose: {len(off)} bone(s) (most off: {worst[0]} by {worst[1]:.0f} deg)")
    else:
        lines.append("T-Pose: already in one")
    return arm, lines
