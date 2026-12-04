"""Ask your app one question with a fake of Pippa's AI models, and see what it does.

NOT A BUILDER TASK, and never deployed: nothing in `scripts/` is. It is for an
app that declares `models:` in manifest.yaml (docs/AI_APPS.md). It needs the
Pippa SDK, which is not in this repository, so it runs only where the SDK is
already installed (`python -c "import pippa_agentapp_sdk"` works). Where it is
not, write the question as a test with the `fake_model` fixture, and the build
runs it. Where it is, Claude Code runs it like this:

    python scripts/try_ai.py walk.weather --input question="a walk in Keswick on Saturday" \
        --reply '{"tool": "find_place", "arguments": {"name": "Keswick"}}' \
        --reply "Saturday morning is driest."

It runs one outcome through the SDK's own runner, as Pippa runs it, with a
model you script in place of Pippa's real ones, behind the SDK's fake of
Pippa's AI gateway, which keeps the question's limits the way Pippa does. Then
it prints the answer, the data, the progress lines, how many model calls,
lookups, tokens and seconds the question used, and why it stopped.

**The model.** Each `--reply` answers one model call, in order: text, or one of
the JSON forms `pippa_agentapp_sdk.testing` reads, such as
`{"tool": "find_place", "arguments": {"name": "Keswick"}}` (the model asks for
a tool), a JSON list of those (it asks for several tools in one step) or
`{"error": "limit_reached", "limit": "max_steps"}` (Pippa refuses the call at a
limit). `--replies FILE` reads a JSON list of replies, any of which may itself
be a list of tool calls; it is easier than quoting JSON for a shell. With
neither, every call is answered with the last thing the app said to the model:
enough to see the app's own steps run. `--limit max_steps=2` changes one of
the question's limits.

A call the SDK makes for the app uses a reply too: a busy or unavailable
refusal (`{"error": "model_unavailable"}`) is asked again once, and an
unavailable model is then replaced by the app's next declared model, asked
twice the same way. Script each of those attempts.

**Only the model is fake.** The app's own code runs for real, and so do the
requests its tools make: every run sends real requests to the APIs the app
uses, so mind their usage policies (Nominatim's is one request a second, for
every user of the app together) and never run it in a loop. A test keeps those
requests offline (the `fake_model` fixture, docs/AI_APPS.md). Keys from `.env`
are read first, as `scripts/check.py` reads them (only names not already set),
and never printed.

Text the app or the model wrote is printed with its control characters shown
as escapes, so nothing it wrote can drive the terminal.

Exit status: 0 when the app answered, 1 when it raised an error instead (or the
scripted model ran out of replies), 2 when it could not be run at all.
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import os
import sys
import traceback
import unicodedata
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# The tool beside this one, imported by name because `scripts/` is on the path
# whenever this file runs (`python scripts/try_ai.py`).
try:
    import local_env
except ImportError:  # pragma: no cover - only in a repository missing the file
    local_env = None

# As in check.py: a Windows console on a legacy code page would otherwise
# mangle, or refuse, anything that is not ASCII.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent

#: The keys that make a reply one of the testing module's JSON forms rather
#: than text the model answers with.
REPLY_KEYS = frozenset({"tool", "error", "text", "tool_calls", "json"})
#: Input types given as text; every other type is read as JSON (a number,
#: true or false, a list, an object).
TEXT_TYPES = frozenset({"string", "timezone", "datetime", "duration"})
#: What Pippa tells the person when an app stops with something other than an
#: error of its own.
CRASHED = "That app stopped unexpectedly. Try again in a moment."
#: The SDK's own words when a scripted model has no reply left.
RAN_OUT = "ScriptedModel ran out of replies"
#: Characters shown as escapes: controls (an escape sequence starts with one),
#: invisible formatting such as a right-to-left override, and the rest that
#: have no business in a line of text. A line break and a tab are kept.
HIDDEN = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"})

SDK_MISSING = (
    "the Pippa SDK is not installed. It is not in this repository: only the build\n"
    "installs it. Write the question as a test with the fake_model fixture\n"
    "(docs/AI_APPS.md, \"Testing with a fake model\"), and the build runs it."
)
SDK_TOO_OLD = (
    "this needs Pippa SDK 0.2.0 or later, and the one installed here is {version}:\n"
    "Pippa's AI models are not open to apps on it yet. Nothing in the app is wrong:\n"
    "ask an organiser."
)


class UsageError(Exception):
    """Something stops the question from being asked at all. The message is for
    the person running this."""


# ── Printing what an app or a model wrote ────────────────────────────────────


def printable(value: Any) -> str:
    """`value` as text that is safe to print: every hidden character (see
    `HIDDEN`) is shown as an escape such as `\\x1b`, so nothing an app or a
    model wrote can move the cursor, recolour the terminal or hide part of a
    line. Line breaks and tabs stay as they are."""
    text = value if isinstance(value, str) else str(value)
    shown = []
    for char in text:
        if char not in "\n\t" and unicodedata.category(char) in HIDDEN:
            code = ord(char)
            if code < 0x100:
                shown.append(f"\\x{code:02x}")
            elif code < 0x10000:
                shown.append(f"\\u{code:04x}")
            else:
                shown.append(f"\\U{code:08x}")
        else:
            shown.append(char)
    return "".join(shown)


def indented(text: str, prefix: str = "  ") -> str:
    """Every line of `text`, printable and indented."""
    return "\n".join(prefix + line for line in printable(text).split("\n"))


def count(number: int, one: str, many: str) -> str:
    """`1 model call`, `3 model calls`."""
    return f"{number} {one if number == 1 else many}"


# ── Reading the command line ─────────────────────────────────────────────────


def is_tool_call(value: Any) -> bool:
    """Whether a JSON value is one tool call: `{"tool": "...", ...}`."""
    return isinstance(value, dict) and isinstance(value.get("tool"), str)


def parse_reply(text: str) -> Any:
    """A `--reply`: one of the testing module's JSON forms when it is a JSON
    object with one of their keys (see `REPLY_KEYS`), or a JSON list of tool
    calls (several tools asked for in one step); text otherwise."""
    stripped = text.strip()
    if stripped.startswith(("{", "[")):
        try:
            value = json.loads(stripped)
        except ValueError:
            return text
        if isinstance(value, dict) and REPLY_KEYS & value.keys():
            return value
        if isinstance(value, list) and value and all(is_tool_call(item) for item in value):
            return value
    return text


def looks_like_lost_json(text: str) -> bool:
    """Whether a reply starts like a JSON object but is not one: what a shell
    leaves of `'{"tool": ...}'` when it takes the double quotes out."""
    stripped = text.strip()
    if not stripped.startswith("{"):
        return False
    try:
        json.loads(stripped)
    except ValueError:
        return True
    return False


def load_replies(path: str) -> list:
    """The replies in a `--replies` file: a JSON list, each one a reply. A reply
    that is itself a list of tool calls asks for several tools in one step:

        [[{"tool": "find_place", "arguments": {"name": "Keswick"}},
          {"tool": "find_place", "arguments": {"name": "Ambleside"}}],
         "Saturday is drier in both."]
    """
    try:
        replies = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise UsageError(f"--replies {path}: it could not be read ({type(exc).__name__})") from None
    except ValueError as exc:
        raise UsageError(f"--replies {path}: it is not JSON ({exc})") from None
    if not isinstance(replies, list):
        raise UsageError(f"--replies {path}: it must hold a JSON list, one reply per model call")
    return replies


def parse_inputs(pairs: list[str], outcome: Any) -> dict[str, Any]:
    """`--input name=value` pairs as the outcome's inputs. A value is taken as
    text for a text-like input and read as JSON for any other type."""
    declared = {spec.name: spec for spec in outcome.inputs}
    inputs: dict[str, Any] = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        name = name.strip()
        if not sep or not name:
            raise UsageError(f"--input {printable(pair)!r}: write it as name=value")
        spec = declared.get(name)
        if spec is None:
            names = ", ".join(declared) or "none"
            raise UsageError(
                f"--input {printable(name)}: {outcome.id} has no input of that name (its inputs: {names})"
            )
        if spec.type in TEXT_TYPES:
            inputs[name] = value
            continue
        try:
            inputs[name] = json.loads(value)
        except ValueError:
            raise UsageError(
                f"--input {name}: its type is {spec.type}, so give its value as JSON "
                "(a number such as 3, true or false, [\"a\", \"b\"] or {\"key\": 1})"
            ) from None
    return inputs


def parse_limits(pairs: list[str], limits_module: Any) -> dict[str, int]:
    """`--limit name=number` pairs, each a limit the SDK knows with a value in
    its range."""
    limits: dict[str, int] = {}
    for pair in pairs:
        name, sep, value = pair.partition("=")
        name = name.strip()
        if not sep or name not in limits_module.LIMIT_NAMES:
            raise UsageError(
                f"--limit {printable(pair)!r}: write it as name=number, the name one of "
                f"{', '.join(limits_module.LIMIT_NAMES)}"
            )
        try:
            number = int(value)
        except ValueError:
            number = value
        problem = limits_module.limit_problem(name, number)
        if problem:
            raise UsageError(f"--limit {name}: it {problem}")
        limits[name] = number
    return limits


def parse_now(text: str | None) -> datetime:
    """`--now`, an ISO date and time (UTC when it gives no offset), or the
    current time."""
    if not text:
        return datetime.now(timezone.utc)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise UsageError(f"--now {printable(text)!r}: give a date and time, such as 2026-12-03T09:00+00:00") from None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python scripts/try_ai.py",
        description="Ask the app one question with a fake of Pippa's AI models, and see what it does.",
    )
    parser.add_argument("outcome", help="the outcome to ask, as manifest.yaml names it (walk.weather)")
    parser.add_argument("--input", "-i", action="append", default=[], metavar="NAME=VALUE",
                        help="one input of the outcome; repeat for each")
    parser.add_argument("--reply", "-r", action="append", default=[], metavar="REPLY",
                        help="the model's answer to one model call, in order: text, or a JSON form "
                             "such as '{\"tool\": \"find_place\", \"arguments\": {\"name\": \"Keswick\"}}'")
    parser.add_argument("--replies", metavar="FILE", help="a JSON list of replies, after any --reply")
    parser.add_argument("--limit", action="append", default=[], metavar="NAME=NUMBER",
                        help="change one of the question's limits, such as max_steps=2")
    parser.add_argument("--explicit", action="store_true",
                        help="ask it as if the person picked the app with @")
    parser.add_argument("--now", metavar="WHEN", help="the time the question is asked (default: now)")
    return parser


# ── Running one question ─────────────────────────────────────────────────────


def load_sdk():
    """(the SDK, its `testing` module, its `inference_limits` module), or a
    `UsageError` saying what to install."""
    try:
        import pippa_agentapp_sdk as sdk
    except ImportError:
        raise UsageError(SDK_MISSING) from None
    try:
        from pippa_agentapp_sdk import inference_limits, testing
    except ImportError:
        raise UsageError(SDK_TOO_OLD.format(version=getattr(sdk, "__version__", "older"))) from None
    if not hasattr(sdk, "APP_CHAT_MODELS"):  # pragma: no cover - a testing module without it does not exist
        raise UsageError(SDK_TOO_OLD.format(version=getattr(sdk, "__version__", "older")))
    return sdk, testing, inference_limits


def load_app(root: Path) -> Any:
    """A new `App()` from the app.py in `root`. Loaded under a name of its own,
    so it never stands in for anything else called `app`."""
    path = root / "app.py"
    if not path.is_file():
        raise UsageError(f"there is no app.py in {root}")
    name = f"_pippa_try_ai_app_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
        app_class = getattr(module, "App", None)
        if app_class is None:
            raise UsageError("app.py does not define a class called App")
        return app_class()
    except UsageError:
        raise
    except Exception as exc:
        raise UsageError(f"the app could not be started: {type(exc).__name__}: {printable(exc)}") from None
    finally:
        sys.modules.pop(name, None)


def watched_gateway(testing: Any) -> type:
    """The SDK's fake gateway, noting each model call it refused: the code,
    and the limit, scope or detail with it. Nothing else is changed."""

    class WatchedInference(testing.FakeInference):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            self.refusals: list[dict[str, Any]] = []

        def exchange(self, grant: Any, op: str, body: Any, *, timeout: float) -> tuple[int, Any]:
            status, answer = super().exchange(grant, op, body, timeout=timeout)
            if op == "chat" and status != 200 and isinstance(answer, dict):
                error = answer.get("error") if isinstance(answer.get("error"), dict) else {}
                self.refusals.append(
                    {key: error[key] for key in ("code", "limit", "scope", "detail") if key in error}
                )
            return status, answer

    return WatchedInference


def watching_agents(agent_class: Any, results: list) -> Any:
    """Note every `AgentResult` while the question runs (the SDK's own `Agent`,
    unchanged otherwise); returns what puts it back."""
    original = agent_class.run

    @functools.wraps(original)
    def run(self: Any, task: Any, *, context: Any = None) -> Any:
        result = original(self, task, context=context)
        results.append(result)
        return result

    agent_class.run = run
    return lambda: setattr(agent_class, "run", original)


@dataclass
class Trial:
    """One question and what came of it."""

    app: Any
    outcome_id: str
    gateway: Any
    model: Any
    completed: Any = None
    error: BaseException | None = None
    trace: str = ""
    agents: list = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def try_one(args: argparse.Namespace, *, root: Path = ROOT) -> Trial:
    """Ask the question in `args` with the app in `root`. Raises `UsageError`
    when it cannot be asked; anything the app raises is in `Trial.error`."""
    sdk, testing, limits_module = load_sdk()
    app = load_app(root)
    manifest = app.manifest
    outcome = manifest.outcome(args.outcome)
    if outcome is None:
        raise UsageError(
            f"{printable(args.outcome)!r} is not an outcome of this app (its outcomes: "
            f"{', '.join(manifest.outcome_ids)})"
        )
    inputs = parse_inputs(args.input, outcome)
    replies = [parse_reply(text) for text in args.reply]
    if args.replies:
        replies += load_replies(args.replies)
    limits = parse_limits(args.limit, limits_module)
    now = parse_now(args.now)

    notes = []
    for text in args.reply:
        if looks_like_lost_json(text):
            notes.append(
                f"--reply {printable(text)!r} starts like JSON but is not, so the model answers "
                "with it as text. If your shell took its quotes out, put the replies in a file "
                "and use --replies."
            )
    if not manifest.uses_inference:
        notes.append(
            "manifest.yaml declares no models, so this runs as Pippa runs any other app: "
            "call.ai raises InferenceUnavailable, and no model is asked anything."
        )

    model = testing.ScriptedModel(replies) if replies else testing.EchoModel()
    declared = manifest.inference.as_dict() if manifest.inference is not None else {}
    gateway = watched_gateway(testing)(
        {**declared, **limits},
        [model_id for model_id in manifest.model_ids if model_id in sdk.APP_CHAT_MODELS],
        model=model,
        start=now,
    )
    trial = Trial(app=app, outcome_id=outcome.id, gateway=gateway, model=model, notes=notes)
    restore = watching_agents(sdk.Agent, trial.agents)
    try:
        trial.completed = testing.run_outcome(
            app, outcome.id, inputs, inference=gateway, now=now, explicit=args.explicit,
        )
    except Exception as exc:  # noqa: BLE001 - whatever the app raised is the result
        trial.error = exc
        trial.trace = traceback.format_exc()
    finally:
        restore()
    return trial


# ── Saying what happened ─────────────────────────────────────────────────────


def ran_out(error: BaseException | None) -> bool:
    """Whether the question ended because the scripted model had no reply left."""
    return isinstance(error, AssertionError) and RAN_OUT in str(error)


def stop_reason(trial: Trial, sdk: Any) -> tuple[str, str]:
    """(why the question stopped, the sentence a person would read for it, or
    "" when they read the app's answer)."""
    error = trial.error
    if error is not None:
        if ran_out(error):
            return ("the scripted model ran out of replies: the app made one more model call "
                    "than there are replies. Add one. A busy or unavailable refusal is asked "
                    "again, and may move to the next declared model, and every attempt uses "
                    "a reply", "")
        if isinstance(error, sdk.AgentAppError):
            return f"the app raised {type(error).__name__}", error.user_message
        return f"the app crashed with {type(error).__name__}", CRASHED
    stopped = [result for result in trial.agents if result.stopped_by]
    if stopped:
        return (f"{stopped[-1].stopped_by}: the Agent stopped at that limit, and the app "
                "answered with what it had", "")
    refusals = getattr(trial.gateway, "refusals", [])
    if refusals:
        first = refusals[0]
        detail = first.get("limit") or first.get("scope") or first.get("detail")
        reason = f"{first.get('code', '?')} {detail}" if detail else first.get("code", "?")
        return f"Pippa refused a model call ({reason}), and the app answered anyway", ""
    return "the model answered", ""


def report(trial: Trial, sdk: Any, out: Any) -> int:
    """Print what happened; the exit status."""
    gateway, manifest = trial.gateway, trial.app.manifest

    def say(text: str = "") -> None:
        print(text, file=out, flush=True)

    model = trial.model
    replies = getattr(model, "replies", None)
    told = (f"a scripted model ({len(replies)} {'reply' if len(replies) == 1 else 'replies'})"
            if replies is not None else "an echoing model")
    say(f"{printable(manifest.name)} {printable(manifest.version)}, {trial.outcome_id}, with {told}")
    limits = gateway.limits
    if manifest.uses_inference:
        say(f"Limits: {count(limits.max_steps, 'model call', 'model calls')}, "
            f"{count(limits.max_tool_calls, 'lookup', 'lookups')}, "
            f"{limits.max_output_tokens} tokens an answer, {limits.max_total_tokens} tokens in "
            f"all, {count(limits.max_seconds, 'second', 'seconds')}")
    for note in trial.notes:
        say(f"Note: {note}")

    if gateway.progress_lines:
        say()
        say("Progress")
        for line in gateway.progress_lines:
            say(indented(line))

    completed = trial.completed
    if completed is not None:
        result = completed.result
        say()
        say("Answer")
        say(indented(result.narrative) if result.narrative else "  (no narrative)")
        say()
        say("Data")
        say(indented(json.dumps(dict(result.data), ensure_ascii=False, default=str)))
        if result.warnings:
            say()
            say("Warnings")
            for warning in result.warnings:
                say(indented(warning))

    say()
    if manifest.uses_inference:
        seconds = (gateway.now() - gateway.started).total_seconds()
        say(f"Used: {gateway.steps} of {count(limits.max_steps, 'model call', 'model calls')}, "
            f"{gateway.tool_calls} of {count(limits.max_tool_calls, 'lookup', 'lookups')}, "
            f"{gateway.tokens} of {limits.max_total_tokens} tokens, {seconds:g} of "
            f"{count(limits.max_seconds, 'second', 'seconds')} (on the fake's clock, a model "
            "call takes a second)")
    else:
        say("Used: no model calls")
    reason, sentence = stop_reason(trial, sdk)
    say(f"Stopped: {printable(reason)}.")
    if sentence:
        say(f"A person would read: {printable(sentence)}")
    if trial.error is not None and not ran_out(trial.error):
        if isinstance(trial.error, sdk.AgentAppError):
            say(f"Its message for the logs: {printable(trial.error)}")
        else:
            say()
            say(printable(trial.trace.rstrip()))
    left = getattr(model, "remaining", 0)
    if left:
        say(f"{left} scripted {'reply was' if left == 1 else 'replies were'} not used.")
    return 0 if completed is not None else 1


def main(argv: list[str] | None = None, *, root: Path = ROOT, out: Any = None) -> int:
    out = out if out is not None else sys.stdout
    args = arguments().parse_args(argv)

    # Keys from `.env`, as the app would have them in Pippa: names only are
    # printed, and they are taken out again afterwards.
    loaded = local_env.load(root / ".env") if local_env else []
    if loaded:
        print(f"  --  read {', '.join(loaded)} from .env (values not shown)", file=out, flush=True)
    sys.path.insert(0, str(root))
    try:
        trial = try_one(args, root=root)
        import pippa_agentapp_sdk as sdk

        return report(trial, sdk, out)
    except UsageError as exc:
        print(f"Cannot ask it: {exc}", file=out, flush=True)
        return 2
    finally:
        sys.path.remove(str(root))
        for name in loaded:
            os.environ.pop(name, None)


if __name__ == "__main__":
    raise SystemExit(main())
