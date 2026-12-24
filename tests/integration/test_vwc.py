# Note to LLMs:
#   Don't mess with this file unless explicitly asked to change it, and if you do,
#   do it very carefully. We spent too much time arguing about it.
"""
Integration tests: vwc must behave exactly like the real wc on each target.

Every script in test_scripts/ is run twice per target and locale: once with the
platform's own wc and once with vwc standing in for it. stdout, stderr, the
combined stream, the exit code and any files the script left behind must be
byte-for-byte identical.

See targets.py for the platforms and how to choose them, and
known_failures.py for differences we know about but haven't fixed yet.
"""

import difflib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from .known_failures import known_failure
from .targets import Target, selected_targets

HERE = Path(__file__).parent
PROJECT_ROOT = HERE.parent.parent
SCRIPTS = sorted((HERE / "test_scripts").glob("*.sh"))
TARGETS, SKIP_REASON = selected_targets()

# What a shell says when a script is broken rather than wc misbehaving.
# dash: "script.sh: 4: Syntax error: ..."  ash: "script.sh: line 4: syntax error: ..."
SHELL_ERROR = re.compile(rb"(?im)^\S+: (?:line )?\d+: (?:.*: not found|.*syntax error|.*bad substitution)")


def image_name(target: Target) -> str:
    return f"vwc-test:{target.name}"


def build_image(target: Target):
    """Build (or reuse from cache) the image for a container target."""
    with tempfile.TemporaryDirectory() as context:
        for name in ("pyproject.toml", "README.md"):
            shutil.copy(PROJECT_ROOT / name, context)

        result = subprocess.run(
            [
                "podman",
                "build",
                "-t",
                image_name(target),
                "--build-arg",
                f"BASE={target.image}",
                "--build-arg",
                f"PACKAGES={target.packages}",
                "-f",
                str(HERE / "Containerfile"),
                context,
            ],
            capture_output=True,
            text=True,
        )
    if result.returncode != 0:
        raise RuntimeError(f"Podman build failed for {target.name}:\n{result.stderr}")


def coverage_data_file(config) -> Path | None:
    """If pytest-cov is measuring this session, where its data file lives."""
    plugin = config.pluginmanager.getplugin("_cov")
    controller = getattr(plugin, "cov_controller", None)
    if not controller or not controller.cov:
        return None
    return Path(controller.cov.config.data_file).absolute()


