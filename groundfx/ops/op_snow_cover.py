# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Live, non-simulated accumulation on the upper envelope of a collection."""
import bpy

from ..core import modifier_io
from ..core.constants import ELEM_SNOW, OP_PREFIX
from ..core.materials import mat_builder
from ..core.ng_builder import new_geometry_group
from ..core.ng_expr import make
from ..core.ng_library import ensure_node_group

GROUP = "GFX_SnowCover"


def build(name):
    tree = new_geometry_group(name)
    b, g = make(tree)
    b.input("Geometry", "NodeSocketGeometry")
    b.input("Targets", "NodeSocketCollection")
    b.input("Snow Depth", "NodeSocketFloat", default=0.06, min=0.0,
            subtype="DISTANCE", description="Accumulation on level ground")
    b.input("Resolution", "NodeSocketInt", default=192, min=16, max=1024)
    b.input("Material", "NodeSocketMaterial")
    b.output("Geometry", "NodeSocketGeometry")
    gin, gout = b.group_io()
    depth = g.out(gin, "Snow Depth")
    n = g.out(gin, "Resolution")
    info = g.node("GeometryNodeCollectionInfo",
                  {"Collection": g.out(gin, "Targets")}, transform_space="RELATIVE")
    target = g.out(g.node("GeometryNodeRealizeInstances", {0: g.out(info)}))
    bounds = g.node("GeometryNodeBoundBox", {"Geometry": target})
    lo, hi = g.out(bounds, "Min"), g.out(bounds, "Max")
    span = hi - lo
    center = (hi + lo) * 0.5
    grid = g.out(g.node("GeometryNodeMeshGrid",
                        {"Size X": span.x.max(0.001), "Size Y": span.y.max(0.001),
                         "Vertices X": n, "Vertices Y": n}))
    p = g.position()
    xy = g.vec(p.x + center.x, p.y + center.y, 0.0)
    ray = g.node("GeometryNodeRaycast",
                 {"Target Geometry": target,
                  "Source Position": xy + g.vec(0.0, 0.0, hi.z + 0.1),
                  "Ray Direction": (0.0, 0.0, -1.0),
                  "Ray Length": span.z + 0.2}, data_type="FLOAT")
    grid, (hit, z) = g.capture(grid, [g.out(ray, "Is Hit"), g.out(ray, "Hit Position").z])
    # Normalize at silhouettes so missing rays never pull snow to world zero.
    cell = span.x.max(span.y).max(0.001) / (n - 1.0)
    radius = depth / cell
    iterations = (radius * radius * 0.45 + 1.0).min(96.0)

    def smooth(value):
        return g.out(g.node("GeometryNodeBlurAttribute",
                            {"Value": value, "Iterations": iterations}, data_type="FLOAT"))

    mean = smooth(z * hit) / smooth(hit).max(1e-6)
    # Limit smoothing to the available depth. A dusting cannot bury a
    # vertical step. Thick snow rounds the shoulders and fills shallow dips.
    base = (mean - z).clamp(depth * -0.75, depth * 0.45) + z
    noise = g.out(g.node("ShaderNodeTexNoise",
                         {"Vector": xy, "Scale": 7.0, "Detail": 4.0}))
    # Once the snow depth exceeds the relief of the collection, the
    # low ground catches up with the tops. Flat roofs keep their depth.
    relief = span.z.max(0.001)
    burial = ((depth / relief - 0.5) / 1.5).clamp(0.0, 1.0)
    ceiling = lo.z + depth
    blanket = (base + depth) * (1.0 - burial) + ceiling * burial
    surface = blanket.max(z + depth * 0.2) + (noise - 0.5) * depth.min(0.12) * 0.22
    grid, (drop,) = g.capture(grid, [z - surface])
    grid = g.out(g.node("GeometryNodeSetPosition",
                        {"Geometry": grid, "Position": xy + g.vec(0.0, 0.0, surface)}))
    grid = g.out(g.node("GeometryNodeDeleteGeometry",
                        {"Geometry": grid, "Selection": (hit * depth.gt(0.0)).lt(0.5)},
                        domain="POINT", mode="ALL"))
    # Split tall steps so snow does not form vertical curtains between roofs.
    edge = b.add("GeometryNodeInputMeshEdgeVertices")
    jump = (g.out(edge, "Position 1").z - g.out(edge, "Position 2").z).abs()
    grid = g.out(g.node("GeometryNodeDeleteGeometry",
                        {"Geometry": grid, "Selection": jump.gt(depth + cell * 2.5)},
                        domain="EDGE", mode="ALL"))
    boundary = g.out(b.add("GeometryNodeInputMeshEdgeNeighbors"), "Face Count").lt(1.5)
    grid = g.out(g.node("GeometryNodeExtrudeMesh",
                        {"Mesh": grid, "Selection": boundary,
                         "Offset": g.vec(0.0, 0.0, drop),
                         "Offset Scale": 1.0}, mode="EDGES"), "Mesh")
    # Round grid stair steps along the rim without lifting its bottom.
    softened = g.out(g.node("GeometryNodeBlurAttribute",
                            {"Value": g.position(), "Iterations": 3},
                            data_type="FLOAT_VECTOR"))
    pos = g.position()
    rounded = g.vec(softened.x, softened.y, pos.z.min(softened.z))
    grid = g.out(g.node("GeometryNodeSetPosition",
                        {"Geometry": grid, "Position": rounded}))
    grid = g.out(g.node("GeometryNodeSetShadeSmooth", {0: grid}))
    grid = g.out(g.node("GeometryNodeSetMaterial",
                        {"Geometry": grid, "Material": g.out(gin, "Material")}))
    g.feed(gout, "Geometry", grid)
    b.layout()
    return tree


def create_cover(context, targets):
    tree = ensure_node_group(GROUP, build)
    obj = bpy.data.objects.new("GroundFX Snow Cover", bpy.data.meshes.new("Snow Cover"))
    context.scene.collection.objects.link(obj)
    md = obj.modifiers.new("Snow Cover", "NODES")
    md.node_group = tree
    mat = mat_builder.build_material(ELEM_SNOW)
    obj.data.materials.append(mat)
    modifier_io.set_input(md, "Targets", targets)
    modifier_io.set_input(md, "Material", mat)
    return obj


class GFX_OT_snow_cover(bpy.types.Operator):
    """Cover the active collection with a live layer of snow"""
    bl_idname = f"{OP_PREFIX}.snow_cover"
    bl_label = "Snow Cover"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        targets = context.collection
        if targets == context.scene.collection:
            self.report({"WARNING"}, "Activate a child collection in the Outliner first")
            return {"CANCELLED"}
        obj = create_cover(context, targets)
        for other in context.selected_objects:
            other.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {"FINISHED"}


classes = (GFX_OT_snow_cover,)
