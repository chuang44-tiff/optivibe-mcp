"""The run viewer installs as the package optivibe_viewer with an optivibe-viewer command and its page."""
import importlib
import importlib.metadata
import importlib.resources
import subprocess
import sys


def test_the_viewer_imports_and_has_a_main():
    mod = importlib.import_module("optivibe_viewer.run_viewer")
    assert callable(mod.main)


def test_the_console_command_points_at_the_viewer_main():
    eps = importlib.metadata.entry_points(group="console_scripts")
    targets = {ep.name: ep.value for ep in eps}
    assert targets.get("optivibe-viewer") == "optivibe_viewer.run_viewer:main"


def test_the_page_ships_as_package_data():
    page = importlib.resources.files("optivibe_viewer").joinpath("run_viewer.html")
    assert page.is_file() and "<html" in page.read_text(encoding="utf-8").lower()


def test_the_viewer_never_imports_the_harness():
    code = ("import sys, optivibe_viewer.run_viewer, optivibe_viewer.lens_model; "
            "print(any(m == 'optivibe_harness' or m.startswith('optivibe_harness.') for m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert (out.returncode, out.stdout.strip()) == (0, "False")


def test_module_help_runs():
    out = subprocess.run([sys.executable, "-m", "optivibe_viewer", "--help"], capture_output=True, text=True,
                         timeout=60)
    assert out.returncode == 0 and "--port" in out.stdout
