export const meta = {
  name: 'writing-harness',
  description: '글쓰기 하네스: 재료 → 초안 → 비평 셋·채점 → 퇴고 → 재검·국문학자 재독·재채점 → 그림',
  phases: [
    { title: '재료', detail: '새 글일 때만. 주장마다 근거를 붙이고 모자라면 멈춘다' },
    { title: '초안' }, { title: '비평', detail: '국문학자·사실 검수자·시니어 편집자가 서로의 결과를 모른 채 읽는다' },
    { title: '채점', detail: '20항목 예/아니요. 합산과 합격은 코드가 정한다' },
    { title: '퇴고' }, { title: '재검', detail: '재검 담당이 고친 글을 국문학자와 평가자가 처음 보는 글로 다시 읽고, 통과하면 남은 문장을 마무리한다' },
    { title: '그림', detail: '본문에 맞추고 움직이게 한 뒤, 그리지 않은 사람이 검수한다' },
  ],
}
// args: { posts: [{ id, path, mode, evidence: [], topic, note, diagnosis, figures: 'off' }], common, root, skill, runDir, maxRounds }
//   diagnosis 는 고치기 전 글을 채점한 기록 파일이다(revise 만). 비평가와 채점자가 보면 점수가 후해지니 초안 담당에게만 알린다.
//   mode: new(재료부터) | revise(있는 글을 다시 쓴다) | review(초안은 그대로 두고 비평부터) | figures(글은 두고 그림만. left 를 주면 남은 문장 지적부터 고친다) | probe(비평·채점만. 하네스가 약한 글을 걸러 내는지 시험)
// common 은 여러 글에 똑같이 넣을 값이다. 글마다 적은 값이 우선하고 note 는 둘을 잇는다. path 는 root 아래 상대 경로여도 된다.
const { posts: given = [], common = {}, root, skill, runDir, maxRounds = 2 } = args || {}
const posts = given.map(p => ({ ...common, ...p, path: p.path && !p.path.startsWith('/') ? `${root}/${p.path}` : p.path, note: [common.note, p.note].filter(Boolean).join(' ') }))
if (!posts.length || !root || !skill || !runDir) throw new Error('args 에 posts, root, skill, runDir 가 모두 있어야 한다')
const MODES = ['new', 'revise', 'review', 'figures', 'probe']
for (const p of posts) {
  if (!p.id || !p.path || !MODES.includes(p.mode)) throw new Error(`글 정보가 모자란다: ${JSON.stringify(p)}`)
  if (p.mode === 'new' && (!p.topic || !p.evidence?.length)) throw new Error(`${p.id}: 새 글에는 topic 과 evidence 가 있어야 한다`)
  if (p.diagnosis && p.mode !== 'revise') throw new Error(`${p.id}: diagnosis 는 revise 에서만 쓴다`)
}

const str = { type: 'string' }, bool = { type: 'boolean' }, list = items => ({ type: 'array', items })
const obj = (properties, required = Object.keys(properties)) => ({ type: 'object', properties, required })
const ISSUE = obj({ quote: str, problem: str, suggestion: str, severity: { type: 'string', enum: ['must', 'should', 'nit'] }, inFigure: { ...bool, description: '고칠 글자가 <svg> 안에 있으면 true. 캡션과 본문은 false' } })
const REVIEW = obj({ verdict: { ...str, description: '두 문장 이내의 솔직한 총평' }, issues: list(ISSUE) })
const PLAN = obj({ question: str, reader: str, outline: list(str), claims: list(obj({ claim: str, source: str, quote: str })), missing: { ...list(str), description: '근거를 못 찾아 쓸 수 없는 것' }, enough: { ...bool, description: '제목의 질문에 근거를 대고 답할 수 있는가' } })
const DRAFT = obj({ checksPass: bool, factErrors: list(str), notes: str })
const FIX = obj({ decisions: list(obj({ issue: str, action: { type: 'string', enum: ['applied', 'rejected'] }, reason: str })), checksPass: bool })
const CLEAN = obj({ clean: bool, fixedNow: list(str), remaining: { ...list(str), description: '본문·캡션·표에 남은 문제' }, forFigures: { ...list(str), description: '<svg> 안의 글자라 그림 단계에서 고칠 것. 그림 번호와 바꿀 글자를 적는다' }, checksPass: bool })
const DRAW = obj({ figures: list(obj({ n: { type: 'integer' }, point: { ...str, description: '독자가 알아야 할 것 한 문장' }, motion: str, textChanges: list(str), isNew: bool })), handled: { ...list(obj({ issue: str, action: { type: 'string', enum: ['applied', 'rejected'] }, reason: str })), description: '글 단계에서 넘어온 지적마다 답한 것' }, proseChanges: list(str), checksPass: bool, sheetsViewed: bool, warnings: list(str) })
const FIG_REVIEW = obj({ verdict: str, issues: list(obj({ figure: { type: 'integer' }, problem: str, suggestion: str, severity: { type: 'string', enum: ['must', 'should', 'nit'] } })), checksPass: bool, sheetsViewed: bool })
const CODES = ['S', 'E', 'W', 'O'].flatMap(a => [1, 2, 3, 4, 5].map(n => a + n))
const SCORE = obj({ items: { type: 'array', minItems: 20, maxItems: 20, items: obj({ code: { type: 'string', enum: CODES }, pass: bool, evidence: { ...str, description: '글에서 그대로 옮긴 문장' }, reason: str }) } })

