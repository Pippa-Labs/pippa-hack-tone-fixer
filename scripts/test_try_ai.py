"""Tests for scripts/try_ai.py, which asks an app one question with a fake of
Pippa's AI models.

NOT a test of your app, and not a file you need to touch. It covers the tool
that ships with the template, which is why it lives next to it. Each test
writes a small app of its own into a temporary folder, so it needs no app in
this repository, and none of them reaches the network: the apps' tools answer
from constants.

What try_ai.py prints is checked word for word, but the SDK's own words and
numbers in it (a default limit, a sentence a person reads) are taken from the
installed SDK, which may be newer than this file.
"""

from __future__ import annotations

import io
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import try_ai  # noqa: E402

sdk = pytest.importorskip("pippa_agentapp_sdk")
testing = pytest.importorskip("pippa_agentapp_sdk.testing")
inference_limits = pytest.importorskip("pippa_agentapp_sdk.inference_limits")

NOW = "2026-12-03T09:00:00+00:00"
#: The limits the test app does not declare, as the installed SDK fills them in.
DEFAULT = sdk.DEFAULT_LIMITS


def lookups(number: int) -> str:
    return try_ai.count(number, "lookup", "lookups")


def limits_line(steps: str, seconds: str) -> str:
    """The `Limits:` line for the test app, which declares only these two."""
    return (f"Limits: {steps}, {lookups(DEFAULT['max_tool_calls'])}, "
            f"{DEFAULT['max_output_tokens']} tokens an answer, "
            f"{DEFAULT['max_total_tokens']} tokens in all, {seconds}")

MANIFEST = """\
manifest_version: 1
persistence: none
app_author_name: "Tidewatcher"
app:
  id: hack.pier_tides
  name: Pier Tides
  version: 0.1.0
  summary: Says when the next high tide is at a pier you name.
agent_types: [personal]
{models}
outcomes:
  - id: tide.next
    summary: Say when the next high tide is at a named pier
    example_phrases: [when is high tide at, next high tide, tide times for]
    inputs:
      - {{name: port, type: string, required: false, description: The pier.}}
      - {{name: days, type: integer, required: false, description: How many days ahead.}}
    output:
      - {{name: answer, type: string}}
      - {{name: days, type: integer}}
"""

MODELS = """\
models:
  - {id: pippa.fast, purpose: Reads the tide table.}
inference:
  max_steps: 3
  max_seconds: 30
"""

APP = '''\
from pathlib import Path

from pippa_agentapp_sdk import Agent, AgentAppError, Result, load_manifest_file, tool, validate_manifest


class NoPort(AgentAppError):
    user_message = "Which pier do you mean?"


class App:
    def __init__(self):
        self._manifest = validate_manifest(load_manifest_file(Path(__file__).with_name("manifest.yaml")))

    @property
    def manifest(self):
        return self._manifest

    def handle(self, call):
        port = call.inputs.get("port") or ""
        if port == "crash":
            raise KeyError("tide table")
        if not port:
            raise NoPort("no port")

        @tool
        def high_tides(port: str) -> list:
            """The next high tides at a pier.

            Args:
                port: The pier's name.
            """
            call.progress(f"Reading the tide table for {port}")
            return ["14:32", "02:51"]

        call.progress("Looking for the pier")
        result = Agent(call, instructions="Say when the next high tide is.", tools=[high_tides]).run(port)
        text = result.text
        if result.stopped_by:
            text = " ".join(part for part in (result.user_message, result.text) if part)
        return Result(data={"answer": text, "days": call.inputs.get("days", 1)}, narrative=text)
'''

PLAIN_APP = '''\
from pathlib import Path

from pippa_agentapp_sdk import Result, load_manifest_file, validate_manifest


class App:
    def __init__(self):
        self._manifest = validate_manifest(load_manifest_file(Path(__file__).with_name("manifest.yaml")))

    @property
    def manifest(self):
        return self._manifest

    def handle(self, call):
        try:
            call.ai
        except Exception as exc:
            text = type(exc).__name__
        else:
            text = "it had a model"
        return Result(data={"answer": text, "days": 0}, narrative=text)
'''

TOOL_CALL = '{"tool": "high_tides", "arguments": {"port": "Brighton"}}'


@pytest.fixture
def ai_app(tmp_path):
    (tmp_path / "manifest.yaml").write_text(MANIFEST.format(models=MODELS), encoding="utf-8")
    (tmp_path / "app.py").write_text(APP, encoding="utf-8")
    return tmp_path


