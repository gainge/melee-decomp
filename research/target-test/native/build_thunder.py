"""Bounded original aerial Thunder controls with explicit host pointer transport."""
from sdk_math import definition, enter


def generate_thunder(root, out, append):
    source='src/melee/ft/kinds/ftPikachu/ftpikachuspeciallw.c'
    path=out/'fighter_thunder.c'
    path.write_text('#include <melee/ft/fighter.h>\n#include <melee/ft/kinds/ftPikachu/types.h>\n')
    # Thunder's fighter callbacks compile whole with ftpikachuspeciallw.c.
    # Thunder's command handlers come from the whole ftaction.c unit.
    append(path,'src/melee/ft/ft_0899.c',('ft_8008A1B8',))
    append(path,'src/melee/ft/ft_084E.c',('ft_80084EEC',))
    # Original BB44/BB20 call only 72A3C/72A18 to set/clear JOBJ_HIDDEN.
    # This item's flags control drawing, with no gameplay/timing/RNG reader.
    # Keep this narrow reached output boundary without adding display graphs.
    with path.open('a') as f:
        f.write(thunder_visibility_output())
    append(path,'src/melee/it/itgroundcoll.c',('it_8026DA70',))
    text=path.read_text();body,_=definition(text,'it_8026DA70')
    guard='\n    if(!native_integrated_course||GET_ITEM(gobj)->kind!=It_Kind_Pichu_Thunder)native_fail("unsupported Thunder terrain collision scope");\n'
    path.write_text(text.replace(body,enter(body,guard)))
    return [str(path)],['research/target-test/native/build_thunder.py',source,'src/melee/ft/ft_0899.c','src/melee/ft/ft_084E.c','src/melee/ft/kinds/ftPikachu/types.h','src/melee/it/it_26B1.c','src/melee/it/it_2725.c','src/melee/it/itgroundcoll.c']


def thunder_visibility_output():
    return '''
#include <melee/it/types.h>
static void native_thunder_visibility_output(Item_GObj* object)
{
    Item* ip=object?object->user_data:NULL;
    if(!native_integrated_course||!ip||ip->kind!=It_Kind_Pichu_Thunder||!object->hsd_obj)
        native_fail("unsupported Thunder visibility output");
    /* Original leaves only set/clear JOBJ_HIDDEN recursively. */
}
void it_8026BB44(Item_GObj* object){native_thunder_visibility_output(object);}
void it_8026BB20(Item_GObj* object){native_thunder_visibility_output(object);}
'''
