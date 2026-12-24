"""Exercise the built single-file app with the network disabled and fresh profiles."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
with sync_playwright() as p:
 b=p.chromium.launch()
 for width,height in [(390,844),(1200,850)]:
  c=b.new_context(offline=True,viewport={'width':width,'height':height},has_touch=width<600)
  page=c.new_page()
  errors=[];network=[]
  page.on('pageerror',lambda e:errors.append(str(e)))
  page.on('request',lambda r:network.append(r.url) if r.url.startswith(('https:', 'http:')) else None)
  page.goto(Path(sys.argv[1]).resolve().as_uri())
  page.set_default_timeout(12000)
  def look(q,w):
   field=page.locator('.lex input[type=search]')
   field.fill(q);field.press('Enter')
   expect(page.locator('[data-result]')).to_contain_text(w)
  try:
   expect(page.locator('.lex')).to_be_visible()
   look('마음','용비어천가');look('하늘은','석보상절');look('개화','開花');look('went','가다');look('look up','찾아보다')
   page.locator('[data-close]').click()
   page.locator('#btn-lexicon').click()
   look('나무','나모')
   page.locator('[data-close]').click()
   page.locator('.room[data-id]').first.click()
   msg=page.locator('#msgs .row').filter(has_text='reluctant').last
   msg.scroll_into_view_if_needed()
   if width<600:
    box=msg.locator('.bubble').first.bounding_box()
    t=c.new_cdp_session(page)
    t.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':box['x']+15,'y':box['y']+12}]})
    page.get_by_text('단어 찾기 · 뜻과 어원',exact=True).wait_for()
    t.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
   else:msg.locator('.bubble').first.click(button='right')
   page.get_by_text('단어 찾기 · 뜻과 어원',exact=True).click()
   page.locator('[data-context]').get_by_text('reluctant',exact=True).click()
   expect(page.locator('[data-result]')).to_contain_text('꺼리는')
   assert page.locator('.lex').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
   page.get_by_text('메모 입력창에 넣기',exact=True).first.click()
   expect(page.locator('#input')).to_have_value('**reluctant**\n꺼리는, 내키지 않는')
   page.locator('#btn-rmenu').click()
   page.get_by_text('영어 · 한국어 사전',exact=True).click()
   look('의리','義理')
   page.get_by_text('메모 입력창에 넣기',exact=True).first.click()
   expect(page.locator('#input')).to_have_value('**reluctant**\n꺼리는, 내키지 않는')
   assert not network,network
   assert not errors,errors
   print('Passed',width)
  finally:
   print('errors',errors,'network',network,'dialog',page.locator('.sheet').all_inner_texts().__str__()[:450])
   c.close()
 b.close()
