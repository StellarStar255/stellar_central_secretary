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
