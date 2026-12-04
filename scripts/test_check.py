"""Tests for the warnings in scripts/check.py.

NOT a test of your app, and not a file you need to touch. Your app's tests go
in `test_app.py` at the top level; this one covers the checker that ships with
the template, which is why it lives next to it. `pytest` finds it because
`testpaths` in pytest.ini is the whole repository.

It exists because the things these warnings guard are public. Your author name
is shown to everybody, and an email address in a file or on a commit can be
read by anybody who can read the repository. A warning that has quietly
stopped firing looks exactly like a warning with nothing to report.
"""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

# `scripts/` is not a package, and importing by path keeps this working
# whichever directory pytest is started from.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check  # noqa: E402

# Every address written out in this file is at a domain reserved for examples
# (RFC 2606), so it can never be anybody's. An address the checks must catch
# has to be at some other domain, so those are put together while the test
# runs and never appear in the file: written out, they would be exactly what
# the build refuses. `.local` is a machine's name on its own network, which is
# what git puts on a commit when nobody has set an address.
AT = "@"


def personal(local: str = "pat") -> str:
    return f"{local}{AT}laptop.local"


def manifest(**extra) -> dict:
    """A manifest mapping with only the parts this file cares about."""
    return {"manifest_version": 1, "app": {"id": "hack.tide_times"}, **extra}


# ── app_author_name ──────────────────────────────────────────────────────────
#
# The sentences are Pippa's own, word for word: the warning has to read like
# the refusal it saves you from.

def test_a_good_pseudonym_has_no_problem():
    for name in ("Tidewatcher", "tide.watcher", "Night_Owl-42", "x7 builds", "Zoë Quill"):
        assert check.author_name_problem(name) is None, name


def test_letters_of_any_alphabet_are_letters():
    """Including the marks some alphabets write letters with: `str.isalnum`
    alone refuses most names written in Devanagari."""
    for name in ("Ночная сова", "रात का उल्लू", "夜のフクロウ"):
        assert check.author_name_problem(name) is None, name


def test_spaces_are_trimmed_and_collapsed_before_counting():
    assert check.normalise_author_name("  Tide   watcher ") == "Tide watcher"
    assert check.author_name_problem("  ab  ") == "app_author_name must be 3 to 30 characters."
    assert check.author_name_problem("a" * 30) is None
    assert check.author_name_problem("a" * 31) == "app_author_name must be 3 to 30 characters."


def test_the_shipped_placeholder_is_unset_and_publishes_nothing():
    """`app_author_name: ""` is what every repository starts with. The build
    skips such a push, so the warning says that rather than quoting a rule."""
    for value in ("", "   ", None):
        assert check.author_name_unset(manifest(app_author_name=value)), value
    assert not check.author_name_unset(manifest(app_author_name="Tidewatcher"))
    assert not check.author_name_unset(manifest())
    assert check.author_name_problem("") == "app_author_name must be 3 to 30 characters."


def test_a_value_that_is_not_text_is_a_problem():
    """`app_author_name: 1337` is a number to YAML."""
    assert check.author_name_problem(1337) == "app_author_name must be text: put the name in quotes."


def test_only_letters_numbers_spaces_dots_hyphens_and_underscores():
    sentence = (
        "app_author_name can only use letters, numbers, spaces, dots, hyphens "
        "and underscores."
    )
    for name in ("Tide!", "Tide/Times", "Tide (beta)", "Tide's", "Tide²"):
        assert check.author_name_problem(name) == sentence, name


def test_it_starts_with_a_letter_or_a_number():
    for name in ("-Tide", ".Tide", "_Tide"):
        assert check.author_name_problem(name) == (
            "app_author_name must start with a letter or a number."
        ), name


def test_an_email_address_or_a_web_address_is_a_problem():
    """Said first, so an address is told it is an address, and not that `@` is
    an unusual character or that it is too long."""
    sentence = "app_author_name must not be an email address or a web address."
    for name in ("sam@college.example", "https://tide.example", "www.tide.example",
                 "a@", "sam@pippa.example"):
        assert check.author_name_problem(name) == sentence, name


def test_it_cannot_claim_to_be_pippa_in_any_capitals_or_any_width():
    sentence = 'app_author_name can\'t contain "pippa", "official" or "verified".'
    for name in ("Pippa Labs", "The OFFICIAL Tides", "verifiedtides", "ｐｉｐｐａ fan"):
        assert check.author_name_problem(name) == sentence, name


def test_a_legacy_publisher_is_read_from_inside_app():
    data = manifest()
    data["app"]["publisher"] = "  Tidewatcher "
    assert check.legacy_publisher(data) == "Tidewatcher"
    assert check.legacy_publisher(manifest()) == ""
    assert check.legacy_publisher(None) == ""


# ── owner_email and other addresses in the manifest ──────────────────────────

def test_owner_email_is_found_at_the_top_and_inside_app():
    assert check.owner_email_present(manifest(owner_email="you@example.com"))
    data = manifest()
    data["app"]["owner_email"] = "you@example.com"
    assert check.owner_email_present(data)
    assert not check.owner_email_present(manifest())
    assert not check.owner_email_present(None)


def test_an_empty_owner_email_names_nobody():
    """As for Pippa: an empty line leaks nothing, so it is not a warning."""
    data = manifest(owner_email="")
    data["app"]["owner_email"] = None
    assert not check.owner_email_present(data)


