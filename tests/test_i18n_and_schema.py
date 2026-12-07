"""Localisation completeness, formatting helpers and migrations."""

from __future__ import annotations

import datetime as dt
import os
import re
import string
import subprocess
import sys
from pathlib import Path

import pytest

from smartday.i18n import LOCALES, Translator, progress_bar
from smartday.parsing.recurrence import RuleSpec, build_rule

ROOT = Path(__file__).resolve().parents[1]


def test_locales_have_same_keys() -> None:
    assert set(LOCALES) == {"uk", "en", "ru"}
    for lang in ("uk", "ru"):
        assert set(LOCALES[lang]) == set(LOCALES["en"]), lang


def test_placeholders_match() -> None:
    fmt = string.Formatter()
    names = lambda s: {f for _, f, _, _ in fmt.parse(s) if f}  # noqa: E731
    for lang in ("uk", "ru"):
        for key, value in LOCALES[lang].items():
            en = LOCALES["en"][key]
            if isinstance(value, str):
                assert names(value) == names(en), (lang, key)
            else:
                assert len(value) == len(en), (lang, key)


def test_every_used_key_exists() -> None:
    used: set[str] = set()
    for path in (ROOT / "smartday").rglob("*.py"):
        src = path.read_text(encoding="utf-8")
        used |= set(re.findall(r"""\btr?\(\s*(?:[a-z_.]+,\s*)?["']([a-z_]+\.[a-z_0-9.]+)["']""", src))
    missing = {k for k in used if k not in LOCALES["en"]}
    assert not missing, missing


def test_menu_labels_unique_across_languages() -> None:
    from smartday.bot.keyboards import MENU_SECTIONS, menu_text_to_section

    mapping = menu_text_to_section()
    # a label may be shared by languages ("🛒 Списки" in uk and ru) but must always mean the same section
    for lang in LOCALES:
        for section in MENU_SECTIONS:
            assert mapping[LOCALES[lang][f"menu.{section}"]] == section


@pytest.mark.parametrize("lang", ["uk", "en", "ru"])
def test_rule_descriptions(lang: str) -> None:
    tr = Translator(lang)
    start = dt.datetime(2026, 1, 1, 9)
    for spec in (
        RuleSpec("DAILY"), RuleSpec("DAILY", interval=3), RuleSpec("WEEKLY", byday=("MO", "WE")),
        RuleSpec("WEEKLY", byday=("MO", "TU", "WE", "TH", "FR")), RuleSpec("MONTHLY", monthday=31),
        RuleSpec("MONTHLY", monthday=-1), RuleSpec("YEARLY", month=2, monthday=29),
    ):
        text = tr.rule(build_rule(spec, start))
        assert "09:00" in text and "{" not in text


def test_progress_bar() -> None:
    assert progress_bar(3, 5) == "▰▰▰▰▰▰▱▱▱▱ 60%"
    assert progress_bar(0, 0).endswith("0%")


def test_alembic_migration_matches_models(tmp_path: Path) -> None:
    if os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql"):
        pytest.skip("migration check runs against a throwaway SQLite file")
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{(tmp_path / 'm.db').as_posix()}"}
    for args in (["upgrade", "head"], ["check"], ["downgrade", "base"]):
        res = subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env, capture_output=True, text=True)
        assert res.returncode == 0, res.stderr[-2000:]
