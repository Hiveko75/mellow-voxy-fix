"""Exercise generation against Mellow and isolate external process handling."""
import io
import re
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import validate


# Mellow's coloured light groups, with only the block states that give light.
LIGHT_GROUPS = {
    10021: "redstone_torch:lit=true redstone_wall_torch:lit=true redstone_ore:lit=true deepslate_redstone_ore:lit=true",
    10022: "wall_torch jack_o_lantern fire cave_vines:berries=true cave_vines_plant:berries=true lava"
           " campfire:lit=true magma_block torch lantern",
    10023: "redstone_lamp:lit=true glowstone ochre_froglight",
    10024: "copper_torch copper_wall_torch verdant_froglight sea_pickle:waterlogged=true ender_chest",
    10025: "sea_lantern sculk_sensor enchanting_table glow_lichen",
    10026: "soul_torch soul_wall_torch soul_campfire:lit=true soul_lantern beacon",
    10027: "calibrated_sculk_sensor medium_amethyst_bud large_amethyst_bud amethyst_cluster pearlescent_froglight"
           " end_rod nether_portal",
}


def guards(source, pattern):
    """List the preprocessor conditions around each line that starts with the pattern.

    A branch keeps the alternatives before it: "#ifdef A #else" is the opposite of A.
    """
    stack, found = [], []
    for line in map(str.strip, source.splitlines()):
        if line.startswith("#if"):
            stack.append(line)
        elif line.startswith(("#else", "#elif")):
            stack[-1] += " " + line
        elif line.startswith("#endif"):
            stack.pop()
        elif re.match(pattern, line):
            found.append(list(stack))
    return found


class ShaderTests(unittest.TestCase):
    def test_extension_order(self):
        # A permissive glslang version can accept a late extension directive.
        for path in (validate.ROOT / "program").iterdir():
            if path.suffix not in {".glsl", ".vsh", ".fsh", ".csh"}:
                continue
            declared = False
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("#extension"):
                    self.assertFalse(declared, path.name)
                if line.startswith(("const ", "const_not_rt ", "uniform ", "layout(")):
                    declared = True

    def test_non_terrain_materials(self):
        world = validate.ROOT / "world0"
        for name in ("gbuffers_entities", "clrwl_gbuffers", "gbuffers_textured_lit"):
            source = validate.expand(world / f"{name}.fsh")
            self.assertNotIn("transition_to_dh(PlayerPos, false", source, name)
        for name in ("clrwl_gbuffers", "clrwl_shadow"):
            source = validate.expand(world / f"{name}.fsh")
            self.assertRegex(source, r"clrwl_computeFragment\([^,]+,\s*Color,")

    def test_includes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            entry = root / "entry.fsh"
            entry.write_text('#include "part.glsl"', encoding="utf-8")
            part = root / "part.glsl"
            with patch.object(validate, "ROOT", root):
                part.write_text("void main() {}", encoding="utf-8")
                self.assertEqual(validate.expand(entry), "void main() {}")
                for name in ("/entry.fsh", "../outside"):
                    part.write_text(f'#include "{name}"', encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Recursive or external"):
                        validate.expand(entry)

    def test_render_paths(self):
        world = validate.ROOT / "world0"
        for profile in validate.PROFILES:
            with self.subTest(profile=profile):
                stages = {(name, stage): body for name, stage, body in validate.sources(world, profile)}
                self.assertEqual(("dh_water", "vert") in stages, profile == "dh")
                self.assertEqual(("voxy_water", "frag") in stages, profile == "voxy")
                self.assertIn("#define COLORED_LIGHTS 1", stages["begin", "comp"])
                self.assertIn("void main()", stages["clrwl_shadow_distort", "vert"])
                if profile == "voxy":
                    for name in ("voxy_water", "voxy_terrain"):
                        body = validate.configure(stages[name, "frag"], profile, "atmosphere")
                        self.assertIn("#define VOXY\n", body)
                        self.assertIn("voxy_emitFragment(p);", body)
                        self.assertIn("#define WATER_TEXTURE_MODE 2", body)

    def test_cloud_variants(self):
        source = validate.expand(validate.ROOT / "world0/gbuffers_clouds.fsh")
        for clouds in ("default", "atmosphere", "vanilla"):
            code = validate.configure(source, "iris-26.2", clouds)
            self.assertIn("#define IRIS_VERSION 11102", code)
            self.assertEqual("#define CLOUD_STYLE 0" in code, clouds != "default")
            self.assertEqual("#define VF_ATMOSPHERE_CLOUDS" in code, clouds != "vanilla")

    def test_skybox_variant(self):
        # End Veil is drawn only in the End and only with Custom Skyboxes on.
        for dimension, drawn in (("world1", True), ("world0", False)):
            for suffix in ("vsh", "fsh"):
                source = validate.expand(validate.ROOT / dimension / f"gbuffers_skytextured.{suffix}")
                self.assertEqual("#define DIMENSION_END\n" in source, drawn)
                self.assertRegex(source, r"(?m)^\s*//#define CUSTOM_SKYBOXES")
                code = validate.configure(source, "iris", "skybox")
                self.assertRegex(code, r"(?m)^\s*#define CUSTOM_SKYBOXES")
                self.assertRegex(code, r"(?m)^\s*#define END_VEIL\b")

    def test_end_sky_without_its_tint(self):
        # Iris draws the End sky without the colour of its vertices, so the check must not depend on it.
        source = validate.expand(validate.ROOT / "program/gbuffers_skytextured.fsh")
        check = re.search(r"bool is_end_sky\(\) \{(.*?)\n        \}", source, re.S).group(1)
        self.assertNotIn("glcolor", check)
        self.assertIn("texcoord", check)
        self.assertLess(source.index("bool EndSky = is_end_sky();"), source.index("if (is_end_flash())"))

    def test_glowing_blocks(self):
        # Both stages must agree on the varying, and block entities have no light level.
        for suffix in ("vsh", "fsh"):
            source = validate.expand(validate.ROOT / f"program/gbuffers_terrain.{suffix}")
            switch = guards(source, r"#define DRAW_GLOWING_BLOCKS 1$")
            self.assertEqual(switch, [["#ifdef BLOOM", "#ifndef GBUFFERS_BLOCK"]])
            direction = "out" if suffix == "vsh" else "in"
            self.assertEqual(guards(source, r"flat \w+ float BlockEmission;$"),
                             guards(source, rf"flat {direction} float BlockEmission;$"))
            varying = guards(source, rf"flat {direction} float BlockEmission;$")
            self.assertEqual(varying, [["#ifdef DRAW_GLOWING_BLOCKS"]])
            used = guards(source, r"(BlockEmission = |TweakedLM \+= glowing_blocks\()")
            self.assertEqual(used, [["#ifdef DRAW_GLOWING_BLOCKS"]])
        for program in ("gbuffers_terrain", "gbuffers_terrain_solid", "gbuffers_block"):
            for suffix in ("vsh", "fsh"):
                entry = (validate.ROOT / f"world0/{program}.{suffix}").read_text(encoding="utf-8")
                self.assertEqual("#define GBUFFERS_BLOCK" in entry, program == "gbuffers_block")

    def test_glowing_blocks_in_voxy(self):
        source = validate.expand(validate.ROOT / "program/voxy_terrain.glsl")
        used = guards(source, r"TweakedLM \+= glowing_blocks\(")
        self.assertEqual(used, [["#ifdef BLOOM"]])
        # An unlit lamp must not be in a light group: there the light around a block stands in for its own.
        lines = (validate.ROOT / "block.properties").read_text(encoding="utf-8").splitlines()
        groups = [line.split("=", 1) for line in lines if line.startswith("block.1002")]
        self.assertEqual([(name, sorted(blocks.replace("minecraft:", "").split())) for name, blocks in groups], [
            (f"block.{number}", sorted(blocks.split())) for number, blocks in LIGHT_GROUPS.items()
        ])

    def test_glowing_blocks_setting(self):
        # Iris needs the same default and the same values in every file that has the setting.
        settings = set()
        for name in ("lib/settings.glsl", "program/gbuffers_terrain.fsh", "program/voxy_terrain.glsl"):
            lines = (validate.ROOT / name).read_text(encoding="utf-8").splitlines()
            found = [line for line in lines if re.match(r"\s*#define GLOWING_BLOCKS\b", line)]
            self.assertEqual(len(found), 1, name)
            settings.update(found)
        self.assertEqual(settings, {
            "#define GLOWING_BLOCKS 4.0 // [1.0 1.5 2.0 2.5 3.0 3.5 4.0 4.5 5.0 5.5 6.0 7.0 8.0 9.0 10.0]"
        })
        for lang in (validate.ROOT / "lang").iterdir():
            text = lang.read_text(encoding="utf-8")
            self.assertIn("\noption.GLOWING_BLOCKS=", text, lang.name)
            self.assertIn("\noption.GLOWING_BLOCKS.comment=", text, lang.name)

    def test_star_picture(self):
        # The size the shader reads: 128 pixels in a row, 6144 tile entries and 6296 star entries, 8-bit RGBA.
        header = (validate.ROOT / "img/end_veil_stars.png").read_bytes()[16:26]
        self.assertEqual(header, bytes([0, 0, 0, 128, 0, 0, 0, 98, 8, 6]))

    def test_missing_entry_point(self):
        stages = [("broken", "frag", "#version 400\n")]
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(validate, "sources", return_value=stages),
            self.assertRaisesRegex(ValueError, "No entry point"),
        ):
            list(validate.write_stages(Path(tmp), validate.ROOT, "iris"))