def test_an_address_anywhere_in_the_manifest_is_found_with_its_path():
    """Pippa refuses an address in any string of the manifest, at any depth,
    with no allowed domains: even an example address is shown to people."""
    data = manifest(
        outcomes=[{"id": "tide.times", "example_phrases": ["tides", "mail sam@college.example"]}],
    )
    data["app"]["summary"] = "Tides. Questions to sam@college.example."
    assert check.manifest_address_paths(data) == [
        "app.summary",
        "outcomes[0].example_phrases[1]",
    ]


def test_a_key_that_is_an_address_is_named_by_where_it_is():
    """So that the place can be named without repeating the address."""
    data = manifest(contact={"sam@college.example": "yes"})
    data["sam@college.example"] = 1
    assert check.manifest_address_paths(data) == ["contact", "the top level"]


def test_owner_email_has_its_own_warning_and_is_not_counted_twice():
    data = manifest(owner_email="you@example.com")
    data["app"]["owner_email"] = "you@example.com"
    assert check.manifest_address_paths(data) == []


def test_a_manifest_with_no_address_is_clean():
    data = manifest(app_author_name="Tidewatcher")
    data["app"].update(name="Tide Times", summary="When the next high tide is.")
    assert check.manifest_address_paths(data) == []


# ── Addresses in files ───────────────────────────────────────────────────────

def test_an_address_in_text_is_found_with_its_line():
    text = f"line one\nwrite to {personal()} today\n"
    assert check.addresses_in(text) == [(2, personal())]


def test_example_and_no_reply_addresses_are_allowed():
    for address in (
        "you@example.com", "sam@mail.example.org", "SAM@EXAMPLE.NET",
        "sam@college.example", "sam@build.test", "sam@nowhere.invalid",
        "sam@printer.localhost", "12345+tidewatcher@users.noreply.github.com",
    ):
        assert check.is_allowed_address(address), address
        assert check.addresses_in(f"x {address} y") == [], address


def test_things_that_only_look_like_addresses_are_not_found():
    """Real lines from this template. The build scans every file with the same
    pattern, so a false match here would stop every repository publishing."""
    lines = [
        '  import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";',
        '<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500'
        ';9..144,700&family=Public+Sans:wght@400;600&display=swap">',
        '    example = f"@{manifest.name} {first}".rstrip()',
        "@pytest.mark.network",
        "Start the message with `@` and pick the app.",
        'gh api user --jq \'"\\(.id)+\\(.login)@users.noreply.github.com"\'',
        'git config user.email "<id>+<login>@users.noreply.github.com"',
    ]
    for line in lines:
        assert check.addresses_in(line) == [], line


def test_a_file_name_that_looks_like_an_address_is_not_one():
    """A picture drawn at twice the size is `logo@2x.png`. The build skips
    these, so a warning here, or a refusal from the hook, would stop a line
    that publishes perfectly well."""
    lines = [
        '<img src="img/logo@2x.png" srcset="img/logo@3X.WEBP 3x">',
        '<script src="vendor/lib@1.2.3.min.js"></script>',
        "background: url(icons/arrow@2x.svg);",
        "data/tides@2026.json and notes@v2.txt",
    ]
    for line in lines:
        assert check.addresses_in(line) == [], line


def test_only_the_last_part_makes_a_file_name():
    """`.png` must END the match: an address whose domain merely contains
    one of the endings is still an address."""
    assert check.addresses_in(f"x {personal()} y") == [(1, personal())]
    assert check.addresses_in(f"pat{AT}png.laptop.local") == [(1, f"pat{AT}png.laptop.local")]
    assert check.addresses_in(f"pat{AT}laptop.pngs") == [(1, f"pat{AT}laptop.pngs")]
    assert check.addresses_in(f'<img src="logo{AT}2x.png"> {personal()}') == [(1, personal())]


def test_an_address_is_never_shown_whole():
    assert check.mask(personal("sam")) == "s***@laptop.local"


def test_the_file_scan_skips_binary_and_large_files(tmp_path):
    (tmp_path / "notes.md").write_text(f"a\nb {personal()}\n", encoding="utf-8")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\0\0" + personal().encode())
    (tmp_path / "big.json").write_text(
        personal() + " " + "x" * check.SCAN_LIMIT_BYTES, encoding="utf-8",
    )
    found = check.scan_files(tmp_path, ["notes.md", "logo.png", "big.json", "gone.txt"])
    assert found == [("notes.md", 2, "p***@laptop.local")]


# ── The address on the commit ────────────────────────────────────────────────

def test_the_address_is_read_out_of_a_git_identity():
    ident = f"Tidewatcher <{personal()}> 1700000000 +0000"
    assert check.identity_email(ident) == personal()
    assert check.identity_email("") == ""


def test_a_no_reply_commit_address_is_fine():
    noreply = "12345+tidewatcher@users.noreply.github.com"
    assert check.identity_problems({"author": noreply, "committer": noreply}) == []
    assert check.identity_problems({"author": "", "committer": ""}) == []


def test_githubs_own_address_on_an_edit_made_on_the_website_is_fine():
    """An edit made on github.com is committed by GitHub itself, from its own
    `noreply` address. The build accepts it, and nobody can change it, so a
    warning about it would ask for a fix that cannot be made. Put together
    here: it is not at an allowed domain, so written out in this file it would
    be refused by the build's file scan."""
    web = f"noreply{AT}github.com"
    noreply = "12345+tidewatcher@users.noreply.github.com"
    assert check.identity_problems({"author": noreply, "committer": web}) == []
    assert check.identity_problems({"author": noreply, "committer": web.upper()}) == []
    assert check.identity_problems({"author": f"sam{AT}github.com", "committer": web}) == [
        "the commit's author email is s***@github.com, not a GitHub no-reply address"
    ]


