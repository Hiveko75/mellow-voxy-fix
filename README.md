# Mellow v3.5.1 Fix

Fixes for [Mellow](https://modrinth.com/shader/mellow) 3.5.1 by TheCMK with Voxy on
Minecraft 26.3: the "Uploading texture" / `Close the existing render pass` crash, a
compile error with Water Texture Mode 2, compiler warnings in chat, and translucent LOD
depth reads. Also fixes the flashing sky on Minecraft 26.2 without Voxy.

Not an official Mellow release and not affiliated with TheCMK. The `upstream-3.5.1` branch
holds the unmodified 3.5.1 release, so the diff against it shows every change; each one is also marked
`[voxy-fix]` (fixes) or `[vanilla-finest]` (look changes for the Vanilla Finest modpacks) in the shader files.

Also adds a Hungarian translation of the settings menu (`shaders/lang/hu_HU.lang`).

**What changed and why: [PATCHES.md](PATCHES.md)**

## Checking shaders

**GLSL validation** runs on pushes and pull requests to `main` and from the
Actions menu. It checks each dimension's entry points and their includes
with glslangValidator. It produces no pack or release.

| Profile | Branches exercised |
| --- | --- |
| `iris` | Minecraft 26.4.1, Iris 1.12 |
| `iris-26.2` | Minecraft 26.2, Iris 1.11 without Voxy |
| `voxy` | Minecraft 26.3, Iris 1.11, Voxy terrain and water patches |
| `dh` | Pre-1.21.6 paths with Distant Horizons and Iris 1.11 macros |

Each profile checks defaults, Custom Skyboxes and Cloud Style 0 with Atmosphere Clouds
on and off, both with Water Texture Mode 2. Identical inputs run once.
The lighting compute pass runs with colored lights enabled.

These are individual stage checks with simulated engine inputs.
They do not check unused library files, link shader pairs, reproduce the
full Iris transformation pipeline or verify rendering in Minecraft.
