"""Final focused diagnosis of password challenge and streamed assistant rendering."""
import json
import asyncio
from pathlib import Path
import requests
from dotenv import dotenv_values


async def run(page):
    base=dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    conf=dotenv_values('/app/backend/.env')
    auth=json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    results={}
    page.set_default_timeout(6000)
    await page.set_viewport_size({'width':1920,'height':1080})
    try:
        await page.goto(base+'/sign-in')
        await page.wait_for_function('window.Clerk && window.Clerk.loaded')
        if await page.evaluate('!!Clerk.session'):
            await page.evaluate('Clerk.signOut()')
            await page.wait_for_timeout(800)
            await page.goto(base+'/sign-in')
        await page.locator('input[name="identifier"]').fill('admin+clerk_test@disastershield.dev')
        await page.locator('input[name="password"]').fill('Shield-Test-Admin-2026!')
        await page.get_by_role('button',name='Continue',exact=True).click(force=True)
        await page.wait_for_timeout(1800)
        state=await page.evaluate("() => ({url:location.href,status:Clerk.client.signIn.status,hasSession:!!Clerk.session,body:document.body.innerText})")
        results['password_login']=state
        print('PASSWORD DIAGNOSTIC',json.dumps(state))
        await page.screenshot(path='/tmp/disaster-password-state.jpg',quality=40,full_page=False)
    except Exception as exc:
        results['password_error']=str(exc)
        print('FAIL password diagnostic',str(exc))

    try:
        if await page.evaluate('!!Clerk.session'):
            await page.evaluate('Clerk.signOut()')
            await page.wait_for_timeout(800)
        await page.goto(base+'/sign-in')
        await page.wait_for_function('window.Clerk && window.Clerk.loaded')
        r=requests.post('https://api.clerk.com/v1/sign_in_tokens',headers={'Authorization':'Bearer '+conf['CLERK_SECRET_KEY']},json={'user_id':auth['citizen']['uid'],'expires_in_seconds':300},timeout=20)
        r.raise_for_status()
        await page.evaluate("async ticket => {const s=await Clerk.client.signIn.create({strategy:'ticket',ticket}); await Clerk.setActive({session:s.createdSessionId});}",r.json()['token'])
        await page.goto(base+'/citizen')
        await page.get_by_test_id('citizen-dashboard-title').wait_for()
        await page.get_by_test_id('emergency-ai-response-container').wait_for()
        await page.wait_for_timeout(800)
        count=await page.locator('.chat-message').count()
        await page.get_by_test_id('assistant-language-mr').click(force=True)
        await page.get_by_test_id('emergency-ai-chat-input').fill('TEST_UI_FINAL पुरापासून सुरक्षित राहण्यासाठी दोन छोटी वाक्ये सांगा.')
        await page.get_by_test_id('emergency-ai-chat-send-btn').click(force=True)
        await page.wait_for_function('(count) => document.querySelectorAll(".chat-message").length >= count+2',arg=count,timeout=10000)
        await page.wait_for_function("() => {const a=[...document.querySelectorAll('.chat-message.assistant p')];return a.length && /[\\u0900-\\u097f]/.test(a[a.length-1].innerText) && a[a.length-1].innerText.length>60;}",timeout=30000)
        answer=await page.locator('.chat-message.assistant p').last.inner_text()
        results['assistant_answer']=answer
        print('PASS real Marathi assistant text rendered:',answer)
        await page.wait_for_timeout(1000)
        await page.reload()
        await page.get_by_test_id('emergency-ai-response-container').get_by_text('TEST_UI_FINAL पुरापासून सुरक्षित राहण्यासाठी दोन छोटी वाक्ये सांगा.',exact=True).wait_for()
        results['assistant_persistence']=True
        print('PASS new assistant message persists after reload')
    except Exception as exc:
        results['assistant_error']=type(exc).__name__+': '+str(exc)
        results['assistant_dom']=await page.get_by_test_id('emergency-ai-response-container').inner_text() if await page.get_by_test_id('emergency-ai-response-container').count() else await page.locator('body').inner_text()
        print('FAIL assistant diagnostic',json.dumps(results))
    error_text = await page.evaluate("""() => {const errorElements=Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]'));return errorElements.map(el=>el.textContent).join(", ");}""")
    print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
    Path('/app/test_reports/diagnostic_results.json').write_text(json.dumps(results,indent=2))