def test_any_other_commit_address_is_a_problem_said_once_and_masked():
    problems = check.identity_problems({"author": personal(), "committer": personal()})
    assert problems == [
        "the commit's author email is p***@laptop.local, not a GitHub no-reply address"
    ]
    assert personal() not in problems[0]


# ── app_secrets: the app's own API keys ──────────────────────────────────────

def key(name="OPENWEATHER_API_KEY", **extra) -> dict:
    return {"name": name, "description": "OpenWeather key, used to look up the forecast", **extra}


def test_no_app_secrets_declares_nothing():
    assert check.app_secrets_problems(manifest()) == ([], [], [])
    assert check.app_secrets_problems(manifest(app_secrets=[])) == ([], [], [])
    assert check.app_secrets_problems(manifest(app_secrets=None)) == ([], [], [])


def test_a_well_formed_declaration_has_no_problem():
    data = manifest(app_secrets=[
        key(),
        key("GIPHY_KEY", required=False, scope="app"),
    ])
    assert check.app_secrets_problems(data) == (["OPENWEATHER_API_KEY", "GIPHY_KEY"], [], [])


def test_app_secrets_must_be_a_list_of_entries():
    assert check.app_secrets_problems(manifest(app_secrets={"name": "X"}))[1] == [
        'app_secrets must be a list, one `- name: ...` entry per key '
        '(docs/API_APPS.md, "Using API keys").'
    ]
    assert check.app_secrets_problems(manifest(app_secrets=["OPENWEATHER_API_KEY"]))[1] == [
        "app_secrets[0] must have `name:` and `description:` lines."
    ]


def test_a_name_must_be_capitals_digits_and_underscores():
    for bad_name in ("openweather_api_key", "OW", "1KEY", "MY-KEY", "MY KEY", "K" * 65, 42, None,
                     "OPENWEATHER_API_KEY" + chr(10)):
        names, problems, _ = check.app_secrets_problems(manifest(app_secrets=[key(bad_name)]))
        assert names == [], bad_name
        assert problems and "capital letters, digits and underscores" in problems[0], bad_name
    assert check.app_secrets_problems(manifest(app_secrets=[key("K" * 64)]))[1] == []


def test_platform_and_system_names_are_reserved():
    for reserved in ("PIPPA_KEY", "AWS_SECRET_ACCESS_KEY", "LAMBDA_TASK_ROOT", "OTEL_TOKEN",
                     "PATH", "HOME", "PYTHONPATH", "LD_PRELOAD", "TZ", "LANG", "LC_ALL"):
        names, problems, _ = check.app_secrets_problems(manifest(app_secrets=[key(reserved)]))
        assert names == [] and problems, reserved
        # TZ is also too short to be a name at all, which is said first.
        assert "is reserved" in problems[0] or reserved == "TZ", reserved


def test_a_name_declared_twice_is_a_problem():
    names, problems, _ = check.app_secrets_problems(manifest(app_secrets=[key(), key()]))
    assert names == ["OPENWEATHER_API_KEY"]
    assert problems == ["app_secrets[1].name OPENWEATHER_API_KEY is declared twice."]


def test_the_description_is_required_and_a_long_one_is_only_warned_about():
    _, problems, _ = check.app_secrets_problems(manifest(app_secrets=[{"name": "WEATHER_KEY"}]))
    assert problems and problems[0].startswith("app_secrets WEATHER_KEY needs a description")
    _, problems, _ = check.app_secrets_problems(
        manifest(app_secrets=[{"name": "WEATHER_KEY", "description": "   "}]))
    assert problems and "needs a description" in problems[0]
    _, problems, policy = check.app_secrets_problems(
        manifest(app_secrets=[{"name": "WEATHER_KEY", "description": "x" * 201}]))
    assert problems == []
    assert policy == ["app_secrets WEATHER_KEY has a description of 201 characters; "
                      "Pippa allows at most 200."]
    assert check.app_secrets_problems(
        manifest(app_secrets=[{"name": "WEATHER_KEY", "description": "x" * 200}])) == (
        ["WEATHER_KEY"], [], [])
    # Whitespace around it does not count, as Pippa strips it first.
    assert check.app_secrets_problems(
        manifest(app_secrets=[{"name": "WEATHER_KEY", "description": "  " + "x" * 200 + chr(10)}])
    ) == (["WEATHER_KEY"], [], [])


def test_required_is_true_or_false():
    _, problems, policy = check.app_secrets_problems(manifest(app_secrets=[key(required="yes")]))
    assert problems == ["app_secrets OPENWEATHER_API_KEY.required must be true or false."]
    assert policy == []


def test_the_scope_rule_is_a_warning_because_pippa_may_change_it():
    """`scope: user` is a planned follow-up. This file is never updated in a
    builder's repository, so it must not go on failing pushes after Pippa
    starts accepting it: Pippa's own check is the one that refuses."""
    names, problems, policy = check.app_secrets_problems(manifest(app_secrets=[key(scope="user")]))
    assert names == ["OPENWEATHER_API_KEY"] and problems == []
    assert len(policy) == 1 and "scope: user" in policy[0] and "not support" in policy[0]
    _, problems, policy = check.app_secrets_problems(manifest(app_secrets=[key(scope="global")]))
    assert problems == []
    assert policy == ["app_secrets OPENWEATHER_API_KEY.scope should be `app` (or left out)."]