@pytest.fixture
def plain_app(tmp_path):
    (tmp_path / "manifest.yaml").write_text(MANIFEST.format(models=""), encoding="utf-8")
    (tmp_path / "app.py").write_text(PLAIN_APP, encoding="utf-8")
    return tmp_path


def ask(root, *argv):
    """(exit status, everything printed) for one run of try_ai.py."""
    out = io.StringIO()
    code = try_ai.main([*argv, "--now", NOW], root=root, out=out)
    return code, out.getvalue()


def test_it_prints_the_answer_the_data_the_steps_and_why_it_stopped(ai_app):
    code, printed = ask(ai_app, "tide.next", "--input", "port=Brighton",
                        "--reply", TOOL_CALL, "--reply", "High tide at Brighton is at 14:32.")
    assert code == 0
    assert "Pier Tides 0.1.0, tide.next, with a scripted model (2 replies)" in printed
    assert limits_line("3 model calls", "30 seconds") in printed
    assert "Progress\n  Looking for the pier\n  Reading the tide table for Brighton\n" in printed
    assert "Answer\n  High tide at Brighton is at 14:32.\n" in printed
    assert 'Data\n  {"answer": "High tide at Brighton is at 14:32.", "days": 1}\n' in printed
    assert f"Used: 2 of 3 model calls, 1 of {lookups(DEFAULT['max_tool_calls'])}, " in printed
    # Two model calls, on the fake's clock.
    assert f"{2 * testing.FakeInference().seconds_per_call:g} of 30 seconds" in printed
    assert printed.rstrip().endswith("Stopped: the model answered.")


def test_without_a_script_the_model_echoes(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton")
    assert code == 0
    assert "with an echoing model" in printed
    assert "Answer\n  Brighton\n" in printed
    assert "Stopped: the model answered." in printed


def test_a_reply_file_holds_the_script(ai_app, tmp_path_factory):
    replies = tmp_path_factory.mktemp("replies") / "replies.json"
    replies.write_text(f'[{TOOL_CALL}, "At 14:32."]', encoding="utf-8")
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton", "--replies", str(replies))
    assert code == 0
    assert "with a scripted model (2 replies)" in printed
    assert "Answer\n  At 14:32.\n" in printed


def test_one_reply_can_ask_for_several_tools_at_once(ai_app, tmp_path_factory):
    """A JSON list of tool calls is the model asking for several in one step,
    on the command line as in a file."""
    two_calls = f"[{TOOL_CALL}, {TOOL_CALL.replace('Brighton', 'Worthing')}]"
    assert try_ai.parse_reply(two_calls) == [
        {"tool": "high_tides", "arguments": {"port": "Brighton"}},
        {"tool": "high_tides", "arguments": {"port": "Worthing"}},
    ]
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton",
                        "--reply", two_calls, "--reply", "At 14:32 in both.")
    assert code == 0, printed
    assert f"Used: 2 of 3 model calls, 2 of {lookups(DEFAULT['max_tool_calls'])}, " in printed
    replies = tmp_path_factory.mktemp("replies") / "replies.json"
    replies.write_text(f'[{two_calls}, "At 14:32 in both."]', encoding="utf-8")
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton", "--replies", str(replies))
    assert code == 0, printed
    assert f"2 of {lookups(DEFAULT['max_tool_calls'])}" in printed
    # A list that is not tool calls is still the model's text.
    assert try_ai.parse_reply('["a", "b"]') == '["a", "b"]'
    assert try_ai.parse_reply("[]") == "[]"


def test_a_limit_pippa_refuses_at_is_named_as_why_it_stopped(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton",
                        "--reply", '{"error": "limit_reached", "limit": "max_steps"}')
    assert code == 0
    sentence = sdk.LimitReached("max_steps", value=3).user_message
    assert f"Answer\n  {sentence}\n" in printed
    assert "Stopped: max_steps: the Agent stopped at that limit, and the app answered with what it had." in printed


def test_a_limit_can_be_changed_for_one_run(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton", "--limit", "max_steps=1",
                        "--limit", "max_seconds=12", "--reply", "At 14:32.")
    assert code == 0
    assert limits_line("1 model call", "12 seconds") in printed
    assert f"Used: 1 of 1 model call, 0 of {lookups(DEFAULT['max_tool_calls'])}, " in printed


def test_a_limit_out_of_the_sdks_range_is_said_in_one_line(ai_app):
    most = sdk.PLATFORM_MAX_LIMITS["max_steps"]
    out = io.StringIO()
    code = try_ai.main(["tide.next", "--limit", f"max_steps={most + 1}"], root=ai_app, out=out)
    assert code == 2
    problem = inference_limits.limit_problem("max_steps", most + 1)
    assert out.getvalue() == f"Cannot ask it: --limit max_steps: it {problem}\n"


