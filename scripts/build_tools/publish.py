"""Commit, push, and publish a previously prepared BRAT release candidate."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import sleep

from .converters import UPSTREAMS
from .project import ROOT, read_json, run_git
from .candidate import (
    BUILD_INPUTS, CONVERTER_PATHS, RELEASE_ASSETS, RELEASE_FILES, SEMVER,
    fingerprints, read_receipt, release_versions, semver_key,
)
from .upstream import UPSTREAM, work_dir


RELEASE_REPO = "cat2151/obsidian-plugin-mmlabc"
RELEASE_BRANCH = "refs/heads/main"
README_TRANSLATION_WORKFLOW = "call-translate-readme.yml"
TRANSLATION_POLL_SECONDS = 60
TRANSLATION_MAX_POLLS = 5


def git(*args):
    return run_git(ROOT, *args).decode("utf-8").strip()


def check_local_main():
    branch = git("branch", "--show-current")
    if branch != "main":
        current = branch or "ブランチを選択していない状態（detached HEAD）"
        raise ValueError(f"公開はローカルの main ブランチから実行してください。現在は {current} です。")

    status = run_git(ROOT, "status", "--porcelain=v1", "--untracked-files=all").decode("utf-8").rstrip("\r\n")
    if status:
        raise ValueError(
            "main に未コミットの変更があります。release は候補の公開用ファイルを自動でコミットして push するため、"
            "開始時点で作業ツリーに変更がないことが必要です。\n"
            f"\n{status}\n"
            "\n上の変更を確認し、リポジトリに含めるものをコミットして push してください。"
            "残りの変更も整理し、main を origin/main と同期したうえで、同じ release コマンドを再実行してください。\n"
            "判断に迷う場合は、コーディングエージェントに「現在の未コミットの変更を調べ、"
            "コミットできる変更と、修正や確認が必要な変更を報告してください」と依頼できます。"
        )


def gh(*args, **kwargs):
    return subprocess.run(["gh", *args], cwd=ROOT, check=True, encoding="utf-8", timeout=120, **kwargs)


def wait_for_readme_translation():
    endpoint = (
        f"repos/{RELEASE_REPO}/actions/workflows/{README_TRANSLATION_WORKFLOW}"
        "/runs?branch=main&per_page=100"
    )
    for attempt in range(TRANSLATION_MAX_POLLS + 1):
        result = gh("api", "--hostname", "github.com", "--paginate", "--slurp",
                    endpoint, capture_output=True)
        active = [
            run["html_url"]
            for page in json.loads(result.stdout)
            for run in page["workflow_runs"]
            if run["status"] != "completed"
        ]
        if not active:
            return
        urls = "\n".join(active)
        if attempt == TRANSLATION_MAX_POLLS:
            raise ValueError(
                "5分待っても README の自動翻訳が終了していません。"
                "終了後に同じ release コマンドを再実行してください。\n"
                f"{urls}"
            )
        print(f"README の自動翻訳を待っています（次の確認は1分後）。\n{urls}", flush=True)
        sleep(TRANSLATION_POLL_SECONDS)


def matching_release(version, marker):
    result = gh("api", "--hostname", "github.com", "--paginate", "--slurp",
                f"repos/{RELEASE_REPO}/releases?per_page=100", capture_output=True)
    found = None
    for page in json.loads(result.stdout):
        for release in page:
            tag = release["tag_name"]
            if tag == version:
                if found or marker not in (release["body"] or "").splitlines() or release["name"] != version:
                    raise ValueError(f"GitHub already has a different release for {version}")
                found = release
            elif not release["draft"] and SEMVER.fullmatch(tag) and semver_key(tag) >= semver_key(version):
                raise ValueError(f"Version {version} must sort after published version {tag}")
    return found


def release_commit(version, candidate, marker, notes, parent):
    before = {name: (ROOT / name).read_bytes() for name in RELEASE_FILES}
    after = {name: (candidate / name).read_bytes() for name in RELEASE_FILES}
    with TemporaryDirectory(prefix=".mmlabc-publish-", dir=work_dir()) as directory:
        staged = Path(directory)
        for index, (name, content) in enumerate(after.items()):
            (staged / str(index)).write_bytes(content)
        installed = []
        try:
            for index, name in enumerate(after):
                (staged / str(index)).replace(ROOT / name)
                installed.append(name)
            subprocess.run(
                ["git", "commit", "--only", "--allow-empty", "-F", "-", "--", *RELEASE_FILES],
                cwd=ROOT, input=f"Release {version}\n\n{notes}\n\n{marker}\n", encoding="utf-8", check=True,
            )
        except (OSError, subprocess.CalledProcessError, KeyboardInterrupt):
            if git("rev-parse", "HEAD") == parent:
                for name in installed:
                    path = ROOT / name
                    if path.read_bytes() == after[name]:
                        path.write_bytes(before[name])
            raise
    return git("rev-parse", "HEAD")


def verify_assets(release, candidate):
    assets = {asset["name"]: asset for asset in release["assets"]}
    for name, digest in fingerprints(candidate, RELEASE_ASSETS).items():
        asset = assets.get(name)
        if not asset or asset["state"] != "uploaded" or asset["size"] != (candidate / name).stat().st_size:
            raise ValueError(f"GitHub Release asset missing or incomplete: {name}")
        remote_digest = asset.get("digest")
        if not remote_digest:
            with TemporaryDirectory(prefix="mmlabc-release-asset-") as directory:
                gh("release", "download", release["tag_name"], "--pattern", name,
                   "--dir", directory, "--repo", f"github.com/{RELEASE_REPO}")
                remote_digest = f"sha256:{fingerprints(Path(directory), (name,))[name]}"
        if remote_digest != f"sha256:{digest}":
            raise ValueError(f"GitHub Release asset digest did not match: {name}")


def publish_release(candidate):
    receipt = read_receipt(candidate)
    version = receipt["version"]
    marker = f"Mmlabc-Candidate: {fingerprints(candidate, ('candidate.json',))['candidate.json']}"
    check_local_main()
    git("ls-files", "--error-unmatch", "--", *dict.fromkeys((*RELEASE_FILES, *BUILD_INPUTS)))

    github_urls = {f"https://github.com/{RELEASE_REPO}.git", f"https://github.com/{RELEASE_REPO}",
                   f"git@github.com:{RELEASE_REPO}.git", f"ssh://git@github.com/{RELEASE_REPO}.git"}
    if git("remote", "get-url", "origin") not in github_urls or git("remote", "get-url", "--push", "--all", "origin") not in github_urls:
        raise ValueError(f"origin fetch and push URLs must target {RELEASE_REPO}")
    permission = gh("repo", "view", f"github.com/{RELEASE_REPO}", "--json", "viewerPermission",
                    "--jq", ".viewerPermission", capture_output=True).stdout.strip()
    if permission not in {"ADMIN", "MAINTAIN", "WRITE"}:
        raise ValueError(f"GitHub CLI needs write access to {RELEASE_REPO}")

    tag_ref = f"refs/tags/{version}"
    remote_tag = git("ls-remote", "--refs", "origin", tag_ref).partition("\t")[0]
    head = git("rev-parse", "HEAD")
    resume = marker in git("log", "-1", "--format=%B").splitlines()
    release = matching_release(version, marker)
    if (remote_tag or release) and (not resume or remote_tag != head):
        raise ValueError(f"The existing remote tag or release for {version} belongs to a different commit")
    if release and not release["draft"]:
        verify_assets(release, candidate)
        print(f"Release already published: {release['html_url']}")
        return

    if not remote_tag:
        wait_for_readme_translation()
        check_local_main()
        if git("rev-parse", "HEAD") != head:
            raise ValueError("待機中にローカルの main が変わりました。同じ release コマンドを再実行してください。")

    manifest = read_json(candidate / "manifest.json")
    current = read_json(ROOT / "manifest.json")
    if not resume and semver_key(version) <= semver_key(current["version"]):
        raise ValueError(f"Version {version} must sort after the working manifest version {current['version']}")
    if manifest != {**current, "version": version}:
        raise ValueError("Plugin manifest fields changed since preparation. Build a new candidate.")
    if release_versions(version, manifest) != read_json(candidate / "versions.json"):
        raise ValueError("Compatibility versions changed since preparation. Build a new candidate.")
    inputs = dict(receipt["inputs"])
    if resume:
        inputs.update({name: receipt["sha256"][name] for name in CONVERTER_PATHS})
    if inputs != fingerprints(ROOT, BUILD_INPUTS):
        raise ValueError("Build inputs changed since preparation. Build a new candidate.")

    upstream_urls = {"obsidian-plugin-abcjs": UPSTREAM, **{name: url for name, (url, _) in UPSTREAMS.items()}}
    notes = "Upstream source baseline and converter revisions\n\n" + "\n".join(
        f"- [{name} `{revision[:12]}`]({upstream_urls[name].removesuffix('.git')}/commit/{revision})"
        for name, revision in receipt["upstreams"].items()
    )
    if not remote_tag:
        expected_base = git("rev-parse", f"{head}^") if resume else head
        remote_main = git("ls-remote", "--refs", "origin", RELEASE_BRANCH).partition("\t")[0]
        if remote_main != expected_base:
            if resume:
                raise ValueError("公開用コミットの親とリモートの main が一致しません。コミット履歴を確認してから公開を再試行してください。")
            raise ValueError("ローカルの main とリモートの main が一致しません。main を origin/main と同期してから公開を再試行してください。")
    if not resume:
        head = release_commit(version, candidate, marker, notes, head)
    for name in RELEASE_FILES:
        oid = git("hash-object", f"--path={name}", str(candidate / name))
        if git("rev-parse", f"{head}:{name}") != oid:
            raise ValueError(f"Release commit differs from the candidate: {name}")
    if not remote_tag:
        subprocess.run(
            ["git", "push", "--atomic", "--no-follow-tags", "--recurse-submodules=no", "origin",
             f"{head}:{RELEASE_BRANCH}", f"{head}:{tag_ref}"], cwd=ROOT, check=True,
        )

    repo = ("--repo", f"github.com/{RELEASE_REPO}")
    if not release:
        prerelease = ("--prerelease",) if not semver_key(version)[3] else ()
        gh("release", "create", version, "--draft", "--verify-tag", "--title", version,
           "--notes-file", "-", *prerelease, *repo, input=f"{notes}\n\n{marker}\n")
    gh("release", "upload", version, *(str(candidate / name) for name in RELEASE_ASSETS), "--clobber", *repo)
    draft = matching_release(version, marker)
    if not draft or not draft["draft"]:
        raise ValueError("Expected a draft GitHub Release after uploading assets")
    verify_assets(draft, candidate)
    gh("release", "edit", version, "--draft=false", "--verify-tag", *repo)
    published = matching_release(version, marker)
    if not published or published["draft"]:
        raise ValueError("GitHub has not confirmed the published release. Retry the same release command.")
    verify_assets(published, candidate)
    print(f"Published: {published['html_url']}")


def publish_candidate(candidate):
    lock = work_dir() / "publish.lock"
    lock.mkdir()
    try:
        publish_release(candidate)
    finally:
        lock.rmdir()