def test_an_unknown_field_is_named_in_a_warning():
    _, problems, policy = check.app_secrets_problems(manifest(app_secrets=[key(value="nope")]))
    assert problems == []
    assert policy == [
        "app_secrets OPENWEATHER_API_KEY has value, which Pippa did not know when this "
        "file was written. An entry had only name, description, required, scope."
    ]


def test_more_than_twenty_keys_is_a_warning():
    twenty = [key(f"KEY_{n:02d}") for n in range(20)]
    assert check.app_secrets_problems(manifest(app_secrets=twenty))[1:] == ([], [])
    names, problems, policy = check.app_secrets_problems(
        manifest(app_secrets=twenty + [key("KEY_20")]))
    assert len(names) == 21
    assert problems == []
    assert policy == ["app_secrets declares 21 keys; Pippa allows at most 20."]


# ── Environment variables the app reads ──────────────────────────────────────

def test_every_common_way_of_reading_the_environment_is_seen():
    source = (
        "import os\n"
        "from os import environ, getenv\n"
        'TOP = os.environ.get("AT_IMPORT")\n'
        "class App:\n"
        "    def handle(self, call):\n"
        '        a = os.environ["ONE"]\n'
        '        b = os.environ.get("TWO", "")\n'
        '        c = os.getenv("THREE")\n'
        '        d = environ["FOUR"]\n'
        '        e = getenv("FIVE")\n'
        "        f = os.environ.get(name_built_at_run_time)\n"
        "        return a\n"
    )
    assert check.env_reads(source) == [
        ("AT_IMPORT", 3, False), ("ONE", 6, True), ("TWO", 7, True),
        ("THREE", 8, True), ("FOUR", 9, True), ("FIVE", 10, True),
    ]
    assert check.env_reads("def broken(:\n") == []


def test_an_undeclared_name_and_a_read_at_import_are_warned_about(tmp_path):
    (tmp_path / "app.py").write_text(
        "import os\n"
        'KEY_AT_IMPORT = os.environ.get("WEATHER_KEY")\n'
        "class App:\n"
        "    def handle(self, call):\n"
        '        region = os.environ.get("AWS_REGION")\n'
        '        return os.environ["GIPHY_KEY"], os.environ["WEATHER_KEY"]\n',
        encoding="utf-8",
    )
    (tmp_path / "test_app.py").write_text('import os\nos.environ["ONLY_IN_TESTS"]\n',
                                          encoding="utf-8")
    (tmp_path / "conftest.py").write_text('import os\nos.getenv("ALSO_TESTS")\n',
                                          encoding="utf-8")
    found = check.env_read_warnings(tmp_path, ["WEATHER_KEY"])
    messages = [message for message, _ in found]
    assert messages == [
        "the app reads GIPHY_KEY (app.py:6), but manifest.yaml does not declare it under app_secrets",
        "WEATHER_KEY is read when app.py is imported (app.py:2), not in a call",
    ]
    assert "- name: GIPHY_KEY" in found[0][1]
    assert check.env_read_warnings(tmp_path, ["WEATHER_KEY", "GIPHY_KEY"])[0][0].startswith(
        "WEATHER_KEY is read when")


def test_the_tests_run_without_the_values_from_dot_env(monkeypatch):
    monkeypatch.setenv("FROM_DOT_ENV_ONLY", "test-key-000000000000000000")
    monkeypatch.setenv("SET_IN_THE_TERMINAL", "kept")
    env = check.environment_without(["FROM_DOT_ENV_ONLY"])
    assert "FROM_DOT_ENV_ONLY" not in env
    assert env["SET_IN_THE_TERMINAL"] == "kept"


def test_the_checker_finds_its_two_helpers():
    assert check.check_secrets is not None
    assert check.local_env is not None

# ── Pippa's AI models ────────────────────────────────────────────────────────
#
# The FAILs use the installed SDK itself, the validator Pippa registers apps
# with and its list of models, so these tests use it too: a copy of either in
# this file could agree with check.py and disagree with Pippa. For the same
# reason they take every number, model and sentence that is the SDK's from the
# SDK: a builder's copy of this file runs against whichever SDK Pippa runs apps
# on, which moves on while the copy does not.

AI_GUIDE = 'docs/AI_APPS.md, "Declaring models and limits", has the rules.'


def ai_manifest(**extra) -> dict:
    """A whole manifest the SDK accepts, for an app that declares a model."""
    data = {
        "manifest_version": 1,
        "persistence": "none",
        "app_author_name": "Tidewatcher",
        "app": {"id": "hack.tide_times", "name": "Tide Times", "version": "0.1.0",
                "summary": "Says when the next high tide is at a port you name."},
        "agent_types": ["personal"],
        "outcomes": [{
            "id": "tide.times",
            "summary": "Say when the next high tide is at a named port",
            "example_phrases": ["when is high tide at", "tide times for", "next high tide"],
            "inputs": [],
            "output": [{"name": "next_high", "type": "string"}],
        }],
        "models": [{"id": "pippa.fast", "purpose": "Reads the tide table for the port."}],
        "inference": {"max_steps": 5, "max_seconds": 45},
    }
    data.update(extra)
    return {key: value for key, value in data.items() if value is not None}


def sdk_with_ai_models():
    sdk = pytest.importorskip("pippa_agentapp_sdk")
    if not hasattr(sdk, "APP_CHAT_MODELS"):
        pytest.skip("the Pippa SDK installed here predates apps that use Pippa's AI models")
    return sdk


