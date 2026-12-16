"""Tests of .github/scripts/qupath_catalog.py, the script that adds a published release to the QuPath extension catalogue.

    python -m unittest discover -s tests -p "test_qupath_catalog.py" -v

Standard library and git only. The git tests use throwaway local repositories in place of the catalogue repository.
"""
import copy
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".github" / "scripts"))
import qupath_catalog as qc  # noqa: E402

REPO = "https://github.com/CellMigrationLab/LabConstrictor-QuPath"


def url(tag):
    return f"{REPO}/releases/download/{tag}/labconstrictor-qupath-{tag}.jar"


def release(tag, qupath="0.7.0"):
    return qc.release_entry(tag, url(tag), qupath)


def catalog(*tags, other_extension=False):
    cat = {
        "name": "Cell Migration Lab",
        "description": "QuPath extensions developed by the Cell Migration Lab",
        "custom_field": {"kept": True},
        "extensions": [{
            "name": "LabConstrictor",
            "description": "Run LabConstrictor applications from QuPath",
            "author": "Cell Migration Lab",
            "homepage": REPO,
            "releases": [release(t) for t in tags],
        }],
    }
    if other_extension:
        cat["extensions"].append({
            "name": "Other", "description": "Another extension", "author": "Someone",
            "homepage": "https://github.com/CellMigrationLab/other", "starred": True,
            "releases": [{"name": "v1.0.0", "main_url": "https://github.com/CellMigrationLab/other/releases/download/v1.0.0/other.jar",
                          "version_range": {"min": "v0.6.0"}}],
        })
    return cat


def run_cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = qc.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


class VersionTest(unittest.TestCase):
    def test_release_names_qupath_can_handle(self):
        for tag in ("v0.1.0", "v0.2.0", "v1.10.3", "v0.2.0-rc1", "v0.2.0-rc12"):
            with self.subTest(tag=tag):
                qc.check_tag(tag)
        self.assertEqual(qc.check_tag("v0.2.0-rc1"), "release candidate")
        self.assertEqual(qc.check_tag("v0.2.0"), "stable")

    def test_release_names_qupath_cannot_handle(self):
        # alpha/beta are read as v0.1.0 by QuPath; short or zero-padded names are not given back as written
        for tag in ("v0.1.0-alpha.7", "v0.1.0-beta1", "0.1.0", "v0.1", "v1", "v0.01.0", "v0.1.0-rc01", "v0.1.0-RC1",
                    "v0.1.0+build", "v0.0.0-dryrun", ""):
            with self.subTest(tag=tag):
                with self.assertRaises(qc.CatalogError) as cm:
                    qc.check_tag(tag)
                self.assertEqual(cm.exception.exit_code, qc.EXIT_INPUT)

    def test_order_matches_qupath(self):
        self.assertLess(qc.compare_versions("v0.1.0-rc1", "v0.1.0-rc2"), 0)
        self.assertLess(qc.compare_versions("v0.1.0-rc9", "v0.1.0"), 0)
        self.assertLess(qc.compare_versions("v0.1.0", "v0.1.1"), 0)
        self.assertLess(qc.compare_versions("v0.9.9", "v0.10.0"), 0)
        self.assertEqual(qc.compare_versions("v0.7", "v0.7.3"), 0)   # a missing patch matches every patch
        self.assertGreater(qc.compare_versions("v0.8.0", "v0.7"), 0)

    def test_compatibility_comes_from_the_tested_qupath(self):
        self.assertEqual(qc.version_range_for("0.7.0"), {"min": "v0.7.0", "max": "v0.7"})
        self.assertEqual(qc.version_range_for("v0.7.1"), {"min": "v0.7.1", "max": "v0.7"})
        self.assertEqual(qc.version_range_for("0.8.0-rc1"), {"min": "v0.8.0-rc1", "max": "v0.8"})
        for bad in ("0.7", "seven", ""):
            with self.subTest(bad=bad), self.assertRaises(qc.CatalogError):
                qc.version_range_for(bad)


