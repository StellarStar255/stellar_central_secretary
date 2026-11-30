import tempfile,unittest
from secretary.core import Archive
from secretary.library import query

class LibraryTests(unittest.TestCase):
 def setUp(self):self.temp=tempfile.TemporaryDirectory();self.archive=Archive(self.temp.name)
 def tearDown(self):self.temp.cleanup()
 def test_title_priority_and_body_context_keep_all_keyword_matching(self):
  title,_=self.archive.add('Robot camera problem','Unique older original')
  body,_=self.archive.add('Other material','x'*180+' robot camera detected at work '+'y'*180)
  self.archive.add('Camera only','Unique unrelated body')
  result=query(self.archive,q='camera robot')
  self.assertEqual([item['id'] for item in result['items']],[title,body])
  self.assertIn('robot camera',result['items'][1]['search_snippet'])
  self.assertLess(len(result['items'][1]['search_snippet']),245)
 def test_payment_alias_fallback_requires_context_and_respects_exact_hits(self):
  guide,_=self.archive.add('捷停车操作流程','月卡办理说明')
  self.archive.update(guide,summary='可在我的月卡中续费')
  self.archive.add('手机月卡','手机账单需及时续费')
  self.archive.add('停车位置','地库入口在东侧')
  for keywords in ('缴费 停车','停车 缴费'):
   result=query(self.archive,q=keywords)
   self.assertEqual([item['id'] for item in result['items']],[guide])
   self.assertIn('我的月卡中续费',result['items'][0]['search_snippet'])
   self.assertIn('续费',result['items'][0]['matched_aliases'])
  self.assertEqual(query(self.archive,q='缴费')['total'],0)
  literal,_=self.archive.add('停车缴费','停车场收费说明')
  self.assertEqual([item['id'] for item in query(self.archive,q='停车 缴费')['items']],[literal])
  self.assertEqual(query(self.archive,q='停车 缴费',offset=1)['items'],[])
  self.archive.update(guide,state='ready')
  self.assertEqual(query(self.archive,q='缴费 捷停车',state='ready')['items'][0]['id'],guide)
 def test_fallback_explains_metadata_only_matches(self):
  for field in ('title','filename','tags','category','user_context','url'):
   with self.subTest(field=field):
    context='停车场'+field
    ident,_=self.archive.add(context,'使用说明 '+context)
    with self.archive.db() as db:
     db.execute(f'UPDATE items SET {field}=? WHERE id=?',('["月卡续费"]' if field=='tags' else '月卡续费',ident))
    item,=query(self.archive,q=context+' 交费')['items']
    self.assertEqual(item['id'],ident)
    self.assertIn('续费',item['matched_aliases'])
    self.assertIn('月卡续费',item['search_snippet'])

 def test_fallback_needs_an_independent_context_keyword(self):
  self.archive.add('订阅','到期可以续费')
  for keywords in ('缴费 交费','缴费 续费','付款 交费','缴费 缴费'):
   self.assertEqual(query(self.archive,q=keywords)['total'],0,keywords)
  self.assertEqual(query(self.archive,q='订阅 缴费')['total'],1)

 def test_fallback_ranks_title_before_body_across_pages(self):
  guide,_=self.archive.add('停车月卡续费','操作指南')
  newer,_=self.archive.add('停车位置','文末提到付款')
  for q in ('停车 缴费','缴费 停车'):
   self.assertEqual(query(self.archive,q=q,limit=1)['items'][0]['id'],guide)
   self.assertEqual(query(self.archive,q=q,limit=1,offset=1)['items'][0]['id'],newer)
   self.assertEqual(query(self.archive,q=q,sort='created')['items'][0]['id'],newer)

 def test_fallback_source_opens_the_page_containing_the_alias(self):
  ident,_=self.archive.add('停车月卡','资料',filename='指南.pdf',data=b'fixture')
  digest=self.archive.get(ident)['digest']
  pages={str(n):{'text':'进出须知','method':'text'} for n in range(1,6)}
  pages['5']['text']='详情'*200+'到期可办理续费'
  self.archive.update(ident,pdf_reads={'original:original':{'name':'指南.pdf','digest':digest,'total':5,'pages':pages}})
  item,=query(self.archive,q='缴费 停车')['items']
  self.assertEqual([hit['origin']['page'] for hit in item['source_matches']],[5])
  self.assertIn('续费',item['source_matches'][0]['text'])

 def test_exact_excerpt_uses_positions_in_the_original_text(self):
  self.archive.add('说明','ß'*180+'停车位置'+'x'*300)
  item,=query(self.archive,q='停车')['items']
  self.assertIn('停车位置',item['search_snippet'])

 def test_viewed_order_does_not_change_content_revision(self):
  first,_=self.archive.add('One','First unique material');second,_=self.archive.add('Two','Second unique material')
  revision=self.archive.get(first)['updated'];self.archive.mark_viewed(first)
  self.assertEqual(query(self.archive,sort='viewed')['items'][0]['id'],first)
  self.assertEqual(self.archive.get(first)['updated'],revision)
  self.archive.mark_viewed(second);self.assertEqual(query(self.archive,sort='viewed')['items'][0]['id'],second)
 def test_filters_pagination_and_validation(self):
  ids=[self.archive.add('Record '+str(i),'Unique body '+str(i))[0] for i in range(105)]
  page=query(self.archive,offset=100);self.assertEqual(page['total'],105);self.assertEqual(len(page['items']),5)
  self.archive.update(ids[0],state='error');self.assertEqual(query(self.archive,state='error')['items'][0]['id'],ids[0])
  self.assertEqual(query(self.archive,state='active',active_ids=[ids[1]])['total'],1)
  with self.archive.db() as db:db.execute("UPDATE items SET created='2000-01-01T00:00:00+00:00' WHERE id=?",(ids[0],))
  self.assertEqual(query(self.archive,days='7')['total'],104)
  for args in ({'sort':'invalid'},{'days':'-1'},{'limit':101},{'offset':-1}):
   with self.assertRaises(ValueError):query(self.archive,**args)
