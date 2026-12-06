"""Focused assistant, managed password login, and validation error-state checks."""
import asyncio
import json
from pathlib import Path
import requests
from dotenv import dotenv_values


async def run(page):
    base = dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    conf = dotenv_values('/app/backend/.env')
    auth = json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    results = {'passed': [], 'failed': [], 'observations': [], 'created_chat_ids': []}
    errors = []
    page.set_default_timeout(8000)
    page.on('pageerror',lambda e: errors.append(str(e)))

    async def check(name, fn):
        try:
            await asyncio.wait_for(fn(),timeout=35)
            results['passed'].append(name)
            print('PASS',name)
        except Exception as exc:
            results['failed'].append({'test':name,'error':type(exc).__name__+': '+str(exc)[:900]})
            print('FAIL',name,type(exc).__name__,str(exc)[:900])
        finally:
            Path('/app/test_reports/ui_followup_results.json').write_text(json.dumps(results,indent=2))

    async def sign_in_ticket(role):
        await page.goto(base+'/sign-in')
        await page.wait_for_function('window.Clerk && window.Clerk.loaded')
        if await page.evaluate('!!window.Clerk.session'):
            await page.evaluate('window.Clerk.signOut()')
            await page.wait_for_timeout(500)
        r=requests.post('https://api.clerk.com/v1/sign_in_tokens',headers={'Authorization':'Bearer '+conf['CLERK_SECRET_KEY']},json={'user_id':auth[role]['uid'],'expires_in_seconds':300},timeout=20)
        r.raise_for_status()
        await page.evaluate("async ticket => {const s=await Clerk.client.signIn.create({strategy:'ticket',ticket}); await Clerk.setActive({session:s.createdSessionId});}",r.json()['token'])
        await page.goto(base+'/app')

    async def assistant():
        await sign_in_ticket('citizen')
        await page.get_by_test_id('citizen-dashboard-title').wait_for()
        await page.get_by_test_id('assistant-language-mr').click(force=True)
        await page.get_by_test_id('assistant-quick-prompt-mr-0').wait_for()
        message='TEST_UI_FOLLOWUP पुरापासून सुरक्षित राहण्यासाठी दोन छोटी वाक्ये सांगा.'
        await page.get_by_test_id('emergency-ai-chat-input').fill(message)
        await page.get_by_test_id('emergency-ai-chat-send-btn').click(force=True)
        await page.wait_for_function("""() => {const a=[...document.querySelectorAll('.chat-message.assistant p')]; return a.length && a[a.length-1].innerText.length>50 && !a[a.length-1].innerText.includes('temporarily unavailable');} """,timeout=25000)
        await page.wait_for_function("document.querySelector('[data-testid=emergency-ai-chat-send-btn]').disabled && !document.querySelector('.typing')",timeout=25000)
        answer=await page.locator('.chat-message.assistant p').last.inner_text()
        assert any('\u0900'<=c<='\u097f' for c in answer)
        history=await page.evaluate("async () => (await fetch('/api/assistant/history?limit=100',{headers:{Authorization:'Bearer '+await Clerk.session.getToken()}})).json()")
        prompt = next(m for m in history if m['content']==message)
        results['created_chat_ids']=[m['id'] for m in history if m['conversation_id']==prompt['conversation_id']]
        await page.reload()
        await page.get_by_test_id('emergency-ai-response-container').get_by_text(message,exact=True).wait_for()
        results['observations'].append('Real Marathi reply visible and history survives reload; previous full-run SSE response wait was a harness timeout, not a proven product failure.')
    await check('Assistant real Marathi reply and persisted UI history',assistant)

    async def password_login():
        await page.evaluate('window.Clerk.signOut()')
        await page.goto(base+'/sign-in')
        await page.locator('input[name="identifier"]').fill('admin+clerk_test@disastershield.dev')
        await page.locator('input[name="password"]').fill('Shield-Test-Admin-2026!')
        await page.get_by_role('button',name='Continue',exact=True).click(force=True)
        await page.get_by_test_id('admin-dashboard-title').wait_for(timeout=20000)
    await check('Managed admin email/password login reaches command centre',password_login)

    async def unassign():
        if not await page.get_by_test_id('admin-dashboard-title').count():
            await sign_in_ticket('admin')
            await page.get_by_test_id('admin-dashboard-title').wait_for()
        previous=json.loads(Path('/app/test_reports/ui_results.json').read_text())
        iid=previous['created']['incidents'][0]
        await page.get_by_test_id('admin-tab-incidents').click(force=True)
        row=page.get_by_test_id('admin-triage-incident-table').locator('article').filter(has_text=iid)
        select=row.locator('[data-testid^="admin-triage-assign-select-"]')
        await select.select_option('',force=True)
        await page.wait_for_timeout(500)
        assert await select.input_value()=='', 'Unassigned option silently reverts; handler returns early on empty team ID'
    await check('Admin Unassigned option removes existing assignment',unassign)

    async def validation_error():
        await page.get_by_test_id('admin-tab-risk').click(force=True)
        await page.get_by_test_id('risk-rainfall_mm-input').fill('-1')
        async with page.expect_response(lambda r:r.url.endswith('/risk/assessments')) as response:
            await page.get_by_test_id('risk-assessment-submit-button').click(force=True)
        assert (await response.value).status==422
        await page.wait_for_timeout(800)
        assert not errors, 'React crashed on API validation detail: '+str(errors)
        assert await page.get_by_test_id('risk-simulator-form').is_visible(), 'Validation removes app instead of displaying recoverable message'
    await check('Risk simulator handles API validation errors without crashing',validation_error)

    error_text=await page.evaluate("""() => { const errorElements = Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]')); return errorElements.map(el => el.textContent).join(", "); }""")
    print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
    results['observations'].append('Browser errors: '+str(errors))
    Path('/app/test_reports/ui_followup_results.json').write_text(json.dumps(results,indent=2))
    print('FOLLOWUP RESULTS',json.dumps(results))