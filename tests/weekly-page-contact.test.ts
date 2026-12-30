/** No hosted form submission. Exercise the rendered CTA's existing service
 * pre-selection contract and exact handler in an isolated mock subprocess. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import App from '../src/App';
import { getServicePage } from '../src/content/service-pages';

test('weekly home-staging page CTA and isolated contact receipt survive failed save and idempotent retry', () => {
 const page=getServicePage('home-staging');
 assert.ok(page);
 const html=renderToStaticMarkup(React.createElement(App,{initialPath:'/home-staging/'}));
 const url=html.match(/href="(\/contact\/\?service=[^"]+)" id="service-hero-cta"/)?.[1]?.replaceAll('&amp;','&');
 assert.ok(url);
 const params=new URL(url,'https://www.gingerhuffinteriors.com').searchParams;
 const serviceType=params.get('service');
 const landingVia=params.get('via');
 assert.equal(serviceType,page.inquiryService);
 assert.deepEqual(params.getAll('via'),['home-staging']);
 const body={name:'Offline QA Visitor',email:'visitor@example.test',phone:'',location:'Edwardsville, IL',serviceType,landingVia,investment:'Not sure yet',details:'Offline fixture-only home staging inquiry',website:'',submissionId:'fixture-home-staging-retry',startedAt:Date.now()-5000};
 const input=[{body},{command:'summary'},{command:'allow-storage'},{body},{body},{command:'summary'}].map(x=>JSON.stringify(x)).join('\n')+'\n';
 // Only essential process environment entries; no inherited provider secrets.
 const fixture=spawnSync(process.execPath,['--import','tsx','tests/weekly-page-contact-fixture.ts'],{input,encoding:'utf8',env:{PATH:process.env.PATH??'',HOME:process.env.HOME??'/tmp',NODE_ENV:'test'},timeout:10000});
 assert.equal(fixture.status,0,fixture.stderr);
 const [failure,before,allow,accepted,replay,after]=fixture.stdout.trim().split('\n').map(x=>JSON.parse(x));
 assert.equal(failure.status,503);assert.equal(failure.body.ok,undefined);
 assert.equal(before.providerCalls,0);assert.equal(before.crmCount,0);assert.equal(before.emailCount,0);
 assert.equal(allow.ok,true);assert.equal(accepted.status,200);assert.equal(replay.status,200);
 assert.equal(after.providerCalls,2);assert.equal(after.emailCount,1);assert.equal(after.crmCount,1);assert.equal(after.pending,0);
 assert.equal(after.crm[0].service_type,'Home Interiors');assert.equal(after.crm[0].email_status,'accepted');assert.equal(after.crm[0].email_provider_id,'fixture-mail-receipt');
 assert.equal(after.crm[0].page_url,'https://www.gingerhuffinteriors.com/home-staging/');
});

test('tampered or absent attribution keeps generic contact URL without disrupting inquiry', () => {
 for (const landingVia of [undefined,'https://attacker.invalid/','home-staging,home-staging',{url:'/home-staging/'},['home-staging']]) {
  const body={name:'Offline QA Visitor',email:'visitor@example.test',phone:'',location:'Edwardsville, IL',serviceType:'Home Interiors',investment:'Not sure yet',details:'Offline fixture-only home staging inquiry',website:'',landingVia,submissionId:'fixture-home-staging-invalid',startedAt:Date.now()-5000};
  const input=[{command:'allow-storage'},{body},{body},{command:'summary'}].map(x=>JSON.stringify(x)).join('\n')+'\n';
  const fixture=spawnSync(process.execPath,['--import','tsx','tests/weekly-page-contact-fixture.ts'],{input,encoding:'utf8',env:{PATH:process.env.PATH??'',HOME:process.env.HOME??'/tmp',NODE_ENV:'test'},timeout:10000});
  assert.equal(fixture.status,0,fixture.stderr);
  const [allow,accepted,replay,after]=fixture.stdout.trim().split('\n').map(x=>JSON.parse(x));
  assert.equal(allow.ok,true);assert.equal(accepted.status,200);assert.equal(replay.status,200);
  assert.equal(after.emailCount,1);assert.equal(after.crmCount,1);assert.equal(after.providerCalls,2);assert.equal(after.pending,0);
  assert.equal(after.crm[0].page_url,'https://www.gingerhuffinteriors.com/contact/');
  assert.equal(after.crm[0].service_type,'Home Interiors');
 }
});
