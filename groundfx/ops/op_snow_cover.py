# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Live, non-simulated accumulation on the upper envelope of a collection."""
import bpy

from ..core import modifier_io
from ..core.constants import ELEM_SNOW, OP_PREFIX
from ..core.materials import mat_builder
from ..core.ng_builder import new_geometry_group
from ..core.ng_expr import make
from ..core.ng_library import ensure_node_group
from ..core.nodegroups import ng_wind
from ..core.nodegroups.ng_surface import snow_grains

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
    ng_wind.interface(b)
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
    # A full-depth cap needs lateral support. Reject narrow shelves
    # such as screw heads under a rail before they bias the blur.
    reach = depth.min(0.055) * 0.33
    count = 0.0
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        origin = xy + g.vec(reach * dx, reach * dy, hi.z + 0.1)
        probe = g.node("GeometryNodeRaycast",
                       {"Target Geometry": target, "Source Position": origin,
                        "Ray Direction": (0.0, 0.0, -1.0), "Ray Length": span.z + 0.2},
                       data_type="FLOAT")
        nearby = (g.out(probe, "Hit Position").z - z).abs().lt(depth * 0.55)
        count = count + nearby * g.out(probe, "Is Hit")
    # Below one cell the probes cannot isolate a separate ledge.
    cell = span.x.max(span.y).max(0.001) / (n - 1.0)
    supported = g.switch(reach.lt(cell), count.gt(1.5), 1.0)
    grid, (hit,) = g.capture(grid, [hit * supported])
    # Normalize at silhouettes so missing rays never pull snow to world zero.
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
    # Static exposure model. Probe upwind above the settling surface.
    # An obstacle shelters its lee, with a wake that decays over distance.
    speed = g.out(gin, ng_wind.SPEED)
    direction = ng_wind.direction(g, g.out(gin, ng_wind.ANGLE))
    fetch = depth * 8.0 + cell * 2.0
    shelter = g.node("GeometryNodeRaycast",
                     {"Target Geometry": target,
                      "Source Position": xy + g.vec(0.0, 0.0, z + depth * 0.65),
                      "Ray Direction": direction * -1.0, "Ray Length": fetch},
                     data_type="FLOAT")
    lee = g.out(shelter, "Is Hit") * (1.0 - g.out(shelter, "Hit Distance") / fetch)
    wake = smooth(lee * hit) / smooth(hit).max(1e-6)
    strength = speed / (speed + 4.0)
    surface = surface + depth * strength * (wake * 1.48 - 0.32) * (1.0 - burial)
    surface = g.switch(speed.gt(0.0), surface, surface.max(z + depth * 0.1))
    grid, (support, bank) = g.capture(grid, [z, (mean - z).max(0.0)])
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
    # Relax only the perimeter. Averaging the full mesh pulls an irregular
    # grid edge inward at corners and leaves the original staircase intact.
    rim = g.out(b.add("GeometryNodeInputMeshVertexNeighbors"), "Face Count").lt(3.5)
    p = g.position()
    line = g.out(g.node("GeometryNodeBlurAttribute",
                        {"Value": p, "Weight": rim, "Iterations": 12},
                        data_type="FLOAT_VECTOR"))
    # Extend the lower lip into the shadow of an overhang. Only the low
    # side of a split needs overlap. Keep the exposed upper cap unchanged.
    inside = g.out(g.node("GeometryNodeBlurAttribute",
                          {"Value": p, "Iterations": 8}, data_type="FLOAT_VECTOR"))
    edge_dir = g.out(g.node("GeometryNodeBlurAttribute",
                            {"Value": p - inside, "Weight": rim, "Iterations": 8},
                            data_type="FLOAT_VECTOR"))
    outward = g.vec(edge_dir.x, edge_dir.y, 0.0).normalize()
    # Relaxation shrinks curved lips. Recover the lost cell only where a
    # downward probe still finds the same surface beyond the relaxed line.
    probe = line + outward * (cell * 1.12)
    seat = g.node("GeometryNodeRaycast",
                  {"Target Geometry": target,
                   "Source Position": g.vec(probe.x, probe.y, hi.z + 0.1),
                   "Ray Direction": (0.0, 0.0, -1.0), "Ray Length": span.z + 0.2},
                  data_type="FLOAT")
    same = (g.out(seat, "Hit Position").z - support).abs().lt(cell * 1.5)
    recover = g.out(seat, "Is Hit") * same * cell * 1.12
    wall = g.node("GeometryNodeRaycast",
                  {"Target Geometry": target, "Source Position": line,
                   "Ray Direction": outward, "Ray Length": cell * 8.0 + depth},
                  data_type="FLOAT")
    into = g.out(wall, "Hit Distance") + cell * 1.5
    reach = g.switch(g.out(wall, "Is Hit"), (bank * 1.8).min(cell * 5.0), into)
    reach = g.switch(bank.gt(cell * 0.05), recover, reach)
    extension = g.out(g.node("GeometryNodeBlurAttribute",
                             {"Value": outward * reach, "Weight": rim, "Iterations": 5},
                             data_type="FLOAT_VECTOR"))
    grid = g.out(g.node("GeometryNodeSetPosition",
                        {"Geometry": grid, "Selection": rim,
                         "Position": line + extension}))
    # Let powder thin out over several cells as it approaches a free
    # edge. Keep banks against walls and the underside seated.
    free = rim * bank.lt(cell * 0.05)
    fringe = g.out(g.node("GeometryNodeBlurAttribute",
                          {"Value": free, "Iterations": (radius * 0.9).clamp(2.0, 16.0)},
                          data_type="FLOAT"))
    erosion = g.out(g.node("ShaderNodeTexNoise",
                           {"Vector": g.position() - lo, "Scale": 21.0, "Detail": 3.0}))
    weight = (fringe * 1.85 + free * 0.19).min(1.0)
    loss = (g.position().z - support).max(0.0) * weight * (0.25 + 0.52 * erosion)
    grid = g.out(g.node("GeometryNodeSetPosition",
                        {"Geometry": grid, "Offset": g.vec(0.0, 0.0, loss * -1.0)}))
    # Resample the actual support after moving the rim. Reject a jump to
    # another level and sink the skirt slightly to avoid a hairline gap.
    q = g.position()
    contact = g.node("GeometryNodeRaycast",
                     {"Target Geometry": target,
                      "Source Position": g.vec(q.x, q.y, hi.z + 0.1),
                      "Ray Direction": (0.0, 0.0, -1.0), "Ray Length": span.z + 0.2},
                     data_type="FLOAT")
    floor = g.out(contact, "Hit Position").z
    valid = g.out(contact, "Is Hit") * (floor - support).abs().lt(cell * 4.0)
    valid = valid * floor.lt(q.z)
    bottom = g.switch(valid, support, floor)
    drop = (bottom - q.z).min(0.0) - depth.min(cell) * 0.35
    grid, (drop,) = g.capture(grid, [drop])
    grid, (foot, thickness) = g.capture(grid, [q.z + drop, drop * -1.0])
    grid = g.store(grid, "gfx_lip", rim * bank.lt(cell * 0.05))
    boundary = g.out(b.add("GeometryNodeInputMeshEdgeNeighbors"), "Face Count").lt(1.5)
    grid = g.out(g.node("GeometryNodeExtrudeMesh",
                        {"Mesh": grid, "Selection": boundary,
                         "Offset": g.vec(0.0, 0.0, drop),
                         "Offset Scale": 1.0}, mode="EDGES"), "Mesh")
    # Round the shoulder but keep the contact ring embedded.
    viewport = g.out(b.add("GeometryNodeIsViewport"))
    level = g.switch(viewport, n.lt(513.0), 0.0)
    grid = g.out(g.node("GeometryNodeSubdivisionSurface",
                        {"Mesh": grid, "Level": level}))
    # Resolve soft drifts after subdivision, without moving the seating
    # ring on steep walls. Tie the field to the collection bounds.
    pos = g.position() - lo
    clump = g.out(g.node("ShaderNodeTexNoise",
                         {"Vector": pos, "Scale": 36.0, "Detail": 3.0,
                          "Roughness": 0.62}))
    cap = g.out(b.add("GeometryNodeInputNormal"), "Normal").z.max(0.0)
    loose = ((clump - 0.29) * 2.4).clamp(0.0, 1.0)
    lift = (loose - 0.5) * cap * depth.min(0.024) * 0.19
    grid = g.out(g.node("GeometryNodeSetPosition",
                        {"Geometry": grid, "Offset": g.vec(0.0, 0.0, lift)}))
    # Round the exposed flank between the fixed foot and the crown.
    t = ((g.position().z - foot) / thickness.max(1e-5)).clamp(0.0, 1.0)
    flank = g.out(b.add("GeometryNodeInputNormal"), "Normal")
    bulge = t * (1.0 - t) * thickness.min(cell * 5.0) * (0.50 + loose * 0.52)
    grid = g.out(g.node("GeometryNodeSetPosition",
                        {"Geometry": grid, "Offset": g.vec(flank.x, flank.y, 0.0)
                         * (bulge * g.attr("gfx_lip"))}))
    grid = g.store(grid, "gfx_dist", (0.18 + loose * 0.51 + g.attr("gfx_lip") * 0.45).min(1.0))
    grid = g.out(g.node("GeometryNodeSetShadeSmooth", {0: grid}))
    grid = g.out(g.node("GeometryNodeSetMaterial",
                        {"Geometry": grid, "Material": g.out(gin, "Material")}))
    # Concentrate crystals along exposed edges. Face-area weighting keeps the
    # expected count bounded even on large architectural collections.
    lip = g.attr("gfx_lip").clamp(0.0, 1.0)
    clusters = ((loose - 0.35) * 1.65).clamp(0.0, 1.0)
    coverage = (lip + (1.0 - cap) * 0.18 + 0.014) * (0.16 + clusters * 2.2)
    area = g.out(b.add("GeometryNodeInputMeshFaceArea"))
    total = g.out(g.node("GeometryNodeAttributeStatistic",
                         {"Geometry": grid, "Attribute": area * coverage},
                         data_type="FLOAT", domain="FACE"), "Sum")
    density = coverage * (145000.0 / total.max(0.01)).min(780000.0)
    grains = snow_grains(g, grid, density, g.out(gin, "Material"),
                         seed=117, r_min=0.00019, r_max=0.00155)
    join = b.add("GeometryNodeJoinGeometry")
    g.feed(join, 0, grid)
    g.feed(join, 0, grains)
    g.feed(gout, "Geometry", g.switch(viewport, g.out(join), grid, kind="GEOMETRY"))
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


def cover_modifier(obj):
    if obj is None:
        return None
    for md in obj.modifiers:
        if md.type == "NODES" and md.node_group:
            name = md.node_group.name
            if name == GROUP or name.startswith(GROUP + ".legacy"):
                return md
    return None


class GFX_OT_refresh_cover(bpy.types.Operator):
    """Update an older snow cover without recreating the object"""
    bl_idname = f"{OP_PREFIX}.refresh_cover"
    bl_label = "Update Snow Cover"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return cover_modifier(context.active_object) is not None

    def execute(self, context):
        md = cover_modifier(context.active_object)
        saved = {key: modifier_io.get_input(md, key)
                 for key in ("Targets", "Resolution", "Snow Depth", "Material",
                             ng_wind.SPEED, ng_wind.ANGLE)}
        md.node_group = ensure_node_group(GROUP, build)
        modifier_io.invalidate(GROUP)
        for key, value in saved.items():
            if value is None and key in (ng_wind.SPEED, ng_wind.ANGLE):
                continue
            modifier_io.set_input(md, key, value, tag=False)
        context.active_object.update_tag()
        return {"FINISHED"}


classes = (GFX_OT_snow_cover, GFX_OT_refresh_cover)
