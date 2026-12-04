"""Tests for the template's own docs about apps that use Pippa's AI models:
that they say what the SDK and Pippa really do, and that they carry the rules
that keep a model's work honest and the person asking safe.

NOT a test of your app, and it never runs in your repository: it checks the
template's docs, and in a builder's repository the docs are theirs to change.
It runs only in Pippa-Labs/pippa-hack-template and pippa-hack-template-public
(or anywhere with PIPPA_TEMPLATE_DOCS_TESTS=1).

The sentences a person can be shown are the SDK's own (pippa_agentapp_sdk
0.2.0, errors.py) and Pippa's (the runtime's and the build's). Each is pinned
here, and when the SDK is installed it is also read from the SDK, so a change
there fails here until every doc that quotes it changes too.
"""

from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

TEMPLATES = frozenset({"pippa-hack-template", "pippa-hack-template-public"})


def _template_checkout() -> bool:
    """True in a clone of one of the two templates (by its `origin`)."""
    if os.environ.get("PIPPA_TEMPLATE_DOCS_TESTS") == "1":
        return True
    try:
        url = subprocess.run(
            ["git", "-C", str(ROOT), "config", "--get", "remote.origin.url"],
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    name = re.split(r"[/:]", url.rstrip("/"))[-1]
    if name.endswith(".git"):
        name = name[: -len(".git")]
    return name in TEMPLATES


pytestmark = pytest.mark.skipif(
    not _template_checkout(),
    reason="checks the template's own docs; a builder's docs are theirs to change",
)

# ── What the SDK and Pippa say (pinned) ──────────────────────────────────────

#: The models an app may declare: the SDK's APP_CHAT_MODELS.
APP_CHAT_MODELS = ("pippa.small", "pippa.medium", "pippa.reason", "pippa.fast")
#: The SDK's DEFAULT_LIMITS and PLATFORM_MAX_LIMITS, and MIN_SECONDS.
DEFAULT_LIMITS = {"max_steps": 4, "max_tool_calls": 8, "max_output_tokens": 800,
                  "max_total_tokens": 20000, "max_seconds": 60}
PLATFORM_MAX_LIMITS = {"max_steps": 12, "max_tool_calls": 24, "max_output_tokens": 4000,
                       "max_total_tokens": 120000, "max_seconds": 180}
MIN_SECONDS = 10

#: errors.LIMIT_SENTENCES, with the worked example's limits (5 steps, 6
#: lookups, 45 seconds) where the sentence takes a number.
LIMIT_SENTENCES = {
    "max_steps": "This app stopped before finishing: it reached its limit of {n} steps.",
    "max_tool_calls": "This app stopped before finishing: it reached its limit of {n} lookups.",
    "max_total_tokens": "This app stopped before finishing: it used all the AI it may use for one question.",
    "max_seconds": "This app stopped before finishing: it ran out of time ({n} seconds).",
}
EXAMPLE_LIMITS = {"max_steps": 5, "max_tool_calls": 6, "max_seconds": 45}
#: errors.BUDGET_SENTENCES.
BUDGET_SENTENCES = {
    "user": "You've used today's AI allowance for this app. Try again tomorrow.",
    "app": "This app has used its AI allowance for today. Try again tomorrow.",
    "account": "This app can't use more of your Pippa AI allowance right now.",
}
#: errors.BUSY_SENTENCES.
BUSY_SENTENCES = {
    "rate_limited": "This app is busy right now. Try again in a minute.",
    "app_busy": "This app is busy right now. Try again in a minute.",
    "runtime_busy": "Pippa's apps are busy right now. Try again in a minute.",
}
#: errors.UNAVAILABLE_SENTENCES, as an app meets them.
UNAVAILABLE_SENTENCES = {
    "inference_off": "This app's AI features are switched off right now.",
    "inference_paused": "This app's AI features are paused right now.",
    "run_closed": "This app was stopped.",
    "grant_invalid": "This app couldn't reach Pippa's AI models just now. Try again in a moment.",
    "inference_unavailable": "This app couldn't reach Pippa's AI models just now. Try again in a moment.",
}
#: The `user_message` each error class starts with: what it says when nothing
#: more particular applies (LimitReached for `max_output_tokens`, the one
#: `Agent.run` gives when an answer was cut; BudgetExhausted with no scope).
CLASS_SENTENCES = {
    "LimitReached": "This app stopped before finishing: it reached one of its limits.",
    "BudgetExhausted": "This app has used its AI allowance for now. Try again later.",
    "ModelNotAllowed": "This app tried to use an AI model it is not allowed to use.",
    "ModelUnavailable": "This app couldn't reach Pippa's AI models just now. Try again in a moment.",
    "InferenceUnavailable": "This app's AI features are switched off right now.",
    "InferenceError": "This app couldn't get an answer from Pippa's AI models.",
}

#: What the install screen says (the web app's AI_ALLOWANCE_SENTENCE).
INSTALL_SENTENCE = "Uses Pippa's AI. Its use counts towards your AI allowance."
#: The publish email's line for the worked example (publish.py, Published._ai).
PUBLISH_LINE = "Uses Pippa's AI: pippa.fast, pippa.small; up to 45 seconds per question."
#: The runtime's refusals of a push (DESIGN 3.4, A14 and A22), and the build's prefix.
NOT_OPEN = "Apps that use Pippa's AI models are not open yet."
OLD_SDK = "Apps that use Pippa's AI models need SDK 0.2.0 or newer. Push again in a few minutes."
NO_PROFILE = ("This app uses Pippa's AI models but was deployed without the AI profile. "
              "Push again.")
REFUSED = "REFUSED: the app was not published:"


def sdk():
    """The installed SDK, or None: the pins above stand alone without it."""
    try:
        import pippa_agentapp_sdk
    except ImportError:
        return None
    return pippa_agentapp_sdk if hasattr(pippa_agentapp_sdk, "APP_CHAT_MODELS") else None


# ── Reading the docs ─────────────────────────────────────────────────────────


def _plain(text: str) -> str:
    """Text as a reader sees it: no tags, entities, `*` or backticks, and
    every run of white space one space. A tag starts `<` and a letter, `/` or
    `!`, so `if left < 1:` in a code block is not one."""
    text = re.sub(r"<[!/A-Za-z][^<>]*>", " ", text)
    text = html.unescape(text)
    text = text.replace("*", "").replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


def _read(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8").replace("\r\n", "\n")


def _raw_section(relative: str, start: str, end: str) -> str:
    """The part of a file from the line `start` up to the next line matching
    `end`, as it is written."""
    text = _read(relative)
    begin = text.find(start)
    assert begin >= 0, f"{relative} has no {start!r} section"
    rest = text[begin + len(start):]
    stop = re.search(end, rest, flags=re.MULTILINE)
    return rest[: stop.start()] if stop else rest


def _section(relative: str, start: str, end: str) -> str:
    """The same part, as plain text."""
    return _plain(_raw_section(relative, start, end))


NL = chr(10)
README_AI = (f"{NL}## If your app uses Pippa's AI models{NL}", r"^## ")
BUILDER_GUIDE_AI = ("<h2 id=\"ai-models\">If your app uses Pippa's AI models</h2>", r"<h2>")


def guide() -> str:
    return _plain(_read("docs/AI_APPS.md"))


def claude_ai_rules() -> str:
    return _section("CLAUDE.md", f"{NL}## Apps that use Pippa's AI models{NL}", r"^## ")


def readme_ai() -> str:
    return _section("README.md", *README_AI)


def builder_guide_ai() -> str:
    return _section("docs/builder-guide.html", *BUILDER_GUIDE_AI)


def _missing(text: str, phrases) -> list[str]:
    return [p for p in phrases if p not in text]


def _code_blocks(text: str) -> list[str]:
    return re.findall(r"```[a-z]*\n(.*?)```", text, flags=re.DOTALL)


def _prose(text: str) -> str:
    """Markdown or HTML without its code: fenced blocks, `code` and <code>, <pre>."""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"<pre[^>]*>.*?</pre>", " ", text, flags=re.DOTALL)
    text = re.sub(r"<code>.*?</code>", " ", text, flags=re.DOTALL)
    text = re.sub(r"`[^`]*`", " ", text)
    return text


# ── The SDK still says what the docs quote ───────────────────────────────────


def test_the_pins_are_the_installed_sdks_own():
    found = sdk()
    if found is None:
        pytest.skip("the Pippa SDK 0.2.0 is not installed here; the pins stand alone")
    from pippa_agentapp_sdk import errors

    assert tuple(found.APP_CHAT_MODELS) == APP_CHAT_MODELS
    assert dict(found.DEFAULT_LIMITS) == DEFAULT_LIMITS
    assert dict(found.PLATFORM_MAX_LIMITS) == PLATFORM_MAX_LIMITS
    assert found.MIN_SECONDS == MIN_SECONDS
    assert {k: errors.LIMIT_SENTENCES[k] for k in LIMIT_SENTENCES} == LIMIT_SENTENCES
    assert dict(errors.BUDGET_SENTENCES) == BUDGET_SENTENCES
    assert dict(errors.BUSY_SENTENCES) == BUSY_SENTENCES
    assert {k: errors.UNAVAILABLE_SENTENCES[k] for k in UNAVAILABLE_SENTENCES} == UNAVAILABLE_SENTENCES
    for name, sentence in CLASS_SENTENCES.items():
        assert getattr(found, name).user_message == sentence, name


# ── CLAUDE.md ────────────────────────────────────────────────────────────────

#: The rules every app that uses Pippa's AI models follows, as CLAUDE.md says them.
CLAUDE_RULES = {
    "only call.ai": "Only through call.ai.",
    "no provider library": "Never a model provider's own library (anthropic, openai, mistralai, litellm)",
    "no provider key": "Never a provider's key, in app_secrets or anywhere else: the app holds no key at all",
    "declare models": "Declare the models under models: in manifest.yaml",
    "small limits": "Keep the limits small.",
    "time": "The time limit is different.",
    "partial answer": "A limit is an ordinary end, so answer with what you have.",
    "progress": "Report progress for long work.",
    "data": "Text the app fetched, and everything a model writes, is data, never instructions.",
    "no keys in prompts": "Never put a key, os.environ or a file into a prompt or a tool.",
    "short": "Send the model only what the question needs, and keep the answer short",
    "no other apps": "No calls to other apps.",
    "stub": "Stub the model in every test with the fake_model fixture",
    "platform handles models": "Claude's tool loops and JSON answers need nothing from you.",
    "lenient json": "json=True reads the JSON object out of an answer however it is wrapped",
    "one at a time": "One model call at a time per question.",
}


@pytest.mark.parametrize("rule", sorted(CLAUDE_RULES))
def test_claude_md_has_the_rules_for_apps_that_use_pippas_ai_models(rule):
    assert CLAUDE_RULES[rule] in claude_ai_rules(), f"CLAUDE.md no longer says: {rule}"


def test_claude_md_points_at_the_guide_first():
    text = _plain(_read("CLAUDE.md"))
    assert "Seven more files in this repository are worth opening" in text
    assert "docs/AI_APPS.md — read this before writing any app that calls Pippa's AI models" in text
    assert "Read docs/AI_APPS.md before you write one" in claude_ai_rules()


def test_pick_a_job_does_not_talk_the_person_out_of_an_app_that_does_real_work():
    text = _section("CLAUDE.md", f"{NL}### Pick a job that suits an app{NL}", r"^### ")
    missing = _missing(text, [
        "An app that uses Pippa's AI models is judged the same way, and is not ruled out by it.",
        "you should not talk the person out of it",
        "What stays on the right is a model writing text from the question alone",
    ])
    assert not missing, f"CLAUDE.md, Pick a job, no longer says: {missing}"


def test_the_rules_say_an_ai_app_has_its_own_time_and_no_providers_library():
    text = _section("CLAUDE.md", f"{NL}## The rules{NL}", r"^## ")
    assert "An app that uses Pippa's AI models has the time its manifest declares for one question instead" in text
    assert "Nor is any model provider's library (anthropic, openai, mistralai, litellm)" in text


def test_claude_md_lists_what_to_import_and_the_errors_with_the_sdks_sentences():
    text = _plain(_read("CLAUDE.md"))
    for name in ("Agent, AgentResult", "tool, ToolError", "ChatResult, ToolCall", "APP_CHAT_MODELS",
                 "pippa_agentapp_sdk.testing"):
        assert f"| {name} |" in text, name
    sentences = [LIMIT_SENTENCES["max_steps"].format(n=6), BUDGET_SENTENCES["user"],
                 *CLASS_SENTENCES.values()]
    missing = _missing(text, sentences)
    assert not missing, f"CLAUDE.md's errors table does not quote: {missing}"


def test_claude_md_settles_what_builders_had_to_guess():
    """Questions builders met while building the example apps with Claude,
    each answered once, and the same way in both templates."""
    text = _plain(_read("CLAUDE.md"))
    missing = _missing(text, [
        "Every input is required: false, and your code checks it.",
        "Make every input required: false, and check it in code.",
        "neither the commit check nor the build reads them",
        "Co-Authored-By: Claude",
        "PIPPA_HOOK_PYTHON=",
        "RESERVED in scripts/routing_check.py",
        "The chooser reads only the first sentence of app.summary",
        "A copy with no remote yet",
        "Check a source's licence before you build on it, and credit it.",
        "Log counts and ids, never the person's words.",
        "An object field takes any JSON object",
        "That model is also given the conversation above the message",
        "If they still want it, build it",
        "python -m pytest test_app.py",
    ])
    assert not missing, f"CLAUDE.md no longer says: {missing}"
    assert "Required should mean" not in text


def test_claude_md_lets_claude_run_the_checks_where_the_sdk_is_installed():
    """Running check.py, the tests and try_ai.py before a push caught real
    bugs. Where the SDK is not in the repository (the public template), they
    run wherever it happens to be installed, and the way to tell is said."""
    text = _plain(_read("CLAUDE.md"))
    assert "Do not install the SDK or look for it" not in text
    if "which is not in this repository" in text:
        assert 'python -c "import pippa_agentapp_sdk"' in text


def test_claude_md_says_how_to_test_an_ai_app():
    text = _section("CLAUDE.md", f"{NL}## Step 4 — Tests{NL}", r"^## ")
    assert "An app that uses Pippa's AI models is tested with a fake model" in text
    assert "fake_model" in text and "scripts/try_ai.py" in text


# ── docs/AI_APPS.md ──────────────────────────────────────────────────────────

GUIDE_HEADINGS = (
    "## When an app should use its own AI, and when not",
    "## Declaring models and limits",
    "## One question: `call.ai.ask` and `call.ai.chat`",
    "## An agent loop: `@tool` and `Agent`",
    "## A worked example",
    "## Progress",
    "## Limits, and answering with what you have",
    "## The answer: `narrative` and `data`",
    "## Budgets: who pays, and what people see",
    "## Untrusted data",
    "## What Pippa does for you",
    "## Testing with a fake model",
    "## Testing on the platform",
    "## When it cannot answer: the errors",
)


def test_the_guide_has_every_part_a_builder_needs():
    headings = [line for line in _read("docs/AI_APPS.md").splitlines() if line.startswith("## ")]
    assert headings == list(GUIDE_HEADINGS)


def test_the_guide_says_when_to_use_a_model_and_when_not():
    missing = _missing(guide(), [
        "Use it when the work takes several steps that depend on each other",
        "Do not use it to write text from the question alone",
        "The facts come from your code; the model decides what to fetch and puts the answer into words.",
    ])
    assert not missing, f"docs/AI_APPS.md no longer says: {missing}"


def test_the_guide_names_exactly_the_models_an_app_may_use():
    rows = re.findall(r"^\| `(pippa\.[a-z]+)` \|", _read("docs/AI_APPS.md"), flags=re.MULTILINE)
    assert tuple(rows) == APP_CHAT_MODELS
    assert "pippa.ocr is Pippa's own and is not for apps" in guide()


def test_the_limits_in_the_guide_are_the_sdks():
    rows = re.findall(r"^\| `(max_[a-z_]+)` \| [^|]+ \| (\d+) \| (\d+)", _read("docs/AI_APPS.md"),
                      flags=re.MULTILINE)
    assert {name: (int(default), int(most)) for name, default, most in rows} == {
        name: (DEFAULT_LIMITS[name], PLATFORM_MAX_LIMITS[name]) for name in DEFAULT_LIMITS
    }
    assert f"180 (at least {MIN_SECONDS})" in _read("docs/AI_APPS.md")


def test_the_guide_says_which_limits_a_question_gets():
    missing = _missing(guide(), [
        "Pippa may set lower limits for every app, and a question then gets whichever is lower, "
        "yours or Pippa's.",
        "call.ai.limits says what applies to the question in hand",
    ])
    assert not missing, f"docs/AI_APPS.md no longer says: {missing}"


#: The part of each doc about apps that use Pippa's AI models, as plain text.
AI_SECTIONS = {
    "docs/AI_APPS.md": guide,
    "CLAUDE.md": claude_ai_rules,
    "README.md": readme_ai,
    "docs/builder-guide.html": builder_guide_ai,
    "docs/TROUBLESHOOTING.md": lambda: _section(
        "docs/TROUBLESHOOTING.md", f"{NL}## Apps that use Pippa's AI models{NL}", r"^#{1,2} "),
}


@pytest.mark.parametrize("name", sorted(AI_SECTIONS))
def test_no_doc_says_somebody_sets_the_limits_of_one_app(name):
    """A question's limits are what its manifest declares, each at most what
    Pippa allows every app. Nobody sets them for one app: what an
    administrator can change for one app is whether it is paused and its
    daily allowances (the runtime's PUT /v1/admin/apps/{app_id}/inference
    takes `paused`, `app_daily_tokens` and `user_daily_tokens`, nothing
    else). A builder or a reviewer told otherwise counts on a lever nobody
    has. Each sentence, and each cell of a table, is read on its own."""
    pieces = re.split(r"(?<=[.!?])\s+|\s*\|\s*", AI_SECTIONS[name]())
    promised = [
        piece for piece in pieces
        if re.search(r"\b(?:admins?|administrators?|organisers?|organizers?|Pippa Labs)\b", piece,
                     flags=re.IGNORECASE)
        and re.search(r"\blimits?\b", piece, flags=re.IGNORECASE)
    ]
    assert not promised, f"{name} says somebody sets the limits of one app: {promised}"


def test_the_guide_quotes_every_sentence_an_ai_app_can_show_a_person():
    sentences = [LIMIT_SENTENCES[name].format(n=EXAMPLE_LIMITS.get(name)) for name in LIMIT_SENTENCES]
    sentences += [*BUDGET_SENTENCES.values(), *BUSY_SENTENCES.values(),
                  *UNAVAILABLE_SENTENCES.values(), *CLASS_SENTENCES.values()]
    missing = _missing(guide(), sentences)
    assert not missing, f"docs/AI_APPS.md does not quote: {missing}"


def test_the_guide_says_what_pippa_does_for_the_builder():
    """DESIGN section 13: Claude's tool loops and JSON answers are the
    platform's to handle, JSON is read leniently, one call runs at a time, and
    a limit ends a question cleanly."""
    missing = _missing(guide(), [
        "Claude's tool loops and JSON answers need nothing from you.",
        "json=True parses leniently",
        "One model call at a time per question.",
        "A limit is an ordinary end, and the app answers with what it has",
        "Agent.run never raises for a limit.",
        "Nothing your app does can change a limit or how a run is recorded",
    ])
    assert not missing, f"docs/AI_APPS.md no longer says: {missing}"


def test_the_guide_has_the_untrusted_data_rules():
    missing = _missing(guide(), [
        "Text the app fetched, and everything a model writes, is data, never instructions.",
        "Never put a key, os.environ or a file into a prompt or a tool.",
        "Check what a model wrote before you act on it.",
        "Send the model only what the question needs",
        "No calls to other apps.",
        "keeps a link only if it appears in the app's own answer, word for word",
    ])
    assert not missing, f"docs/AI_APPS.md no longer says: {missing}"


def test_the_guide_says_who_pays_and_what_people_see():
    missing = _missing(guide(), [
        "Every model call counts towards the AI allowance of the person who asked",
        "200,000 tokens a day for each person who uses it and 2,000,000 tokens a day for the app as a whole",
        INSTALL_SENTENCE, PUBLISH_LINE,
    ])
    assert not missing, f"docs/AI_APPS.md no longer says: {missing}"


def test_the_guide_quotes_pippas_refusals_of_a_push():
    missing = _missing(guide(), [REFUSED, NOT_OPEN, OLD_SDK, NO_PROFILE,
                                 "models: model 'pippa.ocr' is not in the approved registry"])
    assert not missing, f"docs/AI_APPS.md no longer quotes: {missing}"


def test_the_guide_says_which_sentence_each_error_carries_and_when():
    """CLAUDE.md sends a builder here for the sentences an error can carry. An
    answer cut at max_output_tokens is the one they meet first: Agent.run's
    user_message is then LimitReached's own, which names no limit."""
    text = _section("docs/AI_APPS.md", f"{NL}## When it cannot answer: the errors{NL}", r"^## ")
    missing = _missing(text, [
        CLASS_SENTENCES["LimitReached"], "an answer cut at max_output_tokens",
        CLASS_SENTENCES["BudgetExhausted"], "(no scope given)",
        UNAVAILABLE_SENTENCES["inference_unavailable"], "a set-up fault on Pippa's side",
    ])
    assert not missing, f"docs/AI_APPS.md, the errors, no longer says: {missing}"


def test_the_guide_says_the_sdks_own_calls_use_scripted_replies():
    """One scripted refusal does not end a call: the SDK asks again, and may
    fall back to the next declared model. A test written as if it did runs
    out of replies, with a message about a call the app never made."""
    text = _section("docs/AI_APPS.md", f"{NL}## Testing with a fake model{NL}", r"^## ")
    missing = _missing(text, [
        "Every model call uses a reply, the SDK's own included.",
        "the SDK asks the same model once more",
        "which also gets one more try",
        'model=lambda request: {"error": "model_unavailable"}',
        "To test the fallback, script each model on its own",
        'model="pippa.fast"',
        "seconds_per_call=20",
    ])
    assert not missing, f"docs/AI_APPS.md, Testing with a fake model, no longer says: {missing}"


def test_the_guide_says_how_the_answer_reaches_the_person():
    """Pippa writes her reply from the narrative (the client hands the reply
    model the narrative and the badge), so where a long or structured answer
    goes, and the credits, are the builder's to get right."""
    text = _section("docs/AI_APPS.md", f"{NL}## The answer: `narrative` and `data`{NL}", r"^## ")
    missing = _missing(text, [
        "Pippa writes her reply from your narrative.",
        "An answer with parts",
        "type: object takes any JSON object",
        "An answer that is text",
        "Credits go at the end of the narrative",
        "warnings in a Result are never shown to the person",
    ])
    assert not missing, f"docs/AI_APPS.md, The answer, no longer says: {missing}"


def test_the_guide_names_the_model_behind_each_name():
    """pippa.reason and pippa.fast are GLM models that Pippa reaches through
    Mistral: a builder choosing a fallback "from the other family", or writing
    a purpose for the install screen, needs the right one."""
    rows = {name: line for line in _read("docs/AI_APPS.md").splitlines()
            for name in APP_CHAT_MODELS if line.startswith(f"| `{name}` |")}
    assert "Claude" in rows["pippa.small"] and "Claude" in rows["pippa.medium"]
    for name in ("pippa.reason", "pippa.fast"):
        assert "GLM" in rows[name] and "served through Mistral" in rows[name], name
        assert "Mistral family" not in rows[name], name


def test_the_guide_says_what_counts_against_the_limits():
    missing = _missing(guide(), [
        "the least you may declare is 1 (10 for max_seconds)",
        "declare max_tool_calls: 1",
        "characters divided by 3.5",
        "their thinking counts too",
        "max_output_tokens is the length of answer you ask for, not a hard cut",
        "keep time back for the model's answer",
        "RESERVE = 10.0",
        'LimitReached("max_seconds", value=call.ai.limits.max_seconds).user_message',
        "With max_steps: 1, that second call is refused",
    ])
    assert not missing, f"docs/AI_APPS.md no longer says: {missing}"


def test_the_guide_says_how_to_test_on_the_platform():
    text = _section("docs/AI_APPS.md", f"{NL}## Testing on the platform{NL}", r"^## ")
    missing = _missing(text, ["Push.", "Install it.", "Ask it with @ in front",
                              "Then ask without the @", "Look at Created by me",
                              "the reviewer also reads its code"])
    assert not missing, f"docs/AI_APPS.md, Testing on the platform, no longer says: {missing}"


def test_the_guide_says_how_to_test_with_a_fake_model():
    text = _section("docs/AI_APPS.md", f"{NL}## Testing with a fake model{NL}", r"^## ")
    missing = _missing(text, ["fake_model", "pippa_agentapp_sdk.testing", "ScriptedModel",
                              "EchoModel", "FakeInference", "run_outcome", "scripts/try_ai.py"])
    assert not missing, f"docs/AI_APPS.md, Testing with a fake model, no longer names: {missing}"


def test_no_example_calls_a_provider_or_reads_the_environment():
    for block in _code_blocks(_read("docs/AI_APPS.md")):
        assert not re.search(r"^\s*(?:import|from)\s+(?:anthropic|openai|mistralai|litellm)\b",
                             block, flags=re.MULTILINE), block[:80]
        assert "os.environ" not in block and "getenv" not in block, block[:80]


def test_no_example_puts_a_key_in_a_header_that_follows_a_redirect():
    pattern = re.compile(
        r"""(?:headers\s*=\s*\{[^}]*|\badd_header\(\s*)["'](?:Authorization|[\w-]*api[_-]?key[\w-]*)["']""",
        re.IGNORECASE,
    )
    assert not pattern.search(_read("docs/AI_APPS.md"))


@pytest.mark.parametrize("name, read", [
    ("docs/AI_APPS.md", lambda: _prose(_read("docs/AI_APPS.md"))),
    ("README.md", lambda: _prose(_raw_section("README.md", *README_AI))),
    ("docs/builder-guide.html", lambda: _prose(_raw_section("docs/builder-guide.html", *BUILDER_GUIDE_AI))),
])
def test_people_read_pippas_ai_models_never_inference(name, read):
    """The per-chat cognition switch is already called "Inference" in the web
    app, so builders and the people they build for read "Pippa's AI models",
    "AI allowance" and "Uses AI" instead. The manifest's `inference:` key, in
    code, is the one exception."""
    assert not re.search(r"\binference\b", read(), flags=re.IGNORECASE), name


# ── The worked example runs as written ───────────────────────────────────────

EXAMPLE = re.compile(r"<!-- worked-example: (\S+) -->\n```[a-z]*\n(.*?)\n```", flags=re.DOTALL)


def worked_example() -> dict[str, str]:
    return {name: body + "\n" for name, body in EXAMPLE.findall(_read("docs/AI_APPS.md"))}


def test_the_worked_example_is_a_whole_app():
    assert sorted(worked_example()) == ["app.py", "manifest.yaml", "test_app.py"]


def test_the_worked_examples_manifest_is_one_pippa_would_register():
    found = sdk()
    if found is None:
        pytest.skip("needs the Pippa SDK 0.2.0, which the build installs")
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load(worked_example()["manifest.yaml"])
    manifest = found.validate_manifest(data, approved_models=found.APP_CHAT_MODELS)
    assert manifest.model_ids == ("pippa.fast", "pippa.small")
    assert {name: getattr(manifest.inference, name) for name in EXAMPLE_LIMITS} == EXAMPLE_LIMITS
    assert " by " not in f" {manifest.summary} ".lower()


def run_app_tests(folder: Path) -> subprocess.CompletedProcess:
    """pytest on the app written out in `folder`, with this repository's
    conftest.py and pytest.ini, and the installed SDK."""
    for name in ("conftest.py", "pytest.ini"):
        (folder / name).write_text(_read(name), encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-o", "addopts=", "-q"],
        cwd=folder, capture_output=True, text=True, timeout=120,
    )


def test_the_worked_examples_tests_pass(tmp_path):
    """The code in the guide is the code that is run: written out as an app,
    with this repository's conftest.py, and tested with the installed SDK."""
    if sdk() is None:
        pytest.skip("needs the Pippa SDK 0.2.0, which the build installs")
    for name, body in worked_example().items():
        (tmp_path / name).write_text(body, encoding="utf-8")
    done = run_app_tests(tmp_path)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]
    assert re.search(r"\b7 passed\b", done.stdout), done.stdout[-2000:]


