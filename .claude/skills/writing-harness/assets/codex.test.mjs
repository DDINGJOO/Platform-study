import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { isAbsolute, join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const asset = name => fileURLToPath(new URL(name, import.meta.url))
const read = path => JSON.parse(readFileSync(path, 'utf8'))
const answer = (job, value) => writeFileSync(job.response, JSON.stringify(value))
const review = { verdict: '확인함', issues: [] }
const fix = { decisions: [], checksPass: true }
const score = (...failed) => ({
  items: [...'SEWO'].flatMap(axis => [1, 2, 3, 4, 5].map(n => ({
    code: axis + n, pass: !failed.includes(axis + n), evidence: '인용', reason: '판정 근거',
  }))),
})

function fixture(t) {
  const cwd = mkdtempSync(join(tmpdir(), 'writing harness '))
  t.after(() => rmSync(cwd, { recursive: true, force: true }))
  const run = join(cwd, '실행 기록')
  const result = join(run, 'result.json')
  const options = { cwd, encoding: 'utf8', stdio: 'pipe', timeout: 10000 }
  const python = (...args) => execFileSync('python3', [asset('harness.py'), ...args], options)
  function init(id, mode) {
    const path = join(cwd, `원고 ${id}.html`)
    const args = ['init', run, '--id', id, '--mode', mode, '--post', path]
    if (mode === 'new') {
      const evidence = join(cwd, '측정 기록.txt')
      writeFileSync(evidence, '기록 없음')
      args.push('--topic', '얼마나 걸렸나?', '--evidence', evidence)
    } else writeFileSync(path, '<p>인용</p>')
    python(...args)
    return path
  }
  function next() {
    const { pending } = JSON.parse(execFileSync(process.execPath, [asset('codex.mjs'), run], options))
    assert.ok(Array.isArray(pending))
    if (pending.length) assert.ok(!existsSync(result))
    for (const { request, response } of pending) {
      assert.ok(isAbsolute(request) && isAbsolute(response))
      const { prompt, schema } = read(request)
      assert.ok(prompt.trim())
      assert.equal(schema.type, 'object')
    }
    return pending
  }
  function batch(answers) {
    const jobs = next()
    assert.deepEqual(jobs.map(job => job.label).sort(), Object.keys(answers).sort())
    for (const job of jobs) answer(job, answers[job.label])
  }
  function finish() {
    batch({})
    python('log', result, run)
    return read(result)
  }
  return { init, next, batch, finish, result, run }
}

test('여러 글의 비평과 채점을 일부만 받아도 남은 요청 경로와 판정을 보존한다', t => {
  const { init, next, finish } = fixture(t)
  const paths = { lake: init('lake', 'probe'), 'lake-2': init('lake-2', 'probe') }
  const jobs = next()
  const roles = ['국문학자', '사실 검수자', '시니어 편집자', '채점']
  const expected = Object.keys(paths).flatMap(id => roles.map(role => `${role} ${id}`))
  assert.deepEqual(jobs.map(job => job.label).sort(), expected.sort())
  assert.equal(new Set(jobs.map(job => job.response)).size, 8)
  const missing = jobs.find(job => job.label === '사실 검수자 lake')
  const grades = { '채점 lake': score('W1', 'W2'), '채점 lake-2': score() }
  for (const job of jobs) {
    assert.ok(read(job.request).prompt.includes(paths[job.label.split(' ').at(-1)]))
    if (job !== missing) answer(job, grades[job.label] ?? review)
  }
  assert.deepEqual(next(), [missing])
  answer(missing, review)
  assert.deepEqual(finish().map(r => [r.id, r.status, r.caught, r.score1.sum]), [
    ['lake', 'probed', true, 18], ['lake-2', 'probed', false, 20],
  ])
  rmSync(missing.response)
  assert.deepEqual(next(), [missing])
})

test('비평과 채점의 잘못된 응답을 거절하고 바로잡은 뒤 다시 시작한다', t => {
  const { init, next, finish, result } = fixture(t)
  init('kite', 'probe')
  const jobs = next()
  const grade = jobs.find(job => job.label === '채점 kite')
  const critic = jobs.find(job => job.label === '국문학자 kite')
  for (const job of jobs) answer(job, job === grade ? score() : review)
  const invalid = score()
  invalid.items[0].pass = 'true'
  for (const [job, value] of [[critic, { verdict: '누락' }], [grade, invalid], [grade, { items: score().items.slice(1) }]]) {
    answer(job, value)
    assert.throws(next, error => error.status > 0)
    assert.ok(!existsSync(result))
    answer(job, job === grade ? score() : review)
  }
  assert.equal(finish()[0].status, 'probed')
})

test('완료 후 입력이 깨지거나 요청이 사라지면 과거 응답으로 판정하지 않는다', t => {
  const { init, next, finish, run, result } = fixture(t)
  init('harbor', 'probe')
  const jobs = next()
  for (const job of jobs) answer(job, job.label === '채점 harbor' ? score() : review)
  finish()
  const file = join(run, 'args.json')
  const args = read(file)
  writeFileSync(file, JSON.stringify({ ...args, posts: [...args.posts, ...args.posts] }))
  assert.throws(next, /distinct post IDs/)
  assert.ok(!existsSync(result))
  writeFileSync(file, JSON.stringify(args))
  finish()
  rmSync(jobs[0].request)
  assert.throws(next, /response without request/)
  assert.ok(!existsSync(result))
})

test('재검 뒤 다시 채점하고 그림을 고친 뒤 재검수한 결과를 로그로 남긴다', t => {
  const { init, batch, finish, run } = fixture(t)
  init('elm', 'review')
  batch({ '국문학자 elm': review, '사실 검수자 elm': review, '시니어 편집자 elm': review, '채점 elm': score('S1', 'S2') })
  batch({ '퇴고 elm 1': fix })
  batch({ '재검 elm': { clean: true, fixedNow: [], remaining: [], forFigures: [], checksPass: true } })
  batch({ '채점 elm': score(), '국문학자 재독 elm': review })
  const checks = { checksPass: true, sheetsViewed: true }
  batch({ '그리기 elm': { ...checks, figures: [], handled: [], proseChanges: [], warnings: [] } })
  const issue = { figure: 1, severity: 'must', problem: '글자 겹침', suggestion: '간격 늘리기' }
  batch({ '그림 검수 elm 1': { ...checks, ...review, issues: [issue] } })
  batch({ '그림 고치기 elm 1': fix })
  batch({ '그림 검수 elm 2': { ...checks, ...review } })
  const [r] = finish()
  assert.equal(r.status, 'pass')
  assert.deepEqual([r.score1.sum, r.rounds[0].score.sum], [18, 20])
  assert.equal(r.figures.reviews.length, 2)
  assert.match(readFileSync(join(run, 'elm', '5-figures.md'), 'utf8'), /글자 겹침/)
})

test('새 글의 근거가 부족하면 초안 요청 없이 멈춘다', t => {
  const { init, batch, finish } = fixture(t)
  const path = init('iris', 'new')
  batch({ '재료 iris': { question: '소요 시간', reader: '운영자', outline: [], claims: [], missing: ['측정값'], enough: false } })
  const [r] = finish()
  assert.equal(r.status, 'stopped')
  assert.match(r.why, /측정값/)
  assert.ok(!existsSync(path))
})
