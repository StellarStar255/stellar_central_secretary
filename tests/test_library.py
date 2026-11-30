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
 def test_search_does_not_invent_related_keywords(self):
  for title,body,query_words in [('停车指南','续费流程','缴费 停车'),('相机指南','镜头保养','清洁 相机'),('花园手册','幼苗栽培','育种 花园')]:
   ident,_=self.archive.add(title,body)
   self.assertEqual(query(self.archive,q=query_words)['total'],0)
   item,=query(self.archive,q=query_words.split()[1])['items']
   self.assertEqual(item['id'],ident)

 def test_source_opens_the_page_containing_the_keyword(self):
  ident,_=self.archive.add('停车月卡','资料',filename='指南.pdf',data=b'fixture')
  digest=self.archive.get(ident)['digest']
  pages={str(n):{'text':'进出须知','method':'text'} for n in range(1,6)}
  pages['5']['text']='详情'*200+'到期可办理续费'
  self.archive.update(ident,pdf_reads={'original:original':{'name':'指南.pdf','digest':digest,'total':5,'pages':pages}})
  item,=query(self.archive,q='续费 停车')['items']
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
