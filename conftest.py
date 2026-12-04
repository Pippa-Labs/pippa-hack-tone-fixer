"""No test may touch the network. This makes that true rather than advised.

(It also skips the app's tests while `app_author_name` in manifest.yaml is
still empty: see `_no_author_name_yet` below. And it gives an app that uses
Pippa's AI models a fake model to test with: `fake_model`, at the end.)

The template tells you four times to keep the network out of your tests, and
until now nothing enforced it. A test that really calls the API passes on your
machine, passes in the build, and then fails on a train, in a hotel, or on the
morning the service has an outage — and the failure arrives looking like a bug
in your app rather than a bug in your test.

It is also slow, and it makes your expected numbers change overnight.

So every outbound socket is refused while the suite runs. If a test reaches
for the network it fails immediately, with a message naming the host it tried
to reach and what to do instead.

**You do not need to change anything to benefit from this.** It is on by
default for every test in the repository.

**An app that uses Pippa's AI models gets one more check.** Its tools run
inside the model loop, and a `@tool` turns any exception into an error the
model reads, so a refused connection there would not fail the test: the
scripted model answers anyway, and the test passes without the tools' code
ever having run. So in a repository whose manifest declares `models:`, and in
any test that uses the `fake_model` fixture, a refused connection that the code
caught fails the test when it ends, with the same message. Every other app's
tests behave exactly as they always have.

If you genuinely want one test to call the real API — to check your parsing
against reality once, by hand — mark it:

    @pytest.mark.network
    def test_the_real_api_still_returns_what_i_expect():
        ...

It is deselected by default (see `pytest.ini`), so it cannot creep into the
build, and nothing in the push loop runs it.

**Keys.** A test marked `network` also gets the values in `.env` (only the
names not already set), so it can call an API that needs the app's key. No
other test does: they run exactly as they run in the build, where there is no
`.env`. A test of what your app does when a key is missing sets it up itself,
with `monkeypatch.delenv("NAME", raising=False)`.
"""

from __future__ import annotations

import functools
import importlib.util
import os
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent


