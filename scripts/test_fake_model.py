"""Tests for the `fake_model` fixture in conftest.py, which tests an app that
uses Pippa's AI models with a scripted model.

NOT a test of your app, and not a file you need to touch. The fixture is a
thin layer over `pippa_agentapp_sdk.testing`; these tests hold it to what that
module does on its own, so the two cannot drift apart.

They check what the fixture does, never the SDK's own words or numbers: a
sentence a person reads, a default limit or the list of models an app may use
is taken from the installed SDK, which may be newer than this file.
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sdk = pytest.importorskip("pippa_agentapp_sdk")
testing = pytest.importorskip("pippa_agentapp_sdk.testing")

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)


def manifest(models=("pippa.fast",), **inference) -> dict:
    data = {
        "manifest_version": 1,
        "persistence": "none",
        "app_author_name": "Tidewatcher",
        "app": {"id": "hack.pier_tides", "name": "Pier Tides", "version": "0.1.0",
                "summary": "Says when the next high tide is at a pier you name."},
        "agent_types": ["personal"],
        "outcomes": [{
            "id": "tide.next",
            "summary": "Say when the next high tide is at a named pier",
            "example_phrases": ["when is high tide at", "next high tide", "tide times for"],
            "inputs": [{"name": "port", "type": "string", "required": False}],
            "output": [{"name": "answer", "type": "string"}],
        }],
    }
    if models:
        data["models"] = [{"id": model, "purpose": "Reads the tide table."} for model in models]
    if inference:
        data["inference"] = inference
    return data


class PierTides:
    """A small app that uses Pippa's AI models, built from a manifest mapping."""

    def __init__(self, data=None):
        self._manifest = sdk.validate_manifest(data or manifest(max_steps=3))

    @property
    def manifest(self):
        return self._manifest

    def handle(self, call):
        @sdk.tool
        def high_tides(port: str) -> list:
            """The next high tides at a pier.

            Args:
                port: The pier's name.
            """
            call.progress(f"Reading the tide table for {port}")
            return ["14:32", "02:51"]

        call.progress("Looking for the pier")
        result = sdk.Agent(call, instructions="Say when the next high tide is.",
                           tools=[high_tides]).run(call.inputs.get("port") or "Brighton")
        return sdk.Result(data={"answer": result.text}, narrative=result.user_message or None)


class AsksOnce(PierTides):
    def handle(self, call):
        return sdk.Result(data={"answer": call.ai.ask("When is high tide?")})


REPLIES = [{"tool": "high_tides", "arguments": {"port": "Brighton"}}, "High tide is at 14:32."]


def test_it_runs_an_outcome_exactly_as_run_outcome_does(fake_model):
    """Same answer, and the model asked the same things, as the SDK's own
    run_outcome with the same script: the fixture adds nothing to a run."""
    script = fake_model.reply(*REPLIES)
    ours = fake_model.run(PierTides(), "tide.next", {"port": "Brighton"}, now=NOW)

    theirs_model = testing.ScriptedModel(REPLIES)
    theirs = testing.run_outcome(PierTides(), "tide.next", {"port": "Brighton"},
                                 model=theirs_model, now=NOW)

    assert ours.result == theirs.result
    assert ours.attribution == theirs.attribution
    assert script.requests == theirs_model.requests
    assert script.remaining == 0


def test_it_keeps_what_the_app_sent_and_reported(fake_model):
    assert fake_model.requests == [] and fake_model.progress == []
    fake_model.reply(*REPLIES)
    completed = fake_model.run(PierTides, "tide.next", {"port": "Brighton"}, now=NOW)
    assert completed.result.data == {"answer": "High tide is at 14:32."}
    assert fake_model.progress == ["Looking for the pier", "Reading the tide table for Brighton"]
    assert [m["role"] for m in fake_model.requests[-1]["messages"]] == [
        "system", "user", "assistant", "tool"]
    assert isinstance(fake_model.inference, testing.FakeInference)
    assert (fake_model.inference.steps, fake_model.inference.tool_calls) == (2, 1)


