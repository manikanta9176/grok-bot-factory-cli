from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import yaml


API_VERSION = "botfactory/v1"
SECRET_FIELD_NAMES = {
    "apikey",
    "accesstoken",
    "clientsecret",
    "credential",
    "password",
    "privatekey",
    "refreshtoken",
    "secret",
    "secretvalue",
    "token",
}
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?$")
MAX_YAML_BYTES = 1024 * 1024
SECRET_PATTERNS = (
    re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|xox[baprs]-[A-Za-z0-9-]{16,})\b"),
    re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"),
)
ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class FactoryError(Exception):
    """Expected user-facing error."""


def read_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise FactoryError(f"Expected a YAML file at {path}.")
    try:
        with path.open("rb") as source:
            data = source.read(MAX_YAML_BYTES + 1)
        if len(data) > MAX_YAML_BYTES:
            raise FactoryError(f"YAML file exceeds 1 MiB: {path}")
        value = yaml.safe_load(data)
    except OSError as exc:
        raise FactoryError(f"Cannot read {path}: {exc}") from exc
    except (yaml.YAMLError, RecursionError) as exc:
        raise FactoryError(f"Invalid or overly nested YAML in {path}.") from exc
    if not isinstance(value, dict):
        raise FactoryError(f"{path} must contain a YAML mapping.")
    return value


def safe_repo_path(root: Path, parent: Path, value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise FactoryError(f"{label} must be a non-empty relative path.")
    candidate = Path(value)
    if candidate.is_absolute():
        raise FactoryError(f"{label} must be relative to its bot definition.")
    source = parent
    for part in candidate.parts:
        source = source / part
        if source.is_symlink():
            raise FactoryError(f"{label} must not use a symlink: {value}")
    resolved = source.resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise FactoryError(f"{label} escapes the repository: {value}") from exc
    return resolved


def load_registry(registry_path: Path) -> tuple[Path, dict[str, Any], list[dict[str, str]], list[dict[str, str]]]:
    registry_path = registry_path.resolve()
    root = registry_path.parent
    registry = read_yaml(registry_path)
    errors: list[dict[str, str]] = []

    if registry.get("apiVersion") != API_VERSION:
        errors.append({"id": "registry", "message": f"apiVersion must be {API_VERSION}."})
    if registry.get("kind") != "BotRegistry":
        errors.append({"id": "registry", "message": "kind must be BotRegistry."})

    entries = registry.get("bots")
    if not isinstance(entries, list):
        errors.append({"id": "registry", "message": "bots must be a list."})
        entries = []

    seen: set[str] = set()
    normalized: list[dict[str, str]] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append({"id": "registry", "message": f"bots[{index}] must be a mapping."})
            continue
        bot_id = entry.get("id")
        path_value = entry.get("path")
        if not isinstance(bot_id, str) or not ID_RE.fullmatch(bot_id):
            errors.append({"id": "registry", "message": f"bots[{index}].id must be a lowercase slug."})
            continue
        if bot_id in seen:
            errors.append({"id": bot_id, "message": "Duplicate bot id in registry."})
            continue
        seen.add(bot_id)
        try:
            manifest_path = safe_repo_path(root, root, path_value, f"bots[{index}].path")
        except FactoryError as exc:
            errors.append({"id": bot_id, "message": str(exc)})
            continue
        normalized.append({"id": bot_id, "path": str(manifest_path)})

    return root, registry, errors, normalized


def _walk_secret_fields(value: Any, path: str = "", seen: set[int] | None = None) -> list[str]:
    if not isinstance(value, (dict, list)):
        return []
    if seen is None:
        seen = set()
    if id(value) in seen:
        return []
    seen.add(id(value))
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = re.sub(r"[^a-z0-9]", "", str(key).lower())
            child_path = f"{path}.{key}" if path else str(key)
            if normalized in SECRET_FIELD_NAMES:
                found.append(child_path)
            found.extend(_walk_secret_fields(child, child_path, seen))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_walk_secret_fields(child, f"{path}[{index}]", seen))
    return found


