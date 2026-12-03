"""Collect mmlabc and BRAT diagnostics from a running Obsidian desktop app."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import time


MML_PLUGIN = "music-code-blocks-mmlabc"
BRAT_PLUGIN = "obsidian42-brat"
RUNTIME_STATUS = f"""JSON.stringify({{
  vaultPath: app.vault.adapter.getBasePath(),
  plugins: [{MML_PLUGIN!r}, {BRAT_PLUGIN!r}].map(id => ({{
    id,
    enabled: app.plugins.enabledPlugins.has(id),
    loaded: Boolean(app.plugins.plugins[id])
  }}))
}})""".replace("\n", " ")



def run_cli(cli, vault, *args):
    completed = subprocess.run(
        [cli, f"vault={vault}", *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
    )
    streams = (completed.stdout.strip(), completed.stderr.strip())
    output = "\n".join(filter(None, streams))
    if completed.returncode or output.startswith(("Error:", "Command line interface is not enabled")):
        raise RuntimeError(f"{args[0]}: {output or f'exit {completed.returncode}'}")
    return output


def find_cli(explicit_path=None):
    if explicit_path:
        return explicit_path
    cli = shutil.which("obsidian")
    if cli:
        return cli
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        windows_cli = Path(local_app_data) / "Obsidian" / "Obsidian.com"
        if windows_cli.is_file():
            return str(windows_cli)
    raise ValueError("Obsidian CLI was not found. Enable it in Obsidian or pass --cli.")


def read_runtime(cli, vault):
    output = run_cli(cli, vault, "eval", f"code={RUNTIME_STATUS}")
    return json.loads(output.removeprefix("=> "))


def select_vault(cli, plugin_dir, vault=None):
    if plugin_dir.name != MML_PLUGIN or plugin_dir.parent.name != "plugins":
        raise ValueError("Set plugin_dir to the mmlabc plugin directory inside the Vault configuration directory.")
    vault_dir = plugin_dir.parents[2]
    vault = vault or vault_dir.name
    runtime = read_runtime(cli, vault)
    if Path(runtime["vaultPath"]).resolve() != vault_dir.resolve():
        raise ValueError("Obsidian CLI selected a different Vault from plugin_dir. Pass --vault with its ID.")
    mmlabc = next(plugin for plugin in runtime["plugins"] if plugin["id"] == MML_PLUGIN)
    if not mmlabc["enabled"]:
        raise ValueError("Enable mmlabc in the configured Vault before running the dry-run.")
    return vault


def diagnose(cli, vault, *, reload_mml=False, watch=0):
    if watch < 0:
        raise ValueError("--watch must be non-negative")

    def obsidian(*command):
        return run_cli(cli, vault, *command)

    def report(heading, *command):
        print(f"\n{heading}\n{obsidian(*command)}", flush=True)

    def report_state(heading):
        plugins = read_runtime(cli, vault)["plugins"]
        print(f"\n{heading}\n{json.dumps(plugins, ensure_ascii=False)}", flush=True)
        return next(plugin for plugin in plugins if plugin["id"] == MML_PLUGIN)

    report("Obsidian", "version")
    report_state("Running plugin state")
    reload_error = None
    if reload_mml or watch:
        attached_here = False
        try:
            try:
                obsidian("dev:console", "limit=1")
            except RuntimeError as error:
                if "Debugger not attached" not in str(error):
                    raise
                obsidian("dev:debug", "on")
                attached_here = True
            print("\nConsole capture is active.", flush=True)
            if reload_mml:
                try:
                    report("Reload mmlabc", "plugin:reload", f"id={MML_PLUGIN}")
                except RuntimeError as error:
                    reload_error = error
                mmlabc = report_state("Plugin state after reload")
                if reload_error is None and not mmlabc["loaded"]:
                    reload_error = RuntimeError("mmlabc is not loaded after reload.")
            if watch:
                print(f"Reproduce the problem in Obsidian within {watch} seconds.", flush=True)
                time.sleep(watch)
            report("Console errors", "dev:console", "level=error", "limit=30")
            report("Console warnings", "dev:console", "level=warn", "limit=30")
        finally:
            if attached_here:
                obsidian("dev:debug", "off")
    report("Captured JavaScript errors (includes earlier activity in Obsidian)", "dev:errors")
    if reload_error:
        raise reload_error
