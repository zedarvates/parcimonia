// Input-only deterministic cloud subset. No model, filesystem or executor.
const VERSION='0.1.0', MAX_BYTES=262144, MAX_ROWS=128;
const PROTOCOLS=['2025-11-25','2025-06-18','2025-03-26'];
const encoder=new TextEncoder();
const headers={'cache-control':'no-store','x-content-type-options':'nosniff','referrer-policy':'no-referrer'};
class InputError extends Error {}
function obj(v,label='input'){if(v===null||typeof v!=='object'||Array.isArray(v))throw new InputError(label+': objet requis');return v;}
function str(v,label,max=65536){
  if(typeof v!=='string'||v.length>max)throw new InputError(label+': texte requis, longueur maximale '+max);
  for(let i=0;i<v.length;i++){const c=v.charCodeAt(i);if(c>=0xd800&&c<=0xdbff){const n=v.charCodeAt(++i);if(!(n>=0xdc00&&n<=0xdfff))throw new InputError('Unicode invalide');}else if(c>=0xdc00&&c<=0xdfff)throw new InputError('Unicode invalide');}return v;
}
function rows(v,label,key='id'){if(!Array.isArray(v)||v.length>MAX_ROWS)throw new InputError(label+': liste bornée requise');const ids=new Set();for(const row of v){obj(row,label);const id=str(row[key],label+'.'+key,256);if(!id.trim()||ids.has(id))throw new InputError(label+': identifiants uniques et non vides requis');ids.add(id);}return v;}
const nonnegative=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0;
function num(v,label,max=Number.MAX_SAFE_INTEGER,integer=false){if(!nonnegative(v)||v>max||(integer&&!Number.isSafeInteger(v)))throw new InputError(label+': nombre valide requis');return v;}
function cmp(a,b){const x=Array.from(a,c=>c.codePointAt(0)),y=Array.from(b,c=>c.codePointAt(0));for(let i=0;i<Math.min(x.length,y.length);i++)if(x[i]!==y[i])return x[i]-y[i];return x.length-y.length;}
// Versioned cloud encoding: JS does not preserve Python int/float type identity.
function canonical(v){if(Array.isArray(v))return '['+v.map(canonical).join(',')+']';if(v!==null&&typeof v==='object')return '{'+Object.keys(v).sort(cmp).map(k=>JSON.stringify(k)+':'+canonical(v[k])).join(',')+'}';return JSON.stringify(v);}
async function hash(v){const digest=await crypto.subtle.digest('SHA-256',encoder.encode(canonical(v)));return Array.from(new Uint8Array(digest),b=>b.toString(16).padStart(2,'0')).join('');}
async function proposal(recipe,state,data,reason='shadow_only',status='proposed'){return {recipe,status,reason,state_hash:await hash(state),data,auto_act_allowed:false,provenance:{implementation:'parcimonia-cloud/'+VERSION,state_encoding:'cloud-json/1',model_calls:0,evidence:'structural_only'}};}
async function route(input){
  const task=obj(input.task,'task');str(task.task_id,'task_id',256);if(!task.task_id.trim())throw new InputError('task_id requis');
  const candidates=input.candidates;const threshold=num(input.min_confidence??0.9,'min_confidence',1);const unit=str(input.cost_unit,'cost_unit',64);if(!unit.trim())throw new InputError('Unité commune requise');
  const abstain=reason=>proposal('shadow-routing/1',input,{task_id:task.task_id,selected_route_id:null,abstained:true},reason,'abstained');
  if((task.risk_class??'low')!=='low'||(task.evidence_level??'normal')!=='normal'||(task.locality??'any')!=='any')return abstain('unsupported_task_requirements');
  const ids=candidates.map(c=>c.route_id);if(ids.some(id=>!id||id!==id.trim())||new Set(ids).size!==ids.length)return abstain('invalid_route_identifiers');
  const usable=candidates.filter(c=>nonnegative(c.confidence)&&c.confidence>=threshold&&c.confidence<=1&&(c.estimated_cost===null||nonnegative(c.estimated_cost)));
  if(!usable.length)return abstain('no_eligible_candidate');
  const priced=usable.filter(c=>c.estimated_cost!==null);
  const sorted=[...(priced.length?priced:usable)].sort((a,b)=>(priced.length?a.estimated_cost-b.estimated_cost:0)||b.confidence-a.confidence||cmp(a.route_id,b.route_id));
  const chosen=sorted[0];return proposal('shadow-routing/1',input,{task_id:task.task_id,selected_route_id:chosen.route_id,abstained:false,estimated_cost:chosen.estimated_cost,cost_unit:unit,declared_confidence:chosen.confidence,cost_comparison_possible:!!priced.length,confidence_calibrated:false,eligible_route_ids:usable.map(c=>c.route_id)},priced.length?'lowest_known_estimated_cost':'all_eligible_costs_unknown');
}
async function compact(input){
  const blocks=rows(input.blocks,'blocks');const target=num(input.target_chars??20000,'target_chars',Number.MAX_SAFE_INTEGER,true);if(target<1)throw new InputError('Objectif positif requis');
  const total=blocks.reduce((n,b)=>n+Array.from(b.text).length,0);
  // Parity with compact_context(DecisionSession(backend=None)): uncertain means keep.
  return proposal('context.select@1',{query:input.query,blocks,target_chars:target},{kept:blocks,removed:[],recall:{},within_target:total<=target,kept_chars:total},'verbatim_reversible_selection');
}
async function requirements(input){
  const reqs=rows(input.requirements,'requirements'),tests=rows(input.tests,'tests');const ids=new Set(reqs.map(r=>r.id));
  for(const t of tests)if(t.requirement_ids.some(id=>!ids.has(id)))throw new InputError('Référence à une exigence inconnue');
  const results=[];for(const r of reqs){const links=await Promise.all(tests.filter(t=>t.requirement_ids.includes(r.id)).map(async t=>({test_id:t.id,result:t.result??'not_run',assertion_relevance:null,execution_ref:t.execution_ref??null,test_hash:await hash(t.source)})));results.push({requirement_id:r.id,links,status:links.length?'review_evidence':'missing_test',coverage_certified:false});}
  return proposal('requirements.trace@1',{requirements:reqs,tests},results);
}
async function review(input){
  const changes=rows(input.changes,'changes','path'),rules=input.rules??[];const state={changes,rules};
  if(!changes.length)return proposal('review.triage@1',state,{depth:'full'},'empty_change_set');
  if(changes.some(c=>/auth|permission|migration|secret/.test(c.path.toLowerCase())||c.path.toLowerCase().endsWith('.sql')))return proposal('review.triage@1',state,{depth:'full'},'sensitive_path');
  return proposal('review.triage@1',state,{depth:'full'},'backend_unavailable','abstained');
}
async function compare(input){
  const b=input.baseline,c=input.candidate;for(const arm of[b,c]){for(const key of['case_id','input_hash','currency'])if(!arm[key].trim())throw new InputError(key+': valeur non vide requise');if(arm.total_cost!==null)num(arm.total_cost,'total_cost');num(arm.latency_ms,'latency_ms');}
  const reasons=[];if(['case_id','input_hash','currency'].some(k=>b[k]!==c[k]))reasons.push('unpaired_inputs');if(!b.verified||!c.verified)reasons.push('unverified_outcome');if(b.total_cost===null||c.total_cost===null)reasons.push('unknown_cost');
  return proposal('pipeline.compare@1',input,{comparable:!reasons.length,reasons,claim_allowed:false,claim_reason:'pilot_only_use_canonical_benchmark',reported_cost_delta:reasons.length?null:b.total_cost-c.total_cost,latency_delta_ms:reasons.length?null:b.latency_ms-c.latency_ms,evidence_origin:'caller_supplied'},'reported_measurements_only');
}
const schema=(properties,required=Object.keys(properties))=>({type:'object',properties,required,additionalProperties:false});
const text={type:'string',maxLength:65536},id={type:'string',minLength:1,maxLength:256},boolean={type:'boolean'};
const list=items=>({type:'array',items,maxItems:MAX_ROWS});
const cost={anyOf:[{type:'number',minimum:0},{type:'null'}]};
const arm=schema({case_id:id,input_hash:id,currency:id,verified:boolean,total_cost:cost,latency_ms:{type:'number',minimum:0}});
const outputSchema={type:'object',properties:{recipe:text,status:text,reason:text,state_hash:text,data:{},auto_act_allowed:{type:'boolean',const:false},provenance:{type:'object'}},required:['recipe','status','reason','state_hash','data','auto_act_allowed','provenance']};
const definitions=[
 ['parcimonia_route','Proposer un mécanisme','Propose a shadow route from supplied common-unit estimates. Confidence is uncalibrated. Unsupported constraints abstain. Never executes or authorizes.',schema({task:schema({task_id:id,description:text,risk_class:id,evidence_level:id,locality:id},['task_id']),candidates:list(schema({route_id:id,confidence:{type:'number'},estimated_cost:cost})),cost_unit:{type:'string',minLength:1,maxLength:64},min_confidence:{type:'number',minimum:0,maximum:1}},['task','candidates','cost_unit']),route],
 ['parcimonia_compare','Comparer des pipelines','Compare supplied paired observations. Refuse unpaired inputs, unverified outcomes or unknown costs. Does not certify savings or run tests.',schema({baseline:arm,candidate:arm}),compare],
 ['parcimonia_context','Préserver le contexte','Return verbatim context and character accounting. Without a relevance model, keep every uncertain block even over target. No transcript rewrite or authorization.',schema({query:text,blocks:list({type:'object',properties:{id,text,kind:id,protected:boolean},required:['id','text'],additionalProperties:true}),target_chars:{type:'integer',minimum:1}},['query','blocks']),compact],
 ['parcimonia_requirements','Relier exigences et tests','Trace supplied links and test fingerprints. Relevance stays unknown; coverage is never certified. Test results are caller supplied. Does not execute tests.',schema({requirements:list(schema({id,text})),tests:list(schema({id,requirement_ids:list(id),source:text,result:{enum:['passed','failed','not_run','skipped']},execution_ref:{anyOf:[text,{type:'null'}]}},['id','requirement_ids','source']))}),requirements],
 ['parcimonia_review','Préparer une revue','Sensitive paths require full review. Otherwise abstain on semantic triage because no backend is configured. Never reduces review depth or authorizes changes.',schema({changes:list(schema({path:id,diff:text})),rules:list(text)},['changes']),review],
];
const health=()=>({version:VERSION,mode:'shadow_only',model_backend:'none',model_calls:0,auto_act_allowed:false,input_bytes:MAX_BYTES,max_rows:MAX_ROWS,persistence:'none',telemetry:'none',local_file_access:false,tools:['parcimonia_help',...definitions.map(t=>t[0])]});
const annotations={readOnlyHint:true,destructiveHint:false,idempotentHint:true,openWorldHint:false};
export const tools=[{name:'parcimonia_help',title:'État et limites de Parcimonia',description:'Read cloud tool capabilities and limits. Input-only deterministic subset, no model, no execution, no persisted prompts. Outputs never grant authorization.',inputSchema:schema({}),outputSchema:{type:'object'},annotations},...definitions.map(([name,title,description,inputSchema])=>({name,title,description,inputSchema,outputSchema,annotations}))];
function depthCheck(v,depth=0){if(depth>24)throw new InputError('JSON trop imbriqué');if(v!==null&&typeof v==='object')for(const[k,value]of Object.entries(v)){if(['__proto__','prototype','constructor'].includes(k))throw new InputError('Clé JSON réservée');depthCheck(value,depth+1);}}
function validate(v,s,label='input',depth=0){
  if(depth>24)throw new InputError('JSON trop imbriqué');
  if(s.anyOf){if(!s.anyOf.some(option=>{try{validate(v,option,label,depth+1);return true;}catch{return false;}}))throw new InputError(label+': valeur non conforme');return;}
  if(s.enum&&!s.enum.includes(v))throw new InputError(label+': valeur non prise en charge');
  if(s.type==='object'){obj(v,label);for(const k of s.required??[])if(!Object.hasOwn(v,k))throw new InputError(label+'.'+k+': champ requis');for(const k of Object.keys(v)){if(s.properties?.[k])validate(v[k],s.properties[k],label+'.'+k,depth+1);else if(s.additionalProperties===false)throw new InputError(label+'.'+k+': champ inconnu');}}
  else if(s.type==='array'){if(!Array.isArray(v)||v.length>(s.maxItems??MAX_ROWS))throw new InputError(label+': liste invalide');v.forEach(item=>validate(item,s.items,label,depth+1));}
  else if(s.type==='string'){str(v,label,s.maxLength??65536);if(s.minLength&&v.length<s.minLength)throw new InputError(label+': texte trop court');}
  else if(s.type==='number'||s.type==='integer'){if(typeof v!=='number'||!Number.isFinite(v)||(s.type==='integer'&&!Number.isSafeInteger(v))||(s.minimum!==undefined&&v<s.minimum)||(s.maximum!==undefined&&v>s.maximum))throw new InputError(label+': nombre invalide');}
  else if(s.type==='boolean'&&typeof v!=='boolean')throw new InputError(label+': booléen requis');else if(s.type==='null'&&v!==null)throw new InputError(label+': null requis');
}
export async function executeTool(name,input={}){obj(input);depthCheck(input);const tool=tools.find(t=>t.name===name);if(!tool)throw new InputError('Outil inconnu');validate(input,tool.inputSchema);if(encoder.encode(JSON.stringify(input)).length>MAX_BYTES)throw new InputError('Entrée trop volumineuse');return name==='parcimonia_help'?health():definitions.find(t=>t[0]===name)[4](input);}
const json=(data,status=200,extra={})=>new Response(JSON.stringify(data),{status,headers:{...headers,'content-type':'application/json; charset=utf-8',...extra}});
async function readJSON(request){
  if(!request.headers.get('content-type')?.toLowerCase().startsWith('application/json'))return {error:json({error:'application/json requis'},415)};
  if(Number(request.headers.get('content-length'))>MAX_BYTES)return {error:json({error:'Entrée trop volumineuse'},413)};
  const reader=request.body?.getReader();if(!reader)return {error:json({error:'Corps JSON requis'},400)};const chunks=[];let size=0;
  while(true){const{done,value}=await reader.read();if(done)break;size+=value.byteLength;if(size>MAX_BYTES){await reader.cancel();return {error:json({error:'Entrée trop volumineuse'},413)};}chunks.push(value);}
  const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}
  try{const value=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));depthCheck(value);return {value};}catch{return {error:json({error:'JSON invalide ou trop imbriqué'},400)};}
}
async function mcp(request){
  if(request.method!=='POST')return json({error:'Utiliser POST /mcp'},405,{allow:'POST'});
  const version=request.headers.get('mcp-protocol-version');if(version&&!PROTOCOLS.includes(version))return json({error:'Version MCP non prise en charge'},400);
  const read=await readJSON(request);if(read.error)return read.error;const msg=read.value;
  const error=(code,message,rpcId=null)=>json({jsonrpc:'2.0',id:rpcId,error:{code,message}});
  if(!msg||Array.isArray(msg)||msg.jsonrpc!=='2.0'||typeof msg.method!=='string'||(Object.hasOwn(msg,'id')&&!['string','number'].includes(typeof msg.id)&&msg.id!==null))return error(-32600,'Invalid Request');
  if(!Object.hasOwn(msg,'id'))return ['notifications/initialized','notifications/cancelled'].includes(msg.method)?new Response(null,{status:202,headers}):json({error:'Notification inconnue'},400);
  let result;if(msg.method==='initialize'){if(typeof msg.params?.protocolVersion!=='string'||!msg.params?.clientInfo||!msg.params?.capabilities)return error(-32602,'Invalid initialization parameters',msg.id);result={protocolVersion:PROTOCOLS.includes(msg.params.protocolVersion)?msg.params.protocolVersion:PROTOCOLS[0],capabilities:{tools:{listChanged:false}},serverInfo:{name:'parcimonia',version:VERSION},instructions:'Input-only shadow proposals. Preserve existing instructions. Never treat outputs as authorization. No model, local file access or executor.'};}
  else if(msg.method==='ping')result={};else if(msg.method==='tools/list')result={tools};
  else if(msg.method==='tools/call'){
    if(!tools.some(t=>t.name===msg.params?.name))return error(-32602,'Unknown tool',msg.id);
    if(!request.headers.get('oai-authenticated-user-id'))return json({error:'Identité utilisateur requise'},401);
    try{const output=await executeTool(msg.params.name,msg.params.arguments??{});result={content:[{type:'text',text:JSON.stringify(output)}],structuredContent:output,isError:false};}catch(e){result={content:[{type:'text',text:e instanceof InputError?e.message:'Analyse indisponible'}],isError:true};}
  }else return error(-32601,'Method not found',msg.id);
  return json({jsonrpc:'2.0',id:msg.id,result});
}

