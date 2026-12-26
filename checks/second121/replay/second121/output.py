"""Self-contained reports and deterministic, explicit allowlist packaging."""
import base64
import io
import json
import zipfile
from pathlib import Path

from .engine import d
from .recovery import verify

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUTPUTS = ("report.json", "report.html", "replay.zip")


def pretty(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def portable(report=None):
    """Bundle only the simulator, harness, licenses and synthetic examples."""
    files = [
        "LICENSE", "demo/src/OFL.txt", "demo/src/dmsans.woff2", "demo/src/spacegrotesk.woff2",
        "scripts/agent_desk.py", "scripts/prevent_tau.py", "scripts/replay_tau.py",
        "scripts/export_tau_fixture.py", "scripts/tau_pins.json", "examples/tau/fixture.json",
        "examples/traveler_requests.json", "examples/second121/traveler.cjs",
        "flight_mcp/__init__.py", "flight_mcp/purchase_guard.py", "flight_mcp/tau_guard.py", "flight_mcp/recovery.py",
        *("examples/tau/" + f for f in d.proof.FILES),
        *("second121/" + f for f in (
            "__init__.py", "__main__.py", "engine.py", "recovery.py", "examples.py", "sample.py", "suite.py",
            "suite.json", "transport.py", "output.py", "report.html", "report.js", "report.css")),
    ]
    contents = {f: (ROOT / f).read_bytes() for f in files}
    contents["scripts/__init__.py"] = b""
    contents["second121/README.md"] = (HERE / "README.md").read_bytes()
    contents["README.md"] = contents["second121/README.md"].replace(b"](../", b"](")
    if report is not None:
        contents["report.json"] = pretty(report).encode()
        contents["replay.py"] = (
            '"""Run the recorded actions only. No agent process is started."""\n'
            'from pathlib import Path\nfrom second121.__main__ import main\n'
            'raise SystemExit(main(["verify", str(Path(__file__).with_name("report.json"))]))\n').encode()
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for path, data in sorted(contents.items()):
            info = zipfile.ZipInfo("second-121/" + path)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return stream.getvalue()


def html(report, bundle):
    page = (HERE / "report.html").read_text(encoding="utf-8")
    page = page.replace("{{style}}", (HERE / "report.css").read_text(encoding="utf-8"))
    for family in ("dmsans", "spacegrotesk"):
        font = (ROOT / "demo/src" / (family + ".woff2")).read_bytes()
        page = page.replace("{{" + family + "}}", base64.b64encode(font).decode("ascii"))
    page = page.replace("{{app}}", (HERE / "report.js").read_text(encoding="utf-8"))
    page = page.replace("{{bundle}}", base64.b64encode(bundle).decode("ascii"))
    return page.replace("{{data}}", pretty(report).replace("<", "\\u003c"))


def check_output(directory):
    folder = Path(directory)
    if folder.exists() and (not folder.is_dir() or any((folder / f).exists() for f in OUTPUTS)):
        raise ValueError("Output already exists. Choose a fresh directory with --out")
    return folder


def write_report(report, directory):
    """Regenerate observations and verdicts before publishing a local copy."""
    folder = check_output(directory)
    rebuilt = verify(report)
    bundle = portable(rebuilt)
    contents = (pretty(rebuilt).encode(), html(rebuilt, bundle).encode(), bundle)
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in zip(OUTPUTS, contents, strict=True):
        with (folder / name).open("xb") as file:
            file.write(data)
    return folder
