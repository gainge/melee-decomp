#!/usr/bin/env python3
"""Native-only moveset smoke for registered fighters, before any reference.

Runs a fixed family of input branches (every special on the ground and in the
air, jab, tilts, smashes with charge, aerials, dash attack, grab, shield,
dodges, movement and falls) from the fighter's qualified start state (its
recording's seed and controller history, through the route transport), and
reports how each ends: the 447-tick horizon, an original completion or
failure, or a native error (an explicit trap, a native_fail guard or a crash). A branch whose path
the scope excludes must stop at its explicit trap (EXPECTED_TRAPS). This is
coverage of native support only; it compares nothing against Dolphin.

Usage:
  smoke.py --fighter dr-mario --build-dir build/<fighter>-NN/native-gate-sanitize [--only a,b]
  smoke.py --fighter all --build-dir ... --output report.json [--baseline previous.json ...]
  smoke.py --failed-from previous.json --build-dir ...

Branches run on a process pool (--jobs). --baseline names earlier reports
(btt.smoke.v2, or a single-fighter report of `fighter` and `results`) and
lists each branch whose status, tick count, targets, reached actions or item
kinds changed, so a shared fix shows every fighter it moved. Only native
errors fail the run.

Use a sanitized build directory (build_skeleton.py --sanitize) to turn crashes
into source-level reports.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'research/target-test/native'))
from course_replay import ControllerRecord as R  # noqa: E402
from route import RouteExecutionError, RouteSession, calibrated_cases, origin_cases, origin_for, route_from_records  # noqa: E402
from definitions import COURSES, FIGHTERS, course_for, setup_for  # noqa: E402

A, B, X, Y, Z, SHIELD = 0x100, 0x200, 0x400, 0x800, 0x10, 0x20
# Inputs before about tick 100 fall in the course's start-up phase.
START = 120
HORIZON = 447


def ax(x=0., y=0.):
    # Branches use the main stick only: smashes are stick + A, shield is
    # digital R.
    return (x, y, 0., 0., 0., 0.)


def press(t, buttons, axes=None, hold=2):
    return [R(t, buttons, 0, axes or ax()), R(t + hold, 0, 0, ax())]


def jump_then(t, records):
    return press(t, Y) + records


F = START
BRANCHES = {
    'idle': [R(1, 0)],
    'neutral_b_ground': press(F, B),
    'neutral_b_air': jump_then(F, press(F + 8, B)),
    'neutral_b_repeat': [r for k in range(6) for r in press(F + 25 * k, B)],
    'side_b_ground': press(F, B, ax(1.)),
    'side_b_air': jump_then(F, press(F + 8, B, ax(1.))),
    'side_b_turn': press(F, B, ax(-1.)),
    'up_b_ground': press(F, B, ax(0, 1.)),
    'up_b_air': jump_then(F, press(F + 8, B, ax(0, 1.))),
    'up_b_land': press(F, B, ax(0, 1.)) + [R(F + 5, 0, 0, ax(0.6)), R(F + 80, 0)],
    'double_jump_up_b': jump_then(F, press(F + 10, X) + press(F + 20, B, ax(0, 1.))),
    'down_b_ground_mash': press(F, B, ax(0, -1.)) + [r for k in range(8) for r in press(F + 6 + 4 * k, B)],
    'down_b_air_mash': jump_then(F, press(F + 8, B, ax(0, -1.)) + [r for k in range(10) for r in press(F + 12 + 4 * k, B)]),
    'jab_combo': [r for k in range(4) for r in press(F + 8 * k, A)],
    'ftilt': press(F, A, ax(0.5)), 'utilt': press(F, A, ax(0, 0.5)), 'dtilt': press(F, A, ax(0, -0.5)),
    'fsmash': [R(F, A, 0, ax(1.)), R(F + 2, 0)],
    'usmash': [R(F, A, 0, ax(0, 1.)), R(F + 2, 0)],
    'dsmash': [R(F, A, 0, ax(0, -1.)), R(F + 2, 0)],
    'fsmash_charge': [R(F, A, 0, ax(1.)), R(F + 2, A), R(F + 50, 0)],
    'usmash_charge': [R(F, A, 0, ax(0, 1.)), R(F + 2, A), R(F + 50, 0)],
    'dsmash_charge': [R(F, A, 0, ax(0, -1.)), R(F + 2, A), R(F + 50, 0)],
    'dash_attack': [R(F, 0, 0, ax(1.)), R(F + 10, A, 0, ax(1.)), R(F + 12, 0)],
    'nair': jump_then(F, press(F + 8, A)), 'fair': jump_then(F, press(F + 8, A, ax(1.))),
    'bair': jump_then(F, press(F + 8, A, ax(-1.))), 'uair': jump_then(F, press(F + 8, A, ax(0, 1.))),
    'dair': jump_then(F, press(F + 8, A, ax(0, -1.))),
    'double_jump_nair': jump_then(F, press(F + 10, X) + press(F + 14, A)),
    'fastfall': jump_then(F, [R(F + 30, 0, 0, ax(0, -1.)), R(F + 33, 0)]),
    'grab': [R(F, SHIELD | A), R(F + 3, 0)],
    'shield': [R(F, SHIELD), R(F + 40, 0)],
    'shield_jump': [R(F, SHIELD), R(F + 10, SHIELD | X), R(F + 13, 0)],
    'roll': [R(F, SHIELD), R(F + 5, SHIELD, 0, ax(1.)), R(F + 8, 0)],
    'spotdodge': [R(F, SHIELD), R(F + 5, SHIELD, 0, ax(0, -1.)), R(F + 8, 0)],
    'airdodge': jump_then(F, press(F + 8, SHIELD, ax(1.))),
    'crouch': [R(F, 0, 0, ax(0, -1.)), R(F + 60, 0)],
    'walk': [R(F, 0, 0, ax(0.4)), R(F + 60, 0)],
    'turnaround': [R(F, 0, 0, ax(-0.4)), R(F + 4, 0)],
    'run_off_left': [R(F, 0, 0, ax(-1.))],
    'run_off_right': [R(F, 0, 0, ax(1.))],
    'ledge_attempt': [R(F, 0, 0, ax(-1.)), R(F + 70, 0, 0, ax(1.)), R(F + 150, 0)],
}


# Branches only one fighter can take: held articles and their throws, drops and
# pickups. A branch given as (records, seed) starts from that initial seed:
# Peach's down special draws HSD_Randi(128) == 0 for a general item, then picks
# Bob-omb 2 : Mr. Saturn 3 : Beam Sword 1 (ftPe_DatAttrs). The pull at F is the
# 14th shared draw from a cold start, so each seed below was computed by
# stepping the LCG 13 times; it moves whenever an earlier draw is added.
PULL = press(F, B, ax(0, -1.))
THROW = press(F + 50, A, ax(1.))
FIGHTER_BRANCHES = {
    'peach': {
        'turnip_throw_forward': PULL + press(F + 40, A, ax(1.)),
        'turnip_throw_up': PULL + press(F + 40, A, ax(0, 1.)),
        'turnip_smash_throw': PULL + [R(F + 40, A, 0, ax(1.)), R(F + 42, 0)],
        'turnip_air_throw': PULL + jump_then(F + 40, press(F + 48, A, ax(-1.))),
        'turnip_drop': PULL + press(F + 40, Z),
        'turnip_throw_down': PULL + press(F + 40, A, ax(0, -0.5)),
        'turnip_hold_jump_land': PULL + jump_then(F + 40, [R(F + 100, 0)]),
        # SquatWait repeats its item-holding submotion through the idle selector.
        'turnip_hold_crouch': PULL + [R(F + 40, 0, 0, ax(0, -1.)), R(F + 160, 0)],
        'pull_bob_omb_throw': (PULL + THROW, 1126909542),
        'pull_mr_saturn_throw': (PULL + THROW, 2105892559),
        'pull_beam_sword_swings': (PULL + press(F + 50, A, ax(0.5)) + press(F + 100, A, ax(1.))
                                   + press(F + 160, A) + press(F + 200, A, ax(0, 1.)), 12387),
    },
    'yoshi': {
        # Egg Roll: jump out of the roll, reverse it, and roll off a ledge.
        'egg_roll_jump': press(F, B, ax(1.)) + [R(F + 30, Y, 0, ax(1.)), R(F + 33, 0)],
        'egg_roll_reverse': press(F, B, ax(1.)) + [R(F + 25, 0, 0, ax(-1.)), R(F + 60, 0)],
        'egg_roll_held': [R(F, B, 0, ax(1.)), R(F + 2, B, 0, ax(1.)), R(F + 140, 0)],
        # Egg Throw charged by holding B, aimed with the stick.
        'up_b_charge': [R(F, B, 0, ax(0, 1.)), R(F + 2, B, 0, ax(-1.)), R(F + 40, 0)],
        'up_b_air_charge': jump_then(F, [R(F + 8, B, 0, ax(0, 1.)), R(F + 10, B, 0, ax(1.)), R(F + 40, 0)]),
        # The shield egg shrinks with shield health (ftYs_Init_8012B8A4).
        'shield_long': [R(F, SHIELD), R(F + 200, 0)],
        # Grab out of the egg shield: the common catch reads the guard timers.
        'shield_grab': [R(F, SHIELD), R(F + 12, SHIELD | A), R(F + 15, 0)],
        'double_jump_only': jump_then(F, press(F + 12, X)),
        'tongue_air_land': jump_then(F, press(F + 20, B)),
    },
    'donkey-kong': {
        # Giant Punch: charge to full, store a partial charge with shield and
        # release it later (fp->u.dk.x222C counts the swings), and in the air.
        'giant_punch_full': press(F, B) + press(F + 130, B),
        'giant_punch_store_release': press(F, B) + [R(F + 30, SHIELD), R(F + 33, 0)] + press(F + 60, B),
        'giant_punch_store_full': press(F, B) + [R(F + 30, SHIELD), R(F + 33, 0)] + press(F + 60, B)
                                  + press(F + 160, B),
        'giant_punch_air_charge': jump_then(F, press(F + 8, B) + press(F + 40, B)),
        # Spinning Kong drifts with the stick on the ground and in the air.
        'up_b_ground_drift': press(F, B, ax(0, 1.)) + [R(F + 5, 0, 0, ax(1.)), R(F + 90, 0)],
        'up_b_air_drift': jump_then(F, press(F + 8, B, ax(0, 1.)) + [R(F + 12, 0, 0, ax(-1.)), R(F + 90, 0)]),
    },
    'captain-falcon': {
        # The spawn is near the right edge: turn first so Raptor Boost and the
        # grounded Falcon Kick end on the stage (SpecialSStart's miss, SpecialLwEnd).
        'raptor_boost_left': [R(F, 0, 0, ax(-0.4)), R(F + 4, 0)] + press(F + 20, B, ax(-1.)),
        'raptor_boost_air_left': [R(F, 0, 0, ax(-0.4)), R(F + 4, 0)] + jump_then(F + 20, press(F + 28, B, ax(-1.))),
        # Raptor Boost connects with a target after a walk left (SpecialS).
        'raptor_boost_target': [R(F, 0, 0, ax(-0.5)), R(F + 91, 0)] + press(F + 102, B, ax(-1.)),
        'falcon_kick_ground_left': [R(F, 0, 0, ax(-0.4)), R(F + 4, 0)] + press(F + 20, B, ax(0, -1.)),
        # The grounded kick rebounds off a wall it faces (SpecialHiThrow1); on
        # this course a wall is a 72-tick run left of the spawn.
        'falcon_kick_wall_rebound': [R(F, 0, 0, ax(-1.)), R(F + 72, 0)] + press(F + 84, B, ax(0, -1.)),
    },
    'ganondorf': {
        # Gerudo Dragon connects with a target after a short walk left (SpecialS).
        'gerudo_dragon_target': [R(F, 0, 0, ax(-0.5)), R(F + 21, 0)] + press(F + 32, B, ax(-1.)),
    },
    'ness': {
        # PK Flash charges while B is held and explodes on release or at full
        # charge (the flash and explosion articles), steered by the stick.
        'pk_flash_hold_release': [R(F, B), R(F + 2, B, 0, ax(1.)), R(F + 40, 0)],
        'pk_flash_full_charge': [R(F, B), R(F + 200, 0)],
        'pk_flash_air_hold': jump_then(F, [R(F + 8, B), R(F + 10, B, 0, ax(-1.)), R(F + 60, 0)]),
        # PK Thunder is steered by the stick; turned back into Ness it launches
        # him (SpecialAirHi, PK Thunder 2), and on the ground it can knock him
        # down or bounce off a wall (SpecialAirHiRebound).
        'pk_thunder_steer': jump_then(F, press(F + 8, B, ax(0, 1.)) + [R(F + 12, 0, 0, ax(1.)), R(F + 60, 0)]),
        'pk_thunder_self_hit_air': jump_then(F, press(F + 8, B, ax(0, 1.)) + [R(F + 20, 0, 0, ax(0, -1.)),
                                                                             R(F + 120, 0)]),
        'pk_thunder_self_hit_ground': press(F, B, ax(0, 1.)) + [R(F + 14, 0, 0, ax(0, -1.)), R(F + 120, 0)],
        'pk_thunder_self_hit_side': press(F, B, ax(0, 1.)) + [R(F + 14, 0, 0, ax(-1.)), R(F + 24, 0, 0, ax(0, -1.)),
                                                            R(F + 34, 0, 0, ax(1.)), R(F + 120, 0)],
        # PSI Magnet holds while B is held (SpecialLwHold) and turns on a flick
        # behind (SpecialLwTurn).
        'psi_magnet_hold': [R(F, B, 0, ax(0, -1.)), R(F + 2, B), R(F + 60, 0)],
        'psi_magnet_turn': [R(F, B, 0, ax(0, -1.)), R(F + 2, B), R(F + 20, B, 0, ax(-1.)), R(F + 22, B),
                            R(F + 60, 0)],
        'psi_magnet_air_hold': jump_then(F, [R(F + 8, B, 0, ax(0, -1.)), R(F + 10, B), R(F + 50, 0)]),
        # The Yo-Yo charges only over level floor at its frame-13 position
        # (ftNs_AttackHi4_YoyoCheckNoObstruct); the spawn's floor is level
        # for x 3..20 and slopes up on both sides, so walk left first. No
        # spawn-area position levels the up smash's farther Yo-Yo.
        'yoyo_down_charge_level': [R(F, 0, 0, ax(-0.5)), R(F + 20, 0), R(F + 40, A, 0, ax(0, -1.)), R(F + 42, A),
                                   R(F + 100, 0)],
        # SquatWait picks SquatWait1 or SquatWait2 at 50:50 when its motion
        # ends (ftData x28, HSD_Randi(100)).
        'crouch_long': [R(F, 0, 0, ax(0, -1.)), R(F + 320, 0)],
    },
    'ice-climbers': {
        # Popo alone: Squall Hammer gains height while B is mashed
        # (SpecialS1/SpecialAirS1; S2 needs Nana).
        'squall_hammer_mash': press(F, B, ax(1.)) + [r for k in range(10) for r in press(F + 4 + 4 * k, B)],
        'squall_hammer_air_mash': jump_then(F, press(F + 8, B, ax(-1.)) +
                                           [r for k in range(10) for r in press(F + 12 + 4 * k, B)]),
        # Solo Belay steered on its turn frame (SpecialHiStart_0 IASA reads the stick).
        'belay_turn': press(F, B, ax(0, 1.)) + [R(F + 2, 0, 0, ax(-1.)), R(F + 60, 0)],
        'ice_shot_air_repeat': jump_then(F, press(F + 8, B) + press(F + 40, X) + press(F + 46, B)),
    },
    'kirby': {
        # Inhale holds while B is held (SpecialNLoop) and ends on release; with
        # nothing caught it never captures.
        'inhale_hold': [R(F, B), R(F + 60, 0)],
        'inhale_air_hold': jump_then(F, [R(F + 8, B), R(F + 50, 0)]),
        # Stone holds until B is pressed again or its duration ends; in the air
        # it falls and lands (SpecialAirLw -> SpecialLw).
        'stone_release': press(F, B, ax(0, -1.)) + press(F + 60, B),
        'stone_air_fall': jump_then(F, press(F + 8, B, ax(0, -1.)) + [R(F + 200, 0)]),
        # Final Cutter rises, falls and lands with its wave (SpecialHi1..4).
        'final_cutter_full': press(F, B, ax(0, 1.)) + [R(F + 120, 0)],
        'hammer_air': jump_then(F, press(F + 8, B, ax(1.))),
        'dash_attack_air': [R(F, 0, 0, ax(1.)), R(F + 10, A, 0, ax(1.)), R(F + 12, 0), R(F + 13, Y),
                            R(F + 15, 0)],
        # SquatWait picks SquatWait1 or SquatWait2 at 80:20 when its motion ends.
        'crouch_long': [R(F, 0, 0, ax(0, -1.)), R(F + 320, 0)],
    },
    'samus': {
        # The Charge Shot charges without B held (SpecialNHold): B fires it,
        # shield stores the charge (SpecialNCancel) and a full charge stores
        # itself; a stored charge fires at once on the next press.
        'charge_shot_fire': press(F, B) + press(F + 30, B),
        'charge_shot_shield_store': press(F, B) + [R(F + 30, SHIELD), R(F + 34, 0)] + press(F + 70, B),
        'charge_shot_full_then_fire': press(F, B) + press(F + 120, B),
        'charge_shot_air': jump_then(F, press(F + 8, B)),
        # The side special reads a smash input for the Super Missile
        # (SpecialSSmash); a stick tilted for several frames first gives the
        # homing missile.
        'homing_missile_ground': [R(F, 0, 0, ax(0.5)), R(F + 4, B, 0, ax(1.)), R(F + 6, 0)],
        'homing_missile_air': jump_then(F, [R(F + 8, 0, 0, ax(0.5)), R(F + 12, B, 0, ax(1.)), R(F + 14, 0)]),
        # Shield + A in the air is the aerial Grapple Beam (AirCatch).
        'air_grapple': jump_then(F, [R(F + 8, SHIELD | A), R(F + 10, 0), R(F + 80, 0)]),
        'bomb_ground': press(F, B, ax(0, -1.)) + [R(F + 100, 0)],
    },
    'zelda': {
        # Din's Fire flies while B is held (ftzeldaspecials.c reads
        # held_buttons) and is steered by the stick; release or the item's
        # life ends it in the explosion article.
        'din_fire_hold_steer_up': [R(F, B, 0, ax(1.)), R(F + 2, B, 0, ax(0, 1.)), R(F + 40, 0)],
        'din_fire_full': [R(F, B, 0, ax(1.)), R(F + 2, B), R(F + 120, 0)],
        'din_fire_air_steer_down': jump_then(F, [R(F + 8, B, 0, ax(1.)), R(F + 10, B, 0, ax(0, -1.)),
                                                 R(F + 50, 0)]),
        # Farore's Wind takes its direction from the stick as its start ends
        # (ftZd_SpecialHi_8013A058/8013A244).
        'farore_wind_side': press(F, B, ax(0, 1.)) + [R(F + 2, 0, 0, ax(1.)), R(F + 80, 0)],
        'farore_wind_air_down': jump_then(F, press(F + 8, B, ax(0, 1.)) + [R(F + 10, 0, 0, ax(0, -1.)),
                                                                          R(F + 80, 0)]),
        'farore_wind_air_back': jump_then(F, press(F + 8, B, ax(0, 1.)) + [R(F + 10, 0, 0, ax(-1.)),
                                                                          R(F + 80, 0)]),
    },
    'sheik': {
        # Needle Storm charges while B is held (ftseakspecialn.c), throws on
        # release and stores the charge on a shield press; a stored charge
        # throws at the next press.
        'needle_charge_release': [R(F, B), R(F + 30, 0)],
        'needle_charge_full': [R(F, B), R(F + 120, 0)],
        'needle_shield_store_then_throw': [R(F, B), R(F + 30, B | SHIELD), R(F + 33, 0)] + press(F + 70, B),
        'needle_air_charge_release': jump_then(F, [R(F + 8, B), R(F + 30, 0)]),
        'needle_air_shield_store': jump_then(F, [R(F + 8, B), R(F + 20, B | SHIELD), R(F + 23, 0)]),
        # The chain stays out while B is held and follows the stick's change
        # each frame (ftSk_SpecialS lstick_delta).
        'chain_hold_whip': [R(F, B, 0, ax(1.)), R(F + 2, B), R(F + 24, B, 0, ax(0, 1.)), R(F + 30, B, 0, ax(1.)),
                            R(F + 36, B), R(F + 44, B, 0, ax(0, -1.)), R(F + 50, B), R(F + 90, 0)],
        'chain_air_hold': jump_then(F, [R(F + 8, B, 0, ax(1.)), R(F + 10, B), R(F + 60, 0)]),
        # Vanish reappears in the stick's direction (ftseakspecialhi.c).
        'vanish_side': press(F, B, ax(0, 1.)) + [R(F + 2, 0, 0, ax(1.)), R(F + 90, 0)],
        'vanish_air_down': jump_then(F, press(F + 8, B, ax(0, 1.)) + [R(F + 10, 0, 0, ax(0, -1.)), R(F + 90, 0)]),
    },
}
# Branches that must stop at an explicit trap: the scope excludes their path
# (native-plan.md#scope). Zelda's and Sheik's down specials transform them.
EXPECTED_TRAPS = {
    'zelda': {'down_b_ground_mash': 'ftZd_SpecialLw_Enter', 'down_b_air_mash': 'ftZd_SpecialAirLw_Enter'},
    'sheik': {'down_b_ground_mash': 'ftSk_SpecialLw_Enter', 'down_b_air_mash': 'ftSk_SpecialAirLw_Enter'},
}
# Captain Falcon's special code serves both Captain family members, each with
# its own attributes; the course-specific setups above stay per fighter.
CAPTAIN_FAMILY_BRANCHES = {
    # The neutral special reads the stick's height for its angle on its throw frame.
    'falcon_punch_angled_up': press(F, B) + [R(F + 4, 0, 0, ax(0, 1.)), R(F + 70, 0)],
    'falcon_punch_air_angled_down': jump_then(F, press(F + 8, B) + [R(F + 12, 0, 0, ax(0, -1.)), R(F + 80, 0)]),
    # From a double jump the aerial kick ends in the air (SpecialAirLwEndAir).
    'falcon_kick_double_jump': jump_then(F, press(F + 10, X) + press(F + 16, B, ax(0, -1.))),
}
for _member in ('captain-falcon', 'ganondorf'):
    FIGHTER_BRANCHES[_member] = {**CAPTAIN_FAMILY_BRANCHES, **FIGHTER_BRANCHES[_member]}
# Fox's special code serves Fox and Falco, each with its own attributes.
FOX_FAMILY_BRANCHES = {
    # Holding B keeps the Reflector up; a flick behind turns it (SpecialLwTurn,
    # SpecialAirLwTurn via ftCo_800C97A8).
    'reflector_turn': press(F, B, ax(0, -1.)) + [R(F + 2, B), R(F + 20, B, 0, ax(-1.)), R(F + 22, B),
                                                  R(F + 50, 0)],
    'reflector_air_turn': jump_then(F, press(F + 8, B, ax(0, -1.)) + [R(F + 10, B), R(F + 20, B, 0, ax(-1.)),
                                                                      R(F + 22, B), R(F + 40, 0)]),
    # Fire Fox launched down into the floor bounds off it (SpecialHiBound:
    # ftFox_SpecialHi_IsBound and the floor angle in ftFx_SpecialAirHi_Coll).
    'fire_fox_down_bound': jump_then(F, press(F + 12, B, ax(0, 1.)) + [R(F + 16, 0, 0, ax(0, -1.)),
                                                                       R(F + 100, 0)]),
}
for _member in ('fox', 'falco'):
    FIGHTER_BRANCHES[_member] = {**FOX_FAMILY_BRANCHES, **FIGHTER_BRANCHES.get(_member, {})}

# Link's special code serves Link and Young Link, each with his own attributes
# and item kinds.
LINK_FAMILY_BRANCHES = {
    # The bow charges while B is held (SpecialNLoop) and fires on release;
    # the arrow's speed and damage scale with the charge.
    'bow_quick': press(F, B) + [R(F + 30, 0)],
    'bow_full_charge': [R(F, B), R(F + 90, 0), R(F + 140, 0)],
    'bow_air': jump_then(F, [R(F + 8, B), R(F + 30, 0)]),
    # A smash side input throws the boomerang farther; the stick's height
    # angles it (ftlinkspecials.c calcAnglePos), and it flies back to him.
    'boomerang_smash_up': [R(F, B, 0, ax(51 / 80, 61 / 80)), R(F + 2, 0), R(F + 200, 0)],
    'boomerang_air': jump_then(F, [R(F + 8, B, 0, ax(1.)), R(F + 10, 0), R(F + 160, 0)]),
    # The down special pulls a bomb into his hand (a held article); A throws
    # it, and its fuse ends in the explosion if it is still held.
    'bomb_throw': press(F, B, ax(0, -1.)) + press(F + 40, A, ax(1.)),
    'bomb_hold_explode': press(F, B, ax(0, -1.)) + [R(F + 300, 0)],
    'bomb_air_throw_down': jump_then(F, press(F + 8, B, ax(0, -1.)) + press(F + 30, A, ax(0, -1.))),
    # Shield + A in the air fires the Hookshot (AirCatch).
    'hookshot_air': jump_then(F, [R(F + 8, SHIELD | A), R(F + 10, 0), R(F + 80, 0)]),
    'spin_attack_air': jump_then(F, press(F + 8, B, ax(0, 1.)) + [R(F + 120, 0)]),
    # An A press while the forward smash's script window is open
    # (cmd_vars[0], ftCo_800CECE8) chains AttackS42.
    'fsmash_second': [R(F, A, 0, ax(1.)), R(F + 2, 0)] + [r for k in range(10) for r in press(F + 8 + 4 * k, A)],
    # While the boomerang is out (used_boomerang) the side special throws
    # nothing (SpecialS1Empty); this one lands before the second press.
    'boomerang_empty': jump_then(F, press(F + 6, X) + [R(F + 10, B, 0, ax(1.)), R(F + 12, 0)] +
                                 [r for k in range(8) for r in press(F + 30 + 4 * k, B, ax(1.))]),
}
for _member in ('link', 'young-link'):
    FIGHTER_BRANCHES[_member] = {**LINK_FAMILY_BRANCHES, **FIGHTER_BRANCHES.get(_member, {})}

# Fighters whose OnLoad sets can_multijump run the common JumpAerialF1..F5
# states (ftCo_JumpAerialF1.c) through their own table rows.
MULTI_JUMP_BRANCHES = {
    # Five midair jumps (JumpAerialF1..F5); a press is taken once the
    # previous jump's interrupt window opens.
    'multi_jump': jump_then(F, [r for k in range(30) for r in press(F + 10 + 6 * k, X)]),
}
for _member in ('kirby', 'jigglypuff'):
    FIGHTER_BRANCHES[_member] = {**MULTI_JUMP_BRANCHES, **FIGHTER_BRANCHES.get(_member, {})}


def turn_left(t):
    """A smash turn at `t`, so the branch's own input at `t + 30` faces left."""
    return [R(t, 0, 0, ax(-1.)), R(t + 3, 0, 0, ax())]


