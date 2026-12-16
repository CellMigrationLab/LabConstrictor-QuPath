#!/usr/bin/env python3
"""Keep a QuPath extension catalogue (catalog.json) in step with the published releases of an extension.

Used by .github/workflows/qupath-catalog.yml after a release is published; tested by tests/test_qupath_catalog.py.
Standard library only.

The rules follow what QuPath 0.7.0 actually does with a catalogue (extension-manager 1.1.1) and the official model
(https://github.com/qupath/extension-catalog-model), taking the stricter of the two:

- A release name must be exactly vMAJOR.MINOR.PATCH or vMAJOR.MINOR.PATCH-rcN, without leading zeros. QuPath reads any
  other text after the version as nothing (v0.1.0-alpha.7 becomes v0.1.0), records the installed version in that short
  form, and then no longer finds the installed release in the catalogue, so it offers no updates.
- QuPath preselects the first compatible release of the list in its install dialog, so releases are kept newest first.
- main_url and homepage must be https addresses on github.com.

Commands (exit codes: 0 done, 2 invalid catalogue, 3 conflict, 4 bad input, 5 git failure, 6 gave up after retries):

  check-tag TAG                         is TAG a release name QuPath can handle?
  validate CATALOG                      check a catalog.json file
  add CATALOG --extension N --tag T --url U --qupath-version V
                                        add release T of extension N (no change when it is already there, identical)
  sync --repo DIR [--branch main] [--path catalog.json] --extension N --tag T --url U --qupath-version V
                                        add, commit and push to the clone in DIR, retrying on concurrent pushes (never forces)
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlsplit

# A release name: canonical, so that QuPath's Version.toString() gives back the same text (see the module notes).
RELEASE_NAME = re.compile(r"^v(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-rc(0|[1-9]\d*))?$")
# A version in a version_range: minor and patch may be left out (v0.7 means every v0.7.x).
RANGE_VERSION = re.compile(r"^v(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?(?:\.(0|[1-9]\d*))?(?:-rc(0|[1-9]\d*))?$")
# What QuPath is released as: 0.7.0, or v0.7.0; release candidates as 0.7.0-rc1.
QUPATH_VERSION = re.compile(r"^v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-rc(0|[1-9]\d*))?$")
DEPENDENCY_HOSTS = ("github.com", "maven.scijava.org", "repo1.maven.org")

EXIT_INVALID, EXIT_CONFLICT, EXIT_INPUT, EXIT_GIT, EXIT_GAVE_UP = 2, 3, 4, 5, 6


class CatalogError(Exception):
    """A problem that stops the update; exit_code says which kind."""

    def __init__(self, message: str, exit_code: int):
        super().__init__(message)
        self.exit_code = exit_code


# ----------------------------------------------------------------------------------------------------------------------
# Versions, compared exactly as QuPath's qupath.ext.extensionmanager.core.Version does.

def parse_version(text: str) -> tuple[int, int, int, int]:
    """(major, minor, patch, rc); -1 for a part that is not given (rc -1: not a release candidate)."""
    m = RANGE_VERSION.match(text)
    if not m:
        raise ValueError(f"{text!r} is not a version of the form vMAJOR.MINOR.PATCH or vMAJOR.MINOR.PATCH-rcN")
    return tuple(-1 if g is None else int(g) for g in m.groups())  # type: ignore[return-value]


def compare_versions(a: str, b: str) -> int:
    """Negative, zero or positive, like QuPath's Version.compareTo: a missing minor or patch matches any value."""
    (ma, na, pa, ra), (mb, nb, pb, rb) = parse_version(a), parse_version(b)
    if ma != mb:
        return ma - mb
    if na < 0 or nb < 0:
        return 0
    if na != nb:
        return na - nb
    if pa < 0 or pb < 0:
        return 0
    if pa != pb:
        return pa - pb
    if ra != -1 and rb != -1:
        return ra - rb
    if ra != -1:
        return -1
    if rb != -1:
        return 1
    return 0


