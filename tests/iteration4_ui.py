"""Targeted final browser verification with real Clerk login and test-only delayed mutation aborts."""
import asyncio
import json
from pathlib import Path

import requests
from dotenv import dotenv_values


async def run(page):
    base = dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    conf = dotenv_values('/app/backend/.env')
    auth = json.loads(Path('/app/backend/tests/.private_auth.json').read_text())
    manifest_path = Path('/app/test_reports/iteration4_cleanup.json')
    manifest = json.loads(manifest_path.read_text())
    rid = manifest['incidents'][0]
    out = {'passed': [], 'failed': [], 'maps': [], 'pending': [], 'browser_errors': []}
    contexts = []
    output = Path('/app/test_reports/iteration4_ui.json')

    async def check(name, fn):
        try:
            await asyncio.wait_for(fn(), 80)
            out['passed'].append(name)
            print('PASS', name)
        except Exception as exc:
            out['failed'].append({'test': name, 'error': str(exc)[:1200]})
            print('FAIL', name, str(exc)[:1200])
        output.write_text(json.dumps(out, indent=2))

    async def login(role):
        ticket = requests.post('https://api.clerk.com/v1/sign_in_tokens', headers={'Authorization': 'Bearer ' + conf['CLERK_SECRET_KEY']}, json={'user_id': auth[role]['uid'], 'expires_in_seconds': 600}, timeout=30)
        ticket.raise_for_status()
        ctx = await page.context.browser.new_context(viewport={'width': 1920, 'height': 800})
        contexts.append(ctx)
        tab = await ctx.new_page()
        tab.set_default_timeout(6000)
        tab.on('pageerror', lambda error: out['browser_errors'].append(str(error)))
        await tab.goto(base + '/sign-in')
        await tab.wait_for_function('window.Clerk && window.Clerk.loaded')
        sid = await tab.evaluate("async ticket => { const s = await window.Clerk.client.signIn.create({strategy:'ticket', ticket}); await window.Clerk.setActive({session:s.createdSessionId}); return s.createdSessionId; }", ticket.json()['token'])
        manifest['browser_sessions'].append(sid)
        manifest_path.write_text(json.dumps(manifest, indent=2))
        await tab.goto(base + '/app')
        await tab.get_by_test_id(role + '-dashboard-title').wait_for(timeout=25000)
        print('PASS', role, 'real Clerk ticket authentication')
        out['passed'].append(role + ' authentication and role dashboard')
        return tab

    async def map_check(tab, role, width, height):
        await tab.set_viewport_size({'width': width, 'height': height})
        await tab.get_by_test_id('nav-map-link').click()
        await tab.wait_for_timeout(1100)
        demo_bottom = await tab.get_by_test_id('demo-data-strip').evaluate('e=>e.getBoundingClientRect().bottom')
        map_top = await tab.locator('#map').evaluate('e=>e.getBoundingClientRect().top')
        assert map_top >= demo_bottom, f'map top {map_top} under sticky bottom {demo_bottom}'
        assert not await tab.evaluate('document.documentElement.scrollWidth > innerWidth'), 'Document overflows'
        for layer in ['incidents', 'shelters', 'risks']:
            toggle = tab.get_by_test_id('map-layer-' + layer + '-toggle')
            await toggle.wait_for(state='visible')
            geometry = await toggle.evaluate('e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===e}}')
            assert geometry['hit'], f'{layer} not hit-testable: {geometry}'
            before = await toggle.is_checked()
            await toggle.click()
            assert await toggle.is_checked() != before
            await toggle.click()
            assert await toggle.is_checked() == before
        out['maps'].append({'role': role, 'width': width, 'map_top': map_top, 'sticky_bottom': demo_bottom, 'normal_click_toggles': True})
        if role == 'citizen' and width in [1920, 360]:
            await tab.screenshot(path=f'/app/test_reports/iteration4_map_{width}.jpg', quality=40, full_page=False)

    async def shelters(tab):
        labels = tab.locator('[data-testid^="shelter-demo-label-"]')
        assert await labels.count() >= 1
        for label in await labels.all():
            await label.scroll_into_view_if_needed()
            assert await label.is_visible()
            assert await label.inner_text() == 'DEMO DATA • NOT LIVE CAPACITY'
            assert await label.evaluate('e=>{const s=getComputedStyle(e);return s.visibility==="visible" && Number(s.opacity)>0 && e.getBoundingClientRect().width>0}')
        print('Verified', await labels.count(), 'visible per-card provenance labels')

    async def pending(tab):
        await tab.set_viewport_size({'width': 1920, 'height': 800})
        await tab.get_by_test_id('admin-tab-incidents').click()
        row = tab.get_by_test_id('admin-triage-incident-table').locator('article').filter(has_text=rid)
        status = row.locator('[data-testid^="admin-triage-status-select-"]')
        assign = row.locator('[data-testid^="admin-triage-assign-select-"]')
        await status.wait_for()

        # Native, unforced interaction: either mutation blocks both conflicting controls.
        for kind, control, value in [('status', status, 'verified'), ('assign', assign, 'TEAM-01')]:
            started, release = asyncio.Event(), asyncio.Event()
            async def hold(route):
                started.set()
                await release.wait()
                await route.abort()
            pattern = '**/api/incidents/' + rid + '/' + kind
            await tab.route(pattern, hold)
            try:
                await control.select_option(value)
                await asyncio.wait_for(started.wait(), 10)
                assert await status.is_disabled() and await assign.is_disabled()
                out['pending'].append({'mode': 'normal', 'operation': kind, 'both_disabled': True})
            finally:
                release.set()
                await tab.wait_for_timeout(300)
                await tab.unroute(pattern, hold)
            await tab.wait_for_function('(id)=>{let row=[...document.querySelectorAll("[data-testid^=admin-triage-incident-]")].find(e=>e.textContent.includes(id)); return row && [...row.querySelectorAll("select")].every(e=>!e.disabled)}', arg=rid)

        # Synthetic same-frame changes stress independent tracking beyond normal UI blocking.
        for first in ['status', 'assign']:
            started = {key: asyncio.Event() for key in ['status', 'assign']}
            releases = {key: asyncio.Event() for key in ['status', 'assign']}
            finished = {key: asyncio.Event() for key in ['status', 'assign']}
            async def hold_both(route):
                kind = route.request.url.rsplit('/', 1)[-1]
                started[kind].set()
                await releases[kind].wait()
                await route.abort()
                finished[kind].set()
            pattern = '**/api/incidents/' + rid + '/*'
            await tab.route(pattern, hold_both)
            try:
                await row.evaluate("""e=>{const s=e.querySelector('[data-testid^="admin-triage-status-select-"]'); const a=e.querySelector('[data-testid^="admin-triage-assign-select-"]'); s.value='verified'; s.dispatchEvent(new Event('change',{bubbles:true})); a.value='TEAM-01'; a.dispatchEvent(new Event('change',{bubbles:true}));}""")
                await asyncio.wait_for(asyncio.gather(*(event.wait() for event in started.values())), 10)
                assert await status.is_disabled() and await assign.is_disabled()
                releases[first].set()
                await asyncio.wait_for(finished[first].wait(), 10)
                await tab.wait_for_timeout(350)
                assert await status.is_disabled() and await assign.is_disabled(), f'{first} completion re-enabled another pending action'
                second = 'assign' if first == 'status' else 'status'
                releases[second].set()
                await asyncio.wait_for(finished[second].wait(), 10)
                await tab.wait_for_timeout(350)
                assert await status.is_enabled() and await assign.is_enabled()
                out['pending'].append({'mode': 'overlap synthetic change', 'first_abort': first, 'both_disabled_until_last': True})
                print('PASS concurrent operations with', first, 'aborting first')
            finally:
                for release in releases.values():
                    release.set()
                await tab.wait_for_timeout(200)
                await tab.unroute(pattern, hold_both)

    try:
        await page.goto(base)
        await page.get_by_test_id('hero-safety-message').wait_for()
        assert 'DEMO risk assessment—not a real-time prediction service' in await page.get_by_test_id('hero-safety-message').inner_text()
        out['passed'].append('Public hero explicit non-prediction disclaimer')
        for role in ['citizen', 'rescue', 'admin']:
            tab = await login(role)
            for width, height in [(1920, 800), (390, 844), (360, 800)]:
                await check(f'{role} map offset and normal layer clicks {width}x{height}', lambda t=tab, r=role, w=width, h=height: map_check(t, r, w, h))
            if role == 'citizen':
                await check('Each shelter visible DEMO DATA and NOT LIVE CAPACITY', lambda: shelters(tab))
            if role == 'admin':
                await check('Same-row pending controls normal and overlapping completion orders', lambda: pending(tab))
            error_text = await tab.evaluate("""() => {
                const errorElements = Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]'));
                return errorElements.map(el => el.textContent).join(", ");
            }""")
            print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
    except Exception as exc:
        out['failed'].append({'test': 'setup', 'error': str(exc)[:1200]})
        print('FAIL setup', str(exc)[:1200])
    finally:
        for ctx in contexts:
            await ctx.close()
        output.write_text(json.dumps(out, indent=2))
        print('RESULTS', json.dumps(out))