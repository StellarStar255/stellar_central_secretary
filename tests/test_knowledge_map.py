import tempfile
import unittest
from datetime import datetime, timedelta, timezone

from secretary import knowledge_map, library
from secretary.core import Archive


class KnowledgeMapTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.archive = Archive(folder.name)

    def add(self, title, category, tags, age=0):
        key, _ = self.archive.add(title, title)
        self.archive.update(key, category=category, tags=tags, state='ready')
        created = (datetime.now(timezone.utc) - timedelta(days=age)).isoformat()
        with self.archive.db() as db:
            db.execute('UPDATE items SET created=? WHERE id=?', (created, key))
        return key

    def test_period_counts_and_corrections(self):
        for age in (1, 12, 100, 400):
            self.add(f'Club lesson {age}', 'Painting', ['艺术', '艺术'], age)
        for days, count in (('7', 1), ('30', 2), ('365', 3), ('', 4)):
            result = library.topic_map(self.archive, days)
            self.assertEqual(result['total'], count)
            self.assertEqual(result['topics'][0]['tags'][0]['count'], count)
            self.assertEqual(library.query(self.archive, days=days, category='Painting')['total'], count)
        topic = result['topics'][0]
        self.assertEqual(topic['automatic'], '艺术与娱乐')
        update = dict(category='Painting', domain='学习与教育', expected='')
        knowledge_map.assign(self.archive, update)
        self.assertEqual(library.topic_map(self.archive)['topics'][0]['override'], update['domain'])
        with self.assertRaises(ValueError):
            knowledge_map.assign(self.archive, dict(update, domain='日常生活'))
        knowledge_map.assign(self.archive, dict(update, expected=update['domain'], domain=''))
        self.assertEqual(library.topic_map(self.archive)['topics'][0]['override'], '')

    def test_complete_map_includes_every_title_beyond_preview(self):
        titles = [f'Pottery class {number}' for number in range(8)]
        for title in titles:
            self.add(title, 'Workshop', [])
        discarded = self.add('Old draft', 'Workshop', [])
        self.archive.trash_item(discarded, self.archive.get(discarded)['updated'])
        self.assertEqual(len(library.topic_map(self.archive)['topics'][0]['items']), 5)
        hits = library.topic_map(self.archive, search='Pottery')
        self.assertEqual(len(hits['topics'][0]['items']), len(titles))
        complete = library.topic_map(self.archive, complete=True)
        self.assertEqual(complete['total'], len(titles))
        self.assertCountEqual(complete['topics'][0]['items'], [{'title': title} for title in titles])

    def test_related_excludes_common_tags_current_topic_and_trash(self):
        source = self.add('Waterwheel', 'Mechanics', ['general', 'gears'])
        expected = self.add('Clock', 'Crafts', ['gears'])
        self.add('Pulley', 'Mechanics', ['gears'])
        discarded = self.add('Crank', 'Museum', ['gears'])
        self.archive.trash_item(discarded, self.archive.get(discarded)['updated'])
        for title in ('Blue', 'Red', 'Yellow', 'Green'):
            self.add(title, 'Palette', ['general'])
        result = knowledge_map.related(self.archive, source)
        self.assertEqual([item['id'] for item in result], [expected])
        self.assertEqual(result[0]['reason'], 'gears')

    def test_related_uses_summary_but_not_scope_or_sentence_fragments(self):
        source = self.add('陶器开裂的原因', 'Ceramics', ['釉面工艺', '前部概览'])
        self.add('船体倾斜的原因', 'Navigation', ['前部概览'])
        match = self.add('窑炉温度', 'Materials', ['网页片段'])
        self.archive.update(match, summary='釉面工艺随温度变化。')
        result = knowledge_map.related(self.archive, source)
        self.assertEqual([(r['id'], r['reason']) for r in result], [(match, '釉面工艺')])

    def test_merge_routes_and_stale_suggestions(self):
        self.add('Piano', 'Music', [])
        self.add('Oven', 'Food', [])
        modify = knowledge_map.modify
        modify(self.archive, dict(action='new', target='Studio', revision=0))
        modify(self.archive, dict(action='rename', source='Studio', target='Atelier', revision=1))
        modify(self.archive, dict(action='merge', source='艺术与娱乐', target='Atelier', revision=2))
        data = library.topic_map(self.archive, search='piano')
        self.assertEqual(data['topics'][0]['automatic'], 'Atelier')
        knowledge_map.assign(self.archive, dict(category='Music', domain='学习与教育', expected=''))
        with self.assertRaises(ValueError):
            modify(self.archive, dict(action='apply', target='', changes={'Food':'Atelier','Music':'Atelier'}, revision=3))
        self.assertEqual(library.topic_map(self.archive, search='Food')['topics'][0]['override'], '')
        with self.assertRaises(ValueError):
            modify(self.archive, dict(action='new', target='Kitchen', revision=1))
