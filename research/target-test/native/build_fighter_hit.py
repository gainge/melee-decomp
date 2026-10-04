"""Original primary fighter hitbox creation and first-hit timing closure."""
from sdk_math import definition, enter


def preserve_capsule_projection_fma(text):
    body, _ = definition(text, 'lbColl_80006E58')
    original = body
    replacements = {
        'broadphase_radius = (hurt_radius * broadphase_scale) + hit_radius;':
            'broadphase_radius = fmaf(hurt_radius,broadphase_scale,hit_radius);',
        'hurt_start_dot =\n        axis.z * offset.z + (axis.x * offset.x + axis.y * offset.y);':
            'hurt_start_dot = fmaf(axis.z,offset.z,fmaf(axis.x,offset.x,axis.y*offset.y));',
        'segment_dot =\n        hit_delta.z * axis.z + (hit_delta.x * axis.x + midpoint.y * axis.y);':
            'segment_dot = fmaf(hit_delta.z,axis.z,fmaf(hit_delta.x,axis.x,midpoint.y*axis.y));',
        'hit_start_dot = hit_delta.z * offset.z +\n                        (hit_delta.x * offset.x + midpoint.y * offset.y);':
            'hit_start_dot = fmaf(hit_delta.z,offset.z,fmaf(hit_delta.x,offset.x,midpoint.y*offset.y));',
        'hurt_len_sq = axis.y * axis.y;\n    hurt_len_sq = axis.x * axis.x + hurt_len_sq;\n    hurt_len_sq = axis.z * axis.z + hurt_len_sq;':
            'hurt_len_sq = fmaf(axis.z,axis.z,fmaf(axis.x,axis.x,axis.y*axis.y));',
        'closest_denom = (hit_len_sq * hurt_len_sq) - (segment_dot * segment_dot);':
            'closest_denom = fmaf(hit_len_sq,hurt_len_sq,-(segment_dot*segment_dot));',
    }
    # DOL80006E80,8000710C..7174: explicit fmadds/fmsubs. The hit-axis
    # length at80007138..715C uses separately rounded products and is intact.
    for old, new in replacements.items():
        assert body.count(old) == 1
        body = body.replace(old, new)
    assert text.count(original) == 1
    return text.replace(original, body)


def preserve_capsule_fma(text):
    body, _ = definition(text, 'lbColl_80006E58')
    original = body
    for name in ('closest_dist_sq', 'local_dist_sq'):
        old = (f'{name} =\n        (separation.z * separation.z) +\n'
               '        ((separation.x * separation.x) + (separation.y * separation.y));')
        assert body.count(old) == 1
        body = body.replace(old, f'{name} = fmaf(separation.z,separation.z,\n'
                            '        fmaf(separation.x,separation.x,separation.y*separation.y));')
    # Original DOL80007500..7538 closest points and8000771C/7730/7744
    # final contact interpolation use fmadds, as do both squared norms.
    for axis, start in (('x', 'hurt_start_copy.x'), ('y', 'hurt_start_y'),
                        ('z', 'hurt_start_z')):
        old = f'hit_closest->{axis} = (hit_delta.{axis} * hit_param) + hit_start_copy.{axis};'
        assert body.count(old) == 1
        body = body.replace(old, f'hit_closest->{axis} = fmaf(hit_delta.{axis},hit_param,hit_start_copy.{axis});')
        old = f'hurt_closest->{axis} = (axis.{axis} * hurt_param) + {start};'
        assert body.count(old) == 1
        body = body.replace(old, f'hurt_closest->{axis} = fmaf(axis.{axis},hurt_param,{start});')
        old = (f'out_contact_pos->{axis} =\n'
               f'        (contact_lerp * (hit_closest->{axis} - hurt_closest_{axis})) + hurt_closest_{axis};')
        assert body.count(old) == 1
        body = body.replace(old, f'out_contact_pos->{axis} = fmaf(contact_lerp,\n'
                            f'        hit_closest->{axis}-hurt_closest_{axis},hurt_closest_{axis});')
    assert text.count(original) == 1
    return preserve_capsule_projection_fma(text.replace(original, body))


def generate_fighter_hit(root, out, append, fall):
    ledger = ['research/target-test/native/build_fighter_hit.py']
    # Command handlers and loops come from the whole ftaction.c/lbcommand.c units.
    append(fall, 'src/melee/ft/ftcoll.c',
           ('ftColl_800768A0', 'ftColl_80076808', 'ftColl_8007ABD0',
            'ftColl_8007AC68', 'ftColl_8007AC9C'))
    append(fall, 'src/melee/lb/lbcollision.c', ('lbColl_CopyHitCapsule',))
    append(fall, 'src/melee/ft/ftcommon.c',
           ('ftCommon_80080484', 'ftCommon_CalcHitlag'))
    append(fall, 'src/melee/ft/ft_0881.c', ('ft_80088478', 'ft_80088828'))
    append(fall, 'src/melee/ft/ft_0DF0.c', ('ftCo_800DEEB8',))
    append(fall, 'src/melee/ft/kinds/ftCommon/ftCo_LandingAir.c',
           ('ftCo_LandingAir_EnterWithLag', 'ftCo_LandingAir_EnterWithMsidLag',
            'ftCo_LandingAir_Anim', 'ftCo_LandingAir_IASA',
            'ftCo_LandingAir_Phys', 'ftCo_LandingAir_Coll'))
    append(fall, 'src/melee/it/it_279C.c', ('it_8027B378', 'it_8027B4A4'))
    source = 'src/melee/ft/ft_0892.c'
    append(fall, source, ('ft_800898A8',))
    # The shared extractor recognizes struct/typedef returns; the original
    # accessor returns a union pointer. This typedef changes no representation.
    text = (root/source).read_text().replace('union Struct2070* ft_80089884',
                                           'NativeUnion2070* ft_80089884')
    body, line = definition(text, 'ft_80089884')
    with fall.open('a') as file:
        file.write('typedef union Struct2070 NativeUnion2070;\n'
                   f'#line {line} "{source}"\n{body}\n')
    collision = out/'projectile_collision.c'
    collision.write_text(preserve_capsule_fma(collision.read_text()))
    return [], ledger
