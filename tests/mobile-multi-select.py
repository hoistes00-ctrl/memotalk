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
            localStorage.setItem('selection-seeded','1');}}""")
          page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
          page.route('https://api.github.com/**',lambda route:route.fulfill(status=200,content_type='application/json',body='[]'))
          page.goto(f'http://127.0.0.1:{server.server_port}/')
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
          page.locator('.row[data-id=m2] .bubble').tap()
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
      print('TOUCH PASS: phone and tablet selected two rooms and two messages, copied both, protected cancelled room deletion, and archived only selected messages.')
    finally:
      server.shutdown()
if __name__=='__main__':run()
