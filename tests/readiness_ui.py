"""Public and three-role UI readiness checks, executed by browser_automation."""
import asyncio
import base64
import json
from pathlib import Path
import requests
from dotenv import dotenv_values


async def run(page):
    base = dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    conf = dotenv_values('/app/backend/.env')
    auth = json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    results = {'passed': [], 'failed': [], 'observations': [], 'created': []}
    contexts = []
    async def check(name, fn):
        try:
            await asyncio.wait_for(fn(), 35)
            results['passed'].append(name)
            print('PASS', name)
        except Exception as e:
            results['failed'].append({'test': name, 'error': str(e)[:600]})
            print('FAIL', name, str(e)[:600])
        Path('/app/test_reports/readiness_ui.json').write_text(json.dumps(results, indent=2))

    async def login(role):
        r = requests.post('https://api.clerk.com/v1/sign_in_tokens', headers={'Authorization': 'Bearer ' + conf['CLERK_SECRET_KEY']}, json={'user_id': auth[role]['uid'], 'expires_in_seconds': 300}, timeout=20)
        r.raise_for_status()
        ctx = await page.context.browser.new_context(viewport={'width': 1920, 'height': 800}, geolocation={'latitude': 18.5308, 'longitude': 73.8475}, permissions=['geolocation'])
        contexts.append(ctx)
        tab = await ctx.new_page()
        tab.set_default_timeout(8000)
        await tab.goto(base + '/sign-in')
        await tab.wait_for_function('window.Clerk && window.Clerk.loaded')
        await tab.evaluate("async ticket => { const s=await window.Clerk.client.signIn.create({strategy:'ticket',ticket}); await window.Clerk.setActive({session:s.createdSessionId}); }", r.json()['token'])
        await tab.goto(base + '/app')
        await tab.get_by_test_id(role + '-dashboard-title').wait_for(timeout=20000)
        print('PASS', role, 'ticket sign-in')
        results['passed'].append(role + ' ticket sign-in')
        return tab

    async def responsive(tab, label):
        for width, height in [(1920,800),(1024,768),(768,1024),(390,844),(360,800)]:
            await tab.set_viewport_size({'width':width,'height':height})
            await tab.wait_for_timeout(100)
            overflow = await tab.evaluate('document.documentElement.scrollWidth > innerWidth')
            assert not overflow, f'{label} overflows at {width}px: ' + str(await tab.evaluate('document.documentElement.scrollWidth'))
        await tab.screenshot(path='/app/test_reports/'+label+'_360.jpg',quality=40,full_page=False)
        await tab.set_viewport_size({'width':1920,'height':800})

    try:
        await page.set_viewport_size({'width':1920,'height':800})
        await page.goto(base)
        await page.get_by_test_id('public-risk-station-0').wait_for()
        async def public():
            assert 'not live official data' in await page.get_by_test_id('public-demo-disclaimer').inner_text()
            await page.get_by_test_id('public-capabilities-link').click(force=True)
            assert page.url.endswith('#capabilities')
            await page.get_by_test_id('public-risk-link').click(force=True)
            assert page.url.endswith('#risk')
            await responsive(page, 'landing')
        await check('Landing labels, anchors and five viewport sizes', public)
        async def auth_pages():
            await page.goto(base+'/sign-up')
            await page.get_by_test_id('sign-up-page').wait_for()
            await page.locator('input[name="emailAddress"]').wait_for()
            await page.goto(base+'/report')
            await page.get_by_test_id('sign-in-page').wait_for()
            await page.locator('input[name="identifier"]').wait_for()
        await check('Managed sign-up/sign-in render and report auth redirect', auth_pages)
        citizen = await login('citizen')
        async def citizen_sections():
            for testid in ['demo-weather-card','risk-score-gauge-value','verified-shelters-section','nearby-incidents-section','my-reports-section','assistant-disclaimer']:
                await citizen.get_by_test_id(testid).wait_for(state='attached')
            assert await citizen.get_by_test_id('risk-score-gauge-value').inner_text() == '57'
            assert 'not an official alert' in await citizen.get_by_test_id('assistant-disclaimer').inner_text()
            await responsive(citizen,'citizen')
        await check('Citizen data and five viewport sizes',citizen_sections)
        async def maps():
            await citizen.get_by_test_id('nav-map-link').click(force=True)
            await citizen.wait_for_timeout(700)
            box = await citizen.get_by_test_id('disaster-map-section').bounding_box()
            assert box['y'] < 800
            for key in ['incidents','shelters','risks']:
                toggle=citizen.get_by_test_id('map-layer-'+key+'-toggle')
                await toggle.uncheck(force=True)
                assert not await toggle.is_checked()
                await toggle.check(force=True)
            assert await citizen.locator('.leaflet-tile-loaded').count() > 0
            async with citizen.expect_popup() as popup:
                await citizen.get_by_test_id('shelter-directions-0').click(force=True)
            p=await popup.value
            print('Shelter target',p.url)
            assert 'openstreetmap.org' in p.url
            await p.close()
        await check('Citizen map shortcut, layers, tiles and shelter target',maps)
        async def report():
            await citizen.get_by_test_id('citizen-report-emergency-button').click(force=True)
            await citizen.get_by_test_id('incident-submit-btn').click(force=True)
            assert not await citizen.get_by_test_id('incident-desc-textarea').evaluate('(e)=>e.checkValidity()')
            await citizen.get_by_test_id('incident-desc-textarea').fill('TEST_Readiness UI damaged drainage report, no immediate danger.')
            await citizen.get_by_test_id('incident-location-input').fill('TEST_Readiness UI Pune')
            await citizen.get_by_test_id('incident-category-select').select_option('Infrastructure Damage',force=True)
            await citizen.get_by_test_id('incident-severity-select').select_option('Moderate',force=True)
            await citizen.get_by_test_id('incident-autofill-geo-btn').click(force=True)
            await citizen.wait_for_function("document.querySelector('[data-testid=incident-lat-input]').value === '18.530800'")
            await citizen.get_by_test_id('incident-lat-input').fill('18.531')
            await citizen.get_by_test_id('incident-lng-input').fill('73.848')
            await citizen.get_by_test_id('incident-photo-upload-input').set_input_files({'name':'TEST_invalid.png','mimeType':'image/png','buffer':b'not an image'})
            async with citizen.expect_response(lambda r:r.url.endswith('/api/incidents') and r.request.method=='POST') as response:
                await citizen.get_by_test_id('incident-submit-btn').click(force=True)
            assert (await response.value).status==422
            assert await citizen.get_by_test_id('incident-report-form').is_visible()
            png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ1cAAAAASUVORK5CYII=')
            await citizen.get_by_test_id('incident-photo-upload-input').set_input_files({'name':'TEST_valid.png','mimeType':'image/png','buffer':png})
            async with citizen.expect_response(lambda r:r.url.endswith('/api/incidents') and r.request.method=='POST') as response:
                await citizen.get_by_test_id('incident-submit-btn').click(force=True)
            r=await response.value
            assert r.status==201
            doc=await r.json()
            results['created'].append(doc)
            await citizen.get_by_test_id('incident-created-id').wait_for()
            assert await citizen.get_by_test_id('incident-created-id').inner_text()==doc['id']
            await citizen.get_by_test_id('incident-confirmation-close-button').click(force=True)
            await citizen.reload()
            await citizen.get_by_test_id('my-reports-section').get_by_text(doc['id'],exact=True).wait_for()
            async with citizen.expect_popup() as popup:
                await citizen.get_by_test_id('my-report-evidence-0').click(force=True)
            evidence=await popup.value
            assert evidence.url.startswith('blob:')
            await evidence.close()
        await check('Report empty validation, GPS/manual, invalid/valid image, ID, reload and evidence',report)
        async def wrong_role():
            await citizen.goto(base+'/admin')
            await citizen.get_by_test_id('admin-dashboard-error').wait_for()
            await citizen.get_by_test_id('admin-dashboard-error-retry-button').click(force=True)
            await citizen.get_by_test_id('admin-dashboard-error').wait_for()
            await citizen.get_by_test_id('admin-dashboard-error-gateway-link').click(force=True)
            await citizen.get_by_test_id('citizen-dashboard-title').wait_for()
        await check('Wrong-role retry and authorized-dashboard recovery',wrong_role)
        admin=await login('admin')
        async def admin_readonly():
            await admin.get_by_test_id('admin-metric-total_incidents').wait_for()
            await responsive(admin,'admin_operations')
            for key in ['incidents','risk','users']:
                await admin.get_by_test_id('admin-tab-'+key).click(force=True)
                if key=='users': await admin.get_by_test_id('admin-users-table').wait_for()
                await responsive(admin,'admin_'+key)
            await admin.get_by_test_id('admin-tab-risk').click(force=True)
            await admin.get_by_test_id('risk-rainfall_mm-input').fill('-1')
            await admin.get_by_test_id('risk-assessment-submit-button').click(force=True)
            assert not await admin.get_by_test_id('risk-rainfall_mm-input').evaluate('(e)=>e.checkValidity()')
            await admin.get_by_test_id('nav-map-link').click(force=True)
            await admin.get_by_test_id('disaster-map-section').wait_for()
        await check('Admin metrics, tabs, validation, map shortcut and five viewport sizes',admin_readonly)
        rescue=await login('rescue')
        async def rescue_readonly():
            await rescue.get_by_test_id('rescue-resource-0').wait_for()
            await responsive(rescue,'rescue')
            await rescue.get_by_test_id('nav-map-link').click(force=True)
            await rescue.wait_for_timeout(600)
            box=await rescue.get_by_test_id('disaster-map-section').bounding_box()
            assert box['y']<800
        await check('Rescue inventory, queue, map and five viewport sizes',rescue_readonly)
        async def testids():
            for tab,label in [(citizen,'citizen'),(admin,'admin'),(rescue,'rescue')]:
                missing=await tab.evaluate("""() => Array.from(document.querySelectorAll('button,a,input,select,textarea')).filter(e=>e.getClientRects().length && !e.hasAttribute('data-testid') && !e.closest('[class*=cl-]') && !e.closest('.leaflet-container')).map(e=>({tag:e.tagName,text:e.textContent.slice(0,60)}))""")
                assert not missing, str((label,missing))
        await check('Visible app-owned controls have test IDs',testids)
        error_text = await citizen.evaluate("""() => {
        const errorElements = Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]'));
        return errorElements.map(el => el.textContent).join(", ");
        }""")
        print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
    except Exception as e:
        results['failed'].append({'test':'session setup','error':str(e)[:600]})
        print('FAIL session setup',str(e)[:600])
    finally:
        for ctx in contexts: await ctx.close()
        Path('/app/test_reports/readiness_ui.json').write_text(json.dumps(results,indent=2))
        print('RESULTS',json.dumps(results))