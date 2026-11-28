/* Shared article output boundaries and the read-only course observations.
 * Articles themselves are converted by article_generic.c. */
#include "host.h"
#include "projectile_native.h"
#include "native_fighter.h"
#include <string.h>
#include <stdio.h>
#include <melee/ft/fighter.h>
#include <melee/ft/ftlib.h>
#include <melee/ft/ftparts.h>
#include <melee/it/item.h>
#include <melee/it/it_3F2F.h>
#include <melee/it/kinds/itpikachutjoltground.h>
#include <melee/lb/types.h>
#include <melee/gr/types.h>
#include <melee/gr/ground.h>
#include <melee/gr/stage.h>
#include <melee/pl/player.h>
#include <sysdolphin/baselib/gobj.h>
#include <sysdolphin/baselib/gobjplink.h>
#include <sysdolphin/baselib/jobj.h>
#include "quiet_calls.h"

/* plbonuslib.c: pl_8003EB30 updates cumulative bonus damage, victim tables,
 * and a bonus no-hit counter. This bounded target victim (slot6) has no
 * gameplay, timing, or shared RNG dependency on those output statistics. The
 * original skips a hit whose attacker is its victim (Link's own bomb). */
void pl_8003EB30(float damage, int player, int sub, int victim,
                 int victim_sub, int attack)
{
    (void) attack;
    if (!native_integrated_course || !isfinite(damage) || damage < 0.f ||
        player != 0 || sub != 0 || (victim != 6 && victim != player) || victim_sub != 0)
        native_fail("unsupported projectile bonus output callback");
}

/* Read-only target/item/fighter observations share this source-owned include. */
#include "course_target.inc"

/* An article can be made and destroyed inside one tick (a fireball fired into a flipper), leaving its
 * address in the victims of what it struck without ever standing in a tick's item list. */
void native_projectile_created(const Item* ip)
{
    if (native_integrated_course) remember_item(ip);
}
