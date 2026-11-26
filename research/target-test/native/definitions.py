"""Checked fighter/course identities; registration is not gameplay qualification.

Selection (CSS kind), active fighter kind, costume and stage are separate values.
Any registered fighter may run on any registered course: its own course is the
normal pairing. A bonus fighter needs an explicit course, which capture forces.
"""
from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class FighterDefinition:
    name: str
    selection: int
    kind: int
    code: str
    symbol: str
    costumes: tuple[str, ...]
    source: str
    motion_table: str | None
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
    'pikachu': FighterDefinition('pikachu', 13, 12, 'Pk', 'Pikachu', ('Nr',),
        'src/melee/ft/kinds/ftPikachu/ftpikachu.c', 'ftPk_Init_MotionStateTable',
        ('thunder', 'thunder-jolt-air', 'thunder-jolt-ground')),
    'dr-mario': FighterDefinition('dr-mario', 22, 21, 'Dr', 'Drmario', ('Nr',),
        'src/melee/ft/kinds/ftDrMario/ftdrmario.c', 'ftDr_Init_MotionStateTable',
        ('megavitamin', 'sheet')),
    'fox': FighterDefinition('fox', 2, 1, 'Fx', 'Fox', ('Nr',),
        'src/melee/ft/kinds/ftFox/ftfox.c', 'ftFx_Init_MotionStateTable',
        ('laser', 'blaster', 'illusion')),
    'falco': FighterDefinition('falco', 20, 22, 'Fc', 'Falco', ('Nr',),
        'src/melee/ft/kinds/ftFalco/ftfalco.c', 'ftFc_Init_MotionStateTable',
        ('laser', 'blaster', 'phantasm')),
    'luigi': FighterDefinition('luigi', 7, 17, 'Lg', 'Luigi', ('Nr',),
        'src/melee/ft/kinds/ftLuigi/ftluigi.c', 'ftLg_Init_MotionStateTable',
        ('fireball',)),
    'bowser': FighterDefinition('bowser', 5, 5, 'Kp', 'Koopa', ('Nr',),
        'src/melee/ft/kinds/ftKoopa/ftkoopa.c', 'ftKp_Init_MotionStateTable',
        ('flame',)),
    'peach': FighterDefinition('peach', 12, 9, 'Pe', 'Peach', ('Nr',),
        'src/melee/ft/kinds/ftPeach/ftpeach.c', 'ftPe_Init_MotionStateTable',
        ('explode', 'turnip', 'parasol', 'toad', 'toad-spore')),
    'yoshi': FighterDefinition('yoshi', 17, 14, 'Ys', 'Yoshi', ('Nr',),
        'src/melee/ft/kinds/ftYoshi/ftyoshi.c', 'ftYs_Init_MotionStateTable',
        ('egg-throw', 'star', 'egg-lay')),
    'donkey-kong': FighterDefinition('donkey-kong', 1, 3, 'Dk', 'Donkey', ('Nr',),
        'src/melee/ft/kinds/ftDonkey/ftdonkey.c', 'ftDk_Init_MotionStateTable', ()),
    'captain-falcon': FighterDefinition('captain-falcon', 0, 2, 'Ca', 'Captain', ('Nr',),
        'src/melee/ft/kinds/ftCaptain/ftcaptain.c', 'ftCa_Init_MotionStateTable', ()),
    'ganondorf': FighterDefinition('ganondorf', 25, 25, 'Gn', 'Ganon', ('Nr',),
        'src/melee/ft/kinds/ftGanon/ftganon.c', 'ftGn_Init_MotionStateTable', ()),
    'ness': FighterDefinition('ness', 11, 8, 'Ns', 'Ness', ('Nr',),
        'src/melee/ft/kinds/ftNess/ftness.c', 'ftNs_Init_MotionStateTable',
        ('pk-fire', 'pk-fire-pillar', 'pk-flash', 'pk-thunder', 'pk-thunder-trail-1',
         'pk-thunder-trail-2', 'pk-thunder-trail-3', 'pk-thunder-trail-4', 'pk-flash-explode',
         'bat', 'yoyo')),
    'ice-climbers': FighterDefinition('ice-climbers', 32, 10, 'Pp', 'Popo', ('Nr',),
        'src/melee/ft/kinds/ftPopo/ftpopo.c', 'ftPp_Init_MotionStateTable',
        ('ice', 'blizzard', 'string')),
    'kirby': FighterDefinition('kirby', 4, 4, 'Kb', 'Kirby', ('Nr',),
        'src/melee/ft/kinds/ftKirby/ftkirby.c', 'ftKb_Init_MotionStateTable',
        ('cutter-beam', 'hammer', 'ability-star', 'capture-star')),
    'samus': FighterDefinition('samus', 16, 13, 'Ss', 'Samus', ('Nr',),
        'src/melee/ft/kinds/ftSamus/ftsamus.c', 'ftSs_Init_MotionStateTable',
        ('bomb', 'charge-shot', 'missile', 'grapple-beam')),
    'zelda': FighterDefinition('zelda', 18, 19, 'Zd', 'Zelda', ('Nr',),
        'src/melee/ft/kinds/ftZelda/ftzelda.c', 'ftZd_Init_MotionStateTable',
        ('din-fire', 'din-fire-explode')),
    'link': FighterDefinition('link', 6, 6, 'Lk', 'Link', ('Nr',),
        'src/melee/ft/kinds/ftLink/ftlink.c', 'ftLk_Init_MotionStateTable',
        ('bomb', 'boomerang', 'hookshot', 'arrow', 'bow')),
    'young-link': FighterDefinition('young-link', 21, 20, 'Cl', 'Clink', ('Nr',),
        'src/melee/ft/kinds/ftCLink/ftclink.c', 'ftCl_Init_MotionStateTable',
        ('bomb', 'boomerang', 'hookshot', 'arrow', 'bow', 'milk')),
    'jigglypuff': FighterDefinition('jigglypuff', 15, 15, 'Pr', 'Purin', ('Nr',),
        'src/melee/ft/kinds/ftPurin/ftpurin.c', 'ftPr_Init_MotionStateTable', ()),
    'mewtwo': FighterDefinition('mewtwo', 10, 16, 'Mt', 'Mewtwo', ('Nr',),
        'src/melee/ft/kinds/ftMewtwo/ftmewtwo.c', 'ftMt_Init_MotionStateTable',
        ('disable', 'shadow-ball')),
    'game-and-watch': FighterDefinition('game-and-watch', 3, 24, 'Gw', 'Gamewatch', ('Nr',),
        'src/melee/ft/kinds/ftGameWatch/ftgamewatch.c', 'ftGw_Init_MotionStateTable',
        ('greenhouse', 'manhole', 'fire', 'parachute', 'turtle', 'breath', 'judge', 'panic',
         'chef', 'rescue')),
    'marth': FighterDefinition('marth', 9, 18, 'Ms', 'Mars', ('Nr',),
        'src/melee/ft/kinds/ftMars/ftmars.c', 'ftMs_Init_MotionStateTable', ()),
    'roy': FighterDefinition('roy', 23, 26, 'Fe', 'Emblem', ('Nr',),
        'src/melee/ft/kinds/ftEmblem/ftemblem.c', 'ftFe_Init_MotionStateTable', ()),
    # Selected as Zelda with A held through stage load (HELD_A_FORMS):
    # her selection is the character kind fn_8016D8AC (gmvs.c) swaps in.
    'sheik': FighterDefinition('sheik', 19, 7, 'Sk', 'Seak', ('Nr',),
        'src/melee/ft/kinds/ftSeak/ftseak.c', 'ftSk_Init_MotionStateTable',
        ('needle-thrown', 'needle-held', 'vanish', 'chain')),
    'male-wireframe': FighterDefinition('male-wireframe', 0x1B, 0x1D, 'Bo', 'Boy', ('Nr',),
        'src/melee/ft/kinds/ftZakoBoy/ftboy.c', None, ()),
    'female-wireframe': FighterDefinition('female-wireframe', 0x1C, 0x1E, 'Gl', 'Girl', ('Nr',),
        'src/melee/ft/kinds/ftZakoGirl/ftgirl.c', None, ()),
    'giga-bowser': FighterDefinition('giga-bowser', 0x1D, 0x1F, 'Gk', 'Gkoopa', ('Nr',),
        'src/melee/ft/kinds/ftGigaKoopa/ftgkoopa.c', 'ftGk_Init_MotionStateTable', ('flame',)),
}
# Fighters created only as another fighter's sub-fighter: Player_80031AD0
# creates the second kind of a selection's ftMapping_list row (player.c) asleep
# beside the main fighter (Fighter_Create -> ftCo_800BFD04), and that creation
# runs Fighter_Spawn, which draws shared RNG. A sub-fighter's FIGHTER_RUNTIME
# row loads the static data creation reads. `selection` is its own character
# kind. Zelda and Sheik are each other's sub-fighters and both are selectable,
# so none is registered here.
SUB_FIGHTERS = {}
# Every kind the native build loads: the registered fighters and their sub-fighters.
LOADED_FIGHTERS = {**FIGHTERS, **SUB_FIGHTERS}


@dataclass(frozen=True)
class ArticleDefinition:
    """One fighter article: its slot in the fighter's article table, the item
    kind original OnLoad registers it under, and the native module handling it.

    `observe` is what item observations emit: 'full' hit/hurt capsules,
    'states' hitbox states only (no retained capsule oracle), or 'states-no-hurt'.
    A None converter keeps the raw archive pointer; None hooks mean unsupported.
    The 'generic' converter decodes the original Article structs
    (article_generic.c); pair it with the native_generic_* hooks.
    `item_source` is the original item unit, and `item_label` names its
    it_3F2F.c logic-table row.
    """
    name: str
    slot: int
    item_kind: str
    item_source: str | None
    item_label: str | None
    converter: str | None
    spawn: str | None
    animation: str | None
    observe: str | None


