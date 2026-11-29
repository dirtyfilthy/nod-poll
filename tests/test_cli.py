import json

from nod_poll.cli import _judge_chain, _tally_with_fallback


def _good_judge(messages):
    """A judge that extracts one claim per answer and groups them all together."""
    body = messages[-1].content
    if "Claims:" in body:
        ids = [line.split(":")[0] for line in body.split("Claims:\n")[1].splitlines()]
        return json.dumps({"groups": [{"point": "shared", "claims": ids}]})
    return '{"points": [{"claim": "a point"}]}'


def _refuses(messages):
    return ""  # a content-filter refusal


def _maker(behaviour, cost=1.0):
    """make_complete that returns `behaviour` for every model, charging `cost`."""
    return lambda model: (behaviour, (lambda: cost))


ANSWERED = [("m/one", "answer one"), ("m/two", "answer two")]


def test_judge_chain_appends_default_fallback(monkeypatch):
    monkeypatch.delenv("NOD_POLL_JUDGE_FALLBACK", raising=False)
    chain = _judge_chain("anthropic/claude-sonnet-5.5")
    assert chain[0] == "anthropic/claude-sonnet-5.5"
    assert "moonshotai/kimi-k3.1-pro" in chain


def test_judge_chain_respects_env_and_dedupes(monkeypatch):
    monkeypatch.setenv("NOD_POLL_JUDGE_FALLBACK", "x, y ,x")
    assert _judge_chain("x") == ["x", "y"]  # primary dropped from the tail


def test_judge_chain_empty_env_disables_fallback(monkeypatch):
    monkeypatch.setenv("NOD_POLL_JUDGE_FALLBACK", "")
    assert _judge_chain("sonnet") == ["sonnet"]


def test_falls_back_to_next_judge_on_refusal():
    def make(model):
        return (_refuses if model == "sonnet" else _good_judge), (lambda: 1.0)

    result, claims, used, cost, error = _tally_with_fallback(
        "q?", ANSWERED, ["sonnet", "kimi"], make
    )
    assert used == "kimi" and error == "" and result is not None
    assert result.points[0].count == 2
    assert cost == 2.0  # the refused judge's cost is counted too


def test_no_fallback_on_bad_json():
    # A malformed (non-empty) reply is not a refusal, so it stops at the first.
    result, claims, used, cost, error = _tally_with_fallback(
        "q?", ANSWERED, ["a", "b"], _maker(lambda m: "not json", cost=0.0)
    )
    assert result is None and used == "a" and error


def test_all_judges_refuse():
    result, claims, used, cost, error = _tally_with_fallback(
        "q?", ANSWERED, ["a", "b"], _maker(_refuses, cost=0.5)
    )
    assert result is None and used == "b" and error and cost == 1.0


def test_first_judge_succeeds_without_fallback():
    result, claims, used, cost, error = _tally_with_fallback(
        "q?", ANSWERED, ["sonnet", "kimi"], _maker(_good_judge, cost=0.75)
    )
    assert used == "sonnet" and error == "" and cost == 0.75
