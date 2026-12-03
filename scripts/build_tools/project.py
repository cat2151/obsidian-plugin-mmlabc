"""Project paths, Git commands, and local Vault installation."""

import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import tomllib


ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "secrets" / "build.toml"
NPM = "npm.cmd" if os.name == "nt" else "npm"
PLUGIN_FILES = ("manifest.json", "styles.css", "main.js")


def run_git(directory, *args, allowed_codes=(0,)):
    result = subprocess.run(["git", *args], cwd=directory, capture_output=True, timeout=90)
    if result.returncode not in allowed_codes:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {args[0]} failed: {detail or f'exit {result.returncode}'}")
    return result.stdout


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent="\t") + "\n", encoding="utf-8")


def read_plugin_dir():
    try:
        with CONFIG.open("rb") as stream:
            value = tomllib.load(stream).get("plugin_dir")
    except FileNotFoundError as error:
        raise ValueError("Create secrets/build.toml and set plugin_dir. See README_AI.md.") from error

    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError("Set plugin_dir to an absolute path in secrets/build.toml.")
    plugin_dir = Path(value)
    if not plugin_dir.is_dir():
        raise ValueError(f"Plugin directory does not exist: {plugin_dir}")
    return plugin_dir


def deploy(plugin_dir, source_dir=ROOT):
    with TemporaryDirectory(prefix=".mmlabc-build-", dir=plugin_dir) as directory:
        staged = Path(directory)
        backups = staged / "previous"
        backups.mkdir()
        for name in PLUGIN_FILES:
            shutil.copyfile(source_dir / name, staged / name)
            current = plugin_dir / name
            if current.exists():
                shutil.copy2(current, backups / name)

        installed = []
        try:
            for name in PLUGIN_FILES:
                (staged / name).replace(plugin_dir / name)
                installed.append(name)
        except (OSError, KeyboardInterrupt):
            for name in reversed(installed):
                backup = backups / name
                if backup.exists():
                    backup.replace(plugin_dir / name)
                else:
                    (plugin_dir / name).unlink()
            raise


def deploy_local():
    plugin_dir = read_plugin_dir()
    build_plugin(ROOT)
    deploy(plugin_dir)
    print("Deployed the local build to the Vault.")


def build_plugin(directory):
    subprocess.run([NPM, "ci", "--no-audit", "--no-fund"], cwd=directory, check=True)
    subprocess.run([NPM, "run", "build"], cwd=directory, check=True)
