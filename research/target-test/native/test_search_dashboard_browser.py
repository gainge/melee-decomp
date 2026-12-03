#!/usr/bin/env python3
"""Browser acceptance using the host's origins and an isolated, undispatched queue."""
from contextlib import ExitStack
from pathlib import Path
import json
import re
import tempfile
import threading

from playwright.sync_api import expect, sync_playwright
import run_view as V
import searchctl as C


def main():
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='dashboard-browser-', dir=C.L.LOCAL)))
        server = V.make_server('127.0.0.1', 0, V.Index(root / 'catalogue', []), None)
        server.search_root = root
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        stack.callback(server.server_close)
        stack.callback(server.shutdown)
        base = 'http://127.0.0.1:' + str(server.server_port)
        playwright = stack.enter_context(sync_playwright())
        browser = playwright.chromium.launch()
        stack.callback(browser.close)
        page = browser.new_page(viewport={'width': 1200, 'height': 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        assert page.request.get(base + '/api/search/stop').status == 404
        assert page.request.post(base + '/api/search/submit', headers={'Origin': 'https://example.invalid'}, data={}).status == 403
        page.goto(base + '/search')
        expect(page.locator('#tool option')).to_have_count(8)
        expect(page.locator('#origin')).not_to_have_value('')
        page.locator('#label').fill('Browser acceptance A')
        page.locator('#preview').click()
        expect(page.locator('#command')).to_contain_text('frame_course.py')
        page.locator('#submit-job').click()
        expect(page.locator('#job')).to_contain_text('Browser acceptance A')
        first = page.url.split('job=')[1]
        page.locator('#label').fill('Browser acceptance B')
        page.locator('#preview').click()
        page.locator('#submit-job').click()
        expect(page.locator('#job')).to_contain_text('Browser acceptance B')
        page.get_by_role('button', name='Move up').click()
        expect(page.locator('#queue .job-row').filter(has_text='Browser acceptance').first).to_contain_text('Browser acceptance B')
        page.reload()
        expect(page.locator('#job')).to_contain_text('Browser acceptance B')
        page.locator('#queue .job-row').filter(has_text='Browser acceptance').first.get_by_role('button', name='Cancel').click()
        expect(page.locator('#job')).to_contain_text('cancelled')
        with C.database(root) as db:
            spec = C.get(db, first)['spec']
        out = Path(spec['output'])
        out.mkdir(parents=True)
        (out / 'course.json').write_text(json.dumps({'origin': spec['origin'], 'rounds': [], 'ticks': None}))
        path = out / 'frontier-02.json'
        src = V.route_of(next((V.RUNS / 'ganondorf' / 'fox-targets').glob('*.json')))
        src['pads'] = src['pads'][:160]
        path.write_text(json.dumps(src))
        with C.database(root, True) as db:
            C.finish_job(db, first, 'stopped')
        page.goto(base + '/search#job=' + first)
        page.get_by_role('button', name='Resume', exact=True).click()
        expect(page.locator('#job')).to_contain_text('queued')
        page.goto(base + '/search#job=' + first)
        page.get_by_role('button', name='frontier-02.json', exact=False).click()
        expect(page.locator('#selected')).to_contain_text('160 scene ticks')
        with page.expect_popup() as popup:
            page.locator('#play').click()
        expect(popup.value.locator('#run-badges')).to_contain_text('native replay', timeout=90000)
        popup.value.close()
        page.locator('#run-name').fill('browser-registration')
        page.locator('#notes').fill('Isolated browser acceptance')
        page.locator('#prepare-reg').click()
        expect(page.locator('#register')).to_be_visible(timeout=30000)
        page.locator('#register').click()
        expect(page.locator('#reg-preview')).to_contain_text('Registered', timeout=30000)
        assert (root / 'catalogue/ganondorf/fox-targets/browser-registration.json').exists()
        page.locator('#reuse').click()
        expect(page.locator('#tool')).to_have_value('search')
        expect(page.locator('#route')).to_have_value(re.compile('.*snapshots/.*'))
        assert not errors, errors
        assert not page.locator('#error').text_content()
        print('browser passed: guided launch, queue order, reload, cancellation, resume, partial playback and reuse')


if __name__ == '__main__':
    main()
