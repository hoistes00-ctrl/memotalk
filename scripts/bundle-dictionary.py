"""Embed a local pack in the runnable web build, optionally stage isolated native builds."""
from pathlib import Path
import argparse,json,re,sys
p=argparse.ArgumentParser()
p.add_argument('data',type=Path)
p.add_argument('--web',type=Path)
p.add_argument('--preview',choices=['windows','android'])
a=p.parse_args()
root=Path(__file__).resolve().parents[1]
raw=a.data.read_text(encoding='utf-8')
start='<script id="modu-data" type="application/json">'
if raw.lstrip().startswith('<'):raw=raw.split(start,1)[1].split('</script>',1)[0]
pack=json.loads(raw)
if pack['format']!='modutalk.lex.1' or len(pack['parts'])<300 or pack['meta']['korean']<350000 or pack['meta']['english']<80000 or pack['meta']['origins']<6300:raise ValueError('Incomplete dictionary')
data=start+json.dumps(pack,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')+'</script>'
def read(path):return path.read_text(encoding='utf-8')
def write(path,s):
 path.parent.mkdir(parents=True,exist_ok=True)
 path.write_text(s,encoding='utf-8',newline='\n')
ui=root/'shared/index.html'
page=read(ui)
assert start+'{' not in page and 'id="btn-lexicon"' in page
page=re.sub(r'<link[^>]+href="https://fonts\.[^"]+"[^>]*>\s*','',page)
page=page.replace('<script src="platform-bridge.js">',data+'\n<script src="platform-bridge.js">',1)
assert data in page
if a.web:
 web=page
 for name in ['platform-bridge.js','mirror-engine.js','peer-sync-engine.js','peer-sync-client.js']:
  source=read(root/'shared'/name).replace('</script',r'<\/script')
  web=web.replace('<script src="'+name+'"></script>','<script>\n'+source+'\n</script>')
 assert '<script src=' not in web
 web=web.replace('<title>모두톡 17.5.0</title>','<title>모두톡 · 오프라인 사전</title>')
 web=web.replace('scheduleAppUpdatePrompt();\nif(window.ModutalkAndroidUpdates)', 'if(window.ModutalkAndroidUpdates)scheduleAppUpdatePrompt();\nif(window.ModutalkAndroidUpdates)')
 web=web.replace("    '모두톡에 오신 걸 환영해요.", "    '이 파일은 독립 실행판이에요. 메모는 이 브라우저에 저장돼요. 앱에 있는 메모와 별개이므로 파일을 옮기기 전에 백업해 주세요.',\n    '모두톡에 오신 걸 환영해요.")
 web=web.replace("boot();\nfunction scheduleAppUpdatePrompt()", """boot().then(()=>{
    if(!location.hash && !localStorage.getItem('modutalk.lex.welcome')){
      localStorage.setItem('modutalk.lex.welcome','1');
      openModuDictionary('마음 나무 하늘 개화 reluctant ephemeral');
    }
  });
function scheduleAppUpdatePrompt()""")
 write(a.web,web)
if a.preview=='windows':
 info=root/'windows/app-info.json'
 j=json.loads(read(info))
 j.update(windowsProfile='modutalk-dictionary-preview',displayName='모두톡 사전 시험판')
 write(info,json.dumps(j,ensure_ascii=False))
 pkg=root/'windows/package.json'
 config=json.loads(read(pkg))
 config['build'].update(appId='kr.memotalk.dictionarypreview',productName='ModutalkDictionary')
 config['build']['portable']['artifactName']='Modutalk-Dictionary-Windows.exe'
 write(pkg,json.dumps(config,ensure_ascii=False,indent=2))
 write(ui,page)
elif a.preview=='android':
 f=root/'android/app/build.gradle'
 text=read(f).replace("applicationIdSuffix '.test'","applicationIdSuffix '.dictionarypreview'").replace(' 업데이트 시험판',' 사전 시험판')
 assert "applicationIdSuffix '.dictionarypreview'" in text
 write(f,text)
 write(root/'android/app/src/main/assets/index.html',page)
print(pack['meta'])