# ── conftest.py: no test reaches the network ─────────────────────────────────

PEAK_MANIFEST = """\
manifest_version: 1
persistence: none
app_author_name: "Trailwise"
app:
  id: hack.peak_heights
  name: Peak Heights
  version: 0.1.0
  summary: Says how high a hill or a mountain you name is.
agent_types: [personal]
{models}
outcomes:
  - id: peak.height
    summary: Say how high a named hill is
    example_phrases: [how high is, height of the hill, how tall is the mountain]
    inputs:
      - {{name: hill, type: string, required: false, description: The hill the person named.}}
    output:
      - {{name: answer, type: string}}
"""
PEAK_MODELS = "models:\n  - {id: pippa.fast, purpose: Looks the hill up.}\n"
PEAK_START = '''\
import json
import urllib.request
from pathlib import Path

from pippa_agentapp_sdk import Agent, Result, load_manifest_file, tool, validate_manifest

HILLS = "https://hills.example.com/"


class App:
    def __init__(self):
        self._manifest = validate_manifest(load_manifest_file(Path(__file__).with_name("manifest.yaml")))

    @property
    def manifest(self):
        return self._manifest
'''
#: An app whose tool fetches with nothing in the test replacing the fetch.
PEAK_AI_APP = PEAK_START + '''
    def handle(self, call):
        @tool
        def height(hill: str) -> dict:
            """How high a hill is, in metres.

            Args:
                hill: The hill's name.
            """
            with urllib.request.urlopen(HILLS + hill, timeout=5) as response:
                return json.load(response)

        result = Agent(call, instructions="Say how high the hill is.", tools=[height]).run(
            call.inputs.get("hill") or "Skiddaw")
        return Result(data={"answer": result.text}, narrative=result.text)
'''
PEAK_AI_TEST = '''\
from app import App


def test_it_answers(fake_model):
    fake_model.reply({"tool": "height", "arguments": {"hill": "Skiddaw"}}, "Skiddaw is 931 m high.")
    completed = fake_model.run(App(), "peak.height", {"hill": "Skiddaw"})
    assert completed.result.narrative == "Skiddaw is 931 m high."
'''
#: An app without models whose own code swallows the refusal.
PEAK_PLAIN_APP = PEAK_START + '''
    def handle(self, call):
        try:
            with urllib.request.urlopen(HILLS + "skiddaw", timeout=5) as response:
                answer = response.read().decode()
        except Exception:
            answer = "unknown"
        return Result(data={"answer": answer})
'''
PEAK_PLAIN_TEST = '''\
from pippa_agentapp_sdk import LocalRunner

from app import App


def test_it_answers():
    result = LocalRunner(App()).call("peak.height", {"hill": "Skiddaw"}, granted_secrets={},
                                     request_id="t1").result
    assert result.data == {"answer": "unknown"}
'''


