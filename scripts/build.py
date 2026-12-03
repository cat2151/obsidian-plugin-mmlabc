"""Build, install and diagnose a BRAT candidate. Run with no arguments for the dry-run."""

import argparse
import subprocess

from build_tools import candidate as release_candidate
from build_tools import converters, obsidian, project, upstream
from build_tools.publish import check_local_main, publish_candidate


def print_release_guide(candidate):
    print(
        "\ndry-run が完了しました。上に表示されたビルド結果と Obsidian の診断を確認してください。\n"
        f"公開候補のファイルと参照元のリビジョンは {candidate.relative_to(project.ROOT).as_posix()} で確認できます。"
    )
    try:
        check_local_main()
    except ValueError as error:
        print(f"\n現在の状態では公開できません。{error}")
        print("\n上の問題を解消し、main を origin/main と同期してから、次のコマンドを実行してください。")
    else:
        print(
            "\n候補を公開してよければ、origin/main と同期済みの main で次のコマンドを実行してください。\n"
            "公開用ファイルのコミット、push、GitHub での公開は release が行います。"
        )
    print(f"  python scripts/build.py release {candidate.name}")


def check_vault(candidate, plugin_dir, cli, vault):
    release_candidate.read_receipt(candidate)
    vault = obsidian.select_vault(cli, plugin_dir, vault)
    print("\nInstall candidate in the configured Vault", flush=True)
    project.deploy(plugin_dir, source_dir=candidate)
    obsidian.diagnose(cli, vault, reload_mml=True)


def dry_run(version, vault, cli):
    plugin_dir = project.read_plugin_dir()
    cli = obsidian.find_cli(cli)
    vault = obsidian.select_vault(cli, plugin_dir, vault)
    candidate = release_candidate.create_candidate(version)
    try:
        check_vault(candidate, plugin_dir, cli, vault)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError):
        print(f"After fixing the Vault issue, run: python scripts/build.py check-vault {candidate.name}", flush=True)
        raise
    print_release_guide(candidate)


def make_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", help="Dry-run version (default: next patch after manifest.json)")
    parser.add_argument("--vault", help="Override the dry-run Vault name or ID")
    parser.add_argument("--cli", help="Override the dry-run Obsidian CLI executable")
    commands = parser.add_subparsers(dest="command")

    publish = commands.add_parser("release", help="Commit, push and publish a reviewed candidate")
    publish.add_argument("candidate", help="Saved candidate directory name shown by the dry-run")

    check = commands.add_parser("check-vault", help="Install and check a saved candidate again in Obsidian")
    check.add_argument("candidate", help="Saved candidate directory name shown by the dry-run")
    check.add_argument("--vault", help="Override the Vault name or ID")
    check.add_argument("--cli", help="Override the Obsidian CLI executable")

    prepare = commands.add_parser("prepare", help="Build a release candidate without a running Vault")
    prepare.add_argument("version", nargs="?", help="Release version (default: next patch after manifest.json)")

    commands.add_parser("deploy-local", help="Build this checkout and install it in the Vault")

    build = commands.add_parser("build-upstream", help="Build a specific Obsidian ABC.JS revision")
    build.add_argument("commit", help="Full upstream Git commit SHA")
    build.add_argument("name", help="New candidate directory name under .upstream/")
    build.add_argument("--no-deploy", action="store_true", help="Build without updating the Vault")

    review = commands.add_parser("review-converter", help="Compare a specific converter revision")
    review.add_argument("upstream", choices=converters.UPSTREAMS)
    review.add_argument("commit", help="Full upstream Git commit SHA")
    review.add_argument("--diff", action="store_true", help="Show the full diff")

    diagnose = commands.add_parser("diagnose", help="Inspect a running Obsidian Vault")
    diagnose.add_argument("--vault", required=True, help="Name or ID of the open Vault")
    diagnose.add_argument("--cli", help="Full path to the Obsidian CLI executable")
    diagnose.add_argument("--reload-mml", action="store_true", help="Trace one mmlabc reload")
    diagnose.add_argument("--watch", type=int, default=0, metavar="SECONDS", help="Capture console messages while reproducing a problem")
    return parser


def main():
    parser = make_parser()
    args = parser.parse_args()
    try:
        match args.command:
            case None:
                dry_run(args.version, args.vault, args.cli)
            case "release":
                publish_candidate(release_candidate.candidate_path(args.candidate))
            case "check-vault":
                candidate = release_candidate.candidate_path(args.candidate)
                plugin_dir = project.read_plugin_dir()
                cli = obsidian.find_cli(args.cli)
                check_vault(candidate, plugin_dir, cli, args.vault)
                print_release_guide(candidate)
            case "prepare":
                candidate = release_candidate.create_candidate(args.version)
                print(f"To install and check it: python scripts/build.py check-vault {candidate.name}")
            case "deploy-local":
                project.deploy_local()
            case "build-upstream":
                upstream.build_upstream(args.commit, args.name, no_deploy=args.no_deploy)
            case "review-converter":
                return converters.review_converter(args.upstream, args.commit, show_diff=args.diff)
            case "diagnose":
                obsidian.diagnose(obsidian.find_cli(args.cli), args.vault, reload_mml=args.reload_mml, watch=args.watch)
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as error:
        if args.command == "release":
            parser.exit(1, f"公開に失敗しました。{error}\n")
        parser.exit(1, f"{args.command or 'Dry-run'} failed: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Interrupted.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
