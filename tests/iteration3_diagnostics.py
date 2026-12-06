"""Targeted UI diagnostics without modifying any existing incident or user."""
import asyncio
import json
import traceback
from pathlib import Path
import requests
from dotenv import dotenv_values


async def run(page):
    base = dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    conf = dotenv_values('/app/backend/.env')
    auth = json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    out = {'maps': [], 'ai': {}, 'pending': {}, 'created': {'chat_messages': []}}
    contexts = []
    async def login(role):
        response = requests.post('https://api.clerk.com/v1/sign_in_tokens', headers={'Authorization':'Bearer '+conf['CLERK_SECRET_KEY']}, json={'user_id':auth[role]['uid'],'expires_in_seconds':600}, timeout=30)
        response.raise_for_status()
        ctx = await page.context.browser.new_context(viewport={'width':1920,'height':800})
        contexts.append(ctx)
        tab = await ctx.new_page()
        tab.set_default_timeout(6000)
        await tab.goto(base+'/sign-in')
        await tab.wait_for_function('window.Clerk && window.Clerk.loaded')
        await tab.evaluate("async ticket=>{let s=await window.Clerk.client.signIn.create({strategy:'ticket',ticket});await window.Clerk.setActive({session:s.createdSessionId});}",response.json()['token'])
        await tab.goto(base+'/app')
        await tab.get_by_test_id(role+'-dashboard-title').wait_for(timeout=20000)
        return tab
    async def slow_abort(route):
        await asyncio.sleep(2)
        await route.abort()
    try:
        citizen=await login('citizen')
        try:
            await citizen.get_by_test_id('emergency-ai-response-container').wait_for()
            await citizen.wait_for_timeout(800)
            prompt='TEST_Iteration3 diagnostic remember my kit code SILVER-OTTER and give one short flood tip.'
            cid=await citizen.evaluate("localStorage.getItem('disastershield-conversation-id')")
            out['ai']['initial_cid']=cid
            await citizen.get_by_test_id('emergency-ai-chat-input').fill(prompt)
            async with citizen.expect_response(lambda r:r.url.endswith('/api/assistant/chat'),timeout=90000) as response:
                await citizen.get_by_test_id('emergency-ai-chat-send-btn').click()
            r=await response.value
            await r.finished()
            body=await r.text()
            out['ai']['first_status']=r.status
            out['ai']['first_body']=body[:500]
            out['ai']['first_cid']=json.loads(r.request.post_data)['conversation_id']
            assert r.status==200 and '"delta"' in body
            await citizen.reload()
            await citizen.get_by_test_id('emergency-ai-response-container').get_by_text(prompt,exact=True).wait_for()
            out['ai']['reload_cid']=await citizen.evaluate("localStorage.getItem('disastershield-conversation-id')")
            await citizen.get_by_test_id('emergency-ai-chat-input').fill('TEST_Iteration3 diagnostic what is my kit code from the previous message?')
            async with citizen.expect_response(lambda r:r.url.endswith('/api/assistant/chat'),timeout=90000) as response:
                await citizen.get_by_test_id('emergency-ai-chat-send-btn').click()
            r=await response.value
            await r.finished()
            events=[json.loads(line[6:]) for line in (await r.text()).splitlines() if line.startswith('data: ')]
            answer=''.join(e.get('delta','') for e in events)
            out['ai']['answer']=answer
            out['ai']['second_cid']=json.loads(r.request.post_data)['conversation_id']
            assert out['ai']['first_cid']==out['ai']['reload_cid']==out['ai']['second_cid'] and 'SILVER' in answer and 'OTTER' in answer
            out['ai']['passed']=True
            print('PASS AI reload identity and contextual recall')
        except Exception:
            out['ai']['error']=traceback.format_exc()[-2000:]
            print('FAIL AI',out['ai']['error'])
        for role,tab in [('citizen',citizen),('admin',await login('admin')),('rescue',await login('rescue'))]:
            for width,height in [(1920,800),(390,844),(360,800)]:
                try:
                    await tab.set_viewport_size({'width':width,'height':height})
                    await tab.get_by_test_id('nav-map-link').click()
                    await tab.wait_for_timeout(900)
                    result=await tab.get_by_test_id('map-layer-incidents-toggle').evaluate("""e=>{let r=e.getBoundingClientRect();let hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return {y:r.y,hit:hit?.tagName,hitClass:hit?.className,offset:getComputedStyle(document.getElementById('map')).scrollMarginTop,childOffset:getComputedStyle(document.querySelector('.map-shell')).scrollMarginTop}}""")
                    result.update({'role':role,'width':width})
                    out['maps'].append(result)
                    print('MAP',result)
                    if role=='citizen' and width==1920:
                        await tab.screenshot(path='/app/test_reports/iteration3_map_occlusion.jpg',quality=40,full_page=False)
                except Exception as exc:
                    out['maps'].append({'role':role,'width':width,'error':str(exc)[:300]})
            await tab.set_viewport_size({'width':1920,'height':800})
            if role=='admin':
                try:
                    rid=json.loads(Path('/app/test_reports/iteration3_ui.json').read_text())['created']['incidents'][0]
                    await tab.get_by_test_id('admin-tab-incidents').click()
                    row=tab.get_by_test_id('admin-triage-incident-table').locator('article').filter(has_text=rid)
                    await tab.route('**/api/incidents/*/status',slow_abort)
                    await tab.route('**/api/incidents/*/assign',slow_abort)
                    status=row.locator('[data-testid^="admin-triage-status-select-"]')
                    assign=row.locator('[data-testid^="admin-triage-assign-select-"]')
                    await status.select_option('verified')
                    out['pending']['status_initial_disabled']=await status.is_disabled()
                    await assign.select_option('TEAM-01')
                    out['pending']['status_disabled_during_assign']=await status.is_disabled()
                    out['pending']['assign_disabled']=await assign.is_disabled()
                    await tab.wait_for_timeout(2300)
                    await tab.unroute('**/api/incidents/*/status')
                    await tab.unroute('**/api/incidents/*/assign')
                    await tab.get_by_test_id('admin-tab-risk').click()
                    await tab.route('**/api/risk/assessments',slow_abort)
                    await tab.get_by_test_id('risk-assessment-submit-button').click()
                    out['pending']['risk_disabled']=await tab.get_by_test_id('risk-assessment-submit-button').is_disabled()
                    out['pending']['risk_text']=await tab.get_by_test_id('risk-assessment-submit-button').inner_text()
                    await tab.wait_for_timeout(2200)
                    await tab.unroute('**/api/risk/assessments')
                    await tab.get_by_test_id('admin-tab-users').click()
                    await tab.get_by_test_id('admin-users-table').wait_for()
                    row=tab.get_by_test_id('admin-users-table').locator('article').filter(has_text='TEST_Iteration3 Disposable')
                    await tab.route('**/api/users/*/role',slow_abort)
                    role_select=row.locator('[data-testid^="admin-user-role-"]')
                    await role_select.select_option('rescue')
                    out['pending']['role_disabled']=await role_select.is_disabled()
                    await tab.wait_for_timeout(2200)
                    await tab.unroute('**/api/users/*/role')
                    print('PENDING admin',out['pending'])
                except Exception as exc:
                    out['pending']['admin_error']=str(exc)[:600]
                    print('FAIL pending',str(exc)[:600])
            if role=='rescue':
                try:
                    rid=json.loads(Path('/app/test_reports/iteration3_ui.json').read_text())['created']['incidents'][0]
                    row=tab.locator('[data-testid^="rescue-incident-"]').filter(has_text=rid)
                    await tab.route('**/api/incidents/*/status',slow_abort)
                    await row.locator('[data-testid^="rescue-in_progress-"]').click()
                    out['pending']['rescue_all_disabled']=all([await b.is_disabled() for b in await row.locator('button[data-testid^="rescue-"]').all()])
                    await tab.wait_for_timeout(2200)
                    await tab.unroute('**/api/incidents/*/status')
                    print('PENDING rescue',out['pending']['rescue_all_disabled'])
                except Exception as exc:
                    out['pending']['rescue_error']=str(exc)[:600]
                    print('FAIL rescue pending',str(exc)[:600])
    except Exception as exc:
        out['setup_error']=str(exc)[:600]
        print('FAIL setup',str(exc)[:600])
    finally:
        for ctx in contexts:
            await ctx.close()
        Path('/app/test_reports/iteration3_diagnostics.json').write_text(json.dumps(out,indent=2))
        print('RESULTS',json.dumps(out))