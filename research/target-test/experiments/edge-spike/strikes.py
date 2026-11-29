"""Spike: where each of the fighter's moves breaks each target from, as shot_survey.py asks of its projectile.
The fighter is placed at each open place of a grid, moving each way, and each attack is pressed; a target that
breaks within REACH ticks is remembered by the place of the press, the ticks and the press."""
import collections, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'native'))
import arena as A, frame_beam as F, route as R, shot_survey as SS, sim as S, techniques as T

case, build, out, grain = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), float(sys.argv[4])
TICK, REACH, BATCH = 130, 40, 512
origin = R.Origin(case)
neutral = origin.neutral()
presses = {f'A-{name}': origin.pad(('A',), stick=T.STICKS[name]) for name in ('neutral', 'up', 'down', 'left', 'right')}
presses.update({f'B-{name}': origin.pad(('B',), stick=T.STICKS[name]) for name in ('up', 'down', 'left', 'right')})
started = time.time()
with R.RouteSession((build / 'scene-start-probe').resolve(), (Path(__file__).resolve().parents[2] / 'local/extracted/files'), origin) as session:
    with S.World(session, calibrate=False) as world, A.Arena(session, 24, slots=16) as arena:
        ((_, base),), = arena.run([(b'K', A.ORIGIN, [(neutral,) * TICK])])
        field, before = world.guide.field_at(TICK), base.state['broken_targets']
        places = []
        for cell in range(field.width * field.height):
            x, y = field.centre(cell)
            if not field.blocked[cell] and x % grain < S.CELL and y % grain < S.CELL:
                places += [(x - x % grain, y - y % grain, facing, drift, rising, name)
                           for facing in (1, -1) for drift, rising in SS.MOVES for name in presses]
        programs = [R.Program((R.Step(SS.Place(origin, x, y, facing, presses[name], drift, rising), 1, 1), R.Step(neutral, REACH, REACH)),
                              REACH + 1, False, True) for x, y, facing, drift, rising, name in places]
        replies = [reply for replies in arena.run([(b'N', base.slot, programs[start:start + BATCH]) for start in range(0, len(programs), BATCH)])
                   for reply in replies]
        strikes = {}
        for (x, y, facing, drift, rising, name), (_, state, _, marks) in zip(places, replies):
            for at, mask in marks or ():
                for slot in range(32):
                    if mask >> slot & 1 and not before >> slot & 1:
                        key, ticks = (x, y, slot), at - TICK - 1
                        if ticks < strikes.get(key, (REACH + 1,))[0]:
                            strikes[key] = (ticks, name)
        base.close()
out.write_text(json.dumps([[x, y, slot, ticks, name] for (x, y, slot), (ticks, name) in sorted(strikes.items())]))
print(json.dumps({'placements': len(places), 'strikes': len(strikes), 'targets': dict(sorted(collections.Counter(slot for _, _, slot in strikes).items())),
                  'seconds': round(time.time() - started, 1)}))
