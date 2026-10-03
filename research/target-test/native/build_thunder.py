"""Bounded original aerial Thunder controls with explicit host pointer transport."""
from sdk_math import definition, enter


def generate_thunder(root, out, append):
    source='src/melee/ft/kinds/ftPikachu/ftpikachuspeciallw.c'
    path=out/'fighter_thunder.c'
    path.write_text('#include <melee/ft/fighter.h>\n#include <melee/ft/kinds/ftPikachu/types.h>\n')
    names=('ftPk_SpecialLw_CheckProperty','ftPk_SpecialLw_80127608',
           'ftPk_SpecialLw_SetState_Unk0','ftPk_SpecialLw_SetState_Unk1',
           'ftPk_SpecialLw_8012765C','ftPk_SpecialLw_SpawnEffect',
           'ftPk_SpecialAirLw_Enter','ftPk_SpecialAirLwStart_Anim',
           'ftPk_SpecialAirLwStart_Phys','ftPk_SpecialAirLwStart_Coll',
           'ftPk_SpecialAirLwLoop0_Anim','ftPk_SpecialAirLwLoop0_Phys',
           'ftPk_SpecialAirLwLoop0_Coll','ftPk_SpecialLw_ChangeMotion_Unk00',
           'ftPk_SpecialLw_ChangeMotion_Unk02')
    append(path,source,names)
    text=path.read_text().replace('mv.pk.specialhi.x0','mv.pk.speciallw.x0').replace('mv.pk.specialhi.x4','mv.pk.speciallw.x4')
    original=(root/source).read_text()
    for name in names:
        body,line=definition(original,name)
        typed=body.replace('mv.pk.specialhi.x0','mv.pk.speciallw.x0').replace('mv.pk.specialhi.x4','mv.pk.speciallw.x4')
        guard='\n    Fighter* primary=GET_FIGHTER(gobj);\n    if(!native_caps.thunder||primary->kind!=Ft_Kind_Pichu||primary->player_idx||primary->is_sub_fighter)native_fail("unsupported aerial Thunder callback scope");\n'
        assert text.count(typed)==1
        text=text.replace(typed,enter(typed,guard))
    path.write_text(text)
    commands=out/'wait_command.c';text=commands.read_text()
    text=text.replace(' [7 ... 15] = native_unsupported_wait_command',' [7] = Command_07, [8] = Command_08, [9 ... 15] = native_unsupported_wait_command')
    text=text.replace(' [0] = ftAction_80071028,',' [0] = ftAction_80071028, [14] = ftAction_80071974, [42] = ftAction_80072C6C,')
    commands.write_text('void Command_08(CommandInfo*);\nvoid Command_07(CommandInfo*);\nvoid ftAction_80071974(Fighter_GObj*,CommandInfo*);\nvoid ftAction_80072C6C(Fighter_GObj*,CommandInfo*);\nvoid native_validate_thunder_goto(const CommandInfo*);\n'+text)
    command_source='src/melee/lb/lbcommand.c';body,line=definition((root/command_source).read_text(),'Command_07')
    body=enter(body,'\n    native_validate_thunder_goto(info);')
    with commands.open('a') as f:f.write(f'#line {line} "{command_source}"\n{body}\n')
    append(commands,'src/melee/lb/lbcommand.c',('Command_08',))
    append(commands,'src/melee/ft/ftaction.c',('ftAction_80071974','ftAction_80072C6C'))
    text=commands.read_text()
    for name in ('ftAction_80071974','ftAction_80072C6C'):
        body,_=definition(text,name)
        guard='\n    Fighter* subject=GET_FIGHTER(gobj);\n    if(!native_caps.thunder||subject->kind!=Ft_Kind_Pichu||subject->player_idx||cmd!=&subject->x3E4_fighterCmdScript||subject->anim_id!='+('317' if name.endswith('71974') else '316')+')native_fail("unsupported Thunder command callback scope");\n'
        if name == 'ftAction_80071974':
            guard='\n    Fighter* subject=GET_FIGHTER(gobj);\n    if(cmd!=&subject->x3E4_fighterCmdScript || !((native_caps.thunder&&subject->kind==Ft_Kind_Pichu&&subject->anim_id==317)||(subject->kind==Ft_Kind_Mario&&subject->anim_id==296)))native_fail("unsupported article throw command scope");\n'
        if name == 'ftAction_80072C6C':
            guard='\n    Fighter* subject=GET_FIGHTER(gobj);\n    if(cmd!=&subject->x3E4_fighterCmdScript || !((native_caps.thunder&&subject->kind==Ft_Kind_Pichu&&subject->anim_id==316)||(subject->kind==Ft_Kind_Mario&&(subject->anim_id==35||subject->anim_id==2||subject->anim_id==3))))native_fail("unsupported rotation command scope");\n'
        text=text.replace(body,enter(body,guard))
    commands.write_text(text)
    append(path,'src/melee/ft/ft_0899.c',('ft_8008A1B8',))
    append(path,'src/melee/ft/ft_084E.c',('ft_80084EEC',))
    # Original BB44/BB20 call only 72A3C/72A18 to set/clear JOBJ_HIDDEN.
    # This item's flags control drawing, with no gameplay/timing/RNG reader.
    # Keep this narrow reached output boundary without adding display graphs.
    with path.open('a') as f:
        f.write(thunder_visibility_output())
    append(path,'src/melee/it/itgroundcoll.c',('it_8026DA70',))
    text=path.read_text();body,_=definition(text,'it_8026DA70')
    guard='\n    if(!native_caps.thunder||GET_ITEM(gobj)->kind!=It_Kind_Pichu_Thunder)native_fail("unsupported Thunder terrain collision scope");\n'
    path.write_text(text.replace(body,enter(body,guard)))
    return [str(path)],['research/target-test/native/build_thunder.py',source,command_source,'src/melee/ft/ftaction.c','src/melee/ft/ft_0899.c','src/melee/ft/ft_084E.c','src/melee/ft/kinds/ftPikachu/types.h','src/melee/it/it_26B1.c','src/melee/it/it_2725.c','src/melee/it/itgroundcoll.c']


def thunder_visibility_output():
    return '''
#include <melee/it/types.h>
static void native_thunder_visibility_output(Item_GObj* object)
{
    Item* ip=object?object->user_data:NULL;
    if(!native_caps.thunder||!ip||ip->kind!=It_Kind_Pichu_Thunder||!object->hsd_obj)
        native_fail("unsupported Thunder visibility output");
    /* Original leaves only set/clear JOBJ_HIDDEN recursively. */
}
void it_8026BB44(Item_GObj* object){native_thunder_visibility_output(object);}
void it_8026BB20(Item_GObj* object){native_thunder_visibility_output(object);}
'''
