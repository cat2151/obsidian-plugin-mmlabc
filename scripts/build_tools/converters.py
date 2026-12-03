"""Fetch and compare upstream MML and chord converters."""

from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from .project import ROOT, run_git


UPSTREAMS = {
    "mml2abc": ("https://github.com/cat2151/mml2abc.git", "mml2abc.mjs"),
    "chord2mml": ("https://github.com/cat2151/chord2mml.git", "chord2mml.js"),
}

# Run the same MML and chord conversion calls as main.ts, then parse the ABC.
SMOKE_TEST = r"""
const { createRequire } = require('node:module');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const [packageFile, currentDir, candidateDir] = process.argv.slice(2);
const abcjs = createRequire(packageFile)('abcjs');
globalThis.self = globalThis;

async function loadConverters(directory) {
  const mml = await import(pathToFileURL(path.join(directory, 'mml2abc.mjs')).href);
  const { chord2mml } = require(path.join(directory, 'chord2mml.js'));
  return { mml, chord2mml };
}

function convert({ mml, chord2mml }, kind, input, expectedNotes) {
  const abc = mml.parse(kind === 'mml' ? input : chord2mml.parse(input));
  if (typeof abc !== 'string' || !abc.trim()) throw Error('No ABC text returned');
  const tune = abcjs.parseOnly(abc)[0];
  if (tune?.warnings?.length) throw Error(tune.warnings.join(' '));
  const notes = (tune?.lines ?? [])
    .flatMap(line => line.staff ?? [])
    .flatMap(staff => staff.voices.flat())
    .filter(event => event.pitches?.length);
  if (notes.length !== expectedNotes) {
    throw Error(`Expected ${expectedNotes} note events, got ${notes.length}`);
  }
  return abc;
}

async function main() {
  const [current, candidate] = await Promise.all([currentDir, candidateDir].map(loadConverters));
  for (const [kind, input, expectedNotes] of [
    ['mml', 'cde', 3],
    ['chord', 'C F', 2],
    ['chord', 'V7 I', 2],
  ]) {
    const label = `${kind} ${JSON.stringify(input)}`;
    try {
      const baseline = convert(current, kind, input, expectedNotes);
      const converted = convert(candidate, kind, input, expectedNotes);
      const comparison = baseline === converted ? 'same ABC' : 'changed ABC';
      console.log(`PASS ${label}: ${expectedNotes} note events, ${comparison}`);
      if (baseline !== converted) {
        console.log(`  Current:   ${JSON.stringify(baseline)}`);
        console.log(`  Candidate: ${JSON.stringify(converted)}`);
      }
    } catch (error) {
      console.error(`FAIL ${label}: ${error.message}`);
      process.exitCode = 1;
    }
  }
}

main().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
"""


def check_conversions(package_file, current_dir, candidate_dir, *, cwd=None):
    return subprocess.run(
        ["node", "-", str(package_file), str(current_dir), str(candidate_dir)],
        cwd=cwd,
        input=SMOKE_TEST,
        encoding="utf-8",
        timeout=30,
    )


def review_converter(upstream_name, commit, *, show_diff=False):
    if not re.fullmatch(r"[0-9a-fA-F]{40}", commit):
        raise ValueError("commit must be a full 40-character SHA")

    url, filename = UPSTREAMS[upstream_name]
    with TemporaryDirectory(prefix="mmlabc-upstream-") as directory:
        scratch = Path(directory)
        run_git(scratch, "clone", "--quiet", "--no-checkout", url, "upstream")
        upstream = scratch / "upstream"
        commit = run_git(upstream, "rev-parse", "--verify", f"{commit}^{{commit}}").decode().strip()
        candidate = run_git(upstream, "cat-file", "blob", f"{commit}:dist/{filename}")

        current_dir = scratch / "current"
        candidate_dir = scratch / "candidate"
        current_dir.mkdir()
        candidate_dir.mkdir()
        for _, artifact in UPSTREAMS.values():
            shutil.copyfile(ROOT / "mml" / artifact, current_dir / artifact)
            if artifact != filename:
                shutil.copyfile(current_dir / artifact, candidate_dir / artifact)
        (candidate_dir / filename).write_bytes(candidate)

        print(f"Upstream: {upstream_name} {commit}", flush=True)
        print(f"Source: dist/{filename} | Current: mml/{filename}", flush=True)
        show_converter_diff(scratch, f"current/{filename}", f"candidate/{filename}", show_diff=show_diff)
        print("\nConversion checks", flush=True)
        return check_conversions(
            ROOT / "package.json", current_dir, candidate_dir, cwd=scratch
        ).returncode


def show_converter_diff(directory, current, candidate, *, show_diff=False):
    diff_args = ("diff", "--no-index", "--no-color", "--no-ext-diff")
    paths = ("--", current, candidate)
    statistics = run_git(directory, *diff_args, "--shortstat", *paths, allowed_codes=(0, 1))
    print(statistics.decode("utf-8", errors="replace").strip() or "Files are identical.", flush=True)
    if show_diff and statistics:
        diff = run_git(directory, *diff_args, *paths, allowed_codes=(0, 1))
        print(diff.decode("utf-8", errors="replace"), end="", flush=True)
