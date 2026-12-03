"""Prepare and verify a BRAT release candidate on disk."""

from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from .converters import UPSTREAMS, check_conversions, show_converter_diff
from .project import PLUGIN_FILES, ROOT, build_plugin, read_json, run_git, write_json
from .upstream import CONVERTER_FILES, UPSTREAM_BASE, work_dir


RELEASE_ASSETS = (*PLUGIN_FILES, "source.zip")
CONVERTER_PATHS = tuple(f"mml/{artifact}" for _, artifact in UPSTREAMS.values())
RELEASE_FILES = (*PLUGIN_FILES, "versions.json", *CONVERTER_PATHS)
BUILD_INPUTS = (
    "LICENSE", "THIRD_PARTY_NOTICES", "package.json", "package-lock.json",
    "tsconfig.json", "esbuild.config.mjs", "main.ts", "cfg.ts",
    "playback_element.ts", "note_highlighter.ts", "styles.css",
    *(f"mml/{name}" for name in CONVERTER_FILES),
)
SEMVER = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
    r"(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
)


def semver_key(version):
    match = SEMVER.fullmatch(version)
    if not match:
        raise ValueError(f"Expected a semantic version, got {version!r}")
    major, minor, patch, prerelease, _ = match.groups()
    identifiers = prerelease.split(".") if prerelease else []
    if any(part.isdecimal() and len(part) > 1 and part.startswith("0") for part in identifiers):
        raise ValueError(f"Numeric prerelease identifiers cannot have leading zeros: {version}")
    order = tuple((0, int(part)) if part.isdecimal() else (1, part) for part in identifiers)
    return int(major), int(minor), int(patch), not prerelease, order


def fingerprints(directory, names):
    return {name: sha256((directory / name).read_bytes()).hexdigest() for name in names}


def release_versions(version, manifest):
    minimum = manifest["minAppVersion"]
    semver_key(minimum)
    versions = read_json(ROOT / "versions.json")
    if version in versions and versions[version] != minimum:
        raise ValueError(f"versions.json already maps {version} to {versions[version]}")
    return {**versions, version: minimum}


def archive_source(built, destination, converter_licenses):
    with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
        for name in (*BUILD_INPUTS, "manifest.json"):
            archive.write(built / name, name)
        for project, license_text in converter_licenses.items():
            archive.writestr(f"licenses/{project}.txt", license_text)
        abcjs = built / "node_modules" / "abcjs"
        archive.write(abcjs / "LICENSE.md", "licenses/abcjs.txt")


def prepare_release(version, destination):
    if os.path.lexists(destination):
        raise FileExistsError(f"Candidate already exists: {destination}. Publish or move it before rebuilding.")
    current = read_json(ROOT / "manifest.json")["version"]
    if semver_key(version) <= semver_key(current):
        raise ValueError(f"Version {version} must sort after the working manifest version {current}")
    inputs = fingerprints(ROOT, BUILD_INPUTS)
    original_manifest = read_json(ROOT / "manifest.json")
    manifest = {**original_manifest, "version": version}
    with TemporaryDirectory(prefix=".mmlabc-release-", dir=destination.parent) as directory:
        scratch = Path(directory)
        package = scratch / "release"
        built = scratch / "build"
        (built / "mml").mkdir(parents=True)
        (package / "mml").mkdir(parents=True)
        for name in BUILD_INPUTS:
            shutil.copyfile(ROOT / name, built / name)
        write_json(built / "manifest.json", manifest)
        print(f"\nFetch upstream converters for {version}", flush=True)
        revisions = {"obsidian-plugin-abcjs": UPSTREAM_BASE}
        licenses = {}
        for project, (url, artifact) in UPSTREAMS.items():
            run_git(scratch, "clone", "--quiet", "--no-checkout", "--depth=1", url, project)
            clone = scratch / project
            revision = run_git(clone, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
            (built / "mml" / artifact).write_bytes(run_git(clone, "cat-file", "blob", f"{revision}:dist/{artifact}"))
            licenses[project] = run_git(clone, "cat-file", "blob", f"{revision}:LICENSE")
            revisions[project] = revision
            print(f"{project} {revision}", flush=True)
            show_converter_diff(ROOT, f"mml/{artifact}", (built / "mml" / artifact).relative_to(ROOT))

        print("\nBuild the checked-out plugin source with the candidate converters", flush=True)
        build_plugin(built)
        print("\nCompare conversion results", flush=True)
        check_conversions(built / "package.json", ROOT / "mml", built / "mml").check_returncode()
        for name in (*PLUGIN_FILES, *CONVERTER_PATHS):
            shutil.copyfile(built / name, package / name)
        write_json(package / "versions.json", release_versions(version, manifest))
        archive_source(built, package / "source.zip", licenses)
        if original_manifest != read_json(ROOT / "manifest.json") or inputs != fingerprints(ROOT, BUILD_INPUTS):
            raise ValueError("Build inputs changed during preparation. Run the dry-run again.")
        hashes = fingerprints(package, (*RELEASE_FILES, "source.zip"))
        write_json(package / "candidate.json", {
            "version": version, "upstreams": revisions, "inputs": inputs, "sha256": hashes,
        })
        package.rename(destination)

def create_candidate(version=None):
    if version is None:
        major, minor, patch, *_ = semver_key(read_json(ROOT / "manifest.json")["version"])
        version = f"{major}.{minor}.{patch + 1}"
    semver_key(version)
    directory = work_dir()
    candidate = directory / f"release-{version}"
    if os.path.lexists(candidate):
        candidate = directory / f"{candidate.name}-{uuid4().hex[:8]}"
    prepare_release(version, candidate)
    print(f"Saved release candidate: {candidate.relative_to(ROOT).as_posix()}", flush=True)
    return candidate


def candidate_path(name):
    directory = work_dir()
    candidate = directory / name
    if (
        candidate.parent != directory
        or not candidate.name.startswith("release-")
        or not candidate.is_dir()
        or candidate.resolve() != candidate
    ):
        raise ValueError(f"Expected a saved release candidate directory name from {directory}")
    return candidate


def read_receipt(candidate):
    receipt_path = candidate / "candidate.json"
    if not receipt_path.is_file():
        raise ValueError(f"No receipt in {candidate.name}. Prepare a candidate first.")
    receipt = read_json(receipt_path)
    semver_key(receipt["version"])
    if set(receipt["inputs"]) != set(BUILD_INPUTS):
        raise ValueError("Candidate was built with different build inputs. Prepare and check a new candidate.")
    if receipt["sha256"] != fingerprints(candidate, (*RELEASE_FILES, "source.zip")):
        raise ValueError("Candidate files changed since preparation. Build a new candidate.")
    return receipt
