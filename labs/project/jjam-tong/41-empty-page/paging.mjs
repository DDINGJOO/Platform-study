// 빈 페이지와 마지막 페이지를 구분하지 못하면 이력이 얼마나 빠지는지 확인한다.
// Docker와 Node.js 18 이상이 필요하다: node paging.mjs
import { spawn, execFileSync } from 'node:child_process';

const name = `paging-lab-${process.pid}`;
const docker = (...a) => execFileSync('docker', a, { encoding: 'utf8' }).trim();
const sleep = ms => new Promise(r => setTimeout(r, ms));

// psql을 켜 둔 채로 SQL을 보낸다. 세션마다 트랜잭션을 따로 열 수 있다.
class Session {
  constructor() {
    this.p = spawn('docker', ['exec', '-i', name, 'psql', '-U', 'postgres', '-qAt', '-F', '\t', '-v', 'ON_ERROR_STOP=1']);
    this.buf = ''; this.waiting = null; this.err = '';
    this.p.stderr.on('data', d => { this.err += d; });
    this.p.stdout.on('data', d => {
      this.buf += d;
      const end = this.buf.indexOf('__END__\n');
      if (end >= 0) { const out = this.buf.slice(0, end); this.buf = this.buf.slice(end + 8); this.waiting?.resolve(out); this.waiting = null; }
    });
    this.p.on('exit', () => this.waiting?.reject(new Error(this.err)));
  }
  q(sql) {
    return new Promise((resolve, reject) => { this.waiting = { resolve, reject }; this.p.stdin.write(`${sql};\n\\echo __END__\n`); })
      .then(out => out.split('\n').filter(Boolean).map(l => l.split('\t')));
  }
  close() { this.p.stdin.end('\\q\n'); }
}

const SIZE = 3, READABLE = 'v2';
const fill = (db, versions) => db.q(`TRUNCATE reports; UPDATE state SET revision = 0;
  INSERT INTO reports (id, version) VALUES ${versions.map((v, i) => `('r${String((i + 1) * 10).padStart(3, '0')}', '${v}')`).join(',')}`);

// 서버: 한 행을 더 읽어 다음 페이지가 있는지 알아낸다. 읽을 수 없는 버전은 개수만 알린다.
async function readPage(db, after, { cursorFrom = 'read' } = {}) {
  const rows = await db.q(`SELECT id, version FROM reports WHERE id > '${after}' ORDER BY id LIMIT ${SIZE + 1}`);
  const more = rows.length > SIZE, read = rows.slice(0, SIZE);
  const visible = read.filter(r => r[1] === READABLE);
  const last = (cursorFrom === 'read' ? read : visible).at(-1)?.[0];
  return { visible: visible.map(r => r[0]), skipped: read.length - visible.length, read: read.length, next: more ? last ?? after : null };
}

async function walk(db, stop, opt) {
  let after = '', requests = 0, seen = [], skipped = 0;
  for (;;) {
    const page = await readPage(db, after, opt);
    requests++; seen.push(...page.visible); skipped += page.skipped;
    if (stop(page)) return { requests, seen, skipped, end: '끝' };
    if (requests >= 10) return { requests, seen, skipped, end: '10번에서 멈춤' };
    after = page.next ?? page.visible.at(-1) ?? after;
  }
}