def check_tag(tag: str) -> str:
    """'stable' or 'release candidate'; CatalogError (bad input) when QuPath could not handle the name."""
    m = RELEASE_NAME.match(tag)
    if not m:
        raise CatalogError(
            f"The tag {tag!r} cannot be a release in a QuPath catalogue. QuPath only understands vMAJOR.MINOR.PATCH "
            f"(for example v0.2.0) and vMAJOR.MINOR.PATCH-rcN (for example v0.2.0-rc1). It reads anything else after the "
            f"version as nothing (v0.1.0-alpha.8 becomes v0.1.0), so it could not tell such releases apart, would not "
            f"offer them as updates, and would forget that they are installed.",
            EXIT_INPUT,
        )
    return "release candidate" if m.group(4) is not None else "stable"


def version_range_for(qupath_version: str) -> dict:
    """The compatibility of a release built and tested with QuPath X.Y.Z: from vX.Y.Z to every vX.Y.* (QuPath's patch
    releases keep the extension API; a new minor version may change it, so it needs a new tested release)."""
    m = QUPATH_VERSION.match(qupath_version.strip())
    if not m:
        raise CatalogError(f"{qupath_version!r} is not a QuPath version of the form 0.7.0", EXIT_INPUT)
    major, minor, patch, rc = m.groups()
    low = f"v{major}.{minor}.{patch}" + (f"-rc{rc}" if rc is not None else "")
    return {"min": low, "max": f"v{major}.{minor}"}


# ----------------------------------------------------------------------------------------------------------------------
# Validation of a whole catalogue.

def _check_https_url(value, where: str, hosts=("github.com",), repo_path=False) -> list[str]:
    if not isinstance(value, str) or not value:
        return [f"{where} must be a non-empty text"]
    parts = urlsplit(value)
    problems = []
    if parts.scheme != "https":
        problems.append(f"{where} must use https: {value}")
    if parts.hostname not in hosts:
        problems.append(f"{where} must be on {' or '.join(hosts)}: {value}")
    if repo_path and not re.match(r"^/[0-9A-Za-z]+[^/]*/[0-9A-Za-z][^/]*", parts.path):
        problems.append(f"{where} must point to a GitHub repository (https://github.com/<owner>/<repository>/...): {value}")
    return problems


def _check_text(obj: dict, key: str, where: str) -> list[str]:
    if key not in obj:
        return [f"{where} has no '{key}'"]
    if not isinstance(obj[key], str) or not obj[key].strip():
        return [f"{where}: '{key}' must be a non-empty text"]
    return []


def _check_version_range(vr, where: str) -> list[str]:
    if not isinstance(vr, dict):
        return [f"{where} has no 'version_range' object"]
    problems = []
    if "min" not in vr:
        problems.append(f"{where}: version_range has no 'min'")
    for key in ("min", "max"):
        if key in vr and vr[key] is not None and (not isinstance(vr[key], str) or not RANGE_VERSION.match(vr[key])):
            problems.append(f"{where}: version_range '{key}' {vr[key]!r} is not of the form vMAJOR[.MINOR[.PATCH]][-rcN]")
    excludes = vr.get("excludes")
    if excludes is not None and (not isinstance(excludes, list)
                                 or not all(isinstance(x, str) and RANGE_VERSION.match(x) for x in excludes)):
        problems.append(f"{where}: version_range 'excludes' must be a list of versions")
        excludes = None
    if problems:
        return problems
    low, high = vr["min"], vr.get("max")
    if high is not None and compare_versions(low, high) > 0:
        problems.append(f"{where}: version_range min {low} is above max {high}")
    for x in excludes or []:
        if compare_versions(low, x) > 0 or (high is not None and compare_versions(x, high) > 0):
            problems.append(f"{where}: version_range excludes {x}, which is outside min..max")
    return problems


