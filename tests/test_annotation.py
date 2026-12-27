"""Tests of the annotation with Claude with a fake client."""
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any, Callable, Optional

import anthropic
import httpx2
import pytest

from annotation import (
    BATCH_SIZE,
    AnnotationInput,
    CallBudgetExceededError,
    ClaudeAnnotator,
    FatalRequestError,
    QuotaExhaustedError,
    TransientAnnotationError,
    build_prompt,
    clean_annotation,
    extraction_hash,
)
from schema import ItemAnnotation
from settings import Settings


def label(number: int, **overrides: Any) -> dict[str, Any]:
    """Returns a valid model answer for one item."""
    base = {
        "item_number": number, "is_political": True, "political_level": "Federal", "states_concerned": [],
        "cap_topic": "Macroeconomics", "cap_topics_secondary": [], "issue_detail": "Haushalt 2027",
        "article_type": "News", "event_types": ["Coalition conflict"], "event_status": "Ongoing",
        "government_involved": True,
        "parties": [{"party": "CDU_CSU", "role": "Initiator", "tone": "Neutral", "quoted": True},
                    {"party": "SPD", "role": "Target", "tone": "Negative", "quoted": False}],
        "politicians": [{"name": "Max Muster", "party": "SPD", "role": "Commentator", "tone": "Neutral"}],
        "overall_tone": "Negative", "government_tone": "Negative", "frame": "Conflict",
        "conflict_pairs": [{"party_a": "SPD", "party_b": "CDU_CSU"}], "reports_poll": False,
        "poll_institute": None, "upcoming_events": [], "communication_type": "Not applicable",
        "populism_markers": [],
    }
    base.update(overrides)
    return base


def response(items: list[dict[str, Any]], stop_reason: str = "end_turn") -> SimpleNamespace:
    """Builds a fake Message with a thinking block and the JSON answer."""
    return SimpleNamespace(
        content=[SimpleNamespace(type="thinking", thinking=""),
                 SimpleNamespace(type="text", text=json.dumps({"items": items}))],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=1_000, cache_creation_input_tokens=0, cache_read_input_tokens=4_000,
                              output_tokens=500, output_tokens_details=SimpleNamespace(thinking_tokens=100)),
    )


def api_error(kind: type[anthropic.APIStatusError], status: int, headers: dict[str, str] | None = None,
              error_code: str | None = None) -> anthropic.APIStatusError:
    """Builds an error as raised by the SDK."""
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    body = {"type": "error", "error": {"type": "error", "message": "message", "details": {"error_code": error_code}}}
    return kind("message", response=httpx2.Response(status, headers=headers or {}, request=request), body=body)


class FakeClient:
    """Fake client of the Claude API whose responses are produced by a function of the prompt."""

    def __init__(self, answer: Callable[[str], SimpleNamespace]) -> None:
        self.prompts: list[str] = []
        self.requests: list[dict[str, Any]] = []
        self.messages = SimpleNamespace(create=self._create, batches=None)
        self._answer = answer

    def _create(self, **request: Any) -> SimpleNamespace:
        prompt = request["messages"][0]["content"]
        self.prompts.append(prompt)
        self.requests.append(request)
        return self._answer(prompt)


def items(count: int) -> list[AnnotationInput]:
    return [AnnotationInput(kind="news article", source="News Example (national daily newspaper)",
                            published="2026-10-19", title=f"Titel {n}", teaser="Teaser") for n in range(count)]


def annotator(answer: Callable[[str], SimpleNamespace], **overrides: Any) -> tuple[ClaudeAnnotator, FakeClient]:
    client = FakeClient(answer)
    settings = Settings(**overrides)
    return ClaudeAnnotator(settings, client=client, sleep=lambda s: None, clock=lambda: 0.0), client


def test_annotate_aligns_labels_with_items_by_number() -> None:
    def answer(prompt: str) -> SimpleNamespace:
        return response([label(2, cap_topic="Health"), label(1)])

    ann, _ = annotator(answer)
    labels = ann.annotate(items(2))

    assert labels[0] is not None and labels[0].cap_topic == "Macroeconomics"
    assert labels[1] is not None and labels[1].cap_topic == "Health"


def test_annotate_returns_none_for_items_missing_in_the_response() -> None:
    ann, _ = annotator(lambda prompt: response([label(1)]))
    labels = ann.annotate(items(3))
    assert labels[0] is not None and labels[1] is None and labels[2] is None


def test_unusable_response_is_split_until_single_items() -> None:
    def answer(prompt: str) -> SimpleNamespace:
        count = prompt.count("\nKind:")
        if count > 1:
            return response([], stop_reason="max_tokens")
        return response([label(1)])

    ann, client = annotator(answer)
    labels = ann.annotate(items(4))

    assert all(result is not None for result in labels)
    assert len(client.prompts) == 1 + 2 + 4


