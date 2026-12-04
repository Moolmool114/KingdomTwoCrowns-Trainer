const day = 86400;
const events = new Set([
  'UNCAUGHT_EXCEPTION', 'THREAD_EXCEPTION', 'TK_CALLBACK_FAILED',
  'APPLICATION_STARTUP_FAILED', 'HUD_FRAME_FAILED', 'HUD_SCAN_FAILED',
  'UI_CALLBACK_FAILED', 'UNCLEAN_EXIT',
]);
const modules = new Set([
  'crownwatch_ui.production', 'crownwatch_ui.layout', 'hud_compositor',
  'map_clock_hud', 'map_focus_hud', 'advisor_ui', 'standalone_runtime',
  'startup_agreement', 'hud_support', 'hud_viewports', 'KingdomTrainer',
]);
const keys = ['schema', 'id', 'event', 'version', 'build', 'exception', 'frames'];
const name = /^[A-Za-z_][A-Za-z_0-9]{0,63}$/;
const version = /^[A-Za-z0-9_. -]{1,100}$/;
const reportID = /^[a-f0-9]{32}$/;
const fits = (pattern, value) => typeof value === 'string' &&
  pattern.exec(value)?.[0] === value;

export function validReport(row) {
  return row && typeof row === 'object' && !Array.isArray(row) &&
    Object.keys(row).length === keys.length && keys.every(key => Object.hasOwn(row, key)) &&
    row.schema === 1 && fits(reportID, row.id) && events.has(row.event) &&
    fits(version, row.version) && fits(version, row.build) && fits(name, row.exception) &&
    Array.isArray(row.frames) && row.frames.length <= 6 &&
    row.frames.every(frame => Array.isArray(frame) && frame.length === 3 &&
      modules.has(frame[0]) && fits(name, frame[1]) &&
      Number.isInteger(frame[2]) && frame[2] > 0 && frame[2] < 100000);
}

const MAX_BYTES = 2048;
async function readReport(request) {
  const source = request.body?.getReader();
  if (!source) return null;
  const bytes = new Uint8Array(MAX_BYTES);
  let n = 0;
  while (true) {
    const {value, done} = await source.read();
    if (done) break;
    if (n + value.length > MAX_BYTES) {
      await source.cancel();
      return null;
    }
    bytes.set(value, n);
    n += value.length;
  }
  try {
    return JSON.parse(new TextDecoder('utf-8', {fatal: true}).decode(bytes.subarray(0, n)));
  } catch {
    return null;
  }
}

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: {'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store'},
});

export async function receive(request, db, now = Date.now()) {
  if (new URL(request.url).pathname !== '/api/diagnostics/v1') return json({error:'not_found'}, 404);
  if (request.method !== 'POST') return json({error:'method_not_allowed'}, 405);
  const type = request.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
  if (type !== 'application/json') return json({error:'invalid_content_type'}, 415);
  if (Number(request.headers.get('content-length')) > MAX_BYTES) return json({error:'body_too_large'}, 413);
  const row = await readReport(request);
  if (!validReport(row)) return json({error:'invalid_report'}, 400);

  const received = Math.floor(now / 1000);
  const result = await db.prepare(`
    INSERT INTO cw_diagnostic (id, received, event, version, build, exception, frames)
    SELECT ?, ?, ?, ?, ?, ?, ?
    WHERE (SELECT count(*) FROM cw_diagnostic WHERE received >= ?) < 1500
    ON CONFLICT(id) DO NOTHING
    RETURNING id
  `).bind(row.id, received, row.event, row.version, row.build, row.exception,
    JSON.stringify(row.frames), received - day).first();
  if (result || await db.prepare('SELECT id FROM cw_diagnostic WHERE id = ?').bind(row.id).first()) {
    return json({accepted:true}, 202);
  }
  return json({error:'capacity'}, 429);
}

export function prune(db, now = Date.now()) {
  return db.prepare('DELETE FROM cw_diagnostic WHERE received < ?')
    .bind(Math.floor(now / 1000) - 30 * day).run();
}

export default {
  async fetch(request, env) {
    try {
      return await receive(request, env.DIAGNOSTICS);
    } catch {
      return json({error:'unavailable'}, 503);
    }
  },
  scheduled(_controller, env, context) {
    context.waitUntil(prune(env.DIAGNOSTICS));
  },
};
