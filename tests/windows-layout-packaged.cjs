'use strict';
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),assert=require('node:assert/strict'),{spawn}=require('node:child_process'),{once}=require('node:events');
const {debuggerPort,connect,until,wait}=require('./peer-packaged-windows.cjs');
// Disposable packaged-app test bounds; higher tolerates a slower CI machine.
const EXIT_MS=10000;
(async()=>{const exe=path.resolve(process.argv[2]||'windows/dist/win-unpacked/모두톡.exe'),scratch=await fs.mkdtemp(path.join(os.tmpdir(),'modutalk-layout-')),profile=path.join(scratch,'profile'),vault=path.join(scratch,'vault');await fs.mkdir(profile);await fs.mkdir(vault);const folderConfig=JSON.stringify({folder:vault});await fs.writeFile(path.join(profile,'native-folder.json'),folderConfig);
const fixture={seeded:true,rooms:{'test-room':{id:'test-room',name:'Windows 기존 메모방',createdAt:1}},msgs:{'test-room':[{id:'retained-memo',ts:1,text:'업데이트 뒤에도 남아야 하는 문장',comments:[{id:'retained-comment',text:'남아야 하는 댓글',ts:2}]}]}};let child,c;
async function open(){const port=await debuggerPort();child=spawn(exe,['--user-data-dir='+profile,'--remote-debugging-port='+port],{stdio:'ignore',windowsHide:true});const pages=await until(async()=>{const r=await fetch('http://127.0.0.1:'+port+'/json/list');const a=await r.json();return a.find(x=>x.url.startsWith('memotalk://'))||null;});c=await connect(pages.webSocketDebuggerUrl);await until(()=>c.evaluate("!!document.querySelector('#btn-new')"));}
async function close(){if(child&&child.exitCode===null&&!child.signalCode){const exit=once(child,'exit');try{await c?.evaluate('window.close();true');}catch(_){}await Promise.race([exit,wait(EXIT_MS)]);if(child.exitCode===null&&!child.signalCode){child.kill();throw Error('Synthetic app did not close gracefully');}}c?.socket.close();c=null;}
try{await open();await c.evaluate(`localStorage.setItem('memotalk.v1',${JSON.stringify(JSON.stringify(fixture))});location.reload();true;`);await until(()=>c.evaluate("!!document.querySelector('.room[data-id=\"test-room\"]')"));if(process.argv.includes('--upgrade')){
  assert.equal(await c.evaluate('window.MemoTalkNative.version'),'17.5.12');
  const before=JSON.parse(await c.evaluate("localStorage.getItem('memotalk.v1')"));
  assert.deepEqual(before.msgs['test-room'],fixture.msgs['test-room']);
  await close();
  const setup=path.resolve(process.argv[process.argv.indexOf('--upgrade')+1]);
  const installer=spawn(setup,['/S','/D='+path.dirname(exe)],{windowsHide:true,stdio:'ignore'});
  const [exit]=await once(installer,'exit');
  assert.equal(exit,0);
  await open();
  await until(()=>c.evaluate("!!document.querySelector('.room[data-id=test-room]')"));
  assert.deepEqual(JSON.parse(await c.evaluate("localStorage.getItem('memotalk.v1')")),before);
  console.log('UPGRADE PASS: existing 17.5.12 memo and comment retained');
}
if(process.argv.includes('--dictionary')){
  await c.evaluate("document.getElementById('btn-lexicon').click();true");
  await until(()=>c.evaluate("!!document.querySelector('.lex [data-near] button')"));
  for(const [word,expected] of [['마음','용비어천가'],['reluctant','꺼리는']]){
    await c.evaluate("document.querySelector('.lex input[type=search]').value="+JSON.stringify(word)+";document.querySelector('.lex form').requestSubmit();true");
    await until(()=>c.evaluate("document.querySelector('.lex [data-result]').innerText.includes("+JSON.stringify(expected)+")"));
  }
  await c.evaluate("document.querySelector('.lex [data-close]').click();true");
  console.log('PACKAGED DICTIONARY PASS');
}
const first=await c.evaluate(`(()=>{const ids=['btn-new','btn-new-folder','btn-select-items','btn-drag-settings','move-root'],toolbar=document.querySelector('.list-tools'),r=toolbar.getBoundingClientRect();return {version:window.MemoTalkNative.version,title:document.title,buttons:ids.map(id=>{const b=document.getElementById(id),x=b.getBoundingClientRect();return {id,inside:toolbar.contains(b),height:x.height,left:x.left,right:x.right};}),toolbarHeight:r.height,raw:localStorage.getItem('memotalk.v1')};})()`);assert.equal(first.version,'17.5.13');assert.equal(first.title,'모두톡 17.5.13');assert.ok(first.toolbarHeight<=70);assert.ok(first.buttons.every(b=>b.inside&&b.height>=43.5&&b.left>=0));await c.evaluate("document.querySelector('#btn-select-items').click();true");assert.ok(await c.evaluate("!document.querySelector('#room-select-bar').hidden"));await c.evaluate("document.querySelector('#room-select-cancel').click();document.querySelector('#btn-drag-settings').click();true");assert.ok(await c.evaluate("!!document.querySelector('#close-controls')"));await c.evaluate("document.querySelector('#close-controls').click();true");assert.deepEqual(JSON.parse(await c.evaluate("localStorage.getItem('memotalk.v1')")),JSON.parse(first.raw));await close();await open();await until(()=>c.evaluate("!!document.querySelector('.room[data-id=\"test-room\"]')"));assert.deepEqual(JSON.parse(await c.evaluate("localStorage.getItem('memotalk.v1')")),JSON.parse(first.raw));assert.equal(await fs.readFile(path.join(profile,'native-folder.json'),'utf8'),folderConfig);console.log('PACKAGED LAYOUT PASS: installed native version, unified toolbar, selection/settings, retained memos/comments and native-folder config after restart.');}finally{await close();assert.ok(path.resolve(scratch).startsWith(path.resolve(os.tmpdir())+path.sep));await fs.rm(scratch,{recursive:true,force:true,maxRetries:10,retryDelay:100});}})().catch(e=>{console.error(e);process.exitCode=1;});
