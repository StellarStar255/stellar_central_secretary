"""Stress zoom, gallery navigation and pan bounds with local synthetic images."""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

STATIC = Path(__file__).resolve().parents[1] / 'secretary' / 'static'


def exercise(page):
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_style_tag(path=STATIC / 'style.css')
    page.evaluate('window.StellarI18n={t:value=>value}')
    page.add_script_tag(path=STATIC / 'image-viewer.js')
    page.evaluate("""()=>{
        window.gallery=[[901,3001],[3001,901],[321,321],[12,7],[1,4000]].map(([width,height],i)=>{
            const canvas=document.createElement('canvas');
            canvas.width=width; canvas.height=height;
            const ctx=canvas.getContext('2d');
            ctx.fillStyle='teal'; ctx.fillRect(0,0,width,height);
            return {name:i+'.png',src:canvas.toDataURL()};
        });
        StellarImageViewer.open(gallery);
        window.stage=document.querySelector('.image-viewer-stage');
        window.photo=stage.querySelector('img');
        window.tick=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
        window.zoomBy=factor=>stage.dispatchEvent(new WheelEvent('wheel',{ctrlKey:true,deltaY:-100*Math.log(factor)}));
        window.visible=()=>{
            const a=photo.getBoundingClientRect(), b=stage.getBoundingClientRect();
            return a.left<b.right && a.right>b.left && a.top<b.bottom && a.bottom>b.top;
        };
    }""")
    page.wait_for_function('photo.naturalWidth===901')
    results = page.evaluate("""async ()=>{
        zoomBy(8);
        stage.dispatchEvent(new WheelEvent('wheel',{deltaY:100000}));
        await tick();
        zoomBy(1/8);
        await tick();
        const afterZoom=visible();
        document.querySelector('[data-viewer=zoom]').click();
        document.querySelector('#image-viewer').close();
        StellarImageViewer.open(gallery);
        await tick();
        await photo.decode();
        return {afterZoom,reopened:photo.naturalWidth===901};
    }""")
    print('edge cases', results, flush=True)
    assert all(results.values()), results
    for width, height in [(1280, 960), (640, 470), (953, 721)]:
        page.set_viewport_size({'width': width, 'height': height})
        for index in range(5):
            page.evaluate('i=>StellarImageViewer.open(gallery,i)', index)
            page.evaluate('async()=>{await photo.decode();await tick()}')
            failures = page.evaluate("""async ()=>{
                const failures=[];
                for(const scale of [0.25,1,1.25,2.92,4,8]){
                    document.querySelector('[data-viewer=zoom]').click();
                    zoomBy(scale);
                    await tick();
                    const w=photo.naturalWidth,h=photo.naturalHeight;
                    const fit=Math.min(1,stage.clientWidth/w,stage.clientHeight/h);
                    const box=photo.getBoundingClientRect();
                    if(!visible()||box.width<=0||box.height<=0||
                       Math.abs(box.width-w*fit*scale)>1||Math.abs(box.height-h*fit*scale)>1)
                        failures.push([w,h,scale,box.width,box.height]);
                }
                return failures;
            }""")
            assert not failures, failures
    page.evaluate("""async()=>{
        for(let i=0;i<51;i++)document.querySelector('[data-viewer=next]').click();
        await photo.decode();await tick();
    }""")
    assert page.evaluate("photo.naturalWidth===901 && visible()")
    bounds = page.locator('.image-viewer-stage').bounding_box()
    page.mouse.move(bounds['x'] + bounds['width']/2, bounds['y'] + 10)
    page.mouse.down()
    page.mouse.move(0, 710, steps=4)
    page.mouse.up()
    page.evaluate('tick()')
    assert page.evaluate('visible()')
    page.evaluate("StellarImageViewer.open([{src:'data:image/png;base64,AAAA',name:'broken.png'},gallery[0]])")
    page.wait_for_function("document.querySelector('.image-viewer-status').textContent.includes('失败')",timeout=3000)
    page.keyboard.press('ArrowRight')
    page.wait_for_function("photo.naturalWidth===901 && !document.querySelector('.image-viewer-status').textContent",timeout=3000)
    assert not errors, errors


with sync_playwright() as pw:
    executable = os.environ.get('CHROME_PATH') or ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' if sys.platform=='darwin' else None)
    browser = pw.chromium.launch(executable_path=executable)
    try:
        for ratio in (1, 1.5, 2):
            page = browser.new_page(device_scale_factor=ratio)
            exercise(page)
            page.close()
            print('PASS device scale', ratio)
    finally:
        browser.close()
