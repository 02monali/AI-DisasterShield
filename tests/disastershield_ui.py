"""Playwright UI regression; invoked by browser_automation with its page fixture."""
import base64
import asyncio
import json
import requests
from pathlib import Path
from dotenv import dotenv_values


async def run(page):
    base = dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    auth = json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    results = {'passed': [], 'failed': [], 'observations': [], 'created': {'incidents': [], 'risk_assessments': [], 'chat_messages': []}}

    async def check(name, action):
        try:
            await asyncio.wait_for(action(),timeout=20)
            results['passed'].append(name)
            print('PASS', name)
        except Exception as exc:
            results['failed'].append({'test': name, 'error': str(exc)[:700]})
            print('FAIL', name, str(exc)[:700])
        finally:
            Path('/app/test_reports/ui_results.json').write_text(json.dumps(results,indent=2))

    async def login(role):
        secret = dotenv_values('/app/backend/.env')['CLERK_SECRET_KEY']
        response = requests.post('https://api.clerk.com/v1/sign_in_tokens', headers={'Authorization':'Bearer '+secret},json={'user_id':auth[role]['uid'],'expires_in_seconds':300},timeout=20)
        response.raise_for_status()
        ticket = response.json()['token']
        context = await page.context.browser.new_context(viewport={'width': 1920, 'height': 1080}, geolocation={'latitude': 18.5308, 'longitude': 73.8475}, permissions=['geolocation'])
        tab = await context.new_page()
        tab.set_default_timeout(6000)
        tab.set_default_navigation_timeout(15000)
        await tab.goto(base + '/sign-in')
        await tab.wait_for_function('window.Clerk && window.Clerk.loaded')
        await tab.evaluate('''async (ticket) => {const s = await window.Clerk.client.signIn.create({strategy:'ticket',ticket}); await window.Clerk.setActive({session:s.createdSessionId});}''', ticket)
        await tab.goto(base + '/app')
        title = 'admin' if role == 'admin' else role
        await tab.get_by_test_id(title + '-dashboard-title').wait_for(timeout=25000)
        return context, tab

    contexts = []
    citizen = None
    incident_id = None
    admin = None
    rescue = None
    try:
        ctx, citizen = await login('citizen')
        contexts.append(ctx)
        results['passed'].append('Citizen ticket sign-in and role gateway')
        print('PASS Citizen ticket sign-in and role gateway')
        async def citizen_data():
            for testid in ['demo-weather-card', 'risk-score-gauge-value', 'risk-factor-0', 'verified-shelters-section', 'nearby-incidents-section', 'my-reports-section']:
                await citizen.get_by_test_id(testid).wait_for()
            assert await citizen.get_by_test_id('risk-score-gauge-value').inner_text() == '58'
        await check('Citizen risk, weather, shelters, incident sections', citizen_data)

        async def citizen_map_link():
            await citizen.evaluate('scrollTo(0,0)')
            await citizen.get_by_test_id('nav-map-link').click(force=True)
            await citizen.wait_for_timeout(300)
            rect = await citizen.get_by_test_id('disaster-map-section').bounding_box()
            assert rect['y'] < 1080, f'Map link updates hash but leaves map below viewport at y={rect["y"]}'
        await check('Citizen header Map link scrolls to map', citizen_map_link)

        async def shelter_link():
            async with citizen.expect_popup() as popup:
                await citizen.get_by_test_id('shelter-directions-0').click(force=True)
            p = await popup.value
            await p.wait_for_load_state('domcontentloaded')
            assert 'openstreetmap.org' in p.url
            await p.close()
        await check('Shelter directions action opens OpenStreetMap', shelter_link)

        async def report():
            nonlocal incident_id
            await citizen.get_by_test_id('citizen-report-emergency-button').click(force=True)
            await citizen.get_by_test_id('incident-report-modal').wait_for()
            await citizen.get_by_test_id('incident-category-select').select_option('Infrastructure Damage', force=True)
            await citizen.get_by_test_id('incident-severity-select').select_option('Moderate', force=True)
            await citizen.get_by_test_id('incident-desc-textarea').fill('TEST_UI regression damaged drainage near roadway, no immediate danger.')
            await citizen.get_by_test_id('incident-location-input').fill('TEST_UI Pune Independent Regression')
            await citizen.get_by_test_id('incident-autofill-geo-btn').click(force=True)
            await citizen.wait_for_function("document.querySelector('[data-testid=incident-lat-input]').value === '18.530800'")
            await citizen.get_by_test_id('incident-lat-input').fill('18.5309')
            await citizen.get_by_test_id('incident-lng-input').fill('73.8476')
            await citizen.get_by_test_id('incident-photo-upload-input').set_input_files({'name': 'TEST_UI.png', 'mimeType': 'image/png', 'buffer': base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ1cAAAAASUVORK5CYII=')})
            async with citizen.expect_response(lambda r: r.url.endswith('/api/incidents') and r.request.method == 'POST') as response:
                await citizen.get_by_test_id('incident-submit-btn').click(force=True)
            r = await response.value
            assert r.status == 201
            created = await r.json()
            incident_id = created['id']
            results['created']['incidents'].append(incident_id)
            Path('/app/test_reports/ui_results.json').write_text(json.dumps(results,indent=2))
            await citizen.get_by_test_id('incident-submission-confirmation').wait_for()
            assert await citizen.get_by_test_id('incident-created-id').inner_text() == incident_id
            await citizen.get_by_test_id('incident-confirmation-close-button').click(force=True)
            await citizen.get_by_test_id('my-reports-section').get_by_text(incident_id, exact=True).wait_for()
        await check('Citizen GPS/manual coordinates and image report creation', report)

        async def layers():
            for key in ['incidents', 'shelters', 'risks']:
                toggle = citizen.get_by_test_id(f'map-layer-{key}-toggle')
                await toggle.uncheck(force=True)
                assert not await toggle.is_checked()
                await toggle.check(force=True)
                assert await toggle.is_checked()
            assert await citizen.locator('.leaflet-tile-loaded').count() > 0
        await check('Leaflet tiles and all three map layer toggles', layers)

        async def assistant():
            for code in ['hi', 'mr', 'en']:
                await citizen.get_by_test_id('assistant-language-' + code).click(force=True)
                await citizen.get_by_test_id(f'assistant-quick-prompt-{code}-0').wait_for()
            await citizen.get_by_test_id('emergency-ai-chat-input').fill('TEST_UI Give two brief flood safety precautions.')
            async with citizen.expect_response(lambda r: r.url.endswith('/api/assistant/chat')) as response:
                await citizen.get_by_test_id('emergency-ai-chat-send-btn').click(force=True)
            r = await response.value
            await r.finished()
            assert r.status == 200
            assert '"delta"' in await r.text()
            await citizen.wait_for_function("!document.querySelector('[data-testid=emergency-ai-chat-input]').disabled && document.querySelectorAll('.chat-message.assistant').length > 0")
            await citizen.reload()
            await citizen.get_by_test_id('emergency-ai-response-container').get_by_text('TEST_UI Give two brief flood safety precautions.', exact=True).wait_for(timeout=20000)
        await check('Assistant language controls, real streaming and persisted history UI', assistant)

        async def mobile_citizen():
            await citizen.set_viewport_size({'width':390,'height':844})
            await citizen.evaluate('scrollTo(0,0)')
            assert not await citizen.evaluate('document.documentElement.scrollWidth > innerWidth')
            await citizen.screenshot(path='/tmp/disaster-citizen-mobile.jpg',quality=40,full_page=False)
            await citizen.get_by_test_id('citizen-report-emergency-button').click(force=True)
            await citizen.get_by_test_id('incident-location-input').fill('TEST_Mobile focus')
            assert await citizen.get_by_test_id('incident-location-input').input_value() == 'TEST_Mobile focus'
            assert not await citizen.evaluate('document.documentElement.scrollWidth > innerWidth')
            await citizen.get_by_test_id('incident-form-close-button').click(force=True)
            await citizen.set_viewport_size({'width':1920,'height':1080})
        await check('Citizen 390px dashboard and report modal fit and accept input', mobile_citizen)

        ctx, admin = await login('admin')
        contexts.append(ctx)
        print('PASS Admin ticket sign-in reaches command centre')
        results['passed'].append('Admin ticket sign-in reaches command centre')
        async def admin_operations():
            for key in ['total_incidents','active_emergencies','critical_locations','verified_reports','available_teams']:
                await admin.get_by_test_id('admin-metric-' + key).wait_for()
            await admin.get_by_test_id('disaster-map-section').wait_for()
            await admin.screenshot(path='/tmp/disaster-admin-desktop.jpg',quality=40,full_page=False)
        await check('Admin metrics and operations map', admin_operations)

        async def triage():
            assert incident_id, 'Citizen test report unavailable'
            await admin.get_by_test_id('admin-tab-incidents').click(force=True)
            row = admin.get_by_test_id('admin-triage-incident-table').locator('article').filter(has_text=incident_id)
            async with admin.expect_response(lambda r: f'/incidents/{incident_id}/status' in r.url) as response:
                await row.locator('[data-testid^="admin-triage-status-select-"]').select_option('verified',force=True)
            assert (await response.value).status == 200
            await row.locator('[data-testid^="admin-triage-status-"]:not(select)').get_by_text('verified',exact=True).wait_for()
            async with admin.expect_response(lambda r: f'/incidents/{incident_id}/assign' in r.url) as response:
                await row.locator('[data-testid^="admin-triage-assign-select-"]').select_option('TEAM-01',force=True)
            assert (await response.value).status == 200
        await check('Admin changes own test incident status and assigns rescue team', triage)

        async def risk():
            await admin.get_by_test_id('admin-tab-risk').click(force=True)
            await admin.get_by_test_id('risk-location-input').fill('TEST_UI Regression Risk')
            await admin.get_by_test_id('risk-rainfall_mm-input').fill('150')
            await admin.get_by_test_id('risk-terrain_risk-input').fill('1')
            await admin.get_by_test_id('risk-drainage_saturation-input').fill('1')
            await admin.get_by_test_id('risk-historical_incidents-input').fill('10')
            async with admin.expect_response(lambda r:r.url.endswith('/risk/assessments')) as response:
                await admin.get_by_test_id('risk-assessment-submit-button').click(force=True)
            r=await response.value
            assert r.status == 201
            d=await r.json()
            results['created']['risk_assessments'].append(d['id'])
            assert d['score']==100
            await admin.get_by_test_id('simulated-risk-factor-4').wait_for()
            assert '100' in await admin.get_by_test_id('risk-simulation-result').inner_text()
        await check('Admin risk simulator calculates explainable saved assessment', risk)

        async def map_from_risk():
            await admin.get_by_test_id('nav-map-link').click(force=True)
            assert await admin.get_by_test_id('disaster-map-section').count() == 1, 'Map navigation leaves Risk simulator tab active; no map is rendered'
        await check('Admin header Map link works from Risk simulator', map_from_risk)

        async def access():
            await admin.get_by_test_id('admin-tab-users').click(force=True)
            await admin.get_by_test_id('admin-users-table').wait_for()
            assert await admin.locator('[data-testid^="admin-user-role-"]').count() >=3
        await check('Admin access-control role list loads', access)

        async def admin_mobile():
            await admin.set_viewport_size({'width':390,'height':844})
            assert not await admin.evaluate('document.documentElement.scrollWidth > innerWidth')
            await admin.get_by_test_id('admin-tab-incidents').click(force=True)
            assert not await admin.evaluate('document.documentElement.scrollWidth > innerWidth')
            await admin.get_by_test_id('admin-tab-risk').click(force=True)
            assert not await admin.evaluate('document.documentElement.scrollWidth > innerWidth')
        await check('Admin 390px access list, triage and risk screens fit viewport', admin_mobile)

        ctx,rescue = await login('rescue')
        contexts.append(ctx)
        print('PASS Rescue ticket sign-in and dashboard')
        results['passed'].append('Rescue ticket sign-in and dashboard')
        async def rescue_actions():
            assert incident_id
            row=rescue.locator('[data-testid^="rescue-incident-"]').filter(has_text=incident_id)
            await row.wait_for()
            for state in ['dispatching','in_progress','resolved']:
                async with rescue.expect_response(lambda r: f'/incidents/{incident_id}/status' in r.url) as response:
                    await row.locator(f'[data-testid^="rescue-{state}-"]').click(force=True)
                r=await response.value
                assert r.status==200 and (await r.json())['status']==state
                await row.locator('[data-testid^="rescue-status-"]').get_by_text(state.replace('_',' '),exact=True).wait_for()
            await rescue.get_by_test_id('rescue-resource-0').wait_for()
        await check('Rescue own assigned incident acknowledge/on-scene/complete and inventory',rescue_actions)

        async def rescue_mobile():
            await rescue.set_viewport_size({'width':390,'height':844})
            assert not await rescue.evaluate('document.documentElement.scrollWidth > innerWidth')
        await check('Rescue 390px layout fits viewport',rescue_mobile)

        async def unauthorized_page():
            await citizen.goto(base+'/admin')
            await citizen.wait_for_timeout(1500)
            assert not await citizen.get_by_test_id('admin-dashboard-loading').is_visible(), 'Citizen visiting /admin remains on indefinite loading screen after API 403'
        await check('Wrong-role dashboard shows recoverable denied state', unauthorized_page)
    except Exception as exc:
        results['failed'].append({'test':'UI session setup','error':str(exc)[:700]})
        print('FAIL UI setup',str(exc)[:700])
    finally:
        for ctx in contexts:
            await ctx.close()
        Path('/app/test_reports/ui_results.json').write_text(json.dumps(results,indent=2))
        print('UI RESULTS',json.dumps(results))