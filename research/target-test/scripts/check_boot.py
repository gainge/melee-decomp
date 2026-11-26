#!/usr/bin/env python3
"""Boot every registered fighter with the generated boot movie and check that
the game loads the setup definitions.py expects.

This qualifies a runtime and the boot path together: run it after rebuilding
the Dolphin runtime or changing boot_movie.boot. Trials are written under a
scratch root and removed unless --keep is given.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / 'native'))
import boot_movie  # noqa: E402
import definitions  # noqa: E402
from dtm_intake import gecko_for  # noqa: E402
import dolphin_linux as dl  # noqa: E402

RTC = 0x386D4380   # default boot clock (2000-01-01)


def observe(directory, name, game_md5, rtc, course=None):
    fighter = definitions.FIGHTERS[name]
    movie = boot_movie.movie(boot_movie.boot(held_a=name == 'sheik'), game_md5, rtc)
    path = Path(directory) / f'{name}.dtm'
    path.write_bytes(movie)
    codes = [(row['name'], row['lines']) for row in gecko_for(name, course)]
    with dl.Trial(Path(directory) / name, path, codes) as trial:
        g = trial.rsp
        # 801A4DE8 runs every frame in every scene; course setup and fighter
        # spawn come first, as in the gameplay runner.
        g.run_to(0x801B6428, timeout=60, code=0x7C0802A6)   # gm_801B6428: Target Test setup
        g.run_to(0x8016E2BC, timeout=60)                    # before fighter spawn
        g.run_to(0x801A4DE8, timeout=60, code=0x4BE74AF9)   # first gameplay boundary
        fighter_data = g.word(g.word(0x80453130) + 44)
        got = dict(selection=g.word(0x80453084), fighter=g.word(fighter_data + 4),
                   stage=g.word(0x8049E750), costume=g.memory(fighter_data + 1561, 1)[0],
                   targets=g.memory(0x8049ED9A, 4).hex())
    want = dict(selection=fighter.selection, fighter=fighter.kind,
                stage=definitions.setup_for(name, course)['stage'], costume=0, targets='000a000a')
    return name, got, want


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fighters', nargs='*', help='default: every registered fighter')
    parser.add_argument('--course', choices=definitions.COURSES)
    parser.add_argument('--workers', type=int, default=13)
    parser.add_argument('--rtc', type=lambda v: int(v, 0), default=RTC, help='movie start time (seconds since 1970)')
    parser.add_argument('--keep', type=Path, help='keep trials under this new directory')
    args = parser.parse_args()
    names = args.fighters or list(definitions.FIGHTERS)
    game_md5 = boot_movie.md5_of(dl.iso())
    root = args.keep or Path(tempfile.mkdtemp(prefix='btt-boot-'))
    root.mkdir(parents=True, exist_ok=bool(args.keep is None))
    failures = 0
    try:
        with ThreadPoolExecutor(args.workers) as pool:
            jobs = [pool.submit(observe, root, name, game_md5, args.rtc,
                                args.course or ('mario-targets' if definitions.course_for(name) is None else None)) for name in names]
            for job in jobs:
                try:
                    name, got, want = job.result()
                except Exception as error:   # report every fighter, then fail
                    failures += 1
                    print(f'FAIL  {error}')
                    continue
                ok = got == want
                failures += not ok
                print(f"{'ok   ' if ok else 'FAIL '} {name:15} " + ' '.join(f'{k}={v:#x}' if isinstance(v, int) else f'{k}={v}'
                                                                       for k, v in got.items()) + ('' if ok else f'  want {want}'))
    finally:
        if args.keep is None:
            shutil.rmtree(root, ignore_errors=True)
    print(f'{len(names) - failures}/{len(names)} fighters load their expected setup')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
