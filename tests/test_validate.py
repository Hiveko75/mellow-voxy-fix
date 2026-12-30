"""Exercise generation against Mellow and isolate external process handling."""
import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tools import validate


class ShaderTests(unittest.TestCase):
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