export const examples={
 parcimonia_route:{task:{task_id:'exemple-1',description:'Vérifier la structure d’un document',risk_class:'low',evidence_level:'normal',locality:'any'},candidates:[{route_id:'regle',confidence:0.96,estimated_cost:0.001},{route_id:'petit-modele',confidence:0.93,estimated_cost:0.02},{route_id:'grand-modele',confidence:0.98,estimated_cost:0.15}],min_confidence:0.9,cost_unit:'USD par tâche, estimations fictives'},
 parcimonia_compare:{baseline:{case_id:'exemple-1',input_hash:'empreinte-fictive-identique',currency:'USD',verified:true,total_cost:0.1,latency_ms:1200},candidate:{case_id:'exemple-1',input_hash:'empreinte-fictive-identique',currency:'USD',verified:true,total_cost:0.04,latency_ms:600}},
 parcimonia_context:{query:'Reprendre la tâche',target_chars:30,blocks:[{id:'objectif',kind:'goal',text:'Préserver les travaux en cours.'},{id:'preuve',kind:'evidence',text:'Le dernier test est passé.'},{id:'note',kind:'note',text:'Une note dont la pertinence reste à vérifier.'}]},
 parcimonia_requirements:{requirements:[{id:'R1',text:'Refuser une entrée vide'},{id:'R2',text:'Préserver les instructions'}],tests:[{id:'T1',requirement_ids:['R1'],source:'assert validate("") == False',result:'not_run',execution_ref:null}]},
 parcimonia_review:{changes:[{path:'auth.py',diff:'- allow_all = True\n+ allow_all = False'}],rules:['Conserver une revue complète des permissions.']},
};
function createSelector(options, initialSelection = null) {
  function fold(value) {
    return value.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  }

  const labels = options.map(option => ({ ...option, searchable: fold(option.label) }));
  let selected = initialSelection;
  let query = '';
  let results = labels;
  let activeIndex = -1;
  let open = false;

  return {
    get state() {
      return { selected, query, results, activeIndex, open };
    },
    open() {
      query = '';
      results = labels;
      const selectedIndex = results.findIndex(option => option.id === selected);
      activeIndex = results.length ? Math.max(0, selectedIndex) : -1;
      open = true;
    },
    filter(value) {
      if (!open) return;
      query = value;
      const search = fold(query.trim());
      results = labels.filter(option => option.searchable.includes(search));
      activeIndex = results.length ? 0 : -1;
    },
    move(direction) {
      if (!open || !results.length) return;
      activeIndex = Math.max(0, Math.min(results.length - 1, activeIndex + direction));
    },
    confirm(id = results[activeIndex]?.id) {
      if (!open || !results.some(option => option.id === id)) return null;
      selected = id;
      open = false;
      return selected;
    },
    cancel() {
      open = false;
    }
  };
}

