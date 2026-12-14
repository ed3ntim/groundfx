# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Contact depth, memory and recovery on real Blender geometry."""
import bpy

import harness
from groundfx.core import modifier_io
from groundfx.core.constants import ATTR_COMP, ELEM_MUD, ELEM_SAND, ELEM_SNOW
from groundfx.core.nodegroups import ng_ground_sim as sim
from groundfx.ops.op_add import create_domain
from test_fields import _floats, _reset


def test_pressure_and_recovery():
    _reset()
    scene = bpy.context.scene
    fps, base = scene.render.fps, scene.render.fps_base
    scene.render.fps, scene.render.fps_base = 24, 1.0
    try:
        for element in (ELEM_SAND, ELEM_SNOW, ELEM_MUD):
            scene.frame_set(1)
            obj = create_domain(bpy.context, element)
            md = obj.modifiers["GroundFX"]
            modifier_io.set_input(md, sim.IN_CARVE_SUBSTEPS, 1)
            modifier_io.set_input(md, sim.IN_RELAX_ITERS, 0)
            h = obj.groundfx.material_height
            bpy.ops.mesh.primitive_cube_add(size=0.2, location=(0, 0, 1))
            cube = bpy.context.object
            obj.groundfx.collider_collection.objects.link(cube)
            scene.frame_set(1)
            for frame, depth in enumerate((0.0, 0.1, 0.6), 2):
                cube.location.z = 0.1 + h * (1.0 - depth)
                scene.frame_set(frame)
                peak = max(_floats(obj, ATTR_COMP))
                harness.check(f"{element} packing at {depth:.0%}",
                              abs(peak - depth) < 0.002, str(peak))
            cube.location.z = 1.0
            for frame in range(5, 17):
                scene.frame_set(frame)
            peak = max(_floats(obj, "gfx_motion"))
            half_life = modifier_io.get_input(md, sim.IN_MEMORY)
            harness.check(f"{element} recovery over half a second",
                          abs(peak - 0.5 ** (0.5 / half_life)) < 0.002, str(peak))
            if element == ELEM_SNOW:
                harness.check("snow retains imprint",
                              abs(max(_floats(obj, ATTR_COMP)) - 0.6) < 0.002)
            for item in (cube, obj):
                bpy.data.objects.remove(item, do_unlink=True)
    finally:
        scene.render.fps, scene.render.fps_base = fps, base
