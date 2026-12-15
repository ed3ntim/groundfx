# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Material clinging to a collider's flanks (gen 3).

The height-field solver cannot put anything on a vertical face, yet a box
dragged through sand comes out dusted along its lower edge and one dragged
through mud comes out spattered. This group adds exactly that, as real
geometry, on a separate *coat object* (one per collider).

Why a separate object: the domain reads the collider's geometry, the coat
reads the domain's surface. On the collider itself that would be a
dependency cycle; on a third object it is a chain.

How it works:

1. Points are scattered once over the collider in its *local* space and
   kept as simulation state, so they ride along rigidly whatever the object
   does. (Deforming colliders are not followed.)
2. Every frame each point looks at the ground just outside its face
   (a ray dropped a little way out along the face normal):

   * if the ground there is at or above the point, the point is **buried**
     and picks material up;
   * while the object moves, points a little above the ground are
     **splashed**, with a per-point reach so the coat thins out upward
     instead of ending in a line.

   A point that is hit stays hit, if its own random number is below the
   element's cling. Sand keeps a dusting, mud nearly everything.
3. Hit points become small lumps lying flat on the face: grains for sand,
   blots for mud, wearing the domain's own material.

The coat object must stay at the world origin with no rotation or scale;
it draws its geometry in world space.
"""
from __future__ import annotations

from ..ng_builder import new_geometry_group
from ..ng_expr import make, V
from ..ng_zones import make_simulation_zone
from ..constants import (
    NG_COAT, ELEM_SAND, ELEM_MUD, ATTR_DIST, ATTR_DAMP, ATTR_GEO, ATTR_SHORE,
)

IN_COLLIDER = "Collider"
IN_DOMAIN = "Domain"
IN_MATERIAL = "Material"
IN_DENSITY = "Density"
IN_SPLASH = "Splash Height"
IN_CLING = "Cling"
IN_REACH = "Reach"
OUT_GEOMETRY = "Geometry"

_CONTACT = 0.003      # metres: ground this close above/below counts as buried
_MOVING = 0.0003      # metres per frame that count as motion
_RAY_UP = 2.0

# Per-element authored look: lump radius range (metres), size power law,
# flatness on the face, icosphere level, surface break-up, default density
# (points per square metre of collider), splash height, cling.
PROFILES = {
    ELEM_SAND: dict(r_min=0.0003, r_max=0.0009, power=3.0, flat=0.6, ico=1,
                    rough=1.2, density=2000000.0, splash=0.04, cling=0.6,
                    damp=0.15, shore=0.0, run=1.0),
    # mud blots run down the face: longer than wide, ragged, mostly small
    ELEM_MUD: dict(r_min=0.00028, r_max=0.0042, power=5.0, flat=0.075, ico=3,
                   rough=0.24, density=220000.0, splash=0.09, cling=0.85,
                   damp=1.0, shore=0.7, run=2.6),
}


def group_name(element: str) -> str:
    return f"{NG_COAT}_{element.title()}"


def defaults(element: str) -> dict:
    return PROFILES[element]


def _interface(b, prof):
    b.input(IN_COLLIDER, "NodeSocketObject")
    b.input(IN_DOMAIN, "NodeSocketObject")
    b.input(IN_MATERIAL, "NodeSocketMaterial")
    b.input(IN_DENSITY, "NodeSocketFloat", default=prof["density"], min=0.0,
            description="Candidate points per square metre of the collider")
    b.input(IN_SPLASH, "NodeSocketFloat", default=prof["splash"], min=0.0,
            max=1.0, subtype="DISTANCE",
            description="How far above the ground a moving object is spattered")
    b.input(IN_CLING, "NodeSocketFloat", default=prof["cling"], min=0.0,
            max=1.0, description="Share of touched points that keep material")
    b.input(IN_REACH, "NodeSocketFloat", default=0.012, min=0.0,
            subtype="DISTANCE",
            description="How far outside a face the ground is sampled")
    b.output(OUT_GEOMETRY, "NodeSocketGeometry")


def _silt(g):
    return g.attr("gfx_wetline").pow(2.0) * 0.00155


def _satellites(g, points):
    """Split larger impacts into a main blot, lobes and fine spatter."""
    seed = g.attr("gfx_seed")
    radius = g.attr("gfx_rad")
    # Silt broadens a film but must not generate secondary impacts.
    impact = radius - _silt(g)
    amount = 1.0 + impact.gt(0.0014) * g.random(41, 2.0, 6.0, seed).floor()
    dup = g.node("GeometryNodeDuplicateElements", {"Geometry": points, "Amount": amount},
                 domain="POINT")
    part = g.out(dup, "Duplicate Index")
    pts = g.store(g.out(dup, "Geometry"), "gfx_part", part)
    child = g.attr("gfx_part")
    key = seed * 8.0 + child
    small = child.gt(0.5)
    normal = g.attr("gfx_nw", "FLOAT_VECTOR")
    v = g.vec(*(g.random(k, -1.0, 1.0, key) for k in (42, 43, 44)))
    tangent = (v - normal * v.dot(normal)).normalize()
    spread = g.random(45, 0.78, 3.6, key)
    ratio = g.switch(small, 1.0, g.random(46, 0.09, 0.48, key) / spread.max(1.0))
    offset = tangent * (small * spread * radius) - normal * (radius * 0.0375 * (1.0 - ratio))
    pts = g.out(g.node("GeometryNodeSetPosition", {"Geometry": pts, "Offset": offset}))
    pts = g.store(pts, "gfx_rad", radius * ratio)
    return g.store(pts, "gfx_seed", key)


def _smears(g, mesh):
    """Vary impact azimuth, run length, asymmetric lobes and rim by stable ID."""
    seed = g.attr("gfx_seed")
    rad = g.attr("gfx_rad")
    normal = g.attr("gfx_nw", "FLOAT_VECTOR").normalize()
    center = g.attr("gfx_center", "FLOAT_VECTOR")
    unit = g.attr("gfx_unit", "FLOAT_VECTOR")
    delta = g.position() - center
    flat = delta - normal * delta.dot(normal)
    # Large impacts can run, while small satellites bead or fan out.
    run = g.random(51, 0.0, 1.0, seed).pow(1.7) * (rad / 0.002).min(1.0)
    # Visually arrest flow as the water drains. Gravity has no
    # tangential component on horizontal surfaces.
    age = g.attr("gfx_age")
    wet = g.attr("gfx_wetline")
    run = run * (0.18 + 0.82 * age / (age + 0.24)) * (1.0 - normal.z.abs())
    angle = g.random(52, -2.9, 2.9, seed) * (1.0 - run * 0.92)
    noise = g.out(g.node("ShaderNodeTexNoise",
                         {"Vector": g.vec(unit.x, unit.y, 0.0) * 1.6 + g.vec(seed.fmod(217.0), 0.0, 0.0),
                          "Scale": 1.0, "Detail": 2.0}))
    # Rounded, unequal fingers. Use the same footprint on the two sides
    # of the film so the outline does not fold back through itself.
    polar = g.vec(unit.x, unit.y, 0.0).normalize()
    flow_noise = g.out(g.node("ShaderNodeTexNoise",
                              {"Vector": polar * 1.18 + g.vec(0.0, seed.fmod(509.0), 0.0),
                               "Scale": 1.0, "Detail": 1.0}))
    ridges = ((flow_noise - 0.38) * 2.8).clamp(0.0, 1.0)
    fingers = ridges.pow(2.0) * g.random(55, 0.28, 1.15, seed) * (1.0 - run)
    width = 0.89 + (noise - 0.5) * 0.84 + fingers
    # Flatten the footprint across the incoming direction, then rotate
    # the whole mark. Rotating a circular outline alone changes little.
    side = g.vmath("CROSS_PRODUCT", normal, g.vec(0.0, 0.0, -1.0)).normalize()
    projected = flat - side * (flat.dot(side) * g.random(56, 0.0, 0.48, seed))
    axis = g.out(g.node("ShaderNodeVectorRotate",
                        {"Vector": projected, "Axis": normal, "Angle": angle},
                        rotation_type="AXIS_ANGLE"), "Vector")
    down = g.vec(0.0, 0.0, -1.0)
    fall = (down - normal * down.dot(normal)).normalize()
    along = axis.dot(fall)
    tail = (along / rad.max(1e-6)).max(0.0)
    outline = axis * (width * (1.0 - tail * run * 0.68))
    outline = outline + fall * (rad * run * (tail * tail * 4.8 + tail * 0.65))
    # Spread the liquid fraction farther than the sediment core.
    halo = 1.0 - unit.z.abs()
    spread = 1.0 + halo * (0.42 + wet * 0.61) + wet * 0.32
    outline = outline * spread + fall * (rad * wet * 0.65)
    # Thin sheet at the outside, pooled bead below a run. Keep both
    # sides of the mesh in contact with the collider.
    rim = (1.0 - unit.z.abs()).pow(2.0)
    pool = (tail * run).pow(2.0)
    relief = delta.dot(normal) * (0.78 + noise * 0.42 + pool * 0.85)
    relief = relief * (1.0 + 0.65 * unit.z.abs()) * (1.0 - halo * 0.18) - rad * (0.033 * rim)
    mesh = g.store(mesh, "gfx_body", unit.z.abs())
    mesh = g.out(g.node("GeometryNodeSetPosition",
                        {"Geometry": mesh, "Position": center + outline + normal * relief}))
    return g.store(mesh, "gfx_film", 1.0)


def build(name: str = NG_COAT, element: str = ELEM_SAND):
    prof = PROFILES[element]
    tree = new_geometry_group(name)
    b, g = make(tree)
    _interface(b, prof)
    gin, gout = b.group_io()

    def I(key):  # noqa: E743
        return g.out(gin, key)

    coll = g.node("GeometryNodeObjectInfo", {"Object": I(IN_COLLIDER)},
                  transform_space="ORIGINAL")
    xform = g.out(coll, "Transform")
    dom = g.node("GeometryNodeObjectInfo", {"Object": I(IN_DOMAIN)},
                 transform_space="RELATIVE")
    ground = g.out(g.node("GeometryNodeRealizeInstances",
                          {"Geometry": g.out(dom, "Geometry")}), 0)

    def to_world(p):
        return g.out(g.node("FunctionNodeTransformPoint",
                            {"Vector": p, "Transform": xform}), 0)

    def dir_world(d):
        return g.out(g.node("FunctionNodeTransformDirection",
                            {"Direction": d, "Transform": xform}), 0).normalize()

    # ---- candidate points, once, in collider space ---------------------------
    # a thinner set in the viewport keeps playback light
    viewport = g.out(b.add("GeometryNodeIsViewport"), 0)
    density = I(IN_DENSITY) * g.switch(viewport, 1.0, 0.15)
    dist_node = g.node("GeometryNodeDistributePointsOnFaces",
                       {"Mesh": g.out(coll, "Geometry"),
                        "Density": density, "Seed": 11},
                       distribute_method="RANDOM")
    pts = g.out(dist_node, "Points")
    pts = g.store(pts, "gfx_n", g.out(dist_node, "Normal"), kind="FLOAT_VECTOR")
    ident = g.index()
    if element == ELEM_MUD:
        pts = g.store(pts, "gfx_seed", ident)
    pts = g.store(pts, "gfx_r", g.random(31, 0.0, 1.0, ident))
    pts = g.store(pts, "gfx_r2", g.random(32, 0.0, 1.0, ident))
    pts = g.store(pts, "gfx_stuck", 0.0)
    pts = g.store(pts, "gfx_pw", to_world(g.position()), kind="FLOAT_VECTOR")

    # ---- per frame: buried or splashed ------------------------------------------
    sim = make_simulation_zone(b, [])
    g.feed(sim.input, "Geometry", pts)
    geo = V(g, sim.input.outputs["Geometry"])
    pw = to_world(g.position())
    nw = dir_world(g.attr("gfx_n", "FLOAT_VECTOR"))
    out_xy = g.vec(nw.x, nw.y, 0.0).normalize()
    sample = pw + out_xy * I(IN_REACH)
    ray = g.node("GeometryNodeRaycast",
                 {"Target Geometry": ground,
                  "Source Position": g.vec(sample.x, sample.y, pw.z + _RAY_UP),
                  "Ray Direction": (0.0, 0.0, -1.0), "Ray Length": 20.0},
                 data_type="FLOAT")
    hit = g.out(ray, "Is Hit")
    above = pw.z - g.out(ray, "Hit Position").z
    moved = (pw - g.attr("gfx_pw", "FLOAT_VECTOR")).length().gt(_MOVING)
    r = g.attr("gfx_r")
    buried = above.lt(_CONTACT)
    splashed = g.math("MULTIPLY", moved, above.lt(I(IN_SPLASH) * r * r * r))
    keeps = g.attr("gfx_r2").lt(I(IN_CLING))
    got = g.math("MULTIPLY", g.math("MULTIPLY", buried.max(splashed), hit), keeps)
    if element == ELEM_MUD:
        # Fine spray from the meniscus fills in the gaps below large
        # splashes, with reach independent of their random height.
        mist = above.lt(I(IN_SPLASH) * 0.29 * g.random(72, 0.0, 1.0, ident))
        got = got.max(mist * moved * hit * keeps)
        # A wet contact band picks up a continuous layer of fine silt.
        got = got.max(above.lt(I(IN_SPLASH) * 0.15) * moved * hit * keeps)
        # Remember the highest wetting front even after the ground recedes.
        wet = (1.0 - above / 0.032).clamp(0.0, 1.0) * hit * keeps
        geo = g.store(geo, "gfx_wetline", g.attr("gfx_wetline").max(wet))
        dt = g.out(sim.input, "Delta Time")
        age = g.attr("gfx_age") + dt * g.attr("gfx_stuck")
        geo = g.store(geo, "gfx_age", age.clamp(0.0, 2.0))
    geo, caps = g.capture(geo, [got, pw])
    geo = g.store(geo, "gfx_stuck", g.attr("gfx_stuck").max(caps[0]))
    geo = g.store(geo, "gfx_pw", caps[1], kind="FLOAT_VECTOR")
    g.feed(sim.output, "Geometry", geo)
    geo = V(g, sim.output.outputs["Geometry"])

    # ---- lumps on the points that were hit -----------------------------------------
    hit_pts = g.out(g.node("GeometryNodeDeleteGeometry",
                           {"Geometry": geo,
                            "Selection": g.attr("gfx_stuck").lt(0.5)},
                           domain="POINT"), 0)
    nw2 = dir_world(g.attr("gfx_n", "FLOAT_VECTOR"))
    t = g.attr("gfx_r")
    # sizes from an independent draw, so the high splashes are not all tiny
    seed = g.attr("gfx_seed") if element == ELEM_MUD else g.index()
    s = g.random(33, 0.0, 1.0, seed)
    radius = prof["r_min"] + (prof["r_max"] - prof["r_min"]) * s.pow(prof["power"])
    if element == ELEM_MUD:
        radius = radius + _silt(g)
    placed = g.out(g.node("GeometryNodeSetPosition",
                          {"Geometry": hit_pts,
                           "Position": to_world(g.position())
                           + nw2 * (radius * prof["flat"] * 0.5)}), 0)
    placed = g.store(placed, "gfx_nw", nw2, kind="FLOAT_VECTOR")
    placed = g.store(placed, "gfx_rad", radius)
    if element == ELEM_MUD:
        placed = _satellites(g, placed)
    rot = g.out(g.node("FunctionNodeAlignRotationToVector",
                       {"Vector": g.attr("gfx_nw", "FLOAT_VECTOR")},
                       axis="Z"), 0)
    # then turn the lump about the face normal until its long axis hangs down
    rot = g.out(g.node("FunctionNodeAlignRotationToVector",
                       {"Rotation": rot, "Vector": (0.0, 0.0, -1.0)},
                       axis="Y", pivot_axis="Z"), 0)
    rad = g.attr("gfx_rad")
    level = g.switch(viewport, 3.0, 2.0) if element == ELEM_MUD else prof["ico"]
    ico = g.node("GeometryNodeMeshIcoSphere",
                 {"Radius": 1.0, "Subdivisions": level})
    shape = g.out(ico, "Mesh")
    if element == ELEM_MUD:
        # Keep a spherical parameterisation on the prototype for shaping
        # each realised impact independently, in its own local frame.
        shape = g.store(shape, "gfx_unit", g.position(), kind="FLOAT_VECTOR")
        scale = g.vec(rad, rad, rad * prof["flat"])
        placed = g.store(placed, "gfx_center", g.position(), kind="FLOAT_VECTOR")
    else:
        scale = g.vec(rad * (0.7 + t * 0.5),
                      rad * (0.8 + g.random(34, 0.0, 1.0, seed) * prof["run"]),
                      rad * prof["flat"])
    iop = g.node("GeometryNodeInstanceOnPoints",
                 {"Points": placed, "Instance": shape,
                  "Rotation": rot, "Scale": scale})
    inst = g.store(g.out(iop, 0), "gfx_rad", rad, domain="INSTANCE")
    mesh = g.out(g.node("GeometryNodeRealizeInstances", {"Geometry": inst}), 0)
    if element == ELEM_MUD:
        mesh = _smears(g, mesh)
    else:
        lump = g.out(g.node("ShaderNodeTexNoise",
                            {"Vector": g.position(),
                             "Scale": 0.35 / prof["r_max"], "Detail": 2.0}), 0) - 0.5
        nrm = g.out(b.add("GeometryNodeInputNormal"), "Normal")
        mesh = g.out(g.node("GeometryNodeSetPosition",
                            {"Geometry": mesh,
                             "Offset": nrm * (lump * g.attr("gfx_rad")
                                              * prof["rough"])}), 0)
    mesh = g.out(g.node("GeometryNodeSetShadeSmooth", {0: mesh}), 0)
    mesh = g.store(mesh, ATTR_DIST, 1.0)
    mesh = g.store(mesh, ATTR_GEO, 1.0)
    mesh = g.store(mesh, ATTR_DAMP, prof["damp"])
    mesh = g.store(mesh, ATTR_SHORE, prof["shore"])
    mesh = g.out(g.node("GeometryNodeSetMaterial",
                        {"Geometry": mesh, "Material": I(IN_MATERIAL)}), 0)
    g.feed(gout, OUT_GEOMETRY, mesh)
    b.layout()
    return tree