def test_without_a_script_the_model_echoes(fake_model):
    completed = fake_model.run(AsksOnce(), "tide.next", {}, now=NOW)
    assert completed.result.data == {"answer": "When is high tide?"}


def test_the_question_gets_the_manifests_limits_and_some_can_change(fake_model):
    fake_model.run(AsksOnce(manifest(max_steps=3, max_seconds=30)), "tide.next", {}, now=NOW)
    assert fake_model.inference.limits.max_steps == 3
    assert fake_model.inference.limits.max_seconds == 30
    fake_model.run(AsksOnce(manifest(max_steps=3, max_seconds=30)), "tide.next", {}, now=NOW,
                   limits={"max_steps": 1})
    assert fake_model.inference.limits.max_steps == 1
    assert fake_model.inference.limits.max_seconds == 30
    assert fake_model.inference.limits.max_tool_calls == sdk.DEFAULT_LIMITS["max_tool_calls"]


def test_a_limit_is_kept_the_way_pippa_keeps_it(fake_model):
    fake_model.reply("At 14:32.")
    fake_model.run(PierTides(), "tide.next", {"port": "Brighton"}, now=NOW, limits={"max_steps": 1})
    assert fake_model.requests[-1]["tool_choice"] == "none"   # the last step must answer

    fake_model.reply({"error": "limit_reached", "limit": "max_steps"})
    completed = fake_model.run(PierTides(), "tide.next", {"port": "Brighton"}, now=NOW)
    assert completed.result.narrative == sdk.LimitReached("max_steps", value=3).user_message


def test_a_refusal_reaches_the_app_as_the_sdks_error(fake_model):
    fake_model.reply({"error": "budget_exhausted", "scope": "app"})
    with pytest.raises(sdk.BudgetExhausted) as failure:
        fake_model.run(AsksOnce(), "tide.next", {}, now=NOW)
    assert failure.value.scope == "app"
    assert failure.value.user_message == sdk.BudgetExhausted("app").user_message


def test_only_models_an_app_may_use_are_given_as_run_outcome_gives_them(fake_model):
    """A model the SDK approves, such as pippa.ocr, validates without the
    approved list, but no question may use it unless it is one an app may
    chat with: the same refusal from the fixture as from run_outcome."""
    others = [m for m in sdk.approved_model_ids() if m not in sdk.APP_CHAT_MODELS]
    if not others:
        pytest.skip("every model this SDK approves is one an app may use")
    data = manifest(models=(others[0],))
    with pytest.raises(sdk.ModelNotAllowed):
        fake_model.run(AsksOnce(data), "tide.next", {}, now=NOW)
    with pytest.raises(sdk.ModelNotAllowed):
        testing.run_outcome(AsksOnce(data), "tide.next", {}, now=NOW)


def test_an_app_without_models_gets_no_model_at_all(fake_model):
    data = manifest(models=())
    with pytest.raises(sdk.InferenceUnavailable) as failure:
        fake_model.run(AsksOnce(data), "tide.next", {}, now=NOW)
    assert failure.value.user_message == sdk.InferenceUnavailable().user_message
    assert fake_model.requests == []


def two_models():
    """Pier Tides with a second model, of the other family, to fall back to."""
    return PierTides(manifest(models=("pippa.fast", "pippa.small"), max_steps=3))


def test_each_model_can_have_a_script_of_its_own(fake_model):
    """The way to test a fallback: the first model is unavailable (asked
    twice, as the SDK asks once more), and the second answers the rest."""
    unavailable = fake_model.reply({"error": "model_unavailable"}, {"error": "model_unavailable"},
                                   model="pippa.fast")
    second = fake_model.reply(*REPLIES, model="pippa.small")
    assert isinstance(fake_model.model, dict) and set(fake_model.model) == {"pippa.fast", "pippa.small"}
    completed = fake_model.run(two_models(), "tide.next", {"port": "Brighton"}, now=NOW)
    assert completed.result.data == {"answer": "High tide is at 14:32."}
    assert unavailable.remaining == 0 and second.remaining == 0
    assert [request["model"] for request in fake_model.requests] == [
        "pippa.fast", "pippa.fast", "pippa.small", "pippa.small"]