def validate_catalog(catalog) -> tuple[list[str], list[str]]:
    """(problems, warnings) of a parsed catalogue. Problems make QuPath reject or misread it; warnings do not."""
    problems: list[str] = []
    warnings: list[str] = []
    if not isinstance(catalog, dict):
        return ["the catalogue must be a JSON object"], warnings
    problems += _check_text(catalog, "name", "the catalogue")
    if "description" not in catalog or not isinstance(catalog["description"], str):
        problems.append("the catalogue has no 'description' text")
    extensions = catalog.get("extensions")
    if not isinstance(extensions, list):
        return problems + ["the catalogue has no 'extensions' list"], warnings
    names = [e.get("name") for e in extensions if isinstance(e, dict)]
    for dup in sorted({n for n in names if isinstance(n, str) and names.count(n) > 1}):
        problems.append(f"two extensions are called {dup!r}; QuPath rejects a catalogue with duplicate extension names")
    for i, ext in enumerate(extensions):
        where = f"extension {i + 1}" + (f" ({ext.get('name')!r})" if isinstance(ext, dict) and ext.get("name") else "")
        if not isinstance(ext, dict):
            problems.append(f"{where} must be a JSON object")
            continue
        for key in ("name", "author"):
            problems += _check_text(ext, key, where)
        if "description" not in ext or not isinstance(ext["description"], str):
            problems.append(f"{where} has no 'description' text")
        problems += _check_https_url(ext.get("homepage"), f"{where}: homepage", repo_path=True)
        if "starred" in ext and not isinstance(ext["starred"], bool):
            problems.append(f"{where}: 'starred' must be true or false")
        releases = ext.get("releases")
        if not isinstance(releases, list):
            problems.append(f"{where} has no 'releases' list")
            continue
        seen_names, seen_urls, ordered = {}, {}, []
        for j, rel in enumerate(releases):
            rwhere = f"{where}, release {j + 1}" + (f" ({rel.get('name')!r})" if isinstance(rel, dict) and rel.get("name") else "")
            if not isinstance(rel, dict):
                problems.append(f"{rwhere} must be a JSON object")
                continue
            name = rel.get("name")
            if not isinstance(name, str) or not RELEASE_NAME.match(name):
                problems.append(f"{rwhere}: the name must be exactly vMAJOR.MINOR.PATCH or vMAJOR.MINOR.PATCH-rcN "
                                f"(QuPath would read {name!r} as a different version and lose track of it once installed)")
            else:
                if name in seen_names:
                    problems.append(f"{rwhere}: the name {name} is listed twice")
                seen_names[name] = j
                ordered.append(name)
            problems += _check_https_url(rel.get("main_url"), f"{rwhere}: main_url", repo_path=True)
            url = rel.get("main_url")
            if isinstance(url, str):
                if "/releases/latest/" in url:
                    problems.append(f"{rwhere}: main_url must name the version, not the moving 'latest' address: {url}")
                if url in seen_urls:
                    problems.append(f"{rwhere}: main_url is the same as in release {seen_urls[url] + 1}: {url}")
                seen_urls[url] = j
            for key in ("required_dependency_urls", "optional_dependency_urls", "javadoc_urls"):
                if key in rel and rel[key] is not None:
                    if not isinstance(rel[key], list):
                        problems.append(f"{rwhere}: '{key}' must be a list of addresses")
                    else:
                        for u in rel[key]:
                            problems += _check_https_url(u, f"{rwhere}: {key}", hosts=DEPENDENCY_HOSTS)
            problems += _check_version_range(rel.get("version_range"), rwhere)
        if ordered != sorted(ordered, key=_SortKey, reverse=True):
            warnings.append(f"{where}: the releases are not listed newest first; QuPath preselects the first compatible "
                            f"one in its install dialog")
    return problems, warnings


class _SortKey:
    """Sort key for release names, ordered as QuPath orders them."""

    def __init__(self, name: str):
        self.name = name

    def __lt__(self, other: "_SortKey") -> bool:
        return compare_versions(self.name, other.name) < 0

    def __eq__(self, other) -> bool:
        return compare_versions(self.name, other.name) == 0


def load_catalog(path: Path) -> dict:
    """The parsed catalogue; CatalogError (invalid) when it cannot be read or breaks the rules."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise CatalogError(f"cannot read the catalogue {path}: {e.strerror or e}", EXIT_INVALID) from e
    try:
        catalog = json.loads(text)
    except json.JSONDecodeError as e:
        raise CatalogError(f"{path} is not valid JSON (line {e.lineno}, column {e.colno}: {e.msg})", EXIT_INVALID) from e
    problems, warnings = validate_catalog(catalog)
    for w in warnings:
        print(f"warning: {path}: {w}", file=sys.stderr)
    if problems:
        raise CatalogError(f"{path} does not follow the QuPath catalogue rules, so it was not changed:\n  - "
                           + "\n  - ".join(problems), EXIT_INVALID)
    return catalog


def dump_catalog(catalog: dict) -> str:
    return json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"


def write_catalog(path: Path, catalog: dict) -> None:
    """Replace the file in one step, so that a failure never leaves half a catalogue."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".catalog-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(dump_catalog(catalog))
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# ----------------------------------------------------------------------------------------------------------------------
# Adding a release.

