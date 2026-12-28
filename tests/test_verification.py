"""Exercise installed DAI through real Git commands in disposable repositories."""
import json
from pathlib import Path
import sys

import test_commit


def check(name, code, options=""):
    return (f'\n[checks.{name}]\ncommand = {json.dumps(sys.executable)}\n'
            f'args = {json.dumps(["-I", "-c", code])}\n{options}\n')


class Verification(test_commit.InstalledRepo):
    def test_shared_changes_across_filtered_views(self):
        for name in ("a.h", "b.h", "ignored.cpp"):
            (self.repo / "src" / name).write_bytes(name.encode() + b"\n")
        self.git("add", "src")
        self.git("commit", "-m", test_commit.TITLE)
        for name in ("a.h", "b.h", "ignored.cpp"):
            (self.repo / "src" / name).write_bytes(b"new\n")
        saved = self.repo.parent / "first.json"
        common = f"""
import os,json
from pathlib import Path
saved = Path({str(saved)!r})
manifest = Path(os.environ["DAI_CHANGES"])
items = json.loads(manifest.read_bytes())["files"]
item = items[0]
assert item["path"] == "src/a.h" and Path(item["before"]).read_bytes().splitlines() == [b"a.h"]
assert Path(item["after"]) == Path.cwd() / "src/a.h"
assert item["hunks"] == [dict(old=[1,1],new=[1,1])]
"""
        first = common + """
assert len(items) == 1
saved.write_text(json.dumps(item), encoding="utf-8")
manifest.write_bytes(b"{}")
"""
        second = common + """
assert [f["path"] for f in items] == ["src/a.h", "src/b.h"]
old = json.loads(saved.read_bytes())
assert old["before"] == item["before"] and old["after"] != item["after"]
"""
        self.configure(check("one", first, 'changes=true\nsnapshot="changed"\ninclude=["src/a.h"]')
                       + check("two", second, 'changes=true\ninclude=["src/*.h"]'))
        trace = self.repo.parent / "trace.json"
        self.env["GIT_TRACE2_EVENT"] = trace.as_posix()
        self.git("dai", "verify")
        events = (json.loads(line) for line in trace.read_bytes().splitlines())
        calls = [e["argv"] for e in events if e["event"] == "start"]
        diffs = [args for args in calls if "diff" in args and "--cached" in args]
        self.assertEqual(sum("--unified=0" not in args for args in diffs), 1, diffs)
        self.assertEqual(sum("--unified=0" in args for args in diffs), 2, diffs)
        self.assertEqual(sum("cat-file" in args and "blob" in args for args in calls), 2)
        self.assertFalse(Path(json.loads(saved.read_bytes())["before"]).exists())

    def test_shared_changes_reject_modified_original(self):
        source = self.repo / "src/code"
        source.write_bytes(b"first\n")
        self.git("add", "src")
        self.git("commit", "-m", test_commit.TITLE)
        source.write_bytes(b"second\n")
        corrupt = r"""
import os,json
from pathlib import Path
item, = json.loads(Path(os.environ["DAI_CHANGES"]).read_bytes())["files"]
Path(item["before"]).write_bytes(b"first\r\n")
"""
        opts = 'changes=true\ninclude=["src/code"]'
        self.configure(check("edit", corrupt, opts) + check("read", "pass", opts))
        self.assertIn("modified a shared change original", self.git("dai", "verify", ok=False))

    def test_changed_only_matching_paths_and_extra_from_candidate(self):
        (self.repo / "tools").mkdir()
        script = self.repo / "tools/lint.py"
        script.write_bytes(b"original")
        (self.repo / "asset.uasset").write_bytes(b"asset")
        (self.repo / "src/old.h").touch()
        self.git("add", "tools", "asset.uasset", "src")
        self.git("commit", "-m", test_commit.TITLE)
        code = """
import json, os
from pathlib import Path
name = 'src/탄막 [1].h'
assert {p.as_posix() for p in Path('.').rglob('*') if p.is_file()} == {name, 'tools/lint.py'}
assert Path('tools/lint.py').read_bytes() == b'original'
item, = json.loads(Path(os.environ['DAI_CHANGES']).read_bytes())['files']
assert item['path'] == name and Path(item['after']) == Path.cwd() / name
"""
        self.configure(check("lint", code, 'snapshot="changed"\nchanges=true\ninclude=["src/**/*.h"]\n'
                             'exclude=["src/tmp.h"]\nadditional_files=["tools/**"]'))
        script.write_bytes(b"unstaged")
        self.git("dai", "begin", "job")
        files = ["src/탄막 [1].h", "src/tmp.h", "asset.uasset"]
        for name in files:
            (self.repo / name).write_bytes(b"changed")
        self.git("dai", "new", "--session", "job", "-m", test_commit.TITLE, "--", *files)
        self.assertEqual(script.read_bytes(), b"unstaged")
        self.assertIn("changed snapshot: 2 files", self.git("dai", "verify", "--report"))

    def test_changed_staged_only_and_no_matching_inputs(self):
        (self.repo / "helper").write_bytes(b"committed")
        (self.repo / "asset").touch()
        self.git("add", "helper", "asset")
        self.git("commit", "-m", test_commit.TITLE)
        code = """
from pathlib import Path
assert not Path('asset').exists()
assert Path('helper').read_bytes() == b'committed'
if Path('src/code.h').exists():
    assert Path('src/code.h').read_bytes() == b'staged'
"""
        self.configure(check("code", code, 'snapshot="changed"\ninclude=["src/*.h"]\n'
                             'additional_files=["helper"]'), 'scope="all"')
        self.install()
        self.assertIn("changed snapshot: 1 file]", self.git("dai", "verify", "--all"))
        (self.repo / "src/code.h").write_bytes(b"staged")
        self.git("add", "src/code.h")
        (self.repo / "src/code.h").write_bytes(b"unstaged")
        (self.repo / "helper").write_bytes(b"local")
        self.git("commit", "-m", test_commit.TITLE)
        self.assertIn("changed snapshot: 2 files", self.git("dai", "verify", "--report"))
        self.assertEqual(self.git("show", "HEAD:src/code.h"), "staged")

    def test_mixed_checkouts_isolate_inputs_and_share_same_scope_outputs(self):
        (self.repo / "asset").touch()
        (self.repo / "src/a.h").touch()
        (self.repo / "src/b.cpp").touch()
        header = 'snapshot="changed"\ninclude=["**/*.h"]'
        self.configure(check("full", "from pathlib import Path; assert Path('asset').exists(); Path('built').touch()")
                       + check("one", "from pathlib import Path; assert Path('src/a.h').exists(); "
                               "assert not any(Path(p).exists() for p in ['src/b.cpp','asset','built']); "
                               "Path('result').touch()", header)
                       + check("two", "from pathlib import Path; assert Path('result').exists()",
                               header + '\ndepends_on=["one"]')
                       + check("other", "from pathlib import Path; assert Path('src/b.cpp').exists(); "
                               "assert not Path('src/a.h').exists() and not Path('result').exists()",
                               'snapshot="changed"\ninclude=["**/*.cpp"]')
                       + check("last", "from pathlib import Path; assert Path('built').exists()",
                               'snapshot="full"\ndepends_on=["full"]'))
        self.assertEqual(self.git("dai", "verify").count("[PASSED]"), 5)

    def test_changed_empty_and_rename_out_of_scope(self):
        (self.repo / "src/a.h").write_bytes(b"rename")
        (self.repo / "src/b.h").write_bytes(b"delete")
        self.git("add", "src")
        self.git("commit", "-m", test_commit.TITLE)
        self.git("mv", "src/a.h", "other.txt")
        (self.repo / "src/b.h").unlink()
        code = """
from pathlib import Path
import json, os
assert not list(Path.cwd().iterdir())
items = json.loads(Path(os.environ['DAI_CHANGES']).read_bytes())['files']
assert {i['status'] for i in items} == {'R','D'}
assert all(i['after'] is None and Path(i['before']).is_file() for i in items)
"""
        self.configure(check("empty", code, 'snapshot="changed"\nchanges=true\ninclude=["src/*.h"]'))
        self.assertIn("PASSED", self.git("dai", "verify"))

    def test_changed_rejects_modified_inputs_and_deleted_extras(self):
        (self.repo / "asset").touch()
        (self.repo / "helper").touch()
        (self.repo / "src/a").write_bytes(b"before")
        opts = 'snapshot="changed"\ninclude=["src/**"]\nadditional_files=["helper"]'
        self.configure(check("edit", "from pathlib import Path; Path('src/a').write_bytes(b'after')", opts)
                       + check("delete", "from pathlib import Path; Path('helper').unlink()", opts))
        for name in ("edit", "delete"):
            self.assertIn("changed tracked", self.git("dai", "verify", name, ok=False))
        self.assertEqual((self.repo / "src/a").read_bytes(), b"before")
        self.assertTrue((self.repo / "helper").exists())

    def test_changed_rejects_invalid_options(self):
        config = self.repo / ".dai/verification.toml"
        for option in ('snapshot="unknown"', 'additional_files=["file"]',
                       'snapshot="changed"\nadditional_files="file"',
                       'snapshot="changed"\nadditional_files=["../file"]',
                       'snapshot="changed"\nadditional_files=["C:/file"]'):
            with self.subTest(option=option):
                config.write_text(check("bad", "pass", option), encoding="utf-8")
                self.assertIn("checks.bad", self.git("dai", "verify", "--list", ok=False))

    def test_changes_candidate_only_and_amend(self):
        code = """
import json, os
from pathlib import Path
data = json.loads(Path(os.environ["DAI_CHANGES"]).read_bytes())
assert data["version"] == 1 and data["tree"]
item, = data["files"]
assert item["path"] == "src/탄막 [1].h" and item["matches_after"]
if data["base"] is None:
    assert item["status"] == "A" and item["before"] is None
    assert item["hunks"] == [{"old":[0,0], "new":[1,2]}], item
else:
    assert item["status"] == "M"
    assert Path(item["before"]).read_bytes().splitlines() == [b"a",b"b"]
    assert Path(item["after"]).read_bytes().splitlines() == [b"a"]
    assert item["hunks"] == [{"old":[2,1], "new":[1,0]}], item
"""
        self.env["DAI_CHANGES"] = "stale"
        self.configure(check("diff", code, 'changes=true\ninclude=["src/**/*.h"]\nexclude=["src/tmp.h"]')
                       + check("plain", 'import os; assert "DAI_CHANGES" not in os.environ'))
        name = "src/탄막 [1].h"
        self.git("dai", "begin", "job")
        (self.repo / name).write_bytes(b"a\nb\n")
        (self.repo / "src/tmp.h").touch()
        (self.repo / "src/unrelated.h").touch()
        self.git("add", "src/unrelated.h")
        self.git("dai", "new", "--session", "job", "-m", test_commit.TITLE, "--", name, "src/tmp.h")
        self.git("dai", "begin", "next")
        (self.repo / name).write_bytes(b"a\n")
        self.git("dai", "amend", "--session", "next", "-m", test_commit.TITLE, "--", name)

    def test_changes_rename_binary_and_delete(self):
        (self.repo / "src/old.h").write_bytes(b"same")
        (self.repo / "src/gone.h").write_bytes(b"\x00\xff")
        self.git("add", "src")
        self.git("commit", "-m", test_commit.TITLE)
        self.git("mv", "src/old.h", "src/new.h")
        (self.repo / "src/gone.h").unlink()
        code = """
import json, os
from pathlib import Path
items = {f["status"]:f for f in json.loads(Path(os.environ["DAI_CHANGES"]).read_bytes())["files"]}
assert items["R"]["old_path"] == "src/old.h" and items["R"]["path"] == "src/new.h"
assert items["R"]["hunks"] == [] and Path(items["R"]["after"]).is_file()
assert items["D"]["after"] is None and Path(items["D"]["before"]).read_bytes() == bytes([0,255])
"""
        self.configure(check("diff", code, 'changes=true\ninclude=["src/*.h"]\nworking_directory="src"'))
        self.assertIn("PASSED", self.git("dai", "verify"))

    def test_changes_requires_boolean(self):
        self.configure(check("lint", "pass", 'changes="true"'), trust=False)
        self.assertIn("boolean", self.git("dai", "verify", "--list", ok=False))

    def configure(self, checks, options="", split=False, trust=True):
        config = self.repo / (".dai/verification.toml" if split else ".dai/config.toml")
        with config.open("a", encoding="utf-8") as file:
            file.write("\n[verification]\n" + options + "\n" + checks)
        if trust:
            self.git("dai", "verify", "--trust")
        return config

    def test_untrusted_never_runs(self):
        marker = self.repo.parent / "executed"
        code = f"from pathlib import Path; Path({str(marker)!r}).touch()"
        config = self.configure(check("lint", code), trust=False)
        self.assertIn("--trust", self.git("dai", "verify", "--all", ok=False))
        self.assertFalse(marker.exists())
        self.git("dai", "verify", "--trust")
        with config.open("a", encoding="utf-8") as file:
            file.write('required = false\n')
        self.assertIn("--trust", self.git("dai", "verify", "--all", ok=False))
        self.assertFalse(marker.exists())

    def test_blocks_new_and_amend_until_pass(self):
        self.configure(check("test", "from pathlib import Path; assert Path('src/a').read_text(encoding='utf-8') == 'good', 'bad input'"))
        context = self.event("UserPromptSubmit")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("git dai verify", context)
        item = self.repo / "src/a"
        item.write_text("bad", encoding="utf-8")
        error = self.commit("new", "src/a", ok=False)
        self.assertIn("bad input", error)
        self.assertEqual(self.git("ls-files"), "")
        item.write_text("good", encoding="utf-8")
        self.commit("new", "src/a")
        self.event("Stop")
        self.event("UserPromptSubmit", 2)
        item.write_text("bad", encoding="utf-8")
        self.assertIn("FAILED", self.commit("amend", "src/a", ok=False))
        self.assertEqual(self.git("show", "HEAD:src/a"), "good")
        self.assertIn("FAILED", self.git("dai", "verify", "--report"))

    def test_verified_tree_excludes_other_staged_and_untracked(self):
        self.configure(check("isolate", "from pathlib import Path; assert not Path('user').exists(); "
                             "assert not Path('other').exists(); assert Path('src/탄막 [1]').exists()"))
        (self.repo / "user").write_text("staged", encoding="utf-8")
        self.git("add", "user")
        (self.repo / "user").write_text("unstaged", encoding="utf-8")
        self.git("dai", "begin", "first")
        (self.repo / "other").touch()
        (self.repo / "src/탄막 [1]").touch()
        self.git("dai", "new", "--session", "first", "-m", test_commit.TITLE, "--", "src/탄막 [1]")
        self.assertEqual(self.git("show", ":user"), "staged")
        self.assertEqual((self.repo / "user").read_text(encoding="utf-8"), "unstaged")
        self.assertIn("PASSED", self.git("dai", "verify", "--report"))

    def test_generic_retry_budget(self):
        self.configure(check("bad", "raise SystemExit(1)"), "max_retries = 1")
        self.git("dai", "begin", "job")
        (self.repo / "a").touch()
        args = ("dai", "new", "--session", "job", "-m", test_commit.TITLE, "--", "a")
        for _ in range(2):
            self.assertIn("FAILED", self.git(*args, ok=False))
        self.assertIn("retry limit", self.git(*args, ok=False))
        self.git("dai", "end", "job")
        self.assertEqual(self.git("ls-files"), "")

    def test_dependency_order_globs_and_split_install(self):
        self.configure(check("test", "from pathlib import Path; assert Path('built').exists()",
                             'depends_on = ["build"]\ninclude = ["**/*.py"]\nexclude = ["src/generated/**", ".codex/**"]\nworking_directory="src"')
                       + check("build", "from pathlib import Path; Path('src/built').touch()", 'include=["*.c"]')
                       + check("doc", "raise SystemExit(1)", 'include=["**/*.md"]'), split=True)
        self.install()
        self.assertFalse((self.repo / ".dai.toml").exists())
        (self.repo / "src/generated").mkdir()
        (self.repo / "src/generated/file.py").touch()
        self.assertNotIn("test", self.git("dai", "verify", "--dry-run"))
        (self.repo / "file.py").touch()
        plan = self.git("dai", "verify", "--dry-run")
        self.assertLess(plan.index("build"), plan.index("test"))
        self.assertNotIn("doc", plan)
        self.assertIn("doc", self.git("dai", "verify", "--list"))
        self.assertIn("PASSED", self.git("dai", "verify", "test"))
        self.assertFalse((self.repo / "src/built").exists())
        self.assertIn("FAILED", self.git("dai", "verify", "--all", ok=False))

    def test_bad_dependency_and_options(self):
        file = self.configure(check("a", "pass", 'depends_on=["b"]')
                              + check("b", "pass", 'depends_on=["a"]'), trust=False)
        self.assertIn("cycle", self.git("dai", "verify", "--list", ok=False))
        file.write_bytes(file.read_bytes().replace(b'depends_on=["a"]', b'requried=false'))
        self.assertIn("requried", self.git("dai", "doctor", ok=False))

    def test_blocked_required_and_optional_timeout(self):
        self.configure(check("slow", "import time; time.sleep(8)", "required=false\ntimeout=1")
                       + check("dependent", "pass", 'depends_on=["slow"]')
                       + check("independent", "pass"), "fail_fast=false")
        self.assertIn("TIMEOUT", self.git("dai", "verify", "slow"))
        self.git("dai", "verify", "--all", ok=False)
        report = self.git("dai", "verify", "--report")
        for status in ("TIMEOUT", "SKIPPED", "PASSED"):
            self.assertIn(status, report)

    def test_rename_uses_old_and_new_path(self):
        (self.repo / "old.txt").touch()
        self.git("add", "old.txt")
        self.git("commit", "-m", test_commit.TITLE)
        self.configure(check("old", "pass", 'include=["**/*.txt"]')
                       + check("new", "pass", 'include=["**/*.md"]'))
        self.git("mv", "old.txt", "new.md")
        plan = self.git("dai", "verify", "--dry-run")
        self.assertIn("old", plan)
        self.assertIn("new", plan)

    def test_optional_pre_commit_sees_index_only(self):
        self.configure(check("staged", "from pathlib import Path; assert Path('a').read_text(encoding='utf-8') == 'ok'"),
                       'scope="all"')
        self.install()
        item = self.repo / "a"
        item.write_text("bad", encoding="utf-8")
        self.git("add", "a")
        item.write_text("ok", encoding="utf-8")
        self.assertIn("FAILED", self.git("commit", "-m", test_commit.TITLE, ok=False))
        self.git("add", "a")
        item.write_text("bad", encoding="utf-8")
        self.git("commit", "-m", test_commit.TITLE)
        self.assertEqual(self.git("show", "HEAD:a"), "ok")

    def test_change_during_check_blocks_commit(self):
        item = self.repo / "item"
        self.configure(check("mutate", f"from pathlib import Path; Path({str(item)!r}).write_text('changed', encoding='utf-8')"))
        self.event("UserPromptSubmit")
        item.write_text("original", encoding="utf-8")
        self.assertIn("changed", self.commit("new", "item", ok=False))
        self.assertEqual(self.git("rev-parse", "--revs-only", "HEAD"), "")

    def test_check_rewriting_tracked_snapshot_fails(self):
        self.configure(check("rewrite", "from pathlib import Path; Path('a').write_text('new', encoding='utf-8')"))
        (self.repo / "a").write_text("old", encoding="utf-8")
        self.assertIn("changed", self.git("dai", "verify", "--all", ok=False))
        self.assertEqual((self.repo / "a").read_text(encoding="utf-8"), "old")

    def test_dry_run_does_not_write_blobs(self):
        self.configure(check("test", "pass"), trust=False)
        (self.repo / "file").write_text("temporary local input", encoding="utf-8")
        blob = self.git("hash-object", "file")
        self.assertIn("test", self.git("dai", "verify", "--dry-run"))
        self.git("cat-file", "-e", blob, ok=False)

    def test_final_index_guard_and_missing_hook(self):
        self.configure(check("test", "pass"))
        hook = self.repo / ".git/hooks/pre-commit"
        hook.write_bytes(b"#!/bin/sh\ngit add extra\n")
        hook.chmod(0o755)
        self.git("dai", "begin", "job")
        (self.repo / "item").touch()
        (self.repo / "extra").touch()
        args = ("dai", "new", "--session", "job", "-m", test_commit.TITLE, "--", "item")
        self.assertIn("changed", self.git(*args, ok=False))
        self.assertEqual(self.git("rev-parse", "--revs-only", "HEAD"), "")
        (self.repo / ".git/hooks/commit-msg").unlink()
        self.assertIn("commit-msg", self.git(*args, ok=False))

    def test_default_scope_and_pre_commit_conflict(self):
        self.configure(check("lint", "raise SystemExit(1)"))
        self.git("commit", "--allow-empty", "-m", test_commit.TITLE)
        hook = self.repo / ".git/hooks/pre-commit"
        hook.write_text("my custom hook", encoding="utf-8")
        self.install()
        config = self.repo / ".dai/config.toml"
        config.write_bytes(config.read_bytes().replace(b"[verification]", b'[verification]\nscope="all"'))
        self.assertIn("Conflict", self.install(ok=False))
        self.assertEqual(hook.read_text(encoding="utf-8"), "my custom hook")

    def test_disabled_dependency_error_and_fail_fast(self):
        self.configure(check("skip", "pass", "enabled=false")
                       + check("needed", "pass", 'depends_on=["skip"]')
                       + check("last", "pass"))
        self.assertIn("blocked by skip", self.git("dai", "verify", "--all", ok=False))
        self.assertIn("fail_fast", self.git("dai", "verify", "--report"))

    def test_missing_executable_reports_error(self):
        self.configure('[checks.missing]\ncommand = "does-not-exist-DAI-test"')
        self.assertIn("ERROR", self.git("dai", "verify", "--all", ok=False))

    def test_change_to_disabled_settings_during_session(self):
        config = self.configure(check("test", "pass"))
        self.git("dai", "begin", "job")
        config.write_bytes(config.read_bytes().replace(b"[verification]", b"[verification]\nenabled=false"))
        (self.repo / "file").touch()
        self.assertIn("settings changed", self.git("dai", "new", "--session", "job", "-m",
                                                   test_commit.TITLE, "--", "file", ok=False))

    def test_fix_index_policy_over_unstaged_disable(self):
        rules = self.configure(check("required", "from pathlib import Path; assert not Path('bad').exists()"),
                               'scope="all"', split=True)
        self.install()
        self.git("add", ".")
        self.git("commit", "-m", test_commit.TITLE)
        rules.write_bytes(rules.read_bytes().replace(b"\n[verification]", b"\n[verification]\nenabled=false"))
        (self.repo / "bad").touch()
        self.git("add", "bad")
        self.assertIn("FAILED", self.git("commit", "-m", test_commit.TITLE, ok=False))
        self.git("dai", "begin", "task")
        (self.repo / "new").touch()
        self.git("dai", "new", "--session", "task", "-m", test_commit.TITLE, "--", "new", ok=False)

    def test_fix_no_matches_need_no_trust(self):
        self.configure(check("code", "raise SystemExit(1)", 'include=["**/*.cpp"]'),
                       'scope="all"', trust=False)
        self.install()
        self.git("dai", "begin", "docs")
        (self.repo / "readme").touch()
        self.assertIn("SKIPPED", self.git("dai", "verify"))
        self.git("dai", "new", "--session", "docs", "-m", test_commit.TITLE, "--", "readme")
        (self.repo / "notes").touch()
        self.git("add", "notes")
        self.git("commit", "-m", test_commit.TITLE)
        (self.repo / "code.cpp").touch()
        self.git("add", "code.cpp")
        self.assertIn("--trust", self.git("commit", "-m", test_commit.TITLE, ok=False))

    def test_fix_resume_only_failed_paths(self):
        self.configure(check("test", "from pathlib import Path; assert Path('a').read_text(encoding='utf-8')=='fixed'"),
                       "max_retries=0")
        (self.repo / "user").touch()
        self.git("dai", "begin", "job")
        (self.repo / "a").write_text("wrong", encoding="utf-8")
        args = ("dai", "new", "--session", "job", "-m", test_commit.TITLE, "--")
        self.assertIn("FAILED", self.git(*args, "a", ok=False))
        self.git("dai", "end", "job")
        self.git("dai", "begin", "job")
        (self.repo / "a").write_text("fixed", encoding="utf-8")
        self.assertIn("기존 변경", self.git(*args, "user", ok=False))
        self.git(*args, "a")
        self.assertEqual(self.git("show", "HEAD:a"), "fixed")
        self.assertEqual(self.git("ls-files"), "a")

    def test_fix_resume_protects_intervening_user_edits(self):
        self.configure(check("test", "raise SystemExit(1)"), "max_retries=0")
        self.event("UserPromptSubmit")
        (self.repo / "a").write_text("ai", encoding="utf-8")
        self.commit("new", "a", ok=False)
        self.event("Stop")
        (self.repo / "a").write_text("user", encoding="utf-8")
        self.event("UserPromptSubmit", 2)
        self.assertIn("기존 변경", self.commit("new", "a", ok=False))
        self.assertEqual((self.repo / "a").read_text(encoding="utf-8"), "user")

    def test_fix_partial_settings_commit_cannot_skip_check(self):
        rules = self.configure(check("test", "pass"), split=True)
        self.git("add", ".")
        self.git("commit", "-m", test_commit.TITLE)
        rules.write_bytes(rules.read_bytes().replace(b"\n[verification]", b"\n[verification]\nenabled=false"))
        self.event("UserPromptSubmit")
        config = self.repo / ".dai/config.toml"
        config.write_bytes(config.read_bytes() + b"\n# unrelated\n")
        self.assertIn("settings differ", self.commit("new", ".dai/config.toml", ok=False))

    def test_fix_resume_rejects_user_staging(self):
        self.configure(check("test", "raise SystemExit(1)"), "max_retries=0")
        self.event("UserPromptSubmit")
        (self.repo / "a").write_text("ai", encoding="utf-8")
        self.commit("new", "a", ok=False)
        self.event("Stop")
        self.git("add", "a")
        self.event("UserPromptSubmit", 2)
        self.assertIn("기존 변경", self.commit("new", "a", ok=False))
        self.assertEqual(self.git("show", ":a"), "ai")

    def test_fix_resume_after_trust_review(self):
        self.configure(check("test", "pass"), trust=False)
        self.event("UserPromptSubmit")
        (self.repo / "a").touch()
        self.assertIn("--trust", self.commit("new", "a", ok=False))
        self.event("Stop", stop_hook_active=True)
        self.git("dai", "verify", "--trust")
        self.event("UserPromptSubmit", 2)
        self.commit("new", "a")
        self.assertEqual(self.git("ls-files"), "a")