#: Model ids no app may declare today. Which of them the SDK still refuses is
#: its call (`refused_models`): pippa.ocr, say, may one day be a chat model.
NOT_FOR_APPS = ("pippa.ocr", "mistral/anything", "claude-haiku-5-5", "gpt-4o", "PIPPA.FAST")


def refused_models(sdk) -> list[str]:
    """The ids of `NOT_FOR_APPS` that the installed SDK does not let an app use."""
    return [model for model in NOT_FOR_APPS if model not in sdk.APP_CHAT_MODELS]


def test_every_model_an_app_may_use_passes_and_any_other_fails():
    """The approved models are the SDK's own list: what Pippa registers builder
    apps with. pippa.ocr is approved for Pippa, but not for an app."""
    sdk = sdk_with_ai_models()
    for model in sdk.APP_CHAT_MODELS:
        manifest = check.check_manifest(ai_manifest(models=[{"id": model, "purpose": "x"}]), sdk)
        assert manifest.model_ids == (model,)
    assert refused_models(sdk)
    for model in refused_models(sdk):
        with pytest.raises(sdk.ManifestError) as refused:
            check.check_manifest(ai_manifest(models=[{"id": model, "purpose": "x"}]), sdk)
        assert refused.value.field == "models", model
        assert model in str(refused.value), model


def test_a_wrong_inference_block_fails_naming_the_field():
    sdk = sdk_with_ai_models()
    cases = {
        "inference.max_steps": {"max_steps": sdk.PLATFORM_MAX_LIMITS["max_steps"] + 1},
        "inference.max_seconds": {"max_seconds": sdk.MIN_SECONDS - 1},
        "inference.max_tool_calls": {"max_tool_calls": True},
        "inference.max_total_tokens": {"max_total_tokens": 1.5},
        "inference.temperature": {"temperature": 1},
        "inference": ["max_steps", 3],
    }
    for field, block in cases.items():
        with pytest.raises(sdk.ManifestError) as refused:
            check.check_manifest(ai_manifest(inference=block), sdk)
        assert refused.value.field == field, (field, block)


def test_an_inference_block_without_models_fails_with_the_sdks_sentence():
    sdk = sdk_with_ai_models()
    data = ai_manifest()
    del data["models"]
    with pytest.raises(sdk.ManifestError) as refused:
        check.check_manifest(data, sdk)
    with pytest.raises(sdk.ManifestError) as said:
        sdk.validate_manifest(data, approved_models=sdk.APP_CHAT_MODELS)
    assert refused.value.field == "inference"
    assert str(refused.value) == str(said.value)


def test_a_model_declared_twice_fails():
    sdk = sdk_with_ai_models()
    twice = [{"id": "pippa.fast", "purpose": "x"}, {"id": "pippa.fast", "purpose": "y"}]
    with pytest.raises(sdk.ManifestError) as refused:
        check.check_manifest(ai_manifest(models=twice), sdk)
    assert refused.value.field == "models"


def test_a_manifest_without_models_is_checked_exactly_as_before():
    """The approved models change nothing for an app that declares none."""
    sdk = sdk_with_ai_models()
    data = ai_manifest(models=None, inference=None)
    assert check.check_manifest(data, sdk) == sdk.validate_manifest(data)
    with pytest.raises(sdk.ManifestError) as before:
        sdk.validate_manifest({**data, "persistence": "forever"})
    with pytest.raises(sdk.ManifestError) as now:
        check.check_manifest({**data, "persistence": "forever"}, sdk)
    assert str(now.value) == str(before.value)


def test_the_fix_for_a_wrong_ai_block_names_the_models_and_the_guide():
    sdk = sdk_with_ai_models()
    models = sdk.ManifestError("model 'pippa.ocr' is not in the approved registry", field="models")
    assert check.manifest_error_fix(models, sdk) == (
        f"An app may declare {', '.join(sdk.APP_CHAT_MODELS)}. {AI_GUIDE}")
    for field in ("inference", "inference.max_steps", "models[0].id"):
        assert check.manifest_error_fix(sdk.ManifestError("wrong", field=field), sdk).endswith(AI_GUIDE)
    # Every other error says enough by itself, as before.
    assert check.manifest_error_fix(sdk.ManifestError("wrong", field="app.name"), sdk) == ""
    assert check.manifest_error_fix(sdk.ManifestError("no field"), sdk) == ""
    assert check.manifest_error_fix(ValueError("not a manifest error"), sdk) == ""
    assert check.manifest_error_fix(sdk.ManifestError("wrong", field="models"), None) == AI_GUIDE


def test_an_ai_app_gets_one_line_with_its_models_and_limits():
    sdk = sdk_with_ai_models()
    manifest = check.check_manifest(
        ai_manifest(inference={"max_steps": 5, "max_tool_calls": 6, "max_seconds": 45}), sdk)
    assert check.ai_summary(manifest) == (
        "manifest.yaml declares Pippa's AI models pippa.fast: 5 model calls, 6 lookups "
        "and 45 seconds a question at most")


def test_one_model_call_and_one_lookup_are_said_in_the_singular():
    """An app that gives the model no tools still declares one lookup, the
    least it may: "1 lookups" is a slip a builder reads on every push."""
    sdk = sdk_with_ai_models()
    manifest = check.check_manifest(
        ai_manifest(inference={"max_steps": 1, "max_tool_calls": 1, "max_seconds": 20}), sdk)
    assert check.ai_summary(manifest) == (
        "manifest.yaml declares Pippa's AI models pippa.fast: 1 model call, 1 lookup "
        "and 20 seconds a question at most")