L = F + 30
FIGHTER_BRANCHES['jigglypuff'].update({
    # Rollout charges while B is held (SpecialNLoop, x2C += xA8 up to xA4:
    # 60 frames) and rolls on release; a reversed stick past x68 during the
    # roll turns it (SpecialNTurn).
    'rollout_full': [R(F, B), R(F + 100, 0), R(F + 200, 0)],
    'rollout_turn': [R(F, B), R(F + 30, 0, 0, ax(-1.)), R(F + 40, 0), R(F + 200, 0)],
    'rollout_left': turn_left(F) + [R(L, B), R(L + 30, 0), R(L + 200, 0)],
    # Charged from the top of two midair jumps, so the charge completes in the air.
    'rollout_air_full': jump_then(F, press(F + 30, X) + press(F + 70, X) +
                                  [R(F + 80, B), R(F + 170, 0), R(F + 260, 0)]),
    'rollout_air_turn': jump_then(F, press(F + 30, X) + press(F + 70, X) +
                                  [R(F + 80, B), R(F + 106, 0, 0, ax(-1.)), R(F + 116, 0), R(F + 260, 0)]),
    'rollout_air_left': turn_left(F) + jump_then(L, [R(L + 6, B), R(L + 30, 0), R(L + 200, 0)]),
    # Sing and Rest pick their L/R rows from the facing direction.
    'sing_left': turn_left(F) + press(L, B, ax(0, 1.)),
    'sing_air_left': turn_left(F) + jump_then(L, press(L + 8, B, ax(0, 1.))),
    'rest_left': turn_left(F) + press(L, B, ax(0, -1.)),
    'rest_air_left': turn_left(F) + jump_then(L, press(L + 8, B, ax(0, -1.))),
})

