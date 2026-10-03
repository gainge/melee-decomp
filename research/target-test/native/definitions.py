"""Checked fighter/course identities; registration is not gameplay qualification.

Selection (CSS kind), active fighter kind, costume and stage are separate values.
Only the normal Target Test pairings below are admitted by the current backend.
"""
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class FighterDefinition:
    name: str
    selection: int
    kind: int
    code: str
    symbol: str
    costumes: tuple[str, ...]
    source: str
    motion_table: str
    articles: tuple[str, ...]


@dataclass(frozen=True)
class CourseDefinition:
    name: str
    stage: int
    external_kind: int
    archive: str
    source: str
    stage_data: str


FIGHTERS = {
    'pichu': FighterDefinition('pichu', 24, 23, 'Pc', 'Pichu', ('Nr',),
        'src/melee/ft/kinds/ftPichu/ftpichu.c', 'ftPc_Init_MotionStateTable',
        ('thunder', 'thunder-jolt-air', 'thunder-jolt-ground')),
    'mario': FighterDefinition('mario', 8, 0, 'Mr', 'Mario', ('Nr',),
        'src/melee/ft/kinds/ftMario/ftmario.c', 'ftMr_Init_MotionStateTable',
        ('fireball', 'cape')),
}
COURSES = {
    'pichu-targets': CourseDefinition('pichu-targets', 56, 49, 'GrTPc.dat',
        'src/melee/gr/grtpichu.c', 'grTPc_StageData'),
    'mario-targets': CourseDefinition('mario-targets', 40, 33, 'GrTMr.dat',
        'src/melee/gr/grtmario.c', 'grTMr_StageData'),
}


def setup_for(character):
    fighter = FIGHTERS[character]
    course = COURSES[character + '-targets']
    return dict(selection=fighter.selection, fighter=fighter.kind,
                stage=course.stage, costume=0, port=0)


def resolve_setup(setup):
    """Reject unsupported combinations before loading any fighter/course assets."""
    if (type(setup) is not dict or set(setup) != {"selection", "fighter", "stage", "costume", "port"}
            or any(type(value) is not int or value < 0 for value in setup.values())):
        raise ValueError("invalid simulation setup")
    for name, fighter in FIGHTERS.items():
        if setup == setup_for(name):
            return fighter, COURSES[name + '-targets']
    raise ValueError('unsupported fighter/course/costume/controller setup: ' + str(setup))


def descriptor(setup):
    fighter, course = resolve_setup(setup)
    return dict(schema='btt.setup.v1', setup=dict(setup),
                fighter=asdict(fighter), course=asdict(course))
