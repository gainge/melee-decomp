#!/usr/bin/env python3
"""Optional live viewer acceptance test (requires Playwright and a browser)."""
import argparse
import json
from pathlib import Path
import subprocess
import time
from urllib.parse import quote
from urllib.request import urlopen


def main():
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8766')
    parser.add_argument('--route', default='runs/ganondorf/fox-targets/gx-combined-838-01.json')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--restart-viewer', action='store_true', help='also verify isolation during a viewer service restart')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1100})
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(args.url + '/#path=' + quote(args.route, safe='') + '&t=0')
        page.get_by_role('button', name='Prepare Lua export', exact=True).wait_for(timeout=60000)
        with page.expect_response(lambda response: response.request.method == 'POST'
                                  and response.url.endswith('/api/lua-export')) as response:
            page.get_by_role('button', name='Prepare Lua export', exact=True).click()
        assert response.value.ok, response.value.text()
        requested = response.value.json()
        latest = args.url + '/api/lua-export?id=' + requested['id']
        deadline = time.monotonic() + 180
        restarted = False
        while True:
            value = page.request.get(latest).json()
            if args.restart_viewer and not restarted and value['state'] == 'extracting':
                command = ['systemctl', '--user', 'show', 'btt-lua-export.service', '-p', 'MainPID', '--value']
                before = subprocess.check_output(command, text=True).strip()
                subprocess.run(['systemctl', '--user', 'restart', 'btt-run-viewer.service'], check=True)
                after = subprocess.check_output(command, text=True).strip()
                assert before == after, 'viewer restart replaced the Lua worker'
                for _ in range(100):
                    try:
                        with urlopen(args.url + '/api/health', timeout=1) as response:
                            assert response.status == 200
                        break
                    except OSError:
                        time.sleep(.1)
                page.goto(args.url + '/#path=' + quote(args.route, safe='') + '&t=0')
                restarted = True
                print('Viewer restart preserved worker PID', before, flush=True)
            if value['state'] == 'ready':
                break
            if value['state'] in ('blocked', 'interrupted'):
                raise AssertionError(value['message'])
            if time.monotonic() > deadline:
                raise TimeoutError('viewer preparation did not finish')
            time.sleep(1)
        page.get_by_role('link', name='Download Lua', exact=True).wait_for(timeout=10000)
        with page.expect_download() as download:
            page.get_by_role('link', name='Download Lua', exact=True).click()
        download.value.save_as(args.out / 'download.lua')
        page.screenshot(path=str(args.out / 'viewer.png'), full_page=True)
        assert not errors, errors
        if args.restart_viewer:
            assert restarted, 'test reused a ready export; select a route needing preparation to exercise restart'
        (args.out / 'browser.json').write_text(json.dumps({'export': value, 'page_errors': errors,
                                                        'restart_verified': restarted}, indent=2))
        print('Downloaded verified Lua through the viewer:', value['id'], flush=True)
        browser.close()


if __name__ == '__main__':
    main()