FIGHTER_BRANCHES['mewtwo'] = {
    # Shadow Ball charges after one B press; shield cancels it with the charge
    # kept (SpecialNCancel), and the next B resumes from that charge.
    'shadow_ball_cancel': press(F, B) + press(F + 30, SHIELD),
    # A full jump (Y held) and a midair jump, so the start-up ends before
    # landing; jump_then's two-frame press is a short hop.
    'shadow_ball_air_cancel': press(F, Y, hold=10) + press(F + 30, X) + press(F + 40, B) + press(F + 64, SHIELD),
    'shadow_ball_air_release': press(F, Y, hold=10) + press(F + 30, X) + press(F + 40, B) + press(F + 64, B),
    # A full charge takes 119 loop frames and the aerial loop gets about 28
    # before landing, so a grounded charge stored at 104 completes in the air
    # (SpecialAirNLoopFull).
    'shadow_ball_air_full': press(F, B) + press(F + 120, SHIELD) +
                            press(F + 170, Y, hold=10) + press(F + 200, X) + press(F + 210, B),
    # A grounded Teleport on a pass-through platform, which his spawn floor is,
    # always leaves the ground (ftCo_8009A134 in ftMt_SpecialHi_Enter), so
    # SpecialHiLost/SpecialHi need solid floor the cold start does not have.
}


