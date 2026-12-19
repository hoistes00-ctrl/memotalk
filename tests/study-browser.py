"""Study mode: multiple choice, fill-in, flash cards and review schedule on seeded memos."""
from pathlib import Path
import functools,http.server,json,os,threading
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
WAIT_MS=15000
ARTIFACT=Path(os.environ.get('MEMOTALK_UI_ARTIFACTS',ROOT/'output/playwright/study'))
DATA={'seeded':True,'rooms':{
    'history':{'id':'history','name':'한국사 정리','createdAt':1,'tags':['공부']},
    'english':{'id':'english','name':'영어 단어','createdAt':2,'tags':['공부']},
    'misc':{'id':'misc','name':'잡동사니','createdAt':3},
    'mixed':{'id':'mixed','name':'섞인 메모','createdAt':4},
    'vocab':{'id':'vocab','name':'단어장','createdAt':5}},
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
    'misc':[{'id':'x1','ts':1,'images':[]},{'id':'x2','ts':2,'text':'비밀 메모: 다른 사람에게 보내면 안 되는 내용'}],
    'mixed':[
      {'id':'k1','ts':1,'text':'장보기\n우유\n계란\n두부'},
      {'id':'k2','ts':2,'text':'https://example.com/only-a-link 링크'},
      {'id':'k3','ts':3,'text':'광합성은 빛 에너지를 화학 에너지로 바꾸는 과정이다 https://example.com/photosynthesis-reference'}],
    'vocab':[
      {'id':'v1','ts':1,'text':'Fungible','comments':[{'id':'c1','ts':1,'text':'대체 가능한'}]},
      {'id':'v2','ts':2,'text':'imperil','comments':[{'id':'c2','ts':2,'text':'위태롭게 하다. 위험에 빠뜨리다.'}]},
      {'id':'v3','ts':3,'text':'arsenal','comments':[{'id':'c3','ts':3,'text':'무기, 무기고\n愴 슬플 창\n부수 心 총획 13획'}]},
      {'id':'v4','ts':4,'text':'웅심\n원대한 뜻'},
      {'id':'v5','ts':5,'text':'雄心'},
      {'id':'v6','ts':6,'text':'Applicable'},
      {'id':'v7','ts':7,'text':'은행 비밀번호 1234 잊지 말 것'},
      {'id':'v8','ts':8,'text':'내일 3시 치과 예약'},
      {'id':'v9','ts':9,'text':'☐ 우유 사기\n☐ 빨래하기'}]}}

API_CALLS=[]
def fake_claude(route):
    request=route.request
    if request.method=='OPTIONS':return route.fulfill(status=204,headers={'access-control-allow-origin':'*','access-control-allow-headers':'*'})
    body=json.loads(request.post_data)
    API_CALLS.append({'headers':request.headers,'body':body})
    if request.headers.get('x-api-key')=='sk-ant-wrong-key-000':
        return route.fulfill(status=401,content_type='application/json',headers={'access-control-allow-origin':'*'},body=json.dumps({'type':'error','error':{'type':'authentication_error','message':'invalid x-api-key'}}))
    memos=json.loads(body['messages'][0]['content'].split('\n',1)[1])
    items=[]
    for m in memos:
        if '장보기' in m['text']:items.append({'id':m['id'],'study':False,'questions':[]})
        else:items.append({'id':m['id'],'study':True,'questions':[{'question':'AI 질문: '+m['text'][:12],'answer':'정답'+m['id'],'wrong':['오답 하나','오답 둘','오답 셋']}]})
    payload={'id':'msg_test','type':'message','role':'assistant','model':body['model'],'stop_reason':'end_turn','content':[{'type':'text','text':json.dumps({'items':items},ensure_ascii=False)}],'usage':{'input_tokens':1,'output_tokens':1}}
    route.fulfill(status=200,content_type='application/json',headers={'access-control-allow-origin':'*'},body=json.dumps(payload,ensure_ascii=False))