class AddReleaseTest(unittest.TestCase):
    def test_adds_a_new_release_first(self):
        old = catalog("v0.1.0")
        new, changed = qc.add_release(old, "LabConstrictor", release("v0.2.0"))
        self.assertTrue(changed)
        names = [r["name"] for r in new["extensions"][0]["releases"]]
        self.assertEqual(names, ["v0.2.0", "v0.1.0"])
        self.assertEqual(new["extensions"][0]["releases"][0], {
            "name": "v0.2.0", "main_url": url("v0.2.0"), "version_range": {"min": "v0.7.0", "max": "v0.7"}})
        self.assertEqual([r["name"] for r in old["extensions"][0]["releases"]], ["v0.1.0"], "input not modified")

    def test_keeps_previous_releases_and_everything_else(self):
        old = catalog("v0.3.0", "v0.2.0", "v0.1.0", other_extension=True)
        old["extensions"][0]["releases"][2]["javadoc_urls"] = [f"{REPO}/releases/download/v0.1.0/javadoc.jar"]
        new, _ = qc.add_release(old, "LabConstrictor", release("v0.4.0"))
        self.assertEqual(new["extensions"][0]["releases"][1:], old["extensions"][0]["releases"])
        self.assertEqual(new["extensions"][1], old["extensions"][1])
        self.assertEqual(new["custom_field"], {"kept": True})
        self.assertEqual({k: v for k, v in new.items() if k != "extensions"}, {k: v for k, v in old.items() if k != "extensions"})

    def test_an_older_release_goes_in_its_place(self):
        new, _ = qc.add_release(catalog("v0.3.0", "v0.2.0"), "LabConstrictor", release("v0.2.1"))
        self.assertEqual([r["name"] for r in new["extensions"][0]["releases"]], ["v0.3.0", "v0.2.1", "v0.2.0"])
        new, _ = qc.add_release(catalog("v0.2.0"), "LabConstrictor", release("v0.2.0-rc1"))
        self.assertEqual([r["name"] for r in new["extensions"][0]["releases"]], ["v0.2.0", "v0.2.0-rc1"])
        new, _ = qc.add_release(catalog("v0.2.0"), "LabConstrictor", release("v0.1.0"))
        self.assertEqual([r["name"] for r in new["extensions"][0]["releases"]], ["v0.2.0", "v0.1.0"])

    def test_first_release_of_an_empty_list(self):
        new, changed = qc.add_release(catalog(), "LabConstrictor", release("v0.1.0"))
        self.assertTrue(changed)
        self.assertEqual(len(new["extensions"][0]["releases"]), 1)

    def test_the_same_release_again_changes_nothing(self):
        old = catalog("v0.2.0", "v0.1.0")
        new, changed = qc.add_release(old, "LabConstrictor", release("v0.2.0"))
        self.assertFalse(changed)
        self.assertEqual(new, old)

    def test_extra_fields_added_by_hand_are_not_a_conflict(self):
        old = catalog("v0.2.0")
        old["extensions"][0]["releases"][0]["javadoc_urls"] = [f"{REPO}/releases/download/v0.2.0/javadoc.jar"]
        _, changed = qc.add_release(old, "LabConstrictor", release("v0.2.0"))
        self.assertFalse(changed)

    def test_same_name_other_file_is_a_conflict(self):
        old = catalog("v0.2.0")
        other = dict(release("v0.2.0"), main_url=f"{REPO}/releases/download/v0.2.0/other.jar")
        with self.assertRaises(qc.CatalogError) as cm:
            qc.add_release(old, "LabConstrictor", other)
        self.assertEqual(cm.exception.exit_code, qc.EXIT_CONFLICT)
        self.assertIn("main_url", str(cm.exception))
        self.assertIn("left as it is", str(cm.exception))

    def test_same_name_other_compatibility_is_a_conflict(self):
        with self.assertRaises(qc.CatalogError) as cm:
            qc.add_release(catalog("v0.2.0"), "LabConstrictor", release("v0.2.0", qupath="0.8.0"))
        self.assertEqual(cm.exception.exit_code, qc.EXIT_CONFLICT)
        self.assertIn("version_range", str(cm.exception))

    def test_same_file_other_name_is_a_conflict(self):
        entry = dict(release("v0.3.0"), main_url=url("v0.2.0"))
        with self.assertRaises(qc.CatalogError) as cm:
            qc.add_release(catalog("v0.2.0"), "LabConstrictor", entry)
        self.assertEqual(cm.exception.exit_code, qc.EXIT_CONFLICT)

    def test_unknown_extension(self):
        with self.assertRaises(qc.CatalogError) as cm:
            qc.add_release(catalog(), "Nope", release("v0.1.0"))
        self.assertEqual(cm.exception.exit_code, qc.EXIT_INPUT)

    def test_download_address_must_name_the_version(self):
        for bad in (f"{REPO}/releases/latest/download/labconstrictor-qupath.jar",
                    f"{REPO}/releases/download/v0.1.0/labconstrictor-qupath-v0.1.0.jar",   # another tag
                    "http://github.com/CellMigrationLab/LabConstrictor-QuPath/releases/download/v0.2.0/x.jar",
                    "https://example.org/CellMigrationLab/LabConstrictor-QuPath/releases/download/v0.2.0/x.jar"):
            with self.subTest(bad=bad), self.assertRaises(qc.CatalogError) as cm:
                qc.release_entry("v0.2.0", bad, "0.7.0")
            self.assertEqual(cm.exception.exit_code, qc.EXIT_INPUT)


