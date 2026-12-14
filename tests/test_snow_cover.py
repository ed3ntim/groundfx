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