const tool = `python3 "${skill}/assets/harness.py"`
const base = p => `작업 폴더: ${root}
맡은 글: ${p.path} (한글 파일명이라 Bash 로 읽는다)
본문만 보기: ${tool} text "${p.path}"
근거 자료: ${p.evidence?.length ? p.evidence.join(', ') : '글이 직접 링크한 문서와 저장소뿐'} (읽기만 한다)
git 쓰기 명령을 쓰지 않는다. 다른 에이전트가 다른 글을 함께 고치고 있을 수 있으니 맡은 글 말고는 고치지 않는다. 실험을 다시 돌리거나 클러스터·DB 에 명령을 보내지 않는다. 임시 파일은 ${runDir}/${p.id}/ 에만 만든다.${p.note ? '\n이 글에만 해당하는 메모: ' + p.note : ''}`
const VOICE = `말투 기준은 ${skill}/references/voice-guide.md 다. 처음부터 끝까지 먼저 읽고, 다른 문장 규칙보다 우선한다.`
const KEEP = `바꾸지 않는 것: 파일 이름, <style>, 모든 <svg>…</svg>, .obsv-code 블록, .obsv-series 블록, <!-- tags --> 주석, h2 번호와 「N편」「N절」 참조, 사실 숫자.
<svg> 안의 글자가 틀렸거나 본문과 다르면 그림 단계에서 고친다. 본문이나 캡션에 그림을 해명하는 문장을 넣지 않는다.
고칠 때는 python 으로 문자열을 바꾸고, 원문이 정확히 한 번 나오는지 assert 한다.`
// 첫 실전(k8s-32)에서 원문에 없던 짐작이 글쓴이 목소리로 들어갔다.
const OWN = '글쓴이가 하지 않은 말을 만들지 않는다. 원문과 근거에 없는 짐작·감상·경험은 「제 짐작이에요」라고 밝혀도 넣지 않는다.'
const AFTER = p => `끝나면 ${tool} check "${p.path}" 를 돌려 FAIL 이 없게 하고, ${tool} snapshot "${p.path}" "${runDir}/${p.id}" 로 지금 글을 남긴다.`
const BLIND = (p, but = '') => `읽기만 한다. ${runDir}/${p.id}/ 의 파일은 ${but}열지 않는다. 앞선 검사 결과나 몇 번째 원고인지 알려고 하지 않는다.`
// 있던 글을 다시 쓰면 문장은 좋아져도 조건이나 한계가 빠질 수 있다. 뜻을 보는 두 역할만 고치기 전 글과 비교한다.
const COMPARE = p => p.mode !== 'revise' ? '' : `
이 글은 이미 있던 글을 다시 쓴 것이다. 고치기 전 글: ${runDir}/${p.id}/v1${(p.path.match(/\.[^./]+$/) || [''])[0]} (${tool} text 로 읽는다). 문단마다 짝지어, 뜻·조건·한계가 달라졌거나 빠진 곳, 근거 없이 새로 들어간 문장, 1인칭 실험 기록이 교과서 말투로 바뀐 곳을 찾는다. 주어를 뺐거나 문장을 이은 것은 뜻이 같으면 문제가 아니다.`

