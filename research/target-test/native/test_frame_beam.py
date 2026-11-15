#!/usr/bin/env python3
"""frame_beam: a vocabulary's choices are the pads whose children have ever
differed, on their own tick or a few ticks of nothing later, and only split
with more expansions, a pad that differs only later having a rank that keys
its child apart; from standing, the search's own expansions reach a jump that
leaves the ground sideways (the stick on the squat's last tick, which shows in
no cell until the tick after); an exchange with several
snapshots pairs every reply with its request, and with the replies before
it, whatever order and pieces the bytes arrive in, and a request longer than
a socket holds reaches a snapshot that answers as it reads; a fine cell keeps
the two children that lean furthest either way; the fine cell ignores the frame of motions where it changes
nothing; and along Fox's recorded clear the search from the route's last
break writes a route that completes no later than the one given, logging
each stage it reaches. Skips the engine part without the qualified Fox case."""
import argparse
import json
from pathlib import Path
import socket
import tempfile
import threading

import frame_beam as F
import route as R


def check_vocabulary():
    vocabulary = F.Vocabulary(6)
    vocabulary.AGAIN = 0.0
    assert vocabulary.choose('kind') is None, 'a kind never expanded is tried whole'
    same = ['z'] * 6
    vocabulary.learn('kind', ['a', 'a', 'b', 'b', 'c', None], same)
    assert vocabulary.known['kind'][2] == [0, 2, 4, 5], 'pads with one child are one choice, the first of them'
    vocabulary.learn('kind', ['a', 'b', 'b', 'b', 'c', None], same)
    assert vocabulary.known['kind'][2] == [0, 1, 2, 4, 5], 'pads that differed once stay apart'
    assert vocabulary.choose('kind') is None
    vocabulary.learn('kind', ['a', 'a', 'a', 'a', 'a', 'a'], same)
    assert vocabulary.choose('kind') == [0, 1, 2, 4, 5], 'an expansion where nothing differed merges nothing back'
    assert [vocabulary.rank('kind', pad) for pad in range(6)] == [0] * 6 and vocabulary.rank('another', 3) == 0
    vocabulary.learn('kind', ['a', 'a', 'a', 'a', 'a', 'a'], ['z', 'z', 'z', 'y', 'z', 'x'])
    assert vocabulary.choose('kind') == [0, 1, 2, 3, 4, 5], 'pads whose children part only later are choices too'
    assert [vocabulary.rank('kind', pad) for pad in range(6)] == [0, 0, 0, 1, 0, 0], \
        'and the later of two that share a cell has a rank to key its child by'
    late = F.Vocabulary(6)
    late.learn('kind', ['a'] * 6, ['z', 'y', 'z', 'x', 'y', 'z'])
    assert late.known['kind'][2] == [0, 1, 3] and [late.rank('kind', pad) for pad in range(6)] == [0, 1, 0, 2, 1, 0]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'vocabulary.pkl'
        vocabulary.save(path)
        again, other = F.Vocabulary(6), F.Vocabulary(7)
        again.load(path)
        other.load(path)
        assert again.known == vocabulary.known and not other.known, 'choices are indices into one pad list'
        # A file written before pads were followed past their own tick: its choices stand, and are learned from again.
        path.write_bytes(F.pickle.dumps({'pads': 6, 'known': {'kind': [5, [0, 0, 1, 1, 2, 3], [0, 2, 4, 5]]}}))
        old = F.Vocabulary(6)
        old.load(path)
        assert old.choose('kind') is None and old.known['kind'][1:] == [[0, 0, 1, 1, 2, 3], [0, 2, 4, 5], [0, 0, 1, 1, 2, 3], [0] * 6]


class Fake:
    """A snapshot's socket end, answered by a thread in ragged pieces."""

    def __init__(self, name, replies):
        self.connection, self.far = socket.socketpair()
        self.thread = threading.Thread(target=self.serve, args=(name, replies))
        self.thread.start()

    def serve(self, name, replies):
        request = self.far.recv(1 << 16)
        assert request == name
        data = b''.join(json.dumps(reply, separators=(',', ':')).encode() + b'\n' for reply in replies)
        for start in range(0, len(data), 37):
            self.far.sendall(data[start:start + 37])

    def close(self):
        self.thread.join()
        self.connection.close()
        self.far.close()