def test_call_budget_stops_the_annotation() -> None:
    ann, _ = annotator(lambda prompt: response([label(1)]), max_claude_calls_per_run=1)
    ann.annotate(items(1))
    with pytest.raises(CallBudgetExceededError):
        ann.annotate(items(1))


def test_call_budget_holds_across_threads() -> None:
    ann, client = annotator(lambda prompt: response([label(1)]), max_claude_calls_per_run=3)

    def call(_: int) -> bool:
        try:
            ann.annotate(items(1))
        except CallBudgetExceededError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(call, range(8)))

    assert sum(results) == 3
    assert len(client.prompts) == 3 and ann.usage.calls == 3


def test_annotate_rejects_oversized_batches() -> None:
    ann, _ = annotator(lambda prompt: response([]))
    with pytest.raises(ValueError):
        ann.annotate(items(BATCH_SIZE + 1))


def test_clean_annotation_normalizes_lists_and_press_fields() -> None:
    raw = ItemAnnotation.model_validate(label(
        1,
        parties=[{"party": "SPD", "role": "Target", "tone": "Negative", "quoted": False},
                 {"party": "SPD", "role": "Initiator", "tone": "Positive", "quoted": True}],
        conflict_pairs=[{"party_a": "SPD", "party_b": "SPD"}, {"party_a": "SPD", "party_b": "AFD"},
                        {"party_a": "AFD", "party_b": "SPD"}],
        cap_topics_secondary=["Macroeconomics", "Health", "Labor", "Energy"],
        upcoming_events=[{"event_type": "Legislation", "date": "2026-11-05"},
                         {"event_type": "Legislation", "date": "next week"},
                         {"event_type": "Legislation", "date": "2020-01-01"}],
        communication_type="Policy proposal", populism_markers=["Anti-elite"], issue_detail="  Haushalt   2027 ",
    ))

    news = clean_annotation(raw, "news article", "2026-10-19")
    press = clean_annotation(raw, "press release", "2026-10-19")

    assert [p.party for p in news.parties] == ["SPD"] and news.parties[0].tone == "Negative"
    assert [(p.party_a, p.party_b) for p in news.conflict_pairs] == [("AFD", "SPD")]
    assert news.cap_topics_secondary == ["Health", "Labor"]
    assert [e.date for e in news.upcoming_events] == ["2026-11-05"]
    assert news.issue_detail == "Haushalt 2027"
    assert news.communication_type == "Not applicable" and news.populism_markers == []
    assert press.communication_type == "Policy proposal" and press.populism_markers == ["Anti-elite"]


def test_build_prompt_numbers_items_and_marks_missing_text() -> None:
    prompt = build_prompt([AnnotationInput(kind="press release", source="SPD (party)", published=None, title="T")])
    assert "Item 1" in prompt and "Kind: press release" in prompt
    assert "Published: (unknown)" in prompt and "Teaser: (none)" in prompt


