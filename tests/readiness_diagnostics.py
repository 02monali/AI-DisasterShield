"""Read-only password challenge, map occlusion and profile failure diagnostics."""
import json
import re
from pathlib import Path
import requests
from dotenv import dotenv_values


async def run(page):
    base=dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    conf=dotenv_values('/app/backend/.env')
    auth=json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    out={}
    await page.set_viewport_size({'width':1920,'height':800})
    try:
        await page.goto(base+'/sign-in')
        await page.wait_for_function('window.Clerk && window.Clerk.loaded')
        credentials=Path('/app/memory/test_credentials.md').read_text()
        email,password=re.search(r'\| Administrator \| `([^`]+)` \| `([^`]+)`',credentials).groups()
        await page.locator('input[name="identifier"]').fill(email)
        await page.get_by_role('button',name='Continue',exact=True).click()
        await page.locator('input[name="password"]').fill(password)
        await page.get_by_role('button',name='Continue',exact=True).click()
        await page.wait_for_timeout(1500)
        out['password_state']=await page.evaluate("({status:window.Clerk.client.signIn.status,path:location.pathname})")
        print('Password login state (no credentials):',out['password_state'])
        error_text = await page.evaluate("""() => {
        const errorElements = Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]'));
        return errorElements.map(el => el.textContent).join(", ");
        }""")
        print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
    except Exception as e:
        out['password_error']=str(e)[:500]
        print('FAIL password diagnostic',str(e)[:500])
    try:
        ctx=await page.context.browser.new_context(viewport={'width':1920,'height':800})
        tab=await ctx.new_page()
        await tab.goto(base+'/sign-in')
        await tab.wait_for_function('window.Clerk && window.Clerk.loaded')
        r=requests.post('https://api.clerk.com/v1/sign_in_tokens',headers={'Authorization':'Bearer '+conf['CLERK_SECRET_KEY']},json={'user_id':auth['citizen']['uid'],'expires_in_seconds':300},timeout=20)
        r.raise_for_status()
        await tab.evaluate("async ticket=>{let s=await window.Clerk.client.signIn.create({strategy:'ticket',ticket});await window.Clerk.setActive({session:s.createdSessionId});}",r.json()['token'])
        await tab.goto(base+'/app')
        await tab.get_by_test_id('citizen-dashboard-title').wait_for()
        await tab.get_by_test_id('nav-map-link').click()
        await tab.wait_for_timeout(1000)
        out['map_hit']=await tab.get_by_test_id('map-layer-incidents-toggle').evaluate("e=>{let r=e.getBoundingClientRect();let h=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return {y:r.y,hit:h?.outerHTML.slice(0,300),same:h===e};}")
        print('Map shortcut hit test:',json.dumps(out['map_hit']))
        await tab.screenshot(path='/app/test_reports/map_occlusion.jpg',quality=40,full_page=False)
        await tab.route('**/api/me',lambda route:route.abort())
        await tab.goto(base+'/app')
        await tab.get_by_test_id('gateway-error-message').wait_for()
        out['gateway_error']={'text':await tab.get_by_test_id('gateway-error-message').inner_text(),'controls':await tab.locator('button,a').count()}
        print('Profile failure recovery:',out['gateway_error'])
        await ctx.close()
    except Exception as e:
        out['diagnostic_error']=str(e)[:500]
        print('FAIL map/profile diagnostic',str(e)[:500])
    Path('/app/test_reports/readiness_diagnostics.json').write_text(json.dumps(out,indent=2))