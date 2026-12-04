import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {DatabaseSync} from 'node:sqlite';
import test from 'node:test';
import {prune, receive, validReport} from './worker.mjs';

const url = 'https://diagnostics.example.test/api/diagnostics/v1';
const now = Date.UTC(2026, 10, 20);
const sample = {schema:1, id:'a'.repeat(32), event:'HUD_FRAME_FAILED', version:'4.0.0 R133',
  build:'hud-test-r133', exception:'ValueError', frames:[['hud_compositor','publish',34]]};
const request = row => new Request(url, {method:'POST', headers:{'content-type':'application/json'},
  body:JSON.stringify(row)});

function database() {
  const sqlite = new DatabaseSync(':memory:');
  sqlite.exec(readFileSync(new URL('./schema.sql', import.meta.url), 'utf8'));
  return {sqlite, prepare(sql) {
    const statement = sqlite.prepare(sql);
    return {bind(...values) {
      return {first:() => statement.get(...values), run:() => statement.run(...values)};
    }};
  }};
}

test('valid reports deduplicate, private data is rejected, and GET has no public view', async () => {
  const db = database();
  assert.equal((await receive(request(sample), db, now)).status, 202);
  assert.equal((await receive(request(sample), db, now)).status, 202);
  const stored = db.sqlite.prepare('SELECT * FROM cw_diagnostic').all();
  assert.equal(stored.length, 1);
  assert.deepEqual(JSON.parse(stored[0].frames), sample.frames);
  for (const invalid of [
    {...sample, path:'D:/private'}, {...sample, frames:[['my.private','publish',12]]},
    {...sample, exception:'example.user@example.test'}, {...sample, version:'x'.repeat(3000)},
    {...sample, frames:[['hud_compositor','publish',-1]]}, {...sample, version:'ok\n'},
  ]) {
    assert.equal(Boolean(validReport(invalid)), false);
    assert.equal((await receive(request(invalid), db, now)).status, 400);
  }
  assert.equal((await receive(new Request(url), db, now)).status, 405);
  assert.equal((await receive(new Request(url.replace('/v1','/all')), db, now)).status, 404);
  assert.equal(db.sqlite.prepare('SELECT count(*) AS n FROM cw_diagnostic').get().n, 1);
});

test('last 24 hours are capped and records expire on the thirtieth day', async () => {
  const db = database();
  db.sqlite.exec(`
    WITH RECURSIVE rows(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM rows WHERE n<1500)
    INSERT INTO cw_diagnostic SELECT printf('%032x',n), ${now/1000}, 'UNCLEAN_EXIT',
      '4.0.0 R133', 'test', 'Error', '[]' FROM rows
  `);
  assert.equal((await receive(request(sample), db, now)).status, 429);
  assert.equal((await receive(request({...sample,id:'1'.padStart(32,'0')}), db, now)).status, 202);
  assert.equal((await receive(request(sample), db, now+86401*1000)).status, 202);
  await prune(db, now+30*86400*1000+1000);
  assert.equal(db.sqlite.prepare('SELECT count(*) AS n FROM cw_diagnostic').get().n, 1);
});