const plan = p => agent(`${base(p)}

너는 기획자다. 주제: ${p.topic}
근거 자료를 읽고 글의 뼈대를 세운다. question 은 독자가 검색창에 칠 질문 하나, reader 는 그 질문을 할 사람이다. claims 에는 글이 말할 사실을 하나씩 적고, 그 사실이 나온 파일 위치나 주소(source)와 원문(quote)을 붙인다. 근거를 못 찾은 것은 claims 에 넣지 말고 missing 에 적는다. 기억으로 채우지 않는다. outline 은 독자가 궁금해할 순서로 쓴다.`,
  { label: `재료 ${p.id}`, phase: '재료', schema: PLAN })

const draft = (p, pl) => agent(p.mode === 'new'
  ? `${base(p)}
${VOICE}

너는 초안을 쓰는 글쓰기 에이전트다. ${skill}/../tistory-sketch-post/SKILL.md 를 읽고 그 형식과 템플릿대로 글을 ${p.path} 에 쓴다. 문장 규칙은 말투 기준을 따른다.
뼈대와 근거: ${JSON.stringify(pl)}
claims 에 있는 사실만 쓴다. missing 에 있는 것은 쓰지 않거나, 확인하지 못했다고 밝힌다. 실험의 조건과 한계를 문장에 남긴다.
다 쓴 뒤 처음부터 끝까지 다시 읽고, 입으로 말하기 어색한 문장을 고친다. ${AFTER(p)}`
  : `${base(p)}
${VOICE}

너는 이미 있는 글을 다시 쓰는 글쓰기 에이전트다. ${KEEP}
먼저 ${tool} snapshot "${p.path}" "${runDir}/${p.id}" 로 고치기 전 글을 남긴다. ${skill}/references/revise-guide.md 를 읽고 그대로 따른다. 사실을 근거 자료와 맞춰 보고, 말투 기준의 「고치는 방법」대로 문단을 통째로 새로 쓴다. 단어 몇 개만 바꾸면 번역체가 남는다. 마지막 절과 요약까지 같은 정성으로 쓴다. 원문과 근거에 없는 사실을 더하지 않는다. ${OWN} 원문이 틀렸으면 고치고 factErrors 에 근거와 함께 적는다.${p.diagnosis ? `
고치기 전 글을 채점한 기록: ${p.diagnosis} 를 먼저 읽고, 탈락한 항목을 이번에 채운다. 채울 사실은 원문과 근거 자료에서만 찾는다. 근거가 없어 못 채운 항목은 지어내지 말고 notes 에 이유를 적는다. 기록이 지금 글과 맞지 않으면 따르지 않는다.` : ''}
${AFTER(p)}`, { label: `초안 ${p.id}`, phase: '초안', schema: DRAFT })

