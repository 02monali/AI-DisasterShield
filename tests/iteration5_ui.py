"""Compact public-preview landing and readiness smoke, with no authentication or mocks."""
import json
from pathlib import Path

from dotenv import dotenv_values


async def run(page):
    base = dotenv_values('/app/frontend/.env')['REACT_APP_BACKEND_URL']
    results = {'passed': [], 'failed': [], 'page_errors': []}
    page.on('pageerror', lambda error: results['page_errors'].append(str(error)))
    try:
        response = await page.request.get(base + '/api/health')
        data = await response.json()
        assert response.status == 200 and data['status'] == 'operational'
        assert data['checks'] == {'database': 'ready', 'authentication': 'configured'}
        results['passed'].append('Public health operational and ready')
        print('PASS public health')
        for width, height in [(1920, 1080), (390, 844)]:
            await page.set_viewport_size({'width': width, 'height': height})
            await page.goto(base)
            await page.get_by_test_id('hero-title').wait_for()
            await page.get_by_test_id('public-risk-station-0').wait_for()
            assert await page.get_by_test_id('public-demo-disclaimer').is_visible()
            assert 'not a real-time prediction service' in await page.get_by_test_id('hero-safety-message').inner_text()
            assert await page.get_by_test_id('public-risk-score-0').inner_text()
            assert not await page.evaluate('document.documentElement.scrollWidth > innerWidth')
            assert await page.locator('img').evaluate_all('(els)=>els.every(e=>e.complete && e.naturalWidth>0)')
            if width == 1920:
                await page.get_by_test_id('public-risk-link').click()
            else:
                await page.get_by_test_id('public-risk-overview').scroll_into_view_if_needed()
            await page.get_by_test_id('public-risk-overview').wait_for(state='visible')
            results['passed'].append(f'Landing data, disclaimer, navigation and layout {width}x{height}')
            print('PASS landing', width)
            error_text = await page.evaluate("""() => {
                const errorElements = Array.from(document.querySelectorAll('.error, [class*="error"], [id*="error"]'));
                return errorElements.map(el => el.textContent).join(", ");
            }""")
            print(f'Found error message: {error_text}' if error_text else 'No error messages found on the page')
            assert not error_text
        await page.goto(base)
        await page.get_by_test_id('hero-title').wait_for()
        await page.screenshot(path='/app/test_reports/iteration5_landing.jpg', quality=40, full_page=False)
        assert not results['page_errors'], results['page_errors']
        results['passed'].append('No browser page errors')
        print('PASS no browser page errors')
    except Exception as exc:
        results['failed'].append(str(exc))
        print('FAIL', str(exc))
    finally:
        Path('/app/test_reports/iteration5_ui.json').write_text(json.dumps(results, indent=2))
        print('RESULTS', json.dumps(results))