def restricted_file(path: Path) -> bool:
    name = path.name.lower()
    return (
        name == ".env" or name.startswith(".env.")
        or name in {".netrc", ".npmrc", ".pypirc", "id_rsa", "id_ed25519"}
        or path.suffix.lower() in {".pem", ".key", ".p12", ".pfx"}
        or any(part.lower() in {".git", ".ssh"} or "\\" in part or ":" in part for part in path.parts[1:])
    )


def contains_known_secret(path: Path) -> bool:
    with path.open("rb") as source:
        overlap = b""
        while chunk := source.read(64 * 1024):
            data = overlap + chunk
            if any(pattern.search(data) for pattern in SECRET_PATTERNS):
                return True
            overlap = data[-512:]
    return False


def bot_files(root: Path, manifest_path: Path, spec: dict[str, Any]) -> tuple[list[Path], list[str]]:
    files: list[Path] = [manifest_path]
    errors: list[str] = []

    def add_file(value: Any, label: str) -> None:
        try:
            resolved = safe_repo_path(root, manifest_path.parent, value, label)
        except FactoryError as exc:
            errors.append(str(exc))
            return
        if not resolved.is_file():
            errors.append(f"{label} does not exist as a file: {value}")
        elif restricted_file(resolved):
            errors.append(f"{label} points to a credential file, which must not be packaged.")
        else:
            files.append(resolved)

    for field in ("instructions", "memory", "avatar", "handoff"):
        if field in spec and spec[field] is not None:
            add_file(spec[field], f"spec.{field}")

    knowledge = spec.get("knowledge", [])
    if not isinstance(knowledge, list):
        errors.append("spec.knowledge must be a list.")
    else:
        for index, value in enumerate(knowledge):
            add_file(value, f"spec.knowledge[{index}]")

    skills = spec.get("skills", [])
    if not isinstance(skills, list):
        errors.append("spec.skills must be a list of skill files or directories.")
    else:
        for index, skill in enumerate(skills):
            label = f"spec.skills[{index}]"
            try:
                resolved = safe_repo_path(root, manifest_path.parent, skill, label)
            except FactoryError as exc:
                errors.append(str(exc))
                continue
            if resolved.is_dir():
                skill_file = resolved / "SKILL.md"
                if not skill_file.is_file():
                    errors.append(f"{label} directory must contain SKILL.md.")
                    continue
                candidates = sorted(path for path in resolved.rglob("*") if path.is_symlink() or path.is_file())
                if any(path.is_symlink() or restricted_file(path) for path in candidates):
                    errors.append(f"{label} contains a symlink or restricted file, which must not be packaged.")
                    continue
                files.extend(candidates)
            elif resolved.is_file() and resolved.name == "SKILL.md":
                files.append(resolved)
            else:
                errors.append(f"{label} must point to a SKILL.md file or a directory containing one.")

    unique_files = list(dict.fromkeys(files))
    for path in unique_files:
        if restricted_file(path):
            errors.append(f"Restricted archive path: {path.relative_to(root)}")
        elif contains_known_secret(path):
            errors.append(f"Possible credential in {path.relative_to(root)}. Remove it before packaging.")
    return unique_files, errors


