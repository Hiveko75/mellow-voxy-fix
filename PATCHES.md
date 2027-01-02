# Mellow v3.5.1 Fix — Voxy fixes for Mellow 3.5.1 (MC 26.2 / 26.3)

A fix proposal for [Mellow](https://modrinth.com/shader/mellow) by TheCMK, built on the
Mellow v3.5.1 Modrinth release (11 December 2026; the fixes were first made on 3.5). It fixes the crash and rendering problems with Voxy on
Minecraft 26.3. This is not an official Mellow release and is not affiliated with or
endorsed by TheCMK; the original license files are kept unchanged.

- The first commit is the unmodified 3.5 release; the `upstream-3.5.1` branch adds the unmodified 3.5.1
  release on top of it, and `main` merges our changes into that. `git diff upstream-3.5.1 main` shows
  exactly what changed.
- Every change is marked `[voxy-fix]` in the shader files.
- The changes were made on the Modrinth release (optimized files), not on the
  [Codeberg source](https://codeberg.org/TheCMK/mellow-shader); upstream would need to
  apply them there.

The fixes were tested in game on Mellow 3.5 with Minecraft 26.3, Fabric, Iris 1.11.7, Sodium 0.9.3-beta.1,
Voxy 0.2.20-beta and an NVIDIA RTX 5090 (driver 621.24): no crash, Voxy LODs render
with shading, translucent LOD water and glass work, and no compiler output in chat.
Change 5 was found on Minecraft 26.2 (Iris 1.11.2, Sodium 0.9.1, Voxy 0.2.19-beta) and applies on
every version (on 26.3 the buffer is already cleared, so nothing changes there).
An earlier 26.2 Voxy depth fix (made for Iris 1.11.4) was removed: with Iris 1.11.2, which the 26.2
pack uses, Voxy works with the unchanged code.

Moving to 3.5.1 (not yet tested in game): every change below was carried over unchanged. A comparison of
the preprocessed programs (Overworld, Nether and End; the Voxy programs; Iris 1.11.x and 1.12.x paths) shows
the same differences against 3.5.1 as against 3.5. Mellow 3.5.1 lists "Voxy for 26.3 and 26.2 is broken"
as a known issue; whether that is the crash fixed here has to be checked in game.

## Changes

1. **Crash when enabling Mellow with Voxy** — `program/voxy.json`,
   `voxy_terrain.glsl`, `voxy_water.glsl`.
   `colortex8` is mapped to `minecraft:textures/environment/clouds.png` and was listed
   in the Voxy samplers. Iris loads `minecraft:` textures lazily, so Voxy's first bind
   uploaded it while Sodium's terrain render pass was open, which 26.3 forbids:
   `IllegalStateException: Close the existing render pass before performing
   additional commands` ("Uploading texture"). `colortex8` is no longer bound for Voxy,
   and the blocky-cloud function returns no clouds in the Voxy pass. Side effect: with
   Cloud Style = Blocky, clouds are not drawn in LOD reflections/fog.

2. **Compile error with Water Texture Mode 2** — `voxy_water.glsl`.
   The Voxy translucent shader used an undefined `TweakedLM`
   (`error C1503: undefined variable "TweakedLM"`), so Voxy fell back to its unshaded
   pipeline. Now matches `gbuffers_water`: plain water colour, lit once by
   `tweak_lightmap`.

3. **`"texcoord" might be used before being initialized`** — `voxy_terrain.glsl`,
   `voxy_water.glsl`.
   `dCoordx`/`dCoordy` were global initializers taking `dFdx(texcoord)` before Voxy
   sets `texcoord`; NVIDIA warns and Voxy posts compiler output to chat. They are now
   zero gradients: Voxy exits helper invocations before the patch runs, so derivatives
   there aren't valid anyway.

4. **Translucent Voxy pass depth reads** — `voxy_water.glsl`, `deferred1.fsh`.
   - `dhDepthTex0` now maps to `vxDepthTexOpaque` instead of `vxDepthTexTrans`, which
     is the depth attachment of the pass being drawn (a GPU feedback loop).
   - Inside the Voxy pass, `depthtex1` is redirected to `depthtex0` and `USE_LQ_DEPTH`
     (gaux2) is disabled: Voxy draws at the end of Sodium's cutout pass, before Iris
     copies `depthtex1` and before `deferred` writes gaux2, so both held last frame's
     data.
   - The LOD-translucent overlay test in `deferred1` is relaxed from `depthtex1 >= 1`
     to `>= 0.99999`, so the reverse-Z far plane still counts as sky after Iris inverts
     it.

5. **Flashing sky without Voxy on Minecraft 26.2** — new `prepare` program (`program/prepare.vsh`,
   `program/prepare.fsh` and the `world*/prepare.*` includes).
   Mellow draws its sky in `deferred1` on top of what the sky programs left in `colortex0` (the
   vanilla sun and moon). On 26.2 with Iris 1.11.2 and Voxy switched off, `colortex0` still held the
   previous frame's picture every other frame, although the pack asks for it to be cleared
   (`colortex0Clear = true`). The sky, stars, sun and moon were then added twice on those frames, so
   the whole sky flashed, most visibly at night. Found with debug views: the sky mask, the sky
   colour and the stars on their own were steady, only `colortex0` before `deferred1` alternated
   (the sun's glow doubled, and a moon drawn without blending showed as a darker square in the
   bright frames). A full-screen `prepare` pass, which Iris runs after the shadow pass and before the
   sky, now writes 0 to `colortex0`. Confirmed in game on 26.2 (Iris 1.11.2, Sodium 0.9.1, Voxy
   0.2.19 installed but off): the flashing is gone. It costs one cheap full-screen pass and changes
   nothing where the buffer was already cleared.

## Look changes for Vanilla Finest

Not fixes; marked `[vanilla-finest]` in the shader files.

- **End sky without the black void below the horizon** — `global/atmosphere/sky.glsl` and its copies in
  `deferred1.fsh`, `gbuffers_water.fsh`, `dh_water.fsh`, `voxy_water.glsl`. Mellow's End sky is a dark
  purple (colour scheme 1: 0.15, 0.10, 0.20, about `#261A33`, from the End sky settings) with the End
  lights above it, and darkened to black below 0.2 under the horizon ("Void at the bottom"). That
  darkening is left out, so the lower half has the same purple as the top.
- **End fog leaves the sky alone** — `global/atmosphere/fog.glsl` and its copies in `deferred1.fsh`,
  `gbuffers_water.fsh`, `dh_water.fsh`, `voxy_water.glsl`. The End fog darkens everything below height 30 (+10)
  towards the void; for the sky it took the direction below the horizon as a low height and painted the lower
  half black, also over a custom skybox (Skyboxify's End sky with Custom Skyboxes on). Sky pixels (depth 1) now
  keep their colour; blocks below the islands still fade into the void as before.
- **Custom Skyboxes together with Mellow's own sky** — `gbuffers_skytextured.fsh`, `deferred1.fsh`, the water
  programs (`gbuffers_water.fsh`, `dh_water.fsh`, `voxy_water.glsl`, `voxy.json`), `global/atmosphere/fog.glsl`,
  `shaders.properties`, `lang/en_US.lang`. With the option on, Mellow drew no sky of its own in any dimension, so
  the Overworld showed a flat brown sky when the resource packs only have an End skybox. A shader can't ask
  whether a pack has a skybox, but it can see where one is drawn: every sky layer that isn't the sun or the moon
  (render stage) also writes into a new buffer, `colortex10`, how much of the picture behind it stays visible.
  The value comes from the layer's blend mode (`blendFunc`: alpha, add, screen, multiply… are all
  "new = layer + old × kept") and is multiplied up over the layers (`blend.gbuffers_skytextured.colortex10`);
  the buffer is cleared to 1. `deferred1` then draws "layers + own sky × kept": where no skybox is drawn the sky,
  stars, clouds, aurora and border fog are the same as with the option off, behind an opaque skybox nothing of
  them is left, and see-through or additive layers (a star layer over the sky) blend with Mellow's sky. The sun
  and the moon keep their normal brightness (Skybox Brightness only applies to the skybox layers) and, with
  Round Sun on, the round ones are drawn in front of the skybox too. Not in the Nether (upstream never has the
  option there).
- **End fog follows the skybox** — `get_end_fog` in `global/atmosphere/fog.glsl` and its copies. The fade to
  black below the islands is scaled by the same `colortex10` value: none where a skybox shows below the islands
  instead of a void, the normal fade where no skybox is drawn.
- **End Veil** — `global/atmosphere/end_veil.glsl` (new), `gbuffers_skytextured.vsh` and `.fsh`, `img/end_veil_stars.png`
  (new), `shaders.properties`, `lib/settings.glsl`, the six `lang` files. With Custom Skyboxes on and no resource pack
  that brings an End sky, the game's own End sky texture was drawn as the skybox, which looks like static. The new
  option **End Veil** (Sky settings, on by default) draws the End sky of the mod Atmosphere Tweaks there instead, with
  or without the mod: the same shader code, with its star tables read from a small picture. It needs Custom Skyboxes
  and follows Skybox Brightness; Mellow's exposure and tone mapping apply to it as to any skybox. The End flash is
  part of this sky, so the game's flash picture is left out. The programs know the flash by the distance of its
  corners, and the End sky by that distance and by its texture, which the game repeats 16 times across each side.
  Skyboxes that a resource pack brings through Skyboxify or Nuit have the same size but show their picture only once,
  so they are drawn as before. The first release looked for the dark grey the game tints its End sky with instead.
  Iris does not pass that colour on in 1.21.11 and newer, so End Veil did not show there. A pack that replaces the
  game's own End sky texture (`end_sky.png`) only shows it with the option off.
- **Glowing Blocks Brightness** — `gbuffers_terrain.vsh` and `.fsh`, `voxy_terrain.glsl`, `lib/settings.glsl`,
  `shaders.properties`, the six `lang` files. Mellow drew a sea lantern or a lamp no brighter than a well-lit wall, so
  its bloom could hardly be seen even at full strength (checked by running Mellow's bloom passes on a 4K screenshot).
  The new slider **Glowing Blocks Brightness** (Bloom Settings, 4.0 by default, 1.0 as in the original Mellow) adds
  light to the bright parts of a block's texture, in proportion to the block's own light level, which Iris passes in
  `at_midBlock.w`. An unlit lamp has level 0 and gets no added light. Only with Bloom on. In Voxy's distant terrain the
  block's own level is not known; there it applies to the blocks of Mellow's coloured light groups, by the light that
  falls on them. For that, `block.properties` now lists only the states of these blocks that give light, as it did for
  redstone ore. Coloured lights do not change: they already left out blocks without light. `composite7.fsh` keeps the
  share of bloom at 1 or below. This changes only pixels whose share was above 1. At the default Bloom Strength that
  takes very bright light over a large area, at a high one much less, and a little less again in rain. Not covered:
  translucent blocks such as nether portals, block entities, held items, mobs, and Distant Horizons terrain. Not
  checked in game.
- **Purple End lights** — `lib/light_colors.glsl` (since 3.5.1; it was `lib/colors.glsl`) and its copies in `deferred1.fsh`, `gbuffers_water.fsh`,
  `dh_water.fsh`, `voxy_water.glsl`. The two moving End lights were green (0.0, 0.45, 0.25) and orange
  (0.45, 0.3, 0.1), which mixed into rainbow-like bands. They are now two close shades of violet,
  (0.42, 0.22, 0.75) and (0.38, 0.26, 0.72), the hue of Complementary's End beams (its beam colour is the cube
  of its End light colour 0.68, 0.51, 1.07). Changed in colour schemes Default, Vanilla+, Choc v7, Winter and
  Choc v9; Visually Vibrant already had its own purple and magenta and is unchanged. These are only the
  defaults: the End colour sliders ("Aurora 1 / 2") still shift them.
- **Underground sky darkening with Custom Skyboxes** — `deferred1.fsh`. Mellow 3.5.1 darkens the sky, stars,
  clouds and aurora when the player is underground in the Overworld (Underground Sky Darkening). The sky colour
  is darkened in the shared sky code, so it already worked with our Custom Skyboxes path; stars, clouds and
  aurora are now darkened there too, the same way as without Custom Skyboxes. Skybox layers from resource
  packs are not darkened (upstream does not darken them either).
- **Atmosphere cloud look for vanilla clouds** — `program/gbuffers_clouds.vsh` and `.fsh`, `shaders.properties`, the
  six `lang` files, `LICENSE-Fluffy-Fancy-Clouds.txt`. With Cloud Style "Vanilla", the game's clouds now get the look
  of the Atmosphere resource pack (its `core/clouds.vsh`, `clouds.fsh`, `include/fluffy_soft_edges.glsl`
  and `include/atmosphere_cloud_light.glsl`, same constants): side walls shaded from the bottom colour up to the top
  colour, half face colour and half cloud colour, half the fog colour mixed in, a lighter top and a bluish
  underside that depend on the camera's height, side walls that fade when seen edge-on, a linear fade to the cloud
  distance, and the pack's sun and moon light (warm glow and square core in front of the sun, moon phase brightness,
  less light in rain). Its colour steps come from Fluffy Fancy Clouds - Thinner by Water_puddle (MIT).
  Differences to the resource pack:
  - The sun direction comes from Iris (`sunPosition`), the moon phase from `worldDay`, the cloud layer's height from
    `cloudHeight`, and the face direction from `gl_Normal` (Iris' cloud vertex code sets it). The pack gets the first
    two from Polytone.
  - Rain: the pack's Polytone biome files put the rain value into the cloud colour's alpha; when that is missing,
    Iris' `rainStrength` and `thunderStrength` give the same value (0 clear, 0.5 rain, 1 thunder).
  - The pack's result is a screen colour. Mellow works in linear light and applies exposure, the Uchimura tone
    curve and gamma later, so the colour is turned back through those (`vf_display_to_mellow`: gamma 2.2, the
    inverse of Mellow's Uchimura curve, divided by `EXPOSURE`). With another tone mapper only gamma and exposure are
    undone. Mellow's bloom, vibrance, saturation and contrast still change the result, and the clouds are blended
    over Mellow's sky, not the pack's.
  - Fast clouds are drawn with the top shading by the game; the shader can't tell, so they come out lighter.
  This replaces the earlier "Sun and Moon on Clouds" light (18 Dec), which made no visible
  difference. New option in the Clouds menu: Atmosphere Clouds (on by default; off gives Mellow's own vanilla
  clouds). The old options Sun and Moon on Clouds, Sunlight on Clouds and Moonlight on Clouds are gone.

- **Sunrise and sunset times: Mellow's own again.** On 18 and 19 Dec the `dayStrength`, `sunsetStrength`,
  `nightStrength` and `sunriseStrength` uniforms were remapped (first onto the game's day timeline, then to a
  sunset full at 12400 and a sunrise full at 23600). Hiveko, 19 Dec 14:11: back to the creator's timing and colours.
  The four uniforms are Mellow 3.5.1's lines again.

- **Atmosphere Clouds take their colours from Mellow, not from the game** (19 Dec) — `program/gbuffers_clouds.fsh`.
  The look used the game's fog colour and cloud colour. A resource pack such as Atmosphere changes
  both (Polytone biome settings, which Iris does not switch off), and both run on the game's clock, so the clouds
  differed with and without that pack and were out of step with Mellow's sunrise and sunset (blue-white clouds under
  a red sky). Now the fog colour is Mellow's sky colour near the ground (`SKY_GROUND`, turned into its on-screen
  colour), the cloud colour is worked out here (white by day, the pack's grey for rain, near black for thunder and
  dark blue for night, by Iris' rain and thunder and Mellow's `nightStrength`), and rain comes from Iris alone. A pink
  tint (1.22, 0.86, 0.78 on screen) is applied as far as Mellow's own `sunsetStrength` and `sunriseStrength` go; the
  earlier separate clock for it (`vfDawnHold`) is gone from `shaders.properties`. Not in rain: the tint fades out as rain sets in and is gone at full rain
  (until 19 Dec evening half of it stayed in plain rain and it only went away in thunder).
  The night colour is (0.039, 0.040, 0.058); it was the pack's (0.031, 0.031, 0.098), which looked too blue on
  Mellow's night sky.
- **A trace of the sun in plain rain (19 Dec evening, test)** — `program/gbuffers_clouds.fsh`, `vf_cloud_light`. In
  rain every sun effect on the clouds was off. Now `VF_RAIN_SUN_GLOW` (0.5; 0.25 at first, which could not be seen) of the wide glow and of the bright patch
  towards the sun stays in plain rain, in a pale grey-white instead of the warm colour; nothing in thunder. The square
  core and the sunset tint stay off in rain. Mellow's own sun and moon (`round_sun`, `square_sun` in
  `global/atmosphere/sky.glsl` and its copies in twelve programs) keep 15% in plain rain with Iris; they were
  multiplied by `1 - rainStrength`, so fully hidden.
  In rain Mellow's fog covers the sky completely (seen in Hiveko's screenshots: no disc even at 15%), so a soft spot
  is added to the fog's own light in `get_atm_fog` (fog.glsl and its four copies): `pow(VdotL, 400)` times 5 plus `pow(VdotL, 60)` times 0.8 (1.5 at first, too weak to see), counted in units of the
  fog's ambient light for the sun and 0.8 for the moon, sky pixels only, times `rainStrength * (1 - thunderStrength)`.