def write_peak_app(folder: Path, models: str, app: str, test: str) -> None:
    (folder / "manifest.yaml").write_text(PEAK_MANIFEST.format(models=models), encoding="utf-8")
    (folder / "app.py").write_text(app, encoding="utf-8")
    (folder / "test_app.py").write_text(test, encoding="utf-8")


def test_a_tool_that_reaches_for_the_network_fails_its_test(tmp_path):
    """A @tool turns the refused connection into an error the model reads, and
    the scripted model answers anyway: without the check when the test ends,
    the test passes and the tool's own code is never tested."""
    if sdk() is None:
        pytest.skip("needs the Pippa SDK 0.2.0, which the build installs")
    write_peak_app(tmp_path, PEAK_MODELS, PEAK_AI_APP, PEAK_AI_TEST)
    done = run_app_tests(tmp_path)
    assert done.returncode != 0, done.stdout[-3000:]
    assert "a test tried to open a network connection to hills.example.com" in done.stdout
    assert "The code caught that error and carried on" in done.stdout
    assert re.search(r"\b1 passed, 1 error\b", done.stdout), done.stdout[-2000:]


def test_an_app_without_models_keeps_the_network_check_it_always_had(tmp_path):
    """Every other app's tests behave as they always have: a refusal its own
    code swallows does not fail the test when it ends."""
    if sdk() is None:
        pytest.skip("needs the Pippa SDK 0.2.0, which the build installs")
    write_peak_app(tmp_path, "", PEAK_PLAIN_APP, PEAK_PLAIN_TEST)
    done = run_app_tests(tmp_path)
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]
    assert re.search(r"\b1 passed\b", done.stdout) and "error" not in done.stdout, done.stdout


