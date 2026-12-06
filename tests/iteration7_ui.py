"""Real Clerk browser checks for citizen/rescue deleted-evidence rendering after reload."""
import asyncio
import json
import sys
from pathlib import Path

import requests
from playwright.async_api import async_playwright

sys.path.insert(0, '/app/tests')
import iteration7_support as support


async def main():
    reg = support.regression
    auth = json.loads(support.AUTH.read_text())
    manifest = json.loads(support.MANIFEST.read_text())
    rid = manifest['incidents'][-1]
    results = {'passed':[], 'failed':[], 'console_errors':[], 'page_errors':[]}
    headers = {'Authorization':'Bearer '+reg.CONF['CLERK_SECRET_KEY']}
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True,args=['--no-sandbox'])
        try:
            for role in ['citizen','rescue','admin']:
                context = await browser.new_context(viewport={'width':1920,'height':1080})
                page = await context.new_page()
                page.on('pageerror', lambda error: results['page_errors'].append(str(error)))
                page.on('console', lambda msg: results['console_errors'].append(msg.text) if msg.type == 'error' else None)
                try:
                    ticket = requests.post('https://api.clerk.com/v1/sign_in_tokens',headers=headers,json={'user_id':auth[role]['uid'],'expires_in_seconds':120},timeout=30)
                    ticket.raise_for_status()
                    await page.goto(reg.BASE_URL+'/sign-in')
                    await page.wait_for_function('window.Clerk && window.Clerk.loaded')
                    sid = await page.evaluate("async ticket=>{const s=await window.Clerk.client.signIn.create({strategy:'ticket',ticket}); await window.Clerk.setActive({session:s.createdSessionId}); return s.createdSessionId;}", ticket.json()['token'])
                    manifest['browser_sessions'].append(sid)
                    support.MANIFEST.write_text(json.dumps(manifest))
                    await page.goto(reg.BASE_URL+'/app')
                    await page.get_by_test_id(role+'-dashboard-title').wait_for(timeout=30000)
                    results['passed'].append(role+' real Clerk dashboard sign-in')
                    print('PASS', role, 'real Clerk dashboard')
                    for phase in ['initial', 'reloaded']:
                        if phase == 'reloaded':
                            await page.reload()
                            await page.get_by_test_id(role+'-dashboard-title').wait_for(timeout=30000)
                        if role == 'admin':
                            await page.get_by_test_id('admin-tab-incidents').click(force=True)
                            row = page.get_by_test_id('admin-triage-incident-table').locator('[data-testid^="admin-triage-incident-"]').filter(has_text=rid)
                            deleted = row.locator('[data-testid^="admin-triage-evidence-deleted-"]')
                            view = row.locator('button[data-testid^="admin-triage-evidence-"]')
                        elif role == 'citizen':
                            row = page.get_by_test_id('my-reports-section').locator('[data-testid^="my-report-"]').filter(has=page.get_by_role('heading',name=rid,exact=True))
                            deleted = row.locator('[data-testid^="my-report-evidence-deleted-"]')
                            view = row.locator('button[data-testid^="my-report-evidence-"]')
                        else:
                            row = page.locator('article[data-testid^="rescue-incident-"]').filter(has_text=rid)
                            deleted = row.locator('[data-testid^="rescue-evidence-deleted-"]')
                            view = row.locator('button[data-testid^="rescue-evidence-"]')
                        assert await row.count() == 1
                        await deleted.wait_for()
                        if role != 'admin':
                            assert await deleted.inner_text() == 'Evidence deleted by policy'
                        assert await view.count() == 0
                        assert await row.locator('[data-testid*="delete-evidence"]').count() == 0
                        results['passed'].append(role+' '+phase+' deleted label and no evidence controls')
                        print('PASS',role,phase,'deleted label; no evidence controls')
                    if role in ['citizen','rescue']:
                        await row.scroll_into_view_if_needed()
                        await page.screenshot(path='/app/test_reports/iteration7_'+role+'_deleted.jpg',quality=40,full_page=False)
                    else:
                        await page.get_by_test_id('admin-tab-users').click(force=True)
                        await page.get_by_test_id('admin-users-table').wait_for()
                        results['passed'].append('Administrator access control tab loads')
                    error_text = await page.evaluate("""() => {const errorElements = Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]')); return errorElements.map(el => el.textContent).join(', ');} """)
                    print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
                    assert not error_text
                except Exception as exc:
                    results['failed'].append({'role':role,'error':str(exc)})
                    print('FAIL',role,str(exc))
                finally:
                    await context.close()
        finally:
            await browser.close()
            Path('/app/test_reports/iteration7_ui.json').write_text(json.dumps(results,indent=2))
            print('UI RESULTS',json.dumps(results))
    if results['failed'] or results['page_errors']:
        raise SystemExit(1)


if __name__ == '__main__':
    asyncio.run(main())