class Eager(Fake):
    """A snapshot that answers as it reads: a reply for every piece of its request."""

    def serve(self, size, replies):
        reply = json.dumps({'route_server': 'branch', 'child_status': 1, 'stderr': 'x' * 400}).encode() + b'\n'
        read = 0
        while read < size:
            piece = len(self.far.recv(min(size - read, 4096)))
            # A reply for each 4096 bytes read, however the bytes came.
            self.far.sendall(reply * ((read + piece) // 4096 - read // 4096))
            read += piece


def check_exchange():
    def branches(name, count):
        out = []
        for index in range(count):
            if index % 3:
                out.append({'route_server': 'state', 'tick': index, 'of': name, 'pad': 'x' * 300})
            out.append({'route_server': 'branch', 'child_status': 0 if index % 3 else 1, 'stderr': ''})
        return out
    fakes = [Fake(b'B%d' % index, branches(index, 40 + index)) for index in range(5)]
    try:
        out = R.exchange([(fake, b'B%d' % index, 40 + index) for index, fake in enumerate(fakes)], 'branch')
    finally:
        for fake in fakes:
            fake.close()
    for index, replies in enumerate(out):
        assert len(replies) == 40 + index
        for position, (reply, before) in enumerate(replies):
            state = before.get('state')
            assert (state is None) == (not position % 3) == bool(reply['child_status']), 'a stopped branch has no state'
            assert state is None or (state['of'], state['tick']) == (index, position), 'a state belongs to the branch after it'
    fake = Fake(b'KK', [{'route_server': 'kept', 'pid': 7}, {'route_server': 'kept', 'pid': 0, 'stderr': 'stopped'}])
    try:
        assert [reply['pid'] for reply, _ in R.exchange([(fake, b'KK', 2), (None, b'', 0)], 'kept')[0]] == [7, 0]
    finally:
        fake.close()
    # Replies enough to fill the socket back before the request is all sent: neither end may wait on the other.
    size = 4096 * 3000
    eager = Eager(size, None)
    try:
        assert len(R.exchange([(eager, b'B' * size, 3000)], 'branch')[0]) == 3000
        assert eager.connection.getblocking(), 'the socket is left as it was found'
    finally:
        eager.close()
    # A program answers its state, then how long each step ran, then the line that ends it.
    lines = [{'route_server': 'state', 'tick': 9}, {'route_server': 'durations', 'ticks': [1, 8], 'stop': 'condition'},
             {'route_server': 'program', 'index': 0, 'child_status': 0, 'stderr': ''}]
    fake = Fake(b'N', lines)
    try:
        (reply, before), = R.exchange([(fake, b'N', 1)], 'program')[0]
        assert reply['index'] == 0 and before['state']['tick'] == 9 and before['durations']['ticks'] == [1, 8]
    finally:
        fake.close()


def check_cells():
    state = {'position': [10.2, -3.6], 'velocity': [0.6, -1.1], 'motion_id': 29, 'anim_frame': 12.0, 'facing': 1.0,
             'jumps_used': 1, 'ground_or_air': 1, 'broken_targets': 5, 'allow_interrupt': 0, 'wall': 0, 'on_platform': 0}
    later = dict(state, anim_frame=30.0)
    assert F.physical(state) == F.physical(later) and F.niche(state) == F.niche(later), 'a fall is one state at any frame'
    attack = dict(state, motion_id=66)
    assert F.physical(attack) != F.physical(dict(attack, anim_frame=13.0)), 'an attack is not'
    assert F.physical(state) != F.physical(dict(state, velocity=[0.6, -1.4]))
    slow, slower = F.physical(dict(state, velocity=[0.6, -0.25])), F.physical(dict(state, velocity=[0.6, -0.5]))
    assert hash(F.FINE.pack(*slow, 0, 0, 0)) != hash(F.FINE.pack(*slower, 0, 0, 0)) and hash(slow) == hash(slower), \
        'cells a grain apart at -1 and -2 are two keys, which their tuples\' hashes are not'
    assert F.kind(state, 0) != F.kind(state, 1), 'a held button is not pressed again'
    # A cell keeps the child moving least to the right and the one moving most, whatever order they come in.
    child = lambda speed, name: (name, 0, {'velocity': [speed, 0.0]}, 0, 0)
    for order in ([0.70, 0.76, 0.72, 0.78, 0.78, 0.66], [0.78, 0.66, 0.70], [0.66, 0.70, 0.78, 0.72], [0.72, 0.78, 0.66]):
        fresh = {}
        for index, speed in enumerate(order):
            F.lodge(fresh, 7, child(speed, index))
        assert (fresh[7][2]['velocity'][0], fresh[~7][2]['velocity'][0]) == (0.66, 0.78) and len(fresh) == 2, order
        assert fresh[~7][0] == order.index(0.78), 'of two that lean alike, the first'
    fresh = {}
    F.lodge(fresh, 7, child(0.5, 'a'))
    F.lodge(fresh, 7, child(0.5, 'b'))
    assert fresh == {7: child(0.5, 'a')}, 'children that lean alike are one state, the first'
    root = F.Node(None, None, None, state)
    assert F.Node(F.Node(root, 'a', None, state), 'b', None, state).pads() == ['a', 'b'] and root.pads() == []


def check_sideways(origin, args, whole):
    """From the fighter standing, the search's expansions through a squat: some jump leaves the ground sideways."""
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        with F.S.World(session, ticks=300, calibrate=False) as world:
            with world.root.keep() as walker:
                # The tick before the route's first squat: the fighter stands, and its next input is taken.
                start = next(tick for tick, pad in enumerate(whole, 1) if walker.step((pad,))['motion_id'] == F.SQUAT) - 1
            beam = F.Beam(session, world, whole, argparse.Namespace(hits=0), F.Vocabulary(len(F.BUTTONS) * len(F.STICKS)), lambda row: None)
            beam.seen, beam.leaders, beam.finished = set(), {}, None
            root = world.root.keep(whole[:start])
            frontier, jumps = [F.Node(None, None, root, root.state)], []
            try:
                for depth in range(1, int(root.state['jumpsquat']) + 3):
                    fresh, _ = beam.expand(frontier, start + depth)
                    kept = beam.keep(frontier, fresh, [fine for fine, child in fresh.items() if child[2]['motion_id'] == F.SQUAT])
                    jumps += [child[2]['velocity'][0] for child in fresh.values() if child[2]['motion_id'] in (25, 26)]
                    for node in frontier:
                        node.snapshot.close()
                    frontier = kept
            finally:
                for node in frontier:
                    node.snapshot.close()
    assert min(jumps) < -0.5 and max(jumps) > 0.5, 'a jump takes its speed sideways from the stick on the squat\'s last tick'
    return sorted({round(speed, 1) for speed in jumps})


def check_search(origin, args, whole, folder):
    (folder / 'route.json').write_text(json.dumps(R.Route(origin.id, whole).to_json()))
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        with R.RouteServer(session) as server, server.keep() as walker:
            order, breaks, places, jumps, acts, joints = F.breaks_of(walker, whole)
    assert len(order) == len(breaks) == 10 and breaks == sorted(breaks) and breaks[-1] <= len(whole)
    assert len(places) == len(jumps) == len(acts) == len(joints) == len(whole) + 1, 'a place per tick, and the one before the first'
    ticks = F.main(['--case', str(origin.case_path), '--route', str(folder / 'route.json'),
                    '--output', str(folder / 'out.json'), '--build-dir', str(args.executable.resolve().parent),
                    '--asset-root', str(args.asset_root), '--beam', '40', '--per', '2',
                    '--from-tick', str(breaks[-2]), '--vocabulary', str(folder / 'vocabulary.pkl'), '--report', '10'])
    assert ticks <= len(whole)
    if ticks < len(whole):
        found = R.load_route(folder / 'out.json', origin)
        assert len(found.pads) == ticks and found.pads[:breaks[-2]] == whole[:breaks[-2]], 'the inputs before the search are kept'
    else:
        assert not (folder / 'out.json').exists(), 'a route no sooner is not written'
    rows = [json.loads(line) for line in (folder / 'out.log.jsonl').read_text().splitlines()]
    assert rows[0]['event'] == 'start' and rows[0]['order'] == order and rows[-1]['event'] == 'end'
    assert rows[-1]['ticks'] == ticks and rows[-1]['was'] == len(whole)
    stages = [row for row in rows if row['event'] == 'stage']
    assert all(row['stage'] == 10 and row['tick'] <= row['route'] for row in stages), 'only the last target is left'
    kept = F.Vocabulary(len(F.BUTTONS) * len(F.STICKS))
    kept.load(folder / 'vocabulary.pkl')
    assert kept.known, 'what the search learned of the fighter is kept for the next'
    return {'ticks': ticks, 'was': len(whole), 'expansions': rows[-1]['expansions'], 'kinds': len(kept.known)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--executable', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, required=True)
    args = parser.parse_args()
    check_vocabulary()
    check_exchange()
    check_cells()
    origin = R.completing_origin('fox')
    if origin is None:
        print('skip: qualified Fox case missing')
        return 0
    with R.RouteSession(args.executable.resolve(), args.asset_root.resolve(), origin) as session:
        result = session.run(origin.recorded, full=False)
        assert result.stop_reason == 'completed'
        whole = origin.recorded.pads[:result.ticks]
    sideways = check_sideways(origin, args, whole)
    with tempfile.TemporaryDirectory() as folder:
        report = check_search(origin, args, whole, Path(folder))
    print(json.dumps({**report, 'jumps': sideways, 'passed': True}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