def _dot_env() -> dict:
    """The values in `.env`, read by `scripts/local_env.py`, or none."""
    path = ROOT / "scripts" / "local_env.py"
    if not path.is_file():
        return {}
    spec = importlib.util.spec_from_file_location("_pippa_local_env", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    values: dict = {}
    module.load(ROOT / ".env", environ=values)
    return values


def _no_author_name_yet() -> bool:
    """True while manifest.yaml names nobody, as the template ships it.

    `app_author_name: ""` is the template's placeholder, and until it is
    filled in (Claude asks for it first, CLAUDE.md step 1) the Pippa SDK
    refuses the manifest, so `App()` cannot be built and every test of the app
    would fail with the same sentence. The build publishes nothing in that
    state ("Nothing to publish yet") and runs no tests, so the tests are
    skipped here too, with the reason, rather than failing for something that
    is not a bug.

    An older manifest with `publisher:` under `app:` instead still names
    somebody, so its tests run.
    """
    try:
        import yaml

        data = yaml.safe_load((ROOT / "manifest.yaml").read_text(encoding="utf-8"))
    except Exception:
        return False
    if not isinstance(data, dict) or "app_author_name" not in data:
        return False
    named = data.get("app_author_name")
    publisher = data.get("app", {}).get("publisher") if isinstance(data.get("app"), dict) else None
    return all(value is None or (isinstance(value, str) and not value.strip())
               for value in (named, publisher))


def pytest_collection_modifyitems(config, items):
    """Skip the app's tests while manifest.yaml has no author name yet.

    Only the app's: the tests in `scripts/` cover the template's own tools,
    which need no author name.
    """
    if not _no_author_name_yet():
        return
    skip = pytest.mark.skip(
        reason="manifest.yaml has no app_author_name yet, so the Pippa SDK refuses "
               "it. Fill it in first (CLAUDE.md, step 1).",
    )
    scripts = ROOT / "scripts"
    for item in items:
        if scripts not in Path(item.path).resolve().parents:
            item.add_marker(skip)


@functools.lru_cache(maxsize=None)
def _declares_models() -> bool:
    """True when manifest.yaml declares `models:`: an app that uses Pippa's AI
    models, whose tools a model loop runs (see `_no_network`)."""
    try:
        import yaml

        data = yaml.safe_load((ROOT / "manifest.yaml").read_text(encoding="utf-8"))
    except Exception:
        return False
    return isinstance(data, dict) and bool(data.get("models"))


#: Whether a test's own body failed, for `_no_network` to read when it ends.
_CALL_FAILED = pytest.StashKey[bool]()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if call.when == "call":
        item.stash[_CALL_FAILED] = report.failed
    return report


class NetworkUsedInATest(RuntimeError):
    """A test tried to open a socket."""


_real_socket = socket.socket
_real_create_connection = socket.create_connection

#: Said when a refused connection was caught by the code under test, so the
#: test carried on as if nothing had happened (see `_no_network`).
_CAUGHT = (
    "\n"
    "\n"
    "The code caught that error and carried on: a @tool turns every exception\n"
    "into an error the model reads, and so does `except Exception`. So the\n"
    "test went on without the data its tools were meant to fetch."
)


def _refusal(where: str, address=None) -> str:
    """The sentence for a refused connection: where it was going, and what to
    do instead."""
    target = ""
    if isinstance(address, (tuple, list)) and address:
        target = f" to {address[0]}"
    return (
        f"a test tried to open a network connection{target} (via {where}).\n"
        "\n"
        "Tests must not call the real API: the suite would then fail offline, "
        "and its expected values would change whenever the data does.\n"
        "\n"
        "Replace the one method that does the HTTP, on the instance:\n"
        "\n"
        "    app = App()\n"
        "    app._fetch = lambda url, timeout=6.0: SAMPLE_RESPONSE\n"
        "\n"
        "A test of an app that uses Pippa's AI models never reaches a model\n"
        "either: run it with the `fake_model` fixture (docs/AI_APPS.md)."
    )


@pytest.fixture(autouse=True)
def _no_network(request, monkeypatch):
    """Refuse every outbound connection for the duration of each test.

    A test marked `network` is let through, with the keys from `.env`.

    A refusal raises at once, so a test that fetches directly fails there.
    For an app that uses Pippa's AI models (manifest.yaml declares `models:`,
    or the test uses `fake_model`), every refusal is also counted, and one
    that the code caught fails the test when it ends: a `@tool`, a bare
    `except:` or another thread would otherwise hide it. A test that has
    already failed is not failed twice.
    """
    if request.node.get_closest_marker("network"):
        for name, value in _dot_env().items():
            if name not in os.environ:
                monkeypatch.setenv(name, value)
        yield
        return

    refused: list[str] = []

    def refuse(where: str, address=None):
        message = _refusal(where, address)
        refused.append(message)
        raise NetworkUsedInATest(message)

    class _Blocked(_real_socket):
        def connect(self, address):          # noqa: D102 - stdlib signature
            refuse("socket.connect", address)

        def connect_ex(self, address):       # noqa: D102
            refuse("socket.connect_ex", address)

    def _blocked_create_connection(address, *args, **kwargs):
        refuse("socket.create_connection", address)

    socket.socket = _Blocked
    socket.create_connection = _blocked_create_connection
    try:
        yield
    finally:
        socket.socket = _real_socket
        socket.create_connection = _real_create_connection
    if refused and not request.node.stash.get(_CALL_FAILED, False) and (
            "fake_model" in request.fixturenames or _declares_models()):
        pytest.fail(refused[0] + _CAUGHT, pytrace=False)


# ── A fake of Pippa's AI models ──────────────────────────────────────────────
#
# For an app that declares `models:` in manifest.yaml (docs/AI_APPS.md). A test
# never reaches a real model: the sockets above are closed, and a real model
# would answer differently every time and spend somebody's AI allowance. So the
# model is scripted, and the SDK's own fake of Pippa's AI gateway stands in front
# of it, applying the question's limits the way Pippa does.
#
# Built on `pippa_agentapp_sdk.testing` and nothing else, so it cannot drift from
# what the SDK does in production. The SDK is not in this repository: the build
# installs it before the tests run. So it is imported only when a test asks for
# the fixture, never when this file loads, and a test that asks for it where
# the SDK is not installed is skipped rather than failed.


class FakeModel:
    """Pippa's AI models, faked for one test: what the `fake_model` fixture gives.

        def test_it_answers(fake_model):
            app = App()
            app._fetch = lambda url, timeout=6.0: SAMPLE_RESPONSE   # no network here
            fake_model.reply(
                {"tool": "find_place", "arguments": {"name": "Keswick"}},
                "Saturday morning is driest in Keswick.",
            )
            completed = fake_model.run(app, "walk.weather",
                                       {"question": "a walk in Keswick on Saturday"}, now=NOW)
            assert "Saturday" in completed.result.narrative

    `reply(...)` scripts the model, one reply per model call. With no script,
    every call is answered with the last thing the app said to the model.
    `run(...)` runs one outcome through the same runner Pippa uses and returns
    the `CompletedCall`. Afterwards `requests` are the requests the app sent the
    model, `progress` the progress lines it reported, and `inference` the fake
    gateway itself (`steps`, `tool_calls`, `tokens`).
    """

    def __init__(self, testing, chat_models):
        self._testing = testing
        self._chat_models = tuple(chat_models)
        #: What answers the model calls: the `ScriptedModel` of `reply()`, a
        #: dict of them by model id (`reply(..., model=...)`), or None for the
        #: SDK's `EchoModel`.
        self.model = None
        #: The fake gateway of the last `run()`, a `testing.FakeInference`.
        self.inference = None

    def reply(self, *replies, model=None):
        """Script the model's answers, one per model call, in order. A reply is
        text, a tool call (`{"tool": "find_place", "arguments": {...}}`), a list
        of tool calls, both (`{"text": ..., "tool_calls": [...]}`), or a refusal
        Pippa would give (`{"error": "budget_exhausted", "scope": "user"}`).
        Returns the `ScriptedModel`.

        A call the SDK makes for the app uses a reply too. A busy or unavailable
        refusal (`{"error": "model_unavailable"}`, `"rate_limited"`) is asked
        again once, and an unavailable model is then replaced by the app's next
        declared model, which is asked twice in the same way. So one such
        refusal alone runs out of replies: script every attempt.

        `model="pippa.fast"` scripts that one model only, for an app that
        declares more than one: call `reply` once for each model the test
        needs, to test a fallback. A call to a model with no script of its own
        fails the test, naming the model. Without `model=`, one script answers
        every model, and replaces any per-model ones.
        """
        script = self._testing.ScriptedModel(replies)
        if model is None:
            self.model = script
            return script
        if not isinstance(model, str) or not model:
            raise TypeError('model= is a model id, such as "pippa.fast"')
        scripts = self.model if isinstance(self.model, dict) else {}
        scripts[model] = script
        self.model = scripts
        return script

    def run(self, app, outcome_id, inputs=None, *, limits=None, seconds_per_call=None,
            **options):
        """Run one outcome of `app` (an `App`, or the class) the way Pippa does,
        with this fake model, and return the `CompletedCall`.

        The question gets the models and the limits the manifest declares, as it
        would in Pippa; `limits={"max_steps": 2}` changes some of them for this
        run. Each model call takes one second of the question's time on the
        fake's own clock, and the app's own requests and sleeps take none;
        `seconds_per_call=20` makes it twenty, to see the app stop at
        `max_seconds` without waiting.
        `options` go to `run_outcome`: `now=`, `explicit=`, `granted_secrets=`,
        `request_id=`, `deadline=`, and `model=` (a function of the request that
        answers every call, instead of a script).
        """
        app = app() if isinstance(app, type) else app
        manifest = app.manifest
        declared = manifest.inference.as_dict() if manifest.inference is not None else {}
        clock = {} if seconds_per_call is None else {"seconds_per_call": seconds_per_call}
        # The same models and limits `run_outcome` chooses when it makes the fake
        # gateway itself; made here so that this test can look at it afterwards.
        self.inference = self._testing.FakeInference(
            {**declared, **dict(limits or {})},
            [model for model in manifest.model_ids if model in self._chat_models],
            model=self.model,
            start=options.get("now"),
            **clock,
        )
        return self._testing.run_outcome(
            app, outcome_id, inputs, inference=self.inference, **options
        )

    @property
    def requests(self) -> list:
        """The requests the app sent the model in the last run, as it sent them."""
        return list(self.inference.requests) if self.inference is not None else []

    @property
    def progress(self) -> list:
        """The progress lines the app reported in the last run, as Pippa got them."""
        return list(self.inference.progress_lines) if self.inference is not None else []

    def __repr__(self) -> str:
        return f"FakeModel(model={self.model!r}, inference={self.inference!r})"


def _ai_testing():
    """(`pippa_agentapp_sdk.testing`, `APP_CHAT_MODELS`). Without the SDK, as in
    a copy of this repository, the test is skipped: the build runs it. An SDK
    that is installed but too old fails the test, saying so."""
    try:
        import pippa_agentapp_sdk as sdk
    except ImportError:
        pytest.skip("the Pippa SDK is not in this repository: the build installs it "
                    "and runs this test")
    try:
        from pippa_agentapp_sdk import testing

        return testing, sdk.APP_CHAT_MODELS
    except (ImportError, AttributeError):
        pytest.fail(
            f"fake_model needs Pippa SDK 0.2.0 or later, and the one the build installed is "
            f"{getattr(sdk, '__version__', 'older')}: Pippa's AI models are not open to apps "
            "on it yet. Nothing in the app is wrong: ask an organiser.",
            pytrace=False,
        )


@pytest.fixture
def fake_model():
    """A fake of Pippa's AI models for one test (`FakeModel`, above).

    For an app that declares `models:`. docs/AI_APPS.md, "Testing with a fake
    model", has the examples.
    """
    testing, chat_models = _ai_testing()
    return FakeModel(testing, chat_models)
