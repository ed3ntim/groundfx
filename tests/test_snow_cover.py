# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Collection-driven snow blanket evaluated by Blender."""
import bpy

import harness
from groundfx.core import modifier_io
from test_fields import _reset


def test_snow_cover():
    _reset()
    ctx = bpy.context
    targets = bpy.data.collections.new("Snow Test")
    ctx.scene.collection.children.link(targets)
    bpy.ops.mesh.primitive_cube_add(size=1, location=(3, -1, 2))
    cube = ctx.object
    targets.objects.link(cube)
    active = ctx.view_layer.active_layer_collection
    ctx.view_layer.active_layer_collection = ctx.view_layer.layer_collection.children[targets.name]
    harness.eq("snow operator runs", bpy.ops.groundfx.snow_cover(), {"FINISHED"})
    cover = ctx.active_object
    ctx.view_layer.active_layer_collection = active
    harness.check("snow mesh outside targets", cover.name not in targets.all_objects)
    md = cover.modifiers[0]
    modifier_io.set_input(md, "Resolution", 48)

    def mesh():
        return cover.evaluated_get(ctx.evaluated_depsgraph_get()).data

    def peak():
        return max(v.co.z for v in mesh().vertices)

    modifier_io.set_input(md, "Snow Depth", 0.02)
    from groundfx.core.constants import PROP_NG_VERSION
    old = md.node_group
    old[PROP_NG_VERSION] = -1
    harness.eq("update existing cover", bpy.ops.groundfx.refresh_cover(), {"FINISHED"})
    harness.check("new tree preserves targets and resolution",
                  md.node_group != old and modifier_io.get_input(md, "Targets") == targets
                  and modifier_io.get_input(md, "Resolution") == 48)
    low = peak()
    harness.check("snow follows translated target top", 2.517 < low < 2.524, str(low))
    modifier_io.set_input(md, "Snow Depth", 0.18)
    high = peak()
    harness.check("snow depth raises the cover", 0.14 < high - low < 0.18)
    cube.location.z += 0.4
    harness.check("moving targets update without playback",
                  abs(peak() - high - 0.4) < 0.001)
    modifier_io.set_input(md, "Snow Depth", 0.0)
    harness.eq("zero depth hides snow", len(mesh().polygons), 0)
    targets.objects.unlink(cube)
    modifier_io.set_input(md, "Snow Depth", 0.1)
    harness.eq("empty target collection stays empty", len(mesh().polygons), 0)
    for obj in (cube, cover):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(targets)


def test_round_silhouette():
    """An oblique curved silhouette must not follow the square grid."""
    _reset()
    from groundfx.ops.op_snow_cover import create_cover
    import numpy as np

    ctx = bpy.context
    targets = bpy.data.collections.new("Round snow test")
    ctx.scene.collection.children.link(targets)
    bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=0.45, depth=0.1)
    target = ctx.object
    targets.objects.link(target)
    cover = create_cover(ctx, targets)
    try:
        md = cover.modifiers[0]
        modifier_io.set_input(md, "Resolution", 96)
        modifier_io.set_input(md, "Snow Depth", 0.02)
        me = cover.evaluated_get(ctx.evaluated_depsgraph_get()).data
        xyz = np.array([v.co[:] for v in me.vertices])
        loose = np.array([a.value for a in me.attributes["gfx_dist"].data])
        harness.check("snow clusters vary within the cover",
                      loose.min() >= 0 and loose.max() <= 1 and np.std(loose) > 0.05)
        ring = xyz[xyz[:, 2] < 0.05]
        radii = np.linalg.norm(ring[:, :2], axis=1)
        harness.check("snow skirt intersects the support", len(ring) > 160)
        harness.check("round lip follows the cylinder within one cell",
                      abs(np.median(radii) - 0.45) < 0.9 / 95, str(np.median(radii)))
        harness.check("rim scatter stays below a quarter cell",
                      np.std(radii) < 0.25 * 0.9 / 95, str(np.std(radii)))
    finally:
        for obj in (cover, target):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(targets)


def test_narrow_shelf():
    """A small fastener below a rail must not pull down the skirt."""
    _reset()
    from groundfx.ops.op_snow_cover import create_cover
    ctx = bpy.context
    targets = bpy.data.collections.new("Rail")
    ctx.scene.collection.children.link(targets)
    bpy.ops.mesh.primitive_cube_add(size=0.16)
    rail = ctx.object
    targets.objects.link(rail)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.008, location=(0, -0.08, 0.04))
    pin = ctx.object
    targets.objects.link(pin)
    cover = create_cover(ctx, targets)
    try:
        md = cover.modifiers[0]
        modifier_io.set_input(md, "Resolution", 96)
        modifier_io.set_input(md, "Snow Depth", 0.032)
        mesh = cover.evaluated_get(ctx.evaluated_depsgraph_get()).data
        harness.check("narrow fastener cannot pull down the rail cover",
                      len(mesh.vertices) > 100 and min(v.co.z for v in mesh.vertices) > 0.07)
    finally:
        for obj in (cover, pin, rail):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(targets)


def test_wind_moves_lee_drift():
    import math
    from groundfx.ops.op_snow_cover import create_cover
    _reset()
    ctx = bpy.context
    targets = bpy.data.collections.new("Windbreak")
    ctx.scene.collection.children.link(targets)
    bpy.ops.mesh.primitive_plane_add(size=1)
    plane = ctx.object
    targets.objects.link(plane)
    bpy.ops.mesh.primitive_cube_add(size=0.2, location=(0, 0, 0.1))
    wall = ctx.object
    targets.objects.link(wall)
    cover = create_cover(ctx, targets)
    md = cover.modifiers[0]
    modifier_io.set_input(md, "Resolution", 96)
    modifier_io.set_input(md, "Snow Depth", 0.04)

    def difference(speed, angle):
        modifier_io.set_input(md, "Wind Speed", speed)
        modifier_io.set_input(md, "Wind Direction", angle)
        mesh = cover.evaluated_get(ctx.evaluated_depsgraph_get()).data
        heights = []
        for sign in (-1, 1):
            values = [v.co.z for v in mesh.vertices if 0.15 < v.co.x * sign < 0.21
                      and abs(v.co.y) < 0.045]
            heights.append(sum(values) / len(values))
        return heights[1] - heights[0]

    try:
        calm = difference(0, 0)
        harness.check("calm cover ignores direction",
                      abs(calm - difference(0, math.pi)) < 1e-6)
        harness.check("eastward wind deposits on east side", difference(8, 0) > calm + 0.01)
        harness.check("westward wind deposits on west side",
                      difference(8, math.pi) < calm - 0.01)
    finally:
        for obj in (cover, wall, plane):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(targets)
