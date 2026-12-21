"""Exercise the actual JSON transport and the isolated, game-free sample."""
from native_process import NativeProcess


def test_change_section_and_read_back():
    engine = NativeProcess(sample=True)
    try:
        first = engine.request("state", wait=18)
        view = first["view"]
        assert view["sample"] and view["ready"] and not view["connected"]
        assert view["active"] == "general" and view["channel"] == "source-sample"
        assert engine.request("tab", {"id": "overlays"})["accepted"]
        assert engine.request("fold", {"id": "hud", "open": True})["accepted"]
        reply = engine.request("state", {"revision": first["revision"]})
        assert reply["receipt"] > first["receipt"]
        assert reply["revision"] != first["revision"]
        assert reply["view"]["active"] == "overlays"
        hud = next(s for s in reply["view"]["sections"] if s["id"] == "hud")
        assert hud["open"] and hud["children"]
        assert engine.request("close", wait=6)["accepted"]
        assert engine.process.wait(timeout=8) == 0
    finally:
        if engine.process.poll() is None:
            engine.process.stdin.close()
            engine.process.wait(timeout=8)
