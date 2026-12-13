// Start the masked mirror first. For a process-cold sample, run just after restarting it.
// Only hit the local mirror: this writes synthetic browser IDs to the visitors table.
import {randomUUID} from 'node:crypto';

const port = Number(process.argv[2] ?? 8080);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('Expected a local mirror port');
const url = `http://127.0.0.1:${port}/api/presence`;
const sid = `bench-${randomUUID()}`;

async function heartbeat(id) {
  const start = performance.now();
  const response = await fetch(url, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({sid: id}),
    signal: AbortSignal.timeout(10_000),
  });
  const {total, live} = await response.json();
  if (response.status !== 200 || !Number.isInteger(total) || !Number.isInteger(live)) {
    throw new Error(`Unexpected heartbeat response: HTTP ${response.status}`);
  }
  return Math.round(performance.now() - start);
}

async function sample(label, parallel, distinct = false) {
  const ids = Array.from({length: 10}, (_, i) => distinct ? `${sid}-${i}` : sid);
  const start = performance.now();
  let requests = [];
  if (parallel) requests = await Promise.all(ids.map(heartbeat));
  else for (const id of ids) requests.push(await heartbeat(id));
  console.log(JSON.stringify({
    sample: label,
    wall_ms: Math.round(performance.now() - start),
    request_ms: requests.sort((a, b) => a - b),
    over_1s: requests.filter(ms => ms > 1000).length,
  }));
}

await sample('first same-ID burst', true);
await sample('warm serial', false);
await sample('warm same-ID burst', true);
await sample('warm distinct-ID burst', true, true);
await sample('warm same-ID repeat', true);
