#!/usr/bin/env python3
"""Routes: every qualified case is a route origin whose recorded route ends
natively as its case does (a completion at its expected time, or a failure at
its terminal tick); generated movies and pads round-trip."""
import argparse
import json
from pathlib import Path
import struct
import sys

import route as R
from definitions import setup_for
from dtm_intake import decode
from dtm_reference import sdk_sample
from route_capture import character_of

sys.path.insert(0, str(R.ROOT / 'research/target-test/scripts'))
import recording  # noqa: E402

def origins():
    return [R.Origin(path) for path in R.origin_cases() if path.is_file()]


def check_pads(origin):
    port1 = origin.pad_origin[:12]
    sample = lambda pad: sdk_sample(pad.record, port1)
    assert sample(origin.neutral()) == bytes(10) + b'\0'
    for stick in ((-128, 0), (0, 127), (-80, 80), (125, -119)):
        for buttons in ((), ('A',), ('B', 'R'), ('L', 'Z')):
            pad = origin.pad(buttons, stick=stick, triggers=(140, 0))
            raw = sample(pad)
            assert struct.unpack('>bb', raw[2:4]) == stick and raw[6] == 140
    # A stick value is producible only within the byte range its calibrated
    # origin leaves: [-128 - o, 127 - o] for an axis with origin offset o. A
    # centred controller (the generated boot's) produces every value.
    offsets = [int.from_bytes(port1[2 + i:3 + i], 'big', signed=True) for i in range(2)]
    unproducible = lambda stick: any(not -128 - o <= v <= 127 - o for v, o in zip(stick, offsets))
    cases = [(dict(stick=s), unproducible(s)) for s in ((127, 127), (-128, -128))]
    cases += [(dict(triggers=(-1, 0)), True), (dict(buttons=('Start',)), True), (dict(buttons=('DUp',)), True)]
    for bad, expected in cases:
        try:
            origin.pad(**bad)
            rejected = False
        except ValueError:
            rejected = True
        assert rejected == expected, f'pad {bad} producibility misjudged'
    for flags in (0x4001, 0x4040, 0x0002):
        try:
            R.Pad(struct.pack('<H6B', flags, 0, 0, 128, 128, 128, 128))
        except ValueError:
            continue
        raise AssertionError('pads outside the runner input domain must be rejected')


def check_movie(origin):
    route = origin.recorded
    tail = 60
    movie = origin.movie_for(route, tail)
    generated = origin.kind == 'generated_cold_boot'
    if generated:
        # A generated boot has no recorded boot to validate against; the intake
        # decodes its header and the setup names the fighter.
        info = {'input_polls': decode(movie)['record_count']}
        character = character_of(origin.setup)
    else:
        character, info, prefix = recording.validate(movie, recording.boot_for(movie).read_bytes())
    # A mismatch pairing keeps the character's setup but another course.
    assert {k: v for k, v in setup_for(character).items() if k != 'stage'} == \
        {k: v for k, v in origin.setup.items() if k != 'stage'}, (character, origin.id)
    assert info['input_polls'] == (len(movie) - R.HEADER) // 8
    assert movie[R.HEADER:R.HEADER + 8 * origin.first] == origin.movie[R.HEADER:R.HEADER + 8 * origin.first]
    offsets = R.consumed_offsets(origin.first, len(route.pads) + tail, origin.gain_at)
    for index, offset in enumerate(offsets):
        pad = route.pads[index] if index < len(route.pads) else origin.neutral()
        assert movie[R.HEADER + 8 * offset:R.HEADER + 8 * offset + 8] == pad.record
    if generated:
        return character
    # Calibration movies keep the boot through the poll group after its last
    # menu release, as storage and preparation require.
    boot = recording.boot_for(origin.movie).read_bytes()
    prefix = recording.boot_prefix_records(boot)
    calibration = origin.calibration_movie(prefix + recording.PORTS, 60)
    assert recording.validate(calibration, boot)[0] == character
    assert calibration[R.HEADER:R.HEADER + (prefix + 4) * 8] == boot[R.HEADER:R.HEADER + (prefix + 4) * 8]
    return character


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--compare-executable', type=Path)
    args = parser.parse_args()
    found = origins()
    if not found:
        print('skip: no qualified cases')
        return
    rows = []
    for origin in found:
        check_pads(origin)
        character = check_movie(origin)
        case = json.loads(origin.case_path.read_text())
        with R.RouteSession(args.executable, args.asset_root, origin) as session:
            result = session.run(origin.recorded, full=False)
            expected = {6: 'completed', 4: 'failed', None: 'horizon'}[case['endpoint']['outcome']]
            assert result.stop_reason == expected, (origin.id, result.stop_reason)
            assert result.ticks == case['endpoint']['tick'] == len(origin.recorded.pads), (origin.id, result.ticks)
            if expected == 'completed':
                assert result.centiseconds == case['expected_centiseconds'], (origin.id, result.centiseconds)
            if origin is found[0]:
                again = session.run(origin.recorded, full=True)
                assert again.stdout == result.stdout, 'route replay is not deterministic'
        rows.append({'origin': origin.id, 'character': character, 'ticks': result.ticks,
                     'stop': result.stop_reason, 'seconds': round(result.seconds, 3)})
    report = {'passed': True, 'origins': rows}
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'passed': True, 'origins': len(rows)}))


if __name__ == '__main__':
    main()
