"""Real-browser library checks with isolated synthetic material and no model calls."""
import io,json,os,re,sys,tempfile,threading
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from secretary.local_http import LocalHTTPServer
from secretary.server import Service,handler
from unittest.mock import patch
from secretary import ai
from playwright.sync_api import sync_playwright,expect

class LibraryTestServer(LocalHTTPServer):
 request_queue_size=32

with tempfile.TemporaryDirectory() as folder:
 service=Service(folder);service.archive.configure('codex',False)
 server=LibraryTestServer(('127.0.0.1',0),handler(service));threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
 table='| 实际场景 | 求解器在做什么 |\n| --- | --- |\n| **工厂排产** | '+'在指定机器上按顺序生产。'*16+' |'
 markdown='## 实际应用\n有。最直接的应用是：**把约束交给求解器。** 这些工具今天就能用。\n\n- [文档](https://example.org/)\n\n> 引用\n\n~~~text\n**原样代码**\n~~~'
 archive_text='Original robot camera details\n\n'+markdown+'\n\n'+table
 linked,_=service.archive.add('Robot camera source',archive_text,url=base+'/tutorial?lang=en#fixture')
 service.archive.update(linked,summary='【网页已加载内容归档】 仅包含已加载内容。\n\nUseful robot camera overview.',tags=['网页片段'],state='ready')
 created_fixture='2025-01-02T03:04:05+00:00';updated_fixture='2026-02-03T04:05:06+00:00'
 with service.archive.db() as db:db.execute('UPDATE items SET created=?,updated=? WHERE id=?',(created_fixture,updated_fixture,linked))
 for index in range(105):
  item,_=service.archive.add('Other record '+str(index),'Unique robot camera reference '+str(index))
  if index==2:service.archive.update(item,category='Optics lab',tags=['Calibration'])
  if index in (0,1):service.archive.update(item,category='Workshop cameras',tags=['Calibration' if index==0 else 'Calibration guide'])
 trashed,_=service.archive.add('Discarded topic example','Discarded workshop reference')
 service.archive.update(trashed,category='Discarded topic')
 service.archive.trash_item(trashed,service.archive.get(trashed)['updated'])
 try:
  def fake_summary(item,*args,**kwargs):
   if item['title']=='Cancellable fixture':
    ai.report('waiting_model')
    for _ in range(250):
     ai.check_cancelled();threading.Event().wait(.02)
   return {'summary':'Synthetic retry result','state':'ready','error':''}
  with sync_playwright() as pw,patch.object(ai,'summary_fields',side_effect=fake_summary):
   browser=pw.chromium.launch(executable_path=os.environ.get('CHROME_PATH') or ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform=='darwin' else None),headless=True)
   try:
    context=browser.new_context(viewport={'width':1440,'height':1000},timezone_id='Asia/Shanghai')
    page=context.new_page()
    errors=[];request_failures=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    page.on('requestfailed',lambda request:request_failures.append((request.url,request.failure)))
    page.goto(base);expect(page.locator('#count')).to_have_text('106');page.locator('#library-open').click()
    page.locator('#library-view-map').click()
    expect(page.locator('#topic-map-total')).to_have_text('106 份资料')
    area=page.locator('.map-domain-button').first
    assert area.evaluate('node=>{node.click();return node.ariaExpanded==="true"}')
    area.click()
    page.locator('.map-focus').first.click()
    expect(page.locator('.map-domain')).to_have_count(1)
    page.locator('#map-back').click()
    expect(page.locator('.map-focus').first).to_be_visible()
    page.locator('#map-mini-toggle').click()
    expect(page.locator('#map-mini')).to_be_visible()
    for enabled in (True,False):
     page.reload()
     expect(page.locator('#count')).to_have_text('106')
     page.locator('#library-open').click()
     page.locator('#library-view-map').click()
     expect(page.locator('#topic-map-total')).to_have_text('106 份资料')
     expect(page.locator('#map-mini-toggle')).to_have_attribute('aria-pressed',str(enabled).lower())
     if enabled:
      expect(page.locator('#map-mini')).to_be_visible()
      page.locator('#map-mini-toggle').click()
     expect(page.locator('#map-mini')).to_be_hidden()
    # Some input methods finish composition without another input event.
    page.locator('#map-search').evaluate("""field=>{
     field.dispatchEvent(new CompositionEvent('compositionstart'));
     field.value='Other record';
     field.dispatchEvent(new InputEvent('input',{isComposing:true}));
     field.dispatchEvent(new CompositionEvent('compositionend'));
    }""")
    expect(page.locator('#map-hit-count')).to_have_text('1 / 105')
    expect(page.locator('.topic-map-item')).to_have_count(60)
    page.locator('#map-search').press('ArrowUp')
    expect(page.locator('#map-hit-count')).to_have_text('105 / 105')
    expect(page.locator('.topic-map-item')).to_have_count(45)
    page.locator('#map-search').press('ArrowDown')
    expect(page.locator('#map-hit-count')).to_have_text('1 / 105')
    page.locator('#map-page-next').click()
    expect(page.locator('#map-hit-count')).to_have_text('61 / 105')
    # Focus and navigate, then restore the exact original hit and page.
    page.locator('#map-next').click()
    current=page.locator('.map-current').get_attribute('data-map-item')
    page.locator('.map-current').locator('xpath=ancestor::section[1]').locator('.map-focus').click()
    expect(page.locator('.map-focus')).to_have_count(0)
    page.locator('#map-next').click()
    page.locator('#map-back').click()
    expect(page.locator('#map-hit-count')).to_have_text('62 / 105')
    expect(page.locator('.map-current')).to_have_attribute('data-map-item',current)
    page.locator('.map-current').click()
    expect(page.locator('#preview-title')).to_be_visible()
    page.locator('#map-page-prev').click()
    page.locator('#map-page-next').click()
    expect(page.locator('.topic-map-item.selected')).to_have_attribute('data-map-item',current)
    page.locator('#preview-close').click()
    visible=page.locator('details[open] .topic-map-item').all_text_contents()
    page.locator('#map-export').click()
    with page.expect_download() as download:
     page.locator('#map-pdf').click()
    from pypdf import PdfReader
    exported=[line for sheet in PdfReader(download.value.path()).pages
              for line in sheet.extract_text().splitlines() if line.startswith('Other record ')]
    assert sorted(exported)==sorted(visible) and visible
    page.locator('#map-page-prev').click()
    expect(page.locator('#map-hit-count')).to_have_text('1 / 105')
    page.evaluate("""async()=>{
     const title='陶艺'.repeat(2150)+'End',rows=[];
     const topics=[{name:'Clay',count:1,items:[{title}]}];
     await StellarMapExport.render({total:1,groups:[{name:'Art',count:1,colorIndex:0,topics}]},
      new AbortController().signal,async page=>rows.push(...page.lines));
     if(rows.some(row=>row[2]>775)||rows.filter(row=>row[3]===13).map(row=>row[0]).join('')!==title)
      throw Error('Long title clipped');
    }""")
    # Open export in the same turn as typing so the previous response is still cached.
    page.evaluate("""()=>{
     const field=document.querySelector('#map-search');
     field.value='absent pottery phrase';
     field.dispatchEvent(new Event('input'));
     document.querySelector('#map-export').click();
    }""")
    expect(page.locator('#map-pdf')).to_be_disabled()
    expect(page.locator('#topic-map-total')).to_have_text('0 份资料')
    expect(page.locator('#map-png')).to_be_disabled()
    page.locator('#map-scope').select_option('complete')
    expect(page.locator('#map-pdf')).to_be_enabled()
    page.locator('#map-export-dialog .icon-button').click()
    page.locator('#map-search').fill('Workshop cameras')
    expect(page.locator('#topic-map-total')).to_have_text('2 份资料')
    expect(page.locator('#map-hit-count')).to_have_text('1 / 2')
    expect(page.locator('summary mark')).to_have_count(2)
    page.locator('#map-search').press('ArrowDown')
    expect(page.locator('#map-hit-count')).to_have_text('2 / 2')
    page.locator('#map-next').click()
    expect(page.locator('#map-hit-count')).to_have_text('1 / 2')
    for fmt in ('png','pdf'):
     page.locator('#map-export').click()
     expect(page.locator('#map-scope')).to_have_value('current')
     with page.expect_download() as download:
      page.locator('#map-'+fmt).click()
     path=download.value.path()
     assert download.value.suggested_filename=='Knowledge-map.'+fmt
     if fmt=='png':
      from PIL import Image
      with Image.open(path) as image:assert image.size==(2400,1680)
     else:
      from pypdf import PdfReader
      pdf=PdfReader(path)
      assert len(pdf.pages)==1 and pdf.outline
      assert 'Workshop cameras' in pdf.pages[0].extract_text()
    page.evaluate("""()=>{
      const draw=CanvasRenderingContext2D.prototype.fillText;
      window.exportLabels=[];
      CanvasRenderingContext2D.prototype.fillText=function(text,...args){
       window.exportLabels.push(text);
       return draw.call(this,text,...args);
      };
    }""")
    page.locator('#map-export').click()
    page.locator('#map-scope').select_option('complete')
    with page.expect_download() as download:
     page.locator('#map-pdf').click()
    assert len(PdfReader(download.value.path()).pages)>1
    labels=page.evaluate('window.exportLabels')
    assert all(f'Other record {i}' in labels for i in range(105))
    assert 'Robot camera source' in labels and 'Discarded topic example' not in labels
    expect(page.locator('#topic-map-total')).to_have_text('2 份资料')
    page.locator('#map-back').click()
    expect(page.locator('#topic-map-total')).to_have_text('106 份资料')
    viewport=page.locator('#map-viewport')
    viewport.hover()
    viewport.evaluate("""node=>{
     if(!node.dispatchEvent(new WheelEvent('wheel',{deltaX:20,deltaY:50,cancelable:true})))throw Error('Scroll was blocked');
     const gesture=(type,scale)=>node.dispatchEvent(Object.assign(new Event(type,{cancelable:true}),{scale}));
     gesture('gesturestart',1);
     gesture('gesturechange',1.2);
     gesture('gestureend',1.2);
    }""")
    expect(page.locator('#map-reset')).to_have_text('120%')
    viewport.evaluate("node=>node.dispatchEvent(new WheelEvent('wheel',{deltaY:50,ctrlKey:true,cancelable:true}))")
    expect(page.locator('#map-reset')).to_have_text('110%')
    page.reload()
    page.locator('#library-open').click()
    page.locator('#library-view-map').click()
    expect(page.locator('#map-reset')).to_have_text('110%')
    page.locator('#map-reset').click()
    page.locator('#map-plus').click()
    expect(page.locator('#map-reset')).to_have_text('110%')
    page.locator('#map-reset').click()
    page.locator('#map-full').click()
    expect(page.locator('#library-dialog')).to_have_class('map-full')
    page.keyboard.press('Escape')
    expect(page.locator('#map-full')).to_have_attribute('aria-pressed','false')
    page.locator('#map-review').click()
    expect(page.locator('#topic-map-total')).to_have_text('0 份资料')
    page.locator('#map-period').select_option('365')
    expect(page.locator('#topic-map-total')).to_have_text('105 份资料')
    page.locator('#map-period').select_option('')
    expect(page.locator('#topic-map-total')).to_have_text('106 份资料')
    page.locator('.map-samples button').filter(has_text='Workshop cameras').click()
    expect(page.locator('.topic-map-branch[open]')).to_have_count(1)
    page.locator('.topic-map-branch[open] summary').click()
    page.locator('#topic-map-all').click()
    expect(page.locator('#topic-map-branches summary').get_by_text('未分类')).to_be_visible()
    expect(page.locator('#topic-map-branches').get_by_text('Discarded topic')).to_have_count(0)
    service.archive.delete(trashed,service.archive.get(trashed,include_trashed=True)['updated'])
    branch=page.locator('#topic-map-branches details').filter(has_text='Workshop cameras')
    expect(branch.locator('summary')).to_contain_text('2 份资料')
    branch.locator('summary').focus();page.keyboard.press('Enter')
    branch.locator('select').select_option('学习与教育')
    expect(branch.locator('select')).to_be_enabled()
    expect(page.locator('.map-domain').filter(has_text='Workshop cameras').locator('.map-domain-button')).to_contain_text('学习与教育')
    branch.locator('select').select_option('')
    expect(branch.locator('select')).to_be_enabled()
    branch.get_by_role('button',name='Other record 0',exact=True).click()
    expect(page.locator('#preview-title')).to_have_text('Other record 0')
    expect(page.locator('#related-items')).to_contain_text('Other record 2')
    page.locator('#related-items button').first.click()
    expect(page.locator('#detail-dialog')).to_be_visible()
    page.locator('#detail-dialog .dialog-head button').click()
    page.set_viewport_size({'width':390,'height':700})
    expect(page.locator('#library-view-map')).to_be_visible()
    expect(page.locator('#preview-title')).to_be_visible()
    assert page.locator('#library-dialog').evaluate('node=>node.scrollWidth<=node.clientWidth')
    page.set_viewport_size({'width':1440,'height':1000})
    branch.get_by_role('button',name='Calibration',exact=True).click()
    expect(page.locator('#result-count')).to_have_text('1 份资料')
    expect(page.locator('#items .library-row')).to_contain_text('Other record 0')
    page.locator('#library-tag-filter').select_option('')
    expect(page.locator('#result-count')).to_have_text('2 份资料')
    page.locator('#library-view-map').click()
    branch.get_by_role('button',name='查看主题全部资料').click()
    expect(page.locator('#result-count')).to_have_text('2 份资料')
    page.locator('#library-clear-result-filters').click()
    page.locator('#sort-filter').select_option('')
    expect(page.locator('#result-count')).to_have_text('106 份资料')
    for shortcut in ('Meta+k','Control+k'):
     page.keyboard.press(shortcut);expect(page.locator('#library-dialog')).not_to_be_visible()
     page.keyboard.press(shortcut);expect(page.locator('#library-dialog')).to_be_visible();expect(page.locator('#search')).to_be_focused()
    page.locator('#search').evaluate("node=>node.dispatchEvent(new KeyboardEvent('keydown',{key:'k',metaKey:true,repeat:true,bubbles:true,cancelable:true}))")
    expect(page.locator('#library-dialog')).to_be_visible()
    expect(page.locator('#items .library-row')).to_have_count(100);expect(page.locator('#library-next')).to_be_enabled();page.locator('#library-next').click();expect(page.locator('#items .library-row')).to_have_count(6)
    expect(page.locator('#library-page')).to_have_text('2 / 2')
    page.locator('#search').fill('robot camera');expect(page.locator('#items .library-row').first).to_have_attribute('data-id',linked);expect(page.locator('#items .library-row').first.locator('mark')).to_have_count(4)
    expect(page.locator('#library-page')).to_have_text('1 / 2')
    expect(page.locator('#items .library-row').first.locator('p')).not_to_contain_text('网页已加载');expect(page.locator('#items .library-row').first.locator('.coverage-badge')).to_have_text('部分内容')
    row=page.locator('#items .library-row').first
    with page.expect_popup() as opened:row.dblclick(delay=60)
    popup=opened.value;popup.wait_for_load_state();assert popup.url==base+'/tutorial?lang=en#fixture';popup.close();expect(page.locator('#detail-dialog')).not_to_be_visible()
    row.click();expect(page.locator('#preview-title')).to_have_text('Robot camera source')
    expect(page.locator('#preview-timestamps [data-record-created]')).to_have_text('2025-01-02 11:04:05')
    expect(page.locator('#preview-timestamps [data-record-created]')).to_have_attribute('datetime',created_fixture)
    expect(page.locator('#preview-timestamps [data-record-created]')).to_have_attribute('title','本地时间 · UTC+08:00')
    expect(page.locator('#preview-timestamps [data-record-updated]')).to_have_text('2026-02-03 12:05:06')
    assert 'Invalid Date' not in page.evaluate('()=>StellarLibraryPreview.timestamps({created:"invalid",updated:""})')
    page.screenshot(path='/tmp/stellar-preview-timestamps.png')
    body=page.locator('#preview-text')
    expect(body.locator('p strong')).to_have_text('把约束交给求解器。')
    expect(body.get_by_role('heading',name='实际应用')).to_be_visible()
    expect(body.locator('li a')).to_have_attribute('href','https://example.org/')
    expect(body.locator('blockquote')).to_have_text('引用')
    expect(body.locator('pre code')).to_have_text('**原样代码**')
    expect(page.locator('#preview-text table strong')).to_have_text('工厂排产')
    context.grant_permissions(['clipboard-read','clipboard-write'],origin=base)
    page.locator('#preview-text [data-copy-table]').click()
    expect(page.locator('#toast')).to_have_text('已复制')
    clipboard=page.evaluate('navigator.clipboard.readText()')
    assert clipboard.replace('\r\n','\n')==table,repr(clipboard)
    assert page.locator('#preview-text td').last.evaluate('el=>el.getBoundingClientRect().height>2*parseFloat(getComputedStyle(el).lineHeight)')
    page.locator('#preview-source').dblclick();expect(page.locator('#detail-dialog')).to_be_visible();expect(page.locator('#library-dialog')).to_be_visible()
    body=page.locator('#detail-content .archived-body')
    expect(body.locator('p strong')).to_have_text('把约束交给求解器。')
    expect(body.get_by_role('heading',name='实际应用')).to_be_visible()
    expect(body.locator('li a')).to_have_attribute('href','https://example.org/')
    expect(body.locator('blockquote')).to_have_text('引用')
    expect(body.locator('pre code')).to_have_text('**原样代码**')
    expect(page.locator('#detail-content table th').first).to_have_text('实际场景')
    dialog=page.locator('#detail-dialog')
    toggle=page.locator('#detail-reader-toggle')
    normal=dialog.bounding_box()
    position=dialog.evaluate('el=>{el.scrollTop=150;return el.scrollTop}')
    assert position>0
    for exit_by in ('Escape','button'):
     toggle.click()
     expect(toggle).to_have_attribute('aria-expanded','true')
     screen=dialog.bounding_box()
     assert screen['width']==1440 and screen['height']==1000,screen
     expect(page.locator('#note-text')).to_be_hidden()
     expect(page.locator('.reader-item-title')).to_have_text('Robot camera source')
     expect(body.locator('table')).to_be_visible()
     reader_edit=page.locator('#detail-reader-edit')
     reader_scroll=dialog.evaluate('el=>{el.scrollTop=90;return el.scrollTop}')
     reader_edit.click()
     field=page.locator('#detail-edit')
     expect(field).to_have_value(archive_text)
     expect(page.locator('#detail-title')).to_have_value('Robot camera source')
     field.fill(archive_text+'\n\n**全屏编辑验证**')
     if exit_by=='Escape':
      page.keyboard.press('Escape')
      assert service.archive.get(linked)['text']==archive_text
     else:
      page.locator('#save-body-only').click()
      expect(body.locator('strong').last).to_have_text('全屏编辑验证')
      assert service.archive.get(linked)['text'].endswith('**全屏编辑验证**')
      reader_edit.click()
      field.fill(archive_text)
      page.locator('#save-body-only').click()
     expect(field).to_have_count(0)
     expect(toggle).to_have_attribute('aria-expanded','true')
     assert abs(dialog.evaluate('el=>el.scrollTop')-reader_scroll)<=1
     if exit_by=='Escape':page.keyboard.press('Escape')
     else:toggle.click()
     expect(toggle).to_have_attribute('aria-expanded','false')
     assert dialog.bounding_box()==normal and abs(dialog.evaluate('el=>el.scrollTop')-position)<=1
     expect(page.locator('#note-text')).to_be_visible()
    page.locator('#edit-content').click()
    expect(page.locator('#detail-edit')).to_have_value(archive_text)
    expect(page.locator('#edit-title')).to_contain_text('Robot camera source');page.locator('#detail-dialog .dialog-head button').click()
    page.locator('#preview-summary').dblclick();expect(page.locator('#detail-dialog')).to_be_visible();page.locator('#detail-dialog .dialog-head button').click()
    # The panel gutter is outside the scrolling preview content.
    page.locator('#library-preview').dblclick(position={'x':5,'y':80})
    expect(page.locator('#edit-title')).to_contain_text('Robot camera source')
    expect(page.locator('#detail-dialog')).to_be_visible()
    page.locator('#detail-dialog .dialog-head button').click()
    before_rename=service.archive.get(linked)
    page.locator('#preview-title').dblclick();expect(page.locator('#preview-title-input')).to_have_value('Robot camera source');expect(page.locator('#detail-dialog')).not_to_be_visible()
    page.locator('#preview-title-input').fill('Uncommitted draft');page.evaluate('refresh()');expect(page.locator('#preview-title-input')).to_have_value('Uncommitted draft')
    page.locator('#preview-title-input').press('Escape');expect(page.locator('#preview-title')).to_have_text('Robot camera source');expect(page.locator('#library-dialog')).to_be_visible();expect(page.locator('#preview-material')).to_be_visible()
    page.locator('#preview-title').press('Enter');page.locator('#preview-title-input').fill('   ');page.locator('#preview-title-input').press('Enter');expect(page.locator('#preview-title-error')).to_have_text('标题不能为空')
    page.locator('#preview-title-input').fill('Robot camera 新标题 <draft>');page.keyboard.press('Meta+k');expect(page.locator('#library-dialog')).not_to_be_visible()
    page.keyboard.press('Meta+k');expect(page.locator('#library-dialog')).to_be_visible();expect(page.locator('#search')).to_have_value('robot camera')
    expect(page.locator('#preview-title')).to_have_text('Robot camera 新标题 <draft>');expect(page.locator('#items .library-row').first).to_contain_text('Robot camera 新标题 <draft>')
    after_rename=service.archive.get(linked);assert after_rename['title']=='Robot camera 新标题 <draft>'
    for key in ('created','text','summary','tags','state','filename','url'):assert after_rename[key]==before_rename[key],key
    expect(page.locator('#preview-timestamps [data-record-created]')).to_have_attribute('datetime',created_fixture)
    expect(page.locator('#preview-timestamps [data-record-updated]')).to_have_attribute('datetime',after_rename['updated'])
    new_title='Robot camera saved via double click'
    page.evaluate("""({id,title})=>{
     const fetchOriginal=window.fetch,details='/api/items/'+id;
     window.fetch=async(url,options)=>{
      if(url===details+'/title'&&JSON.parse(options.body).title===title){
       window.titleSavePending=true;
       await new Promise(resolve=>setTimeout(resolve,700));
       try{return await fetchOriginal(url,options)}finally{window.titleSavePending=false}
      }
      if(url===details&&window.titleSavePending)window.readDetailBeforeSave=true;
      return fetchOriginal(url,options);
     };
    }""",{'id':linked,'title':new_title})
    page.locator('#preview-title').dblclick();page.locator('#preview-title-input').fill(new_title)
    page.locator('#preview-source').dblclick();expect(page.locator('#detail-dialog')).to_be_visible()
    assert not page.evaluate('window.readDetailBeforeSave'),'Details requested while the title was still saving'
    expect(page.locator('#edit-title')).to_contain_text(new_title)
    assert service.archive.get(linked)['title']=='Robot camera saved via double click'
    page.locator('#detail-dialog .dialog-head button').click()
    # Restore the fixture title for subsequent persistence checks.
    page.locator('#preview-title').dblclick();page.locator('#preview-title-input').fill('Robot camera 新标题 <draft>');page.locator('#preview-title-save').click();expect(page.locator('#preview-title')).to_have_text('Robot camera 新标题 <draft>')
    page.reload();page.locator('#library-open').click();page.locator('#search').fill('robot camera');page.locator('#items [data-id="'+linked+'"]').click();expect(page.locator('#preview-title')).to_have_text('Robot camera 新标题 <draft>')
    page.locator('#preview-title').dblclick();page.locator('#preview-title-input').fill('Robot camera source');page.locator('#preview-title-save').click();expect(page.locator('#preview-title')).to_have_text('Robot camera source');expect(page.locator('#items .library-row').first).to_contain_text('Robot camera source')
    row.click();expect(page.locator('#preview-title')).to_have_text('Robot camera source');expect(page.locator('#detail-dialog')).not_to_be_visible();page.locator('#preview-full').click();expect(page.locator('#detail-dialog')).to_be_visible();page.evaluate("document.querySelector('#detail-dialog').close()")
    page.locator('#sort-filter').select_option('viewed');expect(page.locator('#items .library-row').first).to_have_attribute('data-id',linked)
    page.locator('#preview-close').click();page.locator('#search').focus();page.locator('#search').press('ArrowDown');expect(page.locator('#preview-title')).to_have_text('Robot camera source');expect(page.locator('#detail-dialog')).not_to_be_visible()
    page.locator('#items .library-row').first.press('ArrowDown');expect(page.locator('#preview-title')).not_to_have_text('Robot camera source');page.locator('#items .library-row[aria-pressed="true"]').press('Enter');expect(page.locator('#preview-material')).to_be_visible()
    page.keyboard.press('Escape');expect(page.locator('#preview-empty')).to_be_visible();expect(page.locator('#library-dialog')).to_be_visible()
    page.locator('#state-filter').select_option('ready');expect(page.locator('#items .library-row')).to_have_count(1);page.locator('#items .library-row').click();expect(page.locator('#preview-title')).to_have_text('Robot camera source')
    with page.expect_popup() as keyboard_opened:page.locator('#items .library-row').press('Control+Enter')
    keyboard_popup=keyboard_opened.value;keyboard_popup.wait_for_load_state();assert keyboard_popup.url==base+'/tutorial?lang=en#fixture';keyboard_popup.close()
    flag=page.locator('[data-result-id="'+linked+'"] [data-flag="favorite"]');flag.click();expect(flag).to_have_attribute('aria-pressed','true')
    page.locator('[data-result-id="'+linked+'"] [data-flag="pinned"]').click();page.locator('#favorite-filter').select_option('1');expect(page.locator('#items .library-row')).to_have_count(1)
    page.locator('#preview-trash').click();page.locator('#delete-archive-confirm').click();expect(page.locator('#items .library-row')).to_have_count(0);expect(page.locator('#toast button')).to_have_text('撤销');page.locator('#toast button').click();expect(page.locator('#items .library-row')).to_have_count(1)
    page.locator('#items .library-row').click();page.locator('#preview-trash').click();page.locator('#delete-archive-confirm').click();expect(page.locator('#items .library-row')).to_have_count(0)
    page.locator('#library-trash').click();expect(page.locator('.trash-row')).to_have_count(1);page.locator('.trash-row').get_by_role('button',name='恢复',exact=True).click();expect(page.locator('.trash-row')).to_have_count(0);page.locator('#trash-dialog .dialog-head button').click();expect(page.locator('#items .library-row')).to_have_count(1)
    disposable,_=service.archive.add('Purge fixture','Purge only this synthetic original');service.trash_item(disposable,service.archive.get(disposable)['updated'])
    page.locator('#library-trash').click();page.locator('.trash-row').get_by_role('button',name='永久删除…',exact=True).click();page.locator('#purge-cancel').click();expect(page.locator('.trash-row')).to_have_count(1);page.locator('.trash-row').get_by_role('button',name='永久删除…',exact=True).click();page.locator('#purge-confirm').click();expect(page.locator('.trash-row')).to_have_count(0);assert disposable in service.archive.deletion_refs()['deletedItemIds'];page.locator('#trash-dialog .dialog-head button').click()
    page.locator('#favorite-filter').select_option('');
    page.locator('#items .library-row').click();expect(page.locator('#preview-material')).to_be_visible();page.screenshot(path='/tmp/secretary-library-workflow.png')
    task,_=service.archive.add('Cancellable fixture','Task original source remains available');service.queue(task,force=True)
    page.locator('#library-tasks').click();row=page.locator('[data-task-key="summary:'+task+'"]');expect(row).to_be_visible();row.get_by_role('button',name='停止这条任务').click();expect(row).to_contain_text('已停止',timeout=8000);assert service.archive.get(task)['text']=='Task original source remains available'
    failed,_=service.archive.add('Failed fixture','Failure original source');service.archive.update(failed,state='error',error='proxy connection refused')
    failed_row=page.locator('[data-task-key="summary:'+failed+'"]');expect(failed_row).to_contain_text('网络或代理连接未成功',timeout=5000);failed_row.get_by_role('button',name='重新尝试').click();expect(failed_row).to_contain_text('处理完成',timeout=8000);assert service.archive.get(failed)['summary']=='Synthetic retry result'
    page.screenshot(path='/tmp/secretary-tasks-workflow.png');page.evaluate("document.querySelector('#tasks-dialog').close()")
    page.locator('#library-dialog').evaluate('node=>node.close()');page.locator('#settings-open').click();page.locator('#ui-language').select_option('en')
    expect(page.locator('html')).to_have_attribute('lang','en');page.locator('#settings-dialog .dialog-head button').click()
    page.locator('#library-open').click();page.locator('#search').fill('robot camera');page.locator('#items [data-id="'+linked+'"]').click()
    expect(page.locator('#preview-timestamps')).to_contain_text('Archived at')
    expect(page.locator('#preview-timestamps [data-record-created]')).to_have_text('2025-01-02 11:04:05')
    from pypdf import PdfWriter
    from PIL import Image
    page.locator('#state-filter').select_option('')
    pdf=PdfWriter();pdf.add_blank_page(width=240,height=320);pdf_bytes=io.BytesIO();pdf.write(pdf_bytes)
    png=io.BytesIO();Image.new('RGB',(16,16),'orange').save(png,format='PNG')
    for name,content,mime in [('Direct original.PDF',pdf_bytes.getvalue(),'application/pdf'),('Direct original.png',png.getvalue(),'image/png')]:
     ident,_=service.archive.add(name,filename=name,data=content)
     page.locator('#search').fill(name)
     original=page.locator('#items [data-id="'+ident+'"]')
     original.click();expect(page.locator('#preview-title')).to_have_text(name)
     expect(page.locator('#detail-dialog')).not_to_be_visible()
     page.locator('#preview-close').click()
     url=base+'/api/items/'+ident+'/preview'
     with page.context.expect_event('response',lambda response:response.url==url) as response:
      with page.expect_popup() as opened:original.dblclick()
     assert response.value.status==200 and response.value.headers['content-type']==mime
     if mime=='image/png':assert page.request.get(url).body()==content
     opened.value.close()
    name='Direct text fixture.txt';ident,_=service.archive.add(name,filename=name,data=b'Default app fixture')
    page.locator('#search').fill(name);original=page.locator('#items [data-id="'+ident+'"]')
    with patch('secretary.attachment_editor.launch') as launch:
     with page.expect_response(lambda response:response.url.endswith('/'+ident+'/editor/open')) as opened:original.dblclick()
     assert opened.value.ok
     assert launch.call_args.args[0].read_bytes()==b'Default app fixture'
    page.locator('#search').fill('Other record 12')
    page.locator('#items .library-row').filter(has_text='Other record 12').dblclick()
    expect(page.locator('#detail-dialog')).to_be_visible()
    expect(page.locator('#edit-title')).to_contain_text('Other record 12')
    print('PASS: preview shows full archive timestamp and independent updated timestamp in local timezone; rename preserves archive time, refreshes updated time, and English labels work')
    print('PASS: rapid double-click opens the original link, PDF, image or desktop file; notes open full details')
    assert not errors,errors
    print('PASS: compact scope badges, inline preview title edit, Enter save, Esc cancel, refresh preserves draft, persisted rename without source changes, ranked/highlighted search, bounded pages, status filters, recent views, original-link double-click and single-click details')
    page.reload()
    page.locator('#library-open').click()
    search=page.locator('#search')
    history=page.locator('#library-search-history')
    keyboard_option=history.get_by_role('option',name='robot camera',exact=True)
    expect(search).to_be_focused()
    expect(history).to_be_hidden()
    page.evaluate('refresh()')
    expect(history).to_be_hidden()
    for entry in ('#library-shortcut','Meta+k','Control+k'):
     page.keyboard.press('Escape')
     if entry.startswith('#'):page.locator(entry).click()
     else:page.keyboard.press(entry)
     expect(search).to_be_focused()
     expect(search).to_have_attribute('aria-expanded','false')
     expect(history).to_be_hidden()
    search.click()
    expect(history).to_be_visible()
    expect(keyboard_option).to_be_visible()
    search.fill('robot ca')
    expect(keyboard_option).to_be_visible()
    search.press('ArrowDown')
    expect(keyboard_option).to_have_attribute('aria-selected','true')
    search.press('Enter')
    expect(search).to_have_value('robot camera')
    expect(history).to_be_hidden()
    expect(page.locator('#items .library-row').first).to_have_attribute('data-id',linked)
    page.locator('#library-search-toggle').click()
    history.get_by_role('option',name='Other record 12',exact=True).click()
    expect(search).to_have_value('Other record 12')
    expect(page.locator('#result-count')).to_contain_text('1')
    page.locator('#library-search-toggle').click()
    search.press('Escape')
    expect(history).to_be_hidden()
    expect(page.locator('#library-dialog')).to_be_visible()
    page.locator('#library-search-toggle').click()
    history.locator('#library-search-clear').click()
    expect(history).to_be_hidden()
    expect(page.locator('#library-search-toggle')).to_be_hidden()
    page.reload()
    page.locator('#library-open').click()
    expect(history).to_be_hidden()
    expect(page.locator('#library-search-toggle')).to_be_hidden()
    # Hold a real search response until after Escape dismisses the pending suggestions.
    delayed=[]
    pattern='**/api/library?q=Robot+cam&*'
    page.route(pattern,lambda route:delayed.append(route),times=1)
    with page.expect_request(lambda request:'q=Robot+cam&' in request.url):
     search.fill('Robot cam')
    search.press('Escape')
    expect(page.locator('#library-dialog')).to_be_visible()
    delayed[0].continue_()
    expect(page.locator('#items .library-row').first).to_have_attribute('data-id',linked)
    page.evaluate('refresh()')
    expect(history).to_be_hidden()
    search.fill('Robot ca')
    title_option=history.get_by_role('option',name='Robot camera source',exact=True)
    expect(title_option).to_be_visible()
    expect(title_option.locator('button')).to_have_count(0)
    search.press('ArrowDown')
    expect(title_option).to_have_attribute('aria-selected','true')
    search.press('Shift+Backspace')
    expect(search).to_have_value('Robot ca')
    expect(title_option).to_have_attribute('aria-selected','true')
    search.press('Escape')
    # Reopen suggestions before the new filter response arrives.
    held=[]
    page.route('**/api/library?*kind=file*',lambda route:held.append(route),times=1)
    with page.expect_request(lambda req:'/api/library?' in req.url and 'kind=file' in req.url):
     page.locator('#kind-filter').select_option('file')
    search.click()
    try:
     assert not title_option.is_visible(), 'Previous filter still offers a link under Files'
    finally:
     held[0].continue_()
    expect(page.locator('#items .library-row')).to_have_count(0)
    page.locator('#kind-filter').select_option('')
    expect(page.locator('#items .library-row').first).to_have_attribute('data-id',linked)
    search.click()
    expect(title_option).to_be_visible()
    search.press('Escape')
    page.evaluate('refresh()')
    expect(history).to_be_hidden()
    search.fill('房价 上海 dev')
    search.click(position={'x':20,'y':16})
    assert search.evaluate('el=>el.selectionStart===el.selectionEnd')
    search.dblclick(position={'x':20,'y':16})
    assert search.evaluate('el=>el.selectionStart===0 && el.selectionEnd===el.value.length')
    expect(history).to_be_hidden()
    page.keyboard.insert_text('Robot ca')
    expect(search).to_have_value('Robot ca')
    expect(title_option).to_be_visible()
    # Five partial history matches must leave room for the exact archive title.
    recent=['Robot query '+str(i) for i in range(5)]
    page.evaluate("entries=>localStorage.setItem('stellar.library-search-history',JSON.stringify(entries))",recent)
    page.reload()
    page.locator('#library-open').click()
    search.fill('Robot camera source')
    expect(history.get_by_role('option').first).to_have_attribute('title','Robot camera source')
    expect(history.get_by_role('option')).to_have_count(5)
    expect(title_option.locator('button')).to_have_count(0)
    search.press('ArrowDown')
    search.press('ArrowDown')
    chosen=history.locator('[aria-selected=true]').get_attribute('title')
    service.archive.update(linked,title='Robot camera source revised')
    page.evaluate('refresh()')
    service.archive.update(linked,title='Robot camera source')
    expect(history.locator('[aria-selected=true]')).to_have_attribute('title',chosen)
    search.press('Enter')
    expect(search).to_have_value(chosen)
    expect(page.locator('#items .library-row')).to_have_count(0)
    page.wait_for_function("value=>JSON.parse(localStorage.getItem('stellar.library-search-history'))[0]===value",arg=chosen)
    past=[f'Past search {i}' for i in range(19)]+['Long record '+('abc '*60).strip()]
    page.evaluate("entries=>localStorage.setItem('stellar.library-search-history',JSON.stringify(entries))",past)
    page.reload()
    page.locator('#library-open').click()
    page.locator('#library-search-toggle').click()
    expect(history.get_by_role('option')).to_have_count(5)
    search.fill('Past search 8')
    expect(history.get_by_role('option').first).to_have_attribute('title','Past search 8')
    search.fill('Long record')
    options=history.get_by_role('option')
    expect(options).to_have_count(1)
    expect(options.first).to_have_attribute('title',past[-1])
    assert options.first.locator('.search-history-label').evaluate('el=>el.scrollWidth>el.clientWidth')
    options.first.click()
    expect(search).to_have_value(past[-1])
    # Long terms truncate inside a single row and hidden chips stay out of tab order.
    strip=page.locator('#library-frequent')
    expect(strip.get_by_role('button',name=past[-1],exact=True)).to_be_visible()
    page.set_viewport_size({'width':390,'height':800})
    page.wait_for_function('''() => {
      const strip=document.querySelector('#library-frequent');
      return strip.scrollWidth<=strip.clientWidth && strip.querySelector('[inert]') &&
       [...strip.children].every(c=>c.inert || c.offsetTop===strip.firstElementChild.offsetTop);
    }''')
    page.set_viewport_size({'width':1440,'height':1000})
    # Selecting history commits after the results arrive. Finish that write before reseeding.
    page.wait_for_function("value=>JSON.parse(localStorage.getItem('stellar.library-search-history'))[0]===value",arg=past[-1])
    page.evaluate("localStorage.removeItem('stellar.library-search-history-usage')")
    page.evaluate("""() => localStorage.setItem('stellar.library-search-history',
                  JSON.stringify(['日报例会','月度总结']))""")
    page.reload()
    page.locator('#library-open').click()
    search.click()
    expect(history.get_by_role('option')).to_have_count(2)
    ime_queries=[]
    page.on('request',lambda request:ime_queries.append(request.url) if '/api/library?' in request.url else None)
    expect(page.locator('#items .library-row').first).to_be_visible()
    before=page.locator('#result-count').inner_text()
    assert search.evaluate("""input=>{
      input.value='r';
      input.dispatchEvent(new InputEvent('input',{bubbles:true}));
      input.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}));
      input.value='ri';
      input.dispatchEvent(new InputEvent('input',{bubbles:true,isComposing:true,data:'ri'}));
      return [
        ...['ArrowDown','ArrowUp','Enter','Escape'].map(key=>({key,isComposing:true})),
        {key:'Enter',keyCode:229}
      ].every(event=>input.dispatchEvent(new KeyboardEvent('keydown',{...event,bubbles:true,cancelable:true})));
    }"""), 'IME keys must keep their default action'
    page.evaluate('refresh()')
    assert not any('q=ri&' in url for url in ime_queries), 'Search requested unfinished IME text'
    expect(search).to_have_value('ri')
    expect(search).not_to_have_attribute('aria-activedescendant')
    expect(history).to_be_hidden()
    expect(page.locator('#result-count')).to_have_text(before)
    search.evaluate("""input=>{
      input.value='日报';
      input.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:'日报'}));
    }""")
    expect(history.get_by_role('option')).to_have_count(1)
    expect(history.get_by_role('option')).to_have_accessible_name('日报例会')
    search.press('ArrowDown')
    search.press('Enter')
    expect(search).to_have_value('日报例会')
    expect(history).to_be_hidden()
    page.locator('#library-dialog .dialog-head button').click()
    page.locator('#library-open').click()
    expect(search).to_be_focused()
    expect(search).to_have_value('日报例会')
    expect(history).to_be_hidden()
    page.locator('#library-search-toggle').click()
    history.locator('#library-search-clear').focus()
    page.keyboard.press('Escape')
    expect(history).to_be_hidden()
    expect(page.locator('#library-dialog')).to_be_visible()
    expect(search).to_be_focused()
    page.locator('#library-search-toggle').click()
    monthly=history.get_by_role('option',name='月度总结',exact=True)
    expect(monthly.locator('.search-history-remove')).to_be_hidden()
    monthly.hover()
    monthly.locator('.search-history-remove').click()
    expect(monthly).to_have_count(0)
    expect(search).to_have_value('日报例会')
    expect(history.get_by_role('option')).to_have_count(1)
    page.reload()
    page.locator('#library-open').click()
    search.click()
    expect(history.get_by_role('option')).to_have_count(1)
    search.press('ArrowDown')
    expect(history.get_by_role('option').locator('.search-history-remove')).to_be_visible()
    search.press('Shift+Delete')
    expect(search).to_have_value('')
    expect(search).to_be_focused()
    expect(history).to_be_hidden()
    expect(page.locator('#library-search-toggle')).to_be_hidden()
    assert page.evaluate("JSON.parse(localStorage.getItem('stellar.library-search-history'))")==[]
    strip=page.locator('#library-frequent')
    terms=strip.locator('[aria-pressed]')
    expect(strip).to_be_hidden()
    # An old occurrence drops out even when the same term was used again today.
    page.evaluate("""() => {
      const now=Date.now();
      localStorage.setItem('stellar.library-search-history',JSON.stringify(['Atlas','Orchid','Legacy']));
      localStorage.setItem('stellar.library-search-history-usage',JSON.stringify([
       {value:'Atlas',times:[now-3100000000,now-5000]},
       {value:'Orchid',times:[now-6000]},
       {value:'Expired',times:[now-3100000000]}]));
    }""")
    page.reload()
    page.locator('#library-open').click()
    expect(terms).to_have_text(['Atlas','Orchid'])
    expect(terms.first).to_have_attribute('title',re.compile(r'30 days · 1\nLast searched'))
    search.fill('orc')
    expect(page.locator('#library-empty-default')).to_be_visible()
    search.fill('ORCHID')
    search.press('Enter')
    expect(terms).to_have_text(['Atlas','ORCHID'])
    expect(terms.last).to_have_attribute('aria-pressed','true')
    page.locator('#sort-filter').select_option('updated')
    page.locator('#kind-filter').select_option('link')
    expect(page.locator('#library-clear-filters')).to_be_visible()
    expect(terms.last).to_have_attribute('title',re.compile('30 days · 2'))
    terms.first.click()
    expect(search).to_have_value('Atlas')
    expect(terms).to_have_text(['Atlas','ORCHID'])
    expect(page.locator('#kind-filter')).to_have_value('link')
    expect(page.locator('#sort-filter')).to_have_value('updated')
    # The field updates immediately. Clearing before the response arrives
    # cancels the query, so wait for a completed search before toggling it off.
    expect(terms.first).to_have_attribute('title',re.compile('30 days · 2'))
    terms.first.click()
    expect(search).to_have_value('')
    expect(strip.locator('[aria-pressed=true]')).to_have_count(0)
    expect(terms.first).to_have_attribute('title',re.compile('30 days · 2'))
    def reopen_library():
     page.locator('#library-dialog .dialog-head button[aria-label]').click()
     page.locator('#library-open').click()
     expect(search).to_be_focused()

    def use_term(name,count):
     term=strip.get_by_role('button',name=name,exact=True)
     term.click()
     expect(term).to_have_attribute('title',re.compile(f'30 days · {count}\\n'))
     term.click()
     expect(search).to_have_value('')

    # Equal counts and a two-search lead must both preserve the old positions.
    reopen_library()
    expect(terms).to_have_text(['Atlas','ORCHID'])
    use_term('ORCHID',3)
    use_term('ORCHID',4)
    reopen_library()
    expect(terms).to_have_text(['Atlas','ORCHID'])
    use_term('ORCHID',5)
    expect(terms).to_have_text(['Atlas','ORCHID'])
    # A second window may promote a term without moving the first window's targets.
    peer=context.new_page()
    peer.goto(base)
    peer.locator('#library-open').click()
    expect(peer.locator('#library-frequent [aria-pressed]')).to_have_text(['ORCHID','Atlas'])
    peer.close()
    expect(terms).to_have_text(['Atlas','ORCHID'])
    reopen_library()
    expect(terms).to_have_text(['ORCHID','Atlas'])
    use_term('Atlas',3)
    page.reload()
    page.locator('#library-open').click()
    expect(terms).to_have_text(['ORCHID','Atlas'])
    search.fill('Cedar')
    search.press('Enter')
    expect(terms).to_have_text(['ORCHID','Atlas','Cedar'])
    for name in ('Cedar','Atlas'):
     term=strip.get_by_role('button',name=name,exact=True)
     term.hover()
     strip.get_by_role('button',name='Remove search · '+name,exact=True).click()
    expect(terms).to_have_text(['ORCHID'])
    page.locator('#library-search-toggle').click()
    expect(history.get_by_role('option',name='Atlas',exact=True)).to_have_count(0)
    expect(history.get_by_role('option',name='Legacy',exact=True)).to_have_count(1)
    history.locator('#library-search-clear').click()
    expect(strip).to_be_hidden()
    page.locator('#kind-filter').select_option('')
    service.archive.update(linked,category='迁移工具')
    page.reload()
    page.locator('#library-open').click()
    search.fill('Other record 12')
    expect(page.locator('#items .library-row')).to_have_count(1)
    page.locator('#sort-filter').select_option('updated')
    filters={'kind':'file','category':'迁移工具','favorite':'1','state':'ready','date':'7'}
    for facet,value in filters.items():
     page.locator(f'#{facet}-filter').select_option(value)
    expect(page.locator('#library-active-filters')).to_have_text('Files · 迁移工具 · Favorites only · Ready · Archived in 7 days')
    expect(page.locator('#library-clear-filters')).to_have_text('Clear filters')
    expect(page.locator('#library-empty-default')).to_be_hidden()
    page.locator('#library-clear-filters').click()
    expect(page.locator('#items .library-row')).to_have_count(1)
    expect(search).to_have_value('Other record 12')
    expect(page.locator('#sort-filter')).to_have_value('updated')
    for facet in filters:
     expect(page.locator(f'#{facet}-filter')).to_have_value('')
    expect(page.locator('#library-result-filters')).to_be_hidden()
    search.fill('robot camera')
    expect(page.locator('#result-count')).to_have_text('106 items')
    page.locator('#kind-filter').select_option('link')
    expect(page.locator('#result-count')).to_have_text('1 item')
    expect(page.locator('#library-filter-count')).to_have_text('1 active filter')
    expect(page.locator('#library-clear-filters')).to_be_hidden()
    page.locator('#library-clear-result-filters').click()
    expect(page.locator('#result-count')).to_have_text('106 items')
    expect(page.locator('#library-result-filters')).to_be_hidden()
    expect(search).to_have_value('robot camera')
    expect(page.locator('#sort-filter')).to_have_value('updated')
    search.fill('absent search fixture')
    expect(page.locator('#library-empty-default')).to_be_visible()
    expect(page.locator('#library-clear-filters')).to_be_hidden()
    search.press('Enter')
    history_key='stellar.library-search-history'
    page.wait_for_function("key=>JSON.parse(localStorage.getItem(key))[0]==='absent search fixture'",arg=history_key)
    second=context.new_page()
    second.goto(base)
    second.locator('#library-open').click()
    second_history=second.locator('#library-search-history')
    expect(second_history).to_be_hidden()
    second.locator('#library-search-toggle').click()
    expect(second_history).to_be_visible()
    second_history.locator('#library-search-clear').click()
    expect(strip).to_be_hidden()
    search.fill('fresh cross-window search')
    search.press('Enter')
    page.wait_for_function("key=>JSON.parse(localStorage.getItem(key))[0]==='fresh cross-window search'",arg=history_key)
    assert page.evaluate('key=>JSON.parse(localStorage.getItem(key))',history_key)==['fresh cross-window search'], 'Cleared history returned from another window'
    expect(second.locator('#library-search-toggle')).to_be_visible()
    second.locator('#library-search-toggle').click()
    expect(second_history.get_by_role('option')).to_have_count(1)
    expect(second_history.get_by_role('option')).to_have_attribute('title','fresh cross-window search')
    search.fill('robot telescope')
    suggestions=page.locator('#library-single-terms')
    expect(suggestions.get_by_role('button')).to_have_count(2)
    suggestions.get_by_role('button',name='robot',exact=True).click()
    expect(search).to_have_value('robot')
    expect(page.locator('#result-count')).to_have_text('106 items')
    # A separate detail refresh must not replace an open link editor's draft.
    custom_link='https://example.org/图册?页=二#目录'
    for tab in (page,second):
     tab.evaluate('id=>detail(id)',linked)
     tab.locator('#edit-link').click()
     tab.locator('#archive-url').fill(custom_link)
    second.locator('#archive-url').fill(base+'/competing-edit')
    service.archive.update(linked,title='Updated archive title')
    for tab in (page,second):
     tab.evaluate('id=>detail(id)',linked)
    expect(page.locator('#archive-url')).to_have_value(custom_link)
    page.locator('#link-editor [type=submit]').click()
    expect(page.locator('#link-dialog')).to_be_hidden()
    context.grant_permissions(['clipboard-read','clipboard-write'],origin=base)
    page.bring_to_front()
    page.locator('#copy-url').click()
    page.wait_for_function('async url=>await navigator.clipboard.readText()===url',arg=custom_link)
    second.locator('#link-editor [type=submit]').click()
    expect(second.locator('#link-error')).not_to_be_empty()
    expect(second.locator('#archive-url')).to_have_value(base+'/competing-edit')
    second.keyboard.press('Escape')
    expect(second.locator('#link-dialog')).to_be_hidden()
    assert service.archive.get(linked)['custom_url']==custom_link
    print('PASS: archive link draft survives refresh, Unicode copy and concurrent edit conflict')
    second.close()
    page.locator('#edit-title').click()
    page.locator('#rename-title').fill('Pending archive name')
    page.locator('#edit-link').click()
    replacement=base+'/api/status?archive=updated'
    page.locator('#archive-url').fill(replacement)
    endpoint='**/api/items/'+linked+'/link'
    held=[]
    page.route(endpoint,lambda route:held.append(route),times=1)
    page.locator('#link-editor [type=submit]').click()
    expect(page.locator('#archive-url')).to_be_disabled()
    page.mouse.click(1,1)
    page.keyboard.press('Escape')
    expect(page.locator('#link-dialog')).to_be_visible()
    assert held[0].fetch().ok
    held[0].abort('failed')
    expect(page.locator('#link-error')).not_to_be_empty()
    expect(page.locator('#archive-url')).to_have_value(replacement)
    page.locator('#link-editor [type=submit]').click()
    expect(page.locator('#link-dialog')).to_be_hidden()
    expect(page.locator('#archive-link-actions a')).to_have_attribute('href',replacement)
    expect(page.locator('#rename-title')).to_have_value('Pending archive name')
    page.locator('#cancel-title').click()
    page.reload()
    page.locator('#library-open').click()
    page.locator('#search').fill('Updated archive title')
    page.locator('#items [data-id="'+linked+'"]').click()
    expect(page.locator('#preview-original')).to_have_attribute('href',replacement)
    print('PASS: retry after lost save reply, independent title draft and preview link')
    backup=service.backups.create()
    page.locator('#preview-full').click()
    page.locator('#edit-link').click()
    page.locator('#archive-url').fill(base+'/pending-before-restore')
    service.backups.restore(backup['id'])
    page.locator('#link-editor [type=submit]').click()
    expect(page.locator('#link-error')).not_to_be_empty()
    expect(page.locator('#archive-url')).to_have_value(base+'/pending-before-restore')
    assert service.archive.get(linked)['custom_url']==replacement
    page.locator('#cancel-link').click()
    print('PASS: a link draft opened before backup restore cannot overwrite restored data')
    page.reload()
    page.locator('#message-input').fill('Unsent notebook entry')
    page.evaluate('id=>detail(id)',linked)
    page.locator('#edit-link').click()
    page.locator('#archive-url').fill(custom_link)
    for shortcut in ('Meta+j','Control+j','Meta+k','Control+k'):
     page.keyboard.press(shortcut)
     expect(page.locator('#message-input')).to_have_value('Unsent notebook entry')
     expect(page.locator('#library-dialog')).not_to_be_visible()
     expect(page.locator('#archive-url')).to_be_focused()
    page.keyboard.press('Enter')
    expect(page.locator('#link-dialog')).to_be_hidden()
    page.evaluate('refresh()')
    expect(page.locator('#edit-link')).to_be_focused()
    page.keyboard.press('Enter')
    expect(page.locator('#archive-url')).to_have_value(custom_link)
    page.keyboard.press('Escape')
    expect(page.locator('#edit-link')).to_be_focused()
    print('PASS: link editing isolates shortcuts and retains keyboard focus through save, refresh and cancel')
    assert not errors,errors
    print('PASS: search history and one-click removal of all active filters with query and sort preserved')
   except Exception:
    print({'page_errors':errors,'failed_requests':request_failures,'toast':page.locator('#toast').inner_text(),
           'preview_status':page.locator('#preview-status').text_content(),'results':page.locator('#result-count').inner_text()},
          flush=True)
    raise
   finally:browser.close()
 finally:server.shutdown();server.server_close();service.close()