def test_one_refusal_alone_runs_out_of_replies(fake_model):
    """The SDK asks an unavailable model once more before it gives up, and
    that call needs a reply too."""
    fake_model.reply({"error": "model_unavailable"})
    with pytest.raises(AssertionError, match="ran out of replies"):
        fake_model.run(AsksOnce(), "tide.next", {}, now=NOW)


def test_a_model_with_no_script_of_its_own_is_named(fake_model):
    fake_model.reply({"error": "model_unavailable"}, {"error": "model_unavailable"},
                     model="pippa.fast")
    with pytest.raises(AssertionError, match="pippa.small"):
        fake_model.run(two_models(), "tide.next", {"port": "Brighton"}, now=NOW)


def test_a_script_for_every_model_replaces_the_ones_for_each(fake_model):
    fake_model.reply("At 14:32.", model="pippa.fast")
    script = fake_model.reply("At 14:32.")
    assert fake_model.model is script
    with pytest.raises(TypeError):
        fake_model.reply("At 14:32.", model=3)


def test_every_model_refused_ends_in_the_sdks_error(fake_model):
    """A function of the request answers every call, retries and fallbacks
    included: the simplest way to see ModelUnavailable."""
    with pytest.raises(sdk.ModelUnavailable) as failure:
        fake_model.run(two_models(), "tide.next", {"port": "Brighton"}, now=NOW,
                       model=lambda request: {"error": "model_unavailable"})
    assert failure.value.user_message == sdk.ModelUnavailable().user_message


def test_a_slow_model_runs_the_question_out_of_time_without_waiting(fake_model):
    """`seconds_per_call` moves the fake's own clock: the Agent stops when too
    little of the question's time is left for another call."""
    data = manifest(max_steps=6, max_seconds=30)
    fake_model.reply(*[{"tool": "high_tides", "arguments": {"port": "Brighton"}}] * 6)
    completed = fake_model.run(PierTides(data), "tide.next", {"port": "Brighton"}, now=NOW,
                               seconds_per_call=12)
    assert completed.result.narrative == sdk.LimitReached("max_seconds", value=30).user_message
    assert 1 < fake_model.inference.steps < 6     # time ended it, not steps
    fake_model.reply("At 14:32.")
    fake_model.run(AsksOnce(data), "tide.next", {}, now=NOW)
    assert fake_model.inference.seconds_per_call == testing.FakeInference().seconds_per_call


def load_conftest():
    """This repository's conftest.py, loaded again under a name of its own, so
    its helpers can be called with a different SDK in place."""
    spec = importlib.util.spec_from_file_location("_template_conftest", ROOT / "conftest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_conftest_needs_no_sdk_to_load(monkeypatch):
    """The tests in scripts/ run without the SDK, and conftest.py is loaded for
    every one of them, so it may import the SDK only when a test asks for a
    fake model."""
    monkeypatch.setitem(sys.modules, "pippa_agentapp_sdk", None)
    assert hasattr(load_conftest(), "FakeModel")


def test_without_the_sdk_a_test_that_needs_it_is_skipped_for_the_build_to_run(monkeypatch):
    """The SDK is not in this repository, so in a copy of it a test that asks
    for a fake model cannot run: it is skipped, saying the build runs it."""
    conftest = load_conftest()
    monkeypatch.setitem(sys.modules, "pippa_agentapp_sdk", None)
    with pytest.raises(pytest.skip.Exception) as skipped:
        conftest._ai_testing()
    assert "the build installs it and runs this test" in str(skipped.value)


def test_an_sdk_too_old_for_a_fake_model_fails_naming_its_version(monkeypatch):
    """Installed but too old is not the same: the build installed it, and an
    app tested against it would publish untested. That fails, saying why."""
    conftest = load_conftest()
    monkeypatch.delattr(sdk, "testing")
    monkeypatch.setitem(sys.modules, "pippa_agentapp_sdk.testing", None)
    with pytest.raises(pytest.fail.Exception) as failure:
        conftest._ai_testing()
    assert (f"needs Pippa SDK 0.2.0 or later, and the one the build installed is {sdk.__version__}"
            in str(failure.value))