def test_requests_set_the_effort_the_schema_and_no_sampling_values() -> None:
    claude, client = annotator(lambda prompt: response([label(1)]))
    claude.annotate(items(1))

    request = client.requests[0]
    assert request["model"] == Settings().claude_model
    assert request["output_config"]["effort"] == "low"
    assert request["output_config"]["format"]["schema"]["additionalProperties"] is False
    assert request["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert not {"temperature", "top_p", "top_k", "thinking"} & request.keys()


class FakeBatches:
    """Fake Message Batches API that ends a batch after a number of polls or, if it does not end, when canceled."""

    def __init__(self, answers: list[Optional[SimpleNamespace]], polls: Optional[int]) -> None:
        self.answers = answers
        self.polls = polls
        self.requests: list[dict[str, Any]] = []
        self.canceled = False
        self.interruptions = 0

    def _batch(self, status: str) -> SimpleNamespace:
        return SimpleNamespace(id="batch", processing_status=status)

    def create(self, requests: list[dict[str, Any]]) -> SimpleNamespace:
        self.requests = requests
        return self._batch("in_progress")

    def retrieve(self, batch_id: str) -> SimpleNamespace:
        if self.polls is not None:
            self.polls -= 1
            if self.polls == 1:
                raise api_error(anthropic.OverloadedError, 529)
        return self._batch("ended" if self.canceled or self.polls == 0 else "in_progress")

    def cancel(self, batch_id: str) -> SimpleNamespace:
        self.canceled = True
        return self._batch("canceling")

    def results(self, batch_id: str) -> list[SimpleNamespace]:
        if self.interruptions:
            self.interruptions -= 1
            raise httpx2.ReadError("connection lost")
        # The results have no fixed order
        return [SimpleNamespace(custom_id=request["custom_id"], result=SimpleNamespace(
                    type="succeeded" if answer else "canceled", message=answer))
                for request, answer in reversed(list(zip(self.requests, self.answers)))]


def batch_annotator(batches: Any) -> tuple[ClaudeAnnotator, FakeClient]:
    """Returns an annotator with a fake Message Batches API and a clock that advances while it sleeps."""
    now = [0.0]

    def sleep(seconds: float) -> None:
        now[0] += seconds

    client = FakeClient(lambda prompt: response([label(1)]))
    client.messages.batches = batches
    return ClaudeAnnotator(Settings(), client=client, sleep=sleep, clock=lambda: now[0]), client


def test_prefetched_answers_replace_the_requests() -> None:
    batches = FakeBatches([response([label(1)]), response([label(2), label(1)])], polls=3)
    batches.interruptions = 2
    claude, client = batch_annotator(batches)

    assert claude.prefetch([items(1), items(2)]) == 60.0
    assert claude.has_answer(items(2))
    labels = claude.annotate(items(1)) + claude.annotate(items(2))

    assert all(label is not None for label in labels) and len(labels) == 3
    assert client.prompts == [] and claude.usage.calls == 0
    assert claude.batch_usage.calls == 2 and claude.batch_usage.output_tokens == 1_000
    assert batches.requests[0]["params"]["output_config"]["effort"] == "low"


def test_a_slow_message_batch_is_canceled_and_its_open_requests_are_sent_normally() -> None:
    batches = FakeBatches([response([label(1)]), None], polls=None)
    claude, client = batch_annotator(batches)

    waited = claude.prefetch([items(1), items(2)])
    claude.annotate(items(1))
    claude.annotate(items(2))

    assert batches.canceled and 3600 <= waited < 3700
    assert len(client.prompts) == 1 and claude.usage.calls == claude.batch_usage.calls == 1


def test_a_rejected_message_batch_falls_back_to_normal_requests() -> None:
    def create(requests: list[dict[str, Any]]) -> SimpleNamespace:
        raise api_error(anthropic.BadRequestError, 400)

    claude, client = batch_annotator(SimpleNamespace(create=create))

    claude.prefetch([items(1)])
    assert claude.annotate(items(1))[0] is not None
    assert len(client.prompts) == 1


def test_a_message_batch_without_readable_results_is_canceled() -> None:
    batches = FakeBatches([response([label(1)])], polls=1)
    batches.polls = 2
    batches.interruptions = 5
    claude, client = batch_annotator(batches)

    claude.prefetch([items(1)])

    assert batches.canceled and not claude.has_answer(items(1))
    assert claude.annotate(items(1))[0] is not None and len(client.prompts) == 1


def test_usage_counts_the_tokens_of_all_calls() -> None:
    claude, _ = annotator(lambda prompt: response([label(1)]))
    claude.annotate(items(1))
    claude.annotate(items(1))

    assert vars(claude.usage) == {"calls": 2, "input_tokens": 2_000, "cache_write_tokens": 0,
                                  "cache_read_tokens": 8_000, "output_tokens": 1_000, "thinking_tokens": 200}


def test_refused_single_item_gets_no_labels() -> None:
    claude, _ = annotator(lambda prompt: response([], stop_reason="refusal"))
    assert claude.annotate(items(1)) == [None]


def test_rate_limit_is_waited_for_and_the_request_repeated() -> None:
    answers = iter([api_error(anthropic.RateLimitError, 429, {"retry-after": "7"}), response([label(1)])])

    def answer(prompt: str) -> SimpleNamespace:
        result = next(answers)
        if isinstance(result, Exception):
            raise result
        return result

    waits: list[float] = []
    claude = ClaudeAnnotator(Settings(), client=FakeClient(answer), sleep=waits.append, clock=lambda: 0.0)

    assert claude.annotate(items(1))[0] is not None
    assert 7.0 in waits


@pytest.mark.parametrize(("error", "expected"), [
    (api_error(anthropic.RateLimitError, 429, error_code="enforced_spend_limit_reached"), QuotaExhaustedError),
    (api_error(anthropic.PaymentRequiredError, 402), QuotaExhaustedError),
    (api_error(anthropic.BadRequestError, 400), FatalRequestError),
    (api_error(anthropic.AuthenticationError, 401), FatalRequestError),
    (api_error(anthropic.OverloadedError, 529), TransientAnnotationError),
    (anthropic.APITimeoutError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages")),
     TransientAnnotationError),
])
def test_api_errors_are_mapped(error: Exception, expected: type[Exception]) -> None:
    def answer(prompt: str) -> SimpleNamespace:
        raise error

    claude, client = annotator(answer)
    with pytest.raises(expected):
        claude.annotate(items(1))
    assert len(client.prompts) == 1


def test_extraction_hash_changes_with_the_model() -> None:
    assert extraction_hash(Settings()) != extraction_hash(Settings(claude_model="other-model"))