def release_entry(tag: str, url: str, qupath_version: str) -> dict:
    check_tag(tag)
    problems = _check_https_url(url, "the download address", repo_path=True)
    if problems:
        raise CatalogError("; ".join(problems), EXIT_INPUT)
    if f"/releases/download/{tag}/" not in urlsplit(url).path:
        raise CatalogError(f"the download address must be the release's own file, .../releases/download/{tag}/<file>, "
                           f"not a moving address: {url}", EXIT_INPUT)
    return {"name": tag, "main_url": url, "version_range": version_range_for(qupath_version)}


def add_release(catalog: dict, extension_name: str, entry: dict) -> tuple[dict, bool]:
    """(new catalogue, changed). The given catalogue is not modified. CatalogError (conflict) when the release is
    already listed with other values, or its file is listed under another name."""
    ext = next((e for e in catalog["extensions"] if e.get("name") == extension_name), None)
    if ext is None:
        known = ", ".join(repr(e.get("name")) for e in catalog["extensions"]) or "none"
        raise CatalogError(f"the catalogue has no extension called {extension_name!r} (it has: {known}). Add the "
                           f"extension's description to the catalogue by hand once; releases are then added "
                           f"automatically.", EXIT_INPUT)
    for rel in ext["releases"]:
        if rel["name"] == entry["name"]:
            differences = [k for k in ("main_url", "version_range") if rel.get(k) != entry[k]]
            if not differences:
                return catalog, False
            details = "; ".join(f"{k}: catalogue has {json.dumps(rel.get(k))}, this release gives {json.dumps(entry[k])}"
                                for k in differences)
            raise CatalogError(
                f"{extension_name} {entry['name']} is already in the catalogue with other values ({details}). A "
                f"published version must keep pointing at the same file, so the catalogue was left as it is. If the "
                f"catalogue entry is wrong, correct it by hand in the catalogue repository.", EXIT_CONFLICT)
        if rel.get("main_url") == entry["main_url"]:
            raise CatalogError(
                f"the file {entry['main_url']} is already in the catalogue as {extension_name} {rel['name']}; it cannot "
                f"also be {entry['name']}. The catalogue was left as it is.", EXIT_CONFLICT)
    result = copy.deepcopy(catalog)
    releases = next(e for e in result["extensions"] if e.get("name") == extension_name)["releases"]
    # newest first: before the first release that is older than this one
    index = next((i for i, rel in enumerate(releases) if compare_versions(rel["name"], entry["name"]) < 0), len(releases))
    releases.insert(index, copy.deepcopy(entry))
    problems, _ = validate_catalog(result)
    if problems:  # cannot happen for a valid catalogue and a valid entry; checked so that a bug never publishes
        raise CatalogError("the updated catalogue would not be valid:\n  - " + "\n  - ".join(problems), EXIT_INVALID)
    return result, True


def add_to_file(path: Path, extension_name: str, entry: dict) -> bool:
    catalog = load_catalog(path)
    updated, changed = add_release(catalog, extension_name, entry)
    if changed:
        write_catalog(path, updated)
    return changed


# ----------------------------------------------------------------------------------------------------------------------
# Committing and pushing, safely with other writers.

RETRY_MARKERS = ("[rejected]", "non-fast-forward", "fetch first", "cannot lock ref", "failed to lock",
                 "stale info", "incorrect old value")
AUTH_MARKERS = ("403", "permission to", "permission denied", "authentication failed", "could not read username",
                "write access to repository not granted", "protected branch", "denied")


def _git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise CatalogError(f"git {' '.join(args)} failed in {repo}:\n{(proc.stderr or proc.stdout).strip()}", EXIT_GIT)
    return proc


