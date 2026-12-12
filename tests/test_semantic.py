import io
import json
import math
import sqlite3
import time
import threading
import tempfile
import unittest
from urllib.error import HTTPError
from unittest.mock import patch
from secretary import semantic,knowledge_chat,company_ai
from secretary.core import Archive
from secretary.server import Service


def vectors(config,inputs,**kwargs):
    # Different wording, with no shared terms, represents the same topic.
    return [[1.,0.,0.] if any(word in text for word in ('续航','省电','battery','energy')) else [0.,1.,0.] for text in inputs]


class SemanticTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.archive=Archive(self.temp.name)
        self.index=semantic.SemanticIndex(self.archive)
        # Drive batches explicitly to make race tests deterministic.
        self.no_worker=patch.object(self.index,'start');self.no_worker.start()
        self.index.save(dict(semantic.DEFAULT,enabled=True))

    def tearDown(self):
        self.index.close();self.no_worker.stop();self.temp.cleanup()

    def test_related_uses_cached_vectors_only(self):
        from secretary.knowledge_map import related
        first,_=self.archive.add('Travel','battery notes')
        second,_=self.archive.add('Charging','energy report')
        self.archive.update(second,category='Club')
        with patch('secretary.semantic.embed',side_effect=vectors):
            self.index.build_batch()
        with patch('secretary.semantic.embed',side_effect=AssertionError):
            self.assertEqual([item['id'] for item in related(self.archive,first)], [second])
            self.index.save(dict(semantic.DEFAULT,enabled=False))
            self.assertEqual(related(self.archive,first), [])

    def test_semantic_only_match_and_hybrid_sources(self):
        match,_=self.archive.add('出行笔记','battery life improves with energy saving')
        other,_=self.archive.add('天文','Galaxy research and observation')
        self.assertEqual(self.archive.retrieve('如何省电'),[])
        with patch('secretary.semantic.embed',side_effect=vectors):
            self.assertEqual(self.index.build_batch(),2)
            hits=knowledge_chat.retrieve(self.archive,['如何省电'],semantic=self.index)
        self.assertEqual([hit['item_id'] for hit in hits],[match])
        self.assertNotIn(other,[hit['item_id'] for hit in hits])
        self.assertEqual(self.index.status()['indexed'],2)

    def test_library_summary_only_edits_filters_and_model_off(self):
        from secretary.library import meaning
        first,_=self.archive.add('Guide','Galaxy astronomy')
        self.archive.update(first,summary='battery life',category='设备')
        second,_=self.archive.add('Second','Other astronomy')
        self.archive.update(second,summary='battery life',category='travel')
        with patch('secretary.semantic.embed',side_effect=vectors):
            self.index.build_batch()
            result=meaning(self.index,'省电',category='设备')
            self.assertEqual([(h['id'],h['source'],h['text']) for h in result['items']],[(first,'summary','battery life')])
            self.archive.update(first,summary='new astronomy summary')
            self.assertEqual(meaning(self.index,'省电',category='设备')['items'],[])
            self.index.build_batch()
            self.archive.trash_item(second,self.archive.get(second)['updated'])
            self.assertEqual(meaning(self.index,'省电')['items'],[])
            self.archive.restore_item(second)
            self.assertEqual(meaning(self.index,'省电')['items'][0]['id'],second)
            self.assertEqual(self.index.search(['省电']),[])
        self.index.save(dict(semantic.DEFAULT,enabled=False))
        with patch('secretary.semantic.embed',side_effect=AssertionError('unexpected model call')):
            self.assertIn('启用',meaning(self.index,'省电')['notice'])

    def test_meaning_facets_validate_displayed_evidence_without_embedding_again(self):
        from secretary.library import meaning,query
        ident,_=self.archive.add('Manual','battery',filename='guide.txt')
        self.archive.update(ident,category='manuals',state='ready')
        self.archive.set_flags(ident,{'favorite':True})
        self.archive.add('Memo','battery settings')
        facets=dict(category='manuals',kind='file',days='7',favorite='1',state='ready')
        with patch('secretary.semantic.embed',side_effect=vectors):
            self.index.build_batch()
            hit,=meaning(self.index,'省电',**facets)['items']
        with patch('secretary.semantic.embed',side_effect=AssertionError('unexpected embedding')):
            def revisions(**overrides):
                return query(self.archive,q='省电',meaning_ids=[ident],**(facets|overrides))['meaning_revisions']
            self.assertEqual(revisions(),{ident:hit['revision']})
            self.assertEqual(revisions(state='active',active_ids=[ident]),{ident:hit['revision']})
            for change in ({'state':'active'},{'kind':'link'},{'category':'notes'}):
                self.assertEqual(revisions(**change),{})
            self.archive.set_flags(ident,{'favorite':False})
            self.assertEqual(revisions(),{})
            self.archive.update(ident,text='changed')
            self.assertNotEqual(revisions(favorite='')[ident],hit['revision'])
            self.archive.trash_item(ident,self.archive.get(ident)['updated'])
            self.assertEqual(revisions(favorite=''),{})

    def test_library_sort_applies_before_result_limit_and_after_filters(self):
        from secretary.library import meaning
        ids=[]
        for n in range(14):
            ident,_=self.archive.add(f'Manual {n}',f'battery guide {n}')
            self.archive.set_flags(ident,{'favorite':n%2==0})
            ids.append(ident)
        with self.archive.db() as db:
            for n,ident in enumerate(ids):
                dates=[f'2026-11-{day:02}T12:00:00+00:00' for day in (n+1,14-n,(n+6)%14+1)]
                db.execute('UPDATE items SET created=?,updated=?,last_viewed=? WHERE id=?',(*dates,ident))
        with patch('secretary.semantic.embed',side_effect=vectors):
            while self.index.build_batch():pass
            def results(**filters):
                return [item['id'] for item in meaning(self.index,'省电',**filters)['items']]
            self.assertEqual(results(sort='updated'),ids[:10])
            self.assertEqual(results(sort='created'),ids[::-1][:10])
            self.assertEqual(results(sort='viewed'),(ids[7::-1]+ids[:7:-1])[:10])
            self.assertEqual(results(sort='updated',favorite='1'),ids[::2])
            with self.assertRaises(ValueError):results(sort='invalid')
            def trash_during_query(config,inputs,**kwargs):
                self.archive.trash_item(ids[0],self.archive.get(ids[0])['updated'])
                return vectors(config,inputs,**kwargs)
            with patch('secretary.semantic.embed',side_effect=trash_during_query):
                self.assertEqual(results(sort='updated',favorite='1'),ids[2::2])

    def test_backfill_existing_summary_and_reject_stale_summary_vector(self):
        from secretary.library import meaning
        ident,_=self.archive.add('Guide','Cold weather')
        self.archive.update(ident,summary='battery life')
        # Simulate upgrading an archive with pre-existing items and no summary index.
        with self.archive.db() as db:
            db.execute('DELETE FROM semantic_pending')
            db.execute('DROP TABLE semantic_summaries')
            db.execute("DELETE FROM settings WHERE key='semantic_summary_backfill_v1'")
        Archive(self.temp.name,recover=False)
        def edit_summary(config,inputs,**kw):
            self.archive.update(ident,summary='astronomy')
            return vectors(config,inputs)
        with patch('secretary.semantic.embed',side_effect=edit_summary):self.index.build_batch()
        with patch('secretary.semantic.embed',side_effect=vectors):
            self.index.build_batch()
            self.assertEqual(meaning(self.index,'省电')['items'],[])

    def test_interrupted_summary_index_setup_retries_existing_items(self):
        ident,_=self.archive.add('Manual','night sky')
        self.archive.update(ident,summary='battery life')
        with self.archive.db() as db:
            db.execute('DELETE FROM semantic_pending')
            db.execute('DROP TABLE semantic_summaries')
            db.execute("DELETE FROM settings WHERE key='semantic_summary_backfill_v1'")
        def interrupt(action,name,field,database,trigger):
            if action==sqlite3.SQLITE_INSERT and name=='semantic_pending' and trigger is None:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        with self.assertRaises(sqlite3.DatabaseError),self.archive.db() as db:
            db.set_authorizer(interrupt)
            semantic.initialize(db)
        reopened=Archive(self.temp.name,recover=False)
        with reopened.db() as db:
            self.assertIsNotNone(db.execute('SELECT 1 FROM semantic_pending WHERE item_id=?',(ident,)).fetchone())

    def test_worker_drains_empty_summary_batches_before_later_searchable_summary(self):
        ids=[self.archive.add(f'Memo {n}',f'ordinary passage {n}')[0] for n in range(65)]
        with patch('secretary.semantic.embed',side_effect=vectors):
            while self.index.build_batch():pass
            for ident in ids[:-1]:self.archive.update(ident,summary='')
            self.archive.update(ids[-1],summary='battery life')
            self.assertEqual(self.index.status()['pending'],65)
            self.index.thread=threading.Thread(target=self.index._worker)
            self.index.thread.start()
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                status=self.index.status()
                if not status['pending'] and status['indexed']==66:break
                time.sleep(.02)
            self.assertEqual((status['pending'],status['indexed'],status['total']),(0,66,66))
            from secretary.library import meaning
            self.assertEqual(meaning(self.index,'省电')['items'][0]['id'],ids[-1])

    def test_previous_model_failure_after_disable_does_not_override_status(self):
        self.archive.add('Manual','battery life')
        entered=threading.Event()
        release=threading.Event()
        def offline(*args,**kwargs):
            entered.set()
            release.wait(5)
            raise RuntimeError('old service offline')
        with patch('secretary.semantic.embed',side_effect=offline):
            worker=threading.Thread(target=self.index._worker)
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.index.save(dict(semantic.DEFAULT,enabled=False))
                self.index.stop.set()
                release.set()
                self.index.wake.set()
                worker.join(5)
                self.assertFalse(worker.is_alive())
                self.assertEqual(self.index.status()['error'],'')
            finally:
                self.index.stop.set();release.set();self.index.wake.set();worker.join(5)

    def test_incremental_edit_trash_restore_and_delete(self):
        item,_=self.archive.add('Battery','battery life')
        with patch('secretary.semantic.embed',side_effect=vectors):
            self.index.build_batch();self.assertEqual(self.index.status()['indexed'],1)
            self.archive.update(item,text='Galaxy astronomy')
            self.assertEqual(self.index.status()['indexed'],0)
            self.index.build_batch();self.assertEqual(self.index.search(['省电']),[])
            self.archive.trash_item(item,self.archive.get(item)['updated'])
            self.assertEqual(self.index.status()['indexed'],0)
            self.assertEqual(self.index.search(['Galaxy']),[])
            self.archive.restore_item(item)
            self.index.build_batch();self.assertEqual(self.index.status()['indexed'],1)
            self.archive.update(item,title='Renamed')
            self.assertEqual(self.index.status()['indexed'],0)
            self.index.build_batch()
            self.archive.delete(item,self.archive.get(item)['updated'])
            with self.archive.db() as db:self.assertEqual(db.execute('SELECT count(*) FROM semantic_vectors').fetchone()[0],0)

    def test_query_failure_from_replaced_model_is_discarded(self):
        self.archive.add('Guide','battery life')
        with patch('secretary.semantic.embed',side_effect=vectors):self.index.build_batch()
        def switch(*args,**kwargs):
            self.index.save(dict(semantic.DEFAULT,enabled=True,model='replacement'))
            raise RuntimeError('old model timeout')
        with patch('secretary.semantic.embed',side_effect=switch):
            self.assertEqual(self.index.search(['省电']),[])

    def test_existing_library_reopens_with_cache(self):
        self.archive.add('Battery','battery')
        with patch('secretary.semantic.embed',side_effect=vectors):self.index.build_batch()
        reopened=Archive(self.temp.name,recover=False)
        self.assertEqual(self.index.status()['indexed'],1)
        with reopened.db() as db:self.assertEqual(db.execute('SELECT count(*) FROM semantic_vectors').fetchone()[0],1)

    def test_edits_or_rebuild_during_embedding_do_not_commit_stale_vectors(self):
        item,_=self.archive.add('Battery','battery')
        def mutate(config,inputs,**kwargs):
            self.archive.update(item,text='Changed astronomy')
            return vectors(config,inputs)
        with patch('secretary.semantic.embed',side_effect=mutate):self.assertEqual(self.index.build_batch(),0)
        def rebuild(config,inputs,**kwargs):
            self.index.save(config,rebuild=True)
            return vectors(config,inputs)
        with patch('secretary.semantic.embed',side_effect=rebuild):self.assertEqual(self.index.build_batch(),0)
        self.assertEqual(self.index.status()['indexed'],0)

    def test_switching_models_invalidates_cache_and_off_switch_preserves_it(self):
        self.archive.add('Battery','battery')
        with patch('secretary.semantic.embed',side_effect=vectors):self.index.build_batch()
        self.index.save(dict(semantic.DEFAULT,enabled=False))
        with patch('secretary.semantic.embed') as embed:
            self.assertEqual(self.index.search(['省电']),[]);embed.assert_not_called()
        self.assertEqual(self.index.status()['indexed'],1)
        self.index.save(dict(semantic.DEFAULT,enabled=True,model='other-embedding'))
        self.assertEqual(self.index.status()['indexed'],0)

    def test_local_service_failure_keeps_keyword_results_with_notice(self):
        item,_=self.archive.add('Battery','battery')
        with patch('secretary.semantic.embed',side_effect=vectors):self.index.build_batch()
        notice=[]
        with patch('secretary.semantic.embed',side_effect=RuntimeError('offline')):
            hits=knowledge_chat.retrieve(self.archive,['battery'],semantic=self.index,notice=notice)
        self.assertEqual(hits[0]['item_id'],item)
        self.assertIn('关键词',notice[0])

    def test_dimension_change_does_not_silently_mix_vectors(self):
        self.archive.add('Battery','battery')
        with patch('secretary.semantic.embed',return_value=[[1.,0.,0.]]):self.index.build_batch()
        with patch('secretary.semantic.embed',return_value=[[1.,0.]]):
            with self.assertRaisesRegex(ValueError,'重建'):self.index.search(['省电'])

    def test_loopback_only_and_vector_validation(self):
        for url in ('https://example.com','http://192.168.1.1','http://127.0.0.1@evil.test','http://localhost/path','http://localhost:0','file:///tmp/a'):
            with self.assertRaises(ValueError):semantic.normalize(dict(semantic.DEFAULT,base_url=url))
        self.assertEqual(semantic.normalize(dict(semantic.DEFAULT,base_url='http://localhost:11434'))['base_url'],'http://127.0.0.1:11434')
        for vector in ([],[0.,0.],[float('nan')],[float('inf')],[True],['1'],[10**400]):
            with self.assertRaises(ValueError):semantic.unit(vector)
        self.assertEqual(semantic.unit([3.,4.]),[.6,.8])

    def test_extreme_finite_vectors_have_unit_length(self):
        for magnitude in (5e-324,1.7e308):
            with self.subTest(magnitude=magnitude):
                vector=semantic.unit([magnitude,-magnitude])
                self.assertAlmostEqual(math.hypot(*vector),1)
                self.assertEqual(vector[0],-vector[1])

    def test_restore_enabled_backup_restarts_indexing(self):
        with tempfile.TemporaryDirectory() as root, patch('secretary.semantic.embed',side_effect=vectors):
            service=Service(root)
            try:
                ident,_=service.archive.add('Guide','battery life')
                with patch.object(service.semantic,'start'):
                    service.semantic.save(dict(semantic.DEFAULT,enabled=True))
                    backup=service.backups.create()
                    service.semantic.save(semantic.DEFAULT)
                self.assertIsNone(service.semantic.thread)
                service.backups.restore(backup['id'])
                self.assertIsNotNone(service.semantic.thread)
                deadline=time.monotonic()+5
                while not service.semantic.status()['indexed'] and time.monotonic()<deadline:
                    time.sleep(.02)
                self.assertEqual(service.semantic.search(['如何省电'])[0]['item_id'],ident)
            finally:
                service.close()

    def test_embedding_protocol_validates_response_and_disables_truncation(self):
        with patch('secretary.semantic.urllib.request.build_opener') as builder:
            response=builder.return_value.open.return_value.__enter__.return_value
            response.read.return_value=json.dumps({'embeddings':[[3.,4.]]}).encode()
            self.assertEqual(semantic.embed(semantic.DEFAULT,['sample']),[[.6,.8]])
            request=builder.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,'http://127.0.0.1:11434/api/embed')
            self.assertEqual(json.loads(request.data),dict(model='bge-m3',input=['sample'],truncate=False))
            for invalid in ({'embeddings':[]},{'embeddings':[[0.,0.]]},{'embeddings':[[float('nan')]]},{'embeddings':'bad'}):
                response.read.return_value=json.dumps(invalid).encode()
                with self.assertRaises(ValueError):semantic.embed(semantic.DEFAULT,['sample'])

    def test_context_overflow_preserves_order_and_both_ends(self):
        accepted=[]
        def respond(req,timeout):
            body=json.loads(req.data)
            self.assertFalse(body['truncate'])
            batch=body['input']
            if any(len(part)>3 for part in batch):
                raise HTTPError(req.full_url,400,'Bad Request',{},io.BytesIO(b'{"error":"input length exceeds the context length"}'))
            accepted.extend(batch)
            vectors=[[part.count('a'),part.count('b')] for part in batch]
            return io.BytesIO(json.dumps({'embeddings':vectors}).encode())
        with patch('secretary.semantic.urllib.request.build_opener') as builder:
            builder.return_value.open.side_effect=respond
            first,middle,last=semantic.embed(semantic.DEFAULT,['a','aaaabbbb','b'])
        self.assertEqual(accepted,['a','aa','aa','bb','bb','b'])
        self.assertEqual(first,[1.,0.])
        self.assertEqual(last,[0.,1.])
        self.assertAlmostEqual(middle[0],2**-.5)
        self.assertAlmostEqual(middle[1],2**-.5)

    def test_model_configuration_errors_do_not_split_the_request(self):
        with patch('secretary.semantic.urllib.request.build_opener') as builder:
            sender=builder.return_value.open
            sender.side_effect=HTTPError('http://localhost',404,'Not Found',{},io.BytesIO(b'model not found'))
            with self.assertRaisesRegex(RuntimeError,'404'):
                semantic.embed(semantic.DEFAULT,['a','b'])
            sender.assert_called_once()

    def test_source_page_metadata_survives_vector_retrieval(self):
        item,_=self.archive.add('Pages','astronomy')
        origin={'name':'guide.pdf','page':7,'attachment_id':'fixture'}
        with self.archive.db() as db:db.execute('INSERT INTO chunks(item_id,position,text,origin) VALUES (?,?,?,?)',(item,-1,'battery life',json.dumps(origin)))
        with patch('secretary.semantic.embed',side_effect=vectors):
            self.index.build_batch();hits=self.index.search(['省电'])
        self.assertEqual(hits[0]['origin'],origin)

    def test_semantic_only_company_match_still_requires_answer_model_confirmation(self):
        self.index.close()
        with patch.object(semantic.SemanticIndex,'start'):service=Service(self.temp.name)
        try:
            service.archive.configure('codex',False);service.archive.set_company_mode(True)
            item,_=service.archive.add('Private report','battery life')
            company_ai.mark(service.archive,item)
            with patch.object(service.semantic,'start'),patch('secretary.semantic.embed',side_effect=vectors):
                service.semantic.build_batch()
                with patch('secretary.ai.run',return_value='{"queries":["省电"]}') as model:
                    with self.assertRaises(company_ai.ApprovalRequired):service.ask_library('如何省电')
                    self.assertEqual(model.call_count,1)
        finally:service.close()


if __name__=='__main__':unittest.main()
