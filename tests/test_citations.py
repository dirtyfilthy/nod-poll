from nod_poll.citations import check, check_answers
from nod_poll.panel import Answer


def repo(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "foo.py").write_text("\n".join(f"line {i}" for i in range(1, 21)))
    (tmp_path / "src" / "pkg").mkdir()
    (tmp_path / "src" / "pkg" / "bar.py").write_text("one\ntwo\nthree\n")
    (tmp_path / "README.md").write_text("# title\n\nbody\n")
    # Two files that share a basename, so a bare-name citation is ambiguous.
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "dup.py").write_text("x\ny\n")
    (tmp_path / "b" / "dup.py").write_text("x\ny\n")
    return tmp_path


def test_resolves_good_citations(tmp_path):
    r = repo(tmp_path)
    c = check("See `src/foo.py:10` and src/pkg/bar.py:2-3 and README.md:1.", r)
    assert c.checked == 3 and c.resolved == 3 and c.problems == []


def test_flags_missing_file(tmp_path):
    c = check("The fix is in src/nope.py:4.", repo(tmp_path))
    assert c.checked == 1 and c.resolved == 0
    (p,) = c.problems
    assert p.ref == "src/nope.py:4" and "no such file" in p.reason


def test_flags_out_of_range_line(tmp_path):
    c = check("Look at src/foo.py:999, also src/pkg/bar.py:1,2 fine.", repo(tmp_path))
    refs = {p.ref: p.reason for p in c.problems}
    assert "src/foo.py:999" in refs and "20 lines" in refs["src/foo.py:999"]
    assert c.checked == 2 and c.resolved == 1  # bar.py:1,2 is in range


def test_range_endpoint_out_of_range(tmp_path):
    c = check("src/foo.py:18-25 spans past the end.", repo(tmp_path))
    assert [p.ref for p in c.problems] == ["src/foo.py:18-25"]


def test_bare_basename_resolves_when_unique(tmp_path):
    c = check("foo.py:5 is the spot.", repo(tmp_path))
    assert c.resolved == 1 and c.problems == []


def test_ambiguous_basename_is_left_alone(tmp_path):
    # dup.py matches two files; it exists, so no line check and no complaint.
    c = check("dup.py:999 appears twice in the tree.", repo(tmp_path))
    assert c.checked == 1 and c.resolved == 1 and c.problems == []


def test_strips_repo_mount_prefix(tmp_path):
    c = check("In the sandbox it's /repo/src/foo.py:3.", repo(tmp_path))
    assert c.resolved == 1 and c.problems == []


def test_ignores_non_citations(tmp_path):
    # A time, a version, a host:port and a bare word:number are not citations.
    text = "At 12:30, v1.2.3:4 shipped; see example.com:8080 and note:5."
    assert check(text, repo(tmp_path)).checked == 0


def test_dedupes_repeated_citations(tmp_path):
    c = check("src/foo.py:999 here and src/foo.py:999 again.", repo(tmp_path))
    assert c.checked == 1 and len(c.problems) == 1


def test_check_answers_skips_failures_and_keeps_order(tmp_path):
    r = repo(tmp_path)
    answers = [
        Answer(model="m/one", slug="m-one", text="src/foo.py:5", ok=True),
        Answer(model="m/two", slug="m-two", text="src/nope.py:1", ok=False),
        Answer(model="m/three", slug="m-three", text="src/nope.py:1", ok=True),
    ]
    out = check_answers(answers, r)
    assert list(out) == ["m/one", "m/three"]  # the failed one is skipped
    assert out["m/one"].problems == []
    assert out["m/three"].problems[0].ref == "src/nope.py:1"