def test_an_error_the_app_raises_is_shown_with_the_sentence_a_person_reads(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton",
                        "--reply", '{"error": "budget_exhausted", "scope": "user"}')
    assert code == 1
    assert "Stopped: the app raised BudgetExhausted." in printed
    assert f"A person would read: {sdk.BudgetExhausted('user').user_message}" in printed
    code, printed = ask(ai_app, "tide.next")
    assert code == 1
    assert "Stopped: the app raised NoPort." in printed
    assert "A person would read: Which pier do you mean?" in printed


def test_a_crash_shows_pippas_sentence_and_the_traceback(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=crash")
    assert code == 1
    assert "Stopped: the app crashed with KeyError." in printed
    assert "A person would read: That app stopped unexpectedly. Try again in a moment." in printed
    assert "Traceback (most recent call last)" in printed


def test_running_out_of_scripted_replies_says_so(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton", "--reply", TOOL_CALL)
    assert code == 1
    assert "Stopped: the scripted model ran out of replies" in printed
    assert "Traceback" not in printed


def test_one_unavailable_reply_runs_out_and_says_why(ai_app):
    """The SDK asks an unavailable model once more, and that call needs a
    reply too: the message says so, because the app itself made one call."""
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton",
                        "--reply", '{"error": "model_unavailable"}')
    assert code == 1
    assert "Stopped: the scripted model ran out of replies" in printed
    assert "every attempt uses a reply" in printed
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton",
                        "--reply", '{"error": "model_unavailable"}',
                        "--reply", '{"error": "model_unavailable"}')
    assert code == 1
    assert "Stopped: the app raised ModelUnavailable." in printed
    assert f"A person would read: {sdk.ModelUnavailable().user_message}" in printed


def test_replies_left_over_are_counted(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton",
                        "--reply", "At 14:32.", "--reply", "spare", "--reply", "spare too")
    assert code == 0
    assert "2 scripted replies were not used." in printed


