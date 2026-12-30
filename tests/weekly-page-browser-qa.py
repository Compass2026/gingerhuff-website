"""Local-only optional Playwright QA. Pass exact built base and candidate checkouts.
Requires installed Python Playwright + Chromium, no project dependency or live host.
All site bytes are returned from dist by interception; every external request aborts.
A dead loopback proxy and host resolver prohibit live DNS/requests even on route error.
No hosted form submission: JSON is passed to local Node stdin using mock-only delivery.
Run: python tests/weekly-page-browser-qa.py /absolute/base /absolute/candidate
"""
import json, mimetypes, os, pathlib, statistics, subprocess, sys
from urllib.parse import urlsplit, unquote
from playwright.sync_api import sync_playwright
BASE, CANDIDATE = [pathlib.Path(x).resolve() for x in sys.argv[1:3]]
HOST='www.gingerhuffinteriors.com'
URL='https://'+HOST
RUNS=5
SETTINGS={'viewport':{'width':390,'height':844},'device_scale_factor':1,'is_mobile':True,'has_touch':True,'service_workers':'block','reduced_motion':'reduce'}
# Deliberate fixed lab gates, not a field-CWV claim: FCP<=1800, LCP<=2500,
# CLS<=0.1; median comparable regression >max(200ms,20%) is a failure.
# Local asset bytes can grow by no more than max(64KiB,10%) vs comparable page.
BUDGET={'FCP':1800,'LCP':2500,'CLS':0.1}
INIT="""window.__qa={lcp:0,cls:0};new PerformanceObserver(l=>{for(const e of l.getEntries())window.__qa.lcp=e.startTime}).observe({type:'largest-contentful-paint',buffered:true});new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)window.__qa.cls+=e.value}).observe({type:'layout-shift',buffered:true});"""

def route_local(context, dist, counter, contact=None):
    root=dist.resolve()
    def handle(route):
        req=route.request; u=urlsplit(req.url)
        if u.scheme!='https' or u.hostname!=HOST:
            counter['blocked']+=1; route.abort('blockedbyclient'); return
        if u.path=='/api/contact/' and req.method=='POST' and contact:
            status,data=contact(req.post_data_json); route.fulfill(status=status,content_type='application/json',body=json.dumps(data));return
        if req.method!='GET' or u.path.startswith('/api/'):
            route.abort('blockedbyclient');return
        relative=unquote(u.path).lstrip('/')
        f=(root/relative).resolve()
        if f.is_dir(): f=f/'index.html'
        if not f.is_relative_to(root) or not f.is_file():
            route.fulfill(status=404,body='Offline fixture not found');return
        data=f.read_bytes();counter['bytes']+=len(data);counter['requests']+=1
        route.fulfill(status=200,content_type=mimetypes.guess_type(f.name)[0] or 'application/octet-stream',body=data)
    context.route('**/*',handle)

def events(page):
    return page.evaluate("(window.dataLayer||[]).map(x=>Array.from(x)).filter(x=>x[0]==='event'&&x[1]==='generate_lead')")

def contact_case(browser, tampered=False):
    env={'PATH':os.environ['PATH'],'HOME':os.environ.get('HOME','/tmp'),'NODE_ENV':'test'}
    proc=subprocess.Popen(['node','--import','tsx','tests/weekly-page-contact-fixture.ts'],cwd=CANDIDATE,text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE,env=env,bufsize=1)
    def invoke(payload):
        proc.stdin.write(json.dumps(payload)+'\n');proc.stdin.flush();r=json.loads(proc.stdout.readline());assert 'error' not in r,r;return r
    bodies=[];statuses=[]
    def contact(body):
        bodies.append(body); r=invoke({'body':body});statuses.append(r['status']);return r['status'],r['body']
    context=browser.new_context(**SETTINGS); counter={'bytes':0,'requests':0,'blocked':0};route_local(context,CANDIDATE/'dist',counter,contact)
    page=context.new_page()
    try:
        if tampered:
            page.goto(URL+'/contact/?service=Home%20Interiors&via=home-staging&via=home-staging',wait_until='load')
        else:
            page.goto(URL+'/home-staging/',wait_until='load');page.locator('#service-hero-cta').click();page.wait_for_url('**/contact/?service=Home%20Interiors&via=home-staging')
        page.wait_for_function("document.querySelector('#input-service')?.value==='Home Interiors'")
        page.locator('#input-name').fill('Offline QA Visitor');page.locator('#input-email').fill('visitor@example.test');page.locator('#input-details').fill('Offline mock-only home staging inquiry');page.wait_for_timeout(2100)
        page.locator('#submit-intake-btn').click();page.locator('[role=alert]').wait_for();assert statuses==[503],statuses;assert events(page)==[];assert page.locator('#input-details').input_value()=='Offline mock-only home staging inquiry'
        before=invoke({'command':'summary'});assert before['providerCalls']==0 and before['crmCount']==0,before
        invoke({'command':'allow-storage'});page.locator('#submit-intake-btn').click();page.locator('#contact-success-box').wait_for();assert statuses==[503,200],statuses
        assert len(bodies)==2 and bodies[0]['submissionId']==bodies[1]['submissionId'];assert bodies[1]['serviceType']=='Home Interiors';assert len(events(page))==1,events(page)
        expected_event={'form_name':'design_inquiry','method':'website'} if tampered else {'form_name':'design_inquiry','method':'website','landing_page':'/home-staging/'}
        assert events(page)[0][2]==expected_event,events(page)
        assert ('landingVia' not in bodies[1]) if tampered else (bodies[1]['landingVia']=='home-staging')
        replay=invoke({'body':bodies[1]});assert replay['status']==200
        after=invoke({'command':'summary'});assert after['emailCount']==after['crmCount']==1 and after['providerCalls']==2 and after['pending']==0,after
        expected_path='/contact/' if tampered else '/home-staging/'
        assert after['crm'][0]['page_url']==URL+expected_path,after
        return {'statuses':statuses,'retry_same_id':True,'store_failure_provider_calls':before['providerCalls'],'mock_receipts':after,'analytics_event':events(page),'landing_attribution_verified':not tampered,'tampered_marker_ignored':tampered,'blocked_external_requests':counter['blocked']}
    finally:
        context.close();proc.stdin.close();proc.wait(timeout=10)

