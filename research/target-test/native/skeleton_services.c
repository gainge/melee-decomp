/* Only null render/constraint objects are supported by this skeleton component.
 * These null cases match the original APIs. Non-null calls and drawing trap. */
#include "host.h"
#include <dolphin/mtx.h>
#include <sysdolphin/baselib/displayfunc.h>
#include <sysdolphin/baselib/dobj.h>
#include <sysdolphin/baselib/jobj.h>
#include <sysdolphin/baselib/robj.h>

static void require_null(const void* object)
{
    if (object) native_fail("unsupported non-null render/constraint service");
}

HSD_DObj* HSD_DObjLoadDesc(HSD_DObjDesc* d) { require_null(d); return NULL; }
void HSD_DObjRemoveAll(HSD_DObj* d) { require_null(d); }
void HSD_DObjAnimAll(HSD_DObj* d) { require_null(d); }
void HSD_DObjResolveRefsAll(HSD_DObj* d, HSD_DObjDesc* desc)
{ require_null(d); require_null(desc); }
void HSD_DObjReqAnimAllByFlags(HSD_DObj* d, f32 frame, u32 flags) { require_null(d); }
void HSD_DObjRemoveAnimAllByFlags(HSD_DObj* d, u32 flags) { require_null(d); }

/* Joint constraints (RObj) compile whole from robj.c (whole_units.py). */

void HSD_JObjMakePositionMtx(HSD_JObj* j, Mtx v, Mtx p)
{
    /* Original displayfunc.c ordinary branch; billboard output is outside the
     * present model data and must be linked before it can execute. */
    if (j->flags & JOBJ_BILLBOARD_FIELD)
        native_fail("unsupported billboard position matrix");
    MTXConcat(v, j->mtx, p);
}
void HSD_JObjDispSub(HSD_JObj* j, Mtx v, Mtx p, HSD_TrspMask mask, u32 mode)
{ native_fail("unsupported joint drawing"); }
