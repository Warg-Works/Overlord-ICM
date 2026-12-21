"""Versions by Semantic Versioning 2.0.0: MAJOR.MINOR.PATCH for a release, MAJOR.MINOR.PATCH-N for the Nth pre-release before it.

Versions of Overlord before v0.13, RELEASE.MILESTONE.MODULE.FEATURE, are read as their first three numbers, so that every new one sorts after them."""
import re

FORM = re.compile(r"(\d+)\.(\d+)\.(\d+)(?:\.(\d+)|-(\d+))?")
KINDS = ("adds", "fixes", "breaks")


def valid(version):
    return bool(FORM.fullmatch(version or ""))


def parse(version):
    """(major, minor, patch, pre-release number or None)."""
    found = FORM.fullmatch(version or "0.0.0")
    if not found:
        raise ValueError(f"{version} is no version. Write MAJOR.MINOR.PATCH, such as 0.4.0, or 0.4.0-2 for a pre-release.")
    return (*map(int, found.groups()[:3]), int(found[5]) if found[5] else None)


def key(version):
    """For sorting: a pre-release comes before its release."""
    major, minor, patch, pre = parse(version)
    return (major, minor, patch, 0, pre) if pre is not None else (major, minor, patch, 1, 0)


def old(version):
    """Whether a version is from before v0.13, RELEASE.MILESTONE.MODULE.FEATURE."""
    found = FORM.fullmatch(version or "")
    return bool(found and found[4] is not None)


def base(version):
    """The release that a version is, or comes before."""
    return "{}.{}.{}".format(*parse(version)[:3])


def number(version):
    """The number of a pre-release, or None."""
    return parse(version)[3]


def highest(*found):
    return max(filter(valid, found), key=key, default="0.0.0")


def following(released, kind="adds", top="0.0.0"):
    """The release after `released` that adds, fixes or breaks, below 1.0.0 a break raises MINOR. It sorts after `top`, the highest version so far."""
    major, minor, patch = parse(released)[:3]
    made = {"fixes": (major, minor, patch + 1), "breaks": (major + 1, 0, 0) if major else (0, minor + 1, 0)}.get(kind, (major, minor + 1, 0))
    made = "{}.{}.{}".format(*made)
    if key(made) > key(top):
        return made
    return base(top) if number(top) is not None else following(base(top), kind)


def python(version):
    """The same version for Python (PEP 440), which reads 0.4.0-2 as a post-release."""
    return base(version) + (f".dev{number(version)}" if number(version) is not None else "")


def windows(version):
    """The same version in the four numbers of a Windows file version. The release sorts after its pre-releases."""
    return f"{base(version)}.{65535 if number(version) is None else number(version)}"
