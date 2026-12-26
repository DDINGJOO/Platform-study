// 에이전트를 부르지 않고 harness.js 의 흐름만 시험한다: node dry-run.mjs
import { readFileSync } from 'node:fs'
const src = readFileSync(new URL('../harness.js', import.meta.url), 'utf8').replace('export const meta', 'const meta')
const AF = Object.getPrototypeOf(async function () {}).constructor
const parallel = fs => Promise.all(fs.map(f => Promise.resolve().then(f).catch(() => null)))
const pipeline = (xs, f) => Promise.all(xs.map(x => Promise.resolve(f(x)).catch(e => (errs.push(e.message), null))))
const CODES = ['S', 'E', 'W', 'O'].flatMap(a => [1, 2, 3, 4, 5].map(n => a + n))
const sheet = (bad = [], n = 20) => ({ items: CODES.slice(0, n).map(c => ({ code: c, pass: !bad.includes(c), evidence: '인용', reason: 'r' })) })
let errs = [], calls = []
const go = async (post, over = {}, extra = {}) => {
  errs = []; calls = []; const seen = {}
  const agent = async (prompt, o) => {
    const k = o.label.split(` ${post.id}`)[0]; calls.push(k); seen[k] = (seen[k] || 0) + 1
    if (k in over) { const v = over[k]; return typeof v === 'function' ? v(seen[k], prompt) : v }
    if (k === '재료') return { question: 'q', reader: 'r', outline: [], claims: [], missing: [], enough: true }
    if (k === '초안') return { checksPass: true, factErrors: [], notes: '' }
    if (k === '채점') return sheet()
    if (k === '마무리') return { decisions: [], checksPass: true }
    if (k === '퇴고') return { decisions: [], checksPass: true }
    if (k === '재검') return { clean: true, fixedNow: [], remaining: [], checksPass: true }
    if (k === '그리기') return { figures: [], proseChanges: [], checksPass: true, sheetsViewed: true, warnings: [] }
    if (k === '그림 고치기') return { decisions: [], checksPass: true }
    return { verdict: 'v', issues: [], checksPass: true, sheetsViewed: true }
  }
  const [r] = await new AF('agent', 'parallel', 'pipeline', 'log', 'phase', 'args', src)(agent, parallel, pipeline, () => {}, () => {}, { posts: [post], root: '/r', skill: '/s', runDir: '/run', ...extra })
  return r
}
let bad = 0
const t = (name, ok) => { console.log(ok ? 'ok  ' : 'FAIL', name); if (!ok) bad++ }
const P = { id: 'x', path: '/p.html', mode: 'review' }, N = { ...P, mode: 'new', topic: 't', evidence: ['e'] }
const must = { verdict: 'v', issues: [{ quote: 'q', problem: 'p', suggestion: 's', severity: 'must' }] }
let r = await go(P); t('흠이 없으면 한 바퀴 만에 통과', r.status === 'pass' && r.rounds.length === 1)
r = await go(N); t('새 글은 재료와 초안부터', r.status === 'pass' && calls[0] === '재료' && calls[1] === '초안')
r = await go(N, { 재료: { missing: ['x'], enough: false, claims: [] } }); t('근거가 모자라면 초안을 쓰지 않고 멈춤', r.status === 'stopped' && !calls.includes('초안'))
r = await go(P, { 국문학자: null }); t('비평 하나가 빠지면 통과로 치지 않음', r.status === 'stopped' && r.why.includes('국문학자') && !calls.includes('퇴고'))
r = await go(P, { 채점: () => sheet([], 19) }); t('채점 항목이 빠지면 점수를 만들지 않음', r.status === 'stopped' && r.score1.sum === null)
r = await go(P, { 채점: () => { const s = sheet(); s.items[3].evidence = ' '; return s } }); t('인용이 없으면 0점', r.score1.axis.S === 4)
r = await go(P, { 채점: () => sheet(['E1', 'E2']) }); t('총점 18이어도 한 축이 3점이면 미달', r.score1.sum === 18 && !r.score1.pass && r.status === 'needs-human')
r = await go(P, { 채점: n => n < 3 ? sheet(['E1', 'E2']) : sheet() }); t('두 바퀴째에 통과', r.status === 'pass' && r.rounds.length === 2)
r = await go(P, { 채점: n => sheet(['E1', 'E2'], 20) }, { maxRounds: 5 }); t('점수가 안 오르면 끝까지 돌지 않고 사람에게', r.status === 'needs-human' && r.rounds.length === 2)
r = await go(P, { 재검: { clean: false, fixedNow: [], remaining: ['남은 것'], checksPass: true } }); t('점수가 만점이어도 must 가 남으면 통과 아님', r.status === 'needs-human')
r = await go(P, { 재검: { clean: true, fixedNow: [], remaining: [], checksPass: false } }); t('기계 검사에서 떨어지면 통과 아님', r.status === 'needs-human')
let got; r = await go(P, { '시니어 편집자': must, 퇴고: (n, p) => (got ??= p, { decisions: [], checksPass: true }) }); t('편집자 지적이 퇴고로 넘어가고 답이 없는 지적을 셈', got.includes('"from":"시니어 편집자"') && r.rounds[0].unanswered === 1)
r = await go({ ...P, mode: 'probe' }, { 채점: () => sheet(CODES) }); t('역검증은 고치지 않고 판정만', r.status === 'probed' && r.caught && !calls.includes('퇴고'))
r = await go({ ...P, mode: 'probe' }); t('약한 글이 그대로 지나가면 못 잡았다고 남김', r.status === 'probed' && !r.caught)
r = await go(P, { 퇴고: () => { throw new Error('한도') } }); t('도중에 죽어도 실패로 남음', r.status === 'stopped')
let threw = 0; for (const p of [{ ...P, mode: 'x' }, { ...N, evidence: [] }]) await go(p).catch(() => threw++); t('잘못된 입력은 시작 전에 거절', threw === 2)
const many = n => ({ verdict: 'v', issues: Array(n).fill({ quote: 'q', problem: 'p', suggestion: 's', severity: 'should' }) })
r = await go(P); t('재검 담당이 고친 뒤에 국문학자가 다시 읽음', calls.indexOf('국문학자 재독') > calls.indexOf('재검'))
r = await go(P, { '국문학자 재독': must }); t('채점이 만점이어도 재독에서 must 가 나오면 통과 아님', r.status === 'needs-human' && !calls.includes('그리기'))
r = await go(P, { 채점: n => n < 3 ? sheet(['E1', 'E2']) : sheet(), '국문학자 재독': n => n === 1 ? must : { verdict: 'v', issues: [] }, 퇴고: (n, p) => (n === 2 && (got = p), { decisions: [], checksPass: true }) }); t('점수가 모자라면 재독 지적까지 들고 한 바퀴를 다 돎', r.status === 'pass' && r.rounds.length === 2 && got.includes('"from":"국문학자 재독"'))
const times = k => calls.filter(c => c === k).length
r = await go(P, { '국문학자 재독': n => n === 1 ? must : { verdict: 'v', issues: [] }, 마무리: (n, p) => (got = p, { decisions: [], checksPass: true }) }); t('점수를 넘겼으면 남은 문장만 고치고 국문학자만 다시 읽음', r.status === 'pass' && r.rounds.length === 1 && r.light.length === 1 && times('퇴고') === 1 && times('채점') === 2 && times('재검') === 1 && times('국문학자 재독') === 2 && got.includes('"severity":"must"'))
r = await go(P, { '국문학자 재독': n => many(n === 1 ? 6 : 0) }); t('걸리는 문장이 여섯이어도 문장만 고치고 다시 읽음', r.status === 'pass' && r.rounds.length === 1 && times('마무리') === 1 && times('국문학자 재독') === 2)
r = await go(P, { 재검: n => ({ clean: n > 1, fixedNow: [], remaining: n > 1 ? [] : ['남은 것'], checksPass: true }), '국문학자 재독': n => many(n === 1 ? 6 : 0) }); t('재검에서 사실 문제가 남으면 점수가 높아도 한 바퀴를 다 돎', r.status === 'pass' && r.rounds.length === 2 && times('퇴고') === 2 && !r.light)
r = await go(P, { 채점: n => n < 2 ? sheet() : sheet(['W2']), '국문학자 재독': n => n === 1 ? must : { verdict: 'v', issues: [] }, 마무리: (n, p) => (got = p, { decisions: [], checksPass: true }) }); t('문장 항목만 떨어졌으면 재검 없이 문장만 고침', r.status === 'pass' && got.includes('W2 탈락') && times('퇴고') === 1 && times('재검') === 1)
const last = (bad, over = {}) => go(P, { 채점: n => n < 2 ? sheet() : sheet(bad), 퇴고: (n, p) => (got = p, { decisions: [], checksPass: true }), ...over })
r = await last(['E2']); t('점수를 넘겼어도 사실이 틀렸다는 판정이 있으면 고치고 재검받음', r.status === 'pass' && times('퇴고') === 2 && times('재검') === 2 && times('채점') === 2 && got.includes('E2 탈락') && got.includes('"severity":"must"'))
r = await last(['E2'], { 재검: n => ({ clean: n < 2, fixedNow: [], remaining: n < 2 ? [] : ['날짜가 틀리다'], checksPass: true }) }); t('틀린 사실이 재검에서도 남으면 통과 아님', r.status === 'needs-human' && r.left.some(i => i.problem === '날짜가 틀리다') && !calls.includes('그리기'))
r = await last(['E2'], { 재검: n => n < 2 ? { clean: true, fixedNow: [], remaining: [], checksPass: true } : null }); t('사실을 고친 뒤 재검이 끊기면 통과 아님', r.status === 'stopped' && !calls.includes('그리기'))
r = await last(['E2'], { '국문학자 재독': n => n === 2 ? must : { verdict: 'v', issues: [] } }); t('사실을 고친 문장도 국문학자가 다시 읽음', r.status === 'pass' && times('국문학자 재독') === 3 && times('마무리') === 1)
r = await last(['S4', 'W2'], { 퇴고: (n, p) => (got = p, { decisions: n > 1 ? [{ quote: 'S4', action: 'rejected', reason: '근거 없음' }] : [], checksPass: true }) }); t('설명이 모자란 항목도 고치게 하고 거절하면 이유를 남김', r.status === 'pass' && got.includes('S4 탈락') && got.includes('W2 탈락') && r.unfixed.length === 1 && r.unfixed[0].reason === '근거 없음')
r = await go(P, { '국문학자 재독': must }); t('문장만 두 번 고쳐도 must 가 남으면 사람에게', r.status === 'needs-human' && r.light.length === 2 && r.left.length === 1)
r = await go(P, { '국문학자 재독': n => n === 1 ? must : null }); t('확인하는 재독이 빠지면 통과로 치지 않음', r.status === 'stopped' && !calls.includes('그리기'))
r = await go(P, { '국문학자 재독': must, 마무리: { decisions: [], checksPass: false } }); t('문장을 고친 글이 기계 검사에서 떨어지면 통과 아님', r.status === 'needs-human' && !calls.includes('그리기'))
r = await go(P, { '국문학자 재독': null }); t('재독이 빠지면 통과로 치지 않음', r.status === 'stopped' && r.why.includes('재독'))
r = await go(P); t('글이 통과한 뒤에만 그림으로 감', r.figures.status === 'pass' && calls.at(-2) === '그리기' && calls.at(-1) === '그림 검수')
const fig = sev => ({ verdict: 'v', issues: [{ figure: 1, problem: 'p', suggestion: 's', severity: sev }], checksPass: true, sheetsViewed: true })
r = await go(P, { '그림 검수': n => n === 1 ? fig('must') : { ...fig('nit') } }); t('그림을 고치면 다시 검수받음', r.status === 'pass' && r.figures.reviews.length === 2 && r.figures.fixes.length === 1)
r = await go(P, { '그림 검수': fig('must') }); t('그림에 must 가 남으면 글만 통과로 남김', r.status === 'needs-human' && r.text === 'pass')
r = await go(P, { '그림 검수': { verdict: 'v', issues: [], checksPass: true, sheetsViewed: false } }); t('장면을 보지 않은 검수는 통과로 치지 않음', r.status === 'needs-human')
r = await go(P, { 그리기: null }); t('그리기가 끊기면 실패로 남음', r.status === 'stopped' && r.text === 'pass')
r = await go({ ...P, figures: 'off' }); t('그림을 빼면 뺐다고 남김', r.status === 'pass' && r.figures.status === 'skipped' && !calls.includes('그리기'))
r = await go({ ...P, path: '/p.md' }); t('HTML 이 아니면 그림 단계를 건너뜀', r.figures.status === 'skipped')
r = await go({ ...P, mode: 'figures' }); t('그림만 돌리는 모드', r.status === 'pass' && calls[0] === '그리기')
const seenBy = {}; const keep = k => (n, p) => (seenBy[k] = p, k === '재검' ? { clean: true, fixedNow: [], remaining: [], checksPass: true } : { verdict: 'v', issues: [] })
const watch = { 국문학자: keep('국문학자'), '사실 검수자': keep('사실 검수자'), '시니어 편집자': keep('시니어 편집자'), 재검: keep('재검'), '국문학자 재독': keep('국문학자 재독') }
r = await go({ ...P, mode: 'revise' }, watch); t('다시 쓴 글은 사실 검수자와 재검 담당만 고치기 전 글과 비교', r.status === 'pass' && ['사실 검수자', '재검'].every(k => seenBy[k].includes('/run/x/v1.html')) && ['국문학자', '시니어 편집자', '국문학자 재독'].every(k => !seenBy[k].includes('v1')))
r = await go(P, watch); t('비평부터 시작하면 비교할 옛 글이 없다', Object.values(seenBy).every(p => !p.includes('v1')))
let own = {}; r = await go({ ...P, mode: 'revise' }, { 초안: (n, p) => (own.초안 = p, { checksPass: true, factErrors: [], notes: '' }), 퇴고: (n, p) => (own.퇴고 = p, { decisions: [], checksPass: true }), 재검: (n, p) => (own.재검 = p, { clean: true, fixedNow: [], remaining: [], checksPass: true }) })
t('글을 고치는 셋 모두 글쓴이의 말을 지어내지 말라는 지시를 받음', ['초안', '퇴고', '재검'].every(k => own[k].includes('글쓴이가 하지 않은 말')))
let got2 = {}; const spy = Object.fromEntries(['초안', '국문학자', '사실 검수자', '시니어 편집자', '채점', '퇴고', '재검', '국문학자 재독'].map(k => [k, (n, p) => (got2[k] = p, k === '초안' ? { checksPass: true, factErrors: [], notes: '' } : k === '채점' ? sheet() : k === '퇴고' ? { decisions: [], checksPass: true } : k === '재검' ? { clean: true, fixedNow: [], remaining: [], checksPass: true } : { verdict: 'v', issues: [] })]))
r = await go({ ...P, mode: 'revise', diagnosis: '/run/x/diagnosis.md' }, spy); t('옛 글을 채점한 기록은 초안 담당만 봄', r.status === 'pass' && got2.초안.includes('/run/x/diagnosis.md') && Object.entries(got2).every(([k, p]) => k === '초안' || !p.includes('diagnosis')))
r = await go({ ...P, mode: 'revise' }, spy); t('채점한 기록이 없으면 말하지 않음', !got2.초안.includes('채점한 기록'))
threw = 0; await go({ ...P, diagnosis: '/run/x/diagnosis.md' }).catch(() => threw++); t('다시 쓰는 글이 아니면 채점한 기록을 받지 않음', threw === 1)
let base; r = await go({ id: 'x', path: 'a/p.html', note: '글 메모' }, { '사실 검수자': (n, p) => (base = p, { verdict: 'v', issues: [] }) }, { common: { mode: 'review', evidence: ['/e'], note: '공통 메모', figures: 'off' } })
t('공통 값과 글마다 적은 값을 합침', r.status === 'pass' && r.mode === 'review' && r.figures.status === 'skipped' && ['/r/a/p.html', '/e', '공통 메모 글 메모'].every(x => base.includes(x)))
r = await go(P, { '국문학자 재독': many(9) }); t('마지막 재독에 남은 문장은 마무리하고 끝냄', r.status === 'pass' && r.rounds.length === 1 && r.light.length === 1 && times('마무리') === 2 && calls.lastIndexOf('마무리') < calls.indexOf('그리기'))
r = await go(P); t('남은 지적이 없으면 마무리를 부르지 않음', !calls.includes('마무리'))
r = await go(P, { '국문학자 재독': many(2), 마무리: null }); t('마무리가 끊기면 통과로 치지 않음', r.status === 'stopped' && !calls.includes('그리기'))
r = await go(P, { '국문학자 재독': many(2), 마무리: { decisions: [], checksPass: false } }); t('마무리한 글도 기계 검사를 통과해야 함', r.status === 'needs-human' && !calls.includes('그리기'))
r = await go({ ...P, mode: 'figures', left: '/run/left.json' }, { 마무리: (n, p) => (got = p, { decisions: [], checksPass: true }) }); t('남은 지적 파일을 주면 마무리한 뒤 그림', r.status === 'pass' && calls[0] === '마무리' && calls[1] === '그리기' && got.includes('/run/left.json'))
const inFig = { verdict: 'v', issues: [{ quote: '그림 글자', problem: 'p', suggestion: 's', severity: 'must', inFigure: true }] }
r = await go(P, { '국문학자 재독': inFig, 그리기: (n, p) => (got = p, { figures: [], handled: [], proseChanges: [], checksPass: true, sheetsViewed: true, warnings: [] }) }); t('그림 글자 지적은 글을 막지 않고 그림 단계로 넘어감', r.status === 'pass' && r.rounds.length === 1 && !r.light && !calls.includes('마무리') && r.forFigures.length === 1 && got.includes('그림 글자'))
r = await go(P, { 재검: { clean: true, fixedNow: [], remaining: [], forFigures: ['그림 5 맨 아래 줄'], checksPass: true }, 그리기: (n, p) => (got = p, { figures: [], handled: [], proseChanges: [], checksPass: true, sheetsViewed: true, warnings: [] }) }); t('재검에서 찾은 그림 문제도 그림 단계로 넘어감', r.status === 'pass' && r.rounds.length === 1 && got.includes('그림 5 맨 아래 줄'))
r = await go(P, { '사실 검수자': { verdict: 'v', issues: [...inFig.issues, ...must.issues] }, 퇴고: (n, p) => (got = p, { decisions: [], checksPass: true }), '그림 검수': (n, p) => (own.검수 = p, { verdict: 'v', issues: [], checksPass: true, sheetsViewed: true }) }); t('비평의 그림 지적은 퇴고에 주지 않고 그림 검수자가 확인', r.rounds[0].given === 1 && !got.includes('그림 글자') && own.검수.includes('그림 글자'))
r = await go({ ...P, figures: 'off' }, { '국문학자 재독': inFig }); t('그림을 빼고 돌리면 남은 그림 지적을 결과에 남김', r.status === 'pass' && r.figures.status === 'skipped' && r.figures.left.length === 1)
r = await go({ ...P, mode: 'figures', forFigures: '/run/fig.json' }, { 그리기: (n, p) => (got = p, { figures: [], handled: [], proseChanges: [], checksPass: true, sheetsViewed: true, warnings: [] }) }); t('그림 지적 파일을 줄 수 있음', r.status === 'pass' && got.includes('/run/fig.json'))
process.exit(bad ? 1 : 0)