- **Square sun glow on the clouds with a rotated sun path (19 Dec evening)** — `program/gbuffers_clouds.fsh`,
  `vf_cloud_light`. The square's sides were built from the fixed world Z axis, right only with Sun Path Rotation 0.
  Now from Z tilted by `SUN_PATH_ROTATION` and set at a right angle to the sun. Unchanged at rotation 0. The tilt's
  direction follows Iris' order of rotations as I know it; not checked in game with a rotated path.
- **Cloud colour conversion made cheaper (19 Dec evening)** — `program/gbuffers_clouds.fsh`, `vf_uchimura_inverse`. The
  dark part of Mellow's tone curve was inverted with a 16-step search per colour channel; now with two Newton steps from
  the plain power curve (from an outside review's patch, measured there on an RTX 5090: 0.061 ms -> 0.026 ms for a full
  1080p screen of night clouds). Same result within the old search's own step.
- **Mellow's own vanilla clouds with the Atmosphere pack** — same file. That pack keeps its rain value in the cloud
  colour's alpha (nearly 0 in clear weather), so with Atmosphere Clouds off the clouds were invisible. Such an alpha
  is put back to the game's 0.8.

- **Atmosphere Clouds in rain are darker and greyer** — `program/gbuffers_clouds.fsh` (`VF_RAIN_DARKEN`,
  `VF_RAIN_GREY`). In plain rain the clouds were nearly the colour of Mellow's rain sky, lighter and bluer than with
  the Atmosphere pack alone (Hiveko's screenshot of 19 Dec: clouds 89,101,148 against sky 89,104,141). They are now
  multiplied by 0.62 and moved 35 % towards grey at full rain. Thunder, which Hiveko likes as it is, and clear weather
  are unchanged.

- **Vanilla clouds seen from above, over distant terrain** — `program/gbuffers_clouds.fsh`. With Voxy or Distant
  Horizons, Mellow discards a cloud pixel wherever distant terrain is on screen (`DhDepth < 1`), which assumes the
  terrain is in front of the cloud. Flying above the cloud layer and looking down, the terrain is behind the clouds,
  so they disappeared over all distant terrain and only showed over the normal chunks near the player (Hiveko's video
  of 19 Dec, 26.3 with Voxy, y 170 to 268). The pixel is now discarded only where the distant terrain is nearer to
  the camera than the cloud. This is Mellow's own code, not part of our cloud look; it could go into the official
  Mellow as it is.

## Translations

- `shaders/lang/hu_HU.lang`: Hungarian settings menu (all 326 texts of `en_US.lang`: setting
  names, values and tooltips, plus the texts of the Atmosphere Clouds option), made for the Vanilla Finest modpacks. Not a shader change; it can go
  into the official Mellow as it is.

## Building

GitHub Actions packages the pack when the workflow is started by hand (Actions → Build
shader pack → Run workflow; artifact **Mellow v3.5.1 Fix**, which is the shader pack itself).
Pushing a `v*` tag also builds it and attaches it to a release.

## Notes outside the pack

- 26.2+ uses reverse-Z depth. Voxy 0.2.20 compiles the `voxy.json` patches itself and
  converts them for reverse-Z; it needs exactly Iris 1.11.7 (its changelog says it
  breaks with Iris 1.12+).
- Better Clouds 1.15.x ships its Voxy depth support switched off
  (`ModLoaded.VOXY = false`), so with shaders its clouds draw in front of Voxy terrain.
  That is a Better Clouds issue, not Mellow's.
