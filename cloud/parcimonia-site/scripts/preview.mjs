import { createServer } from 'node:http';
import worker from '../worker/index.js';
// These platform identity headers are simulated only on the loopback preview.
const server = createServer(async (req, res) => {
  try {
    const headers = new Headers(req.headers);
    headers.set('oai-authenticated-user-id', 'local-preview');
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const response = await worker.fetch(new Request('http://127.0.0.1:8791' + req.url, {
      method: req.method, headers,
      ...(chunks.length ? { body: Buffer.concat(chunks) } : {}),
    }));
    res.writeHead(response.status, Object.fromEntries(response.headers));
    res.end(Buffer.from(await response.arrayBuffer()));
  } catch {
    res.writeHead(500); res.end('Preview error');
  }
});
server.listen(8791, '127.0.0.1', () => console.log('Local URL: http://127.0.0.1:8791'));
