#!/usr/bin/env python3
"""Optional live browser check for run discovery and playback."""
import argparse
import json
from pathlib import Path
import tempfile

import run_view as V


def main():
    from playwright.sync_api import sync_playwright, expect
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='http://127.0.0.1:8766')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    source = V.TT / 'runs/ganondorf/donkey-kong-targets/beam-553-01.json'
    route = V.route_of(source)
    route['pads'] = route['pads'][:201]
    errors = []
    with tempfile.TemporaryDirectory(prefix='viewer-refresh-test-', dir=V.TT / 'local') as temporary, \
            sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 1100})
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(args.url)
        refresh = page.get_by_role('button', name='Refresh runs', exact=True)
        expect(refresh).to_be_enabled(timeout=60000)
        expect(page.locator('#f-status')).to_have_value('')
        expect(page.locator('#f-registered')).not_to_be_checked()
        expect(page.locator('#f-complete')).not_to_be_checked()

        candidate = Path(temporary) / 'nested/routes/candidate.json'
        candidate.parent.mkdir(parents=True)
        candidate.write_text(json.dumps(route))
        path = V.display_path(candidate)

        def rescan():
            with page.expect_response(lambda response: '/api/runs' in response.url) as response:
                refresh.click()
            assert response.value.ok
            expect(refresh).to_be_enabled(timeout=60000)
            return response.value.json()['runs']

        rows = rescan()
        found = next(row for row in rows if row.get('route_path') == path)
        assert found['evidence']['status'] == 'prediction' and not found['registered']
        # An IBG run's delta is against its pairing's one record.
        records = V.records()
        ibg = next(row for row in rows if row.get('ibg') and row.get('registered') and row.get('claimed')
                   and f"{row['fighter']}/{row['course']}" in records)
        record = records[f"{ibg['fighter']}/{ibg['course']}"]['centiseconds']
        page.locator('#f-text').fill(ibg['name'])
        expect(page.locator('#run-rows tr').filter(has_text=ibg['name']).locator('.delta')).to_contain_text(
            f'vs {record // 100}.{record % 100:02d}')
        page.locator('#f-text').fill(Path(temporary).name)
        row = page.locator('#run-rows tr').filter(has_text=found['name'])
        expect(row).to_be_visible()
        row.click()
        expect(page.locator('#run-title')).to_have_text(found['name'], timeout=60000)
        expect(page.locator('#run-badges')).to_contain_text('prediction')
        page.locator('#tick').evaluate('(element) => { element.value = "150"; }')
        page.locator('#tick').dispatch_event('input')
        clock = page.locator('#clock').inner_text()
        rescan()
        expect(page.locator('#clock')).to_have_text(clock)
        expect(page.locator('#f-text')).to_have_value(Path(temporary).name)

        route['pads'].append(route['pads'][-1])
        candidate.write_text(json.dumps(route))
        short = candidate.with_name('short.json')
        short.write_text(json.dumps(dict(route, pads=route['pads'][:100])))
        rows = rescan()
        changed = next(row for row in rows if row.get('route_path') == path)
        assert changed['ticks'] == 202 and changed['route_sha256'] != found['route_sha256']
        shorter = next(row for row in rows if row.get('route_path') == V.display_path(short))
        breaks = page.locator('#breaks li')
        expect(breaks).to_have_count(3)
        page.locator('#run-rows tr').filter(has_text=shorter['name']).click()
        expect(breaks).to_have_count(1)
        expect(page.locator('#status.error')).to_have_count(0)
        page.locator('#break-fwd').click()
        expect(page.locator('#clock')).to_contain_text('tick 87/100')
        expect(page.locator('#breaks li.done')).to_have_count(1)

        # Female Wireframe breaks targets 4 and 6 on one tick here, so keys 2
        # and 3 both land on it.
        pair = candidate.with_name('pair.json')
        wireframe = V.route_of(V.TT / 'runs/female-wireframe/mewtwo-targets/pared-fwf-mewtwo-305-01.json')
        pair.write_text(json.dumps(dict(wireframe, pads=wireframe['pads'][:250])))
        paired = next(row for row in rescan() if row.get('route_path') == V.display_path(pair))
        page.locator('#run-rows tr').filter(has_text=paired['name']).click()
        expect(page.locator('#run-title')).to_have_text(paired['name'], timeout=60000)
        expect(breaks).to_have_count(4)
        ticks = [int(text.split(' at tick ')[1].split()[0]) for text in breaks.all_inner_texts()]
        assert ticks[1] == ticks[2] and len(set(ticks)) == 3, ticks
        tick = page.locator('#tick')
        for key, expected in (('1', ticks[0]), ('2', ticks[1]), ('0', 0), ('Numpad3', ticks[2]), ('4', ticks[3]),
                              ('5', ticks[3]), ('Control+1', ticks[3]), ('0', 0)):
            page.keyboard.press(key)
            expect(tick).to_have_value(str(expected))

        candidate.unlink()
        assert not any(row.get('route_path') == path for row in rescan())
        page.get_by_role('button', name='Clear filters', exact=True).click()
        expect(page.locator('#f-text')).to_have_value('')
        page.screenshot(path=str(args.out / 'viewer.png'), full_page=True)
        assert not errors, errors
        (args.out / 'browser.json').write_text(json.dumps({'discovered': found, 'page_errors': errors,
                                                         'updated_and_removed': True, 'player_preserved': True,
                                                         'break_keys': True}, indent=2))
        browser.close()
    print('Browser verified discovery, playback across run switches, break keys, updates, removal, and uninterrupted refresh.')


if __name__ == '__main__':
    main()