@dataclass(frozen=True)
class FighterRuntime:
    """Native data for a registered fighter; not part of the setup descriptor.

    build_setup.py generates the per-kind C tables from it, so shared native
    code dispatches by kind instead of naming fighters.
    """
    # The special-attribute struct is derived from the kind's original
    # ftKindCalcIndiviParamTable callback (attribute_layout.py).
    headers: tuple[str, ...]
    # Original fighter code: units compiled whole (whole_units.py) and
    # functions extracted from units that are not (build_tick.py).
    units: tuple[str, ...]
    extractions: tuple[tuple[str, tuple[str, ...]], ...]
    init_helpers: tuple[tuple[str, tuple[str, ...]], ...]
    # A kind without a fighter effect bank (ftData_UnkBytePerCharacter -1)
    # has None archive, section and table.
    effect_archive: str | None
    effect_section: str | None
    effect_bank: int
    effect_table: str | None
    integrated_stage_package: bool
    # Native article modules (converters, spawn and animation validators),
    # and 'module:function' source-closure builders build_tick.py runs.
    modules: tuple[str, ...]
    builders: tuple[str, ...]
    article_slots: int
    articles: tuple[ArticleDefinition, ...]
    # The SUB_FIGHTERS key Player_80031AD0 creates beside this fighter.
    sub_fighter: str | None = None
    # Article-table slots that hold a bare HSD_Joint tree instead of an
    # Article; the native converts them to host joints (article_generic.c).
    joint_slots: tuple[int, ...] = ()


def wireframe_runtime(fighter, headers):
    hooks = tuple(f'ft{fighter.code}_Init_{name}' for name in
                  ('OnItemPickup', 'OnItemInvisible', 'OnItemVisible', 'OnItemDrop'))
    return FighterRuntime(headers, (), ((fighter.source, hooks),), (),
                          None, None, -1, None, True, (), (), 0, ())


# ftfox.c functions Fox's Blaster (ftfoxspecialn.c) calls for both Fox and Falco.
FOX_BLASTER_HOOKS = ('ftFx_Init_800E5534', 'ftFx_Init_800E5588')
# ItemLink chain helpers in Link's hookshot unit that Ness's Yo-Yo string, the
# Ice Climbers' belay string (and Sheik's chain) call; a closed set within the
# unit. Link's hookshot article compiles the unit whole, which supplies them,
# so the build drops these extractions (build_tick.py); they record what each
# article needs from the unit.
ITEM_LINK_HELPERS = ('src/melee/it/kinds/itlinkhookshot.c',
                     ('it_802A2474', 'it_802A24A0', 'it_802A24D0', 'it_802A3C98', 'it_802A3D90',
                      'it_802A42F4', 'it_802A43B8', 'it_802A43EC', 'it_802A4420', 'it_802A6DC8'))
# The same unit's helpers Samus's Grapple Beam (itsamusgrapple.c) adds: owner
# scale, moving-floor anchoring and the chain's segment matrices.
GRAPPLE_LINK_HELPERS = (ITEM_LINK_HELPERS[0],
                        ITEM_LINK_HELPERS[1] + ('it_802A2428', 'it_802A4454', 'it_802A6F80', 'it_802A7168'))

# ftmars.c's Dancing Blade/Shield Breaker charge callbacks: ftmarsspecialn.c
# installs them for Marth and Roy alike, and their effect choice is by kind.
MARS_SPECIALN_HOOKS = ('ftMs_SpecialN_801365A8', 'ftMs_SpecialN_8013666C', 'ftMs_SpecialN_80136730')

