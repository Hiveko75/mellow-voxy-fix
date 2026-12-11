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