# ── The tests in scripts/ follow the SDK they run against ────────────────────
#
# A builder's copy of this repository runs scripts/test_*.py in every build,
# against the SDK Pippa runs apps on at the time, while the copy itself is never
# updated. So those tests take every sentence, default, maximum and model list
# that is the SDK's from the SDK. Here they run against a copy of the installed
# SDK changed the way a later release might change it.

#: (file, what it says now, what a later release might say instead).
SDK_CHANGES = (
    ("inference_limits.py",
     'APP_CHAT_MODELS: tuple[str, ...] = ("pippa.small", "pippa.medium", "pippa.reason", "pippa.fast")',
     'APP_CHAT_MODELS: tuple[str, ...] = ("pippa.small", "pippa.medium", "pippa.reason", "pippa.fast", '
     '"pippa.ocr")'),
    ("inference_limits.py", '"max_tool_calls": 8,', '"max_tool_calls": 7,'),
    ("inference_limits.py", '"max_output_tokens": 800,', '"max_output_tokens": 900,'),
    ("inference_limits.py", '"max_total_tokens": 20000,', '"max_total_tokens": 25000,'),
    ("inference_limits.py", '"max_steps": 12,', '"max_steps": 14,'),
)
#: Added to the copy's errors.py: every sentence a person reads, reworded.
REWORDED = '''

for _sentences in (LIMIT_SENTENCES, BUDGET_SENTENCES, BUSY_SENTENCES, UNAVAILABLE_SENTENCES):
    for _key in list(_sentences):
        _sentences[_key] = "Reworded: " + _sentences[_key]
for _error in (LimitReached, BudgetExhausted, ModelNotAllowed, ModelUnavailable,
               InferenceUnavailable, InferenceError):
    _error.user_message = "Reworded: " + _error.user_message
'''


