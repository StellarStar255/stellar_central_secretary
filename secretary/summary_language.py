"""Summary preference and language detection for archived material."""
import re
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
    'en': set('the is are of with and this that for in on will from to our was by'.split()),
    'de': set('der die das dem den des und ein eine einer mit zur zum ist sind für im am auf wird werden wir nicht sich diese über von'.split()),
    'it': set('il lo la le un una gli della delle nel nella sul sono per con che si non è alla al questo questa nostro sarà oggi'.split()),
    'pt': set('o a os as um uma de do da dos das no na nos nas pelo pela são para com que não é este esta será hoje'.split()),
}


def detect(source):
    # File names, URLs and archival labels can be in a different language from the body.
    source = re.sub(r'https?://\S+|\[第 \d+ 页\]', ' ', source[:100000])
    source = re.sub(r'(?m)^【(?:部分对话归档|网页已加载内容归档|(?:大 )?PDF 前部概览[^】]*|来源链接 [^】]*)】[^\n]*', ' ', source)
    source = re.sub(r'(?im)^附件文字概览：$|^[^\n]{1,255}\.(?:pdf|docx?|txt|png|jpe?g|webp|heic)[ \t]*$', ' ', source)
    han = len(re.findall(r'[\u3400-\u9fff\uf900-\ufaff]', source))
    latin = len(re.findall(r"[A-Za-z]{2,}(?:'[A-Za-z]+)?", source))
    if han >= 4 and han >= 2 * latin:
        if re.search('[這個們與學會議記錄時開關資檔體語說書實點為發現準備臺灣測試報導總結後來園週劃閱讀請將於設應從進種據關鍵題]', source):
            return 'zh-Hant'
        return 'zh'
    if latin >= 3 and latin >= han:
        words = set(re.findall(r"[^\W\d_]+", source.casefold()))
        scores = {code: len(words & vocabulary) for code, vocabulary in _COMMON_WORDS.items()}
        best = max(scores, key=scores.get)
        if scores[best] and list(scores.values()).count(scores[best]) == 1:
            return best
    return None


def resolve(source):
    mode, interface = _preference.get()
    return mode if mode in LANGUAGES else detect(source) or (interface if interface in LANGUAGES else 'zh')


def run_model(run, prompt, backend, language, **options):
    token = output.set(language)
    try:
        if language in LANGUAGES and language != 'zh':
            prompt = (f'Write the generated title, summary, category, tags, and intermediate notes in {LANGUAGES[language]}. '
                      'Preserve names, original quotations and commands as needed. Use Chinese only for a separate answer field.\n'
                      + prompt)
        return run(prompt, backend, **options)
    finally:
        output.reset(token)


def scope_text(text, language):
    """Translate app-generated coverage notes while retaining page counts and file names."""
    if language not in LANGUAGES or language == 'zh' or not text:
        return text
    def label(key):
        return catalogue(language)[key]

    if text.startswith('【部分对话归档】'):
        details = re.search(r'共\s*(\d+)\s*条消息', text)
        suffix = label(' 已采集 {count} 条消息。').format(count=details[1]) if details else ''
        if '最近4万字符' in text:
            suffix += label(' 仅概览已采集片段的最后 4 万字符。')
        return label('【部分对话归档】仅概览已采集的片段。') + suffix
    if text.startswith('【网页已加载内容归档】'):
        timestamp = re.search(r'文字快照时间：([^。]+)', text)
        return label('【网页已加载内容归档】仅概览采集时可见的文字。') + (label(' 采集时间：{time}。').format(time=timestamp[1]) if timestamp else '')
    text = re.sub(r'【PDF (图像|OCR)概览：第 ([\d–-]+) 页 / 共 (\d+) 页】',
                  lambda m: label('【PDF '+m[1]+'概览：第 {pages} 页 / 共 {total} 页】').format(pages=m[2], total=m[3]), text)
    text = re.sub(r'【(?:大 )?PDF 前部概览：第 ([\d–-]+) 页 / 共 (\d+) 页】',
                  lambda m: label('【PDF 前部概览：第 {pages} 页 / 共 {total} 页】').format(pages=m[1], total=m[2]), text)
    text = re.sub(r' 本组 (\d+) 个链接，已读取 (\d+) 个；未读取来源仅保存链接，不推断正文。',
                  lambda m: label(' 本组 {total} 个链接，已读取 {read} 个；未读取来源仅保存链接，不推断正文。').format(total=m[1], read=m[2]), text)
    for source in _SCOPE_LABELS:
        text = text.replace(source, label(source))
    return text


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