def inspect_bot(root: Path, bot_id: str, manifest_path: Path) -> tuple[dict[str, Any] | None, list[str], list[str], list[Path]]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        manifest = read_yaml(manifest_path)
    except FactoryError as exc:
        return None, [str(exc)], warnings, []

    metadata = manifest.get("metadata")
    spec = manifest.get("spec")
    if manifest.get("apiVersion") != API_VERSION:
        errors.append(f"apiVersion must be {API_VERSION}.")
    if manifest.get("kind") != "Bot":
        errors.append("kind must be Bot.")
    if not isinstance(metadata, dict):
        errors.append("metadata must be a mapping.")
        metadata = {}
    if not isinstance(spec, dict):
        errors.append("spec must be a mapping.")
        spec = {}

    if metadata.get("id") != bot_id:
        errors.append(f"metadata.id must match registry id {bot_id}.")
    if not isinstance(metadata.get("name"), str) or not metadata.get("name", "").strip():
        errors.append("metadata.name is required.")
    if not isinstance(metadata.get("version"), str) or not VERSION_RE.fullmatch(metadata.get("version", "")):
        errors.append("metadata.version must use semantic version form, such as 0.1.0.")
    if not isinstance(spec.get("provider"), str) or not spec.get("provider", "").strip():
        errors.append("spec.provider is required.")
    if not isinstance(spec.get("role"), str) or not spec.get("role", "").strip():
        errors.append("spec.role is required.")
    if not spec.get("instructions"):
        errors.append("spec.instructions is required.")

    for field in ("skills", "knowledge", "integrations", "routines"):
        if field in spec and not isinstance(spec[field], list):
            errors.append(f"spec.{field} must be a list.")

    routines = spec.get("routines", [])
    if isinstance(routines, list):
        for index, routine in enumerate(routines):
            if not isinstance(routine, dict):
                errors.append(f"spec.routines[{index}] must be a mapping.")
                continue
            for required in ("name", "trigger", "instruction"):
                if not isinstance(routine.get(required), str) or not routine[required].strip():
                    errors.append(f"spec.routines[{index}].{required} is required.")

    approvals = spec.get("approval_required", [])
    if not isinstance(approvals, list) or any(not isinstance(item, str) or not item.strip() for item in approvals):
        errors.append("spec.approval_required must be a list of non-empty strings.")

    secret_fields = _walk_secret_fields(manifest)
    if secret_fields:
        errors.append("Credential-like fields are not allowed in manifests: " + ", ".join(secret_fields))

    files, file_errors = bot_files(root, manifest_path, spec)
    errors.extend(file_errors)

    if spec.get("provider") == "grok":
        warnings.append(
            "Grok template import is a partial copy; account logins, conversation history, "
            "computer state, and custom MCP/script setup need separate handling."
        )
    if spec.get("routines"):
        warnings.append("Routines are recorded as portable intent; each provider needs its own setup.")
    if spec.get("approval_required"):
        warnings.append("Approval rules are descriptive until mapped to provider-specific controls.")

    return manifest, errors, warnings, files


def registry_arg(path: str) -> Path:
    candidate = Path(path)
    if candidate.is_dir():
        candidate = candidate / "registry.yaml"
    return candidate


def command_list(args: argparse.Namespace) -> int:
    root, _registry, errors, bots = load_registry(registry_arg(args.registry))
    if errors:
        for issue in errors:
            print(f"ERROR [{issue['id']}]: {issue['message']}")
        return 1
    if not bots:
        print("No bots are registered yet.")
        return 0
    for entry in bots:
        manifest = read_yaml(Path(entry["path"]))
        metadata = manifest.get("metadata")
        spec = manifest.get("spec")
        if not isinstance(metadata, dict) or not isinstance(spec, dict):
            raise FactoryError(f"Invalid metadata or spec in {entry['path']}.")
        print("{:<24} {:<28} {:<10} {}".format(
            entry["id"],
            str(metadata.get("name", "(unnamed)"))[:28],
            str(metadata.get("version", "?")),
            str(spec.get("provider", "?")),
        ))
    return 0


def command_validate(args: argparse.Namespace) -> int:
    root, _registry, registry_errors, bots = load_registry(registry_arg(args.registry))
    failures = list(registry_errors)
    for issue in registry_errors:
        print(f"ERROR [{issue['id']}]: {issue['message']}")

    for entry in bots:
        manifest, errors, warnings, _files = inspect_bot(root, entry["id"], Path(entry["path"]))
        for message in errors:
            print(f"ERROR [{entry['id']}]: {message}")
        for message in warnings:
            print(f"NOTE  [{entry['id']}]: {message}")
        if not errors:
            name = manifest.get("metadata", {}).get("name", entry["id"]) if manifest else entry["id"]
            print(f"OK    [{entry['id']}]: {name}")
        failures.extend({"id": entry["id"], "message": message} for message in errors)

    if failures:
        print(f"Validation failed with {len(failures)} error(s).")
        return 1
    print(f"Validated {len(bots)} bot definition(s).")
    return 0


