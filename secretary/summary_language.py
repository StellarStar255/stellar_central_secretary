"""Summary preference and language detection for archived material."""
import re
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar

from .i18n import LANGUAGES, catalogue

MODES = ('auto', *LANGUAGES)
_preference = ContextVar('summary_language_preference', default=('zh', 'zh'))
output = ContextVar('summary_output_language', default=None)


@contextmanager
def preferences(settings):
    token = _preference.set((settings['summary_language'], settings['ui_language']))
    try:
        yield
    finally:
        _preference.reset(token)


# Distinguish the supported Latin-script languages using common function words.
_COMMON_WORDS = {
    'en': set('a an the is are of with and this that for in on will from to our was by add take you your it we be have has should can read write use open save'.split()),
    'de': set('der die das dem den des und ein eine einer mit zur zum ist sind für im am auf wird werden wir nicht sich diese über von'.split()),
    'it': set('il lo la le un una gli della delle nel nella sul sono per con che si non è alla al questo questa nostro sarà oggi già qui anche più perché degli delle nel dal molto'.split()),
    'fr': set('le la les un une de des du au aux est sont et en dans pour avec sur ce cette ces nous vous je il elle ne pas qui que par ils elles on leur leurs aussi fait sera seront était être avoir demain aujourd hui à tout tous toute toutes votre vos notre très déjà voilà bonjour merci lundi mardi mercredi jeudi vendredi samedi dimanche heure heures'.split()),
    'es': set('el la los las un una unos unas de del al es son en para por con y que se su sus este esta hoy mañana está también hay muy desde como pero han hemos ha tienen será nos nosotros vosotros usted ustedes muchas gracias después antes lunes martes miércoles jueves viernes sábado domingo'.split()),
    'pt': set('o a os as um uma de do da dos das no na nos nas pelo pela são para com que não é este esta será hoje também muito pelo pela você ele ela até água está à'.split()),
}


def detect(source):
    # File names, URLs and archival labels can be in a different language from the body.
    source = re.sub(r'https?://\S+|\[第 \d+ 页\]', ' ', source[:100000])
    source = re.sub(r'(?m)^【(?:部分对话归档|网页已加载内容归档|(?:大 )?PDF 前部概览[^】]*|来源链接 [^】]*)】[^\n]*', ' ', source)
    source = re.sub(r'(?im)^附件文字概览：$|^[^\n]{1,255}\.(?:pdf|docx?|txt|png|jpe?g|webp|heic)[ \t]*$', ' ', source)
    source = re.sub(r'(?m)^\[Loaded webpage capture\][^\n]*', ' ', source)
    source = unicodedata.normalize('NFKC', source)
    characters = ''.join(re.findall(r'[\u3400-\u9fff\uf900-\ufaff]', source))
    han = len(characters)
    latin_words = re.findall(r"[a-zà-öø-ÿ]+", source.casefold())
    latin = len(latin_words)
    # Kana distinguishes Japanese prose even when most of its characters are kanji.
    kana = len(re.findall(r'[ぁ-ゖァ-ヺ]', source))
    cyrillic = len(re.findall(r'[А-Яа-яЁё]', source))
    arabic = len(re.findall(r'[ء-غف-ي]', source))
    if kana and kana * 12 >= han and kana + han >= max(latin * 2, cyrillic, arabic, 2):
        return 'ja'
    if cyrillic >= max(2, han + kana, arabic + 1, latin * 2):
        return 'ru'
    if arabic >= max(2, han + kana, cyrillic + 1, latin * 2):
        return 'ar'
    if han >= 4 and han >= 2 * latin:
        # Compare character coverage in the traditional and simplified repertoires.
        # Shared characters count equally, including in mixed-script quotations.
        traditional = len(characters.encode('big5', errors='ignore'))
        simplified = len(characters.encode('gb2312', errors='ignore'))
        return 'zh-Hant' if traditional > simplified else 'zh'
    if latin >= 3 and latin >= han:
        words = set(latin_words)
        scores = {code: len(words & vocabulary) for code, vocabulary in _COMMON_WORDS.items()}
        best = max(scores, key=scores.get)
        if scores[best] and list(scores.values()).count(scores[best]) == 1:
            return best
    return None


def resolve(source):
    mode, interface = _preference.get()
    return mode if mode in LANGUAGES else detect(source) or (interface if interface in LANGUAGES else 'zh')


# Repeat the output instruction in the target language after the source material.
# Smaller multilingual models otherwise sometimes continue in the source language.
_OUTPUT_INSTRUCTIONS = {
    'fr': 'Rédigez le titre, le résumé, la catégorie et les mots-clés en français. Respectez les dates et les horaires tels qu’ils sont indiqués. N’ajoutez ni année ni jour de la semaine absents du document, ni conseils.',
    'es': 'Escribe el título, el resumen, la categoría y las etiquetas en español. Incluye solo los hechos de la fuente, sin añadir recomendaciones.',
    'ja': 'タイトル、要約、分類、タグは日本語で記述してください。各日時に対応する動作を動詞で明記してください。動作が起きる時刻（at）は「～に」、期限（until）は「～まで」と区別します。原文に年がなければ月日だけを記し、年を補わないでください。数量の条件をそのまま保ち、助言は加えないでください。',
    'ru': 'Напишите заголовок, краткое содержание, категорию и теги на русском языке. Используйте только факты из источника, не добавляйте рекомендаций.',
    'ar': 'اكتب العنوان والملخص والفئة والوسوم باللغة العربية. حافظ على شروط العمر والأسعار ومواعيد البدء والانتهاء. عند وصف خدمة بلا مقابل استخدم كلمة «مجاني» واذكر مَن يستفيد منها. استخدم «الحجز» لمصطلح reservation و«التسجيل» لمصطلح registration، وحافظ على النفي الوارد في المصدر.',
}


