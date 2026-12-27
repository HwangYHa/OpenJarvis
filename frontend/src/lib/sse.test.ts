import { afterEach, expect, it, vi } from 'vitest';
import { streamChat } from './sse';

vi.mock('./api', () => ({
  getBase: () => 'http://127.0.0.1:8500',
  authHeaders: (headers: Record<string, string>) => headers,
}));

afterEach(() => vi.unstubAllGlobals());

it('keeps the approval event name when data arrives in a later network chunk', async () => {
  const approvalId = 'abcdef0123456789abcdef0123456789';
  const data = JSON.stringify({ state: 'pending_approval', approval_id: approvalId });
  const encoder = new TextEncoder();
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(encoder.encode('event: execution_status\n'));
      controller.enqueue(encoder.encode(`data: ${data}\n\ndata: [DONE]\n\n`));
      controller.close();
    },
  });
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(body)));

  const events = [];
  for await (const event of streamChat({ model: 'local', messages: [], stream: true })) {
    events.push(event);
  }
  expect(events).toEqual([{ event: 'execution_status', data }]);
});
