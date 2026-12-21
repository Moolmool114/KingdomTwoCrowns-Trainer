"""Check locally built DLLs without opening the game or a user profile."""
import ast
import ctypes
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hud_compositor import ABI
from hud_positions import PositionReader
from native_components import core_capabilities, locate_core


def main():
    entry = ROOT / "domain.py"
    assignments = ast.parse(entry.read_text(encoding="utf-8")).body
    build = next(ast.literal_eval(n.value) for n in assignments
                 if isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "BUILD_ID" for t in n.targets))
    directory = ROOT / "runtime_components" / build
    core_path = locate_core(entry, build)
    if not core_path or Path(core_path).parent != directory:
        raise SystemExit("Missing or mismatched core. Run python tools/build_local.py first.")
    core = ctypes.CDLL(core_path)
    capabilities = core_capabilities(core)
    missing = [key for key, available in capabilities.items() if not available]
    if missing:
        raise SystemExit(f"Missing capabilities: {missing}")
    print(f"{build}: core matched, {len(capabilities)} exports available")
    PositionReader(core, directory / "hud_positions.dll")
    print("hud_positions.dll: OK")
    manifest = json.loads((directory / "core_manifest.json").read_bytes())
    wave = ROOT / "build/ui_wave"
    effects = json.loads((wave / "ui_wave.json").read_bytes())
    for path, digest, version, expected in [
        (ROOT / "hud_compositor.dll", manifest["hud_compositor_sha256"], "HudPresenterVersion", ABI),
        (wave / "ui_wave.dll", effects["sha256"], "WaveVersion", 2),
    ]:
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"SHA-256 mismatch: {path.name}")
        library = ctypes.CDLL(str(path))
        read_version = getattr(library, version)
        read_version.argtypes = []
        read_version.restype = ctypes.c_uint
        if read_version() != expected:
            raise SystemExit(f"Incompatible component: {path.name}")
        print(f"{path.name}: OK")


if __name__ == "__main__":
    main()