FIGHTER_BRANCHES['game-and-watch'] = {
    # Judge draws its number (1..9, SpecialS1..9) with HSD_Randi, excluding
    # the previous one, so one press reaches one number; repeat it on the
    # ground and, one jump each, in the air.
    'judge_repeat': [r for k in range(7) for r in press(F + 45 * k, B, ax(1.))],
    'judge_air_repeat': [r for k in range(4) for r in jump_then(F + 75 * k, press(F + 75 * k + 8, B, ax(1.)))],
    # Oil Panic's catch and shoot (SpecialLwCatch/Shoot) need an opponent's
    # absorbable projectile, which a solo run never has.
}


# Marth's special code serves Marth and Roy, each with his own attributes.
def _dancing_blade(t, stick):
    # Each swing's script opens a window (cmd_vars[0]: frames 8..27, 16..33
    # and 15..38 in both archives) where a B press starts the next swing; a press before
    # it locks the combo out (cmd_vars[1]). The stick's height at the press
    # picks the Hi, S or Lw variant (p_ftCommonData x21C).
    return press(t, B, ax(1.)) + [r for k in range(3) for r in press(t + 12 + 24 * k, B, stick)]


MARS_FAMILY_BRANCHES = {
    'dancing_blade_up': _dancing_blade(F, ax(0, 1.)),
    'dancing_blade_side': _dancing_blade(F, ax()),
    'dancing_blade_down': _dancing_blade(F, ax(0, -1.)),
    # A full jump and a midair jump keep every aerial swing off the floor.
    'dancing_blade_air_up': press(F, Y, hold=10) + press(F + 20, X) + _dancing_blade(F + 26, ax(0, 1.)),
    'dancing_blade_air_down': press(F, Y, hold=10) + press(F + 20, X) + _dancing_blade(F + 26, ax(0, -1.)),
    'dancing_blade_air_side': press(F, Y, hold=10) + press(F + 20, X) + _dancing_blade(F + 26, ax()),
    # Shield Breaker charges while B is held (SpecialNLoop) and swings on
    # release, or fully charged (End1) after x0 * 30 loop frames: Marth's 120,
    # Roy's 210. No jump stays airborne that long, so the aerial full charge
    # (SpecialAirNEnd1) is unreached from a cold start.
    'shield_breaker_release': [R(F, B), R(F + 40, 0)],
    'shield_breaker_full': [R(F, B), R(F + 240, 0)],
    'shield_breaker_air': press(F, Y, hold=10) + press(F + 20, X) + [R(F + 26, B), R(F + 110, 0)],
    # Counter's hit (SpecialLwHit) needs an opponent's attack, which a solo run never has.
}
for _member in ('marth', 'roy'):
    FIGHTER_BRANCHES[_member] = {**MARS_FAMILY_BRANCHES, **FIGHTER_BRANCHES.get(_member, {})}


