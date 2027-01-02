// 권한을 바꾼 뒤 늦게 도착한 fetch 응답이 화면에 다시 그려지는지 확인한다.
// 외부 패키지 없이 Node.js 18.2 이상에서 실행한다: node race.mjs
import http from 'node:http';

const gate = () => { let open; const wait = new Promise(r => { open = r; }); return { wait, open }; };
const tick = () => new Promise(r => setTimeout(r, 30));

// 서버: 요청을 받은 순간의 권한으로 답을 정하고, 권한이 바뀔 때마다 버전을 1씩 올린다.
function startServer() {
  const s = { scope: 'all', version: 1, holdHeader: null, holdBody: null, seen: gate() };
  const server = http.createServer(async (req, res) => {
    const { scope, version } = s;
    const hold = req.url === '/detail' ? { header: s.holdHeader, body: s.holdBody } : {};
    if (req.url === '/detail') s.seen.open();
    if (hold.header) await hold.header.wait;
    res.writeHead(scope === 'none' ? 403 : 200, { 'content-type': 'application/json', 'x-access-version': version });
    const body = JSON.stringify({ rows: scope === 'all' ? ['주문', '결제'] : scope === 'order' ? ['주문'] : [] });
    res.write(body.slice(0, 5));
    if (hold.body) await hold.body.wait;
    res.end(body.slice(5));
  });
  return new Promise(r => server.listen(0, '127.0.0.1', () => r({ s, server, base: `http://127.0.0.1:${server.address().port}` })));
}

// 화면: 방어 방법만 바꿔 가며 같은 순서로 요청한다.
function createPage(base, guard) {
  const page = { rows: null, version: 0, controllers: {} };
  page.load = async (slot) => {
    page.controllers[slot]?.abort();                       // 같은 자리의 이전 요청은 늘 끊는다
    const controller = page.controllers[slot] = new AbortController();
    const res = await fetch(base + slot, { signal: controller.signal });
    const version = Number(res.headers.get('x-access-version'));
    if (guard.header) {
      if (version < page.version) return '버림(헤더)';
      if (version > page.version) { page.rows = null; page.version = version; }   // 권한이 바뀌면 먼저 비운다
    }
    if (guard.abortOnChange && version > page.version) {
      if (page.version) for (const c of Object.values(page.controllers)) if (c !== controller) c.abort();
      page.rows = null; page.version = version;
    }
    if (res.status === 403) {
      page.rows = null;
      if (guard.abortOn403) for (const c of Object.values(page.controllers)) if (c !== controller) c.abort();
      return '거절';
    }
    const data = await res.json();
    if (guard.body && version !== page.version) return '버림(본문)';
    page.rows = data.rows;
    return '그림';
  };
  return page;
}

const guards = {
  '같은 자리만 중단':        {},
  '403이면 모두 중단':       { abortOn403: true },
  '버전이 바뀌면 모두 중단':  { abortOnChange: true },
  '헤더에서만 비교':         { header: true },
  '헤더와 본문 뒤에 비교':   { header: true, body: true },
};
const cases = {
  '전체 회수, 헤더가 늦음':   { next: 'none',  hold: 'holdHeader' },
  '전체 회수, 본문이 늦음':   { next: 'none',  hold: 'holdBody' },
  '일부 회수, 헤더가 늦음':   { next: 'order', hold: 'holdHeader' },
  '일부 회수, 본문이 늦음':   { next: 'order', hold: 'holdBody' },
  '일부 회수, 바뀐 뒤 보낸 요청': { next: 'order', hold: 'holdHeader', sentAfter: true },
};

async function run(guard, { next, hold, sentAfter }) {
  const { s, server, base } = await startServer();
  const page = createPage(base, guard);
  await page.load('/first');                               // 0. 처음 권한으로 화면을 한 번 그린다
  const change = () => { s.scope = next; s.version += 1; };
  const held = s[hold] = gate();
  if (sentAfter) change();
  const old = page.load('/detail').catch(e => e.name === 'AbortError' ? '중단' : Promise.reject(e)); // 1. 붙잡아 둘 요청을 보낸다
  await s.seen.wait; await tick();
  if (!sentAfter) change();                                // 2. 권한을 바꾼다
  await page.load('/list');                                // 3. 다른 자리의 조회가 변경을 먼저 알린다
  held.open();                                             // 4. 붙잡아 둔 응답을 놓아준다
  const result = await old;
  server.closeAllConnections(); await new Promise(r => server.close(r));
  const allowed = next === 'none' ? [] : ['주문'];
  const leaked = (page.rows ?? []).filter(row => !allowed.includes(row));
  return { result, rows: page.rows, leaked };
}

const repeat = Number(process.argv[2] ?? 1);
console.log(`Node.js ${process.version}, 경우마다 ${repeat}번`);
for (const [caseName, c] of Object.entries(cases)) {
  console.log(`\n[${caseName}]`);
  for (const [name, guard] of Object.entries(guards)) {
    const seen = new Map();
    for (const r of await Promise.all(Array.from({ length: repeat }, () => run(guard, c)))) {
      const line = `${r.leaked.length ? '노출' : '안전'}${c.sentAfter && r.result !== '그림' ? ', 쓸 수 있는 응답을 버림' : ''} | 늦은 응답: ${r.result} | 화면: ${JSON.stringify(r.rows)}`;
      seen.set(line, (seen.get(line) ?? 0) + 1);
    }
    for (const [line, n] of seen) console.log(`  ${name}: ${line} (${n}번)`);
  }
}

// 서버를 다시 켜서 버전이 1로 돌아간 뒤, 새로 보낸 요청이 어떻게 되는지 따로 본다.
console.log('\n[서버를 다시 켜서 버전이 1로 돌아감]');
for (const [name, guard] of Object.entries(guards)) {
  const { s, server, base } = await startServer();
  const page = createPage(base, guard);
  await page.load('/first');
  s.scope = 'order'; s.version = 2;
  await page.load('/list');
  s.version = 1;
  const result = await page.load('/detail');
  server.closeAllConnections(); await new Promise(r => server.close(r));
  console.log(`  ${name}: 새 응답: ${result}`);
}