const ROLES = {
  국문학자: p => `너는 국문학자이자 우리말 교열자다. ${BLIND(p)} 근거 자료와 고치기 전 글도 보지 않는다. 원문을 알면 어색한 문장도 이해돼 버리기 때문이다.
한국인이 처음부터 한국어로 쓴 글처럼 읽히는지 모든 문장을 본다. 찾을 것: 번역투, 무생물 주어, 명사로 굳힌 설명, 같은 길이로 끊기는 단문, 되풀이하는 주어, 사전식 용어 풀이, 주어와 서술어가 안 맞는 문장, 어색한 조사와 낱말 짝, 같은 어미의 반복, 늘어진 문장, 비유, 엠대시, 한 번에 뜻이 안 들어오는 문장, 맞춤법과 띄어쓰기.
must 는 누가 봐도 번역체이거나 비문인 것, should 는 읽다가 걸리는 것, nit 은 취향이다. suggestion 에는 바꿀 문장을 끝까지 쓴다.`,
  '사실 검수자': p => `너는 이 글을 쓰지 않은 사실 검수자다. ${BLIND(p, p.mode === 'revise' ? '고치기 전 글(v1) 말고는 ' : '')} 문장이 예쁜지는 보지 않는다.${COMPARE(p)}
숫자·버전·시각·순서·횟수·인용·링크와 단정하는 문장을 근거 자료에서 하나씩 찾아 맞춰 본다. 특히 볼 것: 조건과 한계가 빠져 일반 명제가 된 문장, 「만·모두·항상·한 번도」, 원인과 결과, 본문과 그림·표·요약이 서로 다른 곳, 근거를 찾을 수 없는 문장. 뜻이 틀린 것은 must, 흐려진 것은 should 다. 근거를 못 찾았으면 틀렸다고 단정하지 말고 못 찾았다고 적는다.`,
  '시니어 편집자': p => `너는 기술 매체에서 오래 일한 시니어 편집자다. ${BLIND(p)} 문장 교열과 숫자 대조는 다른 사람이 한다.
글 전체를 본다: 독자가 제목에서 기대한 답을 얻는가, 논리가 건너뛰거나 앞뒤가 부딪치는 곳, 근거 없이 단정한 곳, 설명 없이 나온 용어, 빼도 되거나 자리가 잘못된 절.
약점을 개수 제한 없이 찾은 대로 모두, 심각한 것부터 적는다. 독자를 틀리게 하거나 글의 목적을 무너뜨리면 must, 아쉬우면 should, 취향이면 nit 이다.`,
}
const TAIL = '지적마다 원문을 그대로 인용한다. 고칠 글자가 <svg> 안에 있으면 inFigure 를 true 로 적는다. 개수를 채우려고 멀쩡한 곳을 고르지 않는다. 글 파일은 고치지 않는다.'
const critique = p => parallel(Object.entries(ROLES).map(([who, prompt]) => () =>
  agent(`${base(p)}\n\n${prompt(p)}\n${TAIL}`, { label: `${who} ${p.id}`, phase: '비평', schema: REVIEW }).then(r => r && { who, ...r })))

const score = (p, phase) => agent(`${base(p)}

너는 채점만 하는 평가자다. 이 글을 쓰거나 비평하지 않았다. ${BLIND(p)}
${skill}/references/rubric.md 의 20개 항목을 하나씩 판정한다. 항목마다 글에서 문장을 그대로 인용하고, 인용으로 뒷받침하지 못하면 pass 는 false 다. E2 는 단정하는 문장 5개를 직접 골라 근거와 맞춰 보고 무엇을 골랐는지 reason 에 적는다. <svg> 안의 글자는 그림 단계에서 따로 보니 그것 때문에 탈락시키지 않는다. 잘 읽힌다는 인상으로 점수를 주지 않는다. 총점과 합격 여부는 적지 않는다. 계산은 코드가 한다.`,
  { label: `채점 ${p.id}`, phase, schema: SCORE })

// 합산은 코드가 한다. 항목이 빠지거나 겹치면 점수를 만들지 않고 valid: false 로 남긴다.
const tally = r => {
  const items = r?.items || [], valid = items.length === 20 && new Set(items.map(i => i.code)).size === 20
  const axis = { S: 0, E: 0, W: 0, O: 0 }
  items.forEach(i => { if (i.pass && i.evidence.trim()) axis[i.code[0]]++ })
  return { valid, axis, sum: valid ? Object.values(axis).reduce((a, b) => a + b, 0) : null, pass: valid && Object.values(axis).every(v => v >= 4), failed: items.filter(i => !i.pass || !i.evidence.trim()) }
}

const refine = (p, issues, round) => agent(`${base(p)}
${VOICE}

너는 지적을 반영하는 퇴고 에이전트다. ${KEEP}
지적 ${issues.length}건: ${JSON.stringify(issues)}
하나도 빠뜨리지 않고 applied 나 rejected 로 답한다. 지적이 틀렸으면 고치지 말고 근거와 함께 거절한다. 근거가 없어서 못 채우는 항목은 지어내지 말고 거절한다. 두 지적이 부딪치면 사실이 문장보다 먼저다. 지적받은 자리만 갈아 끼우지 말고 앞뒤 문장까지 이어 읽으며 고친다.
${OWN}
독자에게 필요한 설명이면 글이 길어져도 된다. 다만 앞에서 한 말을 되풀이하는 문장은 뺀다.
${AFTER(p)}`, { label: `퇴고 ${p.id} ${round}`, phase: '퇴고', schema: FIX })