def vocab_checks(page):
    # Terms take their meaning from comments or the next line; character breakdowns, private and schedule memos are left out.
    if page.locator('#btn-back').is_visible():page.locator('#btn-back').click()
    page.locator('.room[data-id=vocab]').click()
    page.locator('#btn-rmenu').click();page.get_by_text('이 방 메모로 학습하기').click()
    head=page.locator('.sheet p').first.inner_text();assert '메모 4개' in head,head
    summary=page.locator('.study-skipped summary').inner_text()
    assert '문제로 만들지 않은 메모 4개' in summary and '뜻을 아직 안 적은 낱말 1개' in summary,summary
    page.locator('.study-skipped summary').click()
    skipped=page.locator('.study-skipped div').inner_text()
    assert '개인정보' in skipped and '일정' in skipped and '할 일' in skipped and 'Applicable' in skipped,skipped
    page.locator('#study-all').check();page.locator('[data-mode=choice]').click()
    meanings={'Fungible':'대체 가능한','imperil':'위태롭게 하다','arsenal':'무기, 무기고','웅심 雄心':'원대한 뜻'}
    terms={v:k.split(' ')[0] for k,v in meanings.items()}
    seen=0;flagged=None
    while page.locator('.study-card').count():
        prompt=page.locator('.study-card').inner_text().strip()
        opts=[o.inner_text() for o in page.locator('[data-opt]').all()]
        assert len(opts)==4,(prompt,opts)
        assert not any('슬플' in o or '총획' in o for o in opts),opts
        if prompt in meanings:right=meanings[prompt]
        else:right=terms[prompt]
        if seen==0:
            flagged=prompt;page.locator('[data-flag]').click();seen+=1;continue
        page.locator('[data-opt]').filter(has_text=right).first.click()
        assert '정답이에요' in page.locator('.study-verdict').inner_text(),(prompt,right)
        page.locator('[data-next]').click();seen+=1
    assert seen==4,seen
    excluded=json.loads(page.evaluate("localStorage.getItem('memotalk.study.excludedMemos')"))
    assert len(excluded)==1,excluded
    page.locator('[data-close]').click()
    page.locator('#btn-rmenu').click();page.get_by_text('이 방 메모로 학습하기').click()
    assert '메모 3개' in page.locator('.sheet p').first.inner_text()
    # Fill-in for terms: the meaning is shown and the term is typed.
    page.locator('[data-mode=type]').click()
    if page.locator('#study-input').count():
        prompt=page.locator('.study-card').inner_text().strip()
        page.locator('#study-input').fill(terms.get(prompt.split('  (')[0],'x'));page.locator('.study-type .ok').click()
        assert '정답이에요' in page.locator('.study-verdict').inner_text(),prompt
        page.locator('[data-stop]').click()
    if page.locator('[data-close]').count():page.locator('[data-close]').click()
    page.evaluate("localStorage.removeItem('memotalk.study.excludedMemos')")