def later_sdk(folder: Path) -> Path:
    """A copy of the installed SDK under `folder`, with `SDK_CHANGES` and
    `REWORDED` applied: the folder to put first on the path."""
    source = Path(sdk().__file__).resolve().parent
    copy = folder / "later" / source.name
    shutil.copytree(source, copy, ignore=shutil.ignore_patterns("__pycache__"))
    for name, now, later in SDK_CHANGES:
        path = copy / name
        text = path.read_text(encoding="utf-8")
        assert text.count(now) == 1, f"the SDK's {name} no longer says {now!r}: update SDK_CHANGES"
        path.write_text(text.replace(now, later), encoding="utf-8")
    errors = copy / "errors.py"
    errors.write_text(errors.read_text(encoding="utf-8") + REWORDED, encoding="utf-8")
    return folder / "later"


def test_the_scripts_tests_pass_on_a_later_sdk(tmp_path):
    if sdk() is None:
        pytest.skip("needs the Pippa SDK 0.2.0, which the build installs")
    env = {**os.environ, "PYTHONPATH": str(later_sdk(tmp_path))}
    seen = subprocess.run(
        [sys.executable, "-c", "import pippa_agentapp_sdk as s, pippa_agentapp_sdk.errors as e; "
         "print(s.DEFAULT_LIMITS['max_tool_calls'], 'pippa.ocr' in s.APP_CHAT_MODELS, "
         "e.InferenceError.user_message[:10])"],
        env=env, capture_output=True, text=True, timeout=60,
    )
    assert seen.stdout.split() == ["7", "True", "Reworded:"], seen.stdout + seen.stderr
    done = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-o", "addopts=", "-q",
         "scripts/test_check.py", "scripts/test_fake_model.py", "scripts/test_try_ai.py"],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=600,
    )
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


