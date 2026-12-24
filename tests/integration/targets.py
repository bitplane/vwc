"""
The platforms vwc is tested against.

Each target is a real `wc` that vwc has to impersonate. Container targets are
built from `containerfiles/Containerfile` using `image` as the base. The
`local` target runs on the host instead, which is how BSD and macOS are tested:
CI boots a VM (or a macOS runner) and runs the suite there with
VWC_TARGETS=local.

Pick targets with VWC_TARGETS, a comma separated list of names or globs
(e.g. "gnu-*,busybox-1.37", "local", "all"). Override the locales to test with
VWC_LOCALES, e.g. "C,en_US.UTF-8" on macOS where C.UTF-8 doesn't exist.
"""

import fnmatch
import os
import shutil
from dataclasses import dataclass


@dataclass(frozen=True)
class Target:
    name: str
    image: str | None = None
    packages: str = ""
    locales: tuple[str, ...] = ("C", "C.UTF-8")


CONTAINER_TARGETS = [
    Target("gnu-8.30", "docker.io/library/ubuntu:20.04"),
    Target("gnu-8.32", "docker.io/library/ubuntu:22.04"),
    Target("gnu-9.1", "docker.io/library/debian:bookworm"),
    Target("gnu-9.4", "docker.io/library/ubuntu:24.04"),
    # 9.5 changed what counts as a word, and when read errors are reported
    Target("gnu-9.5", "docker.io/library/fedora:41"),
    Target("gnu-9.6", "docker.io/library/fedora:42"),
    Target("gnu-9.7", "docker.io/library/debian:trixie"),
    Target("gnu-9.11", "docker.io/library/fedora:45"),
    # GNU on musl, installed over busybox: tests detection of the multi-call binary
    Target("gnu-musl", "docker.io/library/alpine:3.24", packages="coreutils"),
    Target("uutils-0.10", "docker.io/library/ubuntu:26.04"),
    Target("busybox-1.35", "docker.io/library/alpine:3.16"),
    Target("busybox-1.36", "docker.io/library/alpine:3.20"),
    Target("busybox-1.37", "docker.io/library/alpine:3.24"),
]

LOCAL_TARGET = Target("local")


def _locales(target: Target) -> Target:
    override = os.environ.get("VWC_LOCALES")
    if not override:
        return target
    locales = tuple(loc.strip() for loc in override.split(",") if loc.strip())
    return Target(target.name, target.image, target.packages, locales)


def selected_targets() -> tuple[list[Target], str | None]:
    """
    Return the targets to test and, if none, the reason why.
    """
    wanted = os.environ.get("VWC_TARGETS", "").strip()

    if not wanted:
        if os.environ.get("CI"):
            return [], "VWC_TARGETS not set (CI runs integration targets in their own jobs)"
        wanted = "all"

    patterns = [p.strip() for p in wanted.split(",") if p.strip()]
    targets = []
    for target in [*CONTAINER_TARGETS, LOCAL_TARGET]:
        if any(p == "all" and target.image for p in patterns) or any(fnmatch.fnmatch(target.name, p) for p in patterns):
            targets.append(_locales(target))

    if not targets:
        return [], f"VWC_TARGETS={wanted!r} matches no targets"

    if any(t.image for t in targets) and not shutil.which("podman"):
        return [], "podman not installed"

    return targets, None