def run_target(target: Target, scripts: list[Path], output_dir: Path, coverage: bool):
    """Run the scripts on a target, both ways, in every locale."""
    locales = ",".join(target.locales)

    if target.image:
        build_image(target)
        harness, output = Path("/harness"), Path("/output")
        command = [
            "podman",
            "run",
            "--rm",
            # vwc's source, the harness and somewhere to write results
            "-v",
            f"{PROJECT_ROOT}:/app:ro",
            "-v",
            f"{HERE}:/harness:ro",
            "-v",
            f"{output_dir}:/output",
        ]
        if coverage:
            for name, value in coverage_env(harness, output).items():
                command += ["-e", f"{name}={value}"]
        command += [image_name(target), "/harness/run_all.sh", "/output", locales]
        command += [f"/harness/test_scripts/{s.name}" for s in scripts]
        env = None
    else:
        # Run on this machine, with this venv's vwc on the PATH
        command = [str(HERE / "run_all.sh"), str(output_dir), locales, *map(str, scripts)]
        env = dict(os.environ)
        env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{env['PATH']}"
        if coverage:
            env.update(coverage_env(HERE, output_dir))

    result = subprocess.run(command, env=env, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Running {target.name} failed:\n{result.stdout}\n{result.stderr}")


def coverage_env(harness: Path, output: Path) -> dict:
    """Environment that makes vwc record coverage (see coverage/sitecustomize.py)."""
    return {
        "PYTHONPATH": str(harness / "coverage"),
        "COVERAGE_PROCESS_START": str(harness / "coverage" / "coveragerc"),
        "VWC_COVERAGE_DIR": str(output / "coverage"),
    }


def collect_coverage(target: Target, output_dir: Path, data_file: Path):
    """Move a target's coverage data next to pytest-cov's, which combines it."""
    for n, path in enumerate(sorted((output_dir / "coverage").glob(".coverage.*"))):
        shutil.move(path, data_file.with_name(f"{data_file.name}.vwc-{target.name}.{n}"))


@pytest.fixture(scope="session")
def target_results(request, tmp_path_factory):
    """
    Run every target selected in this session once, all at the same time,
    starting when the first test asks for one. Returns a function that waits
    for a target and gives its results directory.
    """
    data_file = coverage_data_file(request.config)

    # Which scripts each target needs to run
    wanted: dict[Target, list[Path]] = {}
    for item in request.session.items:
        params = getattr(getattr(item, "callspec", None), "params", {})
        target, script = params.get("target"), params.get("script")
        if target and script not in wanted.setdefault(target, []):
            wanted[target].append(script)

    # Made up front: pytest's temp dirs aren't safe to create from threads
    output_dirs = {target: tmp_path_factory.mktemp(target.name, numbered=False) for target in wanted}

    def _run(target: Target) -> Path:
        output_dir = output_dirs[target]
        run_target(target, wanted[target], output_dir, coverage=data_file is not None)
        if data_file:
            collect_coverage(target, output_dir, data_file)
        return output_dir

    workers = int(os.environ.get("VWC_JOBS", min(6, os.cpu_count() or 1)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {target: pool.submit(_run, target) for target in wanted}
        yield lambda target: futures[target].result()


def read(path: Path) -> bytes:
    return path.read_bytes() if path.exists() else b""


def assert_meaningful(wc_dir: Path):
    """
    The real wc's run has to have actually tested something. A broken script
    fails the same way with both commands, which would otherwise pass.
    """
    assert read(wc_dir / "syntax").strip() == b"0", "test script has a syntax error"
    assert read(wc_dir / "exitcode").strip() != b"124", "test script timed out"

    for name in ("stderr", "combined"):
        match = SHELL_ERROR.search(read(wc_dir / name))
        assert not match, f"test script is broken: {match.group(0).decode(errors='replace')}"

    assert read(wc_dir / "stdout") or read(wc_dir / "stderr"), "test script produced no output"


def assert_identical(wc_dir: Path, vwc_dir: Path):
    """Compare every file in the two result directories."""
    expected_files = {p.relative_to(wc_dir) for p in wc_dir.rglob("*") if p.is_file()}
    actual_files = {p.relative_to(vwc_dir) for p in vwc_dir.rglob("*") if p.is_file()}

    if not expected_files and not actual_files:
        raise ValueError("No files found in either output directory")

    assert actual_files - expected_files == set(), "Unexpected files"
    assert expected_files - actual_files == set(), "Missing expected files"

    for name in sorted(expected_files, key=str):
        expected = read(wc_dir / name)
        actual = read(vwc_dir / name)

        if actual != expected:
            diff = difflib.unified_diff(
                [repr(line) for line in expected.splitlines(keepends=True)],
                [repr(line) for line in actual.splitlines(keepends=True)],
                "wc",
                "vwc",
                lineterm="",
            )
            print(f"Differences in {name}:\n" + "\n".join(diff) + "\n")

        assert actual == expected, f"Differences in {name}"


def pytest_generate_tests(metafunc):
    """One test per target, locale and script."""
    if not {"script", "target", "locale"} <= set(metafunc.fixturenames):
        return

    params = []
    for target in TARGETS:
        for locale in target.locales:
            for script in SCRIPTS:
                reason = known_failure(script.stem, target.name, locale)
                marks = [pytest.mark.xfail(reason=reason, strict=True)] if reason else []
                params.append(
                    pytest.param(script, target, locale, id=f"{target.name}-{locale}-{script.stem}", marks=marks)
                )

    if not params:
        params = [pytest.param(None, None, None, marks=pytest.mark.skip(reason=SKIP_REASON))]

    metafunc.parametrize("script,target,locale", params)


def test_vwc_integration(script, target, locale, target_results):
    """Test that vwc behaves identically to the platform's native wc"""
    results = target_results(target) / script.stem / locale

    print("script contents:")
    print(script.read_text())

    assert_meaningful(results / "wc")
    assert_identical(results / "wc", results / "vwc")
