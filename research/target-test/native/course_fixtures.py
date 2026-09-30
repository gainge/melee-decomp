"""Pinned existing retained fixtures for course API qualification, not new assets."""
from pathlib import Path

from course_replay import ControllerRecord, ROOT
import test_integrated_route447 as completion
import test_integrated_failure as failure

SEED, FORK_TICK, HORIZON = completion.SEED, 84, 447


def references():
    refs, manifest, _, _ = completion.baseline.references()
    rows = {name: completion.retained_samples(raw) for name, raw in refs.items()}
    _, transport = completion.controller(rows['projectile-hit-01'])
    complete = tuple(ControllerRecord(tick, buttons, port, tuple(axes))
                     for tick, port, buttons, *axes in transport)
    failed_refs, failed_manifest, audit = failure.references()
    failed = tuple(ControllerRecord(tick, buttons, port, tuple(axes))
                   for tick, port, buttons, *axes in failure.RECORDS)
    prefix = tuple(r for r in complete if r.tick <= FORK_TICK)
    if prefix != tuple(r for r in failed if r.tick <= FORK_TICK):
        raise ValueError('completion/failure fixtures do not share prefix84')
    return {'completion_records': complete, 'failure_records': failed, 'prefix': prefix,
            'completion_rows': rows, 'failure_rows': {n: r['samples'] for n, r in failed_refs.items()},
            'manifest': manifest + failed_manifest, 'failure_audit': audit,
            'completion_raw': refs}


def decoder_provenance():
    paths = (Path(__file__).resolve(), Path(failure.__file__).resolve())
    return {**completion.decoder_provenance(),
            **{str(p.relative_to(ROOT)): completion.baseline.digest(p) for p in paths}}
