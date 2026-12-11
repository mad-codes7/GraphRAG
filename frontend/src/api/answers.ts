import type { AnswerResponse } from '../types';

/** Progress arrives immediately; answer content is displayed only after citation validation. */
export async function requestAnswer(payload: unknown, onProgress: (stage: string) => void): Promise<AnswerResponse> {
  const options = { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) };
  let response = await fetch('http://localhost:8000/api/v1/query/answer/stream', options);
  if (response.status === 404 || response.status === 405) {
    response = await fetch('http://localhost:8000/api/v1/query/answer', options);
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.detail || `Server error: ${response.status}`);
  }
  if (!response.headers.get('content-type')?.includes('text/event-stream')) return response.json();
  if (!response.body) throw new Error('The answer stream is unavailable.');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, '\n');
      let boundary: number;
      while ((boundary = buffer.indexOf('\n\n')) >= 0) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const event = frame.split('\n').find(line => line.startsWith('event:'))?.slice(6).trim();
        const data = frame.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trim()).join('\n');
        if (!data) continue;
        const message = JSON.parse(data);
        if (event === 'progress') onProgress(message.stage);
        if (event === 'error') throw new Error(message.detail || 'Could not generate an answer.');
        if (event === 'answer') return message as AnswerResponse;
      }
      if (done) throw new Error('The answer stream ended before a complete answer arrived.');
    }
  } finally { await reader.cancel().catch(() => undefined); reader.releaseLock(); }
}
