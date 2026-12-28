/* Dynamics chains (lb_8001044C): the spring joints of capes, dresses, hair and tails.
 *
 * Stepping them is up to a third of a fighter's tick, and most are only drawn. A fighter's
 * chain is stepped where gameplay can read its joints and left at its last pose where nothing
 * does: a chain with a rider (a hurt capsule, a body-collision joint, a part named by code or
 * a part an item is held at) is kept. Fox's tail is one, and course flippers strike it.
 *
 * Which joints a move's hitboxes use is in its scripts, not in the fighter, so the rule cannot
 * see them; test_chains.py checks every archive's scripts against it. Should any position be
 * asked of a skipped chain all the same, the run stops: lb_8000B1CC is how hit and hurt
 * capsules, body collision and held items find a joint.
 *
 * Chains of items and courses are stepped as they are. */
#include "host.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftdynamics.h>
#include <melee/ft/types.h>
#include <melee/lb/lb_00B0.h>
#include <melee/lb/lb_00F9.h>
#include <melee/lb/lbcollision.h>
#include <melee/lb/types.h>
#include <sysdolphin/baselib/jobj.h>

enum { CHAINS = 4 * Ft_Dynamics_NumMax, SLOTS = 512, NAMED = 0x36 };

typedef struct {
    const DynamicsDesc* desc;
    const struct DynamicsData* data;
    bool kept;
} Chain;

static Chain chains[CHAINS];
static unsigned chain_count;
static const HSD_JObj* skipped[SLOTS];      /* an open-addressed set of the skipped chains' joints */
static unsigned skipped_count;
static Fighter* stepping;                   /* whose chains are being stepped; NULL for an item's or a course's */

static unsigned slot_of(const HSD_JObj* jobj)
{
    return (unsigned) (((uintptr_t) jobj * UINT64_C(0x9E3779B97F4A7C15)) >> 32) % SLOTS;
}

static bool is_skipped(const HSD_JObj* jobj)
{
    for (unsigned at = slot_of(jobj); skipped[at]; at = (at + 1) % SLOTS)
        if (skipped[at] == jobj) return true;
    return false;
}

static void skip(const HSD_JObj* jobj)
{
    if (is_skipped(jobj)) return;
    if (++skipped_count > SLOTS / 2) native_fail("too many joints on skipped dynamics chains");
    unsigned at = slot_of(jobj);
    while (skipped[at]) at = (at + 1) % SLOTS;
    skipped[at] = jobj;
    for (const HSD_JObj* child = jobj->child; child; child = child->next) skip(child);
}

static bool on_chain(const HSD_JObj* jobj, const HSD_JObj* root)
{
    for (; jobj; jobj = jobj->parent)
        if (jobj == root) return true;
    return false;
}

static bool part_on_chain(const Fighter* fp, unsigned part, const HSD_JObj* root)
{
    return part < ftPartsTable[fp->kind]->parts_num && on_chain(fp->parts[part].joint, root);
}

static bool has_rider(const Fighter* fp, const HSD_JObj* root)
{
    for (unsigned i = 0; i < fp->hurt_capsules_len; i++)
        if (on_chain(fp->hurt_capsules[i].capsule.bone, root)) return true;
    const ECBSource* body = &fp->coll_data.ecb_source;
    if (body->kind == ECBSource_JObj) {
        if (on_chain(body->x4.x0.x108_joint, root)) return true;
        for (unsigned i = 0; i < ARRAY_SIZE(body->x4.x0.x10C_joint); i++)
            if (on_chain(body->x4.x0.x10C_joint[i], root)) return true;
    }
    for (unsigned i = 0; i < NAMED; i++)
        if (part_on_chain(fp, ftPartsTable[fp->kind]->part_to_joint[i], root)) return true;
    return part_on_chain(fp, fp->ft_data->x8->x10, root) || part_on_chain(fp, fp->ft_data->x8->x11, root);
}

/* BTT_CHAINS is for test_chains.py: "report" writes each chain and its verdict to stderr;
 * "skip" also skips the chains with riders, which the next position asked of one must stop. */
static bool judged(const Fighter* fp, const HSD_JObj* root)
{
    const char* test = getenv("BTT_CHAINS");
    bool kept = has_rider(fp, root);
    if (!test) return kept;
    fprintf(stderr, "dynamics chain: kind %d kept %d parts", (int) fp->kind, kept);
    for (unsigned part = 0; part < ftPartsTable[fp->kind]->parts_num; part++)
        if (part_on_chain(fp, part, root)) fprintf(stderr, " %u", part);
    fputc('\n', stderr);
    return kept && strcmp(test, "skip") != 0;
}

static bool is_kept(const DynamicsDesc* desc)
{
    unsigned at = 0;
    while (at < chain_count && chains[at].desc != desc) at++;
    /* A chain is judged once, and again only if it is rebuilt on other joints (Kirby's hats). */
    if (at < chain_count && chains[at].data == desc->data) return chains[at].kept;
    if (at == CHAINS) native_fail("too many fighter dynamics chains");
    if (at == chain_count) chain_count++;
    const HSD_JObj* root = desc->data->desc.lb_unk0.jobj;
    chains[at] = (Chain) {desc, desc->data, judged(stepping, root)};
    if (!chains[at].kept) skip(root);
    return chains[at].kept;
}

void __real_ftCo_8009E0A8(Fighter_GObj*);
void __wrap_ftCo_8009E0A8(Fighter_GObj* gobj)
{
    stepping = GET_FIGHTER(gobj);
    __real_ftCo_8009E0A8(gobj);
    stepping = NULL;
}

void __real_lb_8001044C(DynamicsDesc*, void*, int, float, bool, Fighter_Part, int, bool);
void __wrap_lb_8001044C(DynamicsDesc* desc, void* colliders, int count, float y, bool floor, Fighter_Part part,
                        int first, bool ground)
{
    /* A step also brings the joint its chain hangs from up to date. Skipping leaves that to whoever
     * reads the joint next: a joint's matrix is brought up to date by each of its readers but
     * ftCo_8009CB40, which copies only a chain's own. */
    if (stepping && desc && desc->data && !is_kept(desc)) return;
    __real_lb_8001044C(desc, colliders, count, y, floor, part, first, ground);
}

void __real_lb_8000B1CC(HSD_JObj*, Vec3*, Vec3*);
void __wrap_lb_8000B1CC(HSD_JObj* jobj, Vec3* offset, Vec3* out)
{
    if (skipped_count && is_skipped(jobj)) native_fail("position asked of a skipped dynamics chain");
    __real_lb_8000B1CC(jobj, offset, out);
}

/* The body's extents (cpu.x55C to x568) are read by computer players alone, which are out of
 * scope. Bringing the hurt capsules up to date is kept: it leaves their joints' matrices as of
 * the end of the hit phase, and ftCo_8009CB40 copies a tail's from there when a move hands the
 * tail back to its chain. */
void __wrap_ftCo_800A0DA4(Fighter* fp)
{
    for (unsigned i = 0; i < fp->hurt_capsules_len; i++) lbColl_800083C4(&fp->hurt_capsules[i].capsule);
}
