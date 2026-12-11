import { test } from 'node:test';
import assert from 'node:assert/strict';
import { requestAnswer } from '../src/api/answers.ts';

test('fragmented progress stream delivers a complete validated answer', async () => {
  const previous = globalThis.fetch;
  const answer = { answer: 'A verified answer.', claims: [{ text: 'A verified answer.', evidence_ids: ['S1'] }] };
  const encoded = new TextEncoder().encode(`event: progress\ndata: {"stage":"retrieval"}\n\nevent: progress\ndata: {"stage":"validation"}\n\nevent: answer\ndata: ${JSON.stringify(answer)}\n\n`);
  globalThis.fetch = async () => new Response(new ReadableStream({ start(controller) {
    for (let position = 0; position < encoded.length; position += 7) controller.enqueue(encoded.slice(position, position + 7));
    controller.close();
  } }), { headers: { 'content-type': 'text/event-stream' } });
  try {
    const progress = [];
    assert.deepEqual(await requestAnswer({ question: 'Question' }, stage => progress.push(stage)), answer);
    assert.deepEqual(progress, ['retrieval', 'validation']);
  } finally { globalThis.fetch = previous; }
});

test('stream errors are surfaced without inventing an answer', async () => {
  const previous = globalThis.fetch;
  globalThis.fetch = async () => new Response('event: error\ndata: {"detail":"Missing citations"}\n\n', { headers: { 'content-type': 'text/event-stream' } });
  try { await assert.rejects(requestAnswer({}, () => {}), /Missing citations/); }
  finally { globalThis.fetch = previous; }
});

test('older backend falls back to the compatible JSON endpoint', async () => {
  const previous = globalThis.fetch, calls = [];
  globalThis.fetch = async url => { calls.push(url); return url.endsWith('/stream') ? new Response('', { status: 404 }) : Response.json({ answer: 'Verified' }); };
  try { assert.deepEqual(await requestAnswer({}, () => {}), { answer: 'Verified' }); assert.equal(calls.length, 2); }
  finally { globalThis.fetch = previous; }
});
