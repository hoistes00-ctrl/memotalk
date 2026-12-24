"""Build from the three pinned, data-only source checkouts in the working directory."""
from pathlib import Path
import json,re
def save(path,data):
 Path(path).write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
def fields(block,tag):
 return [s.removeprefix('<![CDATA[').removesuffix(']]>') for s in re.findall('<'+tag+'>(.*?)</'+tag+'>',block,re.S)]
def first(block,tag):return next(iter(fields(block,tag)),'')
def text(s):return ' '.join(s.split())
Path('pua.txt').write_bytes(Path('jamo/data/hypua2jamocomposed.txt').read_bytes())
rows=[]
for line in Path('kengdic/kengdic.tsv').read_text(encoding='utf-8-sig').splitlines()[1:]:
 cols=line.split('\t')
 if len(cols)>=4:rows.append(list(map(text,cols[1:4])))
save('ken.json',rows)
sources=list(Path('stdict').glob('*.xml'))
assert len(sources)==87
for path in sources:
 defs=[];orig=[]
 for item in path.read_text(encoding='utf-8').split('<item>')[1:]:
  word=first(item,'word')
  code=first(item,'target_code')
  pos=first(item,'pos')
  translations=fields(item,'definition')
  hanja=''.join(fields(item,'original_language'))
  defs.append([word,hanja,pos,translations,code])
  origin=first(item,'origin')
  if origin:orig.append([word,origin,pos,'',code])
 save('def'+path.stem+'.json',defs)
 save('orig'+path.stem+'.json',orig)
from pathlib import Path
from collections import defaultdict
import json, gzip, base64, re, html, unicodedata as uni
dump=lambda v:json.dumps(v,ensure_ascii=False,separators=(',',':'))
maps={}
for line in Path('pua.txt').read_text().splitlines():
 if line.startswith('U+'):
  ns=[int(x,16) for x in re.findall(r'U\+([A-F0-9]{4,6})',line)]
  maps[ns[0]]=''.join(map(chr,ns[1:]))
def clean(s):
 if s=='null':return ''
 s=re.sub(r'</?(?:equ|sup|sub|i|b|I|B|SUP|SUB|FL|form|sense)>','',s)
 return uni.normalize('NFC',html.unescape(s).translate(maps)).replace('  ',' ').strip()
def norm(s):
 return re.sub(r'\s+',' ',s).strip().lower().replace('’',"'")