class ValidateTest(unittest.TestCase):
    def problems(self, cat):
        return qc.validate_catalog(cat)[0]

    def test_valid(self):
        self.assertEqual(qc.validate_catalog(catalog("v0.2.0", "v0.1.0", other_extension=True)), ([], []))

    def test_the_first_catalogue_entry_is_not_valid(self):
        # the catalogue as first written: an alpha name, which QuPath reads as v0.1.0
        cat = catalog()
        cat["extensions"][0]["releases"] = [{
            "name": "v0.1.0-alpha.7", "main_url": url("v0.1.0-alpha.7"), "version_range": {"min": "v0.7.0", "max": "v0.7.0"}}]
        problems = self.problems(cat)
        self.assertEqual(len(problems), 1)
        self.assertIn("v0.1.0-alpha.7", problems[0])

    def test_invalid_catalogues(self):
        cases = {
            "not an object": [],
            "no extensions": {"name": "x", "description": "y"},
            "no name": {k: v for k, v in catalog().items() if k != "name"},
        }
        cat = catalog("v0.1.0"); cat["extensions"].append(copy.deepcopy(cat["extensions"][0])); cases["duplicate extension"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["releases"].append(release("v0.1.0")); cases["duplicate release"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["homepage"] = "https://gitlab.com/a/b"; cases["homepage host"] = cat
        cat = catalog("v0.1.0"); del cat["extensions"][0]["author"]; cases["no author"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["releases"][0]["main_url"] = f"{REPO}/releases/latest/download/x.jar"; cases["latest url"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["releases"][0]["version_range"] = {"min": "v0.8.0", "max": "v0.7"}; cases["min above max"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["releases"][0]["version_range"] = {"max": "v0.7"}; cases["no min"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["releases"][0]["version_range"] = {"min": "0.7.0"}; cases["min without v"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["releases"][0]["javadoc_urls"] = ["https://example.org/j.jar"]; cases["dependency host"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["releases"][0]["version_range"]["excludes"] = ["v0.6.0"]; cases["exclude outside"] = cat
        cat = catalog("v0.1.0"); cat["extensions"][0]["starred"] = "yes"; cases["starred text"] = cat
        for label, cat in cases.items():
            with self.subTest(label):
                self.assertTrue(self.problems(cat), label)

    def test_order_is_a_warning(self):
        cat = catalog("v0.1.0", "v0.2.0")
        problems, warnings = qc.validate_catalog(cat)
        self.assertEqual(problems, [])
        self.assertEqual(len(warnings), 1)


class FileTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.path = self.dir / "catalog.json"

    def args(self, tag="v0.2.0", qupath="0.7.0"):
        return ["add", self.path, "--extension", "LabConstrictor", "--tag", tag, "--url", url(tag), "--qupath-version", qupath]

    def test_add_then_again(self):
        self.path.write_text(qc.dump_catalog(catalog("v0.1.0")), encoding="utf-8")
        code, out, _ = run_cli(*self.args())
        self.assertEqual((code, out.strip()), (0, "result=added"))
        first = self.path.read_bytes()
        code, out, _ = run_cli(*self.args())
        self.assertEqual((code, out.strip()), (0, "result=unchanged"))
        self.assertEqual(self.path.read_bytes(), first)
        self.assertTrue(first.endswith(b"}\n"))
        self.assertEqual([p.name for p in self.dir.iterdir()], ["catalog.json"], "no temporary file left")

    def test_formatting_is_kept(self):
        text = qc.dump_catalog(catalog("v0.1.0", other_extension=True))
        self.path.write_text(text, encoding="utf-8")
        run_cli(*self.args())
        new = self.path.read_text(encoding="utf-8")
        removed = [line for line in text.splitlines() if line not in new.splitlines()]
        self.assertEqual(removed, [], "only lines added")

    def test_invalid_file_is_not_touched(self):
        for label, content in {"bad json": '{"name": "x",', "empty": "", "alpha name": None}.items():
            with self.subTest(label):
                if content is None:
                    cat = catalog(); cat["extensions"][0]["releases"] = [{
                        "name": "v0.1.0-alpha.7", "main_url": url("v0.1.0-alpha.7"), "version_range": {"min": "v0.7.0"}}]
                    content = qc.dump_catalog(cat)
                self.path.write_text(content, encoding="utf-8")
                code, out, err = run_cli(*self.args())
                self.assertEqual(code, qc.EXIT_INVALID)
                self.assertEqual(out, "")
                self.assertIn("error:", err)
                self.assertEqual(self.path.read_text(encoding="utf-8"), content)

    def test_missing_file(self):
        code, _, err = run_cli(*self.args())
        self.assertEqual(code, qc.EXIT_INVALID)
        self.assertIn("cannot read", err)

    def test_conflict_from_the_command_line(self):
        cat = catalog("v0.2.0"); cat["extensions"][0]["releases"][0]["version_range"]["max"] = "v0.8"
        text = qc.dump_catalog(cat)
        self.path.write_text(text, encoding="utf-8")
        code, _, err = run_cli(*self.args())
        self.assertEqual(code, qc.EXIT_CONFLICT)
        self.assertIn("already in the catalogue with other values", err)
        self.assertEqual(self.path.read_text(encoding="utf-8"), text)

    def test_bad_tag_from_the_command_line(self):
        self.path.write_text(qc.dump_catalog(catalog()), encoding="utf-8")
        code, _, err = run_cli("add", self.path, "--extension", "LabConstrictor", "--tag", "v0.1.0-alpha.8",
                               "--url", url("v0.1.0-alpha.8"), "--qupath-version", "0.7.0")
        self.assertEqual(code, qc.EXIT_INPUT)
        self.assertIn("v0.1.0-alpha.8 becomes v0.1.0", err)

    def test_validate_command(self):
        self.path.write_text(qc.dump_catalog(catalog("v0.1.0")), encoding="utf-8")
        self.assertEqual(run_cli("validate", self.path)[0], 0)
        self.path.write_text("[]", encoding="utf-8")
        self.assertEqual(run_cli("validate", self.path)[0], qc.EXIT_INVALID)


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


@unittest.skipUnless(shutil.which("git"), "needs git")
class SyncTest(unittest.TestCase):
    """The catalogue repository is a local bare repository; 'other' is a second writer that pushes in between."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.remote = self.dir / "remote.git"
        subprocess.run(["git", "init", "--quiet", "--bare", "--initial-branch=main", str(self.remote)], check=True)
        seed = self.dir / "seed"
        subprocess.run(["git", "clone", "--quiet", str(self.remote), str(seed)], check=True, capture_output=True)
        git(seed, "checkout", "--quiet", "-B", "main")
        (seed / "catalog.json").write_text(qc.dump_catalog(catalog("v0.1.0", other_extension=True)), encoding="utf-8")
        (seed / "README.md").write_text("catalogue\n", encoding="utf-8")
        git(seed, "add", ".")
        self.commit(seed, "initial")
        git(seed, "push", "--quiet", "origin", "main")
        self.work = self.dir / "work"
        subprocess.run(["git", "clone", "--quiet", str(self.remote), str(self.work)], check=True, capture_output=True)
        self.other = self.dir / "other"
        subprocess.run(["git", "clone", "--quiet", str(self.remote), str(self.other)], check=True, capture_output=True)

    @staticmethod
    def commit(repo, message):
        git(repo, "-c", "user.name=t", "-c", "user.email=t@example.org", "commit", "--quiet", "-m", message)

    def other_adds(self, tag):
        git(self.other, "pull", "--quiet", "origin", "main")
        path = self.other / "catalog.json"
        qc.add_to_file(path, "LabConstrictor", release(tag))
        git(self.other, "add", "catalog.json")
        self.commit(self.other, f"other adds {tag}")
        git(self.other, "push", "--quiet", "origin", "main")

    def remote_releases(self):
        text = subprocess.run(["git", "--git-dir", str(self.remote), "show", "main:catalog.json"],
                              check=True, capture_output=True, text=True).stdout
        cat = json.loads(text)
        self.assertEqual(qc.validate_catalog(cat)[0], [])
        return [r["name"] for r in cat["extensions"][0]["releases"]], cat

    def sync(self, tag, **kw):
        kw.setdefault("delay", 0)
        return qc.sync(self.work, "main", "catalog.json", "LabConstrictor", release(tag), f"Add LabConstrictor {tag}",
                       ("bot", "bot@example.org"), **kw)

    def test_adds_and_pushes(self):
        out = self.sync("v0.2.0")
        self.assertEqual((out["result"], out["attempts"]), ("added", 1))
        names, cat = self.remote_releases()
        self.assertEqual(names, ["v0.2.0", "v0.1.0"])
        self.assertEqual(cat["extensions"][1]["name"], "Other")
        self.assertEqual(git(self.work, "log", "-1", "--format=%an|%s"), "bot|Add LabConstrictor v0.2.0")
        self.assertEqual(git(self.work, "rev-list", "--count", "HEAD"), "2")

    def test_rerun_changes_nothing(self):
        self.sync("v0.2.0")
        head = git(self.work, "rev-parse", "HEAD")
        out = self.sync("v0.2.0")
        self.assertEqual(out["result"], "unchanged")
        self.assertEqual(subprocess.run(["git", "--git-dir", str(self.remote), "rev-parse", "main"],
                                        capture_output=True, text=True).stdout.strip(), head)

    def test_stale_clone_starts_from_the_remote(self):
        self.other_adds("v0.2.0")            # the clone in work has not seen this yet
        self.sync("v0.3.0")
        self.assertEqual(self.remote_releases()[0], ["v0.3.0", "v0.2.0", "v0.1.0"])

    def test_concurrent_push_is_retried_and_both_kept(self):
        def someone_else_pushes_first(attempt):
            if attempt == 1:
                self.other_adds("v0.2.1")
        with redirect_stderr(io.StringIO()) as err:
            out = self.sync("v0.3.0", before_push=someone_else_pushes_first)
        self.assertIn("starting again from the new version", err.getvalue())
        self.assertEqual((out["result"], out["attempts"]), ("added", 2))
        self.assertEqual(self.remote_releases()[0], ["v0.3.0", "v0.2.1", "v0.1.0"])
        log = git(self.work, "log", "--format=%s", "origin/main")
        self.assertEqual(log.splitlines(), ["Add LabConstrictor v0.3.0", "other adds v0.2.1", "initial"], "no force push")

    def test_concurrent_push_of_the_same_release(self):
        with redirect_stderr(io.StringIO()):
            out = self.sync("v0.2.0", before_push=lambda attempt: attempt == 1 and self.other_adds("v0.2.0"))
        self.assertEqual((out["result"], out["attempts"]), ("unchanged", 2))
        self.assertEqual(self.remote_releases()[0], ["v0.2.0", "v0.1.0"])

    def test_gives_up_without_overwriting(self):
        tags = iter(["v0.2.1", "v0.2.2", "v0.2.3"])
        with redirect_stderr(io.StringIO()), self.assertRaises(qc.CatalogError) as cm:
            self.sync("v0.3.0", attempts=3, before_push=lambda attempt: self.other_adds(next(tags)))
        self.assertEqual(cm.exception.exit_code, qc.EXIT_GAVE_UP)
        self.assertEqual(self.remote_releases()[0], ["v0.2.3", "v0.2.2", "v0.2.1", "v0.1.0"])

    def test_refused_push_is_reported_and_changes_nothing(self):
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'error: GH006: Protected branch update failed for refs/heads/main.' >&2\nexit 1\n")
        os.chmod(hook, 0o755)
        with self.assertRaises(qc.CatalogError) as cm:
            self.sync("v0.2.0")
        self.assertEqual(cm.exception.exit_code, qc.EXIT_GIT)
        self.assertIn("pushing to the catalogue repository failed", str(cm.exception))
        self.assertIn("Contents read and write", str(cm.exception))
        self.assertEqual(self.remote_releases()[0], ["v0.1.0"])

    def test_invalid_remote_catalogue_is_not_changed(self):
        git(self.other, "pull", "--quiet", "origin", "main")
        (self.other / "catalog.json").write_text("{ broken", encoding="utf-8")
        git(self.other, "add", "catalog.json")
        self.commit(self.other, "break it")
        git(self.other, "push", "--quiet", "origin", "main")
        before = git(self.other, "rev-parse", "HEAD")
        with redirect_stderr(io.StringIO()), self.assertRaises(qc.CatalogError) as cm:
            self.sync("v0.2.0")
        self.assertEqual(cm.exception.exit_code, qc.EXIT_INVALID)
        self.assertEqual(subprocess.run(["git", "--git-dir", str(self.remote), "rev-parse", "main"],
                                        capture_output=True, text=True).stdout.strip(), before)

    def test_dry_run_commits_locally_only(self):
        out = self.sync("v0.2.0", push=False)
        self.assertEqual(out["result"], "committed")
        self.assertEqual(self.remote_releases()[0], ["v0.1.0"])

    def test_command_line(self):
        code, out, _ = run_cli("sync", "--repo", self.work, "--extension", "LabConstrictor", "--tag", "v0.2.0",
                               "--url", url("v0.2.0"), "--qupath-version", "0.7.0")
        self.assertEqual(code, 0)
        self.assertIn("result=added", out)
        self.assertIn("commit=", out)


if __name__ == "__main__":
    unittest.main()
