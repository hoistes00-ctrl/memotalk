'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('shared/index.html','utf8');
const block=source.slice(source.indexOf('const APP_RELEASE_API='),source.indexOf("$('#btn-more').addEventListener"));
function fixture(reply,storage=new Map()){
  const calls=[],toasts=[],views=[],controls=new Map();
  const data={version:'17.5.7',installed:'17.5.7',tag:'modutalk-v17.5.7',...reply};
  const context=vm.createContext({
    document:{title:'모두톡 17.5.0',hidden:false},S:{drafts:{},pending:[]},input:{value:''},
    window:{AndroidMemoTalk:{updateVersion:()=>data.installed},ModutalkAndroidUpdates:{request:async(command,args)=>{
      calls.push({command,...args});if(reply instanceof Error)throw reply;return data;
    }}},
    localStorage:{getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v)},tuning:{appUpdateInterval:1},
    sheetOpen:null,viewerEl:null,toast:t=>toasts.push(t),esc:s=>String(s),closeSheet:()=>{},
    openScrim:markup=>{views.push(markup);return {querySelector:id=>({
      addEventListener:(_type,fn)=>controls.set(id,fn),
    })};},fetch:()=>assert.fail('Android must not make cross-origin WebView requests')
  });
  vm.runInContext(block,context);
  return {calls,toasts,views,controls,context,run:code=>vm.runInContext(code,context)};
}
test('manual check uses actual package version and shows latest Android release',async()=>{
  const f=fixture({});
  assert.equal(f.run('installedAppVersion'),'17.5.7');
  await f.run('checkAppUpdates({manual:true})');
  assert.deepEqual(f.calls,[{command:'check',autoDownload:true}]);
  assert.match(f.toasts.at(-1),/Android 17\.5\.7 · 최신 공개판 17\.5\.7/);
});
test('automatic check respects download opt-out and never invokes the installer',async()=>{
  const f=fixture({version:'17.5.8',tag:'modutalk-v17.5.8'},new Map([['memotalk.androidUpdate.autoDownload','off']]));
  await f.run('checkAppUpdates({manual:false})');
  assert.deepEqual(f.calls,[{command:'check',autoDownload:false}]);
  assert.match(f.views[0],/다운로드 후 설치 확인/);
});
test('failed metadata request is not presented as being up to date',async()=>{
  const f=fixture(new Error('simulated offline'));
  await f.run('checkAppUpdates({manual:true})');
  assert.match(f.toasts.at(-1),/최신 버전을 확인하지 못했어요/);
  assert.ok(!f.toasts.some(x=>x.includes('최신 버전이에요')));
});
test('installation is withheld while an edit is unfinished',async()=>{
  const f=fixture({version:'17.5.8',tag:'modutalk-v17.5.8',ready:true});
  await f.run('checkAppUpdates({manual:true})');
  f.context.S.editing={id:'local-draft'};
  await f.controls.get('#android-update-install')();
  assert.deepEqual(f.calls,[{command:'check',autoDownload:true}]);
  assert.match(f.toasts.at(-1),/먼저 저장/);
});