docker('run', '-d', '--rm', '--name', name, '-e', 'POSTGRES_HOST_AUTH_METHOD=trust', process.env.PG_IMAGE ?? 'postgres:17.11-alpine');
const open = [];
try {
  for (let i = 0; ; i++) {
    try { docker('exec', name, 'psql', '-h', '127.0.0.1', '-U', 'postgres', '-qc', 'SELECT 1'); break; } catch (e) { if (i > 100) throw e; await sleep(100); }
  }
  const db = new Session(), other = new Session(); open.push(db, other);
  console.log('PostgreSQL', (await db.q('SHOW server_version'))[0][0], `/ 페이지 크기 ${SIZE}`);
  await db.q(`
    CREATE TABLE state (one boolean PRIMARY KEY DEFAULT true CHECK (one), revision bigint NOT NULL DEFAULT 0);
    INSERT INTO state DEFAULT VALUES;
    CREATE TABLE reports (id text PRIMARY KEY, version text NOT NULL, revision bigint NOT NULL UNIQUE);
    CREATE FUNCTION allocate() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN
      UPDATE state SET revision = revision + 1 WHERE one RETURNING revision INTO NEW.revision; RETURN NEW; END $$;
    CREATE TRIGGER allocate BEFORE INSERT ON reports FOR EACH ROW EXECUTE FUNCTION allocate();
    CREATE TABLE seq_reports (id text PRIMARY KEY, version text NOT NULL, revision bigserial UNIQUE)`);

  console.log('\n1. 언제 끝났다고 볼 것인가');
  const layouts = {
    '가운데 페이지가 통째로 옛 형식': ['v2', 'v2', 'v2', 'v1', 'v1', 'v1', 'v2', 'v2', 'v2'],
    '첫 페이지에 옛 형식이 하나':     ['v2', 'v1', 'v2', 'v2', 'v2', 'v2'],
    '모두 읽을 수 있음':             ['v2', 'v2', 'v2', 'v2', 'v2', 'v2'],
  };
  const stops = {
    '보이는 결과가 0건이면 끝':           p => p.visible.length === 0,
    '보이는 결과가 페이지보다 적으면 끝':  p => p.visible.length < SIZE,
    '다음 위치가 없으면 끝':              p => p.next === null,
  };
  for (const [layout, versions] of Object.entries(layouts)) {
    await fill(db, versions);
    const total = versions.filter(v => v === READABLE).length;
    console.log(`  [${layout}] 읽을 수 있는 보고서 ${total}건`);
    for (const [rule, stop] of Object.entries(stops)) {
      const r = await walk(db, stop);
      console.log(`    ${rule}: ${r.seen.length}/${total}건, 요청 ${r.requests}번, 옛 형식 ${r.skipped}건 알림`);
    }
  }

  console.log('\n2. 다음 위치를 무엇으로 만드는가 (가운데 페이지가 통째로 옛 형식)');
  await fill(db, layouts['가운데 페이지가 통째로 옛 형식']);
  for (const [label, cursorFrom] of [['화면에 보인 마지막 행', 'visible'], ['읽은 마지막 행', 'read']]) {
    const r = await walk(db, stops['다음 위치가 없으면 끝'], { cursorFrom });
    console.log(`  ${label}: 고유 ${new Set(r.seen).size}/6건, 요청 ${r.requests}번, ${r.end}`);
  }

  console.log('\n3. 읽는 사이에 새 행이 앞과 뒤에 들어오면');
  const plans = {
    'OFFSET':               { where: () => '', tail: n => `OFFSET ${n * SIZE}` },
    'ID 다음부터':           { where: s => `WHERE id > '${s.after}'`, tail: () => '' },
    'ID 다음부터 + 번호 상한': { where: s => `WHERE id > '${s.after}' AND revision <= ${s.bound}`, tail: () => '' },
  };
  for (const [label, plan] of Object.entries(plans)) {
    await fill(db, ['v2', 'v2', 'v2', 'v2', 'v2', 'v2']);
    const s = { after: '', bound: (await db.q('SELECT revision FROM state'))[0][0] }, seen = [];
    for (let n = 0; ; n++) {
      const rows = await db.q(`SELECT id FROM reports ${plan.where(s)} ORDER BY id LIMIT ${SIZE + 1} ${plan.tail(n)}`);
      const read = rows.slice(0, SIZE).map(r => r[0]);
      seen.push(...read); s.after = read.at(-1);
      if (n === 0) await other.q(`INSERT INTO reports (id, version) VALUES ('r005', 'v2'), ('r045', 'v2')`);
      if (rows.length <= SIZE) break;
    }
    const dup = seen.filter((id, i) => seen.indexOf(id) !== i), extra = seen.filter(id => ['r005', 'r045'].includes(id));
    console.log(`  ${label}: ${seen.join(' ')} | 중복 ${dup.length}건, 나중에 들어온 행 ${extra.length}건`);
  }

  console.log('\n4. 번호를 먼저 받고 늦게 커밋한 행이 상한 안으로 들어오는가');
  for (const [label, table] of [['시퀀스', 'seq_reports'], ['상태 행을 잠그고 번호 부여', 'reports']]) {
    await db.q(`TRUNCATE ${table}`); await db.q('UPDATE state SET revision = 0');
    await db.q(`INSERT INTO ${table} (id, version) VALUES ('r010', 'v2')`);
    await other.q(`BEGIN; INSERT INTO ${table} (id, version) VALUES ('r020', 'v2')`);          // 번호를 받았지만 커밋 전
    const third = new Session(); open.push(third);
    const write = third.q(`INSERT INTO ${table} (id, version) VALUES ('r030', 'v2')`);
    const waited = await Promise.race([write.then(() => false), sleep(300).then(() => true)]);
    const bound = (await db.q(`SELECT max(revision) FROM ${table}`))[0][0];
    const list = async () => (await db.q(`SELECT id FROM ${table} WHERE revision <= ${bound} ORDER BY id`)).map(r => r[0]).join(' ');
    const before = await list();
    await other.q('COMMIT'); await write;
    console.log(`  ${label}: 다른 등록이 ${waited ? '기다림' : '먼저 커밋됨'}, 상한 ${bound} | 처음 [${before}] → 커밋 뒤 [${await list()}]`);
  }
} finally {
  for (const s of open) s.close();
  docker('stop', '-t', '0', name);
}