def measure(browser,worktree,path):
    context=browser.new_context(**SETTINGS);counter={'bytes':0,'requests':0,'blocked':0};route_local(context,worktree/'dist',counter)
    context.add_init_script(INIT);page=context.new_page();cdp=context.new_cdp_session(page);cdp.send('Emulation.setCPUThrottlingRate',{'rate':4});cdp.send('Network.enable');cdp.send('Network.setCacheDisabled',{'cacheDisabled':True})
    try:
        page.goto(URL+path,wait_until='load');page.evaluate('document.fonts.ready');page.wait_for_timeout(500)
        data=page.evaluate("({FCP:performance.getEntriesByName('first-contentful-paint')[0]?.startTime??null,LCP:window.__qa.lcp||null,CLS:window.__qa.cls,DOM:performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd,H1:document.querySelector('h1')?.textContent,overflow:document.documentElement.scrollWidth>innerWidth})")
        assert data['H1'] and data['FCP'] is not None and data['LCP'] is not None,data
        return {**data,**counter}
    finally: context.close()

def median(rows): return {k:round(statistics.median(r[k] for r in rows),3) for k in ('FCP','LCP','CLS','DOM','bytes','requests','blocked')}

def compare(left,right):
    return {k:{'base':left[k],'candidate':right[k],'delta':round(right[k]-left[k],3),'pass':right[k]-left[k]<=max(200,0.2*left[k]) if k in ('FCP','LCP') else (right[k]-left[k]<=max(65536,0.1*left[k]) if k=='bytes' else right[k]<=0.1)} for k in ('FCP','LCP','CLS','bytes')}

with sync_playwright() as p:
    args=['--no-sandbox','--disable-background-networking','--disable-quic','--host-resolver-rules=MAP * ~NOTFOUND','--proxy-server=http://127.0.0.1:1','--proxy-bypass-list=<-loopback>']
    browser=p.chromium.launch(executable_path=os.environ.get('QA_CHROMIUM','/usr/bin/chromium'),headless=True,args=args)
    try:
        receipt=contact_case(browser);tampered=contact_case(browser,tampered=True);print(json.dumps({'receipt':receipt,'tampered':tampered}),flush=True)
        groups={'base_parent':(BASE,'/home-makeovers/'),'candidate_parent':(CANDIDATE,'/home-makeovers/'),'base_contact':(BASE,'/contact/'),'candidate_contact':(CANDIDATE,'/contact/'),'candidate_new':(CANDIDATE,'/home-staging/')}
        samples={k:[] for k in groups}
        for i in range(RUNS):
            order=list(groups) if i%2==0 else list(reversed(groups))
            for k in order: samples[k].append(measure(browser,*groups[k]))
        medians={k:median(rows) for k,rows in samples.items()}
        result={'settings':{'viewport':'390x844','CPU_throttle':4,'cold_context_each':True,'network':'static interception; zero outbound; no network throttling','runs_each':RUNS},'budgets':BUDGET,'medians':medians,'samples':samples,'comparisons':{'parent':compare(medians['base_parent'],medians['candidate_parent']),'contact':compare(medians['base_contact'],medians['candidate_contact']),'new_vs_base_template':compare(medians['base_parent'],medians['candidate_new'])},'candidate_absolute':{k:{metric:medians[k][metric]<=val for metric,val in BUDGET.items()} for k in ['candidate_parent','candidate_contact','candidate_new']}}
        print(json.dumps({'performance':result}),flush=True)
    finally: browser.close()