def test_an_sdk_too_old_for_ai_models_fails_a_manifest_that_declares_them():
    """Pippa refuses such a push ("need SDK 0.2.0 or newer"). An SDK before
    0.2.0 has no APP_CHAT_MODELS and ignores `inference:`, so the check has to
    say it rather than the validator."""
    older = types.SimpleNamespace(__version__="0.1.5")
    problem, fix = check.ai_sdk_problem(ai_manifest(), older)
    assert problem == ("manifest.yaml declares models, but the Pippa SDK installed here is "
                       "0.1.5: apps that use Pippa's AI models need SDK 0.2.0 or newer")
    # Nothing in a public repository installs the SDK: the build does.
    assert "ask an organiser" in fix and "docs/AI_APPS.md" in fix and "vendor/" not in fix
    problem, _ = check.ai_sdk_problem(ai_manifest(models=None), older)
    assert problem == "inference: declare at least one model under models: to use inference"
    assert check.ai_sdk_problem(ai_manifest(models=None, inference=None), older) is None
    assert check.ai_sdk_problem("not a manifest", older) is None


def test_an_sdk_that_knows_ai_models_leaves_it_to_the_validator():
    sdk = sdk_with_ai_models()
    assert check.ai_sdk_problem(ai_manifest(), sdk) is None
    assert check.ai_sdk_problem(ai_manifest(models=None), sdk) is None


def test_a_model_providers_key_is_recognised_by_its_name():
    for name in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "MISTRAL_KEY", "LITELLM_MASTER_KEY",
                 "CLAUDE_KEY", "AZURE_OPENAI_KEY", "GEMINI_API_KEY", "openai_api_key"):
        assert check.is_provider_key(name), name
    for name in ("OPENWEATHER_API_KEY", "GIPHY_KEY", "NASA_API_KEY", "MISTRALWIND_KEY",
                 "COHERENT_CLOCK_KEY", "", None):
        assert not check.is_provider_key(name), name


def test_every_way_of_importing_a_providers_library_is_seen():
    source = (
        "import openai\n"
        "from anthropic import Anthropic\n"
        "import mistralai.client as client\n"
        "from litellm import completion\n"
        "from openai.types import Model\n"
        "import json, openai_helpers\n"
        "from .anthropic import local_module\n"
        "# import anthropic\n"
        'TEXT = "import openai"\n'
    )
    assert check.provider_imports(source) == [
        ("openai", 1), ("anthropic", 2), ("mistralai", 3), ("litellm", 4), ("openai", 5),
    ]
    assert check.provider_imports("def broken(:\n") == []


def write_app(folder, source: str) -> None:
    (folder / "app.py").write_text(source, encoding="utf-8")


def test_a_providers_library_or_key_in_the_app_is_warned_about(tmp_path):
    write_app(tmp_path, (
        "import os\n"
        "import openai\n"
        "class App:\n"
        "    def handle(self, call):\n"
        '        return os.environ["ANTHROPIC_API_KEY"], os.environ["OPENWEATHER_API_KEY"]\n'
    ))
    (tmp_path / "test_app.py").write_text("import anthropic\n", encoding="utf-8")
    found = check.provider_warnings(tmp_path, ["OPENWEATHER_API_KEY", "OPENAI_API_KEY"])
    messages = [message for message, _ in found]
    assert messages == [
        "app.py:2 imports openai, a model provider's own library",
        "app.py:5 reads ANTHROPIC_API_KEY, a model provider's key",
        "app_secrets declares OPENAI_API_KEY, a model provider's key",
    ]
    assert all("call.ai" in fix and "docs/AI_APPS.md" in fix for _, fix in found)


def test_a_providers_key_is_not_one_the_checker_says_to_declare(tmp_path):
    """The usual advice for an undeclared key is to declare it under
    app_secrets. For a model provider's key that advice is wrong, so it is
    left to the provider warning."""
    write_app(tmp_path, (
        "import os\n"
        "class App:\n"
        "    def handle(self, call):\n"
        '        return os.environ["OPENAI_API_KEY"], os.environ["GIPHY_KEY"]\n'
    ))
    messages = [message for message, _ in check.env_read_warnings(tmp_path, [])]
    assert messages == [
        "the app reads GIPHY_KEY (app.py:4), but manifest.yaml does not declare it under app_secrets",
    ]


def test_an_app_without_providers_gets_no_provider_warning(tmp_path):
    write_app(tmp_path, (
        "import os\n"
        "from pippa_agentapp_sdk import Agent, tool\n"
        "class App:\n"
        "    def handle(self, call):\n"
        '        return call.ai.ask("x"), os.environ["OPENWEATHER_API_KEY"]\n'
    ))
    assert check.provider_warnings(tmp_path, ["OPENWEATHER_API_KEY"]) == []


def test_code_that_uses_the_models_without_declaring_any_is_warned_about(tmp_path):
    write_app(tmp_path, (
        "from pippa_agentapp_sdk import Agent, Result\n"
        "class App:\n"
        "    def handle(self, call):\n"
        '        answer = call.ai.ask("Which tide?")\n'
        "        return Result(data={})\n"
    ))
    found = check.undeclared_ai_warnings(tmp_path, ai_manifest(models=None, inference=None))
    assert [message for message, _ in found] == [
        "the app uses Pippa's AI models (app.py:1, app.py:4), but manifest.yaml declares none",
    ]
    assert "InferenceUnavailable" in found[0][1]
    assert check.undeclared_ai_warnings(tmp_path, ai_manifest()) == []