def branches(fighter):
    return {**BRANCHES, **FIGHTER_BRANCHES.get(fighter, {})}


ITEMS, ITEMS_END = b'"items":[', b'],"collisions":'
KIND = re.compile(rb'"kind":(\d+)')


def item_kinds(stdout):
    """Item kinds present on any course tick (articles, targets, pulled items),
    read from each course_tick row's items array."""
    kinds = set()
    for line in stdout.splitlines():
        if line.startswith(b'{"course_tick"'):
            start = line.index(ITEMS)
            kinds.update(int(kind) for kind in KIND.findall(line, start, line.index(ITEMS_END, start)))
    return sorted(kinds)


def error_excerpt(stderr):
    """A sanitizer report's error line and stack (its tail is the shadow-byte
    legend); otherwise the last lines, where native_fail reports."""
    lines = stderr.decode(errors='replace').strip().splitlines()
    start = next((i for i, line in enumerate(lines) if 'ERROR: AddressSanitizer' in line
                  or 'runtime error:' in line), None)
    return lines[start:start + 40] if start is not None else lines[-20:]


def run_group(fighter, build_dir, asset_root, seed, named, course=None):
    """Each branch replays from the fighter's qualified start state (its
    recording's seed and controller history), in one session per job. A branch
    given as (records, seed) runs from that initial seed instead; `course` puts
    the fighter on another course (a native-only mismatch what-if)."""
    results = {}
    home = course_for(fighter)
    fixture = home.name if home else 'mario-targets'
    setup = setup_for(fighter, course or fixture)
    origin_setup = setup
    if course and course != fixture and not (origin_cases(setup) or calibrated_cases(setup)):
        origin_setup = setup_for(fighter, fixture)
    origin = origin_for(origin_setup)
    with RouteSession(build_dir / 'scene-start-probe', asset_root, origin, seed, setup) as session:
        for name, records in named:
            records = tuple(sorted({r.tick: r for r in records if r.tick > 1}.values(), key=lambda r: r.tick))
            try:
                summary = session.run(route_from_records(origin, records, HORIZON), full=False)
                results[name] = dict(status=summary.stop_reason, ticks=summary.ticks,
                                     targets=summary.remaining_targets,
                                     actions=sorted({int(a) for a in re.findall(rb'"action":(\d+)', summary.stdout)}),
                                     items=item_kinds(summary.stdout))
                if summary.console:
                    results[name]['console'] = [line.decode(errors='replace') for line in summary.console]
            except RouteExecutionError as error:
                trap = EXPECTED_TRAPS.get(fighter, {}).get(name)
                expected = trap and f'unsupported scene service: {trap}'.encode() in error.stderr
                results[name] = dict(status='expected_trap' if expected else 'native_error',
                                     returncode=error.returncode, stderr=error_excerpt(error.stderr))
    return fighter, results


