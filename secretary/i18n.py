"""Translate UI labels without changing archived content."""
import json
import re
from functools import lru_cache
from pathlib import Path

LANGUAGES = {'zh': 'Simplified Chinese', 'en': 'English', 'de': 'German',
             'it': 'Italian', 'pt': 'Portuguese', 'zh-Hant': 'Traditional Chinese',
             'fr': 'French', 'es': 'Spanish', 'ja': 'Japanese', 'ru': 'Russian', 'ar': 'Arabic'}

@lru_cache(maxsize=None)
def catalogue(language='en'):
    filename = 'locales.json' if language == 'en' else f'locales.{language}.json'
    return json.loads((Path(__file__).parent / 'static' / filename).read_text(encoding='utf-8'))

@lru_cache(maxsize=1)
def pattern():
    return re.compile('|'.join(re.escape(key) for key in sorted(catalogue(), key=len, reverse=True)))

def translate(text, language='zh'):
    if language == 'zh' or language not in LANGUAGES or not isinstance(text, str):
        return text
    messages = catalogue(language)
    if text in messages:
        return messages[text]
    return pattern().sub(lambda match: messages[match.group()], text)