def bucket(word):
 n=ord(word[0])
 return 'k'+str((n-44032)//28) if 44032<=n<=55203 else word[0] if 'a'<=word[0]<='z' else '_'
def load(p):return json.loads(Path(p).read_text())
orig={a[4]:clean(a[1]) for p in Path('.').glob('orig*.json') for a in load(p) if a[1]}
D=defaultdict(dict)
E=defaultdict(list)
for k,h,en in load('ken.json'):
 k=clean(k)
 if not re.search('[가-힣]',k) or len(k)>60: continue
 for term in re.split(r'[,;]',en):
  term=norm(term).strip(' .')
  if not re.fullmatch("[a-z][a-z '-]{0,50}",term) or len(term)<2 or len(term.split())>5: continue
  if k not in E[term]:E[term].append(k)
preferred={'ambiguity':'모호함, 중의성','uncertainty':'불확실성','equality':'평등, 동등함','self-presentation':'자기 제시','social proof':'사회적 증거','social psychology':'사회 심리학','bystander':'곁에서 지켜보는 사람, 방관자','groupthink':'집단 사고','heuristic':'경험에 의한 판단법, 발견적 방법','confirmation bias':'확증 편향','consistent':'일관된, 모순되지 않는','displace':'대신하다, 다른 곳으로 옮기다','take advantage of':'활용하다, 부당하게 이용하다','influence':'영향, 영향을 미치다','privacy':'사생활, 사생활 보호','investigation':'조사, 수사','commitment':'약속, 헌신, 전념','propaganda':'특정 견해를 퍼뜨리기 위한 선전','reluctant':'꺼리는, 내키지 않는','ephemeral':'덧없는, 잠깐 동안만 존재하는','reciprocity':'상호성, 호혜성','take for granted':'당연하게 여기다','mutually exclusive':'동시에 성립할 수 없는, 상호 배타적인','ground zero':'폭발의 중심 지점, 사건의 발원지','intervene':'개입하다, 끼어들다','principle':'원칙, 원리','authority':'권위, 권한, 당국','apple':'사과','cat':'고양이','dog':'개','study':'공부하다, 연구하다','love':'사랑, 사랑하다','run':'달리다, 운영하다','make':'만들다','be':'있다, 이다','do':'하다','have':'가지다','go':'가다','come':'오다','read':'읽다','take':'가지고 가다, 취하다','find':'찾다, 발견하다','know':'알다','go through':'겪다, 자세히 살펴보다','knowledge':'지식','history':'역사','book':'책, 예약하다','memory':'기억, 기억력','mind':'마음, 정신','meaning':'뜻, 의미','origin':'기원, 유래','etymology':'어원, 어원학','word':'단어, 낱말','example':'예, 사례','look up':'찾아보다, 올려다보다','bias':'편향, 선입견','conformity':'동조, 순응','scarcity':'희소성, 부족','persuasion':'설득','credible':'신뢰할 만한','evidence':'증거, 근거','cohort':'공통된 특성을 지닌 집단, 동기 집단','investigate':'조사하다, 수사하다','resilient':'회복력이 있는, 탄력 있는','ambiguous':'두 가지 이상으로 해석되는, 모호한','beautiful':'아름다운','write':'쓰다','think':'생각하다','bring':'가져오다','get':'얻다, 받다','see':'보다','say':'말하다','good':'좋은','bad':'나쁜','child':'아이','person':'사람','give':'주다','learn':'배우다','teach':'가르치다','speak':'말하다','leave':'떠나다, 남기다','buy':'사다','eat':'먹다','mouse':'쥐, 마우스','lie':'눕다, 거짓말하다','build':'짓다, 만들다','predict':'예측하다','lead':'이끌다, 납','reference':'참조, 참고 자료','dictionary':'사전','read between the lines':'행간의 의미를 읽다'}
# Editorial fallbacks for high-frequency and polysemous lookup failures.
preferred.update({'bank':'은행; 강둑, 제방; (동사) 은행에 예금하다','apply':'신청하다, 지원하다; 적용하다, 적용되다; 바르다','compelling':'설득력 있는; 흥미를 강하게 끄는, 매력적인; 거부하기 어려운','concession':'양보; 승인된 특권, 영업권; 할인','deference':'경의, 존중; 존중하여 따름','give up':'포기하다, 그만두다; 내주다, 넘겨주다'})
for t in E.keys()|preferred.keys():
 key=bucket(t)
 D[key][t]=[preferred.get(t,''),sorted(E.get(t,[]),key=len)]
counts=[0,0,0,0]
std=sorted(Path('.').glob('def*.json'))
for p in std:
 for name,hanja,pos,defs,code in load(p):
  word=norm(re.sub(r'\d{2,}$','',name).replace('-','').replace('^',' '))
  if not word or not re.search('[가-힣]',word):continue
  defs=[x for x in defs if x.strip() and x!='null']
  if not defs:continue
  origin=orig.get(code,'')
  a=D[bucket(word)].setdefault(word,[])
  a.append([clean(hanja.replace('null','')),clean(pos),[clean(x) for x in defs if x.strip()],origin,code])
  counts[0]+=1
  counts[1]+=bool(origin)
  counts[2]+=bool(hanja)
  counts[3]+=len(defs)
meta=dict(korean=sum(len(d) for k,d in D.items() if k not in 'abcdefghijklmnopqrstuvwxyz'),english=len(E.keys()|preferred.keys()),origins=counts[1],senses=counts[3])
print(len(std),counts,meta,flush=True)
parts={}
for k,d in sorted(D.items()):
 data=dump(dict(sorted(d.items()))).encode()
 parts[k]=base64.b64encode(gzip.compress(data,compresslevel=6,mtime=0)).decode()
print('shards',len(parts),'max gz64',max(map(len,parts.values())),flush=True)
Path('pack.json').write_text(dump(dict(format='modutalk.lex.1',meta=meta,parts=parts)))
