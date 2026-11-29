"""Check the panel's `path:line` citations against the mounted codebase.

Panelists are asked to cite code as repo-relative `path:line` and they read the
repo before answering, so most citations resolve. But a model can still invent
one, and that is the one kind of hallucination a brainstorm is prone to. So
every citation is resolved to a file and line in the tree the panel saw, and
the ones that don't exist are flagged. No judge call: a grep is a surer check
than asking a model whether a line is real.

Only two failures are reported, both unambiguous: the file isn't in the tree,
or the line is past the end of the file. A citation by bare basename resolves
to a unique matching file; an ambiguous one is left alone rather than guessed.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

# Extensions that make a bare `name.ext:line` (no directory) a citation rather
# than a version, time or `host:port`. A path with a "/" is taken as a citation
# whatever its extension.
CODE_EXTS = frozenset("""
py pyi js jsx ts tsx mjs cjs go rs rb java kt kts scala c h cc cpp cxx hpp hh
cs php swift m mm lua pl pm r jl dart ex exs erl hs clj scm sh bash zsh fish ps1
sql proto graphql gql tf hcl md rst txt adoc toml yaml yml json jsonc ini cfg
conf env xml html htm css scss sass vue svelte dockerfile make mk cmake gradle
""".split())

# A path (with an extension) followed by one or more line references:
# "a", "a-b" or a comma list of those, e.g. src/x.py:12 or x.py:12,20-24.
_CITATION = re.compile(
    r"(?<![\w.-])"
    r"((?:/?[\w.-]+/)*[\w.-]+\.[A-Za-z0-9]{1,8})"
    r":(\d+(?:-\d+)?(?:,\s?\d+(?:-\d+)?)*)"
)
_LINES = re.compile(r"(\d+)(?:-(\d+))?")

Index = dict[str, list[Path]]


@dataclass
class Problem:
    ref: str  # the citation as written, e.g. "src/foo.py:219"
    reason: str


@dataclass
class CiteCheck:
    checked: int  # distinct citations considered
    resolved: int  # those that resolved to a real file and in-range lines
    problems: list[Problem]


def _is_citation(path: str, ext: str) -> bool:
    return "/" in path or ext.lower() in CODE_EXTS


def _lines(spec: str) -> list[int]:
    """The line numbers a spec refers to: both endpoints of each range."""

    out: list[int] = []
    for m in _LINES.finditer(spec):
        out.append(int(m.group(1)))
        if m.group(2):
            out.append(int(m.group(2)))
    return out


def _basename_index(repo: Path) -> Index:
    """Map each file's basename to its paths, for resolving citations that give
    only a name. Built once per report."""

    index: Index = {}
    for root, dirs, files in os.walk(repo):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            index.setdefault(name, []).append(Path(root) / name)
    return index


def _resolve(repo: Path, path: str, index: Index) -> Path | None | list[Path]:
    """The file a cited path points at: a Path if it resolves to one, a list if
    a bare basename matches several (exists, but can't pin the line), or None if
    nothing matches."""

    norm = path
    for prefix in ("/repo/", "repo/"):
        if norm.startswith(prefix):
            norm = norm[len(prefix):]
            break
    norm = norm.lstrip("/")
    if not norm:
        return None
    candidate = repo / norm
    if candidate.is_file():
        return candidate
    if "/" not in norm:
        matches = index.get(norm, [])
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            return matches
    return None


def _line_count(path: Path) -> int:
    try:
        with path.open("rb") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def check(text: str, repo: Path, index: Index | None = None) -> CiteCheck:
    """Resolve every distinct `path:line` in `text` against `repo`."""

    if index is None:
        index = _basename_index(repo)
    checked = resolved = 0
    problems: list[Problem] = []
    seen: set[str] = set()
    for m in _CITATION.finditer(text):
        path, spec = m.group(1), m.group(2)
        ext = path.rsplit(".", 1)[-1]
        if not _is_citation(path, ext):
            continue
        ref = f"{path}:{spec}"
        if ref in seen:
            continue
        seen.add(ref)
        checked += 1

        target = _resolve(repo, path, index)
        if target is None:
            problems.append(Problem(ref, "no such file in the codebase"))
            continue
        if isinstance(target, list):
            resolved += 1  # several files share the name; file exists, skip lines
            continue
        lines = _lines(spec)
        n = _line_count(target)
        over = [ln for ln in lines if ln < 1 or ln > n]
        if over:
            rel = _rel(target, repo)
            problems.append(Problem(ref, f"{rel} has {n} lines"))
        else:
            resolved += 1
    return CiteCheck(checked=checked, resolved=resolved, problems=problems)


def check_answers(answers, repo: Path) -> dict[str, CiteCheck]:
    """Check each answered panelist's citations, in panel order. The basename
    index is built once and shared."""

    index = _basename_index(repo)
    return {a.model: check(a.text, repo, index) for a in answers if a.ok and a.text}


def _rel(path: Path, repo: Path) -> str:
    try:
        return str(path.relative_to(repo))
    except ValueError:
        return path.name
