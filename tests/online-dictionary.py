"""Test live public Wiktionary results in the existing dictionary UI, including offline fallback."""
import os,sys
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
with sync_playwright() as p:
    launch = dict(executable_path=os.environ["MODUTALK_CHROMIUM"]) if os.environ.get("MODUTALK_CHROMIUM") else {}
    browser=p.chromium.launch(**launch)
    context=browser.new_context(viewport={"width":390,"height":844})
    page=context.new_page()
    errors=[]
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(Path(sys.argv[1]).resolve().as_uri())
    page.set_default_timeout(25000)
    field=page.locator('.lex input[type=search]')
    online=page.locator('[data-online-result]')
    def lookup(word):
        field.fill(word);field.press('Enter')
        expect(page.locator('.lx-status')).not_to_contain_text('온라인 사전 검색 중',timeout=25000)
        expect(online).to_be_visible(timeout=25000)
        print(word,online.inner_text()[:450],flush=True)
    for word,terms in [('bank',['은행','제방']),('apply',['신청하다','적용하다']),('concession',['명사']),('deference',['존중']),('give up',['포기하다']),('compelling',['영영 풀이'])]:
        lookup(word)
        for term in terms:expect(online).to_contain_text(term)
        expect(online).to_contain_text('CC BY-SA 4.0')
    expect(online).to_contain_text('영어 위키낱말사전')
    assert page.locator('.lex').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
    context.set_offline(True)
    field.fill('reluctant');field.press('Enter')
    expect(page.locator('[data-result]')).to_contain_text('꺼리는')
    expect(page.locator('.lx-status')).to_contain_text('오프라인')
    field.fill('마음');field.press('Enter')
    expect(page.locator('[data-result]')).to_contain_text('용비어천가')
    assert not errors,errors
    context.close();browser.close()