const recheck = (p, musts, fix) => agent(`${base(p)}
${VOICE}

너는 마지막 재검 담당이다. 이 글을 쓰거나 고친 사람이 아니다. ${KEEP}
지금 글을 처음부터 끝까지 읽고, 아래 must 가 모두 풀렸는지, 거절한 이유가 근거와 맞는지, 고치면서 근거 없는 문장이 새로 들어가지 않았는지 본다.${COMPARE(p)}
must: ${JSON.stringify(musts)}
거절한 것: ${JSON.stringify((fix?.decisions || []).filter(d => d.action === 'rejected'))}
${OWN} 이미 들어가 있으면 지운다.
남은 문제는 근거를 확인한 것만 직접 고친다. 확신이 없으면 고치지 말고 remaining 에 적는다. <svg> 안의 글자는 여기서 못 고치니 remaining 이 아니라 forFigures 에 적고, 그것만 남았으면 clean 은 true 다. 본문에 must 가 하나라도 남았으면 clean 은 false 다. ${AFTER(p)}`,
  { label: `재검 ${p.id}`, phase: '재검', schema: CLEAN })

// 퇴고와 재검에서 새로 생긴 문장은 아무도 처음 보는 눈으로 읽지 않았다. 국문학자가 고친 글만 다시 읽는다.
const reread = p => agent(`${base(p)}\n\n${ROLES.국문학자(p)}\n${TAIL}`, { label: `국문학자 재독 ${p.id}`, phase: '재검', schema: REVIEW })

// 통과한 뒤에도 재독에서 읽다가 걸린 문장은 남는다. 그 자리만 고치고 끝낸다. left 는 지적 목록이거나 그 목록을 적은 파일 경로다.
const finish = (p, left) => agent(`${base(p)}
${VOICE}

너는 통과한 글의 문장을 마지막으로 다듬는 편집자다. ${KEEP}
국문학자가 마지막으로 읽고 남긴 지적: ${typeof left === 'string' ? left + ' 파일에 있다. 먼저 읽는다' : JSON.stringify(left)}
하나도 빠뜨리지 않고 applied 나 rejected 로 답한다. must 와 should 는 고치고 nit 은 더 나아질 때만 받는다. 제안 문장을 그대로 붙이지 말고 앞뒤와 이어 읽는다. 제안이 사실·조건·말의 세기를 바꾸면 뜻을 지키는 다른 문장으로 고친다. 같은 내용이 요약·표·캡션에 있으면 함께 맞춘다. 지적받지 않은 문장은 건드리지 않는다. svg 안의 글자는 그림 단계의 몫이다.
${OWN}
${AFTER(p)}`, { label: `마무리 ${p.id}`, phase: '재검', schema: FIX })
const polish = async (p, done, left) => {
  if (typeof left !== 'string' && !left.some(i => i.severity !== 'nit')) return { ...done, left }
  const f = await finish(p, left)
  if (!f) return { ...done, status: 'stopped', left, why: '마무리가 끝나지 않았다' }
  const out = { ...done, finish: f, left: f.decisions.filter(d => d.action === 'rejected') }
  return f.checksPass ? out : { ...out, status: 'needs-human', why: '마무리한 글이 기계 검사에서 떨어졌다' }
}
// 점수와 재검을 이미 통과했는데 문장만 걸리면 한 바퀴를 다 돌지 않는다. 그 문장만 고치고 국문학자만 다시 읽는다.
// <svg> 안의 글자는 글 단계에서 못 고친다. 글을 막지 않게 떼어 그림 단계로 넘긴다.
const textOnly = (log_, from, issues) => {
  log_.forFigures.push(...issues.filter(i => i.inFigure).map(i => ({ from, ...i })))
  return issues.filter(i => !i.inFigure)
}
// 채점에서 떨어진 항목 중 문장(W)이 아닌 것은 facts 로 온다. 사실이나 설명을 고쳐야 하니 첫 번에는 퇴고 담당이 고치고 재검 담당이 근거와 맞춰 본다.
const lightRound = async (p, log_, issues, facts = []) => {
  log_.light = []
  const tries = facts.length ? 3 : 2
  for (let k = 1; k <= tries; k++) {
    const withFacts = k === 1 && facts.length > 0
    if (withFacts) issues = [...issues, ...facts]
    const fix = withFacts ? await refine(p, issues, '남은 항목') : await finish(p, issues)
    if (!fix) return { ...log_, left: issues, why: '문장 고치기가 끝나지 않았다' }
    if (!fix.checksPass) return { ...log_, status: 'needs-human', finish: fix, left: issues, why: '문장을 고친 글이 기계 검사에서 떨어졌다' }
    const step = { finish: fix }
    log_.light.push(step)
    if (withFacts) {
      log_.unfixed = fix.decisions.filter(d => d.action === 'rejected')
      step.unanswered = Math.max(0, issues.length - fix.decisions.length)
      const check = step.check = await recheck(p, issues.filter(i => i.severity === 'must'), fix)
      if (!check) return { ...log_, left: issues, why: '남은 항목을 고친 뒤 재검이 끝나지 않았다' }
      log_.forFigures.push(...(check.forFigures || []).map(problem => ({ from: '재검', problem })))
      if (!check.clean || !check.checksPass) return { ...log_, status: 'needs-human', why: '채점에서 떨어진 항목을 고친 뒤에도 재검에 걸렸다', left: check.remaining.map(problem => ({ from: '재검', quote: '', problem, suggestion: '근거를 확인하고 고친다', severity: 'must' })) }
    }
    const again = step.reread = await reread(p)
    if (!again) return { ...log_, left: issues, why: '문장을 고친 뒤 국문학자 재독이 끝나지 않았다' }
    const text = textOnly(log_, '국문학자 재독', again.issues)
    log(`${p.id} ${withFacts ? '남은 항목까지' : '문장만'} ${k}번 고침 · 재독 must ${text.filter(i => i.severity === 'must').length}`)
    if (!text.some(i => i.severity === 'must')) return polish(p, { ...log_, status: 'pass' }, text)
    issues = text
  }
  return { ...log_, status: 'needs-human', why: `문장을 ${tries}번 고쳐도 must 가 남았다`, left: issues }
}