def sync(repo: Path, branch: str, rel_path: str, extension_name: str, entry: dict, message: str,
         author: tuple[str, str], attempts: int = 5, push: bool = True, delay: float = 2.0,
         before_push: Optional[Callable[[int], None]] = None) -> dict:
    """Bring the clone in repo to the remote's branch, add the release, commit and push (never forced). When the push
    is refused because someone else pushed first, start again from their version: their entries are kept.
    Returns {"result": "added"|"unchanged"|"committed", "commit": sha or None, "attempts": n}."""
    path = repo / rel_path
    for attempt in range(1, attempts + 1):
        _git(repo, "fetch", "--quiet", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        _git(repo, "checkout", "--quiet", "-B", branch, f"refs/remotes/origin/{branch}")
        _git(repo, "reset", "--quiet", "--hard", f"refs/remotes/origin/{branch}")
        if not add_to_file(path, extension_name, entry):
            return {"result": "unchanged", "commit": None, "attempts": attempt}
        _git(repo, "add", "--", rel_path)
        _git(repo, "-c", f"user.name={author[0]}", "-c", f"user.email={author[1]}", "commit", "--quiet", "-m", message)
        sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
        if not push:
            return {"result": "committed", "commit": sha, "attempts": attempt}
        if before_push:
            before_push(attempt)
        proc = _git(repo, "push", "--porcelain", "origin", f"HEAD:refs/heads/{branch}", check=False)
        if proc.returncode == 0:
            return {"result": "added", "commit": sha, "attempts": attempt}
        output = (proc.stderr + "\n" + proc.stdout).strip()
        lowered = output.lower()
        if any(m in lowered for m in RETRY_MARKERS) and "protected branch" not in lowered:
            print(f"attempt {attempt}: the catalogue changed while this update was made; starting again from the new "
                  f"version", file=sys.stderr)
            if attempt < attempts:
                time.sleep(delay * attempt)
            continue
        hint = ""
        if any(m in lowered for m in AUTH_MARKERS):
            hint = ("\nThe token cannot push to the catalogue repository: check that it has Contents read and write "
                    "access to that repository, has not expired, and that no branch rule blocks direct pushes.")
        raise CatalogError(f"pushing to the catalogue repository failed:\n{output}{hint}", EXIT_GIT)
    raise CatalogError(f"the catalogue kept changing while this update was being pushed; gave up after {attempts} "
                       f"attempts. Nothing was overwritten. Re-run the job to try again.", EXIT_GAVE_UP)


# ----------------------------------------------------------------------------------------------------------------------

def _add_release_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--extension", required=True, help="extension name, as in the catalogue")
    p.add_argument("--tag", required=True, help="release tag, used as the release name (vMAJOR.MINOR.PATCH)")
    p.add_argument("--url", required=True, help="download address of the release's jar (.../releases/download/<tag>/...)")
    p.add_argument("--qupath-version", required=True, help="QuPath version the release was built and tested with")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("check-tag")
    p.add_argument("tag")
    p = sub.add_parser("validate")
    p.add_argument("catalog", type=Path)
    p = sub.add_parser("add")
    p.add_argument("catalog", type=Path)
    _add_release_arguments(p)
    p = sub.add_parser("sync")
    p.add_argument("--repo", required=True, type=Path, help="clone of the catalogue repository (remote 'origin')")
    p.add_argument("--branch", default="main")
    p.add_argument("--path", default="catalog.json", help="catalogue file inside the repository")
    p.add_argument("--message", default=None, help="commit message (default: Add <extension> <tag>)")
    p.add_argument("--author-name", default="github-actions[bot]")
    p.add_argument("--author-email", default="41898282+github-actions[bot]@users.noreply.github.com")
    p.add_argument("--attempts", type=int, default=5)
    p.add_argument("--no-push", action="store_true", help="commit locally only (dry run)")
    _add_release_arguments(p)
    args = parser.parse_args(argv)

    try:
        if args.command == "check-tag":
            print(check_tag(args.tag))
        elif args.command == "validate":
            load_catalog(args.catalog)
            print(f"{args.catalog}: valid")
        elif args.command == "add":
            entry = release_entry(args.tag, args.url, args.qupath_version)
            changed = add_to_file(args.catalog, args.extension, entry)
            print("result=added" if changed else "result=unchanged")
        elif args.command == "sync":
            entry = release_entry(args.tag, args.url, args.qupath_version)
            message = args.message or f"Add {args.extension} {args.tag}"
            out = sync(args.repo, args.branch, args.path, args.extension, entry, message,
                       (args.author_name, args.author_email), attempts=args.attempts, push=not args.no_push)
            print(f"result={out['result']}")
            if out["commit"]:
                print(f"commit={out['commit']}")
        return 0
    except CatalogError as e:
        print(f"error: {e}", file=sys.stderr)
        return e.exit_code


if __name__ == "__main__":
    sys.exit(main())