def command_create(args: argparse.Namespace) -> int:
    root, registry, registry_errors, bots = load_registry(registry_arg(args.registry))
    if registry_errors:
        for issue in registry_errors:
            print(f"ERROR [{issue['id']}]: {issue['message']}")
        return 1
    if not ID_RE.fullmatch(args.id):
        print("Bot id must be a lowercase slug, for example log-reviewer.")
        return 2
    if any(entry["id"] == args.id for entry in bots):
        print(f"Bot id already exists: {args.id}")
        return 2
    if not VERSION_RE.fullmatch(args.version):
        print("Version must use semantic version form, such as 0.1.0.")
        return 2
    bot_dir = safe_repo_path(root, root, f"bots/{args.id}", "bot directory")
    if bot_dir.exists():
        print(f"Bot directory already exists: {bot_dir}")
        return 2

    bot_dir.mkdir(parents=True)
    (bot_dir / "instructions.md").write_text(
        "# " + args.name + "\n\nDescribe the bot's job, inputs, workflow, output, and boundaries.\n",
        encoding="utf-8",
    )
    manifest = {
        "apiVersion": API_VERSION,
        "kind": "Bot",
        "metadata": {"id": args.id, "name": args.name, "version": args.version},
        "spec": {
            "provider": args.provider,
            "role": "Describe the role this bot performs.",
            "instructions": "instructions.md",
            "skills": [],
            "knowledge": [],
            "integrations": [],
            "routines": [],
            "approval_required": ["External messages", "Production changes"],
        },
    }
    manifest_path = bot_dir / "bot.yaml"
    manifest_path.write_text(yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True), encoding="utf-8")

    entries = registry.get("bots", [])
    entries.append({"id": args.id, "path": f"bots/{args.id}/bot.yaml"})
    registry["bots"] = entries
    registry_arg(args.registry).write_text(yaml.safe_dump(registry, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"Created bots/{args.id}/bot.yaml and registered {args.id}.")
    return 0


def command_diff(args: argparse.Namespace) -> int:
    root, _registry, errors, bots = load_registry(registry_arg(args.registry))
    if errors:
        for issue in errors:
            print(f"ERROR [{issue['id']}]: {issue['message']}")
        return 1
    entry = next((item for item in bots if item["id"] == args.id), None)
    if entry is None:
        print(f"Unknown bot id: {args.id}")
        return 2
    relative = Path(entry["path"]).relative_to(root)
    bot_dir = relative.parent
    try:
        base_check = subprocess.run(
            ["git", "rev-parse", "--verify", "--end-of-options", args.base + "^{commit}"],
            cwd=root,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        print(f"Could not run git: {exc}")
        return 1
    if base_check.returncode:
        print(f"Git ref not found: {args.base}")
        return 2
    result = subprocess.run(
        ["git", "diff", "--no-ext-diff", base_check.stdout.strip(), "--", str(bot_dir)],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        print(result.stderr.strip() or "git diff failed.")
        return result.returncode
    print(result.stdout or f"No tracked changes for {args.id} relative to {args.base}.")
    return 0


def command_pack(args: argparse.Namespace) -> int:
    registry_path = registry_arg(args.registry)
    root, _registry, registry_errors, bots = load_registry(registry_path)
    if registry_errors:
        for issue in registry_errors:
            print(f"ERROR [{issue['id']}]: {issue['message']}")
        return 1
    entry = next((item for item in bots if item["id"] == args.id), None)
    if entry is None:
        print(f"Unknown bot id: {args.id}")
        return 2
    manifest_path = Path(entry["path"])
    manifest, errors, warnings, files = inspect_bot(root, args.id, manifest_path)
    if errors:
        for message in errors:
            print(f"ERROR [{args.id}]: {message}")
        return 1
    assert manifest is not None

    output = Path(args.out).expanduser()
    if not output.is_absolute():
        output = (Path.cwd() / output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata = manifest.get("metadata", {})
    spec = manifest.get("spec", {})
    portable_items = spec.get("portable_exclusions", [])
    lines = [
        f"# {metadata.get('name', args.id)} portability notes",
        "",
        "This archive contains the source-controlled definition and referenced files.",
        "It is not a provider-native backup and does not create a bot by itself.",
        "",
        "After importing or creating the bot, reconnect the required apps and review",
        "provider-specific permissions, routines, and approval settings.",
        "",
        "## Items to set up separately",
        "",
    ]
    integrations = spec.get("integrations", [])
    if isinstance(integrations, list) and integrations:
        lines.extend(f"- Connect: {item}" for item in integrations)
    else:
        lines.append("- No integrations are listed.")
    if isinstance(portable_items, list) and portable_items:
        lines.extend(f"- Not included: {item}" for item in portable_items)
    else:
        lines.extend([
            "- Conversation history, account logins, and computer state are not packaged.",
            "- Provider-specific plugins, MCP servers, and secrets require separate setup.",
        ])
    lines.extend([
        "",
        "## Provider notes",
        "",
        *[f"- {warning}" for warning in warnings],
        "",
        "Never add credentials to this archive or the source repository.",
        "",
    ])

    if output.resolve() in [*files, registry_path.resolve()] or restricted_file(output.resolve()):
        raise FactoryError("Choose an output path separate from the source files.")
    registry_entry = {"id": args.id, "path": manifest_path.relative_to(root).as_posix()}
    bundle_registry = {"apiVersion": API_VERSION, "kind": "BotRegistry", "bots": [registry_entry]}
    notes_path = manifest_path.parent / "PORTABILITY.md"
    if notes_path in files or root / "registry.yaml" in files:
        raise FactoryError("A source file conflicts with a generated bundle file.")
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        staged = Path(staging) / "bundle.zip"
        with zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                entry = zipfile.ZipInfo(path.relative_to(root).as_posix())
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.external_attr = 0o100644 << 16
                with path.open("rb") as source, archive.open(entry, "w", force_zip64=True) as target:
                    shutil.copyfileobj(source, target)
            archive.writestr(zipfile.ZipInfo("registry.yaml"), yaml.safe_dump(bundle_registry, sort_keys=False))
            archive.writestr(zipfile.ZipInfo(notes_path.relative_to(root).as_posix()), "\n".join(lines))
        staged.replace(output)

    print(f"Packaged {args.id} to {output}")
    return 0


def command_push(args: argparse.Namespace) -> int:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", args.repo):
        raise FactoryError("Use --repo OWNER/REPO for a repository on GitHub.com.")
    if args.repo.rsplit("/", 1)[1] in {".", ".."} or not ID_RE.fullmatch(args.id):
        raise FactoryError("Use a valid repository name and a lowercase bot id.")

    def run(*command: str, cwd: Path | None = None) -> str:
        env = {**os.environ, "GH_HOST": "github.com"} if command[0] == "gh" else None
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)
        if result.returncode:
            raise FactoryError(result.stderr.strip() or f"{command[0]} exited with {result.returncode}.")
        return result.stdout.strip()

    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory)
        bundle = stage / f"{args.id}.zip"
        result = command_pack(argparse.Namespace(id=args.id, registry=args.registry, out=str(bundle)))
        if result:
            return result

        if args.dry_run:
            print(f"Destination: {args.repo}")
            print(f"Repository: {'create private' if args.create_private else 'use existing'}")
            with zipfile.ZipFile(bundle) as archive:
                for name in archive.namelist():
                    print(f"  {name}")
            return 0

        if args.create_private:
            run("gh", "repo", "create", args.repo, "--private")
        def check_destination() -> None:
            repo = json.loads(run("gh", "repo", "view", args.repo, "--json", "nameWithOwner,visibility"))
            if repo["nameWithOwner"].lower() != args.repo.lower():
                raise FactoryError("The repository was renamed or moved. Confirm its current owner and name.")
            if repo["visibility"] != "PRIVATE" and not args.allow_nonprivate:
                raise FactoryError("The destination is not private. Use --allow-nonprivate to confirm this destination.")

        check_destination()

        checkout = stage / "repository"
        run("gh", "repo", "clone", f"https://github.com/{args.repo}", str(checkout))
        bundles = checkout / "bot-bundles"
        target = bundles / bundle.name
        if bundles.is_symlink() or target.is_symlink() or (target.exists() and not target.is_file()):
            raise FactoryError("The destination bundle path conflicts with an existing repository entry.")
        bundles.mkdir(exist_ok=True)
        relative = target.relative_to(checkout).as_posix()
        shutil.copyfile(bundle, target)
        run("git", "add", "--", relative, cwd=checkout)
        if not run("git", "diff", "--cached", "--name-only", cwd=checkout):
            print(f"{args.repo} already has this bundle.")
            return 0
        run("git", "commit", "-m", f"Update {args.id} bot bundle", cwd=checkout)
        branch = run("git", "branch", "--show-current", cwd=checkout)
        check_destination()
        run("git", "push", "origin", f"HEAD:refs/heads/{branch}", cwd=checkout)
        print(f"Pushed {relative} to {args.repo} ({branch}).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="botfactory",
        description="Version and package portable AI bot definitions.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="List bots in the registry.")
    list_parser.add_argument("--registry", default="registry.yaml", help="Registry file or repository directory.")
    list_parser.set_defaults(handler=command_list)

    validate_parser = subparsers.add_parser("validate", help="Validate registry entries, files, and manifests.")
    validate_parser.add_argument("--registry", default="registry.yaml", help="Registry file or repository directory.")
    validate_parser.set_defaults(handler=command_validate)

    create_parser = subparsers.add_parser("create", help="Scaffold and register a bot definition.")
    create_parser.add_argument("id", help="Lowercase slug, for example log-reviewer.")
    create_parser.add_argument("--name", required=True, help="Display name.")
    create_parser.add_argument("--provider", default="grok", help="Primary target provider.")
    create_parser.add_argument("--version", default="0.1.0", help="Initial semantic version.")
    create_parser.add_argument("--registry", default="registry.yaml", help="Registry file or repository directory.")
    create_parser.set_defaults(handler=command_create)

    diff_parser = subparsers.add_parser("diff", help="Show tracked changes for one bot against a Git ref.")
    diff_parser.add_argument("id", help="Registered bot id.")
    diff_parser.add_argument("--base", default="HEAD", help="Git ref to compare against.")
    diff_parser.add_argument("--registry", default="registry.yaml", help="Registry file or repository directory.")
    diff_parser.set_defaults(handler=command_diff)

    pack_parser = subparsers.add_parser("pack", help="Build a portable ZIP archive for one bot.")
    pack_parser.add_argument("id", help="Registered bot id.")
    pack_parser.add_argument("--out", default="dist", help="ZIP file path or output directory.")
    pack_parser.add_argument("--registry", default="registry.yaml", help="Registry file or repository directory.")
    pack_parser.set_defaults(handler=command_pack)

    push_parser = subparsers.add_parser("push", help="Push a bot bundle to a GitHub repository.")
    push_parser.add_argument("id", help="Registered bot id.")
    push_parser.add_argument("--repo", required=True, metavar="OWNER/REPO", help="Destination on GitHub.com.")
    push_parser.add_argument("--create-private", action="store_true", help="Create the destination as a new private repository.")
    push_parser.add_argument("--allow-nonprivate", action="store_true", help="Allow a public or internal destination.")
    push_parser.add_argument("--dry-run", action="store_true", help="List bundle contents and destination without contacting GitHub.")
    push_parser.add_argument("--registry", default="registry.yaml", help="Registry file or repository directory.")
    push_parser.set_defaults(handler=command_push)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "pack" and Path(args.out).suffix.lower() != ".zip":
        args.out = str(Path(args.out) / f"{args.id}.zip")
    try:
        result = args.handler(args)
    except (FactoryError, OSError, UnicodeError, RecursionError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        result = 1
    raise SystemExit(result)