def test_code_that_does_not_use_the_models_needs_none(tmp_path):
    write_app(tmp_path, (
        "from pippa_agentapp_sdk import Result\n"
        "class App:\n"
        "    def handle(self, call):\n"
        "        call.progress('Working')\n"
        "        return Result(data={'ai': self.ai})\n"
    ))
    assert check.undeclared_ai_warnings(tmp_path, ai_manifest(models=None, inference=None)) == []
    assert check.ai_uses("def broken(:\n") == []


def test_an_ai_of_the_apps_own_is_not_pippas_models(tmp_path):
    """An app without models may well have something called `ai`: a field of
    an API's answer, a setting, a class attribute. Telling it to declare
    models would switch it into Pippa's AI models for no reason."""
    write_app(tmp_path, (
        "from pippa_agentapp_sdk import Result\n"
        "class Topic:\n"
        "    ai = True\n"
        "class App:\n"
        "    def handle(self, call):\n"
        "        data = self._fetch()\n"
        "        settings.ai = True\n"
        "        settings.ai.ask = None\n"
        "        return Result(data={'ai': data.ai, 'topic': Topic.ai, 'own': self.ai.ask('x'),\n"
        "                            'set': settings.ai})\n"
    ))
    assert check.ai_uses((tmp_path / "app.py").read_text(encoding="utf-8")) == []
    assert check.undeclared_ai_warnings(tmp_path, ai_manifest(models=None, inference=None)) == []


def test_every_way_of_reaching_pippas_models_is_still_seen():
    source = (
        "from pippa_agentapp_sdk import Agent, Call\n"
        "class App:\n"
        "    def handle(self, request):\n"
        "        model = request.ai\n"                      # handle()'s call, whatever its name
        "        return self._plan(request)\n"
        "    def _plan(self, call):\n"
        "        return call.ai\n"                          # a parameter named call
        "    def _rank(self, given: Call):\n"
        "        return given.ai\n"                         # a parameter annotated Call
        "    def _later(self, holder):\n"
        "        return holder.ai.chat([])\n"               # the model's own API
        "    def _tools(self, call):\n"
        "        def lookup(name):\n"
        "            return call.ai.seconds_left()\n"       # inside a tool
        "        return lookup\n"
    )
    assert check.ai_uses(source) == [1, 4, 7, 9, 11, 14]


def test_a_declared_key_read_at_import_is_warned_about_whatever_its_name(tmp_path):
    """Pippa puts a declared key in the environment for each call only, so a
    key read when app.py is imported is missing there, a provider-named one
    as much as any other."""
    write_app(tmp_path, (
        "import os\n"
        'EXCHANGE_KEY = os.environ.get("GEMINI_API_KEY")\n'
        'MODEL_KEY = os.environ["OPENAI_API_KEY"]\n'
        "class App:\n"
        "    def handle(self, call):\n"
        "        return EXCHANGE_KEY, MODEL_KEY\n"
    ))
    messages = [message for message, _ in
                check.env_read_warnings(tmp_path, ["GEMINI_API_KEY", "OPENAI_API_KEY"])]
    assert messages == [
        "GEMINI_API_KEY is read when app.py is imported (app.py:2), not in a call",
        "OPENAI_API_KEY is read when app.py is imported (app.py:3), not in a call",
    ]


def test_an_app_without_models_is_not_told_to_give_up_a_key_another_service_may_own(tmp_path):
    """A key is recognised by its name alone: GEMINI_API_KEY may be for the
    Gemini exchange. An app that declares no models and imports no provider
    is told what to do if it is a model provider's key, and that otherwise it
    is fine; one that declares models, or imports a provider, is told to give
    it up, as before."""
    write_app(tmp_path, (
        "import os\n"
        "class App:\n"
        "    def handle(self, call):\n"
        '        return os.environ["GEMINI_API_KEY"], os.environ["GEMINI_SECRET"]\n'
    ))
    found = check.provider_warnings(tmp_path, ["GEMINI_API_KEY"])
    assert [message for message, _ in found] == [
        "app.py:4 reads GEMINI_SECRET, which may be a model provider's key",
        "app_secrets declares GEMINI_API_KEY, which may be a model provider's key",
    ]
    read_fix, declared_fix = (" ".join(fix.split()) for _, fix in found)
    assert "declare it under app_secrets" in read_fix and "call.ai" in read_fix
    assert "fine as it is" in declared_fix and "take" not in declared_fix
    strong = check.provider_warnings(tmp_path, ["GEMINI_API_KEY"], declares_models=True)
    assert [message for message, _ in strong] == [
        "app.py:4 reads GEMINI_SECRET, a model provider's key",
        "app_secrets declares GEMINI_API_KEY, a model provider's key",
    ]
    assert "take\nthe key out of app_secrets" in strong[1][1]


# ── What a FAIL's fix looks like in the commit comment ───────────────────────

def build_copies(printed: str) -> list[str]:
    """The lines of a failed check the build copies into the commit comment:
    each FAIL line, and the lines under it that start with seven spaces and
    then something else. The build's own rule, written out:

        awk '/^ ?FAIL /{print; f=1; next} f && /^       [^ ]/{print; next} {f=0}'
    """
    kept, under_a_fail = [], False
    for line in printed.splitlines():
        if line.startswith(("FAIL ", " FAIL ")):
            kept.append(line)
            under_a_fail = True
        elif under_a_fail and line.startswith("       ") and line[7:8] not in ("", " "):
            kept.append(line)
        else:
            under_a_fail = False
    return kept


