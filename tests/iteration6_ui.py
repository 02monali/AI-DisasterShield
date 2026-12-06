"""Real Clerk role dashboards and audited deletion; no API response mocking."""
import asyncio
import io
import json
import sys
from pathlib import Path

import requests
from PIL import Image
from playwright.async_api import async_playwright

sys.path.insert(0,'/app/tests')
import iteration6_support as support


async def main():
    reg = support.regression
    auth = json.loads(support.AUTH.read_text())
    manifest = json.loads(support.MANIFEST.read_text())
    out = {'passed':[], 'failed':[], 'console_errors':[], 'page_errors':[]}
    headers = {'Authorization':'Bearer '+reg.CONF['CLERK_SECRET_KEY']}
    output = io.BytesIO()
    Image.new('RGB',(12,12),'#00aaff').save(output,format='PNG')
    r = reg.api(auth,'admin','POST','/incidents',data={'disaster_type':'Other','description':'TEST_Iteration6 real UI evidence deletion','location_name':'TEST_UI evidence','latitude':18.52,'longitude':73.85,'severity':'Low'},files={'photo':('TEST_ui.png',output.getvalue(),'image/png')})
    assert r.status_code == 201,r.text
    incident = r.json()
    manifest['incidents'].append(incident['id'])
    manifest['files'].append(incident['photo_id'])
    support.MANIFEST.write_text(json.dumps(manifest))
    team = reg.api(auth,'rescue','GET','/dashboard/rescue').json()['team']['id']
    assert reg.api(auth,'admin','PATCH',f"/incidents/{incident['id']}/assign",json={'team_id':team}).status_code == 200
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True,args=['--no-sandbox'])
        try:
            for role in ['citizen','rescue','admin']:
                context = await browser.new_context(viewport={'width':1920,'height':1080})
                page = await context.new_page()
                page.set_default_timeout(10000)
                page.on('pageerror',lambda error:out['page_errors'].append(str(error)))
                page.on('console',lambda msg:out['console_errors'].append(msg.text) if msg.type == 'error' else None)
                try:
                    r = requests.post('https://api.clerk.com/v1/sign_in_tokens',headers=headers,json={'user_id':auth[role]['uid'],'expires_in_seconds':600},timeout=30)
                    r.raise_for_status()
                    await page.goto(reg.BASE_URL+'/sign-in')
                    await page.wait_for_function('window.Clerk && window.Clerk.loaded')
                    sid = await page.evaluate("async ticket=>{const s=await window.Clerk.client.signIn.create({strategy:'ticket',ticket}); await window.Clerk.setActive({session:s.createdSessionId}); return s.createdSessionId;}",r.json()['token'])
                    manifest['browser_sessions'].append(sid)
                    support.MANIFEST.write_text(json.dumps(manifest))
                    await page.goto(reg.BASE_URL+'/app')
                    await page.get_by_test_id(role+'-dashboard-title').wait_for(timeout=30000)
                    out['passed'].append(role+' real Clerk ticket sign-in and dashboard')
                    print('PASS',role,'ticket sign-in and dashboard')
                    controls = await page.locator('[data-testid*="delete-evidence"]').count()
                    assert controls > 0 if role == 'admin' else controls == 0
                    if role == 'admin':
                        await page.get_by_test_id('admin-tab-incidents').click(force=True)
                    for width,height in [(1920,800),(1024,768),(768,1024),(390,844),(360,800)]:
                        await page.set_viewport_size({'width':width,'height':height})
                        await page.wait_for_timeout(200)
                        assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth'), f'Overflow {role} {width}'
                        if role == 'admin':
                            row = page.get_by_test_id('admin-triage-incident-table').locator('article').filter(has_text=incident['id'])
                            delete = row.locator('[data-testid^="admin-triage-delete-evidence-"]')
                            await delete.scroll_into_view_if_needed()
                            assert await delete.is_visible()
                            assert await row.locator('[data-testid^="admin-triage-evidence-"]').is_visible()
                        out['passed'].append(f'{role} layout {width}x{height}')
                        print('PASS',role,'layout',width,height)
                    await page.set_viewport_size({'width':1920,'height':1080})
                    if role == 'admin':
                        row = page.get_by_test_id('admin-triage-incident-table').locator('article').filter(has_text=incident['id'])
                        delete = row.locator('[data-testid^="admin-triage-delete-evidence-"]')
                        page.once('dialog',lambda dialog:dialog.dismiss())
                        await delete.click(force=True)
                        assert await delete.is_visible()
                        out['passed'].append('Delete confirmation cancel preserves evidence')
                        async with page.expect_popup() as popup_info:
                            await row.locator('[data-testid^="admin-triage-evidence-"]').click(force=True)
                        popup = await popup_info.value
                        await popup.wait_for_load_state()
                        assert popup.url.startswith('blob:')
                        await popup.close()
                        out['passed'].append('Protected real evidence opens in new tab')
                        # Delay only network forwarding, never replace the actual API response.
                        async def delay(route):
                            if route.request.method == 'DELETE':
                                await asyncio.sleep(1)
                            await route.continue_()
                        await page.route('**/api/files/'+incident['photo_id'],delay)
                        page.once('dialog',lambda dialog:dialog.accept())
                        await delete.click(force=True)
                        assert await delete.is_disabled()
                        assert 'Deleting' in await delete.inner_text()
                        await row.locator('[data-testid^="admin-triage-evidence-deleted-"]').wait_for(timeout=20000)
                        assert await row.locator('[data-testid*="delete-evidence-"]').count() == 0
                        assert await row.locator('button').count() == 0
                        await page.unroute('**/api/files/'+incident['photo_id'],delay)
                        out['passed'].append('Confirmed delete pending state and refreshed deleted label')
                        print('PASS confirmed delete pending and refreshed deleted label')
                        await page.screenshot(path='/app/test_reports/iteration6_admin_deleted.jpg',quality=40,full_page=False)
                    else:
                        await page.get_by_test_id('nav-map-link').click(force=True)
                        toggle = page.get_by_test_id('map-layer-shelters-toggle')
                        await toggle.scroll_into_view_if_needed()
                        before = await toggle.is_checked()
                        await toggle.click(force=True)
                        assert await toggle.is_checked() != before
                        out['passed'].append(role+' map shelter layer toggle')
                    error_text = await page.evaluate("""() => {const errorElements = Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]')); return errorElements.map(el => el.textContent).join(', ');} """)
                    print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
                    assert not error_text
                except Exception as exc:
                    out['failed'].append({'role':role,'error':str(exc)})
                    print('FAIL',role,str(exc))
                finally:
                    await context.close()
        finally:
            await browser.close()
            Path('/app/test_reports/iteration6_ui.json').write_text(json.dumps(out,indent=2))
            print('UI RESULTS',json.dumps(out))


if __name__ == '__main__':
    asyncio.run(main())