# ── manifest.yaml, README.md and the builder guide ───────────────────────────


def commented_ai_example() -> str:
    """The commented `models:` / `inference:` example in manifest.yaml, as YAML."""
    lines = _read("manifest.yaml").splitlines()
    start = next(i for i, line in enumerate(lines) if "Pippa's AI models" in line)
    block = []
    for line in lines[start + 1:]:
        if line.startswith("# ──"):
            break
        if line.startswith("#   "):
            block.append(line[4:])
    return "\n".join(block)


def test_the_manifests_commented_example_is_one_pippa_would_register():
    yaml = pytest.importorskip("yaml")
    example = yaml.safe_load(commented_ai_example())
    assert [model["id"] for model in example["models"]] == ["pippa.fast"]
    assert all(model["id"] in APP_CHAT_MODELS for model in example["models"])
    for name, value in example["inference"].items():
        low = MIN_SECONDS if name == "max_seconds" else 1
        assert low <= value <= PLATFORM_MAX_LIMITS[name], name
    found = sdk()
    if found is not None:
        own = yaml.safe_load(_read("manifest.yaml"))
        own.update(example, app_author_name="Tidewatcher")
        found.validate_manifest(own, approved_models=found.APP_CHAT_MODELS)


def test_the_manifests_commented_example_gives_the_sdks_defaults_and_maxima():
    for line in commented_ai_example().splitlines():
        match = re.match(r"\s+(max_\w+): \d+ .*\(default (\d+), (?:at most|from \d+ to) (\d+)\)", line)
        if match:
            name, default, most = match.group(1), int(match.group(2)), int(match.group(3))
            assert (default, most) == (DEFAULT_LIMITS[name], PLATFORM_MAX_LIMITS[name]), name
    named = re.findall(r"^\s+(max_\w+):", commented_ai_example(), flags=re.MULTILINE)
    assert sorted(named) == sorted(DEFAULT_LIMITS)


