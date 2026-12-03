"""Apply the mmlabc patch and build an Obsidian ABC.JS revision."""

import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .project import PLUGIN_FILES, ROOT, build_plugin, deploy, read_json, read_plugin_dir, run_git, write_json


UPSTREAM = "https://github.com/abcjs-music/obsidian-plugin-abcjs.git"
UPSTREAM_BASE = "646eb598df37507c2f7919609b3a30690c651e3d"
UPSTREAM_WORK_DIR = ROOT / ".upstream"
PATCH = ROOT / "patches" / "obsidian-abcjs-main.patch"
CONVERTER_FILES = ("chord2mml.js", "chord2mml.d.ts", "mml2abc.mjs", "mml2abc.d.mts")
MANIFEST_FIELDS = ("id", "name", "description", "author", "authorUrl")


def apply_mmlabc(candidate):
    subprocess.run(
        ["git", "-c", "core.whitespace=cr-at-eol", "apply", "--3way", str(PATCH)],
        cwd=candidate, check=True,
    )
    subprocess.run(["git", "restore", "--staged", "--", "main.ts"], cwd=candidate, check=True)

    converter_directory = candidate / "mml"
    converter_directory.mkdir()
    for name in CONVERTER_FILES:
        shutil.copyfile(ROOT / "mml" / name, converter_directory / name)

    manifest_path = candidate / "manifest.json"
    manifest = read_json(manifest_path)
    local_manifest = read_json(ROOT / "manifest.json")
    manifest.update({name: local_manifest[name] for name in (*MANIFEST_FIELDS, "version")})
    write_json(manifest_path, manifest)


def build_candidate(commit, destination):
    if os.path.lexists(destination):
        raise FileExistsError(f"Output path already exists: {destination}")

    with TemporaryDirectory(prefix=".mmlabc-clone-", dir=destination.parent) as directory:
        candidate = Path(directory) / "candidate"
        subprocess.run(
            ["git", "clone", "--no-checkout", "--config", "core.autocrlf=false", UPSTREAM, str(candidate)],
            check=True,
        )
        revision = run_git(candidate, "rev-parse", "--verify", f"{commit}^{{commit}}").decode().strip()
        subprocess.run(["git", "checkout", "--detach", revision], cwd=candidate, check=True)
        apply_mmlabc(candidate)
        build_plugin(candidate)

        for filename in PLUGIN_FILES:
            artifact = candidate / filename
            if not artifact.is_file() or artifact.stat().st_size == 0:
                raise ValueError(f"Missing or empty plugin artifact: {filename}")
        if os.path.lexists(destination):
            raise FileExistsError(f"Output path already exists: {destination}")
        candidate.rename(destination)
    return revision


def work_dir():
    UPSTREAM_WORK_DIR.mkdir(exist_ok=True)
    if UPSTREAM_WORK_DIR.resolve(strict=True) != UPSTREAM_WORK_DIR:
        raise ValueError(f"Work directory must resolve to {UPSTREAM_WORK_DIR}")
    return UPSTREAM_WORK_DIR


def build_upstream(commit, name, *, no_deploy=False):
    if not re.fullmatch(r"[0-9a-fA-F]{40}", commit):
        raise ValueError("commit must be a full 40-character SHA")
    if not name or name.endswith((" ", ".")) or any(char in name for char in "/\\:"):
        raise ValueError("name must be a directory name under .upstream/, without a path")

    plugin_dir = None if no_deploy else read_plugin_dir()
    destination = work_dir() / name
    build_candidate(commit.lower(), destination)
    print(f"Built mmlabc candidate in {destination}", flush=True)
    if plugin_dir is not None:
        deploy(plugin_dir, source_dir=destination)
        print("Deployed the upstream build to the Vault.")