const FIG = p => `그림 지침은 ${skill}/references/figure-guide.md 다. 처음부터 끝까지 먼저 읽고 그대로 따른다. 지침 속 파일은 ${skill}/ 에 있고 읽기만 한다. 그림 글자의 말투는 ${skill}/references/voice-guide.md 를 따른다.
그림 검사: ${tool} figs "${p.path}" "${runDir}/${p.id}"  (장면 모음은 "${runDir}/${p.id}/shots/" 에 생긴다)`
const NOTES = notes => !notes.length ? '' : `
글을 고치다가 그림 단계로 넘긴 지적: ${typeof notes === 'string' ? notes + ' 파일에 있다. 먼저 읽는다' : JSON.stringify(notes)}`
const drawFigures = (p, notes) => agent(`${base(p)}
${FIG(p)}

너는 기술 글의 그림을 그리는 사람이다. 먼저 ${tool} figbase "${p.path}" "${runDir}/${p.id}" 로 고치기 전 글을 남긴다. 본문을 처음부터 끝까지 읽고, 그림마다 독자가 알아야 할 것을 한 문장으로 정한 뒤 글자와 움직임을 만든다. 본문은 이미 통과했으니 캡션과 새 그림 앞뒤 문장 말고는 고치지 않는다. 새 그림이 꼭 필요한지도 판단한다. 지침 5절의 확인을 모두 하고, 장면 모음을 눈으로 본 뒤 어색하면 다시 고친다.${NOTES(notes)}${notes.length ? '\n넘어온 지적은 하나도 빠뜨리지 않고 handled 에 답한다. 같은 지적이 겹치면 한 번만 답한다. 그림을 해명하던 캡션이나 본문 문장이 있으면 그림을 고친 뒤 함께 뺀다.' : ''}`,
  { label: `그리기 ${p.id}`, phase: '그림', schema: DRAW })