FIGHTER_RUNTIME = {
    'male-wireframe': wireframe_runtime(FIGHTERS['male-wireframe'],
        ('melee/ft/kinds/ftZakoBoy/ftboy.h', 'melee/ft/kinds/ftZakoBoy/types.h')),
    'female-wireframe': wireframe_runtime(FIGHTERS['female-wireframe'],
        ('melee/ft/kinds/ftZakoGirl/ftgirl.h',)),
    'pichu': FighterRuntime(
        ('melee/ft/kinds/ftPikachu/ftpikachu.h', 'melee/ft/kinds/ftPikachu/types.h',
         'melee/ft/kinds/ftPichu/ftpichu.h', 'melee/ft/kinds/ftPichu/types.h'),
        # Pikachu's specials, shared by Pichu.
        tuple(f'src/melee/ft/kinds/ftPikachu/ftpikachuspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftpichu.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks.
        (('src/melee/ft/kinds/ftPichu/ftpichu.c',
          ('ftPc_Init_OnItemPickup', 'ftPc_Init_OnItemInvisible', 'ftPc_Init_OnItemVisible',
           'ftPc_Init_OnItemDrop', 'ftPc_Init_OnKnockbackEnter', 'ftPc_Init_OnKnockbackExit')),),
        (('src/melee/ft/kinds/ftPikachu/ftpikachu.c',
          ('ftPk_Init_OnLoadForPichu', 'ftPk_Init_LoadSpecialAttrs')),),
        # Pichu's retained startup package predates the integrated stage
        # section; the retained Pichu tests pin its bytes.
        'EfPkData.dat', 'BTTFXPK1', 7, 'effPikachuDataTable', False,
        (), ('build_thunder:generate_thunder',), 3,
        (ArticleDefinition('thunder', 0, 'It_Kind_Pichu_Thunder',
                           'src/melee/it/kinds/itpikachuthunder.c', 'Pichu thunder',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'states-no-hurt'),
         ArticleDefinition('thunder-jolt-ground', 1, 'It_Kind_Pichu_TJolt_Ground',
                           'src/melee/it/kinds/itpikachutjoltground.c', 'Pichu tjolt ground',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),
         ArticleDefinition('thunder-jolt-air', 2, 'It_Kind_Pichu_TJolt_Air',
                           'src/melee/it/kinds/itpikachutjoltair.c', 'Pichu tjolt air',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'states'))),
    'mario': FighterRuntime(
        ('melee/ft/kinds/ftMario/ftmario.h', 'melee/ft/kinds/ftMario/types.h'),
        tuple(f'src/melee/ft/kinds/ftMario/ftmariospecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftmario.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks.
        (('src/melee/ft/kinds/ftMario/ftmario.c',
          ('ftMr_Init_OnTakeDamage', 'ftMr_Init_OnItemPickup', 'ftMr_Init_OnItemInvisible',
           'ftMr_Init_OnItemVisible', 'ftMr_Init_OnItemDrop', 'ftMr_Init_OnKnockbackEnter',
           'ftMr_Init_OnKnockbackExit')),),
        (), 'EfMrData.dat', 'BTTFXMR1', 1, 'effMarioDataTable', True, (), (), 4,
        (ArticleDefinition('fireball', 0, 'It_Kind_Mario_Fire', 'src/melee/it/kinds/itmariofireball.c', 'Mario fireball',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),
         ArticleDefinition('cape', 2, 'It_Kind_Mario_Cape', 'src/melee/it/kinds/itmariocape.c', 'Mario cape',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'))),
    'pikachu': FighterRuntime(
        ('melee/ft/kinds/ftPikachu/ftpikachu.h', 'melee/ft/kinds/ftPikachu/types.h'),
        tuple(f'src/melee/ft/kinds/ftPikachu/ftpikachuspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftpikachu.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks.
        (('src/melee/ft/kinds/ftPikachu/ftpikachu.c',
          ('ftPk_Init_OnItemPickup', 'ftPk_Init_OnItemInvisible', 'ftPk_Init_OnItemVisible',
           'ftPk_Init_OnItemDrop', 'ftPk_Init_UnkMotionStates1', 'ftPk_Init_UnkMotionStates2',
           'ftPk_Init_OnKnockbackEnter', 'ftPk_Init_OnKnockbackExit')),),
        # Pikachu and Pichu share the Pikachu effect bank (efAsync_DatEntries).
        (), 'EfPkData.dat', 'BTTFXPK1', 7, 'effPikachuDataTable', True,
        (), ('build_thunder:generate_thunder',), 3,
        (ArticleDefinition('thunder', 0, 'It_Kind_Pikachu_Thunder',
                           'src/melee/it/kinds/itpikachuthunder.c', 'Pikachu thunder',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'states-no-hurt'),
         ArticleDefinition('thunder-jolt-ground', 1, 'It_Kind_Pikachu_TJolt_Ground',
                           'src/melee/it/kinds/itpikachutjoltground.c', 'Pikachu tjolt ground',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),
         ArticleDefinition('thunder-jolt-air', 2, 'It_Kind_Pikachu_TJolt_Air',
                           'src/melee/it/kinds/itpikachutjoltair.c', 'Pikachu tjolt air',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'states'))),
    'dr-mario': FighterRuntime(
        ('melee/ft/kinds/ftMario/ftmario.h', 'melee/ft/kinds/ftMario/types.h',
         'melee/ft/kinds/ftDrMario/ftdrmario.h', 'melee/ft/kinds/ftDrMario/types.h'),
        # Mario's specials, shared by Dr. Mario. His taunt unit is out of scope
        # (native-plan.md#scope).
        tuple(f'src/melee/ft/kinds/ftMario/ftmariospecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftdrmario.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the Megavitamin helpers the whole pill unit references.
        (('src/melee/ft/kinds/ftDrMario/ftdrmario.c',
          ('ftDr_Init_OnItemPickup', 'ftDr_Init_OnItemInvisible', 'ftDr_Init_OnItemVisible',
           'ftDr_Init_OnItemDrop', 'ftDr_Init_OnKnockbackEnter', 'ftDr_Init_OnKnockbackExit',
           'ftDr_Init_80149844', 'ftDr_Init_801498A0', 'ftDr_Init_801498EC')),),
        (('src/melee/ft/kinds/ftMario/ftmario.c',
          ('ftMr_Init_OnLoadForDrMario', 'ftMr_Init_LoadSpecialAttrs')),),
        # Mario and Dr. Mario share the Mario effect bank (efAsync_DatEntries).
        'EfMrData.dat', 'BTTFXMR1', 1, 'effMarioDataTable', True, (), (), 4,
        (ArticleDefinition('megavitamin', 1, 'It_Kind_DrMario_Vitamin',
                           'src/melee/it/kinds/itdrmariopill.c', 'Dr Mario pill',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),
         ArticleDefinition('sheet', 3, 'It_Kind_DrMario_Sheet', 'src/melee/it/kinds/itmariocape.c', 'Dr Mario cape',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'))),
    'fox': FighterRuntime(
        ('melee/ft/kinds/ftFox/ftfox.h', 'melee/ft/kinds/ftFox/types.h'),
        # His specials. The Arwing taunt (ftfoxappeals.c) is out of scope
        # (native-plan.md#scope); build_skeleton.TAUNT_INPUTS keeps its input check.
        tuple(f'src/melee/ft/kinds/ftFox/ftfoxspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftfox.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the Blaster helpers.
        (('src/melee/ft/kinds/ftFox/ftfox.c',
          ('ftFx_Init_OnItemPickup', 'ftFx_Init_OnItemInvisible', 'ftFx_Init_OnItemVisible',
           'ftFx_Init_OnItemDrop', 'ftFx_Init_OnKnockbackEnter', 'ftFx_Init_OnKnockbackExit',
           *FOX_BLASTER_HOOKS)),),
        (), 'EfFxData.dat', 'BTTFXFX1', 3, 'effFoxDataTable', True, (), (), 4,
        # The laser and blaster kinds come from the special attributes
        # (ftFx_Init_OnLoad's x1C and x20).
        (ArticleDefinition('laser', 0, 'It_Kind_Fox_Laser', 'src/melee/it/kinds/itfoxlaser.c', 'Fox laser',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),
         ArticleDefinition('blaster', 1, 'It_Kind_Fox_Blaster', 'src/melee/it/kinds/itfoxblaster.c', 'Fox blaster',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),
         ArticleDefinition('illusion', 2, 'It_Kind_Fox_Illusion', 'src/melee/it/kinds/itfoxillusion.c',
                           'Fox illusion',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'))),
    'falco': FighterRuntime(
        ('melee/ft/kinds/ftFox/ftfox.h', 'melee/ft/kinds/ftFox/types.h',
         'melee/ft/kinds/ftFalco/ftfalco.h'),
        # Fox's specials, shared by Falco. The Arwing taunt is out of scope
        # (native-plan.md#scope); build_skeleton.TAUNT_INPUTS keeps its input check.
        tuple(f'src/melee/ft/kinds/ftFox/ftfoxspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftfalco.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks.
        (('src/melee/ft/kinds/ftFalco/ftfalco.c',
          ('ftFc_Init_OnItemPickup', 'ftFc_Init_OnItemInvisible', 'ftFc_Init_OnItemVisible',
           'ftFc_Init_OnItemDrop', 'ftFc_Init_OnKnockbackEnter', 'ftFc_Init_OnKnockbackExit')),
         # The Blaster's held-gun check and the damage callback it installs.
         ('src/melee/ft/kinds/ftFox/ftfox.c', FOX_BLASTER_HOOKS)),
        (('src/melee/ft/kinds/ftFox/ftfox.c',
          ('ftFx_Init_OnLoadForFalco', 'ftFx_Init_LoadSpecialAttrs')),),
        # Fox and Falco share the Fox effect bank (efAsync_DatEntries).
        'EfFxData.dat', 'BTTFXFX1', 3, 'effFoxDataTable', True, (), (), 4,
        # The laser and blaster kinds come from the special attributes
        # (ftFc_Init_OnLoad's sa2[7] and sa2[8]).
        (ArticleDefinition('laser', 0, 'It_Kind_Falco_Laser', 'src/melee/it/kinds/itfoxlaser.c', 'Falco laser',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),
         ArticleDefinition('blaster', 1, 'It_Kind_Falco_Blaster', 'src/melee/it/kinds/itfoxblaster.c', 'Falco blaster',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),
         ArticleDefinition('phantasm', 3, 'It_Kind_Falco_Phantasm', 'src/melee/it/kinds/itfoxillusion.c',
                           'Falco phantasm',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'))),
    'luigi': FighterRuntime(
        ('melee/ft/kinds/ftLuigi/ftluigi.h', 'melee/ft/kinds/ftLuigi/types.h'),
        tuple(f'src/melee/ft/kinds/ftLuigi/ftluigispecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftluigi.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks.
        (('src/melee/ft/kinds/ftLuigi/ftluigi.c',
          ('ftLg_Init_OnItemPickup', 'ftLg_Init_OnItemInvisible', 'ftLg_Init_OnItemVisible',
           'ftLg_Init_OnItemDrop', 'ftLg_Init_OnKnockbackEnter', 'ftLg_Init_OnKnockbackExit')),),
        (), 'EfLgData.dat', 'BTTFXLG1', 18, 'effLuigiDataTable', True, (), (), 1,
        (ArticleDefinition('fireball', 0, 'It_Kind_Luigi_Fire', 'src/melee/it/kinds/itluigifireball.c',
                           'Luigi fireball',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),)),
    'bowser': FighterRuntime(
        ('melee/ft/kinds/ftKoopa/ftkoopa.h', 'melee/ft/kinds/ftKoopa/types.h'),
        tuple(f'src/melee/ft/kinds/ftKoopa/ftkoopaspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftkoopa.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks,
        # the Whirling Fortress damage callback and the Koopa Klaw attribute
        # accessors its side special and ftCo_CaptureKoopa.c call.
        (('src/melee/ft/kinds/ftKoopa/ftkoopa.c',
          ('ftKp_Init_UnkMotionStates3', 'ftKp_Init_80132B38', 'ftKp_Init_OnItemPickup',
           'ftKp_Init_OnItemInvisible', 'ftKp_Init_OnItemVisible', 'ftKp_Init_OnItemDrop',
           'ftKp_Init_OnKnockbackEnter', 'ftKp_Init_OnKnockbackExit',
           *(f'ftKp_SpecialS_80132{address}' for address in
             ('DC0', 'DD0', 'DE0', 'DF0', 'E00', 'E10', 'E20', 'E30')))),),
        (), 'EfKpData.dat', 'BTTFXKP1', 12, 'effKoopaDataTable', True, (), (), 1,
        (ArticleDefinition('flame', 0, 'It_Kind_Koopa_Flame', 'src/melee/it/kinds/itkoopaflame.c',
                           'Bowser flame',
                           'generic', 'native_generic_spawn', 'native_generic_animation', 'full'),)),
    'peach': FighterRuntime(
        ('melee/ft/kinds/ftPeach/ftpeach.h', 'melee/ft/kinds/ftPeach/types.h'),
        tuple(f'src/melee/ft/kinds/ftPeach/ftpeach{name}.c' for name in
              ('attacks4', 'float', 'floatattack', 'floatfall', 'specialn', 'specials', 'specialhi', 'speciallw')),
        # ftpeach.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the death/damage callback a turnip pull installs.
        (('src/melee/ft/kinds/ftPeach/ftpeach.c',
          ('ftPe_Init_OnDeath2', 'ftPe_Init_OnItemPickup', 'ftPe_Init_OnItemInvisible',
           'ftPe_Init_OnItemVisible', 'ftPe_Init_OnItemDrop', 'ftPe_Init_8011B93C',
           'ftPe_Init_OnKnockbackEnter', 'ftPe_Init_OnKnockbackExit')),),
        (), 'EfPeData.dat', 'BTTFXPE1', 15, 'effPeachDataTable', True, (), (), 5,
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for slot, (name, kind, unit, label) in enumerate((
                  ('explode', 'It_Kind_Peach_Explode', 'itpeachexplode', 'Peach explode'),
                  ('turnip', 'It_Kind_Peach_Turnip', 'itpeachturnip', 'Peach turnip'),
                  ('parasol', 'It_Kind_Peach_Parasol', 'itpeachparasol', 'Peach parasol'),
                  ('toad', 'It_Kind_Peach_Toad', 'itpeachtoad', 'Peach toad'),
                  ('toad-spore', 'It_Kind_Peach_ToadSpore', 'itpeachtoadspore', 'Peach toad spore'))))),
    'yoshi': FighterRuntime(
        ('melee/ft/kinds/ftYoshi/ftyoshi.h', 'melee/ft/kinds/ftYoshi/types.h'),
        tuple(f'src/melee/ft/kinds/ftYoshi/ftyoshi{name}.c' for name in
              ('guard', 'specialn', 'specials', 'specialhi', 'speciallw')),
        # ftyoshi.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the shield-egg and egg-roll helpers the units call.
        (('src/melee/ft/kinds/ftYoshi/ftyoshi.c',
          ('ftYs_Unk1_803B75C0', 'ftYs_Init_8012B6E8', 'ftYs_Init_8012B804', 'ftYs_Init_8012B8A4', 'ftYs_Init_8012B918',
           'ftYs_Init_8012BA8C', 'ftYs_Init_8012BAC0', 'ftYs_Init_OnItemPickup',
           'ftYs_Init_OnItemInvisible', 'ftYs_Init_OnItemVisible', 'ftYs_Init_OnItemDrop',
           'ftYs_Init_OnKnockbackEnter', 'ftYs_Init_OnKnockbackExit')),),
        # Slot 3 is the egg model ftCo_YoshiEgg puts on a captured opponent;
        # a solo course has none, so it stays unread.
        (), 'EfYsData.dat', 'BTTFXYS1', 9, 'effYoshiDataTable', True, (), (), 3,
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for slot, (name, kind, unit, label) in enumerate((
                  ('egg-throw', 'It_Kind_Yoshi_EggThrow', 'ityoshieggthrow', 'Yoshi egg throw'),
                  ('star', 'It_Kind_Yoshi_Star', 'ityoshistar', 'Yoshi star'),
                  ('egg-lay', 'It_Kind_Yoshi_EggLay', 'ityoshiegglay', 'Yoshi egg lay'))))),
    'donkey-kong': FighterRuntime(
        ('melee/ft/kinds/ftDonkey/ftdonkey.h', 'melee/ft/kinds/ftDonkey/types.h'),
        tuple(f'src/melee/ft/kinds/ftDonkey/ftdonkey{name}.c' for name in
              ('heavyfall', 'heavyjump', 'heavylanding', 'heavyturn', 'heavywait0', 'heavywait1',
               'heavywalk', 'ms3450', 'specialn', 'specials', 'specialhi', 'speciallw'))
        # The Cargo carry after a forward throw: common units only Donkey Kong's
        # motion table dispatches into.
        + tuple(f'src/melee/ft/kinds/ftCommon/ftCo_Cargo{name}.c' for name in
                ('Fall', 'Jump', 'Kneebend', 'Landing', 'Throw', 'Turn', 'Wait', 'Walk')),
        # ftdonkey.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the damage/death and Hand Slap callbacks its specials install.
        (('src/melee/ft/kinds/ftDonkey/ftdonkey.c',
          ('ftDk_Init_8010D774', 'ftDk_Init_OnItemPickup', 'ftDk_Init_OnItemInvisible',
           'ftDk_Init_OnItemVisible', 'ftDk_Init_OnItemDrop', 'ftDk_Init_UnkMotionStates4',
           'ftDk_Init_OnKnockbackEnter', 'ftDk_Init_OnKnockbackExit', 'ftDk_Init_8010DB3C')),),
        # Donkey Kong has no articles (ftData x48 is null).
        (), 'EfDkData.dat', 'BTTFXDK1', 8, 'effDonkeyDataTable', True, (), (), 0, ()),
    'captain-falcon': FighterRuntime(
        ('melee/ft/kinds/ftCaptain/ftcaptain.h', 'melee/ft/kinds/ftCaptain/types.h'),
        tuple(f'src/melee/ft/kinds/ftCaptain/ftcaptainspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftcaptain.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the damage/death callback Raptor Boost installs.
        (('src/melee/ft/kinds/ftCaptain/ftcaptain.c',
          ('ftCa_Init_800E28C8', 'ftCa_Init_OnItemPickup', 'ftCa_Init_OnItemInvisible',
           'ftCa_Init_OnItemVisible', 'ftCa_Init_OnItemDrop')),),
        # Captain Falcon has no articles (ftData x48 is null).
        (), 'EfCaData.dat', 'BTTFXCA1', 4, 'effCaptainDataTable', True, (), (), 0, ()),
    'ganondorf': FighterRuntime(
        ('melee/ft/kinds/ftCaptain/ftcaptain.h', 'melee/ft/kinds/ftCaptain/types.h',
         'melee/ft/kinds/ftGanon/ftganon.h'),
        # Captain Falcon's specials: Ganondorf's motion table dispatches into
        # them with his own attributes and motion IDs.
        tuple(f'src/melee/ft/kinds/ftCaptain/ftcaptainspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftganon.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the damage/death callback Gerudo Dragon (Captain Falcon's Raptor
        # Boost code) installs.
        (('src/melee/ft/kinds/ftGanon/ftganon.c',
          ('ftGn_Init_OnItemPickup', 'ftGn_Init_OnItemInvisible', 'ftGn_Init_OnItemVisible',
           'ftGn_Init_OnItemDrop', 'ftGn_Init_OnKnockbackEnter', 'ftGn_Init_OnKnockbackExit')),
         ('src/melee/ft/kinds/ftCaptain/ftcaptain.c', ('ftCa_Init_800E28C8',))),
        # His OnLoad and attribute callbacks delegate to Captain Falcon's.
        (('src/melee/ft/kinds/ftCaptain/ftcaptain.c',
          ('ftCa_Init_OnLoadForGanon', 'ftCa_Init_LoadSpecialAttrs')),),
        # Ganondorf has no articles (ftData x48 is null).
        'EfGnData.dat', 'BTTFXGN1', 19, 'effGanonDataTable', True, (), (), 0, ()),
    'ness': FighterRuntime(
        ('melee/ft/kinds/ftNess/ftness.h', 'melee/ft/kinds/ftNess/types.h'),
        # His specials and the Yo-Yo and bat smashes; ftCo_AttackHi4.c,
        # ftCo_AttackLw4.c and ftCo_AttackS4.c dispatch into the smash units by kind.
        tuple(f'src/melee/ft/kinds/ftNess/ftness{name}.c' for name in
              ('attacks4', 'attackhi4', 'attacklw4', 'specialn', 'specials', 'specialhi', 'speciallw')),
        # ftness.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks,
        # the damage/death callback his article moves install and the PSI
        # Magnet heal accessor.
        (('src/melee/ft/kinds/ftNess/ftness.c',
          ('ftNs_Init_OnDamage', 'ftNs_Init_OnAbsorb', 'ftNs_Init_GetAbsorbHeal',
           'ftNs_Init_OnItemPickup', 'ftNs_Init_OnItemInvisible', 'ftNs_Init_OnItemVisible',
           'ftNs_Init_OnItemDrop', 'ftNs_Init_OnKnockbackEnter', 'ftNs_Init_OnKnockbackExit')),
         ITEM_LINK_HELPERS),
        (), 'EfNsData.dat', 'BTTFXNS1', 10, 'effNessDataTable', True, (), (), 11,
        # Slots and kinds from ftNs_Init_OnLoad; the four PK Thunder trail
        # kinds share one item unit.
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('pk-fire', 0, 'It_Kind_Ness_PKFire', 'itnesspkfire', 'Ness PK fire'),
                  ('pk-fire-pillar', 1, 'It_Kind_Ness_PKFire_Flame', 'itnesspkfirepillar',
                   'Ness PK fire pillar'),
                  ('pk-flash', 2, 'It_Kind_Ness_PKFlush', 'itnesspkflash', 'Ness PK flash'),
                  ('pk-thunder', 3, 'It_Kind_Ness_PKThunder', 'itnesspkthunderball',
                   'Ness PK thunder ball'),
                  *((f'pk-thunder-trail-{n}', 3 + n, f'It_Kind_Ness_PKThunder{n}', 'itnesspkthundertrail',
                     f'Ness PK thunder trail {n}') for n in range(1, 5)),
                  ('pk-flash-explode', 8, 'It_Kind_Ness_PKFlush_Explode', 'itnesspkflashexplode',
                   'Ness PK flush explode'),
                  ('bat', 9, 'It_Kind_Ness_Bat', 'itnessbat', 'Ness bat'),
                  ('yoyo', 10, 'It_Kind_Ness_Yoyo', 'itnessyoyo', 'Ness yo-yo')))),
    'ice-climbers': FighterRuntime(
        ('melee/ft/kinds/ftPopo/ftpopo.h', 'melee/ft/kinds/ftPopo/types.h',
         'melee/ft/kinds/ftNana/ftnana.h'),
        # Popo alone: Target Test's setup selects ChKind_Popo, which spawns no
        # Nana (gm_801B6428, gmmultiman.c). His specials, and the ftNana units that define
        # the partner variants of his motion table's side and up specials.
        tuple(f'src/melee/ft/kinds/ftPopo/ftpopospecial{name}.c' for name in ('n', 's', 'hi', 'lw'))
        + ('src/melee/ft/kinds/ftNana/ftnanaspecialhi.c', 'src/melee/ft/kinds/ftNana/ftnanaspecials.c'),
        # ftpopo.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the damage/death callbacks Belay and Squall Hammer install.
        (('src/melee/ft/kinds/ftPopo/ftpopo.c',
          ('ftPp_Init_OnItemPickup', 'ftPp_Init_OnItemInvisible', 'ftPp_Init_OnItemVisible',
           'ftPp_Init_OnItemDrop', 'ftPp_Init_OnKnockbackEnter', 'ftPp_Init_OnKnockbackExit',
           'ftPp_Init_8011F16C', 'ftPp_Init_8011F190', 'ftPp_Init_8011F060')),
         # Partner checks Popo's specials make and the damage/death callback
         # the partner Squall Hammer installs; with no Nana they are not reached.
         ('src/melee/ft/kinds/ftNana/ftnana.c',
          ('ftNn_Init_8012300C', 'ftNn_Init_8012309C', 'ftNn_Init_80122FAC')),
         ITEM_LINK_HELPERS),
        (), 'EfIcData.dat', 'BTTFXIC1', 14, 'effIceclimberDataTable', True, (), (), 3,
        # Slots and kinds from ftPp_Init_OnLoad.
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('ice', 0, 'It_Kind_IceClimber_Ice', 'itclimbersice', 'Ice Climbers ice'),
                  ('blizzard', 1, 'It_Kind_IceClimber_Blizzard', 'itclimbersblizzard',
                   'Ice Climbers blizzard'),
                  ('string', 2, 'It_Kind_IceClimber_GumStrings', 'itclimbersstring',
                   'Ice Climbers string (belay)')))),
    'kirby': FighterRuntime(
        ('melee/ft/kinds/ftKirby/ftkirby.h', 'melee/ft/kinds/ftKirby/types.h'),
        # His own moveset and Inhale's capture helpers (itkirby_2F23.c). The copy
        # abilities (ftkirbyspecial<fighter>.c) and the swallowed-victim units
        # (ftkirbyyoshiegg.c, ftkirbycaptureyoshi.c) are entered only after
        # Inhale captures a fighter, which a solo course has none of; their
        # entries stay traps.
        tuple(f'src/melee/ft/kinds/ftKirby/ftkirby{name}.c' for name in
              ('attackdash', 'specialn', 'specials', 'specialhi', 'speciallw'))
        + ('src/melee/it/kinds/itkirby_2F23.c',),
        # ftkirby.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build, and ftKb_SpecialN_800F1D24 and
        # ftKb_SpecialN_800F1F1C by the shared ground collision build. These are
        # the rest of the unit: his kind hooks, the Inhale entries and copy-hat
        # bookkeeping. Left out are the CSS/demo callbacks
        # (ftKb_Init_UnkDemoCallbacks0, ftKb_Init_GetMotionFileString,
        # ftKb_SpecialN_800EEC34) and the hat draw and model-visibility
        # callbacks (ftKb_UnkMtxFunc0, ftKb_UnkIntBoolFunc0), which are display-only.
        # Its file-scope copy tables come first, with the type they use.
        (('src/melee/ft/kinds/ftKirby/ftkirby.c',
          ('ftKirby_CostumeArchive', 'ft_80459B88', 'ftKb_Init_803C9CC8', 'ftKb_Init_803C9DD0',
           'ftKb_Init_803C9E54', 'ftKb_Init_803C9ED8', 'ftKb_Init_803C9F08', 'ftKb_Init_803C9F38',
           'ftKb_Init_803C9F68', 'ftKb_Init_803C9F98', 'ftKb_Init_803C9FC8',
           'ftKb_Init_800EE528', 'ftKb_Init_800EE74C', 'ftKb_Init_800EE7B8',
           'ftKb_Init_UnkMotionStates4', 'ftKb_Init_OnItemPickup', 'ftKb_Init_OnItemInvisible',
           'ftKb_Init_OnItemVisible', 'ftKb_Init_OnItemDrop', 'ftKb_Init_800EEB00',
           'ftKb_Init_800EEB1C', 'ftKb_Init_OnKnockbackEnter', 'ftKb_Init_OnKnockbackExit',
           'ftKb_SpecialN_800EED50', 'ftKb_Init_UnkMotionStates5', 'ftKb_SpecialN_800EEEC4',
           'ftKb_Init_UnkMotionStates6', 'ftKb_SpecialN_800EF040', 'ftKb_SpecialN_insert_joint_refs',
           'ftKb_SpecialN_800EF0E4_find_bone', 'ftKb_SpecialN_800EF0E4_finish',
           'ftKb_SpecialN_800EF0E4', 'ftKb_SpecialN_800EF35C', 'ftKb_SpecialN_800EF438',
           'ftKb_RemoveHatParts', 'ftKb_SpecialN_800EF69C', 'ftKb_Init_UnkCallbackPairs0_0',
           'ftKb_Init_UnkCallbackPairs0_1', 'ftKb_SpecialN_800EFA40',
           'ftKb_SpecialN_800EFAF0_inline', 'ftKb_SpecialN_800EFAF0', 'ftKb_LoadHat',
           'ftKb_SpecialN_800EFB4C', 'ftKb_SpecialN_800EFBFC', 'ftKb_SpecialN_800EFC58',
           'ftKb_SpecialN_800EFD08', 'ftKb_SpecialN_800EFD64', 'ftKb_SpecialN_800EFE1C',
           'ftKb_SpecialN_800EFE80', 'ftKb_SpecialN_800EFF38', 'ftKb_SpecialN_800EFF9C',
           'ftKb_SpecialN_800F0054', 'ftKb_SpecialN_800F00B8', 'ftKb_SpecialN_800F0168',
           'ftKb_SpecialN_800F01C4', 'ftKb_SpecialN_800F0274', 'ftKb_SpecialN_800F02D0',
           'ftKb_SpecialN_800F0380', 'ftKb_SpecialN_800F03DC', 'ftKb_SpecialN_800F0494',
           'ftKb_SpecialN_800F04F8', 'ftKb_SpecialN_800F05A8', 'ftKb_SpecialN_800F0604',
           'ftKb_SpecialN_800F06B4', 'ftKb_SpecialN_800F0710', 'ftKb_SpecialN_800F07C0',
           'ftKb_SpecialN_800F081C', 'ftKb_SpecialN_800F08D4', 'ftKb_SpecialN_800F0938',
           'ftKb_SpecialN_800F09F0', 'ftKb_SpecialN_800F0A54', 'ftKb_SpecialN_800F0B0C',
           'ftKb_SpecialN_800F0B70', 'ftKb_SpecialN_800F0C20', 'ftKb_SpecialN_800F0C7C',
           'ftKb_SpecialN_800F0D34', 'ftKb_SpecialN_800F0D98', 'ftKb_SpecialN_800F0E48',
           'ftKb_SpecialN_800F0EA4', 'ftKb_SpecialN_800F0F5C', 'ftKb_LoadHatParts',
           'ftKb_SpecialN_800F0FC0', 'ftKb_SpecialN_800F10A4', 'ftKb_SpecialN_800F10D4',
           'ftKb_SpecialN_800F11AC', 'ftKb_SpecialN_800F11F0', 'ftKb_SpecialN_800F12C8',
           'ftKb_SpecialN_800F130C', 'ftKb_SpecialN_800F13F0', 'ftKb_SpecialN_800F1420',
           'ftKb_SpecialN_800F14B4', 'ftKb_SpecialN_800F15D8', 'ftKb_SpecialN_Enter',
           'ftKb_SpecialAirN_Enter', 'ftKb_SpecialN_800F16D0', 'ftKb_SpecialN_800F190C',
           'ftKb_SpecialN_800F19AC', 'ftKb_SpecialN_800F1A8C', 'ftKb_Init_UnkMotionStates3',
           'ftKb_SpecialN_800F1BAC', 'fn_800F1CA0', 'ftKb_SpecialN_800F1CD8',
           'ftKb_SpecialN_800F1DAC')),
         # The copy-hat archive names and costumes ftkirby.c loads hats from;
         # the shared build emits the unit's strings and default costume table.
         ('src/melee/ft/kinds/ftKirby/ftkirbydata.c',
          ('ftKb_Init_803CA9D0', 'ftKb_Init_803CACB0', 'ftKb_Init_803CAED0', 'ftKb_Init_803CB0F0',
           'ftKb_Init_803CB310', 'ftKb_Init_803CB3A0', 'ftKb_Init_803CB3E8', 'ftKb_Init_803CB46C'))),
        (), 'EfKbData.dat', 'BTTFXKB1', 5, 'effKirbyDataTable', True, (), (), 4,
        # Slots and kinds from ftKb_Init_OnLoad. The ability-loss star
        # (ftKb_SpecialN_800F5D04) needs a copy ability and the capture star
        # (it_802F295C) an inhaled fighter; their logic rows carry no label, so
        # they are named by state table. Slot 4 (ftKb_SpecialN_800F5898) is the
        # accessory a fighter Kirby spits out wears.
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('cutter-beam', 0, 'It_Kind_Kirby_CBeam', 'itkirbycutterbeam', 'Kirby cutter beam'),
                  ('hammer', 1, 'It_Kind_Kirby_Hammer', 'itkirbyhammer', 'Kirby hammer'),
                  ('ability-star', 2, 'It_Kind_Unk1', 'it_2ADA', 'it_803F6C88'),
                  ('capture-star', 3, 'It_Kind_Unk2', 'it_2F28', 'it_803F9470')))),
    'samus': FighterRuntime(
        ('melee/ft/kinds/ftSamus/ftsamus.h', 'melee/ft/kinds/ftSamus/types.h'),
        tuple(f'src/melee/ft/kinds/ftSamus/ftsamus{name}.c' for name in
              ('specialn', 'specials', 'specialhi', 'speciallw0', 'speciallw1')),
        # ftsamus.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks,
        # the damage/death callback the charge shot and missiles install, and the
        # grab's grapple-beam accessory that ftCo_Throw.c creates by kind.
        (('src/melee/ft/kinds/ftSamus/ftsamus.c',
          ('ftSs_Init_80128428', 'ftSs_Init_OnItemPickup', 'ftSs_Init_OnItemInvisible',
           'ftSs_Init_OnItemVisible', 'ftSs_Init_OnItemDrop', 'ftSs_Init_UnkMotionStates4',
           'ftSs_Init_80128770', 'ftSs_Init_CreateThrowGrappleBeam')),
         GRAPPLE_LINK_HELPERS),
        (), 'EfSsData.dat', 'BTTFXSS1', 2, 'effSamusDataTable', True, (), (), 4,
        # Slots and kinds from ftSs_Init_OnLoad; slot 4 is the grab's beam
        # accessory, not an item.
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('bomb', 0, 'It_Kind_Samus_Bomb', 'itsamusbomb', 'Samus bomb'),
                  ('charge-shot', 1, 'It_Kind_Samus_Charge', 'itsamuschargeshot', 'Samus charge shot'),
                  ('missile', 2, 'It_Kind_Samus_Missile', 'itsamusmissile', 'Samus missile'),
                  ('grapple-beam', 3, 'It_Kind_Samus_GBeam', 'itsamusgrapple', 'Samus grapple beam')))),
    'zelda': FighterRuntime(
        ('melee/ft/kinds/ftZelda/ftzelda.h', 'melee/ft/kinds/ftZelda/types.h'),
        tuple(f'src/melee/ft/kinds/ftZelda/ftzeldaspecial{name}.c' for name in ('n', 's', 'hi')),
        # ftzelda.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the damage/death callback Din's Fire installs.
        # Transformation to Sheik is out of scope (native-plan.md#scope): of the
        # down-special unit only the Din's Fire owner helpers are extracted, so
        # ftZd_SpecialLw_Enter and ftZd_SpecialAirLw_Enter stay explicit traps.
        (('src/melee/ft/kinds/ftZelda/ftzelda.c',
          ('ftZd_Init_801393AC', 'ftZd_Init_OnItemPickup', 'ftZd_Init_OnItemInvisible',
           'ftZd_Init_OnItemVisible', 'ftZd_Init_OnItemDrop', 'ftZd_Init_OnKnockbackEnter',
           'ftZd_Init_OnKnockbackExit')),
         ('src/melee/ft/kinds/ftZelda/ftzeldaspeciallw.c',
          ('ftZd_SpecialLw_8013B540', 'ftZd_SpecialLw_8013B574', 'ftZd_SpecialLw_8013B5C4',
           'ftZd_SpecialLw_8013B5EC'))),
        (), 'EfZdData.dat', 'BTTFXZD1', 17, 'effZeldaDataTable', True, (), (), 2,
        # Slots and kinds from ftZd_Init_OnLoad.
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('din-fire', 0, 'It_Kind_Zelda_DinFire', 'itzeldadinfire', 'Zelda din fire'),
                  ('din-fire-explode', 1, 'It_Kind_Zelda_DinFire_Explode', 'itzeldadinfireexplode',
                   'Zelda din fire explode'))),
        sub_fighter='sheik'),
    'link': FighterRuntime(
        ('melee/ft/kinds/ftLink/ftlink.h', 'melee/ft/kinds/ftLink/types.h'),
        tuple(f'src/melee/ft/kinds/ftLink/ftlink{name}.c' for name in
              ('attackair', 'specialn', 'specials', 'specialhi', 'speciallw')),
        # ftlink.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the damage/death callbacks the bow, boomerang and down aerial
        # install. The bow's damage callback ends in Young Link's
        # ftCl_Init_80149268.
        (('src/melee/ft/kinds/ftLink/ftlink.c',
          ('ftLk_Init_BoomerangExists', 'ftLk_800EAF38', 'ftLk_800EAF58',
           'ftLk_Init_OnItemPickupExt', 'ftLk_Init_OnItemInvisible', 'ftLk_Init_OnItemVisible',
           'ftLk_Init_OnItemDropExt', 'ftLk_Init_OnItemPickup', 'ftLk_Init_OnItemDrop',
           'ftLk_Init_OnKnockbackEnter', 'ftLk_Init_OnKnockbackExit', 'ftLk_800EB334')),
         ('src/melee/ft/kinds/ftCLink/ftclink.c', ('ftCl_Init_80149268',))),
        (), 'EfLkData.dat', 'BTTFXLK1', 6, 'effLinkDataTable', True, (), (), 7,
        # Slots from ftLk_Init_OnLoad, which registers each under the item kind
        # its special attributes name (x48, x2C, xBC, xC, x10). Slot 5 is null.
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('bomb', 0, 'It_Kind_Link_Bomb', 'itlinkbomb', 'Link bomb'),
                  ('boomerang', 1, 'It_Kind_Link_Boomerang', 'itlinkboomerang', 'Link boomerang'),
                  ('hookshot', 2, 'It_Kind_Link_HShot', 'itlinkhookshot', 'Link hookshot'),
                  ('arrow', 3, 'It_Kind_Link_Arrow', 'itlinkarrow', 'Link arrow'),
                  ('bow', 4, 'It_Kind_Link_Bow', 'itlinkbow', 'Link bow'))),
        # Slot 6 is the equipment joint OnLoad attaches to his reserved part
        # (ftParts_800753D4 with Fighter_804D6540's row).
        joint_slots=(6,)),
    # Young Link runs Link's specials units and attribute struct; his OnLoad
    # and attribute callbacks delegate to ftlink.c.
    'young-link': FighterRuntime(
        ('melee/ft/kinds/ftCLink/ftclink.h', 'melee/ft/kinds/ftLink/ftlink.h',
         'melee/ft/kinds/ftLink/types.h'),
        tuple(f'src/melee/ft/kinds/ftLink/ftlink{name}.c' for name in
              ('specialn', 'specials', 'specialhi', 'speciallw')),
        # His other kind hooks, the Hylian shield the common Wait and
        # SquatWait entries raise (ftCl_Init_8014919C), and the damage/death
        # callbacks his specials install from ftlink.c.
        (('src/melee/ft/kinds/ftCLink/ftclink.c',
          ('ftCl_Init_OnItemPickupExt', 'ftCl_Init_OnItemInvisible', 'ftCl_Init_OnItemVisible',
           'ftCl_Init_OnItemDropExt', 'ftCl_Init_OnItemPickup', 'ftCl_Init_OnItemDrop',
           'ftCl_Init_OnKnockbackEnter', 'ftCl_Init_OnKnockbackExit', 'ftCl_Init_80149114',
           'ftCl_Init_8014919C', 'ftCl_Init_80149268')),
         ('src/melee/ft/kinds/ftLink/ftlink.c',
          ('ftLk_Init_BoomerangExists', 'ftLk_800EAF38', 'ftLk_800EAF58'))),
        (('src/melee/ft/kinds/ftLink/ftlink.c',
          ('ftLk_Init_OnLoadForCLink', 'ftLk_Init_LoadSpecialAttrs')),),
        'EfLkData.dat', 'BTTFXLK1', 6, 'effLinkDataTable', True, (), (), 7,
        # Slots from ftCl_Init_OnLoad: Link's five under the item kinds his
        # special attributes name, then the milk only his taunt spawns, kept
        # as the raw archive pointer.
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('bomb', 0, 'It_Kind_CLink_Bomb', 'itlinkbomb', 'Young Link bomb'),
                  ('boomerang', 1, 'It_Kind_CLink_Boomerang', 'itlinkboomerang', 'Young Link boomerang'),
                  ('hookshot', 2, 'It_Kind_CLink_HShot', 'itlinkhookshot', 'Young Link hookshot'),
                  ('arrow', 3, 'It_Kind_CLink_Arrow', 'itlinkarrow', 'Young Link arrow'),
                  ('bow', 4, 'It_Kind_CLink_Bow', 'itlinkbow', 'Young Link bow')))
        + (ArticleDefinition('milk', 5, 'It_Kind_CLink_Milk', None, None, None, None, None, None),),
        joint_slots=(6,)),
    'jigglypuff': FighterRuntime(
        ('melee/ft/kinds/ftPurin/ftpurin.h', 'melee/ft/kinds/ftPurin/types.h'),
        tuple(f'src/melee/ft/kinds/ftPurin/ftpurinspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftpurin.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks,
        # the item-attach joint hook, the Sing effect callback, and the
        # Rollout squash scales and collision box. The hat draw and
        # model-visibility callbacks (ftPr_Init_UnkMtxFunc0,
        # ftPr_Init_UnkIntBoolFunc0) are display-only.
        (('src/melee/ft/kinds/ftPurin/ftpurin.c',
          ('ftPr_Init_803D05C8', 'ftPr_Init_803D05D8', 'ftPr_Init_803D0610', 'ftPr_Init_8013C494', 'ftPr_Init_UnkMotionStates6', 'ftPr_Init_OnItemPickup',
           'ftPr_Init_OnItemInvisible', 'ftPr_Init_OnItemVisible', 'ftPr_Init_OnItemDrop',
           'ftPr_Init_OnKnockbackEnter', 'ftPr_Init_OnKnockbackExit', 'ftPr_Init_8013C94C')),),
        # OnLoad's costume hat loader and the tables it reads; the default
        # costume names no hat, so it only clears the hat joint.
        (('src/melee/ft/kinds/ftPurin/ftpurin.c',
          ('ft_8045A1E0', 'ftPr_Init_803D05B4', 'ftPr_Init_8013C360')),),
        'EfPrData.dat', 'BTTFXPR1', 11, 'effPurinDataTable', True, (), (),
        # She has no articles. Slot 0 of her article table is null; slot 1 is
        # the hat model's visibility descriptor, which only a hatted costume
        # reads (ftPr_Init_8013C360), so the native leaves it null.
        1, ()),
    'mewtwo': FighterRuntime(
        ('melee/ft/kinds/ftMewtwo/ftmewtwo.h', 'melee/ft/kinds/ftMewtwo/types.h'),
        tuple(f'src/melee/ft/kinds/ftMewtwo/ftmewtwospecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftmewtwo.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the damage/death callbacks Shadow Ball installs.
        (('src/melee/ft/kinds/ftMewtwo/ftmewtwo.c',
          ('ftMt_Init_OnItemPickup', 'ftMt_Init_OnDeath2', 'ftMt_Init_OnTakeDamage',
           'ftMt_Init_OnItemDrop', 'ftMt_Init_OnItemInvisible', 'ftMt_Init_OnItemVisible',
           'ftMt_Init_UnkMotionStates4', 'ftMt_Init_OnKnockbackEnter',
           'ftMt_Init_OnKnockbackExit')),),
        (), 'EfMtData.dat', 'BTTFXMT1', 13, 'effMewtwoDataTable', True, (), (), 2,
        # Slots and kinds from ftMt_Init_OnLoad.
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('disable', 0, 'It_Kind_Mewtwo_Disable', 'itmewtwodisable', 'Mewtwo disable'),
                  ('shadow-ball', 1, 'It_Kind_Mewtwo_ShadowBall', 'itmewtwoshadowball',
                   'Mewtwo shadow ball')))),
    'game-and-watch': FighterRuntime(
        ('melee/ft/kinds/ftGameWatch/ftgamewatch.h', 'melee/ft/kinds/ftGameWatch/types.h'),
        # His attack units replace the common jab, down tilt, side smash,
        # rapid jab and aerials (the shared Ft_Kind_GameWatch branches).
        tuple(f'src/melee/ft/kinds/ftGameWatch/ftgamewatch{name}.c' for name in
              ('attack11', 'attack100', 'attacklw3', 'attacks4', 'attackair',
               'specialn', 'specials', 'specialhi', 'speciallw')),
        # ftgamewatch.c's motion table, OnLoad, OnDeath and attribute callbacks
        # are extracted by the shared fighter build; these are its other kind
        # hooks, the damage/death callback his article moves install, and the
        # item colour callbacks ftlib.c dispatches to.
        (('src/melee/ft/kinds/ftGameWatch/ftgamewatch.c',
          ('ftGw_Init_OnDamage', 'ftGw_Init_8014A538', 'ftGw_Init_OnItemPickup',
           'ftGw_Init_OnItemInvisible', 'ftGw_Init_OnItemVisible', 'ftGw_Init_OnItemDrop',
           'ftGw_Init_UnkMotionStates4', 'ftGw_Init_8014A7F4', 'ftGw_Init_8014A814',
           'ftGw_Init_OnAbsorb')),),
        # He has no fighter effect bank (ftData_UnkBytePerCharacter is -1), so
        # efAsync_LoadSync returns without loading one.
        (), None, None, -1, None, True, (), (),
        # Slots and kinds from ftGw_Init_OnLoad. Slot 10 is a model OnLoad
        # copies into x5AC.xC[4], which only ftdrawcommon.c reads, so the
        # native table stops before it and leaves it null.
        10,
        tuple(ArticleDefinition(name, slot, f'It_Kind_GameWatch_{kind}',
                                f'src/melee/it/kinds/itgamewatch{name}.c', f'Game & Watch {label}',
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for slot, (name, kind, label) in enumerate((
                  ('greenhouse', 'Greenhouse', 'greenhouse (insecticide spray)'),
                  ('manhole', 'Manhole', 'manhole'),
                  ('fire', 'Fire', 'fire'),
                  ('parachute', 'Parachute', 'parachute'),
                  ('turtle', 'Turtle', 'turtle'),
                  ('breath', 'Breath', 'breath'),
                  ('judge', 'Judge', 'judge'),
                  ('panic', 'Panic', 'panic'),
                  ('chef', 'Chef', 'chef'),
                  ('rescue', 'Rescue', 'rescue'))))),
    'marth': FighterRuntime(
        ('melee/ft/kinds/ftMars/ftmars.h', 'melee/ft/kinds/ftMars/types.h'),
        tuple(f'src/melee/ft/kinds/ftMars/ftmarsspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftmars.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the callbacks Shield Breaker installs.
        (('src/melee/ft/kinds/ftMars/ftmars.c',
          ('ftMs_Init_OnItemPickup', 'ftMs_Init_OnItemInvisible', 'ftMs_Init_OnItemVisible',
           'ftMs_Init_OnItemDrop', 'ftMs_Init_OnKnockbackEnter', 'ftMs_Init_OnKnockbackExit')
          + MARS_SPECIALN_HOOKS),),
        # Marth has no articles (ftData x48 is null).
        (), 'EfMsData.dat', 'BTTFXMS1', 16, 'effMarsDataTable', True, (), (), 0, ()),
    'roy': FighterRuntime(
        ('melee/ft/kinds/ftMars/ftmars.h', 'melee/ft/kinds/ftMars/types.h',
         'melee/ft/kinds/ftEmblem/ftemblem.h'),
        # Marth's specials: Roy's motion table dispatches into them with his
        # own attributes and motion IDs.
        tuple(f'src/melee/ft/kinds/ftMars/ftmarsspecial{name}.c' for name in ('n', 's', 'hi', 'lw')),
        # ftemblem.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the callbacks Marth's Shield Breaker installs.
        (('src/melee/ft/kinds/ftEmblem/ftemblem.c',
          ('ftFe_Init_OnItemPickup', 'ftFe_Init_OnItemInvisible', 'ftFe_Init_OnItemVisible',
           'ftFe_Init_OnItemDrop', 'ftFe_Init_OnKnockbackEnter', 'ftFe_Init_OnKnockbackExit')),
         ('src/melee/ft/kinds/ftMars/ftmars.c', MARS_SPECIALN_HOOKS)),
        # His OnLoad and attribute callbacks delegate to Marth's.
        (('src/melee/ft/kinds/ftMars/ftmars.c',
          ('ftMs_Init_OnLoadForRoy', 'ftMs_Init_LoadSpecialAttrs')),),
        # Roy has no articles (ftData x48 is null).
        'EfFeData.dat', 'BTTFXFE1', 49, 'effEmblemDataTable', True, (), (), 0, ()),
    'sheik': FighterRuntime(
        ('melee/ft/kinds/ftSeak/ftseak.h', 'melee/ft/kinds/ftSeak/types.h'),
        tuple(f'src/melee/ft/kinds/ftSeak/ftseakspecial{name}.c' for name in ('n', 's', 'hi')),
        # ftseak.c's motion table, OnLoad, OnDeath and attribute callbacks are
        # extracted by the shared fighter build; these are its other kind hooks
        # and the damage/death callback her needles and chain install. Her chain
        # tests its tip against the stage with Ness's Yo-Yo check and runs on
        # Link's ItemLink helpers.
        # Transformation to Zelda is out of scope (native-plan.md#scope): the
        # down-special unit holds only the transformation, so its entries stay
        # explicit traps.
        (('src/melee/ft/kinds/ftSeak/ftseak.c',
          ('ftSk_Init_80110198', 'ftSk_Init_UnkMotionStates4', 'ftSk_Init_OnItemPickup',
           'ftSk_Init_OnItemInvisible', 'ftSk_Init_OnItemVisible', 'ftSk_Init_OnItemDrop',
           'ftSk_Init_OnKnockbackEnter', 'ftSk_Init_OnKnockbackExit')),
         ('src/melee/ft/kinds/ftNess/ftnessattackhi4.c', ('ftNs_AttackHi4_YoyoCheckEnvColl',)),
         ITEM_LINK_HELPERS),
        (), 'EfZdData.dat', 'BTTFXZD1', 17, 'effZeldaDataTable', True, (), (), 6,
        # Slots and kinds from ftSk_Init_OnLoad; slots 4 and 5 are the bare
        # joint trees her chain poses her arm with (ftSk_SpecialS_80110610).
        tuple(ArticleDefinition(name, slot, kind, f'src/melee/it/kinds/{unit}.c', label,
                                'generic', 'native_generic_spawn', 'native_generic_animation', 'full')
              for name, slot, kind, unit, label in (
                  ('needle-thrown', 0, 'It_Kind_Seak_NeedleThrow', 'itseakneedlethrown', 'Sheik needle thrown'),
                  ('needle-held', 1, 'It_Kind_Seak_NeedleHeld', 'itseakneedleheld', 'Sheik needle held'),
                  ('vanish', 2, 'It_Kind_Seak_Vanish', 'itseakvanish', 'Sheik vanish'),
                  ('chain', 3, 'It_Kind_Seak_Chain', 'itseakchain', 'Sheik chain'))),
        sub_fighter='zelda', joint_slots=(4, 5)),
}

# Both Koopa kinds dispatch the same special and flame units. Giga's main
# unit supplies his kind hooks and delegates attribute loading to Koopa.
KOOPA_RUNTIME = FIGHTER_RUNTIME['bowser']
FIGHTER_RUNTIME['giga-bowser'] = replace(KOOPA_RUNTIME,
    headers=KOOPA_RUNTIME.headers + ('melee/ft/kinds/ftGigaKoopa/ftgkoopa.h',),
    extractions=KOOPA_RUNTIME.extractions + ((FIGHTERS['giga-bowser'].source,
        tuple('ftGk_Init_' + hook for hook in ('UnkMotionStates3', 'OnItemPickup',
              'OnItemInvisible', 'OnItemVisible', 'OnItemDrop', 'OnKnockbackEnter', 'OnKnockbackExit'))),),
    init_helpers=((FIGHTERS['bowser'].source, ('ftKp_Init_OnLoadForGKoopa', 'ftKp_Init_LoadSpecialAttrs')),))

# The common (ItCo.dat) items in scope. Their Articles come from ItCo.dat's
# common item table and their logic rows from it_3F14.c's it_803F14C4. `slot`
# is unused: common items have no fighter article slot.
# - Course items: Ground_InitTargetStage's Ground_801C42AC creates a
#   stage-fixed It_Kind_Flipper at each joint in slots 0xFC..0x103 a course
#   has (Luigi's, Bowser's, Young Link's, Marth's and Roy's), before any
#   fighter and with no owner.
# - Pulled items: Peach's down special (ftpeachspeciallw.c getVeg) pulls one of
#   these instead of a turnip when HSD_Randi selects its attribute table row;
#   it_802BD4AC spawns it with the fighter as parent and puts it in her hand.
COMMON_ITEMS = (
    ArticleDefinition('flipper', -1, 'It_Kind_Flipper', 'src/melee/it/kinds/itflipper.c', 'Flipper',
                      'generic', 'native_course_item_spawn', 'native_generic_animation', 'full'),
    *(ArticleDefinition(name, -1, kind, f'src/melee/it/kinds/{unit}.c', label,
                        'generic', 'native_pulled_item_spawn', 'native_generic_animation', 'full')
      for name, kind, unit, label in (
          ('bob-omb', 'It_Kind_BombHei', 'itbombhei', 'BombHei'),
          ('mr-saturn', 'It_Kind_Dosei', 'itdosei', 'Dosei'),
          ('beam-sword', 'It_Kind_Sword', 'itsword', 'Sword'))),
)
# Stage-object items: the character-range kind whose Article the item common
# data (ItCo.dat's RandomPokemon entry, ALDYakuAll's states) provides, which a
# course's own map setup spawns through it_802E6AEC (ityaku.c) on a map joint.
# The Ice Climbers' course makes each breakable ice block one; a hit runs the
# course's callback, which hides the joint and so disables its collision.
STAGE_ITEMS = (
    ArticleDefinition('yaku', -1, 'It_PKind_Random', 'src/melee/it/kinds/ityaku.c', 'Pokemon random',
                      None, 'native_stage_item_spawn', 'native_stage_item_animation', 'full'),
)
COURSES = {
    'pichu-targets': CourseDefinition('pichu-targets', 56, 49, 'GrTPc.dat',
        'src/melee/gr/grtpichu.c', 'grTPc_StageData'),
    'mario-targets': CourseDefinition('mario-targets', 40, 33, 'GrTMr.dat',
        'src/melee/gr/grtmario.c', 'grTMr_StageData'),
    'pikachu-targets': CourseDefinition('pikachu-targets', 57, 50, 'GrTPk.dat',
        'src/melee/gr/grtpikachu.c', 'grTPk_StageData'),
    'dr-mario-targets': CourseDefinition('dr-mario-targets', 44, 37, 'GrTDr.dat',
        'src/melee/gr/grtdrmario.c', 'grTDr_StageData'),
    'fox-targets': CourseDefinition('fox-targets', 46, 39, 'GrTFx.dat',
        'src/melee/gr/grtfox.c', 'grTFx_StageData'),
    'falco-targets': CourseDefinition('falco-targets', 45, 38, 'GrTFc.dat',
        'src/melee/gr/grtfalco.c', 'grTFc_StageData'),
    'luigi-targets': CourseDefinition('luigi-targets', 51, 44, 'GrTLg.dat',
        'src/melee/gr/grtluigi.c', 'grTLg_StageData'),
    'bowser-targets': CourseDefinition('bowser-targets', 49, 42, 'GrTKp.dat',
        'src/melee/gr/grtkoopa.c', 'grTKp_StageData'),
    'peach-targets': CourseDefinition('peach-targets', 55, 48, 'GrTPe.dat',
        'src/melee/gr/grtpeach.c', 'grTPe_StageData'),
    'yoshi-targets': CourseDefinition('yoshi-targets', 61, 54, 'GrTYs.dat',
        'src/melee/gr/grtyoshi.c', 'grTYs_StageData'),
    'donkey-kong-targets': CourseDefinition('donkey-kong-targets', 43, 36, 'GrTDk.dat',
        'src/melee/gr/grtdonkey.c', 'grTDk_StageData'),
    'captain-falcon-targets': CourseDefinition('captain-falcon-targets', 41, 34, 'GrTCa.dat',
        'src/melee/gr/grtcaptain.c', 'grTCa_StageData'),
    'ganondorf-targets': CourseDefinition('ganondorf-targets', 65, 58, 'GrTGn.dat',
        'src/melee/gr/grtganon.c', 'grTGn_StageData'),
    'ness-targets': CourseDefinition('ness-targets', 54, 47, 'GrTNs.dat',
        'src/melee/gr/grtness.c', 'grTNs_StageData'),
    'ice-climbers-targets': CourseDefinition('ice-climbers-targets', 47, 40, 'GrTIc.dat',
        'src/melee/gr/grticeclimber.c', 'grTIc_StageData'),
    'kirby-targets': CourseDefinition('kirby-targets', 48, 41, 'GrTKb.dat',
        'src/melee/gr/grtkirby.c', 'grTKb_StageData'),
    'samus-targets': CourseDefinition('samus-targets', 59, 52, 'GrTSs.dat',
        'src/melee/gr/grtsamus.c', 'grTSs_StageData'),
    'zelda-targets': CourseDefinition('zelda-targets', 62, 55, 'GrTZd.dat',
        'src/melee/gr/grtzelda.c', 'grTZd_StageData'),
    'link-targets': CourseDefinition('link-targets', 50, 43, 'GrTLk.dat',
        'src/melee/gr/grtlink.c', 'grTLk_StageData'),
    'young-link-targets': CourseDefinition('young-link-targets', 42, 35, 'GrTCl.dat',
        'src/melee/gr/grtclink.c', 'grTCLink_StageData'),
    'jigglypuff-targets': CourseDefinition('jigglypuff-targets', 58, 51, 'GrTPr.dat',
        'src/melee/gr/grtpurin.c', 'grTPr_StageData'),
    'mewtwo-targets': CourseDefinition('mewtwo-targets', 53, 46, 'GrTMt.dat',
        'src/melee/gr/grtmewtwo.c', 'grTMewtwo_StageData'),
    'game-and-watch-targets': CourseDefinition('game-and-watch-targets', 63, 56, 'GrTGw.dat',
        'src/melee/gr/grtgamewatch.c', 'grTGw_StageData'),
    'marth-targets': CourseDefinition('marth-targets', 52, 45, 'GrTMs.dat',
        'src/melee/gr/grtmars.c', 'grTMs_StageData'),
    'roy-targets': CourseDefinition('roy-targets', 64, 57, 'GrTFe.dat',
        'src/melee/gr/grtemblem.c', 'grTFe_StageData'),
}


@dataclass(frozen=True)
class CaptureSetup:
    """Setup identity of a fighter that has Dolphin references but no native port.

    Capture requests and reference import need only the setup the game is
    expected to load, so unported fighters stay out of FIGHTERS, which also feeds
    the native build tables. Porting a fighter moves its row into FIGHTERS and
    COURSES.
    """
    selection: int
    kind: int
    stage: int
    external_kind: int
    archive: str


# Values come from the fighter-eager-port preflight.
CAPTURE_ONLY = {}


# Fighters whose run is on another selection's course: fn_8016D8AC swaps
# Zelda to Sheik after gm_801B6428 chose the stage from the CSS selection.
SHARED_COURSES = {'sheik': 'zelda-targets'}
# The form a selection becomes when A is held through stage load.
HELD_A_FORMS = {'zelda': 'sheik'}


def course_for(fighter):
    return COURSES.get(SHARED_COURSES.get(fighter, fighter + '-targets'))


def selected_course(character, course=None):
    if course is not None:
        return COURSES[course]
    home = course_for(character)
    if home is None:
        raise ValueError(f'{character} requires an explicit target course')
    return home


def forced_course(character, course):
    """The stage override the capture boot needs for this pairing."""
    chosen = selected_course(character, course)
    return chosen if chosen != course_for(character) else None


def setup_for(character, course=None):
    """The character's setup on `course` (a COURSES name), by default its own."""
    if character in CAPTURE_ONLY:
        if course is not None:
            raise ValueError('capture-only fighters have no mismatch pairings')
        row = CAPTURE_ONLY[character]
        return dict(selection=row.selection, fighter=row.kind,
                    stage=row.stage, costume=0, port=0)
    fighter = FIGHTERS[character]
    course = selected_course(character, course)
    return dict(selection=fighter.selection, fighter=fighter.kind,
                stage=course.stage, costume=0, port=0)


def course_on(stage):
    return next((course for course in COURSES.values() if course.stage == stage), None)


def resolve_setup(setup):
    """Reject unsupported combinations before loading any fighter/course assets."""
    if (type(setup) is not dict or set(setup) != {"selection", "fighter", "stage", "costume", "port"}
            or any(type(value) is not int or value < 0 for value in setup.values())):
        raise ValueError("invalid simulation setup")
    course = course_on(setup['stage'])
    for name, fighter in FIGHTERS.items():
        if course is not None and setup == setup_for(name, course.name):
            return fighter, course
    raise ValueError('unsupported fighter/course/costume/controller setup: ' + str(setup))


def descriptor(setup):
    fighter, course = resolve_setup(setup)
    return dict(schema='btt.setup.v1', setup=dict(setup),
                fighter=asdict(fighter), course=asdict(course))
