from hydro.models.evaluation import EvalQuestion, EvalResult, ExpectedSource
from hydro.services.evaluation import source_hit, summarize

QUESTION = EvalQuestion(
    id="Q1",
    question="?",
    roles=("truc_ca",),
    expected=(ExpectedSource(document_id="QT", pages=(10,)),),
)


def test_source_hit_allows_adjacent_pages_only_within_tolerance() -> None:
    assert source_hit(QUESTION, [("QT", 11)], tolerance=1)
    assert not source_hit(QUESTION, [("QT", 12)], tolerance=1)
    assert not source_hit(QUESTION, [("KHAC", 10)], tolerance=1)


def _result(id_: str, **values: object) -> EvalResult:
    base: dict[str, object] = {
        "id": id_,
        "status": "answered",
        "cited": (("QT", 10),),
        "source_hit": True,
        "refusal_correct": None,
        "judge_score": 2,
        "latency_ms": 1000,
        "model_calls": 3,
        "prompt_tokens": 100,
        "completion_tokens": 10,
    }
    base.update(values)
    return EvalResult.model_validate(base)


def test_summary_counts_hits_refusals_and_p95() -> None:
    results = [
        _result("a"),
        _result("b", source_hit=False, judge_score=0, latency_ms=9000),
        _result(
            "c",
            status="no_information",
            cited=(),
            source_hit=None,
            refusal_correct=True,
            judge_score=None,
        ),
    ]
    summary = summarize(results)
    assert (summary.answerable, summary.source_hits) == (2, 1)
    assert (summary.unanswerable, summary.correct_refusals) == (1, 1)
    assert (summary.judged, summary.judge_correct) == (2, 1)
    assert summary.p95_latency_ms == 9000
    assert summary.model_calls == 9