@pytest.fixture
def no_colour(monkeypatch):
    """Output as the build gets it: not a terminal, so no colour codes."""
    for name in ("GREEN", "RED", "YELLOW", "PLAIN"):
        monkeypatch.setattr(check, name, "")


def test_every_line_of_a_fails_fix_reaches_the_commit_comment(capsys, no_colour):
    """A fix of several lines, like the one for an SDK too old for Pippa's AI
    models, is indented line by line, as a warning's is. Unindented, the build
    kept only its first line, cut off mid-sentence."""
    problem, fix = check.ai_sdk_problem(ai_manifest(), types.SimpleNamespace(__version__="0.1.5"))
    assert len(fix.splitlines()) > 1
    assert check.bad(problem, fix) is False
    printed = capsys.readouterr().out
    lines = printed.splitlines()
    assert lines[0] == f" FAIL {problem}"
    assert [line[7:] for line in lines[1:]] == fix.splitlines()
    assert build_copies(printed) == lines
    # Its last words were the ones that were lost: what to do about it.
    assert "ask an organiser" in " ".join(build_copies(printed))


def test_a_one_line_fix_prints_exactly_as_before(capsys, no_colour):
    check.bad("app.py is missing", "The publisher expects app.py at the top level of the repository.")
    check.bad("App has no handle() method")
    assert capsys.readouterr().out == (
        " FAIL app.py is missing\n"
        "       The publisher expects app.py at the top level of the repository.\n"
        " FAIL App has no handle() method\n"
    )


# ── main(): the AI checks as the build runs them ─────────────────────────────
#
# Each test writes an app into a folder of its own and runs check.main() on it,
# with git and pytest replaced by a stand-in that succeeds and says nothing: so
# there is no remote, no file to scan and no test to run, and what is left is
# the checks of the app itself.

PLAIN_APP = "class App:\n    def handle(self, call):\n        return None\n"


@pytest.fixture
def run_check(tmp_path, monkeypatch, capsys, no_colour):
    """Run check.main() on an app made of `manifest` (a mapping) and `source`
    (app.py): (exit status, everything printed)."""
    yaml = pytest.importorskip("yaml")
    sdk_with_ai_models()
    monkeypatch.setattr(check, "ROOT", tmp_path)
    monkeypatch.setattr(check, "warnings", [])
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setattr(
        check.subprocess, "run",
        lambda args, *a, **k: check.subprocess.CompletedProcess(args, 0, stdout=b"", stderr=b""),
    )
    before = sys.modules.pop("app", None)

    def run(manifest: dict, source: str = PLAIN_APP):
        (tmp_path / "manifest.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
        write_app(tmp_path, source)
        sys.modules.pop("app", None)
        status = check.main()
        return status, capsys.readouterr().out

    yield run
    sys.modules.pop("app", None)
    if before is not None:
        sys.modules["app"] = before


def test_main_passes_an_app_that_declares_a_model_it_may_use(run_check):
    status, printed = run_check(ai_manifest())
    assert status == 0, printed
    assert "  OK  manifest.yaml declares Pippa's AI models pippa.fast: " in printed
    assert "Ready to push." in printed


def test_main_fails_a_model_no_app_may_use(run_check):
    sdk = sdk_with_ai_models()
    model = refused_models(sdk)[0]
    status, printed = run_check(ai_manifest(models=[{"id": model, "purpose": "Reads the table."}]))
    assert status == 1
    assert f" FAIL manifest.yaml is not valid: models: model '{model}' is not in the approved registry" in printed
    assert f"       An app may declare {', '.join(sdk.APP_CHAT_MODELS)}. {AI_GUIDE}" in printed


def test_main_fails_a_manifest_with_models_on_an_sdk_too_old_for_them(run_check, monkeypatch):
    sdk = sdk_with_ai_models()
    monkeypatch.delattr(sdk, "APP_CHAT_MODELS")
    status, printed = run_check(ai_manifest())
    assert status == 1
    assert "apps that use Pippa's AI models need SDK 0.2.0 or newer" in printed
    assert "Not ready yet" in printed


def test_main_warns_about_a_providers_key_but_still_passes(run_check):
    status, printed = run_check(ai_manifest(), (
        "import os\n"
        "class App:\n"
        "    def handle(self, call):\n"
        '        return os.environ.get("OPENAI_API_KEY")\n'
    ))
    assert status == 0, printed
    assert " WARN app.py:4 reads OPENAI_API_KEY, a model provider's key" in printed
    assert "Ready to push." in printed


def test_main_warns_about_code_that_uses_the_models_without_declaring_any(run_check):
    status, printed = run_check(ai_manifest(models=None, inference=None), (
        "class App:\n"
        "    def handle(self, call):\n"
        '        return call.ai.ask("Which tide?")\n'
    ))
    assert status == 0, printed
    assert " WARN the app uses Pippa's AI models (app.py:3), but manifest.yaml declares none" in printed


def test_main_says_nothing_about_pippas_models_to_an_app_without_them(run_check):
    status, printed = run_check(ai_manifest(models=None, inference=None), (
        "class App:\n"
        "    def handle(self, call):\n"
        "        data = self._fetch()\n"
        "        return data.ai\n"
    ))
    assert status == 0, printed
    assert "AI model" not in printed and "WARN" not in printed
