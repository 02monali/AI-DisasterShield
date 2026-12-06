"""Required fix verification, role navigation, failure injection, and responsive UI checks."""
import asyncio
import json
from pathlib import Path
import requests
from dotenv import dotenv_values


async def run(page):
    base = dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    conf = dotenv_values('/app/backend/.env')
    auth = json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    out = {'passed': [], 'failed': [], 'observations': [], 'created': {'incidents': [], 'risk_assessments': [], 'chat_messages': []}}
    contexts = []
    async def check(name, fn):
        try:
            await asyncio.wait_for(fn(), 65)
            out['passed'].append(name)
            print('PASS', name)
        except Exception as exc:
            out['failed'].append({'test': name, 'error': str(exc)[:900]})
            print('FAIL', name, str(exc)[:900])
        Path('/app/test_reports/iteration3_ui.json').write_text(json.dumps(out, indent=2))

    async def login(role):
        response = requests.post('https://api.clerk.com/v1/sign_in_tokens', headers={'Authorization': 'Bearer ' + conf['CLERK_SECRET_KEY']}, json={'user_id': auth[role]['uid'], 'expires_in_seconds': 600}, timeout=30)
        response.raise_for_status()
        ctx = await page.context.browser.new_context(viewport={'width': 1920, 'height': 800}, geolocation={'latitude': 18.5308, 'longitude': 73.8475}, permissions=['geolocation'])
        contexts.append(ctx)
        tab = await ctx.new_page()
        tab.set_default_timeout(7000)
        await tab.goto(base + '/sign-in')
        await tab.wait_for_function('window.Clerk && window.Clerk.loaded')
        await tab.evaluate("async ticket => { const s=await window.Clerk.client.signIn.create({strategy:'ticket',ticket}); await window.Clerk.setActive({session:s.createdSessionId}); }", response.json()['token'])
        await tab.goto(base + '/app')
        await tab.get_by_test_id(role + '-dashboard-title').wait_for(timeout=20000)
        out['passed'].append(role + ' ticket authentication')
        print('PASS', role, 'ticket authentication')
        return tab

    async def responsive(tab, label):
        for width, height in [(1920,800),(1024,768),(768,1024),(390,844),(360,800)]:
            await tab.set_viewport_size({'width': width, 'height': height})
            await tab.wait_for_timeout(120)
            assert not await tab.evaluate('document.documentElement.scrollWidth > innerWidth'), f'{label} overflow {width}'
        await tab.set_viewport_size({'width':1920,'height':800})

    async def map_check(tab):
        for width, height in [(1920,800),(390,844),(360,800)]:
            await tab.set_viewport_size({'width':width,'height':height})
            await tab.get_by_test_id('nav-map-link').click()
            await tab.wait_for_timeout(1000)
            assert await tab.get_by_test_id('nav-map-link').get_attribute('aria-label')
            for layer in ['incidents','shelters','risks']:
                toggle = tab.get_by_test_id('map-layer-' + layer + '-toggle')
                hit = await toggle.evaluate('(e)=>{let r=e.getBoundingClientRect();let h=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return h===e || e.contains(h)}')
                assert hit, f'{layer} not hit-testable at {width}px'
                await toggle.uncheck()
                assert not await toggle.is_checked()
                await toggle.check()
                assert await toggle.is_checked()
        await tab.set_viewport_size({'width':1920,'height':800})

    try:
        await page.goto(base)
        await page.get_by_test_id('public-risk-station-0').wait_for(timeout=20000)
        async def public():
            await responsive(page, 'public')
            assert 'not live official data' in await page.get_by_test_id('public-demo-disclaimer').inner_text()
        await check('Public labels and five viewport sizes', public)
        citizen = await login('citizen')
        await check('Citizen five viewport sizes', lambda: responsive(citizen, 'citizen'))
        await check('Citizen map sticky offset, hit test and unforced toggles desktop/mobile', lambda: map_check(citizen))
        async def shelters():
            for card in await citizen.locator('[data-testid^="shelter-demo-label-"]').all():
                assert await card.inner_text() == 'DEMO DATA'
            assert 'NOT LIVE CAPACITY' in await citizen.get_by_test_id('verified-shelters-section').inner_text()
            assert 'on map' in await citizen.get_by_test_id('shelter-directions-0').get_attribute('aria-label')
            async with citizen.expect_popup() as popup:
                await citizen.get_by_test_id('shelter-directions-0').click()
            target = await popup.value
            assert 'openstreetmap.org' in target.url
            await target.close()
        await check('Shelter demo labels and View on map target', shelters)
        async def coordinates():
            await citizen.get_by_test_id('citizen-report-emergency-button').click()
            assert await citizen.get_by_test_id('incident-lat-input').input_value() == ''
            assert await citizen.get_by_test_id('incident-lng-input').input_value() == ''
            await citizen.get_by_test_id('incident-desc-textarea').fill('TEST_Iteration3 confirmed coordinate report')
            await citizen.get_by_test_id('incident-location-input').fill('TEST_Iteration3 location')
            await citizen.get_by_test_id('incident-lat-input').fill('18.53')
            await citizen.get_by_test_id('incident-lng-input').fill('73.84')
            calls = []
            citizen.on('request', lambda req: calls.append(req.url) if req.url.endswith('/api/incidents') and req.method == 'POST' else None)
            await citizen.get_by_test_id('incident-submit-btn').click()
            await citizen.wait_for_timeout(200)
            assert not calls and not await citizen.get_by_test_id('incident-coordinate-confirmation').is_checked()
            await citizen.get_by_test_id('incident-autofill-geo-btn').click()
            await citizen.wait_for_function("document.querySelector('[data-testid=incident-coordinate-confirmation]').checked")
            assert await citizen.get_by_test_id('incident-lat-input').input_value() == '18.530800'
            await citizen.get_by_test_id('incident-lat-input').fill('18.531')
            assert not await citizen.get_by_test_id('incident-coordinate-confirmation').is_checked()
            await citizen.get_by_test_id('incident-coordinate-confirmation').check()
            async with citizen.expect_response(lambda r: r.url.endswith('/api/incidents') and r.request.method == 'POST') as response:
                await citizen.get_by_test_id('incident-submit-btn').click()
            result = await response.value
            assert result.status == 201
            doc = await result.json()
            out['created']['incidents'].append(doc['id'])
            await citizen.get_by_test_id('incident-created-id').wait_for()
            assert await citizen.get_by_test_id('incident-created-id').inner_text() == doc['id']
            await citizen.get_by_test_id('incident-confirmation-close-button').click()
            await citizen.reload()
            await citizen.get_by_test_id('my-reports-section').get_by_text(doc['id'], exact=True).wait_for()
        await check('Empty coordinates, explicit confirmation, GPS reset, report create and reload', coordinates)
        async def conversation():
            await citizen.get_by_test_id('emergency-ai-response-container').wait_for()
            await citizen.wait_for_timeout(400)
            cid = await citizen.evaluate("localStorage.getItem('disastershield-conversation-id')")
            prompt = 'TEST_Iteration3 remember my emergency kit code BLUE-LANTERN; give one flood tip.'
            await citizen.get_by_test_id('emergency-ai-chat-input').fill(prompt)
            async with citizen.expect_response(lambda r:r.url.endswith('/api/assistant/chat')) as response:
                await citizen.get_by_test_id('emergency-ai-chat-send-btn').click()
            first = await response.value
            await first.finished()
            assert first.status == 200 and '"delta"' in await first.text()
            assert json.loads(first.request.post_data)['conversation_id'] == cid
            await citizen.reload()
            await citizen.get_by_test_id('emergency-ai-response-container').get_by_text(prompt, exact=True).wait_for()
            assert await citizen.evaluate("localStorage.getItem('disastershield-conversation-id')") == cid
            await citizen.get_by_test_id('emergency-ai-chat-input').fill('TEST_Iteration3 what kit code did I just ask you to remember?')
            async with citizen.expect_response(lambda r:r.url.endswith('/api/assistant/chat')) as response:
                await citizen.get_by_test_id('emergency-ai-chat-send-btn').click()
            second = await response.value
            await second.finished()
            assert json.loads(second.request.post_data)['conversation_id'] == cid
            text = await second.text()
            assert 'BLUE' in text and 'LANTERN' in text
            token = await citizen.evaluate('window.Clerk.session.getToken()')
            history = requests.get(base + '/api/assistant/history?limit=100', headers={'Authorization':'Bearer '+token}, timeout=30).json()
            out['created']['chat_messages'].extend(m['id'] for m in history if m['content'].startswith('TEST_Iteration3') or (m['conversation_id'] == cid and m['created_at'] >= next(x['created_at'] for x in history if x['content'] == prompt)))
        await check('Real AI conversation context persists across reload', conversation)
        admin = await login('admin')
        await check('Admin map sticky offset, hit test and unforced toggles desktop/mobile', lambda: map_check(admin))
        async def directory():
            await admin.route('**/api/users', lambda route: route.abort())
            await admin.get_by_test_id('admin-tab-users').click()
            await admin.get_by_test_id('users-error-state').wait_for()
            assert not await admin.get_by_test_id('users-loading-state').count()
            await admin.unroute('**/api/users')
            await admin.get_by_test_id('users-retry-button').click()
            await admin.get_by_test_id('admin-users-table').wait_for()
            assert not await admin.get_by_test_id('users-error-state').count()
        await check('Injected users failure inline error and successful retry', directory)
        async def tabs():
            for key in ['operations','incidents','risk','users']:
                await admin.get_by_test_id('admin-tab-'+key).click()
                await responsive(admin, 'admin '+key)
            await admin.get_by_test_id('admin-tab-incidents').click()
            await admin.set_viewport_size({'width':360,'height':800})
            assert await admin.get_by_test_id('triage-scroll-hint').is_visible()
            await admin.set_viewport_size({'width':1920,'height':800})
        await check('Admin tabs five viewport sizes and mobile triage swipe hint', tabs)
        rescue = await login('rescue')
        await check('Rescue map sticky offset, hit test and unforced toggles desktop/mobile', lambda: map_check(rescue))
        async def rescue_labels():
            await responsive(rescue, 'rescue')
            for testid in ['rescue-team-status','rescue-member-count','rescue-resource-count','rescue-resource-0']:
                assert 'DEMO' in await rescue.get_by_test_id(testid).inner_text()
        await check('Rescue per-section/card demonstration labels and five viewport sizes', rescue_labels)
        async def gateway():
            await citizen.route('**/api/me', lambda route: route.abort())
            await citizen.goto(base + '/app')
            await citizen.get_by_test_id('gateway-error-message').wait_for()
            for control in ['gateway-retry-button','gateway-signout-button','gateway-home-link']:
                assert await citizen.get_by_test_id(control).is_visible()
            await citizen.get_by_test_id('gateway-home-link').click()
            await citizen.get_by_test_id('public-risk-station-0').wait_for()
            await citizen.goto(base + '/app')
            await citizen.get_by_test_id('gateway-error-message').wait_for()
            await citizen.unroute('**/api/me')
            await citizen.get_by_test_id('gateway-retry-button').click()
            await citizen.get_by_test_id('citizen-dashboard-title').wait_for()
            await citizen.route('**/api/me', lambda route: route.abort())
            await citizen.goto(base + '/app')
            await citizen.get_by_test_id('gateway-signout-button').click()
            await citizen.wait_for_function('window.Clerk && !window.Clerk.user')
            await citizen.unroute('**/api/me')
            await citizen.goto(base + '/report')
            await citizen.get_by_test_id('sign-in-page').wait_for()
        await check('Injected profile failure retry, overview and actual sign-out recovery', gateway)
        error_text = await admin.evaluate("""() => {
        const errorElements = Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]'));
        return errorElements.map(el => el.textContent).join(", ");
        }""")
        print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
    except Exception as exc:
        out['failed'].append({'test':'setup', 'error':str(exc)[:900]})
        print('FAIL setup', str(exc)[:900])
    finally:
        for ctx in contexts:
            await ctx.close()
        Path('/app/test_reports/iteration3_ui.json').write_text(json.dumps(out, indent=2))
        print('RESULTS', json.dumps(out))