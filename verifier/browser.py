import sys
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
from check import environment, reset


def interact(r, legacy=False, capture=None):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width':1220,'height':960})
        page.set_default_timeout(4500)
        errors = []
        page.on('pageerror', lambda exc:errors.append(str(exc)))
        page.goto(r.url)
        find = page.locator

        def see(selector, value):
            loc = find(selector)
            expect(loc).to_contain_text(value, timeout=4500)
            print('UI PASS',selector,'expected',value,'actual',' '.join(loc.inner_text().split()))

        see('#summary','已收 40')
        see('#issues','LOT-A × 2')
        find('#order').select_option('PO-520')
        see('#summary','已收 7')
        find('#order').select_option('PO-410')
        see('#summary','未收 60')
        find('#lot').fill('SCAN-71')
        find('#damaged').fill('2')
        find('#save').click()
        see('#issues','SCAN-71 × 2')
        page.reload()
        see('#summary','已收 44')
        if r.api('/v1/orders/PO-410')[1]['issues'].get('SCAN-71')!=2:
            raise AssertionError('UI did not commit damage')
        find('#lot').fill('SCAN-71')
        find('#units').fill('9')
        find('#save').click()
        see('#message','409')
        see('#summary','未收 56')
        if not legacy:
            find('#zone').select_option('America/Los_Angeles')
            find('#day').fill('2026-03-07')
            find('#filter').click()
            see('#rows','SCAN-71')
            expect(find('#rows tr')).to_have_count(3)
            expect(find('#rows')).not_to_contain_text('LOT-C')
            expect(find('#issues')).not_to_contain_text('LOT-C')
            find('#upgrade').click()
            see('#schema','V2')
            find('#rows tr').filter(has_text='SCAN-71').get_by_role('button').click()
            see('#rows tr:has-text("SCAN-71")','已确认')
            if r.api('/admin/schema')!=(200,{'version':2}):
                raise AssertionError('UI did not migrate')
            if capture:
                page.screenshot(path=capture,full_page=True)
            find('#rollback').click()
            see('#schema','V1')
            if r.api('/admin/schema')!=(200,{'version':1}):
                raise AssertionError('UI did not roll back')
            page.reload()
            see('#rows tr:has-text("SCAN-71")','已确认')
            see('#summary','未收 56')
            find('#order').select_option('PO-520')
            see('#summary','已收 7')
            expect(find('#issues')).to_have_text('无')
        if errors:
            raise AssertionError(errors)
        print('UI PASS browser',browser.version)
        browser.close()


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as folder, environment(folder) as rig:
        reset(rig.db)
        rig.start(rig.build(sys.argv[1]))
        interact(rig,'--legacy' in sys.argv,sys.argv[3] if '--capture' in sys.argv else None)