const reviewFigures = (p, n, notes) => agent(`${base(p)}
${FIG(p)}

너는 이 그림을 그리지 않은 독립 검수자다. 글 파일은 읽기만 하고, 앞선 검수가 있었는지 알려고 하지 않는다. 본문과 그림 글자를 하나씩 대조하고 고치기 전 글("${runDir}/${p.id}/before-fig.html")과도 비교한다. 의심스러운 사실은 근거 자료를 연다. 그림 검사를 직접 다시 돌리고 장면 모음을 Read 로 모두 본다.
찾을 것: 본문과 다른 글자, 근거 없는 순서나 인과를 만드는 움직임, 중간 장면만 봤을 때 틀린 뜻, 멈춘 상태에서 빠진 것, 겹침·잘림·빈 상자, 너무 빨라 읽을 수 없는 곳, 뜻 없이 움직이는 것, 번역투 글자, 남은 내부 파일 이름, 필요 없는 새 그림. 틀린 것은 must, 이해를 방해하는 것은 should 다. 개수를 채우지 않는다.${NOTES(notes)}${notes.length ? '\n이 지적들이 지금 그림에서 풀렸는지도 본다. 근거와 맞춰 보니 지적이 틀렸으면 문제 삼지 않는다.' : ''}`,
  { label: `그림 검수 ${p.id} ${n}`, phase: '그림', schema: FIG_REVIEW })
const fixFigures = (p, review, n) => agent(`${base(p)}
${FIG(p)}

너는 그림 검수 결과를 반영하는 편집자다. 검수 결과: ${JSON.stringify(review)}
하나도 빠뜨리지 않고 applied 나 rejected 로 답한다. 거절하려면 근거를 적는다. 끝나면 지침 5절의 확인을 처음부터 다시 하고 장면 모음을 모두 눈으로 본다.`,
  { label: `그림 고치기 ${p.id} ${n}`, phase: '그림', schema: FIX })

const figures = async (p, notes) => {
  const left = notes.length ? { left: notes } : {}
  if (p.figures === 'off') return { status: 'skipped', why: '이번에는 그림을 빼고 돌렸다', ...left }
  if (!/\.html?$/i.test(p.path)) return { status: 'skipped', why: 'HTML 글이 아니라 그림 단계가 없다', ...left }
  const out = { status: 'stopped', draw: await drawFigures(p, notes), reviews: [], fixes: [] }
  if (!out.draw) return { ...out, why: '그리기가 끝나지 않았다' }
  for (let n = 1; n <= maxRounds + 1; n++) {
    const v = await reviewFigures(p, n, notes)
    if (!v) return { ...out, why: '그림 검수가 끝나지 않았다' }
    out.reviews.push(v)
    if (!v.issues.some(i => i.severity !== 'nit') && v.checksPass && v.sheetsViewed) return { ...out, status: 'pass' }
    if (n > maxRounds) break
    const f = await fixFigures(p, v, n)
    if (!f) return { ...out, why: '그림 고치기가 끝나지 않았다' }
    out.fixes.push(f)
  }
  const last = out.reviews.at(-1), blocked = last.issues.some(i => i.severity === 'must') || !last.checksPass || !last.sheetsViewed
  return { ...out, status: blocked ? 'needs-human' : 'pass', left: last.issues, ...(blocked && { why: '그림에 고칠 것이 남았다' }) }
}