def ai_checks(page):
    page.route('https://api.anthropic.com/**',fake_claude)
    # Rule mode: shopping lists and link-only memos are left out; links never become answers.
    page.locator('.room[data-id=mixed]').click()
    page.locator('#btn-rmenu').click();page.get_by_text('이 방 메모로 학습하기').click()
    assert '메모 1개' in page.locator('.sheet p').first.inner_text(),page.locator('.sheet p').first.inner_text()
    page.locator('#study-all').check();page.locator('[data-mode=type]').click()
    assert 'example' not in page.locator('.study-card').inner_text() and 'https' not in page.locator('.study-card').inner_text()
    page.locator('[data-skip]').click()
    assert 'example' not in page.locator('.study-verdict').inner_text()
    page.locator('[data-next]').click();page.locator('[data-close]').click()
    # Turn on AI and leave one room out of studying.
    page.locator('#btn-study').click();page.get_by_text('학습 설정 · AI 문제 · 뺄 메모방').click()
    page.locator('#study-ai-on').check();page.locator('#study-ai-key').fill('sk-ant-test-key-123456')
    page.locator('#study-ai-model').select_option('claude-haiku-5-5')
    page.locator('[data-ex=misc]').check();page.locator('[data-ex=vocab]').check()
    page.wait_for_timeout(400);page.screenshot(path=str(ARTIFACT/'desktop-ai-settings.png'))
    page.locator('[data-save]').click()
    page.locator('#btn-study').click();page.get_by_text('모든 메모방 (제외한 2개 빼고)').click()
    page.locator('#study-all').check();page.locator('[data-mode=choice]').click()
    page.locator('.study-card').wait_for()
    assert len(API_CALLS)==1,len(API_CALLS)
    call=API_CALLS[0];sent=json.dumps(call['body'],ensure_ascii=False)
    assert call['headers']['x-api-key']=='sk-ant-test-key-123456' and call['headers']['anthropic-version']=='2026-10-21'
    assert call['headers']['anthropic-dangerous-direct-browser-access']=='true'
    assert call['body']['model']=='claude-haiku-5-5' and call['body']['output_config']['format']['type']=='json_schema'
    assert '비밀 메모' not in sent and 'https://' not in sent and 'example.com' not in sent,sent
    page.wait_for_timeout(400);page.screenshot(path=str(ARTIFACT/'desktop-ai-question.png'))
    asked=0
    while page.locator('.study-card').count():
        assert 'AI 질문' in page.locator('.study-card').inner_text() and 'AI 문제' in page.locator('.study-room').inner_text()
        assert '장보기' not in page.locator('.study-card').inner_text()
        page.locator('[data-opt]').filter(has_text='정답').first.click()
        assert '정답이에요' in page.locator('.study-verdict').inner_text()
        page.locator('[data-next]').click();asked+=1
    assert asked==7,asked  # the shopping list was judged non-study
    page.locator('[data-close]').click()
    # Saved questions are reused: no second request for unchanged memos.
    page.locator('#btn-study').click();page.get_by_text('모든 메모방 (제외한 2개 빼고)').click()
    assert '메모 7개' in page.locator('.sheet p').first.inner_text()
    page.locator('#study-all').check();page.locator('[data-mode=type]').click()
    page.locator('#study-input').wait_for()
    assert len(API_CALLS)==1
    assert 'AI 질문' in page.locator('.study-card').inner_text();page.locator('[data-skip]').click()
    page.locator('[data-stop]').click();page.locator('[data-close]').click()
    # A wrong key falls back to rule-made questions with a clear notice.
    page.locator('#btn-study').click();page.get_by_text('학습 설정 · AI 문제 · 뺄 메모방').click()
    page.locator('#study-ai-key').fill('sk-ant-wrong-key-000');page.locator('[data-clear-ai]').click();page.locator('[data-save]').click()
    page.locator('#btn-study').click();page.get_by_text('#공부 라벨 메모방').click()
    page.locator('#study-all').check();page.locator('[data-mode=flip]').click()
    page.locator('.toast').filter(has_text='API 키가 맞지 않거나').wait_for()
    page.locator('[data-flip]').wait_for()
    assert 'AI 질문' not in page.locator('.study-card').inner_text()
    assert len(API_CALLS)==2

def main():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self,*a):pass
    handler=functools.partial(Quiet,directory=str(ROOT/'shared'))
    httpd=http.server.ThreadingHTTPServer(('127.0.0.1',0),handler)
    threading.Thread(target=httpd.serve_forever,daemon=True).start()
    origin=f'http://127.0.0.1:{httpd.server_address[1]}'
    artifact=ARTIFACT;artifact.mkdir(parents=True,exist_ok=True)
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
                assert '메모 5개' in page.locator('.sheet p').first.inner_text()  # plain sentence h2 is left to the AI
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
                assert seen==5,seen
                page.locator('.study-score').wait_for()
                page.wait_for_timeout(500);page.screenshot(path=str(artifact/f'{name}-result.png'))
                state=json.loads(page.evaluate("localStorage.getItem('memotalk.study.v1')"))
                assert set(state)=={'h1','h3','h5','e1','e2'},state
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
                vocab_checks(page)
                if name=='desktop':ai_checks(page)
                ctx.close()
            browser.close()
    finally:
        httpd.shutdown()
    assert not errors,errors
    print('STUDY BROWSER PASS: scope menu, choice, fill-in, flash cards, schedule saved, memos untouched, links/lists left out, vocab terms from comments/next lines/hanja, private/schedule/to-do memos skipped, per-memo exclusion, AI questions with excluded rooms, cache reuse and wrong-key fallback.')
main()
