import ast
import glob
import os
import re

import pytest

from app.translation import LANGUAGES, pick_language
from .conftest import ASSETS, LANGS, ROOT, load_language

PLACEHOLDER = re.compile(r'\{[^}]*\}')


def test_language_table_matches_files():
    assert tuple(code for code, _ in LANGUAGES) == LANGS
    for code in LANGS:
        assert os.path.isfile(os.path.join(ASSETS, f'{code}.json'))


@pytest.mark.parametrize('code', [c for c in LANGS if c != 'en'])
def test_every_key_present_in_every_language(code):
    en, other = load_language('en'), load_language(code)
    assert sorted(set(en) - set(other)) == [], f'{code} lacks keys'
    assert sorted(set(other) - set(en)) == [], f'{code} has keys English does not'


@pytest.mark.parametrize('code', [c for c in LANGS if c != 'en'])
def test_placeholders_match_english(code):
    en, other = load_language('en'), load_language(code)
    for key, text in en.items():
        assert sorted(PLACEHOLDER.findall(text)) == sorted(PLACEHOLDER.findall(other[key])), \
            f'{code}: placeholders of {key!r} differ from English'


@pytest.mark.parametrize('code', LANGS)
def test_no_empty_strings(code):
    assert [k for k, v in load_language(code).items() if not str(v).strip()] == []


def _literal_keys():
    keys = set()
    for path in glob.glob(os.path.join(ROOT, 'app', '*.py')) + [os.path.join(ROOT, 'main.py')]:
        with open(path, encoding='utf-8') as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            name = getattr(node.func, 'attr', getattr(node.func, 'id', ''))
            if name in ('translate', 'tr', 'tr_text', '_link_error'):
                arg = node.args[0]
            elif (name == 'setProperty' and len(node.args) == 2 and
                  getattr(node.args[0], 'value', '') in ('text_key', 'title_key')):
                arg = node.args[1]
            else:
                continue
            pending = [arg]
            while pending:
                item = pending.pop()
                if isinstance(item, ast.IfExp):
                    pending.extend((item.body, item.orelse))
                elif isinstance(item, ast.Constant) and isinstance(item.value, str):
                    keys.add(item.value)
    from app.download_task import DownloadTask
    keys.update(f'status_{status.value}' for status in DownloadTask.Status)
    keys.update(f'mode_{mode}' for mode in ('video', 'audio', 'thumbnail'))
    keys.update(f'container_hint_{mode}' for mode in ('keep', 'remux', 'convert'))
    keys.update(f'size_{unit}' for unit in ('gb', 'mb', 'kb'))
    return keys


@pytest.mark.parametrize('code', ('en', 'fr', 'es', 'zh'))
def test_no_leftover_cyrillic_in_translations(code):
    assert not [k for k, s in load_language(code).items() if re.search(r'[\u0400-\u04ff]', s)]


def test_no_duplicate_keys_in_catalogs():
    import json
    for code in LANGS:
        with open(os.path.join(ASSETS, code + '.json'), encoding='utf-8') as f:
            pairs = json.load(f, object_pairs_hook=list)
        assert len(pairs) == len(dict(pairs)), code


def test_qt_menu_and_confirmation_language_switch(qapp):
    from PyQt6.QtWidgets import QLineEdit, QMessageBox
    from app.translation import Translator
    translator = Translator()
    translator.language_changed.connect(translator.install_qt_translations)
    labels = set()
    pastes = set()
    try:
        for code in LANGS:
            translator.set_language(code)
            box = QMessageBox()
            yes = QMessageBox.StandardButton.Yes
            box.setStandardButtons(yes | QMessageBox.StandardButton.No)
            labels.add(box.button(yes).text())
            edit = QLineEdit()
            menu = edit.createStandardContextMenu()
            pastes.add(next(action.text() for action in menu.actions() if action.text().endswith('+V')))
            menu.deleteLater()
        assert len(labels) == len(pastes) == len(LANGS)
    finally:
        translator.set_language('en')


def test_every_key_used_in_code_exists():
    en = {k.lower() for k in load_language('en')}
    assert sorted(k for k in _literal_keys() if k.lower() not in en) == []


@pytest.mark.parametrize('locale, expected', [
    ('ru_RU', 'ru'), ('uk_UA', 'uk'), ('zh_CN', 'zh'), ('zh-Hans-CN', 'zh'),
    ('fr_FR', 'fr'), ('de_DE', 'en'), ('', 'en'), ('C', 'en'),
])
def test_pick_language(locale, expected):
    assert pick_language(locale) == expected
