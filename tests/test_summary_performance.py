import base64,json,tempfile,threading,time,unittest
from unittest.mock import patch
from secretary import ai
from secretary.server import Service
from secretary.summary_jobs import SummaryJobs

def wait(check):
    deadline=time.monotonic()+4
    while time.monotonic()<deadline:
        if check():return
        time.sleep(.01)
    raise AssertionError('Timed out waiting for synthetic model work')

class SummaryPerformanceTest(unittest.TestCase):
    def test_parallel_parts_preserve_order_context_and_visible_progress(self):
        from secretary import mobile_privacy
        jobs=SummaryJobs()
        release=threading.Event()
        consent=object()
        finished=[]
        def model(prompt,*args,**kwargs):
            self.assertIs(mobile_privacy.active.get(),consent)
            self.assertIs(ai._job_cancel.get(),jobs.jobs['book']['cancel'])
            ai.report('waiting_model')
            if 'original_title' in prompt:
                self.assertEqual(jobs.snapshot('book')['segments_done'],5)
                self.assertEqual(json.loads(prompt.split('\n')[-1])['source'],'A\n\nB\n\nC\n\nD\n\nE')
                return '{"summary":"Complete"}'
            part=json.loads(prompt.split('\n')[-1])[0]
            if part=='A':self.assertTrue(release.wait(4))
            if part=='B':
                self.assertEqual(jobs.snapshot('book')['segments_total'],5)
                self.assertEqual(jobs.snapshot('book')['segments_done'],0)
            if part=='C':
                self.assertEqual(jobs.snapshot('book')['segments_done'],1)
                self.assertEqual(jobs.snapshot('book')['stage'],'waiting_model')
                release.set()
            finished.append(part)
            ai.report('processing_result')
            return part
        token=mobile_privacy.active.set(consent)
        try:
            with jobs.session('book'),patch.object(ai,'run',side_effect=model):
                ai.summarize(''.join(c*24000 for c in 'ABCDE'),'book','codex')
        finally:mobile_privacy.active.reset(token)
        self.assertEqual(finished[0],'B')
        self.assertEqual(jobs.snapshot('book')['stage'],'done')

    def test_parallel_stop_and_failure_do_not_merge_or_start_later_parts(self):
        for stop in (True,False):
            jobs=SummaryJobs()
            barrier=threading.Barrier(2,timeout=3)
            def model(prompt,*args,**kwargs):
                barrier.wait()
                if '1/5' in prompt:
                    if stop:ai.cancel_job(jobs.cancel('book'))
                    else:raise ValueError('failed part')
                if stop:
                    self.assertTrue(ai._job_cancel.get().wait(2))
                    ai.check_cancelled()
                self.assertTrue(ai._segment_abort.get().wait(2))
                raise ai.ModelCancelledError('aborted sibling')
            with self.subTest(stop=stop),patch.object(ai,'run',side_effect=model) as run:
                with self.assertRaises(ai.ModelCancelledError if stop else ValueError),jobs.session('book'):
                    ai.summarize('a'*120000,'book','codex')
                self.assertEqual(run.call_count,2)
                self.assertEqual(jobs.snapshot('book')['stage'],'stopped' if stop else 'error')

    def test_other_backends_keep_serial_calls_and_segment_counts(self):
        stages=[]
        with patch.object(ai,'run',side_effect=['first','second','{"summary":"Complete"}']),ai.progress(stages.append):
            ai.summarize('x'*25000,'book',{'model':'local'})
        self.assertEqual(stages,[(0,2),(1,2),(2,2)])

    def test_short_prompts_are_bounded_and_long_text_keeps_hierarchical_coverage(self):
        value={'title':'Synthetic','summary':'Summary','category':'Test','tags':[]}
        with patch.object(ai,'run',return_value=json.dumps(value)) as model:
            ai.summarize('tar -czf samples.tar.gz samples/','Commands','codex')
            self.assertIn('最多120字',model.call_args.args[0]);self.assertEqual(model.call_count,1)
            model.reset_mock();ai.summarize('x'*25000,'Long source','codex')
            self.assertEqual(model.call_count,3)
        self.assertIn('100到200',ai.summary_instruction('x'*2000))
        self.assertIn('200到500',ai.summary_instruction('image description',images=True))

    def test_timeout_recovery_splits_only_failed_request_and_preserves_coverage(self):
        output=json.dumps({'summary':'Recovered summary','tags':[]})
        source='FIRST HALF '+('a'*11000)+'SECOND HALF '+('b'*11000)+'END'
        stages=[]
        with patch.object(ai,'run',side_effect=[ai.ModelTimeoutError('deadline'),'first facts','second facts',output]) as model,ai.progress(stages.append):
            result=ai.summarize(source,'PDF','codex')
        self.assertEqual(result['summary'],'Recovered summary')
        self.assertEqual(model.call_count,4)
        calls=model.call_args_list
        self.assertIn('FIRST HALF',calls[1].args[0]);self.assertIn('END',calls[2].args[0])
        self.assertIn('first facts',calls[3].args[0]);self.assertIn('second facts',calls[3].args[0])
        self.assertIn('retrying_model',stages)
        self.assertTrue(all(call.kwargs['reasoning_effort']=='low' for call in calls))
        self.assertTrue(all(0<call.kwargs['timeout']<=90 for call in calls[1:]))

    def test_timeout_recovery_keeps_previously_completed_segments(self):
        output=json.dumps({'summary':'All parts','tags':[]})
        def respond(prompt,*args,**kwargs):
            if 'original_title' in prompt:return output
            if '1/2' in prompt:return 'completed first part'
            if kwargs['timeout']==240:raise ai.ModelTimeoutError('deadline')
            return 'last part facts'
        with patch.object(ai,'run',side_effect=respond) as model:
            ai.summarize('a'*24000+'TAIL'*200,'PDF','codex')
        self.assertEqual(model.call_count,4)
        self.assertIn('completed first part',model.call_args.args[0])
        self.assertIn('last part facts',model.call_args.args[0])

    def test_recovery_does_not_retry_auth_format_stop_or_repeated_timeout(self):
        for error in (RuntimeError('login failed'),RuntimeError('任务已停止'),ValueError('invalid result')):
            with self.subTest(error=error),patch.object(ai,'run',side_effect=error) as model:
                with self.assertRaises(type(error)):ai.summarize('text'*2000,'PDF','codex')
                self.assertEqual(model.call_count,1)
        with patch.object(ai,'run',side_effect=ai.ModelTimeoutError('deadline')) as model:
            with self.assertRaises(ai.ModelTimeoutError):ai.summarize('text'*2000,'PDF','codex')
            self.assertEqual(model.call_count,2)
        with patch.object(ai,'run',side_effect=['not JSON']) as model:
            with self.assertRaises(ValueError):ai.summarize('text','PDF','codex')
            self.assertEqual(model.call_count,1)

    def test_stopping_during_timeout_prevents_recovery_model_call(self):
        def stop(*args,**kwargs):
            ai.cancel_all()
            raise ai.ModelTimeoutError('deadline')
        with patch.object(ai,'run',side_effect=stop) as model:
            with self.assertRaisesRegex(RuntimeError,'停止'):ai.summarize('text'*2000,'PDF','codex')
            self.assertEqual(model.call_count,1)

    def test_recovery_budget_expires_without_launching_another_request(self):
        with patch.object(ai,'run',side_effect=ai.ModelTimeoutError('deadline')) as model,patch.object(ai.time,'monotonic',side_effect=[0,241]):
            with self.assertRaisesRegex(ai.ModelTimeoutError,'分段重试仍超时'):ai.summarize('text'*2000,'PDF','codex')
            self.assertEqual(model.call_count,1)

    def test_short_job_runs_while_both_long_executor_workers_are_occupied(self):
        with tempfile.TemporaryDirectory() as root:
            service=Service(root);release=threading.Event();long_started=threading.Event();short_done=threading.Event()
            active=[0,0];guard=threading.Lock()
            def summarize(item,*args,**kwargs):
                with guard:active[0]+=1;active[1]=max(active)
                try:
                    if len(item['text'])>4000:
                        long_started.set();self.assertTrue(release.wait(4))
                    else:short_done.set()
                    ai.report('waiting_model')
                    return {'summary':'Synthetic summary','state':'ready','error':''}
                finally:
                    with guard:active[0]-=1
            try:
                with patch.object(ai,'summary_fields',side_effect=summarize):
                    first,_=service.archive.add('Long first','a'*5000);second,_=service.archive.add('Long second','b'*5000);short,_=service.archive.add('Short','tar -czf samples.tar.gz samples/')
                    service.queue(first,force=True);self.assertTrue(long_started.wait(2));service.queue(second,force=True);service.queue(short,force=True)
                    self.assertTrue(short_done.wait(2),'A long archive must not block the short lane')
                    wait(lambda:service.archive.get(short)['state']=='ready')
                    self.assertLessEqual(active[1],2)
                    progress=service.item_detail(short)['summary_progress'];self.assertEqual(progress['stage'],'done');self.assertFalse(progress['active']);self.assertEqual(progress['lane'],'short')
                    self.assertEqual(service.summary_jobs.snapshot(second)['stage'],'queued')
                    release.set();wait(lambda:not service.runtime()['processing'])
                    self.assertEqual(service.archive.get(second)['state'],'ready')
            finally:release.set();service.close()

    def test_archive_only_never_invokes_models_fetches_or_browser_and_stays_saved(self):
        with tempfile.TemporaryDirectory() as root:
            service=Service(root);service.archive.configure('codex',True)
            try:
                with patch.object(service,'queue') as queue,patch.object(service,'start_capture') as capture,patch('secretary.server.fetch_page') as fetch,patch.object(service,'read_group_links') as group:
                    note=service.ingest({'text':'tar -czf samples.tar.gz samples/','archive_only':True})['item']
                    file=service.ingest({'filename':'commands.txt','data':base64.b64encode(b'echo synthetic').decode(),'archive_only':True})['item']
                    link=service.ingest({'url':'https://example.invalid/private','archive_only':True})['item']
                    bundle=service.ingest({'text':'Related synthetic sources','attachments':[],'links':['https://example.invalid/a','https://example.invalid/b'],'archive_only':True})['item']
                    self.assertEqual(note['state'],'saved');self.assertEqual(file['state'],'saved');self.assertEqual(bundle['state'],'saved');self.assertEqual(link['state'],'needs_content')
                    for call in (queue,capture,fetch,group):call.assert_not_called()
                self.assertTrue(service.archive.retrieve('tar samples'))
                # Pending-only startup recovery will not schedule intentionally saved records.
                self.assertFalse(any(item['state']=='pending' for item in service.archive.list()))
                with patch.object(ai,'summary_fields',return_value={'summary':'Generated on request','state':'ready'}):
                    service.queue(note['id'],force=True)
                    with service.lock:future=service.summary_futures.get(note['id'])
                    if future:future.result(timeout=5)
                    self.assertEqual(service.archive.get(note['id'])['state'],'ready')
            finally:service.close()

    def test_stage_timing_is_content_free_and_close_releases_waiters(self):
        jobs=SummaryJobs();jobs.enqueue('one',30,True)
        with jobs.session('one',short=True):
            ai.report('waiting_model');self.assertEqual(jobs.snapshot('one')['stage'],'waiting_model')
        value=jobs.snapshot('one');self.assertEqual(value['stage'],'done');self.assertGreaterEqual(value['elapsed_seconds'],value['model_seconds']);self.assertNotIn('text',value)
        jobs.close()
        with self.assertRaisesRegex(RuntimeError,'停止'):
            with jobs.session('stopped'):pass
        self.assertEqual(jobs.snapshot('stopped')['stage'],'stopped')
