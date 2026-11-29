"""Write the poll's results: report.md to read, report.json to keep."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from nod_poll import citations
from nod_poll.citations import CiteCheck
from nod_poll.panel import Answer
from nod_poll.tally import Claim, Point, Tally


def short(model: str) -> str:
    return model.split("/", 1)[-1]


def render(
    question: str,
    repo: Path | None,
    judge: str,
    answers: list[Answer],
    tally: Tally | None,
    judge_cost: float,
    cites: dict[str, CiteCheck] | None = None,
) -> str:
    out = [f"# Poll\n\n> {question.strip()}\n"]
    if repo:
        out.append(f"Codebase: `{repo}`  ")
    answered = [a for a in answers if a.ok]
    total = sum(a.cost for a in answers) + judge_cost
    out.append(
        f"Panel: {len(answered)} of {len(answers)} answered · judge `{short(judge)}` · "
        f"total cost ${total:.4f}\n"
    )

    if tally and tally.points:
        n = tally.panel_size
        raters = {r.panelist for p in tally.points for r in p.ratings}
        if raters:
            out.append(
                f"Rated by {len(raters)} of {len(answered)} models. A point's score is the mean "
                "of the 1-5 ratings from the models that didn't make it, and each section is "
                "sorted by it.\n"
            )
        shared = [p for p in tally.points if p.count > 1]
        lone = [p for p in tally.points if p.count == 1]
        num = 0
        if shared:
            out.append("## Points more than one model made\n")
            for p in shared:
                num += 1
                out.append(_point(num, p, n))
        if lone:
            out.append("## Points only one model made\n")
            for p in lone:
                num += 1
                out.append(_point(num, p, n))
        if tally.disagreements:
            out.append("## Disagreements\n")
            for d in tally.disagreements:
                refs = " vs ".join(f"#{i + 1}" for i in d.points)
                out.append(f"- {d.topic or 'Conflicting points'}: {refs}")
            out.append("")
    elif answered:
        out.append("_No points were extracted; read the answers below._\n")

    out += _citations(cites)

    out.append("## Panel\n")
    out.append("| Model | Answer | Calls | Cost | Time |")
    out.append("| --- | --- | ---: | ---: | ---: |")
    for a in answers:
        if a.ok:
            status = f"[answer]({a.path})" + (" (from reply)" if a.source == "reply" else "")
        else:
            status = "failed: " + a.error.replace("|", "\\|").replace("\n", " ")[:120]
        out.append(f"| `{a.model}` | {status} | {a.calls} | ${a.cost:.4f} | {a.seconds:.0f}s |")
    out.append(f"| judge `{judge}` | | | ${judge_cost:.4f} | |")
    return "\n".join(out) + "\n"


def _citations(cites: dict[str, CiteCheck] | None) -> list[str]:
    """The citation-check section: how many `path:line` citations resolve
    against the codebase the panel saw, and the ones that didn't."""

    if not cites:
        return []
    checked = sum(c.checked for c in cites.values())
    if not checked:
        return []
    bad = sum(len(c.problems) for c in cites.values())
    out = ["## Citations\n", (
        f"{checked - bad} of {checked} `path:line` citations resolve against the "
        "codebase the panel saw, checked here rather than by the judge. A model "
        "that cites a file or line that isn't there has made it up.\n"
    )]
    flagged = [(m, c) for m, c in cites.items() if c.problems]
    if not flagged:
        out.append("All of them resolve.\n")
        return out
    for model, c in flagged:
        out.append(f"- `{model}` — {len(c.problems)} didn't resolve:")
        out += [f"  - `{p.ref}` — {p.reason}" for p in c.problems]
    out.append("")
    return out


def _point(num: int, p: Point, n: int) -> str:
    who = ", ".join(short(m) for m in p.panelists)
    if p.score is None:
        return f"{num}. **[{p.count}/{n}]** {p.point}  \n   _{who}_\n"
    shown = p.peer_ratings if p.scored_by_peers else p.ratings
    scores = ", ".join(f"{short(r.panelist)} {r.score}" for r in shown)
    by = "" if p.scored_by_peers else " (its own authors; nobody else rated it)"
    lines = [f"{num}. **[{p.count}/{n} · {p.score:.1f}]** {p.point}  ",
             f"   _{who}_ · rated {scores}{by}"]
    # Why a model that didn't make the point marked it down.
    lines += [f"   - {short(r.panelist)} ({r.score}): {r.note}"
              for r in p.peer_ratings if r.score <= 2 and r.note]
    return "\n".join(lines) + "\n"


def write(
    run_dir: Path,
    question: str,
    repo: Path | None,
    judge: str,
    answers: list[Answer],
    tally: Tally | None,
    claims: list[Claim],
    judge_cost: float,
    judge_error: str = "",
) -> Path:
    cites = citations.check_answers(answers, repo) if repo and repo.is_dir() else {}
    md = render(question, repo, judge, answers, tally, judge_cost, cites)
    if judge_error:
        md += f"\n**Tally failed:** {judge_error}\n"
    (run_dir / "report.md").write_text(md, encoding="utf-8")
    data = {
        "question": question,
        "repo": str(repo) if repo else None,
        "judge": judge,
        "judge_cost": judge_cost,
        "judge_error": judge_error or None,
        "answers": [
            {k: v for k, v in asdict(a).items() if k != "text"}
            | {"path": a.path}
            | ({"citations": asdict(cites[a.model])} if a.model in cites else {})
            for a in answers
        ],
        "points": [
            {
                "point": p.point,
                "count": p.count,
                "panelists": p.panelists,
                "score": None if p.score is None else round(p.score, 2),
                "ratings": [asdict(r) for r in p.ratings],
                "claims": [asdict(c) for c in p.claims],
            }
            for p in (tally.points if tally else [])
        ],
        "disagreements": [asdict(d) for d in (tally.disagreements if tally else [])],
        "claims": [asdict(c) for c in claims],
    }
    (run_dir / "report.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return run_dir / "report.md"
