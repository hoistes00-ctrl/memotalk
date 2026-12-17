"""Exercise room + memo batch selection with real Chromium touch events."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
import json
import os

from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
DATA={'seeded':True,'rooms':{i:{'id':i,'name':i,'createdAt':n} for n,i in enumerate(['Alpha','Beta','Gamma'],1)},
      'msgs':{'Alpha':[{'id':f'm{n}','ts':n,'text':v} for n,v in enumerate(['first memo','second memo','keep memo'],1)],
              'Beta':[{'id':'b1','ts':1,'text':'beta memo'}]}}

def open_test_page(page, url):
    source=(ROOT/'shared/index.html').read_text(encoding='utf-8')
    # Report synthetic progress and a repeated view render through the real UI functions.
    marker='boot();\nfunction scheduleAppUpdatePrompt'
    assert source.count(marker)==1
    source=source.replace(marker,'''window.testUi={
      status:fileMirrorStatus,
      editThirdMemo(text){return backend.updateMsg('Alpha','m3',{text});},
      thirdMemoText(){return S.msgs.find(m=>m.id==='m3')?.text;}
    };\n'''+marker)
    page.route(url,lambda route:route.fulfill(status=200,content_type='text/html; charset=utf-8',body=source))
    page.goto(url)

def test_status(page):
    layout=lambda:page.locator('#file-sync-bar').evaluate('(bar)=>[bar.offsetHeight,document.querySelector("#list").getBoundingClientRect().top]')
    before=layout()
    toggle=page.locator('#file-sync-toggle')
    detail=page.locator('#file-sync-detail')
    for message in ['보내는 중 1 / 15','공유 기록 '+('상세 상태 ' * 90),'보낸 지점 15 / 15']:
        page.evaluate('message=>testUi.status("pending",message,"updating")',message)
        expect(page.locator('#file-sync-state')).to_have_text('업데이트 중')
        assert layout()==before
    expect(detail).to_be_hidden()
    toggle.tap()
    expect(toggle).to_have_attribute('aria-expanded','true')
    expect(detail).to_be_visible()
    latest='다음 단계 '+('자세한 경로 ' * 100)
    page.evaluate('message=>testUi.status("pending",message,"updating")',latest)
    assert page.locator('#file-sync-message').text_content()==latest
    assert layout()==before
    page.keyboard.press('Escape')
    expect(detail).to_be_hidden()
    expect(toggle).to_have_attribute('aria-expanded','false')
    toggle.tap()
    page.locator('header h1').first.tap()
    expect(detail).to_be_hidden()

def choose_during_refresh(page, context):
    bubble=page.locator('.row[data-id=m2] .bubble')
    bubble.scroll_into_view_if_needed()
    point=bubble.bounding_box()
    touch=context.new_cdp_session(page)
    page.evaluate('window.pressedMemoNode=document.querySelector(".row[data-id=m2]")')
    touch.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':point['x']+point['width']/2,'y':point['y']+point['height']/2}]})
    page.evaluate('testUi.editThirdMemo("keep memo after background update")')
    page.wait_for_function('testUi.thirdMemoText()==="keep memo after background update"')
    assert page.evaluate('pressedMemoNode.isConnected'), 'Receiving changes must keep the touched row until release'
    # The fixture uses the existing hold control's 100 ms minimum.
    # A slow 160 ms tap must still select while the editor remains in selection mode.
    page.wait_for_timeout(160)
    touch.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
    touch.detach()

def swipe_without_selecting(page, context):
    rect=page.locator('.row[data-id=m3] .bubble').bounding_box()
    x,y=rect['x']+rect['width']/2,rect['y']+rect['height']/2
    touch=context.new_cdp_session(page)
    for typ,points in [('touchStart',[{'x':x,'y':y}]),('touchMove',[{'x':x-30,'y':y}]),('touchEnd',[])]:
        touch.send('Input.dispatchTouchEvent',{'type':typ,'touchPoints':points})
    touch.detach()

def run():
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(SimpleHTTPRequestHandler,directory=str(ROOT/'shared')))
    Thread(target=server.serve_forever,daemon=True).start()
    try:
      with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('CHROMIUM_BIN') or None,headless=True,args=['--no-sandbox'])
        for width,height in [(360,800),(1024,768)]:
          context=browser.new_context(viewport={'width':width,'height':height},has_touch=True,is_mobile=True)
          context.grant_permissions(['clipboard-read','clipboard-write'])
          context.add_init_script(f"""if(!localStorage.getItem('selection-seeded')){{
            localStorage.setItem('memotalk.v1',JSON.stringify({json.dumps(DATA)}));
            localStorage.setItem('selection-seeded','1');}}
            localStorage.setItem('memotalk.v7.controls.hold','100');
            window.AndroidMemoTalk={{postMessage(raw){{
              const {{id,session}}=JSON.parse(raw);
              queueMicrotask(()=>window.__memoNativeResolve({{id,session,result:{{connected:false}}}}));
            }}}};""")
          page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
          page.route('https://api.github.com/**',lambda route:route.fulfill(status=200,content_type='application/json',body='[]'))
          open_test_page(page, f'http://127.0.0.1:{server.server_port}/')
          test_status(page)
          page.locator('#btn-select-items').tap()
          page.locator('.room[data-id=Alpha]').tap()
          page.locator('.room[data-id=Beta]').tap()
          expect(page.locator('#room-selected-count')).to_have_text('2개 선택')
          page.locator('#room-select-copy').tap()
          expect(page.locator('#room-select-copy')).to_be_enabled()
          text=page.evaluate('navigator.clipboard.readText()')
          assert 'Alpha' in text and 'first memo' in text and 'Beta' in text and 'beta memo' in text,text
          page.locator('#room-select-delete').tap()
          expect(page.get_by_role('heading',name='메모방 2개를 삭제할까요?')).to_be_visible()
          page.get_by_role('button',name='취소',exact=True).last.tap()
          page.locator('#room-select-cancel').tap()
          page.locator('.room[data-id=Alpha]').tap()
          page.locator('#btn-select-memos').tap()
          page.locator('.row[data-id=m1] .memo-select-check').tap()
          choose_during_refresh(page, context)
          expect(page.locator('#msg-selected-count')).to_have_text('2개 선택')
          expect(page.locator('.row[data-id=m1] .memo-select-check')).to_have_attribute('aria-pressed','true')
          expect(page.locator('.row[data-id=m2] .memo-select-check')).to_have_attribute('aria-pressed','true')
          swipe_without_selecting(page, context)
          expect(page.locator('#msg-selected-count')).to_have_text('2개 선택')
          third=page.locator('.row[data-id=m3] .memo-select-check')
          third.tap()
          expect(page.locator('#msg-selected-count')).to_have_text('3개 선택')
          third.tap()
          expect(page.locator('#msg-selected-count')).to_have_text('2개 선택')
          page.locator('#msg-select-copy').tap()
          text=page.evaluate('navigator.clipboard.readText()')
          assert text.replace('\r\n','\n')=='first memo\n\nsecond memo',repr(text)
          page.locator('#msg-select-delete').tap()
          page.get_by_role('button',name='2개 삭제',exact=True).tap()
          expect(page.locator('.row[data-id=m1],.row[data-id=m2]')).to_have_count(0)
          expect(page.locator('.row[data-id=m3]')).to_be_visible()
          expect(page.locator('#msg-select-bar')).to_be_hidden()
          if width<760:page.locator('#btn-back').tap()
          page.locator('#btn-trash-shortcut').tap()
          expect(page.get_by_text('first memo',exact=True)).to_be_visible()
          expect(page.get_by_text('second memo',exact=True)).to_be_visible()
          page.keyboard.press('Escape')
          page.locator('#btn-select-items').tap()
          page.locator('.room[data-id=Beta]').tap()
          page.locator('.room[data-id=Gamma]').tap()
          page.locator('#room-select-delete').tap()
          page.get_by_role('button',name='2개 삭제',exact=True).tap()
          expect(page.locator('.room[data-id=Beta],.room[data-id=Gamma]')).to_have_count(0)
          expect(page.locator('.room[data-id=Alpha]')).to_be_visible()
          assert not errors,errors
          context.close()
        browser.close()
      print('TOUCH PASS: stable status with live dropdown, slow memo taps during refresh, multi-copy and selective trash on phone and tablet.')
    finally:
      server.shutdown()
if __name__=='__main__':run()
