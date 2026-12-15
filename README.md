# GroundFX

Deformable **sand, snow and mud** for Blender 5.3. Objects plough through the
ground, the material piles up in front of them, slumps in behind them and
stays where it comes to rest. Fast contact throws it into the air as grains,
clots or powder, and it lands again where physics puts it.

Everything runs as a Geometry Nodes simulation: no Python in the frame loop,
so it plays live in the viewport, bakes like any other simulation and
renders in Cycles.

![A box skids through rippled sand and throws up a sheet of grains](docs/g4_sand_wide_f015.png)

| | |
|---|---|
| ![Snow: trench and bow wave behind a box](docs/g4_snow_hero_f045.png) | ![Mud: squeezed lobes, clots on the object, a puddle in the track](docs/g3_mud_hero.png) |
| ![Sand: a ball hits the ground and throws a crown of sand](docs/g4_sand_impact_f012.png) | ![Snow: powder cloud raised by a moving object](docs/g4_snow_powder_f016.png) |

## Wind

In the GroundFX sidebar, set **Wind > Speed (m/s)** and **Direction** on a
domain. Positive speed blows towards local +X at 0 degrees and +Y at 90.
The direction also aligns surface ripples where available. A new domain
starts in still air. Try 3 m/s across a moving object with **Spray** enabled.

- Wind acts on material already in flight and on the optional dust or
  powder cloud. Light snow follows the air faster than dense mud.
- A stationary bed does not emit particles just because wind is enabled.
  Free old bakes and play from frame one after changing the solver.
- **Snow Cover** has independent **Wind Speed** (m/s) and **Wind Direction**
  controls. It updates immediately. Try 6 to 9 m/s behind a post.
  This estimates accumulation in the lee of obstacles without a time
  simulation or a fixed total snow volume.
- For scenes saved before 0.12, repair the domain nodes or use
  **Update Snow Cover** to load the new inputs.

## Snow Cover

1. Put the meshes and a ground plane into a child collection. Make that
   collection active in the Outliner.
2. In the 3D View sidebar, choose **GroundFX > Snow Cover**.
3. Select the new cover to change **Targets**, **Snow Depth** and
   **Resolution** in the sidebar or modifier. Start at 192 for layout.
   Try 384 to 768 for close views. Keep the cover outside its targets.

The cover follows the highest surface visible from above, even with playback
stopped. Deep snow softens the relief. The grid fits the collection bounds.
The rim is smoothed and resampled against the target. Very thin features
smaller than a cell can disappear. Overhangs do not get a second layer
underneath. Use a Snow domain for tracks and displaced snow.

## Updating close-up scenes

For an older cover, select the cover object and click **Update Snow Cover**
in the GroundFX sidebar. This keeps the target collection, snow depth,
resolution and material. Edge crystals are visible in renders. For a mud
domain, free any bake and click the refresh icon next to **Cling To Colliders**.
Start playback from the first frame. Existing materials are kept, so create
a new mud domain or cover to see the revised shaders.

### Close-up behaviour in 0.12

Mud records the wettest contact and elapsed seconds since each hit on a
rigid collider. Marks extend along projected gravity, with most of the
change in the first second. The coating approximates drainage. It does
not transport liquid between marks or shed drops.

Snow Cover samples four neighbours within one third of the requested
depth (up to 18 mm). When this distance spans a grid cell, a narrow ledge can lose its cover if fewer than two
neighbours have a similar height. The render adds clustered ice grains.
Use a smaller depth on fine structures.

## Material response in 0.9

Drag a collider across a fresh domain, then lift it and keep playing.
The floor of the track records the direction of travel. Loose sand settles
quickly, compressed snow holds its shape and freshly worked mud flows
more easily before regaining strength.

| Solver input | Sand | Snow | Mud |
|---|---:|---:|---:|
| Motion Softening | 0.10 | 0.06 | 0.55 |
| Motion Half Life (seconds) | 0.14 | 0.09 | 0.85 |

Motion Softening sets the maximum reduction of slope resistance. Set it
to zero to disable this effect. Motion Half Life controls how fast the
effect fades at rest. The defaults are artistic approximations. The
height field cannot represent a detached slab or an undercut bank.