def test_a_reply_a_shell_took_the_quotes_out_of_is_pointed_out(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton", "--reply", "{tool: high_tides}")
    assert code == 0
    assert "starts like JSON but is not" in printed and "--replies" in printed


def test_inputs_are_read_by_their_declared_type(ai_app):
    code, printed = ask(ai_app, "tide.next", "-i", "port=12", "-i", "days=3", "--reply", "At 14:32.")
    assert code == 0
    assert '"days": 3' in printed
    outcome = sdk.validate_manifest(
        sdk.load_manifest_file(ai_app / "manifest.yaml")).outcome("tide.next")
    assert try_ai.parse_inputs(["port=12", "days=3", "port=a=b"], outcome) == {"port": "a=b", "days": 3}


@pytest.mark.parametrize("argv, said", [
    (("tide.next", "-i", "pier=Brighton"), "--input pier: tide.next has no input of that name (its inputs: port, days)"),
    (("tide.next", "-i", "Brighton"), "--input 'Brighton': write it as name=value"),
    (("tide.next", "-i", "days=three"), "--input days: its type is integer, so give its value as JSON"),
    (("tide.later",), "'tide.later' is not an outcome of this app (its outcomes: tide.next)"),
    (("tide.next", "--limit", "max_minutes=3"), "--limit 'max_minutes=3': write it as name=number"),
    (("tide.next", "--now", "teatime"), "--now 'teatime': give a date and time"),
])
def test_a_mistake_in_the_command_is_said_in_one_line(ai_app, argv, said):
    out = io.StringIO()
    code = try_ai.main(list(argv), root=ai_app, out=out)
    assert code == 2
    assert out.getvalue().startswith("Cannot ask it: ") and said in out.getvalue()


def test_a_folder_with_no_app_is_said_plainly(tmp_path):
    code, printed = ask(tmp_path, "tide.next")
    assert code == 2
    assert printed == f"Cannot ask it: there is no app.py in {tmp_path}\n"


def test_an_app_without_models_runs_as_any_other_app(plain_app):
    code, printed = ask(plain_app, "tide.next", "-i", "port=Brighton")
    assert code == 0
    assert "manifest.yaml declares no models, so this runs as Pippa runs any other app" in printed
    assert "Answer\n  InferenceUnavailable\n" in printed
    assert "Used: no model calls" in printed
    assert "Limits:" not in printed


def test_text_the_app_or_the_model_wrote_cannot_drive_the_terminal(ai_app):
    escape, override, carriage = chr(0x1B), chr(0x202E), chr(0x0D)
    sneaky = f"Tides{escape}[2J at 14:32{override}evil{carriage}overwritten"
    code, printed = ask(ai_app, "tide.next", "-i", "port=Brighton", "--reply", sneaky)
    assert code == 0
    assert escape not in printed and override not in printed and carriage not in printed
    assert "Tides\\x1b[2J at 14:32\\u202eevil\\x0doverwritten" in printed
    assert try_ai.printable("line one\n\tline two") == "line one\n\tline two"
    assert try_ai.printable(chr(0x1F600)) == chr(0x1F600)


def test_no_key_and_no_grant_is_ever_printed(ai_app, monkeypatch):
    value = "pier-tides-test-value-0000"  # pragma: allowlist secret
    (ai_app / ".env").write_text(f"PIER_TIDES_KEY={value}\n", encoding="utf-8")
    monkeypatch.delenv("PIER_TIDES_KEY", raising=False)
    args = try_ai.arguments().parse_args(["tide.next", "-i", "port=Brighton", "--now", NOW])
    out = io.StringIO()
    code = try_ai.main(["tide.next", "-i", "port=Brighton", "--now", NOW], root=ai_app, out=out)
    printed = out.getvalue()
    assert code == 0
    assert "read PIER_TIDES_KEY from .env (values not shown)" in printed
    assert value not in printed
    # Put back afterwards: the next run, or the next test, starts as this one did.
    assert "PIER_TIDES_KEY" not in os.environ
    sys.path.insert(0, str(ai_app))
    try:
        trial = try_ai.try_one(args, root=ai_app)
    finally:
        sys.path.remove(str(ai_app))
    grant = trial.gateway.grant_event()["grant"]
    report = io.StringIO()
    try_ai.report(trial, sdk, report)
    assert grant not in report.getvalue() and grant not in printed


def test_the_sdk_missing_or_too_old_is_said_plainly(ai_app, monkeypatch):
    # An SDK from before 0.2.0 has no `testing` module: neither the attribute
    # on the package nor anything to import.
    monkeypatch.delattr(sdk, "testing")
    monkeypatch.setitem(sys.modules, "pippa_agentapp_sdk.testing", None)
    code, printed = ask(ai_app, "tide.next")
    assert code == 2
    assert f"this needs Pippa SDK 0.2.0 or later, and the one installed here is {sdk.__version__}" in printed
    assert "ask an organiser" in printed and "vendor/" not in printed
    monkeypatch.setitem(sys.modules, "pippa_agentapp_sdk", None)
    code, printed = ask(ai_app, "tide.next")
    assert code == 2
    assert printed.startswith("Cannot ask it: the Pippa SDK is not installed.")
    # Nothing in a public repository installs the SDK: a test is the way to try it.
    assert "only the build" in printed and "fake_model" in printed
    assert "requirements-dev.txt" not in printed


def test_the_sdk_is_put_back_as_it_was(ai_app):
    """try_ai.py watches `Agent.run` to see why a loop stopped. Afterwards the
    SDK is exactly as it was, and the app's module is not left behind."""
    before = sdk.Agent.run
    modules = set(sys.modules)
    path = list(sys.path)
    ask(ai_app, "tide.next", "-i", "port=Brighton", "--reply", "At 14:32.")
    ask(ai_app, "tide.next", "-i", "port=crash")
    assert sdk.Agent.run is before
    assert not [name for name in set(sys.modules) - modules if name.startswith("_pippa_try_ai_app_")]
    assert sys.path == path


def test_the_fake_gateway_is_the_sdks_own():
    """Only the round trip is watched; what a refusal means, and every limit,
    is the SDK's FakeInference, itself the transport production uses."""
    from pippa_agentapp_sdk.transport import InferenceTransport

    watched = try_ai.watched_gateway(testing)
    assert issubclass(watched, testing.FakeInference)
    assert issubclass(watched, InferenceTransport)
    assert {name for name, value in vars(watched).items() if callable(value)} == {
        "__init__", "exchange"}


def test_a_reply_is_text_unless_it_is_one_of_the_testing_forms():
    assert try_ai.parse_reply("High tide at 14:32.") == "High tide at 14:32."
    assert try_ai.parse_reply(TOOL_CALL) == {"tool": "high_tides", "arguments": {"port": "Brighton"}}
    assert try_ai.parse_reply('{"error": "model_unavailable"}') == {"error": "model_unavailable"}
    # A JSON answer the app asked for (json=True) is the model's text, not a form.
    assert try_ai.parse_reply('{"departures": []}') == '{"departures": []}'
