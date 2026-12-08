/* UI/storage adapter for the immutable device-sharing engine. */
(function(root,factory){
  if(typeof module==='object'&&module.exports)module.exports=factory();
  else root.MemoTalkPeerClient=factory();
})(typeof globalThis==='object'?globalThis:this,function(){
  'use strict';
  // App defaults (no library default). Higher = less frequent scans / slower edit publication.
  const POLL_DEFAULT=3000,DEBOUNCE_DEFAULT=400;
  // Browser timer bounds; higher permits longer waits. Zero schedules the next task.
  const TIMER_MIN=0,TIMER_MAX=2147483647;
  // Number input default increment, in milliseconds; higher makes adjustments coarser.
  const TIMER_STEP=1;
  // App fairness default: lower = more frequent incoming checks during a bulk send.
  const PUBLISH_BATCH_DEFAULT=4;
  // Engine-valid operation counts. Higher allows larger outgoing batches.
  const PUBLISH_BATCH_MIN=1,PUBLISH_BATCH_MAX=100000,PUBLISH_BATCH_STEP=1;
  // Custom display defaults (no library defaults): higher shows longer memo/actor previews.
  const HISTORY_PREVIEW_CHARS=100,ACTOR_PREVIEW_CHARS=8,ROOM_PREVIEW_CHARS=120;
  // Default off: one current readable file avoids one Markdown file per edit.
  const READABLE_REVISIONS_DEFAULT=false;
  const DB='memotalk-peer-sync-v1',CONFIG='memotalk.peer.config',ACTOR='memotalk.peer.actor';
  const encoder=new TextEncoder(),decoder=new TextDecoder('utf-8',{fatal:true});
  const clone=value=>structuredClone(value);
  const error=(code,path='')=>Object.assign(new Error(code),{code,relativePath:path});
  const same=(a,b)=>a!==null&&b!==null&&a.length===b.length&&a.every((x,i)=>x===b[i]);
  const folderLabel=root=>String(root?.name||'공유 폴더').split(/[\\/]/).filter(Boolean).at(-1);
  async function stateStore(groupId,value){
    const db=await new Promise((resolve,reject)=>{
      const request=indexedDB.open(DB,1);
      request.onupgradeneeded=()=>request.result.createObjectStore('groups');
      request.onsuccess=()=>resolve(request.result);request.onerror=()=>reject(request.error);
      request.onblocked=()=>reject(error('peer_database_busy'));
    });
    try{return await new Promise((resolve,reject)=>{
      const write=value!==undefined,tx=db.transaction('groups',write?'readwrite':'readonly');
      const request=write?tx.objectStore('groups').put(value,groupId):tx.objectStore('groups').get(groupId);
      let result;request.onsuccess=()=>{result=request.result;};
      tx.oncomplete=()=>resolve(result);tx.onerror=tx.onabort=()=>reject(tx.error||error('peer_database'));
    });}finally{db.close();}
  }
  function create(options){
    const P=options.engine||window.MemoTalkPeer;
    const settings={poll:POLL_DEFAULT,debounce:DEBOUNCE_DEFAULT,publishBatch:PUBLISH_BATCH_DEFAULT};
    for(const key of Object.keys(settings)){
      const value=localStorage.getItem('memotalk.peer.'+key);
      if(value!==null&&Number.isFinite(Number(value))){
        const n=Number(value);settings[key]=key==='publishBatch'?Math.max(PUBLISH_BATCH_MIN,Math.min(PUBLISH_BATCH_MAX,Math.trunc(n))):Math.max(TIMER_MIN,Math.min(TIMER_MAX,n));
      }
    }
    let readableRevisions=READABLE_REVISIONS_DEFAULT;
    try{const saved=localStorage.getItem('memotalk.peer.readableRevisions');if(saved!==null)readableRevisions=saved==='true';}catch(_){}
    const client={active:false,busy:false,root:null,groupId:null,replica:null,timer:null,last:null};
    function progress(value){
      client.progress={...value,at:value.at||new Date().toISOString()};
      if(value.stage==='publish-operation')reportStatus('pending',folderLabel(client.root)+' · 변경 기록 보내는 중 '+value.completed+' / '+value.total+' · 이번에는 '+value.batchTotal+'개까지 보낸 뒤 받은 기록을 확인합니다','updating');
      else if(value.stage==='save-published-checkpoint'&&(value.completed||value.remaining))reportStatus('pending',folderLabel(client.root)+' · 보낸 지점 저장 · 남은 기록 '+value.remaining+'개','updating');
      else if(value.stage==='read-operation')reportStatus('pending',folderLabel(client.root)+' · 공유 기록 확인 중 '+value.examined+' / '+value.total+' · 전체 확인 후 메모에 반영합니다','updating');
      else if(value.stage==='save-received-checkpoint')reportStatus('pending',folderLabel(client.root)+' · 읽은 공유 기록 중간 저장 · 다음 실행에서 이어 읽습니다','updating');
    }
    function reportStatus(state,message,phase){
      client.status={state,message,at:new Date().toISOString()};options.status(state,message,phase);
    }
    const getBackend=()=>{
      const backend=options.backend();
      if(backend?.mode!=='local'||!backend.peerSnapshot||!backend.peerCommit)throw error('peer_local_backend_required');
      return backend;
    };
    const load=()=>stateStore(client.groupId);
    const save=value=>stateStore(client.groupId,value);
    const read=path=>window.MemoTalkFS?.readFile?window.MemoTalkFS.readFile(client.root,path):options.read(client.root,path);
    const transport={
      async read(path){return read(path);},
      async put(path,data){
        if(readableRevisions&&path.startsWith(P.DIRECTORY+'/operations/')){
          const note=P.readable(JSON.parse(decoder.decode(data)));
          if(note)await transport.put(note.path,note.data);
        }
        const existing=await read(path);
        if(existing!==null){if(!same(existing,data))throw error('peer_immutable_conflict',path);return;}
        await options.write(client.root,path,data,null);
        if(!same(await read(path),data))throw error('peer_write_verify',path);
      },
      async list(path){
        try{
          const dir=await options.folder(client.root,path.split('/'),false),names=[];
          for await(const item of dir.values())if(item.kind==='file')names.push(item.name);
          return names.sort();
        }catch(e){if(e.name==='NotFoundError')return [];throw e;}
      }
    };
    async function imageToWire(image,assets){
      const data=await options.imageData(image),match=/^data:(image\/(?:png|jpeg|gif|webp|bmp));base64,([\s\S]+)$/.exec(data||'');
      if(!match)throw error('peer_image_format');
      const binary=atob(match[2]),bytes=Uint8Array.from(binary,c=>c.charCodeAt(0)),sha256=await P.hash(bytes);
      const path=P.assetPath(sha256,match[1]);assets[path]=bytes;
      return {sha256,path,mime:match[1],...(image.w?{w:image.w}:{}),...(image.h?{h:image.h}:{})};
    }
    async function capture(){
      const snapshot=getBackend().peerSnapshot(),records=[],assets={};
      for(const room of Object.values(snapshot.data.rooms)){
        const recovered=P.recoverNamedPendingRoom(room);
        if(recovered.peerConflict)continue;
        records.push({entity:{kind:'room',id:room.id},value:recovered});
      }
      for(const [rid,messages]of Object.entries(snapshot.data.msgs))for(const msg of messages){
        if(msg.peerConflict)continue;
        const value=clone(msg);
        if(value.images?.length){value.images=[];for(const image of msg.images)value.images.push(await imageToWire(image,assets));}
        records.push({entity:{kind:'msg',rid,id:msg.id},value});
      }
      return {token:snapshot.token,records,assets,presentation:snapshot.data.peerPresentations?.[client.groupId]};
    }
    async function updateCurrentReadable(){
      const state=await load();if(!state)return;
      const view=P.project(state);if(view.pending.length)return;
      const combined=await P.coalesceRooms(view),note=P.currentReadable(combined.records);
      const existing=await read(note.path);if(!same(existing,note.data))await options.write(client.root,note.path,note.data,existing);
      client.readableFile={path:note.path,mode:readableRevisions?'current-and-revisions':'current-only',error:null};
    }
    async function hydrate(value){
      const next=clone(value);
      if(next.images?.length){
        next.images=[];
        for(const image of value.images){
          const data=await read(image.path);
          if(data===null||await P.hash(data)!==image.sha256)throw error('peer_attachment_pending',image.path);
          let binary='';for(const byte of data)binary+=String.fromCharCode(byte);
          next.images.push({data:'data:'+image.mime+';base64,'+btoa(binary),...(image.w?{w:image.w}:{}),...(image.h?{h:image.h}:{})});
        }
      }
      return next;
    }
    async function apply(token,records,conflicts,presentation){
      if(options.editing())throw error('peer_edit_in_progress');
      const previous=getBackend().peerSnapshot(),rooms={},msgs={};
      // Keep every derived conflict copy, including already-resolved versions.
      for(const room of Object.values(previous.data.rooms))if(room.peerConflict)rooms[room.id]=clone(room);
      for(const [rid,list]of Object.entries(previous.data.msgs)){
        const copies=list.filter(m=>m.peerConflict).map(clone);if(copies.length)msgs[rid]=copies;
      }
      for(const record of Object.values(records)){
        if(record.entity.kind==='room')rooms[record.entity.id]=clone(record.value);
        else (msgs[record.entity.rid]||=[]).push(await hydrate(record.value));
      }
      for(const conflict of conflicts){
        const selected=conflict.variants.find(op=>op.id===conflict.selected);
        if(selected.entity.kind!=='msg')continue;
        const rid=selected.entity.rid,archive=options.archiveRoomId(rid);
        rooms[archive]||={id:archive,kind:'archive',name:'동기화 충돌 보관함',createdAt:Date.now(),peerConflict:true};
        const list=msgs[archive]||=[],known=new Set(list.map(m=>m.id));
        const original=(msgs[rid]||[]).find(m=>m.id===selected.entity.id);
        const refs=[];
        for(const variant of conflict.variants){
          const id='peer_'+variant.id;refs.push({id,createdAt:variant.value?.ts||0});
          if(known.has(id))continue;
          const value=variant.value?await hydrate(variant.value):{text:'[다른 기기에서 삭제한 버전]',images:[],ts:original?.ts||0};
          list.push({...value,id,peerConflict:true,sourceMemoId:selected.entity.id,sourceTs:value.ts,
            ts:value.ts||0,archivedAt:value.edited||value.ts||0,incomingText:original?.text||'',
            incomingImageCount:original?.images?.length||0,imageChanged:P.canonical(value.images||[])!==P.canonical(original?.images||[]),peerRevision:variant.id,peerActor:variant.actor});
        }
        if(original)original.conflicts=[...(original.conflicts||[]).filter(ref=>!String(ref.id).startsWith('peer_')),...refs];
      }
      // Never discard live messages merely because their room deletion arrived first.
      for(const [rid,list]of Object.entries(msgs))if(list.length&&!rooms[rid]){
        rooms[rid]={id:rid,name:'받은 메모 · 메모방 복원 대기',createdAt:0,peerConflict:true};
      }
      for(const room of Object.values(rooms)){
        if(room.kind==='folder'&&room.parentId){
          const seen=new Set([room.id]);let parent=room.parentId;
          while(parent&&rooms[parent]){
            if(seen.has(parent))throw error('peer_folder_cycle',room.id);
            seen.add(parent);parent=rooms[parent].parentId;
          }
        }
        const list=(msgs[room.id]||[]).sort((a,b)=>a.ts-b.ts||(a.id<b.id?-1:a.id>b.id?1:0)),last=list.at(-1);
        room.last=last?String(last.text||'').slice(0,ROOM_PREVIEW_CHARS):'';
        room.updatedAt=last?.edited||last?.ts||room.createdAt||0;
      }
      // Recheck editing after asynchronous attachment reads as well as the storage token.
      if(options.editing())throw error('peer_edit_in_progress');
      await getBackend().peerCommit(token,rooms,msgs,client.groupId,presentation);
      options.applied?.();
    }
    function schedule(delay=settings.debounce){
      clearTimeout(client.timer);
      if(client.active)client.timer=setTimeout(()=>run().catch(()=>{}),delay);
    }
    async function run(){
      if(!client.active||client.busy)return;
      if(!options.ready()){schedule(settings.poll);return;}
      client.busy=true;client.lastAttemptAt=new Date().toISOString();
      progress({stage:'waiting-for-cycle-lock'});
      const root=client.root;
      const task=async()=>{
        progress({stage:'acquire-folder-lease'});
        await window.MemoTalkFS?.beginMirror?.(root);
        try{
          progress({stage:'read-group-file'});
          const groupBytes=await read(P.GROUP_FILE),group=groupBytes&&JSON.parse(decoder.decode(groupBytes));
          if(group?.id!==client.groupId||group.format!=='memotalk-peer-group'||group.version!==P.VERSION)throw error('peer_group_changed',P.GROUP_FILE);
          const result=await client.replica.tick();client.last=result;client.lastCycleAt=new Date().toISOString();client.currentError=null;
          if(!result.pending&&!result.outgoingPending){try{await updateCurrentReadable();}catch(e){client.readableFile={error:e.code||e.message};}}
          const waiting=result.pending+(result.blocked?.length||0)+(result.outgoingPending||0);
          const foreign=Object.values(result.foreignGroups||{}).reduce((sum,count)=>sum+count,0);
          reportStatus(waiting?'pending':'saved',`${folderLabel(root)} · 양방향 주기 처리 · 이력 ${result.revisions||0}개 · 충돌 ${result.conflicts}건${result.mergedRooms?' · 중복 방 통합 '+result.mergedRooms+'개':''}${result.pending+(result.blocked?.length||0)?' · 수신 미완료 '+(result.pending+(result.blocked?.length||0))+'건':''}${result.outgoingPending?' · 보내기 대기 '+result.outgoingPending+'개':''}${foreign?' · 다른 그룹 원본 보존 '+foreign+'개 (자동 병합 안 함)':''} · 원격 전송 상태는 Obsidian 확인`,waiting?'waiting':undefined);
        }finally{progress({stage:'release-folder-lease'});await window.MemoTalkFS?.endMirror?.(root);}
      };
      try{
        if(navigator.locks?.request)await navigator.locks.request('memotalk-peer-'+client.groupId,{ifAvailable:true},async lock=>{if(lock)await task();});
        else if(window.MemoTalkFS)await task();
        else throw error('peer_lock_unavailable');
      }catch(e){
        client.lastError={code:e.code||e.message,operation:e.operation||'peer-cycle',relativePath:e.relativePath||'',errno:e.errno,syscall:e.syscall,nativeMessage:e.nativeMessage,staleReason:e.staleReason,changedSections:e.changedSections,message:e.message,at:new Date().toISOString()};
        client.currentError=client.lastError;
        try{localStorage.setItem('memotalk.fileMirror.lastError',JSON.stringify(client.lastError));}catch(_){}
        const pending=['peer_edit_in_progress','peer_attachment_pending','peer_stale','peer_busy','EBUSY'].includes(client.lastError.code);
        reportStatus(pending?'pending':'error',`공유 ${pending?'대기':'중단'} · ${client.lastError.code} · ${client.lastError.relativePath}`,pending?'waiting':undefined);
      }finally{client.busy=false;progress({stage:client.currentError?'cycle-error':'cycle-idle'});schedule(settings.poll);}
    }
    async function activate(root,group){
      getBackend();
      if(group?.format!=='memotalk-peer-group'||group.version!==P.VERSION||!/^[a-zA-Z0-9_-]{1,256}$/.test(group.id))throw error('peer_group');
      let actor=localStorage.getItem(ACTOR);if(!actor){actor=crypto.randomUUID();localStorage.setItem(ACTOR,actor);}
      client.root=root;client.groupId=group.id;client.last=null;client.lastCycleAt=null;client.currentError=null;
      client.replica=new P.Replica({groupId:group.id,actor,load,save,capture,apply,transport,onProgress:progress,beforeRoomMerge:options.beforeMerge,publicationLimit:()=>settings.publishBatch});
      localStorage.setItem(CONFIG,JSON.stringify({groupId:group.id,enabled:true}));
      await options.remember(root,group.id);client.active=true;
      reportStatus('pending',folderLabel(root)+' · 양방향 공유 연결됨');schedule();
    }
    async function connect(createGroup){
      if(client.busy)return options.toast('공유 처리 중입니다. 완료 후 다시 선택하세요.');
      try{
        getBackend();
        if(!await options.ask({title:createGroup?'새 공유 그룹 만들기':'기존 공유 그룹 참여',body:'처음에는 양쪽 메모를 합쳐 표시하고, 이후 추가·수정·삭제를 두 기기에 반영합니다. 충돌 원문과 삭제 전 이력은 보존하며, 앱이 열린 동안 자동 반영합니다. 두 기기에서 Obsidian Sync의 Sync all other types를 켜야 합니다. 휴대폰이나 컴퓨터 중 한 기기에서만 새 그룹을 만드세요. 다른 기기는 Obsidian Sync로 내려온 같은 폴더에 참여합니다. 이미 다른 기기에서 시작했다면 새 그룹을 만들지 말고 참여하세요. 기존 파일은 수정·삭제하지 않습니다.',ok:'폴더 선택'}))return;
        // The native picker changes the selected root even when group validation later fails.
        // Stop legacy writers before opening it; never resume them into an unverified root.
        await options.pauseLegacy?.();
        const root=await window.showDirectoryPicker({mode:'readwrite'});
        if(!await options.permission(root,true))throw error('peer_permission');
        client.root=root;
        const existing=await read(P.GROUP_FILE);
        let group=existing?JSON.parse(decoder.decode(existing)):null;
        if(!group){
          if(!createGroup){
            const folderCheck={selectedFolder:root.name,expectedFileListed:false,sharingDirectoryListed:false};
            try{
              for await(const entry of root.values()){
                if(entry.name===P.GROUP_FILE)folderCheck.expectedFileListed=true;
                if(entry.name===P.DIRECTORY&&entry.kind==='directory')folderCheck.sharingDirectoryListed=true;
              }
              folderCheck.listSucceeded=true;
            }catch(listError){folderCheck.listSucceeded=false;folderCheck.listErrorCode=listError.code||listError.name;}
            throw Object.assign(error(folderCheck.expectedFileListed?'peer_group_read_unavailable':'peer_group_not_downloaded',P.GROUP_FILE),{folderCheck});
          }
          group={format:'memotalk-peer-group',version:P.VERSION,id:crypto.randomUUID()};
          await transport.put(P.GROUP_FILE,encoder.encode(P.canonical(group)));
        }
        await activate(root,group);
      }catch(e){
        if(e.name==='AbortError')return;
        client.lastError={code:e.code||e.message,operation:e.operation||'peer-connect',relativePath:e.relativePath||'',selectedFolder:client.root?.name||'',folderCheck:e.folderCheck,errno:e.errno,syscall:e.syscall,nativeMessage:e.nativeMessage,staleReason:e.staleReason,changedSections:e.changedSections,message:e.message,at:new Date().toISOString()};
        client.currentError=client.lastError;
        try{localStorage.setItem('memotalk.fileMirror.lastError',JSON.stringify(client.lastError));}catch(_){}
        const message=e.code==='peer_group_not_downloaded'
          ? '공유 그룹 파일이 없어요. 처음 시작한다면 이 기기에서 새 공유 그룹 만들기를 선택하세요. 다른 기기에서 이미 만들었다면 Obsidian Sync로 같은 폴더가 내려올 때까지 기다리세요. 내부 메모와 기존 파일은 유지됩니다.'
          : e.code==='peer_group_read_unavailable'
            ? '그룹 파일이 선택한 폴더 목록에는 있지만 읽을 수 없어요. 공유 오류 진단에서 선택한 폴더와 읽기 상태를 확인하세요. 기존 파일은 유지됩니다.'
            : '공유 연결 실패 · '+(e.code||e.message);
        reportStatus('error',message);options.toast(message,true);
      }
    }
    async function restore(root){
      let config;try{config=JSON.parse(localStorage.getItem(CONFIG)||'null');}catch(_){}
      if(!config?.enabled)return;
      if(!root){reportStatus('error','공유 폴더 권한을 다시 연결하세요.');return;}
      try{
        client.root=root;const data=await read(P.GROUP_FILE),group=data&&JSON.parse(decoder.decode(data));
        if(group?.id!==config.groupId)throw error('peer_group_changed');
        await activate(root,group);
      }catch(e){reportStatus('error','공유 연결 복원 실패 · '+(e.code||e.message));}
    }
    async function disconnect(){
      if(client.busy)return options.toast('공유 처리 후 다시 시도하세요.');
      clearTimeout(client.timer);client.active=false;
      localStorage.removeItem(CONFIG);await options.disconnect();
    }
    function showSettings(){
      const fields=[['poll','공유 폴더 확인 간격','ms',TIMER_MIN,TIMER_MAX,TIMER_STEP,POLL_DEFAULT],['debounce','수정 후 공유 대기 시간','ms',TIMER_MIN,TIMER_MAX,TIMER_STEP,DEBOUNCE_DEFAULT],['publishBatch','받은 기록 확인 전 한 번에 보낼 기록','개',PUBLISH_BATCH_MIN,PUBLISH_BATCH_MAX,PUBLISH_BATCH_STEP,PUBLISH_BATCH_DEFAULT]];
      const sheet=options.openScrim('<h2>양방향 공유·파일 저장</h2>'+fields.map(([key,label,unit,min,max,step])=>`<p><label>${label} (${unit}) <input data-peer="${key}" type="number" min="${min}" max="${max}" step="${step}" value="${settings[key]}"></label> <output data-value="${key}">${settings[key]} ${unit}</output> <button data-reset="${key}">↺</button></p>`).join('')+`<p>읽기용 파일은 기본적으로 readable/current.md 하나만 갱신합니다. 동기화 원본 JSON은 그대로 보존합니다.</p><p><label><input type="checkbox" data-readable-revisions ${readableRevisions?'checked':''}> 수정 이력마다 읽기용 파일도 만들기 (파일 수가 늘어납니다)</label> <button data-readable-reset>↺ 기본값</button></p>`+'<p>한 번에 보낼 기록 수를 줄이면 대량 보내기 중에도 받은 기록을 더 자주 확인합니다. 변경한 값은 다음 처리 주기부터 적용됩니다. 모두톡이 열린 동안 적용되며 두 기기의 Obsidian도 실행 중이어야 전송됩니다. 종료·절전 상태에서는 전달이 지연될 수 있습니다.</p>');
      const readableInput=sheet.querySelector('[data-readable-revisions]');
      readableInput.onchange=()=>{readableRevisions=readableInput.checked;localStorage.setItem('memotalk.peer.readableRevisions',String(readableRevisions));schedule();};
      sheet.querySelector('[data-readable-reset]').onclick=()=>{readableRevisions=READABLE_REVISIONS_DEFAULT;readableInput.checked=readableRevisions;localStorage.removeItem('memotalk.peer.readableRevisions');schedule();};
      const set=(key,value)=>{const field=fields.find(f=>f[0]===key);if(!field||!Number.isFinite(value)||value<field[3]||value>field[4]||(key==='publishBatch'&&!Number.isInteger(value)))return;
        settings[key]=value;localStorage.setItem('memotalk.peer.'+key,String(value));sheet.querySelector('[data-value="'+key+'"]').textContent=value+' '+field[2];schedule();};
      sheet.querySelectorAll('[data-peer]').forEach(input=>input.oninput=()=>{if(input.value!=='')set(input.dataset.peer,Number(input.value));});
      sheet.querySelectorAll('[data-reset]').forEach(button=>button.onclick=()=>{const key=button.dataset.reset,field=fields.find(f=>f[0]===key),value=field[6];sheet.querySelector('[data-peer="'+key+'"]').value=value;set(key,value);localStorage.removeItem('memotalk.peer.'+key);});
    }
    async function showHistory(){
      if(!client.active)return options.toast('공유 폴더를 먼저 연결하세요.');
      const state=await load();if(!state)return options.toast('아직 공유 이력이 없습니다.');
      const view=P.project(state),operations=Object.values(state.operations).sort((a,b)=>a.id.localeCompare(b.id));
      const esc=options.esc;
      const sheet=options.openScrim('<h2>공유 변경 이력 · 두 버전 보존</h2><p>충돌 '+view.conflicts.length+'건. 각 버전은 삭제되지 않습니다. 선택한 내용을 복원하면 새 변경 이력이 만들어집니다.</p>'+operations.map(op=>`<details><summary>${esc(op.entity.kind==='room'?(op.value?.name||'삭제된 메모방'):(op.value?.text||'(사진 또는 삭제)').slice(0,HISTORY_PREVIEW_CHARS))} · ${esc(op.actor===state.actor?'이 기기':'다른 기기 '+op.actor.slice(0,ACTOR_PREVIEW_CHARS))}</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(op.value===null?'삭제한 버전':op.entity.kind==='room'?'이름: '+op.value.name:String(op.value.text||'(텍스트 없음)'))}</pre>${op.value?.comments?.length?'<p>댓글 '+op.value.comments.length+'개</p>':''}${op.value?.images?.length?'<p>사진 '+op.value.images.length+'장</p>':''}<button data-restore="${op.id}">이 버전으로 복원${op.value===null?' (삭제)':''}</button></details>`).join(''));
      sheet.querySelectorAll('[data-restore]').forEach(button=>button.onclick=async()=>{
        const op=state.operations[button.dataset.restore];options.closeSheet();
        if(!await options.ask({title:'이 버전으로 복원할까요?',body:'현재 버전과 기존 이력은 모두 남습니다. 선택한 내용을 새 변경으로 두 기기에 전달합니다.',ok:'복원'}))return;
        try{if(navigator.locks?.request)await navigator.locks.request('memotalk-peer-'+client.groupId,()=>client.replica.resolve(P.entityKey(op.entity),op.id));else await client.replica.resolve(P.entityKey(op.entity),op.id);schedule(TIMER_MIN);}catch(e){options.toast('복원 대기 · '+(e.code||e.message),true);}
      });
    }
    // Explicit recovery joins an already-present group; it never invents a group ID
    // or rewrites/deletes immutable history. The previous replica stays in IndexedDB.
    async function joinExistingGroup(groupId){
      if(!client.active||client.busy||groupId===client.groupId)throw error('peer_busy');
      const root=client.root,previousId=client.groupId;
      await run();
      if(client.busy||client.currentError||client.last?.pending||client.last?.blocked?.length)throw error('peer_join_not_ready');
      const before=await read(P.GROUP_FILE),previous=before&&JSON.parse(decoder.decode(before));
      if(previous?.id!==previousId)throw error('peer_group_changed');
      let found=false;
      for(const name of await transport.list(P.DIRECTORY+'/operations')){
        if(!/^[a-f0-9]{64}\.json$/.test(name))continue;
        const data=await read(P.DIRECTORY+'/operations/'+name);
        const op=JSON.parse(decoder.decode(data));
        if(op.groupId!==groupId)continue;
        await P.validate(op,groupId);
        if(name!==op.id+'.json')throw error('peer_integrity',name);
        found=true;
      }
      if(!found)throw error('peer_existing_group_missing');
      const source=await load();
      if(!source||source.outbox.length||source.pending)throw error('peer_join_not_ready');
      const backupKey='join-backup-'+crypto.randomUUID();
      await stateStore(backupKey,{from:previousId,to:groupId,manifest:previous,state:source,localSnapshot:getBackend().peerSnapshot(),at:new Date().toISOString()});
      client.active=false;clearTimeout(client.timer);
      const next=encoder.encode(P.canonical({...previous,id:groupId}));
      try{
        if(!same(await read(P.GROUP_FILE),before))throw error('peer_group_changed');
        await options.write(root,P.GROUP_FILE,next,before);
        if(!same(await read(P.GROUP_FILE),next))throw error('peer_write_verify');
        await activate(root,{...previous,id:groupId});
      }catch(e){
        // Roll back only our own manifest bytes; never overwrite a third-party edit.
        if(same(await read(P.GROUP_FILE),next))await options.write(root,P.GROUP_FILE,before,next);
        if(same(await read(P.GROUP_FILE),before))await activate(root,previous);
        throw e;
      }
      await run();
      return {from:previousId,to:groupId,backupKey,result:client.last,currentError:client.currentError};
    }
    function diagnostics(){
      let record=client.lastError;try{record ||= JSON.parse(localStorage.getItem('memotalk.fileMirror.lastError')||'null');}catch(_){}
      let localData=null;try{const data=getBackend().peerSnapshot().data;localData={rooms:Object.values(data.rooms).filter(r=>!r.peerConflict&&r.kind!=='folder'&&r.kind!=='archive').length,memos:Object.values(data.msgs).flat().filter(m=>!m.peerConflict).length};}catch(_){}
      const blockedReasons={};for(const entry of client.last?.blocked||[])blockedReasons[entry.code]=(blockedReasons[entry.code]||0)+1;
      const current={capturedAt:new Date().toISOString(),appTitle:typeof document!=='undefined'?document.title:null,active:client.active,busy:client.busy,selectedFolder:client.root?.name||'',groupId:client.groupId,status:client.status||null,lastAttemptAt:client.lastAttemptAt||null,lastCompletedLocalCycleAt:client.lastCycleAt||null,currentError:client.currentError||null,progress:client.progress||null,nativeRequests:window.MemoTalkFS?.diagnostics?.()||null,localData,receivedRevisions:client.last?.revisions??null,waitingParents:client.last?.pending??null,outgoingPending:client.last?.outgoingPending??null,blockedReasons,foreignGroups:client.last?.foreignGroups||{},readableFile:client.readableFile||null};
      const sheet=options.openScrim('<h2>공유 오류 진단</h2><p>이 화면은 진단을 연 시점의 기록입니다. 최신 값은 아래 새로 고침 버튼으로 확인하세요. 현재 상태와 과거 오류는 다릅니다. 주기 검사 완료는 원격 전송 완료를 뜻하지 않습니다. 경로에 개인 정보가 포함될 수 있습니다.</p><button data-peer-refresh>현재 상태 새로 고침</button><h3>현재 연결·반영 상태</h3><pre data-peer-current style="white-space:pre-wrap;overflow-wrap:anywhere">'+options.esc(JSON.stringify(current,null,2))+'</pre><h3>과거 마지막 오류 기록</h3><pre data-peer-history style="white-space:pre-wrap;overflow-wrap:anywhere">'+options.esc(record?JSON.stringify(record,null,2):'기록된 과거 오류 없음')+'</pre>');
      sheet.querySelector('[data-peer-refresh]').onclick=()=>{options.closeSheet();diagnostics();};
    }
    function menu(){
      const items=client.active?[
        {icon:'save',label:'지금 양방향 공유 확인',run:()=>run()},
        {icon:'edit',label:'공유 확인·반영 간격 조절',run:showSettings},
        {icon:'load',label:'공유 충돌·변경 이력 보기',run:showHistory},
        {icon:'load',label:'공유 오류 진단',run:diagnostics},
        {icon:'close',label:'기기 간 공유 연결 해제 (파일 유지)',run:disconnect}
      ]:[
        {icon:'folder',label:'이 기기에서 새 공유 그룹 만들기',run:()=>connect(true)},
        {icon:'folder',label:'다른 기기의 공유 그룹 참여',run:()=>connect(false)},
        {icon:'load',label:'공유 오류 진단',run:diagnostics},
        {icon:'edit',label:'공유 확인·반영 간격 조절',run:showSettings}
      ];
      if(options.showLocation)items.unshift({icon:'folder',label:'현재 폴더·저장 위치 보기',run:options.showLocation});
      if(options.showBackups)items.unshift({icon:'save',label:'백업 관리 · 필요한 메모 합치기',run:options.showBackups});
      if(options.showSingleScreen)items.unshift({icon:'folder',label:'모두톡 한 화면 자동 동기화',run:options.showSingleScreen});
      if(client.active)for(const [groupId,count]of Object.entries(client.last?.foreignGroups||{}))items.push({
        icon:'folder',label:'기존 그룹에 합류 · '+groupId+' ('+count+'개)',
        run:async()=>{
          if(!await options.ask({title:'이 기존 그룹에 합류할까요?',body:'새 그룹을 만들지 않습니다. 합류 전 PC 상태와 모든 원본 이력을 보존하고 현재 메모를 이 그룹에 추가합니다. 대상: '+groupId,ok:'원본 보존 후 합류'}))return;
          try{await joinExistingGroup(groupId);options.toast('기존 그룹에 합류했습니다. 원격 전송은 Obsidian에서 확인하세요.');}
          catch(e){options.toast('그룹 합류 대기 · '+(e.code||e.message),true);}
        }
      });
      options.menu('Windows ↔ Android 양방향 공유',items,'두 기기에서 같은 Obsidian vault 하위 폴더를 선택하세요. 모두톡 앱 사이의 변경을 주고받습니다. 충돌 시 두 원문을 보존합니다. Obsidian에서 Markdown을 직접 수정한 내용의 자동 가져오기는 별도 기능입니다.');
    }
    Object.assign(client,{schedule,run,restore,menu,connect,disconnect,showHistory,joinExistingGroup});
    document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')schedule(TIMER_MIN);});
    return client;
  }
  return {create,stateStore};
});