For older scenes, save a copy, free the bake and use **Repair Node Setup**
on each domain. Check your settings before rebaking. Existing materials
are retained. Create a fresh domain to compare the new shaders.

## Features

- **Ground solver.** A 2.5D height field over a static base. Removed
  material is pushed into a bow wave, slopes avalanche to the angle of
  repose, and pairwise transfers conserve mass. Compaction removes a configured fraction of displaced volume. Mud has a yield stress: thin mud
  stays on a slope, thick mud flows. Mud, and sand slightly, creeps below
  its angle of repose, so banks and crests sag into soft, rounded walls.
- **Colliders.** Any mesh or a collection of meshes. Rotation and
  deformation count, and fast objects are swept between frames, so they
  leave one continuous trench instead of a row of dents.
- **Flying material.** Sand leaves as a sheet of grains with motion blur,
  snow as crumbs and powder that hangs in the air. Mud tears into clots,
  sagging strings that stretch and snap, and drops of muddy water; each
  piece points along its flight and stretches with its speed, and the
  clots wear the ground's own mud shader. Everything that flies lands
  again with its mass.
- **Dust and powder.** The fine fraction hangs as a volume: a haze over
  sand, and in snow a cloud raised by the moving object itself.
- **Surface detail.** Wind ripples, crumbs and lumps as real geometry,
  loose grains on broken snow, wet sand from below, standing water in mud
  that fills every track, and an optional surround to the horizon. An
  object below the water table pushes the water into waves that run
  through the puddles and calm down again.
- **Materials at true grain size.** Sand with its mineral palette,
  snow with subsurface scattering and glinting crystals, mud wet and glossy.
- **Material sticks to objects.** Sand grains and mud splashes stay on the
  flanks of the collider where it ran through the material.
- **Workflow.** Presets, live sculpting (drag a collider and see the trace
  without pressing Play), bake, settle and freeze to a mesh for stills,
  and a photo setup.

## Requirements

- Blender **5.3** or newer (the dust stage needs the Rasterize Points node).
- Cycles for final renders. Volume bounces of 2 or more under
  *Render Properties > Light Paths* keep dust and powder bright.

## Installation

1. Download
   [groundfx.zip](https://github.com/ed3ntim/groundfx/releases/latest/download/groundfx.zip)
   from the latest [release](https://github.com/ed3ntim/groundfx/releases).
2. In Blender: *Edit > Preferences > Get Extensions*, then in the menu at
   the top right *Install from Disk...*, and pick the ZIP.

## Quick start

1. In the 3D viewport: *Add > GroundFX Ground* and pick sand, snow or mud.
2. Open the sidebar (`N`), tab **GroundFX**.
3. Select an object and add it under **Colliders** (*Mark Selected*, or
   pick it in the *Add* field).
4. Animate the object through the ground and press Play.

Useful settings on the domain panel:

| Setting | What it does |
|---|---|
| Quality | Grid resolution, from Low (64²) to Ultra (512²), with a live cost estimate |
| Domain Size, Material Height | Extent and depth of the material |
| Look | Base colour, roughness, detail, wetness, surface detail, spray and dust |
| Standing Water, Water Level, Waves | Mud only: the water table that fills hollows and tracks, and how strongly objects stir it up (0 keeps it still) |
| Cache | Bake the simulation (save the .blend first for a disk cache) |
| Settle & Freeze | Turn a frame into a static mesh for stills |

## Building from source

```sh
python dev/build.py        # writes dist/groundfx-<version>.zip
```

The ZIP has the layout the Blender extension installer expects.

## Tests

```sh
blender --background --factory-startup --python tests/run_all.py
```

The output ends with `TEST:SUMMARY:<passed>/<total>`.

## Releases

Each release is a tag `v<version>` with the extension ZIP attached. What
changed is in [CHANGELOG.md](CHANGELOG.md).

## License

Copyright 2026 ed3n. Licensed under the
[PolyForm Noncommercial License 1.0.0](LICENSE.md): free for any
noncommercial use, including changes and passing it on with the license
and copyright notice. Commercial use of any kind needs a written agreement
with ed3n, see [COMMERCIAL.md](COMMERCIAL.md). Contact:
contact@ed3n.gallery.