def run_model(run, prompt, backend, language, **options):
    token = output.set(language)
    try:
        if language in LANGUAGES and language != 'zh':
            prompt = (f'Write the generated title, summary, category, tags, and intermediate notes in {LANGUAGES[language]}. '
                      'Keep dates, frequency, conditions and instructions faithful to the source. Use only source-supported tags. '
                      'Preserve names, quotations and commands as needed. If a separate answer field is requested, write that field in Chinese.\n'
                      + prompt)
        if language in _OUTPUT_INSTRUCTIONS:
            prompt += '\n\n' + _OUTPUT_INSTRUCTIONS[language]
        return run(prompt, backend, **options)
    finally:
        output.reset(token)


def scope_text(text, language):
    """Translate app-generated coverage notes while retaining page counts and file names."""
    if language not in LANGUAGES or not text:
        return text
    def label(key):
        return key if language == 'zh' else catalogue(language)[key]

    if text.startswith(('[Loaded webpage capture]', '【网页已加载内容归档】')):
        english_header = text.startswith('[Loaded webpage capture]')
        if language == ('en' if english_header else 'zh'):
            return text
        pattern = (r'^\[Loaded webpage capture\] Text snapshot at ([0-9T:+.-]+)\. Scope: displayed, already-loaded text\. '
                   if english_header else r'^【网页已加载内容归档】 文字快照时间：([^。]+)。采集范围：读取时网页中已显示的文字；')
        header = re.match(pattern, text)
        if not header:
            return text  # Preserve scope notes from older captures verbatim.
        details = text[header.end():]
        for key in _CAPTURE_DETAILS:
            source = catalogue('en')[key] if english_header else key
            details = details.replace(source, label(key))
        return label('【网页已加载内容归档】仅概览采集时可见的文字。') + label(' 采集时间：{time}。').format(time=header[1]) + ' ' + details
    if language == 'zh':
        return text
    if text.startswith('【部分对话归档】'):
        details = re.search(r'共\s*(\d+)\s*条消息', text)
        suffix = label(' 已采集 {count} 条消息。').format(count=details[1]) if details else ''
        if '最近4万字符' in text:
            suffix += label(' 仅概览已采集片段的最后 4 万字符。')
        return label('【部分对话归档】仅概览已采集的片段。') + suffix
    text = re.sub(r'【PDF (图像|OCR)概览：第 ([\d–-]+) 页 / 共 (\d+) 页】',
                  lambda m: label('【PDF '+m[1]+'概览：第 {pages} 页 / 共 {total} 页】').format(pages=m[2], total=m[3]), text)
    text = re.sub(r'【(?:大 )?PDF 前部概览：第 ([\d–-]+) 页 / 共 (\d+) 页】',
                  lambda m: label('【PDF 前部概览：第 {pages} 页 / 共 {total} 页】').format(pages=m[1], total=m[2]), text)
    text = re.sub(r' 本组 (\d+) 个链接，已读取 (\d+) 个；未读取来源仅保存链接，不推断正文。',
                  lambda m: label(' 本组 {total} 个链接，已读取 {read} 个；未读取来源仅保存链接，不推断正文。').format(total=m[1], read=m[2]), text)
    for source in _SCOPE_LABELS:
        text = text.replace(source, label(source))
    return text


_CAPTURE_DETAILS = (
    '未展开、分页及尚未加载的内容不包含。',
    '进度数值按当时显示值记录，不跟踪后续变化。',
    '本次最多保留前 12 万字符。',
    '包含同站点或飞书/Lark 文档域中可见嵌入页面的已加载文字。',
)

_SCOPE_LABELS = (
    '【组合资料概览】',
    '【追加资料概览】',
    '【图片概览】',
    '图片以分析用缩略图读取，原件完整保留。',
    ' 当前 API 未启用图片输入，仅整理文字，图片原件已保存但未识别。',
    ' 附件长文仅分析有界片段，PDF 默认仅概览前 5 页；未覆盖全部文字。',
    '【PDF 摘要覆盖页码】',
    '仅覆盖列出的已提取文字；未列出页面不作推断。',
    '【PDF 前 5 页概览】仅基于文件前 5 页可读取文字，未总结后续页面。',
    'PDF 仅概览前 5 页可读取文字，未覆盖后续页面；原件完整保留。',
    '【PDF 开头概览】未取得页码信息，仅基于正文开头最多 2.4 万字符。',
    ' 本次仅处理其中前 4 万字符。',
    '【PDF 全文摘要】基于全部已提取文字分段整理。',
    '【PDF 新增页补充摘要】',
    '【附用户说明】用户说明与网页正文分开提供。',
    '【用户说明归档】仅根据用户提供的说明整理，尚未读取网页正文，不推断页面内容。',
)
