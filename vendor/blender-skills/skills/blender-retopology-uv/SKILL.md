---
name: blender-retopology-uv
description: Retopology and UVs in Blender 5.3 - auto retopo (Quadriflow, Decimate, planar), deformation edge flow, seams, unwrap (Angle Based, Minimum Stretch, Smart), pixel-margin packing, texel density measure/set, lightmap UV2, UDIMs, mirrored UVs. Use to turn sculpts/scans/AI meshes into game meshes or prep UVs for texturing/baking.
license: MIT
metadata:
  author: blender-agent-skills
  version: "1.2.0"
---

# Retopology & UVs

The execution model is in `blender-core`.

## Retopology
**Automatic** (`scripts/auto_retopo.py -- --objects Sculpt --tris 8000 --method ...`) makes `<name>_low` and leaves the source hidden:
| Method | Use for | Notes |
|---|---|---|
| `quadriflow` | organic props, static characters, scans | clean quads. Voxel-remeshes first so the input is manifold (retries on the source if that fails); UVs are lost (re-unwrap) |
| `decimate` | background props, LODs, AI-generated meshes | keeps UVs/shape, gives triangles. Fast |
| `planar` | hard-surface CAD/boolean results | dissolves flat areas; keeps seams/sharp/material/UV borders |

**Choose per component and supported motion.** Keep the dense form/material/UV source. Rigid gear, skin, fingers, cloth and facial surfaces can need different routes. Follow the project's protected source/reduction and existing-rig rules first.

- Use protected/local reduction to preserve useful source shape, corner UVs, seams and material boundaries. Protect facial silhouettes, digits and bend regions, and add local edges where the project's route permits. Verify deformation and appearance transfer separately.
- An automatic remesh can provide an editable base. Inspect shape loss, inner cavities and intersections. Final edge placement still needs the required movement tests.
- Deliberate retopology places edges for outline and motion. A new mesh with Shrinkwrap (`PROJECT`, target = sculpt), face snapping and a contrasting source can help. Use only tools available in the installed Blender version.
- When the project allows template/correspondence fitting, use an anatomically compatible reusable topology and corresponding landmarks. Preserve required vertex order for morphs. Handle disconnected eyes/teeth separately and exclude inappropriate inner sockets/cavities from fitting. Transfer skin and appearance through verified part/side correspondence. Recheck likeness, weights and morphs after fitting.

### Shape and deformation evidence
- Allocate edges to viewed silhouette, anatomy, expressive features and supported folds. Eye/mouth loops are useful when those surfaces move. A static painted face has different needs. Assess ring placement through the required poses.
- Check outside stretch and inside compression at actual elbow/knee/knuckle pivots, thumb opposition and grip. Test wrist/forearm twist and shoulder/clavicle motion together. Inspect straight, intermediate and maximum supported poses for volume loss, inversion, creases and contact.
- Avoid poles or skinny elements where they visibly harm interpolation. Inspect the resulting triangulation. Quads help authoring/subdivision, while triangles can be valid in visible moving regions. Judge the viewed result and deformation.
- Compare reference, dense source, low and exported rest in aligned neutral and textured views. Mark anatomical landmarks independently of hats or mesh names. Test actual engine skinning, weights, normals, morphs and representative motion on the exact export. Verify correctives in engine.
- Use the project's component/LOD budgets and camera/pixel scale. Spend geometry where it changes the viewed shape or movement, and establish readiness from the required evidence.

### Preserve appearance when UVs change
Keep valid native UVs where possible. Any replacement unwrap requires explicit source-to-destination transfer/rebake of every used channel, including alpha/emission and tangent-space normals for the new tangent basis, or stop. Keeping old images on newly packed UVs changes their placement. Restrict transfer at touching/layered parts, lips, fingers and cavities. Inspect unlit colour, a correspondence diagnostic and lit shading with the target filtering/resolution. Verify pigment placement alongside packing/coverage.

## UVs
1. **Seams**: place them with the design and bake in mind, such as under arms, inside legs and on the less visible side of cylinders. Split UVs at hard-normal boundaries when the tangent-normal bake needs independent padding. Smooth regions may also have UV seams. `scripts/uv_pack.py --seams-from-sharp 60` offers one starting option. Verify the actual bake/export shading.
2. **Unwrap**: `--method seams` (Angle Based with marked seams), `--method min_stretch` (SLIM, 4.3+, least distortion on organics), `--method smart` (hard-surface/auto, `--angle 66`).
3. **Straighten** rectangular islands (Follow Active Quads, live only) so trims and pixel grids line up.
4. **Average island scale + pack** with margin in pixels: 2k → 8 px, 4k → 16 px, mobile 1k → 4 px. `--shape CONCAVE` gives the tightest pack (slow headless). The default `AABB` is instant.
5. **Texel density** (`scripts/texel_density.py --res 2048`): measure local stretch and feature footprints at the intended camera, resolution and sampler. Set with `--set <px/m>` if useful. Resolve packing against the project's atlas/texture contract and inspect small pupils, fingers and material borders locally.
6. QA: `blender-asset-qa` reports zero-area UV faces and overlap %.

### Density evidence
Choose density from the approved style, camera, render resolution and smallest visible feature. Faces, eyes, hands and broad hidden surfaces can need different allocations. Measure local anisotropy/stretch and the actual sampled feature footprint with padding/filtering, then inspect the engine result. A universal px/m target or ratio between assets cannot establish quality.

## Special cases
- **Mirrored/stacked UVs** save space but break unique bakes. Move the duplicate islands exactly +1 U (outside 0–1) during baking, then move them back. Their normal maps must be mirror-safe (tangent space handles it in engines with MikkTSpace).
- **Lightmap UV2** (`--lightmap`, gives `UVMap_Lightmap`): no overlaps, every island inside 0–1, generous margin. Unreal/Unity can generate their own; ship one only if the engine pipeline wants it. Keep UV0 active for texturing.
- **UDIMs** (film/hero): islands in tiles 1001+ (U offset 1 per tile). Texture node image `source="TILED"`. Game engines mostly don't support UDIMs.
- **Trim sheets**: unwrap the strips, then scale/move the islands onto the trim rows (V positions from the trim layout). Islands may exceed 0–1 in U for tiling.
- **Roblox**: exactly one UV set, all inside 0–1. Overlaps are allowed.

## Gotchas
- 5.0+: UV selection is shared across UV maps (`.uv_select_*` attributes). Old `BMLoopUV.select` code fails.
- `uv.*` operators run in Edit Mode and act on selected faces. Select everything first (scripts handle this).
- Headless `uv.pack_islands` with `CONCAVE`/`CONVEX` + rotation can take 2–25 s even on tiny meshes. Use `AABB` while iterating.
- Unwrap warning "failed to solve island": the island has no seams (closed shape). Add seams.
- Apply scale before measuring texel density, or the density reads wrong (the scripts use world space and already account for scale).