def plan(selection, jobs):
    """Split each fighter's branches into (fighter, seed, branches) jobs: about
    four per worker, so the pool stays full while session setup is amortized."""
    groups = []
    for fighter, names in selection.items():
        by_seed = {}
        for name, branch in branches(fighter).items():
            if name in names:
                records, seed = branch if isinstance(branch, tuple) else (branch, None)
                by_seed.setdefault(seed, []).append((name, records))
        groups += [(fighter, seed, named) for seed, named in by_seed.items()]
    size = max(1, -(-sum(len(named) for *_, named in groups) // (4 * jobs)))
    return sorted(((fighter, seed, named[i:i + size]) for fighter, seed, named in groups
                   for i in range(0, len(named), size)), key=lambda job: -len(job[2]))


def run(selection, build_dir, asset_root, jobs, report_branch, course=None):
    """Results per fighter, in branch definition order."""
    work = plan(selection, jobs)
    results = {fighter: {} for fighter in selection}

    def record(fighter, found):
        results[fighter].update(found)
        for name, result in found.items():
            report_branch(fighter, name, result)
    if jobs == 1 or len(work) <= 1:
        for fighter, seed, named in work:
            record(*run_group(fighter, build_dir, asset_root, seed, named, course))
    else:
        with ProcessPoolExecutor(min(jobs, len(work))) as pool:
            futures = [pool.submit(run_group, fighter, build_dir, asset_root, seed, named, course)
                       for fighter, seed, named in work]
            for future in as_completed(futures):
                record(*future.result())
    return {fighter: {name: results[fighter][name] for name in branches(fighter) if name in results[fighter]}
            for fighter in selection}


def load_reports(paths):
    """Branch results per fighter from earlier reports; later files win."""
    found = {}
    for path in paths:
        report = json.loads(path.read_text())
        if 'fighters' in report:
            for fighter, entry in report['fighters'].items():
                found.setdefault(fighter, {}).update(entry['results'])
        else:
            found.setdefault(report['fighter'], {}).update(report['results'])
    return found


COMPARED = ('status', 'ticks', 'targets', 'actions', 'items')


def changes(before, after):
    """Per-branch differences; reached actions and item kinds as lost/gained."""
    changed = {}
    for name in sorted(before.keys() & after.keys()):
        delta = {}
        for field in COMPARED:
            old, new = before[name].get(field), after[name].get(field)
            if old == new:
                continue
            if isinstance(old, list) and isinstance(new, list):
                delta[field] = dict(lost=sorted(set(old) - set(new)), gained=sorted(set(new) - set(old)))
            else:
                delta[field] = dict(before=old, after=new)
        if delta:
            changed[name] = delta
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--fighter', help="a fighter key, a comma-separated list, or 'all'")
    parser.add_argument('--build-dir', type=Path, required=True)
    parser.add_argument('--asset-root', type=Path, default=ROOT / 'research/target-test/local/extracted/files')
    parser.add_argument('--only', help='comma-separated branch names')
    parser.add_argument('--course', help="run every selected fighter on this course (a COURSES name, "
                                         "e.g. 'pichu-targets'): a native-only mismatch what-if")
    parser.add_argument('--failed-from', type=Path,
                        help="run only the branches that were native errors in this earlier report")
    parser.add_argument('--baseline', type=Path, action='append', default=[],
                        help='an earlier report to compare against (repeatable)')
    parser.add_argument('--jobs', type=int, default=os.cpu_count() or 1)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error('--jobs must be at least 1')
    if args.failed_from:
        failed = {fighter: {name for name, result in found.items() if result['status'] == 'native_error'}
                  for fighter, found in load_reports([args.failed_from]).items()}
        failed = {fighter: names for fighter, names in failed.items() if names}
    if args.fighter == 'all':
        fighters = sorted(FIGHTERS)
    elif args.fighter:
        fighters = args.fighter.split(',')
    elif args.failed_from:
        fighters = sorted(failed)
    else:
        parser.error('--fighter is required without --failed-from')
    unknown = sorted(set(fighters) - set(FIGHTERS))
    if unknown:
        parser.error(f'unknown fighters: {unknown}')
    only = set(args.only.split(',')) if args.only else None
    if only and only - {name for fighter in fighters for name in branches(fighter)}:
        parser.error(f'unknown branches: {sorted(only - {n for f in fighters for n in branches(f)})}')
    selection = {}
    for fighter in fighters:
        names = set(branches(fighter))
        if only:
            names &= only
        if args.failed_from:
            names &= failed.get(fighter, set())
        if names:
            selection[fighter] = names
    baseline = load_reports(args.baseline)

    def report_branch(fighter, name, result):
        # One fighter prints every branch; a sweep prints only what needs a look.
        before = baseline.get(fighter, {}).get(name)
        changed = before is not None and changes({name: before}, {name: result})
        if len(selection) == 1 or result['status'] == 'native_error' or changed:
            label = name if len(selection) == 1 else f'{fighter} {name}'
            shown = changed[name] if changed and result['status'] != 'native_error' else result
            print(label, json.dumps(shown)[:300], flush=True)

    started = perf_counter()
    if args.course and args.course not in COURSES:
        parser.error(f'unknown course {args.course}')
    results = run(selection, args.build_dir, args.asset_root, args.jobs, report_branch, args.course)
    fighters = {}
    for fighter, found in results.items():
        entry = dict(branches=len(found),
                     native_errors=[name for name, result in found.items() if result['status'] == 'native_error'])
        if fighter in baseline:
            entry['changed'] = changes(baseline[fighter], found)
        fighters[fighter] = dict(entry, results=found)
    summary = dict(fighters=len(fighters), branches=sum(entry['branches'] for entry in fighters.values()),
                   native_errors={f: e['native_errors'] for f, e in fighters.items() if e['native_errors']},
                   seconds=round(perf_counter() - started, 1))
    if baseline:
        summary['changed'] = {f: sorted(e['changed']) for f, e in fighters.items() if e.get('changed')}
    if args.output:
        report = dict(schema='btt.smoke.v2', build_dir=str(args.build_dir), course=args.course, fighters=fighters)
        args.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(summary))
    return 1 if summary['native_errors'] else 0


if __name__ == '__main__':
    sys.exit(main())