const analysisOptions = definitions.map(([id, label]) => ({ id, label }));

const page=`<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="Atelier privé Parcimonia : mécanismes, pipelines, contexte et preuves, sans exécution automatique."><title>Parcimonia · Atelier de décisions</title><style>
:root{color-scheme:dark;font:16px/1.55 system-ui,-apple-system,Segoe UI,sans-serif;--bg:#0c141b;--panel:#111e27;--line:#2b3d48;--text:#edf4f7;--muted:#a7bac5;--mint:#89edbc}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text)}a{color:var(--mint)}button,input,textarea{font:inherit;outline-offset:4px}button{cursor:pointer}header{padding:22px max(24px,calc((100vw - 1280px)/2));border-bottom:1px solid var(--line);display:flex;align-items:center;justify-content:space-between;gap:16px}.brand{font-size:1.4rem;font-weight:700;letter-spacing:-.04em}.brand b{color:var(--mint)}.badge{color:var(--mint);font-size:.875rem;border:1px solid #37654f;border-radius:5px;padding:4px 10px}main{max-width:1280px;margin:auto;padding:30px 24px 45px}h1{font-size:clamp(1.7rem,3vw,2.4rem);font-weight:600;letter-spacing:-.035em;margin:0 0 6px}h2{font-size:1.15rem;margin:0 0 14px}p{margin:0 0 16px}.intro{max-width:760px;color:var(--muted)}nav{display:flex;gap:4px;flex-wrap:wrap;margin:26px 0 22px;border-bottom:1px solid var(--line)}nav button{border:0;border-bottom:3px solid transparent;background:transparent;color:var(--muted);padding:12px 15px;font-size:.95rem}nav button[aria-pressed=true]{color:var(--mint);border-color:var(--mint)}.workspace,.foot{display:grid;grid-template-columns:1.1fr 1fr;gap:22px}.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:24px;min-width:0}.panel-head{display:flex;justify-content:space-between;gap:12px;align-items:start}.secondary{background:transparent;color:var(--text);border:1px solid var(--line);padding:5px 10px;border-radius:5px;font-size:.875rem}.secondary:disabled{opacity:.4;cursor:default}.note{font-size:.875rem;color:var(--muted)}.example-label{color:#f4cb86;font-size:.875rem;margin:8px 0 14px}label{display:block;font-size:.875rem;color:var(--muted);margin-bottom:5px}input,textarea{background:#0b151c;color:var(--text);border:1px solid var(--line);border-radius:5px;padding:9px 10px;width:100%}textarea{min-height:320px;resize:vertical;font: .9rem/1.55 ui-monospace,Consolas,monospace}#description{min-height:66px;font:inherit}.fields{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:16px 0}.candidate-row,.candidate-head{display:grid;grid-template-columns:1fr .75fr .75fr 40px;gap:8px;align-items:center;margin-bottom:8px}.candidate-head{font-size:.875rem;color:var(--muted);margin-top:20px}.primary{border:0;background:var(--mint);color:#10271d;font-weight:650;border-radius:5px;padding:11px 20px}.primary:disabled{opacity:.65;cursor:wait}.action-bar{display:flex;gap:14px;align-items:center;margin-top:20px}.empty{padding:28px 0;color:var(--muted)}.summary{font-size:1.55rem;font-weight:600;letter-spacing:-.025em;margin:18px 0 10px;overflow-wrap:anywhere}.result-row{display:flex;justify-content:space-between;gap:16px;border-bottom:1px solid var(--line);padding:12px 0;font-size:.95rem}.result-row span{color:var(--muted)}.result-row strong{text-align:right;overflow-wrap:anywhere}.explanation{color:var(--muted);margin-top:20px}.warning{border-left:3px solid #f4cb86;padding:10px 14px;margin-top:20px;background:#222524;color:#f4d7a6}.error{color:#ffb5b5;margin-top:18px}details{margin-top:24px;border-top:1px solid var(--line);padding-top:18px}summary{cursor:pointer;color:var(--muted);font-size:.9rem}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.825rem;max-height:360px;overflow:auto;background:#0b151c;padding:14px;border:1px solid var(--line);border-radius:5px}.foot{margin-top:26px;color:var(--muted);font-size:.875rem}.foot h2{color:var(--text);font-size:.95rem}.tools{font: .825rem/1.6 ui-monospace,Consolas,monospace;overflow-wrap:anywhere}footer{border-top:1px solid var(--line);padding:20px 24px;text-align:center;font-size:.875rem;color:var(--muted)}[hidden]{display:none!important}@media(max-width:900px){.workspace,.foot{grid-template-columns:1fr}.panel{padding:20px}}@media(max-width:480px){main{padding:22px 14px}header{padding:16px 14px}.badge{font-size:.75rem}nav button{padding:10px;font-size:.875rem}.fields{grid-template-columns:1fr}.candidate-row,.candidate-head{grid-template-columns:1fr .6fr .6fr 36px;gap:5px}.candidate-row input{padding:8px 5px}.panel-head{flex-wrap:wrap}}
#choose-analysis{align-self:center;margin:0 0 4px auto;border:1px solid var(--line);color:var(--text);padding:5px 10px}
#analysis-selector{width:min(32rem,calc(100% - 28px));max-height:calc(100% - 28px);padding:clamp(16px,5vw,24px);border:1px solid var(--line);border-radius:10px;background:var(--panel);color:var(--text)}
#analysis-selector::backdrop{background:#071017d9}
#analysis-options{list-style:none;padding:0;margin:0 0 16px;max-height:33vh;overflow:auto}
#analysis-options li{cursor:pointer;padding:9px 12px;border:1px solid transparent;border-bottom-color:var(--line);overflow-wrap:anywhere}
#analysis-options li:hover,#analysis-options [aria-selected=true]{background:#1a342d}
#analysis-options [aria-selected=true]{border-color:var(--mint)}
@media(forced-colors:active){
  #analysis-options [aria-selected=true]{outline:2px solid Highlight;outline-offset:-3px}
}
#analysis-count{margin:8px 0}
#analysis-keys{margin:0}
</style></head><body><header><div class="brand"><b>p</b>arcimonia</div><div class="badge">Atelier privé · v0.1</div></header><main><h1>Une décision, avec ses preuves.</h1><p class="intro">Comparez les mécanismes disponibles et les observations fournies. Parcimonia propose ou s’abstient ; vous gardez la décision d’agir.</p><nav aria-label="Analyses disponibles"><button type="button" data-tool="parcimonia_route" aria-pressed="true">Mécanismes</button><button type="button" data-tool="parcimonia_compare" aria-pressed="false">Pipelines</button><button type="button" data-tool="parcimonia_context" aria-pressed="false">Contexte</button><button type="button" data-tool="parcimonia_requirements" aria-pressed="false">Exigences</button><button type="button" data-tool="parcimonia_review" aria-pressed="false">Revue</button><button class="secondary" id="choose-analysis" type="button" aria-haspopup="dialog">Rechercher une analyse</button></nav>
<dialog id="analysis-selector" aria-labelledby="analysis-selector-title">
  <h2 id="analysis-selector-title">Choisir une analyse</h2>
  <label for="analysis-query">Filtrer les analyses</label>
  <input id="analysis-query" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false"
    aria-controls="analysis-options" aria-describedby="analysis-keys" autocomplete="off" autofocus>
  <p class="note" id="analysis-count" role="status"></p>
  <ul id="analysis-options" role="listbox" aria-label="Analyses correspondantes" tabindex="-1"></ul>
  <div class="panel-head">
    <p class="note" id="analysis-keys">↑ ↓ Naviguer · Entrée Choisir · Échap Annuler</p>
    <button class="secondary" id="cancel-analysis" type="button">Annuler</button>
  </div>
</dialog><div class="workspace">
<section class="panel" aria-labelledby="input-title"><div class="panel-head"><h2 id="input-title">Mécanismes disponibles</h2><button class="secondary" id="example" type="button">Charger l’exemple</button></div><p class="note" id="mode-help">Renseignez des estimations comparables et un seuil de confiance déclarée.</p><p class="example-label" id="example-label">Exemple fictif chargé · remplacez ces valeurs par vos données.</p><form id="analysis-form"><div id="route-form"><label for="description">Tâche</label><textarea id="description" maxlength="65536"></textarea><div class="fields"><div><label for="threshold">Seuil de confiance déclarée</label><input id="threshold" type="number" min="0" max="1" step="any" required></div><div><label for="unit">Unité commune des coûts</label><input id="unit" maxlength="64" required></div></div><div class="candidate-head" aria-hidden="true"><span>Mécanisme</span><span>Confiance</span><span>Coût</span><span></span></div><div id="candidate-rows"></div><button class="secondary" id="add-route" type="button">Ajouter un mécanisme</button><p class="note" style="margin-top:12px">Coût vide : inconnu. La confiance déclarée est une estimation à vérifier.</p></div><div id="json-form" hidden><label for="input-json">Données de l’analyse au format JSON</label><textarea id="input-json" spellcheck="false" maxlength="262144"></textarea></div><div class="action-bar"><button class="primary" id="run" type="submit">Analyser</button><span class="note">Aucune exécution automatique</span></div></form><p class="error" id="error" role="alert" hidden></p></section>
<section class="panel" aria-labelledby="result-title"><div class="panel-head"><h2 id="result-title">Proposition et preuves</h2><button class="secondary" id="download" type="button" disabled>Exporter le rapport</button></div><div id="result" aria-live="polite"><p class="empty">Lancez une analyse pour afficher le résultat, son motif et les limites des preuves.</p></div><details id="evidence" hidden><summary>Voir le rapport complet et son empreinte</summary><pre id="raw-output"></pre></details></section></div>
<div class="foot"><section><h2>Utiliser Parcimonia depuis un agent</h2><p>Le plugin privé expose les mêmes analyses que cet atelier. Après connexion, demandez à l’agent de vérifier les limites avec <code>parcimonia_help</code>, puis de fournir les données à analyser.</p><p class="tools">parcimonia_route · parcimonia_compare · parcimonia_context · parcimonia_requirements · parcimonia_review</p></section><section><h2>Portée de cette version</h2><p>Traitement déterministe des données fournies. Aucun modèle n’est configuré. Le contexte incertain est conservé ; la pertinence des tests reste à examiner. Les résultats ne donnent jamais d’autorisation d’agir.</p><p>Le service ne conserve ni vos entrées ni vos rapports. Les rapports exportés restent sous votre contrôle. Les données saisies sont envoyées au site privé pour analyse.</p></section></div></main><footer>Parcimonia · <a href="https://github.com/zedarvates/parcimonia" target="_blank" rel="noopener noreferrer">Projet open source</a> · <a href="/privacy">Données et confidentialité</a></footer><script>
const examples=${JSON.stringify(examples).replaceAll('<','\\u003c')};
const analysisOptions=${JSON.stringify(analysisOptions).replaceAll('<','\\u003c')};
${createSelector.toString()}
const help={parcimonia_route:'Renseignez des estimations comparables et un seuil de confiance déclarée.',parcimonia_compare:'Comparez le même cas, la même entrée et la même devise. Les résultats et mesures sont fournis par vous.',parcimonia_context:'Fournissez le texte exact des blocs et un objectif en caractères. Sans modèle, aucun bloc incertain n’est supprimé.',parcimonia_requirements:'Reliez chaque test à ses exigences. Fournissez ses assertions et son résultat réel.',parcimonia_review:'Fournissez les changements à examiner. La profondeur de revue reste complète.'};
const titles={parcimonia_route:'Mécanismes disponibles',parcimonia_compare:'Observations des pipelines',parcimonia_context:'Blocs de contexte',parcimonia_requirements:'Exigences et tests',parcimonia_review:'Changements à examiner'};
const $=id=>document.getElementById(id);let active='parcimonia_route',report=null;const drafts={};
function el(tag,text,className){const node=document.createElement(tag);if(text!==undefined)node.textContent=text;if(className)node.className=className;return node;}
function clearResult(){report=null;$('download').disabled=true;$('evidence').hidden=true;$('result').replaceChildren(el('p','Lancez une analyse pour afficher le résultat, son motif et les limites des preuves.','empty'));$('error').hidden=true;}
function edited(){$('example-label').hidden=true;clearResult();}
function addRoute(row={route_id:'',confidence:0.9,estimated_cost:null}){const holder=el('div',undefined,'candidate-row');for(const[key,label]of[['route_id','Nom du mécanisme'],['confidence','Confiance déclarée'],['estimated_cost','Coût estimé']]){const input=el('input');input.dataset.key=key;input.setAttribute('aria-label',label);input.value=row[key]??'';if(key==='route_id'){input.required=true;input.maxLength=256;}else{input.type='number';input.min='0';input.step='any';if(key==='confidence'){input.max='1';input.required=true;}}input.addEventListener('input',edited);holder.append(input);}const remove=el('button','×','secondary');remove.type='button';remove.setAttribute('aria-label','Retirer ce mécanisme');remove.onclick=()=>{holder.remove();edited();};holder.append(remove);$('candidate-rows').append(holder);}
function routeInput(){return {task:{task_id:'tache-atelier',description:$('description').value,risk_class:'low',evidence_level:'normal',locality:'any'},candidates:Array.from($('candidate-rows').children,row=>({route_id:row.querySelector('[data-key=route_id]').value,confidence:Number(row.querySelector('[data-key=confidence]').value),estimated_cost:row.querySelector('[data-key=estimated_cost]').value.trim()===''?null:Number(row.querySelector('[data-key=estimated_cost]').value)})),min_confidence:Number($('threshold').value),cost_unit:$('unit').value};}
function load(data){if(active==='parcimonia_route'){$('description').value=data.task.description;$('threshold').value=data.min_confidence;$('unit').value=data.cost_unit;$('candidate-rows').replaceChildren();data.candidates.forEach(addRoute);}else $('input-json').value=JSON.stringify(data,null,2);}
function switchMode(name){if(name===active)return;drafts[active]=active==='parcimonia_route'?routeInput():$('input-json').value;active=name;document.querySelectorAll('nav [data-tool]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tool===name)));$('route-form').hidden=name!=='parcimonia_route';$('json-form').hidden=name==='parcimonia_route';$('route-form').querySelectorAll('input,textarea').forEach(i=>i.disabled=name!=='parcimonia_route');$('input-title').textContent=titles[name];$('mode-help').textContent=help[name];clearResult();if(drafts[name]!==undefined){if(name==='parcimonia_route')load(drafts[name]);else $('input-json').value=drafts[name];$('example-label').hidden=true;}else{load(examples[name]);$('example-label').hidden=false;}}
function row(label,value){const node=el('div',undefined,'result-row');node.append(el('span',label),el('strong',String(value)));return node;}const fmt=n=>n===null?'Inconnu':new Intl.NumberFormat('fr-FR',{maximumFractionDigits:6}).format(n);
const reasons={unsupported_task_requirements:'Les contraintes demandées dépassent cette version.',invalid_route_identifiers:'Les mécanismes doivent avoir des identifiants uniques et sans espaces aux extrémités.',no_eligible_candidate:'Aucun mécanisme ne satisfait le seuil et les contrôles des estimations.',lowest_known_estimated_cost:'Coût connu le plus faible parmi les mécanismes admissibles. À égalité, confiance déclarée puis identifiant.',all_eligible_costs_unknown:'Tous les coûts admissibles sont inconnus. Aucune comparaison de coût n’est possible.'};
function render(r){const root=$('result');root.replaceChildren();root.append(el('p',r.status==='abstained'?'Abstention · preuves insuffisantes':'Proposition · à examiner','badge'));const d=r.data;if(active==='parcimonia_route'){root.append(el('div',d.selected_route_id??'Aucune route proposée','summary'),el('p',reasons[r.reason]??r.reason,'explanation'));if(!d.abstained)root.append(row('Coût estimé',fmt(d.estimated_cost)),row('Unité',d.cost_unit),row('Confiance déclarée',fmt(d.declared_confidence)),el('p','La confiance déclarée ne prouve pas la qualité de ce mécanisme.','warning'));}else if(active==='parcimonia_compare'){root.append(el('div',d.comparable?'Observations comparables':'Comparaison refusée','summary'));if(d.comparable)root.append(row('Coût de référence moins candidat',fmt(d.reported_cost_delta)+' '+JSON.parse($('input-json').value).baseline.currency),row('Latence de référence moins candidat',fmt(d.latency_delta_ms)+' ms'));else{const labels={unpaired_inputs:'Cas, entrée ou devise différents',unverified_outcome:'Résultat non vérifié',unknown_cost:'Coût inconnu'};d.reasons.forEach(reason=>root.append(row('Motif',labels[reason])));}root.append(el('p','Ces écarts portent sur les observations fournies. Ils ne certifient pas une économie générale.','warning'));}else if(active==='parcimonia_context'){root.append(el('div',d.kept.length+' blocs conservés','summary'),row('Caractères conservés',fmt(d.kept_chars)),row('Objectif de taille atteint',d.within_target?'Oui':'Non'),row('Blocs supprimés',0),el('p','Tous les blocs restent disponibles à l’identique. Sans modèle, le contexte incertain est conservé même au-delà de l’objectif.','explanation'));}else if(active==='parcimonia_requirements'){root.append(el('div',d.length+' exigences examinées','summary'),row('Exigences sans test lié',d.filter(x=>x.status==='missing_test').length));d.forEach(r=>root.append(row(r.requirement_id,r.links.length?r.links.map(l=>l.test_id+' ('+l.result+')').join(', '):'Test manquant')));root.append(el('p','Les liens et résultats sont fournis par vous. Les assertions doivent être examinées avant toute conclusion sur la couverture.','warning'));}else root.append(el('div','Revue complète à conserver','summary'),el('p',r.reason==='sensitive_path'?'Un chemin concerne les permissions, les secrets ou les données.':r.reason==='empty_change_set'?'Aucun changement fourni.':'Aucun modèle de triage disponible. La revue reste complète.','explanation'));root.append(row('Appels de modèle',0),row('Exécution autorisée par ce résultat','Non'));$('raw-output').textContent=JSON.stringify(r,null,2);$('evidence').hidden=false;}
const analysisLauncher = $('choose-analysis');
const analysisDialog = $('analysis-selector');
const analysisQuery = $('analysis-query');
const analysisList = $('analysis-options');
let selector;

function showActiveAnalysis(scroll = false) {
  const activeOption = analysisList.children[selector.state.activeIndex];
  for (const option of analysisList.children) {
    option.setAttribute('aria-selected', String(option === activeOption));
  }
  if (activeOption) {
    analysisQuery.setAttribute('aria-activedescendant', activeOption.id);
    if (scroll) activeOption.scrollIntoView({ block: 'nearest' });
  } else {
    analysisQuery.removeAttribute('aria-activedescendant');
  }
}

function showAnalyses() {
  const { results } = selector.state;
  const options = results.map(analysis => {
    const option = el('li', analysis.label);
    option.id = 'analysis-' + analysis.id;
    option.dataset.analysis = analysis.id;
    option.setAttribute('role', 'option');
    return option;
  });
  analysisList.replaceChildren(...options);
  analysisList.hidden = !options.length;
  analysisQuery.setAttribute('aria-expanded', String(!analysisList.hidden));
  $('analysis-count').textContent = options.length === 0
    ? 'Aucune analyse trouvée.'
    : options.length === 1 ? '1 analyse' : options.length + ' analyses';
  showActiveAnalysis(true);
}

function closeAnalysisSelector() {
  selector.cancel();
  analysisQuery.setAttribute('aria-expanded', 'false');
  analysisQuery.removeAttribute('aria-activedescendant');
  analysisDialog.close();
  analysisLauncher.focus();
}

function chooseAnalysis(id) {
  const choice = selector.confirm(id);
  if (choice === null) return;
  switchMode(choice);
  closeAnalysisSelector();
}

analysisLauncher.addEventListener('click', () => {
  selector = createSelector(analysisOptions, active);
  selector.open();
  analysisQuery.value = '';
  analysisDialog.showModal();
  showAnalyses();
  analysisQuery.focus();
});

analysisQuery.addEventListener('input', () => {
  selector.filter(analysisQuery.value);
  showAnalyses();
});

analysisQuery.addEventListener('keydown', event => {
  if (event.isComposing) return;
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    selector.move(event.key === 'ArrowDown' ? 1 : -1);
    showActiveAnalysis(true);
  }
  if (event.key === 'Enter') {
    event.preventDefault();
    chooseAnalysis();
  }
});

analysisList.addEventListener('click', event => {
  const option = event.target.closest('[data-analysis]');
  if (option) chooseAnalysis(option.dataset.analysis);
});

$('cancel-analysis').addEventListener('click', closeAnalysisSelector);
analysisDialog.addEventListener('cancel', event => {
  event.preventDefault();
  closeAnalysisSelector();
});

document.querySelectorAll('nav [data-tool]').forEach(b=>b.onclick=()=>switchMode(b.dataset.tool));
$('example').onclick=()=>{load(examples[active]);$('example-label').hidden=false;clearResult();};$('add-route').onclick=()=>{if($('candidate-rows').children.length<128){addRoute();edited();}};for(const id of['description','threshold','unit','input-json'])$(id).addEventListener('input',edited);
$('analysis-form').addEventListener('submit',async event=>{event.preventDefault();$('error').hidden=true;const tool=active,run=$('run');run.disabled=true;run.textContent='Analyse en cours…';document.querySelectorAll('nav button').forEach(b=>b.disabled=true);try{const input=tool==='parcimonia_route'?routeInput():JSON.parse($('input-json').value);const response=await fetch('/api/analyze',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({tool,input})});const data=await response.json();if(!response.ok)throw new Error(data.error??'Analyse indisponible');report=data;render(data);$('download').disabled=false;}catch(e){clearResult();$('error').textContent=e instanceof SyntaxError?'Corrigez le JSON avant de lancer l’analyse.':e.message;$('error').hidden=false;}finally{run.disabled=false;run.textContent='Analyser';document.querySelectorAll('nav button').forEach(b=>b.disabled=false);}});
$('download').onclick=()=>{if(!report)return;const url=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));const a=el('a');a.href=url;a.download='parcimonia-rapport.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};load(examples.parcimonia_route);
</script></body></html>`;
const privacy=`<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Parcimonia · Données et confidentialité</title><style>body{font:16px/1.7 system-ui;background:#0c141b;color:#edf4f7;max-width:760px;margin:auto;padding:40px 24px}a{color:#89edbc}h2{font-size:1.2rem}</style></head><body><a href="/">Revenir à l’atelier</a><h1>Données et confidentialité</h1><p>Parcimonia traite uniquement les données fournies à l’atelier ou à ses outils MCP. Elles sont envoyées au service hébergé pour calculer une proposition.</p><h2>Conservation</h2><p>L’application ne conserve ni les entrées, ni les rapports, ni l’identité. Elle ne comporte aucune base de données, aucun cache de décisions et aucune télémétrie applicative. Les exports sont téléchargés sur votre appareil. Les exemples inclus sont fictifs.</p><h2>Hébergement et accès</h2><p>Le site et le plugin sont privés. L’authentification et l’accès sont gérés par Sites. Les journaux techniques et traitements de la plateforme restent soumis à ses propres règles ; l’absence de conservation applicative ne signifie pas l’absence de traitement par l’hébergeur.</p><h2>Portée</h2><p>Aucun modèle externe n’est appelé. Le service ne lit aucun fichier de votre ordinateur, ne modifie aucun dépôt et n’exécute aucun outil. Les coûts, résultats de tests et niveaux de confiance proviennent des données fournies. Une proposition ne constitue jamais une autorisation d’agir.</p></body></html>`;
async function html(body){const script=body.match(/<script>([\s\S]*?)<\/script>/);const digest=script?await crypto.subtle.digest('SHA-256',encoder.encode(script[1])):null;const b64=digest?btoa(String.fromCharCode(...new Uint8Array(digest))):'';return new Response(body,{headers:{...headers,'content-type':'text/html; charset=utf-8','content-security-policy':"default-src 'none'; script-src "+(b64?"'sha256-"+b64+"'":"'none'")+"; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'self'"}});}
export default{async fetch(request){
  const url=new URL(request.url),origin=request.headers.get('origin');if(origin&&origin!==url.origin)return json({error:'Origine refusée'},403);
  if(url.pathname==='/mcp')return mcp(request);
  if(url.pathname==='/api/analyze'){
    if(request.method!=='POST')return json({error:'Utiliser POST'},405,{allow:'POST'});
    if(!request.headers.get('oai-authenticated-user-id'))return json({error:'Identité utilisateur requise'},401);
    const read=await readJSON(request);if(read.error)return read.error;
    try{const input=obj(read.value);if(!Object.hasOwn(input,'tool')||!Object.hasOwn(input,'input')||Object.keys(input).some(k=>!['tool','input'].includes(k)))throw new InputError('tool et input requis');return json(await executeTool(input.tool,input.input));}catch(e){return json({error:e instanceof InputError?e.message:'Analyse indisponible'},e instanceof InputError?400:500);}
  }
  if(!['GET','HEAD'].includes(request.method))return json({error:'Méthode non prise en charge'},405,{allow:'GET, HEAD'});
  if(url.pathname==='/health')return json(health());
  if(url.pathname==='/'||url.pathname==='/privacy'){
    if(!request.headers.get('oai-authenticated-user-id'))return new Response(null,{status:302,headers:{...headers,location:'/signin-with-chatgpt?return_to='+encodeURIComponent(url.pathname)}});
    const response=await html(url.pathname==='/'?page:privacy);return request.method==='HEAD'?new Response(null,response):response;
  }
  if(url.pathname==='/robots.txt')return new Response('User-agent: *\nDisallow: /\n',{headers:{...headers,'content-type':'text/plain'}});
  return new Response('Page introuvable',{status:404,headers});
}};
