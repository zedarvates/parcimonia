import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import vm from 'node:vm';
import worker, { executeTool, examples, tools } from '../worker/index.js';

const base='https://parcimonia.example';
function request(path,body,authenticated=true,extra={}){
  return new Request(base+path,{method:body===undefined?'GET':'POST',headers:{...(body===undefined?{}:{'content-type':'application/json'}),...(authenticated?{'oai-authenticated-user-id':'test-user'}:{}),...extra},...(body===undefined?{}:{body:JSON.stringify(body)})});
}
test('Python parity for routing, Unicode context, test links, review and paired comparisons',async()=>{
  const cases=JSON.parse(await readFile(new URL('./python-parity.json',import.meta.url),'utf8'));
  assert.equal(cases.length,37);
  for(const c of cases){const result=await executeTool(c.tool,c.input);const data=c.fields?Object.fromEntries(c.fields.map(k=>[k,result.data[k]])):result.data;assert.deepEqual(data,c.expected,JSON.stringify(c.input));assert.equal(result.auto_act_allowed,false);assert.equal(result.provenance.model_calls,0);}
});
test('all five synthetic examples produce bounded proposals',async()=>{
  for(const[name,input]of Object.entries(examples)){const r=await executeTool(name,input);assert.match(r.state_hash,/^[a-f0-9]{64}$/);assert.equal(r.auto_act_allowed,false);}
  assert.equal(tools.length,6);
});
test('fail closed on missing user identity, including non-user service access',async()=>{
  assert.equal((await worker.fetch(request('/api/analyze',{tool:'parcimonia_route',input:examples.parcimonia_route},false))).status,401);
  assert.equal((await worker.fetch(request('/mcp',{jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'parcimonia_help',arguments:{}}},false,{'OAI-Sites-Authorization':'Bearer synthetic-service-token'}))).status,401);
  const page=await worker.fetch(request('/',undefined,false));assert.equal(page.status,302);assert.match(page.headers.get('location'),/^\/signin-with-chatgpt/);
});
test('reject cross-origin requests',async()=>{
  assert.equal((await worker.fetch(request('/mcp',{jsonrpc:'2.0',id:1,method:'ping'},true,{origin:'https://other.example'}))).status,403);
});
test('MCP initialization, notification, discovery, tool call and protocol errors',async()=>{
  const init=await worker.fetch(request('/mcp',{jsonrpc:'2.0',id:1,method:'initialize',params:{protocolVersion:'2025-11-25',capabilities:{},clientInfo:{name:'test',version:'1'}}},false));
  assert.equal((await init.json()).result.protocolVersion,'2025-11-25');
  assert.equal((await worker.fetch(request('/mcp',{jsonrpc:'2.0',method:'notifications/initialized'},false))).status,202);
  const discovered=await(await worker.fetch(request('/mcp',{jsonrpc:'2.0',id:2,method:'tools/list'},false))).json();assert.equal(discovered.result.tools.length,6);
  const call=await(await worker.fetch(request('/mcp',{jsonrpc:'2.0',id:3,method:'tools/call',params:{name:'parcimonia_route',arguments:examples.parcimonia_route}}))).json();assert.equal(call.result.structuredContent.data.selected_route_id,'regle');assert.equal(call.result.isError,false);
  const bad=await(await worker.fetch(request('/mcp',{jsonrpc:'2.0',id:4,method:'tools/call',params:{name:'parcimonia_route',arguments:{}}}))).json();assert.equal(bad.result.isError,true);
  const unknown=await(await worker.fetch(request('/mcp',{jsonrpc:'2.0',id:5,method:'tools/call',params:{name:'unknown'}}))).json();assert.equal(unknown.error.code,-32602);
  assert.equal((await worker.fetch(request('/mcp',undefined))).status,405);
  assert.equal((await worker.fetch(request('/mcp',{jsonrpc:'2.0',id:6,method:'ping'},true,{'mcp-protocol-version':'unsupported'}))).status,400);
});
test('HTTP rejects oversized streaming input, wrong MIME, malformed JSON and batches',async()=>{
  const oversized=new Request(base+'/api/analyze',{method:'POST',headers:{'content-type':'application/json','oai-authenticated-user-id':'test'},body:' '.repeat(262145)});assert.equal((await worker.fetch(oversized)).status,413);
  const mime=new Request(base+'/api/analyze',{method:'POST',headers:{'content-type':'text/plain','oai-authenticated-user-id':'test'},body:'{}'});assert.equal((await worker.fetch(mime)).status,415);
  const malformed=new Request(base+'/mcp',{method:'POST',headers:{'content-type':'application/json'},body:'{'});assert.equal((await worker.fetch(malformed)).status,400);
  assert.equal((await(await worker.fetch(request('/mcp',[],false))).json()).error.code,-32600);
});
test('contracts reject unknown fields, duplicate blocks, booleans as estimates and invalid references',async()=>{
  await assert.rejects(executeTool('parcimonia_route',{...examples.parcimonia_route,execute:true}));
  await assert.rejects(executeTool('parcimonia_route',{...examples.parcimonia_route,min_confidence:true}));
  await assert.rejects(executeTool('parcimonia_context',{query:'x',blocks:[{id:'a',text:'x'},{id:'a',text:'y'}]}));
  await assert.rejects(executeTool('parcimonia_requirements',{requirements:[],tests:[{id:'t',source:'assert True',requirement_ids:['unknown']}]}));
  await assert.rejects(executeTool('parcimonia_compare',{baseline:{...examples.parcimonia_compare.baseline,total_cost:-1},candidate:examples.parcimonia_compare.candidate}));
  await assert.rejects(executeTool('parcimonia_context',{query:'x',blocks:[{id:'a',text:'\ud800'}]}));
  await assert.rejects(executeTool('parcimonia_context',JSON.parse('{"query":"x","blocks":[],"__proto__":{}}')));
});
test('reports are stateless and retain protected and uncertain context verbatim',async()=>{
  const context=await executeTool('parcimonia_context',examples.parcimonia_context);assert.deepEqual(context.data.kept,examples.parcimonia_context.blocks);assert.equal(context.data.within_target,false);
  assert.deepEqual(await executeTool('parcimonia_route',examples.parcimonia_route),await executeTool('parcimonia_route',examples.parcimonia_route));
  const health=await executeTool('parcimonia_help');assert.equal(health.persistence,'none');assert.equal(health.model_calls,0);
});
test('served UI script parses, has matching CSP hash, French forms and no starter content',async()=>{
  const response=await worker.fetch(request('/'));assert.equal(response.status,200);const html=await response.text();const source=html.match(/<script>([\s\S]*?)<\/script>/)[1];new vm.Script(source);const hash=createHash('sha256').update(source).digest('base64');assert.ok(response.headers.get('content-security-policy').includes("'sha256-"+hash+"'"));assert.match(html,/lang="fr"/);assert.match(html,/Exporter le rapport/);assert.doesNotMatch(html,/Sites Worker ESM starter/);
});

test('analysis selector uses the executable analyses from MCP discovery', async () => {
  const discovery = await worker.fetch(request('/mcp', { jsonrpc: '2.0', id: 1, method: 'tools/list' }));
  const { result } = await discovery.json();
  const expected = result.tools
    .filter(tool => tool.name !== 'parcimonia_help')
    .map(tool => ({ id: tool.name, label: tool.title }));
  const response = await worker.fetch(request('/'));
  const page = await response.text();
  const [, payload] = page.match(/^const analysisOptions=(.+);$/m);
  assert.deepEqual(JSON.parse(payload), expected);
});
