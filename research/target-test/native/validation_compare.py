"""Strict comparison of typed observations; no Dolphin or native execution here."""
from validation_contracts import validate


def compare(case, reference, native, provenance=()):
    for document in (case, reference, native):
        validate(document)
    result = {'schema': 'btt.result.v1', 'case_id': case['id'],
              'status': 'matched_' + ('terminal' if case['endpoint']['kind'] == 'terminal' else 'interval'),
              'matched_prefix': 0, 'first_failure': None,
              'provenance': list(provenance), 'limits': list(case['limits'])}

    def fail(status, tick, field, expected, actual, detail):
        result.update(status=status, first_failure={'tick': tick, 'phase': reference['phase'],
                      'field': field, 'expected': expected, 'actual': actual, 'detail': detail})
        return validate(result)

    if reference['origin_id'] != case['origin']['id'] or native['origin_id'] != reference['origin_id']:
        return fail('initialization_mismatch', 0, 'origin_id', None, None, 'origin identities differ')
    wanted = {r['tick']: r['fields'] for r in reference['observations']}
    actual = {r['tick']: r['fields'] for r in native['observations']}
    required = {}
    for field in case['requirements']:
        for tick in field['ticks']:
            required.setdefault(tick, []).append(field)
    # Validate the oracle's entire required interval before allowing a match claim.
    for tick, fields in sorted(required.items()):
        for field in fields:
            value = wanted.get(tick, {}).get(field['field'])
            if value is None or value['type'] != field['type']:
                return fail('incomplete_reference', tick, field['field'], None, value,
                            'required reference field/type absent')
    endpoint = case['endpoint']
    if endpoint['kind'] == 'terminal' and wanted[endpoint['tick']]['outcome'] != {
            'type': 'u32', 'value': endpoint['outcome']}:
        return fail('incomplete_reference', endpoint['tick'], 'outcome',
                    {'type': 'u32', 'value': endpoint['outcome']}, wanted[endpoint['tick']]['outcome'],
                    'reference endpoint contradicts case')
    for tick, fields in sorted(required.items()):
        for field in fields:
            name = field['field']
            expected, observed = wanted[tick][name], actual.get(tick, {}).get(name)
            if observed != expected:
                return fail('protocol_failure' if observed is None else 'gameplay_divergence',
                            tick, name, expected, observed, 'missing native field' if observed is None
                            else 'exact typed value differs')
        # A sparse trace does not establish a continuously matched prefix.
        if tick == result['matched_prefix'] + 1:
            result['matched_prefix'] = tick
    extra = [t for t in actual if t > endpoint['tick']]
    if extra:
        return fail('protocol_failure', min(extra), 'endpoint', None, None,
                    'native continued beyond requested endpoint')
    return validate(result)


class IncrementalComparison:
    """Preflight once, then compare each complete tick without replaying its prefix."""
    def __init__(self, case, reference, provenance=()):
        self.case = case
        self.reference = reference
        empty = dict(schema='btt.trace.v1', origin_id=case['origin']['id'],
                     phase='completed_scene_tick', coordinate='scene_tick', observations=[])
        self.result = compare(case, reference, empty, provenance)
        self.ready = self.result['status'] == 'protocol_failure'
        if self.ready:
            self.result.update(status='matched_interval', first_failure=None)
        self.wanted = {r['tick']: r['fields'] for r in reference['observations']}
        self.required = {}
        for requirement in case['requirements']:
            for tick in requirement['ticks']:
                self.required.setdefault(tick, []).append(requirement)
        self.last_tick = 0

    def fail(self, status, tick, phase, field, expected=None, actual=None, detail=''):
        if tick is not None:
            self.result['matched_prefix']=min(self.result['matched_prefix'],max(0,tick-1))
        self.result.update(status=status, first_failure=dict(tick=tick, phase=phase,
                           field=field, expected=expected, actual=actual, detail=detail))
        self.ready = False
        return False

    def push(self, tick, fields):
        if not self.ready:
            return False
        if tick != self.last_tick+1 or tick > self.case['endpoint']['tick']:
            return self.fail('protocol_failure', tick, 'completed_scene_tick', 'tick',
                             detail='nonsequential or excess native tick')
        self.last_tick = tick
        for requirement in self.required.get(tick, []):
            name = requirement['field']
            expected = self.wanted[tick][name]
            actual = fields.get(name)
            if expected != actual:
                status = 'protocol_failure' if actual is None else 'gameplay_divergence'
                if tick == 1 and actual is not None:
                    status = 'input_alignment_mismatch' if name == 'input80' else 'initialization_mismatch'
                return self.fail(status, tick, 'completed_scene_tick', name, expected, actual,
                                 'missing native field' if actual is None else 'exact typed value differs')
        if tick in self.required and tick == self.result['matched_prefix']+1:
            self.result['matched_prefix'] = tick
        return True

    def finish(self):
        if self.ready:
            if self.last_tick != self.case['endpoint']['tick']:
                self.fail('protocol_failure', self.last_tick+1, 'completed_scene_tick', 'tick',
                          detail='native ended before requested endpoint')
            else:
                self.result['status'] = 'matched_'+self.case['endpoint']['kind'].replace('bounded', 'interval')
        return validate(self.result)
