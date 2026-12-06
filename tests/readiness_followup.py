"""Targeted triage, map interaction, real assistant and injected failure-state checks."""
import asyncio
import json
from pathlib import Path
import requests
from dotenv import dotenv_values


async def run(page):
    base=dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    conf=dotenv_values('/app/backend/.env')
    auth=json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    previous=json.loads(Path('/app/test_reports/readiness_ui.json').read_text())
    rid=previous['created'][0]['id']
    out={'passed':[],'failed':[],'observations':[],'created':{'risk_assessments':[],'chat_messages':[]}}
    contexts=[]
    async def check(name,fn):
        try:
            await asyncio.wait_for(fn(),40)
            out['passed'].append(name)
            print('PASS',name)
        except Exception as e:
            out['failed'].append({'test':name,'error':str(e)[:700]})
            print('FAIL',name,str(e)[:700])
        Path('/app/test_reports/readiness_followup.json').write_text(json.dumps(out,indent=2))
    async def login(role):
        r=requests.post('https://api.clerk.com/v1/sign_in_tokens',headers={'Authorization':'Bearer '+conf['CLERK_SECRET_KEY']},json={'user_id':auth[role]['uid'],'expires_in_seconds':300},timeout=20)
        r.raise_for_status()
        ctx=await page.context.browser.new_context(viewport={'width':1920,'height':800})
        contexts.append(ctx)
        tab=await ctx.new_page()
        tab.set_default_timeout(8000)
        await tab.goto(base+'/sign-in')
        await tab.wait_for_function('window.Clerk && window.Clerk.loaded')
        await tab.evaluate("async ticket=>{let s=await window.Clerk.client.signIn.create({strategy:'ticket',ticket});await window.Clerk.setActive({session:s.createdSessionId});}",r.json()['token'])
        await tab.goto(base+'/app')
        await tab.get_by_test_id(role+'-dashboard-title').wait_for()
        return tab
    try:
        citizen=await login('citizen')
        async def maps():
            await citizen.get_by_test_id('disaster-map-section').scroll_into_view_if_needed()
            await citizen.evaluate('window.scrollBy(0,-200)')
            await citizen.wait_for_timeout(300)
            for key in ['incidents','shelters','risks']:
                toggle=citizen.get_by_test_id('map-layer-'+key+'-toggle')
                await toggle.uncheck()
                assert not await toggle.is_checked()
                await toggle.check()
            assert await citizen.locator('.leaflet-tile-loaded').count()>0
            async with citizen.expect_popup() as popup:
                await citizen.get_by_test_id('shelter-directions-0').click(force=True)
            p=await popup.value
            out['observations'].append({'shelter_url':p.url})
            assert 'openstreetmap.org' in p.url
            await p.close()
        await check('Map layers away from sticky header and shelter target',maps)
        async def ai():
            for lang in ['hi','mr','en']:
                await citizen.get_by_test_id('assistant-language-'+lang).click(force=True)
                await citizen.get_by_test_id('assistant-quick-prompt-'+lang+'-0').wait_for()
            await citizen.get_by_test_id('emergency-ai-chat-input').fill('TEST_Readiness Give two brief flood preparedness tips.')
            async with citizen.expect_response(lambda r:r.url.endswith('/api/assistant/chat')) as response:
                await citizen.get_by_test_id('emergency-ai-chat-send-btn').click(force=True)
            r=await response.value
            await r.finished()
            assert r.status==200 and '"delta"' in await r.text()
            cid=json.loads(r.request.post_data)['conversation_id']
            token=await citizen.evaluate('window.Clerk.session.getToken()')
            history=requests.get(base+'/api/assistant/history?limit=100',headers={'Authorization':'Bearer '+token},timeout=20).json()
            out['created']['chat_messages'].extend(m['id'] for m in history if m['conversation_id']==cid)
            await citizen.reload()
            await citizen.get_by_test_id('emergency-ai-response-container').get_by_text('TEST_Readiness Give two brief flood preparedness tips.',exact=True).wait_for()
            assert len(await citizen.locator('.chat-message.assistant').last.inner_text())>40
        await check('Real UI AI streaming, languages and reload persistence',ai)
        async def ai_failure():
            await citizen.route('**/api/assistant/chat',lambda route:route.abort())
            await citizen.get_by_test_id('emergency-ai-chat-input').fill('TEST_Readiness simulated connectivity failure')
            await citizen.get_by_test_id('emergency-ai-chat-send-btn').click(force=True)
            await citizen.get_by_test_id('emergency-ai-response-container').get_by_text('Guidance is temporarily unavailable. Please follow verified local authority information.',exact=True).wait_for()
            await citizen.unroute('**/api/assistant/chat')
        await check('Assistant failure UI with explicitly injected network failure',ai_failure)
        admin=await login('admin')
        async def triage():
            await admin.get_by_test_id('admin-tab-incidents').click(force=True)
            row=admin.get_by_test_id('admin-triage-incident-table').locator('article').filter(has_text=rid)
            status=row.locator('[data-testid^="admin-triage-status-select-"]')
            assignment=row.locator('[data-testid^="admin-triage-assign-select-"]')
            async with admin.expect_response(lambda r:f'/incidents/{rid}/status' in r.url) as response:
                await status.select_option('verified',force=True)
            assert (await response.value).status==200
            for team in ['TEAM-01','','TEAM-01']:
                async with admin.expect_response(lambda r:f'/incidents/{rid}/assign' in r.url) as response:
                    await assignment.select_option(team,force=True)
                r=await response.value
                assert r.status==200 and (await r.json())['assigned_team_id']==(team or None)
                await admin.wait_for_timeout(200)
        await check('Admin TEST incident verification, assignment and unassignment',triage)
        async def risk():
            await admin.get_by_test_id('admin-tab-risk').click(force=True)
            await admin.get_by_test_id('risk-location-input').fill('TEST_Readiness UI Risk')
            async with admin.expect_response(lambda r:r.url.endswith('/risk/assessments')) as response:
                await admin.get_by_test_id('risk-assessment-submit-button').click(force=True)
            r=await response.value
            assert r.status==201
            doc=await r.json()
            out['created']['risk_assessments'].append(doc['id'])
            await admin.get_by_test_id('simulated-risk-factor-4').wait_for()
            assert sum(f['contribution'] for f in doc['factors'])==doc['score']
            await admin.get_by_test_id('risk-historical_incidents-input').fill('1.5')
            async with admin.expect_response(lambda r:r.url.endswith('/risk/assessments')) as response:
                await admin.get_by_test_id('risk-assessment-submit-button').click(force=True)
            assert (await response.value).status==422
            assert await admin.get_by_test_id('admin-dashboard-title').is_visible()
        await check('Risk save and FastAPI validation feedback without crash',risk)
        async def users_failure():
            await admin.route('**/api/users',lambda route:route.abort())
            await admin.get_by_test_id('admin-tab-users').click(force=True)
            await admin.wait_for_timeout(1500)
            assert not await admin.get_by_test_id('users-loading-state').is_visible(), 'Failed user directory remains Loading user directory indefinitely; toast only, no retry'
        await check('Access directory recovery from injected connectivity failure',users_failure)
        rescue=await login('rescue')
        async def rescue_actions():
            row=rescue.locator('[data-testid^="rescue-incident-"]').filter(has_text=rid)
            await row.wait_for()
            async with rescue.expect_popup() as popup:
                await row.locator('[data-testid^="rescue-evidence-"]').click(force=True)
            p=await popup.value
            assert p.url.startswith('blob:')
            await p.close()
            for status in ['dispatching','in_progress','resolved']:
                async with rescue.expect_response(lambda r:f'/incidents/{rid}/status' in r.url) as response:
                    await row.locator('[data-testid^="rescue-'+status+'-"]').click(force=True)
                r=await response.value
                assert r.status==200 and (await r.json())['status']==status
                await rescue.wait_for_timeout(200)
            await citizen.reload()
            report=citizen.get_by_test_id('my-reports-section').locator('article').filter(has_text=rid)
            await report.get_by_text('resolved',exact=True).wait_for()
        await check('Rescue evidence, three status actions and citizen sync',rescue_actions)
    except Exception as e:
        out['failed'].append({'test':'setup','error':str(e)[:600]})
        print('FAIL setup',str(e))
    finally:
        for ctx in contexts: await ctx.close()
        Path('/app/test_reports/readiness_followup.json').write_text(json.dumps(out,indent=2))
        print('RESULTS',json.dumps(out))