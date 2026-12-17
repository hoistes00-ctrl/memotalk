"""Study mode: multiple choice, fill-in, flash cards and review schedule on seeded memos."""
from pathlib import Path
import functools,http.server,json,os,threading
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
WAIT_MS=15000
DATA={'seeded':True,'rooms':{
    'history':{'id':'history','name':'한국사 정리','createdAt':1,'tags':['공부']},
    'english':{'id':'english','name':'영어 단어','createdAt':2,'tags':['공부']},
    'misc':{'id':'misc','name':'잡동사니','createdAt':3}},
  'msgs':{
    'history':[
      {'id':'h1','ts':1,'text':'훈민정음은 **세종대왕**이 1443년에 창제했다.'},
      {'id':'h2','ts':2,'text':'임진왜란 때 이순신 장군은 한산도에서 학익진으로 크게 이겼다.'},
      {'id':'h3','ts':3,'text':'고려를 세운 사람은?\n왕건, 918년'},
      {'id':'h4','ts':4,'text':'짧음'},
      {'id':'h5','ts':5,'text':'조선의 수도는 [[한양]]이었고 지금의 서울이다.'}],
    'english':[
      {'id':'e1','ts':1,'text':'ephemeral\n오래가지 않는, 덧없는'},
      {'id':'e2','ts':2,'text':'The **mitochondria** is the powerhouse of the cell.'}],
    'misc':[{'id':'x1','ts':1,'images':[]}]}}

def main():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self,*a):pass
    handler=functools.partial(Quiet,directory=str(ROOT/'shared'))
    httpd=http.server.ThreadingHTTPServer(('127.0.0.1',0),handler)
    threading.Thread(target=httpd.serve_forever,daemon=True).start()
    origin=f'http://127.0.0.1:{httpd.server_address[1]}'
    artifact=Path(os.environ.get('MEMOTALK_UI_ARTIFACTS',ROOT/'output/playwright/study'));artifact.mkdir(parents=True,exist_ok=True)
    errors=[]
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(headless=True,executable_path=os.getenv('CHROMIUM_BIN') or None,args=['--no-sandbox'])
            for name,width,height in [('desktop',1120,800),('phone',360,800),('narrow',320,700)]:
                ctx=browser.new_context(viewport={'width':width,'height':height},device_scale_factor=2)
                ctx.route('https://api.github.com/**',lambda r:r.fulfill(status=200,content_type='application/json',body='[]'))
                ctx.add_init_script(script="if(!localStorage.getItem('seeded-study')){localStorage.setItem('memotalk.v1',%s);localStorage.setItem('seeded-study','1');}" % json.dumps(json.dumps(DATA,ensure_ascii=False)))
                page=ctx.new_page();page.set_default_timeout(WAIT_MS)
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto(origin+'/index.html')
                page.locator('.room[data-id=history]').wait_for()
                # Toolbar is unchanged; the study icon sits unclipped in the list header.
                tb=page.locator('.list-tools').bounding_box();assert tb['height']<=70,tb
                for sel in ['#btn-new','#btn-new-folder','#btn-select-items','#btn-drag-settings','#move-root','#btn-study','#btn-more']:
                    b=page.locator(sel).bounding_box();assert b and b['height']>=36 and b['x']>=0 and b['x']+b['width']<=width,(sel,b)
                page.screenshot(path=str(artifact/f'{name}-list.png'))
                page.locator('#btn-study').click()
                page.get_by_text('#공부 라벨 메모방').click()
                page.locator('[data-mode=choice]').wait_for()
                assert '메모 6개' in page.locator('.sheet p').first.inner_text()
                page.wait_for_timeout(500);page.screenshot(path=str(artifact/f'{name}-modes.png'))
                page.locator('[data-mode=choice]').click()
                seen=0
                while page.locator('.study-card').count():
                    seen+=1
                    if seen==1:page.wait_for_timeout(500);page.screenshot(path=str(artifact/f'{name}-question.png'))
                    if page.locator('[data-opt]').count():
                        assert page.locator('[data-opt]').count()>=3
                        page.locator('[data-opt]').first.click()
                        page.locator('.study-verdict').wait_for()
                        if seen==1:page.screenshot(path=str(artifact/f'{name}-answer.png'))
                        if '고려를 세운' in page.locator('.study-card').inner_text():assert page.locator('.study-back').count()==1
                        page.locator('[data-next]').click()
                    else:
                        page.locator('[data-flip]').click();page.locator('[data-g=good]').click()
                    assert seen<20
                assert seen==6,seen
                page.locator('.study-score').wait_for()
                page.wait_for_timeout(500);page.screenshot(path=str(artifact/f'{name}-result.png'))
                state=json.loads(page.evaluate("localStorage.getItem('memotalk.study.v1')"))
                assert set(state)=={'h1','h2','h3','h5','e1','e2'},state
                assert page.evaluate("JSON.parse(localStorage.getItem('memotalk.v1')).msgs.history[0].text")=='훈민정음은 **세종대왕**이 1443년에 창제했다.'
                page.locator('[data-close]').click()
                # Fill-in: the marked word is asked and typing it (with a particle) is accepted.
                page.locator('.room[data-id=history]').click()
                page.locator('#btn-rmenu').click();page.get_by_text('이 방 메모로 학습하기').click()
                page.locator('#study-all').check();page.locator('[data-mode=type]').click()
                answers={'세종대왕':'세종대왕이','한양':'한양'}
                typed=0
                while page.locator('.study-card').count():
                    text=page.locator('.study-card').inner_text()
                    if page.locator('#study-input').count():
                        word=next((a for k,a in answers.items() if k not in text),None)
                        if word and ('훈민정음' in text or '조선' in text):
                            page.locator('#study-input').fill(word);page.locator('.study-type .ok').click()
                            assert '정답' in page.locator('.study-verdict').inner_text();typed+=1
                        else:
                            page.locator('[data-skip]').click()
                        page.locator('[data-next]').click()
                    else:
                        page.locator('[data-flip]').click();page.locator('[data-g=again]').click()
                assert typed==2,typed
                page.locator('.study-missed .item').first.click()
                page.locator('#room-name').wait_for()
                ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
    assert not errors,errors
    print('STUDY BROWSER PASS: scope menu, choice, fill-in, flash cards, schedule saved, memos untouched.')
main()
