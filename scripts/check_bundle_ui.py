"""Synthetic pasted image + text + file in one archived question, no cloud calls."""
import base64,io,json,os,sys,tempfile,threading
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from PIL import Image
from tests.test_large_pdf_preview import fixture as make_pdf
from secretary.local_http import LocalHTTPServer
from secretary.server import Service,handler
from secretary import ai,attachment_editor as editor
from playwright.sync_api import sync_playwright,expect

stream=io.BytesIO();Image.new('RGB',(50,40),'orange').save(stream,format='PNG');png=stream.getvalue()
with tempfile.TemporaryDirectory() as temp:
 service=Service(temp);service.archive.configure('codex',False)
 other,_=service.archive.add('Unrelated','UNRELATED_SECRET_SHOULD_NOT_BE_SENT')
 before=service.archive.get(other)
 server=LocalHTTPServer(('127.0.0.1',0),handler(service));threading.Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
 def model(prompt,backend,**options):
  assert 'UNRELATED_SECRET_SHOULD_NOT_BE_SENT' not in prompt
  assert 'Attached synthetic context' in prompt and len(options['images'])==1
  return json.dumps({'title':'Grouped example','summary':'Combined image and file summary','category':'Examples','tags':['Combined'],'vision_text':'DemoVisionOrange is visible in the image.','answer':'Synthetic combined answer [1]'})
 try:
  with patch.object(ai,'run',side_effect=model) as mocked,patch.object(editor,'launch') as launched,patch('secretary.local_ocr.recognize',return_value=''),patch('secretary.local_ocr.classify',return_value='mountain'),sync_playwright() as pw:
   browser=pw.chromium.launch(executable_path=os.environ.get('CHROME_PATH') or ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform=='darwin' else None),headless=True)
   try:
    page=browser.new_page(viewport={'width':1280,'height':950});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(base);expect(page.locator('#model-label')).to_have_text('ChatGPT · Codex')
    page.locator('#message-input').fill('Question: ')
    page.locator('#message-input').evaluate('(input)=>input.setSelectionRange(input.value.length,input.value.length)')
    pasted=page.evaluate('''data=>{const transfer=new DataTransfer();transfer.items.add(new File([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],'image.png',{type:'image/png'}));transfer.setData('text/plain','Explain this picture and the attached context.');const event=new ClipboardEvent('paste',{clipboardData:transfer,bubbles:true,cancelable:true});document.querySelector('#message-input').dispatchEvent(event);return event.defaultPrevented}''',base64.b64encode(png).decode())
    assert pasted;expect(page.locator('#attachments img')).to_be_visible()
    page.locator('#attachments [data-image-view]').press('Enter');expect(page.locator('#image-viewer')).to_be_visible()
    page.keyboard.press('Escape');expect(page.locator('#attachments .attachment')).to_have_count(1);assert launched.call_count==0
    assert page.locator('#message-input').input_value().startswith('Question: Explain')
    page.locator('#file-input').set_input_files({'name':'context.txt','mimeType':'text/plain','buffer':b'Attached synthetic context and decisions.'})
    expect(page.locator('#attachments .attachment')).to_have_count(2);page.locator('#send-button').click()
    expect(page.locator('#messages')).to_contain_text('Synthetic combined answer')
    assert mocked.call_count==1 and len(service.archive.list())==2
    grouped=next(item for item in service.archive.list() if item['id']!=other)
    expect(page.locator('.message.user .message-images img')).to_be_visible()
    page.locator('.message.user .message-images img').click();expect(page.locator('#image-viewer')).to_be_visible()
    page.wait_for_function("()=>document.querySelector('#image-viewer img').naturalWidth===50");assert launched.call_count==0
    page.keyboard.press('Escape')
    assert len(browser.contexts[0].pages)==1 and page.url==base+'/'
    expect(page.locator('#detail-dialog')).not_to_be_visible()
    page.locator('#messages .archive-card[data-id="'+grouped['id']+'"]').click()
    expect(page.locator('#detail-attachments .material-card')).to_have_count(2);expect(page.locator('#detail-attachments [data-image-view] img')).to_be_visible()
    page.locator('#detail-attachments [data-image-view] img').click();expect(page.locator('#image-viewer')).to_be_visible();assert launched.call_count==0 and len(browser.contexts[0].pages)==1
    page.keyboard.press('Escape');page.locator('#detail-attachments .image-open').press('Enter');expect(page.locator('#image-viewer')).to_be_visible()
    page.keyboard.press('Escape');expect(page.locator('#detail-dialog')).to_be_visible();assert launched.call_count==0
    # External editing remains available only through its explicit action.
    page.locator('#detail-attachments .material-card').filter(has=page.locator('[data-image-view]')).locator('summary').click()
    page.locator('#detail-attachments .material-card').filter(has=page.locator('[data-image-view]')).get_by_role('button',name='默认程序打开',exact=True).click()
    expect(page.locator('#toast')).to_have_text('已在默认程序中打开编辑副本');assert launched.call_count==1
    expect(page.get_by_role('heading',name='图片解读（AI 生成，请核对原图）')).to_be_visible()
    assert 'Question: Explain' in service.archive.get(grouped['id'])['text']
    image=service.item_detail(grouped['id'])['attachments'][0]
    assert image['name'].startswith('mountain-') and image['name'].endswith('.png')
    response=page.request.get(base+'/api/items/'+grouped['id']+'/attachments/'+image['id']+'/preview')
    assert response.body()==png and response.headers['content-type']=='image/png'
    page.screenshot(path='/tmp/secretary-grouped-material.png')
    page.locator('#detail-dialog .dialog-head button').click();page.reload()
    expect(page.locator('.message.user .message-images img')).to_be_visible()
    page.locator('#recent-items [data-id="'+grouped['id']+'"]').click(button='right');page.locator('#archive-delete-menu').click();page.locator('#delete-archive-confirm').click()
    expect(page.locator('#toast')).to_contain_text('已移到回收站');page.evaluate('''async()=>{const data=await api('/api/trash');for(const item of data.items){const result=await api('/api/trash/'+item.id+'/purge',{confirmed:true,expected_updated:item.updated,expected_trashed_at:item.trashed_at});StellarArchiveActions.accept(result.history);mergeChats(result.history)}await refresh();toast('归档已删除')}''')
    expect(page.locator('#toast')).to_have_text('归档已删除');expect(page.locator('.message-images img')).to_have_count(0)
    assert service.archive.get(other)==before and len(service.archive.list())==1 and not errors,errors
    # Annotation-only groups respect disabled automatic AI; no implicit question.
    page.locator('#message-input').fill('My field notes from today')
    page.locator('#file-input').set_input_files([{'name':'image.png','mimeType':'image/png','buffer':png},{'name':'context.txt','mimeType':'text/plain','buffer':b'Attached synthetic context'}])
    page.locator('#send-button').click();expect(page.locator('#messages .archive-card')).to_have_count(1)
    assert len(service.archive.list())==2 and mocked.call_count==1
    picked=next(item for item in service.archive.list() if item['id']!=other)
    assert service.item_detail(picked['id'])['attachments'][0]['name']=='image.png'
    # The library chat composer accepts originals by themselves, with no AI question.
    page.locator('#input-mode').select_option('library')
    expect(page.locator('#message-input')).to_have_value('')
    raw=b'Attachment-only file goes straight to the archive.'
    page.locator('#file-input').set_input_files({'name':'only-file.txt','mimeType':'text/plain','buffer':raw})
    page.locator('#send-button').click();expect(page.locator('#messages .archive-card')).to_have_count(2)
    standalone=next(item for item in service.archive.list() if item['filename']=='only-file.txt')
    assert page.request.get(base+'/api/items/'+standalone['id']+'/file').body()==raw
    page.locator('#message-input').fill('  ')
    page.locator('#file-input').set_input_files({'name':'only-image.png','mimeType':'image/png','buffer':png})
    page.locator('#send-button').click();expect(page.locator('#messages .archive-card')).to_have_count(3)
    new_image=next((entry,item['id']) for item in service.archive.list() for entry in service.item_detail(item['id'])['attachments'] if entry['name']=='only-image.png')
    assert page.request.get(base+'/api/items/'+new_image[1]+'/attachments/'+new_image[0]['id']+'/preview').body()==png
    assert page.locator('#input-mode').input_value()=='library' and mocked.call_count==1
    # Two previously saved PDFs with similar names must open distinct originals.
    documents=[]
    for number in (101,102):
     path=Path(temp)/f'采购单据-附件-{number}.pdf'
     make_pdf(path,pages=1,text_size=number)
     documents.append({'name':path.name,'data':base64.b64encode(path.read_bytes()).decode()})
    web_url="https://example.invalid/书目_(插图版)?edition=2&view=compact#main"
    caption="发票 "+web_url
    bundle=service.ingest({'text':caption,'attachments':documents,'archive_only':True})['item']
    ident=bundle['id'];page.goto(base+'/?item='+ident)
    body=page.locator('.bundle-body');rows=body.locator('.bundle-body-file')
    expect(rows).to_have_count(2);expect(body.locator('.bundle-reading-text').first).to_have_text(caption)
    expect(body.locator('.bundle-reading-text').first.locator('a')).to_have_attribute('href',web_url)
    assert not body.locator('details[open]').count()
    second=rows.nth(1);second.locator('summary').click()
    expect(second.locator('.bundle-reading-text')).to_contain_text('PAGETOKEN1')
    assert second.locator('.bundle-reading-text').evaluate("e=>getComputedStyle(e).maxHeight==='none' && getComputedStyle(e).overflowY==='visible'")
    # A summary finishing above the reader must not collapse text or lose keyboard focus.
    control=second.locator('summary');control.focus()
    before_y=control.bounding_box()['y']
    service.archive.update(ident,summary='Updated summary. '*40)
    page.evaluate('id=>detail(id,false,true)',ident)
    expect(second.locator('.bundle-reading-text')).to_be_visible()
    expect(control).to_be_focused()
    assert abs(control.bounding_box()['y']-before_y)<3
    page_link=second.locator('.bundle-page-link').first
    page_link.focus();page.keyboard.press('Enter')
    expect(page.locator('#pdf-reader h2')).to_have_text(documents[1]['name'])
    expect(page.locator('#pdf-reader [data-pdf-image]')).to_have_attribute('src',bundle['all_attachments'][1]['path']+'/pdf-page/1')
    service.archive.update(ident,summary='Updated again.')
    page.evaluate('id=>detail(id,false,true)',ident)
    page.keyboard.press('Escape');expect(page_link).to_be_focused()
    expect(second.locator('.bundle-reading-text')).to_be_visible()
    body.locator('.bundle-raw summary').click()
    assert body.locator('.bundle-raw .bundle-reading-text').text_content()==bundle['text']
    sample='发票号码：012345\n开票日期：2026年1月2日\n购\n买\n方\n信\n息\n名称:<测试>\n销\n售\n方\n信\n息\n名称:商户\n数量  单价  金额'
    formatted=page.evaluate("""([item,sample])=>{
     item.bundle_body.texts[item.attachments[0].id]=sample;
     const root=document.createElement('div');root.innerHTML=StellarBundles.renderBody(item);
     const view=root.querySelector('.invoice-reading');
     return [[...view.querySelectorAll('h5')].map(el=>el.textContent),
      [...view.querySelectorAll('.invoice-field>span:last-child')].map(el=>el.textContent),
      view.querySelector('.invoice-line').textContent];
    }""",[bundle,sample])
    assert formatted==[['购买方信息','销售方信息'],['012345','2026年1月2日','<测试>','商户'],'数量  单价  金额']
    # The same reading layout is available for standalone and grouped documents.
    general='[第 2 页]\n第一章 说明\n第一段 <示例>。\n\n- 第一项\n- 第二项\n\n列一\t列二'
    views=page.evaluate("""([item,text])=>{
     const file=item.attachments[0];item.bundle_body.texts[file.id]=text;
     return [StellarBundles.renderBody(item),renderArchivedBody({kind:'file',filename:'report.pdf',text})].map(html=>{
      const root=document.createElement('div');root.innerHTML=html;
      const view=root.querySelector('.extracted-document');
      return [view.querySelector('.bundle-page').textContent,view.querySelector('.extracted-heading').textContent,
       view.querySelector('.extracted-paragraph').textContent,view.querySelectorAll('.extracted-list-line').length,
       view.querySelector('.extracted-aligned').textContent];
     });
    }""",[bundle,general])
    assert views==[['页码 2','第一章 说明','第一段 <示例>。',2,'列一\t列二']]*2
    block='~~~text\nline one\n\n \t\n\n~~~literal\n\n\nline two\n~~~~'
    previews=page.evaluate(r"""([item,block])=>{
     const text='Introduction\n\n'+block+'\n\nEnd';
     const file=item.all_attachments[0];file.name='notes.md';item.bundle_body.texts[file.id]=text;
     return [StellarBundles.renderBody(item),renderArchivedBody({kind:'file',filename:file.name,text})].map(html=>{
      const root=document.createElement('div');root.innerHTML=html;
      return root.querySelector('.source-verbatim').textContent;
     });
    }""",[bundle,block])
    assert previews==[block,block]
    for name in ['guide.txt','guide.pdf','guide.md']:
     links=page.evaluate("""([filename,url])=>{
      const root=document.createElement('div');
      root.innerHTML=renderArchivedBody({kind:'file',filename,text:'说明 '+url+'。'});
      return [...root.querySelectorAll('a')].map(link=>link.getAttribute('href'));
     }""",[name,web_url])
     assert links==[web_url],(name,links)
    edited='用户编辑后的正文 <保留> '+web_url
    page.locator('#edit-content').click()
    page.locator('#detail-edit').fill(edited)
    with page.expect_response(lambda r: r.url.endswith('/api/items/'+ident) and r.request.method=='POST' and r.ok):
     page.locator('#save-body-only').click()
    page.reload()
    current=body.locator('.bundle-reading-text').first
    expect(current).to_have_text(edited)
    expect(current.locator('a')).to_have_attribute('href',web_url)
    assert service.archive.get(ident)['text']==edited
    assert not errors,errors
    print('PASS: grouped note, distinct PDF source targets, single scrolling surface, exact original and edited body')
    print('PASS: library chat archives a file and an image with no caption; original bytes preserved; no question sent')
    print('PASS: pasted PNG and clipboard text preserved; additional file submitted as one archive; one scoped model call; native image payload; originals preview; AI vision label; persisted image bubble; grouped deletion; unrelated source preserved; no cloud calls')
   finally:browser.close()
 finally:service.close();server.shutdown();server.server_close()
