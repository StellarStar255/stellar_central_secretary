"""Evaluate a running local embedding model on a fixed synthetic library.

Run with .venv/bin/python scripts/evaluate_library_meaning.py --model bge-m3.
Uses an isolated database and the application's normal index and ranking code.
"""
import argparse
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import monotonic, sleep

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from secretary import library, semantic
from secretary.core import Archive


CASES = (
    ('车场办理指南', '车辆月卡可绑定车牌，按自然月续费，支持微信支付。', '每天把车留在园区，月底怎么交钱？'),
    ('通信服务', '手机套餐余额不足可在运营商营业厅充值话费。', '电话号码欠钱停机了，哪里补交？'),
    ('设备保养', '相机镜头沾灰后先用气吹清除灰尘，再用专用镜头纸擦拭。', '拍照的画面有脏点，如何清洁光学部件？'),
    ('城际交通', '高铁改签可在列车出发前通过铁路应用变更乘车日期。', '明天坐不了火车，能换个日子走吗？'),
    ('园艺记录', '幼苗根部积水会导致烂根，应减少灌溉并改善排水。', '盆里的小苗因为浇水太多开始蔫了怎么办？'),
    ('账户恢复', '通过注册邮箱接收验证码，重新设置登录密码。', '忘记登录口令怎么找回来？'),
    ('设备供电', '启用低功耗模式并降低屏幕亮度，可以延长笔记本电池使用时间。', '出门没带充电器，怎样让电脑多撑一会儿？'),
    ('报销流程', '因公出差产生的住宿费用需提交酒店发票及审批记录。', '外派住旅馆的钱，公司怎么给我退？'),
)
UNRELATED = ('怎样挑选新鲜的海鱼？', '地震后应去哪里避难？')


def evaluate(archive, index):
    keyword = first = top_three = unrelated_hits = 0
    elapsed = []
    for title, _, question in CASES:
        exact = library.query(archive, q=question)
        keyword += any(item['title'] == title for item in exact['items'][:3])
        start = monotonic()
        hits = library.meaning(index, q=question)['items']
        elapsed.append((monotonic() - start) * 1000)
        names = [item['title'] for item in hits[:3]]
        first += names[:1] == [title]
        top_three += title in names
        unrelated_hits += sum(name != title for name in names)
        print(question, names)
    for question in UNRELATED:
        print(question, [item['title'] for item in library.meaning(index, q=question)['items']])
    print(f'Keyword top 3: {keyword}/{len(CASES)}. Semantic top 1: {first}/{len(CASES)}. '
          f'Semantic top 3: {top_three}/{len(CASES)}. Unrelated entries in top 3: {unrelated_hits}. '
          f'Median semantic lookup: {median(elapsed):.1f} ms.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default=semantic.DEFAULT['model'])
    parser.add_argument('--url', default=semantic.DEFAULT['base_url'])
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as root:
        archive = Archive(root)
        for title, summary, _ in CASES:
            ident, _ = archive.add(title, '', filename=title+'.pdf', data=title.encode())
            archive.update(ident, summary=summary)
        index = semantic.SemanticIndex(archive)
        try:
            index.save(dict(semantic.DEFAULT, enabled=True, model=args.model, base_url=args.url))
            deadline = monotonic() + 300
            while monotonic() < deadline:
                state = index.status()
                if state['error']:
                    raise RuntimeError(state['error'])
                if not state['pending'] and state['indexed'] and state['indexed'] == state['total']:
                    break
                sleep(.2)
            else:
                raise TimeoutError('Timed out building the evaluation index')
            evaluate(archive, index)
        finally:
            index.close()


if __name__ == '__main__':
    main()
