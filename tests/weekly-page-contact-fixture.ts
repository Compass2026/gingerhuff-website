/** Offline-only fixture. No actual HTTP server or real recipients, provider credentials or persistent stores. */
import { createInterface } from 'node:readline';
import { createContactHandler } from '../api/contact';
import type { Store } from '../lib/inquiry-delivery';
const records = new Map<string, unknown>();
const emails = new Map<string, string>();
const crmRows = new Map<string, any>();
let failStorage = true;
let providerCalls = 0;
let mockAttempts = 0;
const store: Store = {
  async read<T>(key:string) { return structuredClone(records.get(key) ?? null) as T|null; },
  async create<T>(key:string, value:T) {
    if (failStorage) throw new Error('fixture storage unavailable');
    if (!records.has(key)) records.set(key, structuredClone(value));
    return structuredClone(records.get(key)) as T;
  },
  async remove(key:string) { records.delete(key); },
  async list() { return { keys: [...records.keys()].filter(k=>k.includes('/pending/')) }; },
};
const crmUrl='https://crm.example.test/functions/v1/inquiry-intake';
const source='ginger-home-staging-fixture-only';
for (const key of Object.keys(process.env)) {
  if (/^(RESEND_|CONTACT_|CRM_|BLOB_|CRON_SECRET|VERCEL_)/.test(key)) delete process.env[key];
}
Object.assign(process.env, { RESEND_API_KEY:'not-a-real-key', CONTACT_FROM:'fixture@example.test', CONTACT_TO:'owner@example.test', CRM_INTAKE_URL:crmUrl, CRM_INTAKE_SOURCE:source, CRM_INTAKE_TOKEN:'not-a-real-token', BLOB_STORE_ID:'fixture-only', CRON_SECRET:'fixture-only' });
// Fail closed, even if the implementation tries a destination not in the fixture.
globalThis.fetch=async (input,init)=>{
  providerCalls++;
  const destination=String(input);
  const data=JSON.parse(String(init?.body));
  if (destination==='https://api.resend.com/emails') {
    if (data.to[0]!=='owner@example.test' || data.reply_to!=='visitor@example.test') throw new Error('non-fixture recipient');
    const idempotency=String((init?.headers as Record<string,string>)['Idempotency-Key']);
    if (!emails.has(idempotency)) emails.set(idempotency,'fixture-mail-receipt');
    return Response.json({id:emails.get(idempotency)});
  }
  if (destination===crmUrl) {
    if (data.email!=='visitor@example.test' || (init?.headers as Record<string,string>)['X-Compass-Source']!==source) throw new Error('non-fixture destination');
    crmRows.set(data.submission_id,data);
    return Response.json({ok:true,inquiry_id:data.submission_id});
  }
  throw new Error('Blocked unexpected fetch; no external network permitted');
};
const handler=createContactHandler(store);
const rl=createInterface({input:process.stdin,crlfDelay:Infinity});
for await (const line of rl) {
  try {
    const row=JSON.parse(line);
    if (row.command==='allow-storage') { failStorage=false; console.log(JSON.stringify({ok:true})); continue; }
    if (row.command==='summary') { console.log(JSON.stringify({providerCalls,mockAttempts,emailCount:emails.size,crmCount:crmRows.size,crm:[...crmRows.values()].map(x=>({page_url:x.page_url,service_type:x.service_type,email_status:x.email_status,email_provider_id:x.email_provider_id})),pending:[...records.keys()].filter(k=>k.includes('/pending/')).length})); continue; }
    if (row.body?.email!=='visitor@example.test') throw new Error('not the explicit fixture address');
    const result={status:0,body:{} as any};
    const req={method:'POST',headers:{origin:'https://www.gingerhuffinteriors.com','content-type':'application/json','x-vercel-forwarded-for':`fixture-${mockAttempts++}`},body:row.body};
    const res={statusCode:0,setHeader(){},end(s:string){result.status=this.statusCode;result.body=JSON.parse(s);}};
    await handler(req as any,res as any);
    console.log(JSON.stringify(result));
  } catch(error) { console.log(JSON.stringify({error:String(error)})); }
}