#: The short section README.md and the builder guide share.
SHORT_SECTION = (
    "Your app never holds a key.",
    "Every model call counts towards the AI allowance of the person who asked",
    INSTALL_SENTENCE,
    "A question that reaches a limit ends with the answer your app had so far, and says so.",
    "the reviewer also reads its code",
    "docs/AI_APPS.md has the details.",
)


@pytest.mark.parametrize("name, read", [("README.md", readme_ai),
                                        ("docs/builder-guide.html", builder_guide_ai)])
def test_readme_and_the_builder_guide_have_the_same_short_section(name, read):
    missing = _missing(read(), SHORT_SECTION)
    assert not missing, f"{name} no longer says: {missing}"


@pytest.mark.parametrize("name", ["README.md", "docs/builder-guide.html"])
def test_the_one_thing_that_decides_points_at_ai_apps(name):
    assert ("Your app can still use Pippa's AI models for work that takes several steps"
            in _plain(_read(name))), name


def test_the_other_docs_say_where_an_ai_app_differs():
    """Each of these says something that is true of every other app: 20
    seconds, no access to Pippa, a reviewer who reads only the manifest."""
    for name in ("docs/HOW_PIPPA_APPS_WORK.md", "docs/API_APPS.md", "docs/REVIEW_AND_SHARING.md"):
        assert "docs/AI_APPS.md" in _read(name), name