const fromScore = t => t.failed.map(i => ({ from: '채점', quote: i.evidence, problem: `${i.code} 탈락: ${i.reason}`, suggestion: '항목을 채우도록 고친다', severity: i.code === 'E2' ? 'must' : 'should' })) // E2 는 사실이 틀렸다는 판정이라 총점이 높아도 넘기지 않는다
const SHOULD_LIMIT = 5 // 재독에서 걸리는 문장이 이보다 많으면, 남은 바퀴가 있을 때 문장을 고치고 다시 읽는다
const run = async p => {
  const done = await runText(p)
  if (done.status !== 'pass') return done
  done.figures = await figures(p, p.forFigures || done.forFigures)
  if (['pass', 'skipped'].includes(done.figures.status)) return done
  return { ...done, status: done.figures.status, text: 'pass', why: `글은 통과했고 그림에서 멈췄다: ${done.figures.why}` }
}
const runText = async p => {
  const log_ = { id: p.id, mode: p.mode, status: 'stopped', rounds: [], forFigures: [] }
  const stop = why => ({ ...log_, why })
  if (p.mode === 'figures') return p.left ? polish(p, { ...log_, status: 'pass' }, p.left) : { ...log_, status: 'pass' }
  if (p.mode === 'new') {
    log_.plan = await plan(p)
    if (!log_.plan) return stop('재료 단계가 끝나지 않았다')
    if (!log_.plan.enough) return stop(`근거가 모자란다: ${log_.plan.missing.join(' / ')}`)
  }
  if (p.mode === 'new' || p.mode === 'revise') {
    log_.draft = await draft(p, log_.plan)
    if (!log_.draft) return stop('초안 단계가 끝나지 않았다')
  }
  const [critics, first] = await parallel([() => critique(p), () => score(p, '채점')])
  log_.critics = critics; log_.score1 = { ...tally(first), items: first?.items }
  const missing = Object.keys(ROLES).filter(w => !(critics || []).some(c => c?.who === w))
  if (missing.length) return stop(`비평이 빠졌다: ${missing.join(', ')}`)
  if (!log_.score1.valid) return stop('채점이 끝나지 않았다')
  log(`${p.id} 1차 ${log_.score1.sum}/20 · must ${critics.flatMap(c => c.issues).filter(i => i.severity === 'must').length}건`)
  if (p.mode === 'probe') return { ...log_, status: 'probed', caught: !log_.score1.pass || critics.some(c => c.issues.some(i => i.severity === 'must')) }

  let issues = [...critics.flatMap(c => textOnly(log_, c.who, c.issues).map(i => ({ from: c.who, ...i }))), ...fromScore(log_.score1)], prev = log_.score1
  for (let n = 1; n <= maxRounds; n++) {
    const fix = await refine(p, issues, n)
    if (!fix) return stop(`${n}차 퇴고가 끝나지 않았다`)
    const check = await recheck(p, issues.filter(i => i.severity === 'must'), fix)
    if (!check) return stop(`${n}차 재검이 끝나지 않았다`)
    // 재검 담당이 글을 고칠 수 있으므로 두 사람은 재검이 끝난 뒤에 읽는다
    const [raw, again] = await parallel([() => score(p, '재검'), () => reread(p)])
    const now = { ...tally(raw), items: raw?.items }
    log_.rounds.push({ n, given: issues.length, unanswered: Math.max(0, issues.length - fix.decisions.length), fix, check, score: now, reread: again })
    if (!now.valid) return stop(`${n}차 재채점이 끝나지 않았다`)
    if (!again) return stop(`${n}차 국문학자 재독이 끝나지 않았다`)
    const text = textOnly(log_, '국문학자 재독', again.issues), count = v => text.filter(i => i.severity === v).length
    log_.forFigures.push(...(check.forFigures || []).map(problem => ({ from: '재검', problem })))
    log(`${p.id} ${n + 1}차 ${now.sum}/20 · 재검 ${check.clean ? '깨끗함' : '남음'} · 재독 must ${count('must')} should ${count('should')}`)
    if (now.pass && check.clean && check.checksPass) {
      // 통과한 점수에도 떨어진 항목은 남는다. 문장 항목(W)은 문장과 함께 고치고, 나머지는 고친 뒤 재검까지 받는다.
      const [w, rest] = [f => f.code[0] === 'W', f => f.code[0] !== 'W'].map(k => fromScore({ failed: now.failed.filter(k) }))
      const left = [...text, ...w]
      if (!rest.length && !count('must') && (count('should') <= SHOULD_LIMIT || n === maxRounds)) return polish(p, { ...log_, status: 'pass' }, left)
      return lightRound(p, log_, left, rest)
    }
    issues = [...text.map(i => ({ from: '국문학자 재독', ...i })), ...fromScore(now), ...check.remaining.map(r => ({ from: '재검', quote: '', problem: r, suggestion: '근거를 확인하고 고친다', severity: 'must' }))]
    if (n > 1 && !now.pass && now.sum <= prev.sum) return { ...log_, status: 'needs-human', why: '한 바퀴 더 돌아도 점수가 오르지 않았다', left: issues }
    prev = now
  }
  return { ...log_, status: 'needs-human', why: `${maxRounds}바퀴 안에 통과하지 못했다`, left: issues }
}
return (await pipeline(posts, run)).map((r, i) => r || { id: posts[i].id, status: 'stopped', why: '실행 중 오류로 끝났다' })