class CommandTests(unittest.TestCase):
    def test_reject_executable_override(self):
        with patch("sys.argv", ["validate.py", "iris", "--validator", "other"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                validate.main()
            self.assertEqual(error.exception.code, 2)

    def test_missing_validator(self):
        with patch("sys.argv", ["validate.py", "iris"]), patch("shutil.which", return_value=None):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                validate.main()
            self.assertEqual(error.exception.code, 2)

    @patch("sys.argv", ["validate.py", "voxy"])
    @patch("shutil.which", return_value=__file__)
    @patch("subprocess.run")
    def test_dimension_batches(self, run, which):
        run.return_value = subprocess.CompletedProcess([], 0)
        with redirect_stdout(io.StringIO()):
            validate.main()
        which.assert_called_once_with("glslangValidator")
        self.assertEqual(run.call_count, 4)
        for call in run.call_args_list:
            executable, *files = call.args[0]
            self.assertEqual(executable, Path(__file__).resolve())
            self.assertEqual(len(files), len(set(files)))
            self.assertTrue(any(name.endswith("voxy_water-atmosphere.frag") for name in files))
            self.assertFalse(Path(call.kwargs["cwd"]).exists())

    @patch("sys.argv", ["validate.py", "iris"])
    @patch("shutil.which", return_value=__file__)
    @patch("subprocess.run")
    def test_failure_is_reported(self, run, which):
        run.return_value = subprocess.CompletedProcess([], 2, "", "invalid GLSL")
        with (
            patch.object(validate, "write_stages", return_value=["broken.frag"]),
            redirect_stdout(io.StringIO()) as output,
            self.assertRaises(SystemExit) as error,
        ):
            validate.main()
        which.assert_called_once_with("glslangValidator")
        self.assertIn("invalid GLSL", output.getvalue())
        self.assertEqual(error.exception.code, 1)
