"""Syntax-check Mellow stages without generating binaries or a shader pack."""
import argparse
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "shaders"
STAGES = {".fsh": "frag", ".vsh": "vert", ".csh": "comp"}
INCLUDE = re.compile(r'^[ \t]*#include\s+"([^"]+)"', re.M)
PROFILES = {
    "iris": (260401, 11205, ""),
    "iris-26.2": (260200, 11102, ""),
    "voxy": (260300, 11107, "#define VOXY"),
    "dh": (12101, 11102, "#define DISTANT_HORIZONS"),
}
# Voxy 0.2.20-beta supplies these fields to its opaque and translucent patches.
VOXY = """
struct VoxyFragmentParameters {
    vec4 sampledColour;
    vec2 tile;
    vec2 uv;
    uint face;
    uint modelId;
    vec2 lightMap;
    vec4 tinting;
    uint customId;
};
"""


def expand(path, stack=()):
    if path in stack or not path.is_relative_to(ROOT):
        raise ValueError(f"Recursive or external shader include: {path}")

    def include(match):
        name = match[1]
        base = ROOT if name.startswith("/") else path.parent
        return expand((base / name.lstrip("/")).resolve(), stack + (path,))

    return INCLUDE.sub(include, path.read_text(encoding="utf-8"))


def patches(world):
    # voxy.json contains preprocessor directives and embedded GLSL, not strict JSON.
    config = (world / "voxy.json").read_text()
    header, _ = config.split('#include "/program/voxy.json"')
    manifest = (ROOT / "program/voxy.json").read_text()
    types = {name: kind for kind, name in re.findall(
        r"uniform (\w+) (\w+);", (ROOT / "lib/all_the_uniforms.glsl").read_text())}
    uniforms = re.findall(r'"(\w+)"', manifest.split('"uniforms": [')[1].split("]")[0])
    declarations = [f"uniform {types[name]} {name};" for name in uniforms]
    for name, kind in re.findall(r'"(\w+)": "(sampler\w+)"', manifest):
        declarations.append(f"uniform {kind} {name};")
    for slot in ("opaquePatchData", "translucentPatchData"):
        section = manifest.split(f'"{slot}"')[1].split('",', 1)[0]
        match = INCLUDE.search(section)
        if not match:
            raise ValueError(f"Missing patch include in {slot}")
        name = match[1]
        body = expand((ROOT / name.lstrip("/")).resolve())
        yield Path(name).stem, header + VOXY + "\n".join(declarations) + "\n" + body + """
void main() {
    VoxyFragmentParameters p;
    voxy_emitFragment(p);
}
"""


def sources(world, profile):
    for path in sorted(world.iterdir()):
        if path.suffix not in STAGES:
            continue
        if path.name.startswith("dh_") and profile != "dh":
            continue
        source = expand(path)
        stage = STAGES[path.suffix]
        version, body = source.split("\n", 1)
        if path.name == "begin.csh":
            # shaders.properties disables this stage for even COLORED_LIGHTS.
            body = body.replace("#define COLORED_LIGHTS 0", "#define COLORED_LIGHTS 1")
        if path.name.startswith("dh_") and stage == "vert":
            body = """in int dhMaterialId;
#define DH_BLOCK_WATER 1
#define DH_BLOCK_GRASS 2
#define DH_BLOCK_LEAVES 3
""" + body
        if path.name.startswith("clrwl_") and stage == "frag":
            body = """in vec4 clrwl_vertexColor;
void clrwl_computeFragment(inout vec4 c, out vec4 t, out vec2 lm, out float ao, out vec4 o);
""" + body
        if path.name == "clrwl_shadow_distort.csh":
            # Colorwheel includes these helper functions in its own shader.
            stage = "vert"
            body += "\nvoid main() { gl_Position = vec4(clrwl_distortShadowClipXY(vec2(0)), clrwl_distortShadowClipZ(0.), 1.); }"
        yield path.stem, stage, version + "\n" + body
    if profile == "voxy":
        for name, source in patches(world):
            yield name, "frag", source


def configure(source, profile, clouds):
    mc, iris, lod = PROFILES[profile]
    version, body = source.split("\n", 1)
    if clouds == "skybox":
        body = re.sub(r"(?m)^(\s*)//\s*#define CUSTOM_SKYBOXES\b", r"\1#define CUSTOM_SKYBOXES", body)
    elif clouds != "default":
        body = re.sub(r"(?m)^#define CLOUD_STYLE \d+", "#define CLOUD_STYLE 0", body)
        body = re.sub(r"(?m)^#define WATER_TEXTURE_MODE \d+", "#define WATER_TEXTURE_MODE 2", body)
        if clouds == "vanilla":
            body = re.sub(r"(?m)^#define VF_ATMOSPHERE_CLOUDS\b.*", "", body)
    return f"""{version}
#define IS_IRIS
#define MC_VERSION {mc}
#define IRIS_VERSION {iris}
#define MC_RENDER_STAGE_SUN 1
#define MC_RENDER_STAGE_MOON 2
#define MC_RENDER_STAGE_OUTLINE 3
#define MC_RENDER_STAGE_TERRAIN_SOLID 4
#define MC_RENDER_STAGE_TERRAIN_TRANSLUCENT 5
{lod}
{body}"""


def write_stages(directory, world, profile):
    for name, stage, source in sources(world, profile):
        seen = set()
        for clouds in ("default", "atmosphere", "vanilla", "skybox"):
            code = configure(source, profile, clouds)
            if code in seen:
                continue
            seen.add(code)
            if not re.search(r"\bvoid\s+main\s*\(", code):
                raise ValueError(f"No entry point in {world.name}/{name}.{stage}")
            file = directory / f"{world.name}-{name}-{clouds}.{stage}"
            file.write_text(code, encoding="utf-8")
            yield file.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    args = parser.parse_args()
    validator = shutil.which("glslangValidator") or shutil.which("glslang")
    if not validator:
        parser.error("Install glslang-tools before running validation")
    executable = Path(validator).resolve(strict=True)
    failed = 0
    count = 0
    with tempfile.TemporaryDirectory() as tmp:
        for dimension in ("world0", "world-1", "world1", "world_modded"):
            world = ROOT / dimension
            files = list(write_stages(Path(tmp), world, args.profile))
            if not files:
                raise ValueError(f"No shaders in {world}")
            count += len(files)
            # No -V, -G or -l: check independent OpenGL stages, without emitting binaries.
            result = subprocess.run(
                [executable, *files], cwd=tmp, capture_output=True, text=True, check=False
            )
            print(f"{world.name}: {len(files)} stages checked")
            if result.returncode:
                print(result.stdout, result.stderr)
                failed += 1
    print(f"{args.profile}: {count} stage checks, {failed} dimensions failed")
    if failed or not count:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
