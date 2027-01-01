# Peach's techniques

What Peach can do that a route search has to know about, how each is known, and whether a
search can use it. It describes the game and the tools; nothing here is given to a search. A search
is led only by what its surveys measure ([course loop](course-loop.md)).

**How a thing is known:** *Dolphin* (a capture matched it), *native* (measured on the native engine, a
prediction until captured), *code* (read in the original source), *player* (told by the user, not yet measured).

## At a glance

| Technique | Known | A search today |
|---|---|---|
| Pull a turnip or a chosen item | Dolphin | can, and is led to one where a throw is worth it |
| Strong and tilt throws of turnips, Bob-ombs, Mr. Saturn | native; an air tilt in Dolphin | can, by the throw survey |
| Throw a Beam Sword | Dolphin | can, by the throw survey; on Luigi's course the 371 breaks three targets by one throw |
| Drop an item (Z alone, in the air) | native | can, by the throw survey |
| Boost throw | Dolphin | can: judged where it is while it can still throw, and allowed for in a plan |
| Catch a thrown item, or pick it up as it comes to rest | Dolphin, standing and in the air | does, and is led to one by a plan |
| Bomb-boost | Dolphin | can stumble on it; no survey looks for it |
| Hold an item through a boost | Dolphin | does, on a start with the holding rule |

## Items

Peach pulls on the ground only, 29 ticks from the press to acting again. A pull is a turnip unless the
RNG says otherwise. A steered origin chooses: Bob-omb, Mr. Saturn or Beam Sword
([steered RNG](native-plan.md#steered-rng)). Each flies its own way:

- **Turnip:** gone within about 150 ticks of every throw measured, none of which broke more than one target.
- **Bob-omb:** its own arc, and an explosion that also hits Peach.
- **Mr. Saturn:** bounces, and is often still on the course 700 ticks later.
- **Beam Sword:** bounces off floors and off what it hits, so one throw can break several targets over a long flight.
  One from a jump at the start of Luigi's course broke three in 91 ticks; another broke three over 214.
  Surveyed across that course, some throws break four or five.
  Its fall is right to the end of a long flight (*Dolphin*): on Samus's course one let go at tick 259 breaks 2 at 279 and 5 at 469.

**Landing.** The game destroys a thrown item as it first lands one time in four, and always on its fourth
throw. A steered Peach origin takes the first of these out. The draw is still made, so
a seed whose draws come out otherwise can take the code's place.

## Throws

Four directions, strong or tilt, on the ground or in the air, each with its own speed and angle. With a sword
A swings, so every throw of one is Z.

- **On the ground** the stick decides at once: sideways 24 to 62 of 80 is a tilt and 64 up is strong; up and
  down, 24 to 52 and 54 up. A full stick held for some ticks is no longer strong (four sideways and
  down, more upward).
- **In the air** a fresh stick of 24 or more is strong however far it is pushed. A tilt needs the direction held
  first (10 ticks was enough, 6 was not), except forward, which A gives with no direction.
- **Z with no direction** in the air lets the item fall without a throw.

Peach can act 23 ticks after a throw, long before most items have finished flying.

## Boost throw

An air dodge cut into a throw. The dodge moves Peach 2.8 units a tick, and a throw 1, 2 or 3 ticks after it
ends the dodge. She keeps the ground covered, up to about 7.5 units, and gets back the velocity she had before the dodge
instead of the dodge's helpless fall. On the fourth tick it is too late, and the dodge runs to its end.

**Up, it throws from higher than her jumps go** (*native*): out of the top of a double jump a sword's throw is pressed at 69.7 units over the floor with a dodge up three ticks before it, and at
62.1 without; 7.6 across, held sideways. On Samus's course a sword
thrown up from the start, caught in the air over it and thrown on takes targets 2 and 5 together in 4,006 of 46,080 ways tried, every one of them boosted. A search judged a dodge by the helpless fall it ends in, so it let go of every boost a tick before the throw.

**The C-stick is not needed** (code, and native with the main stick). The original (`ftCo_80095328`) reads a C-stick flick and a button with the main
stick in the same function and does the same with either. In RTA the C-stick spares the thumb a
change of direction between two frames; an input table has no such trouble. What the C-stick alone cannot do is a tilt:
it always throws strong.


**On the way up it is climb gained** (*native*, after the user). The throw hands back the speed she was rising at, so the 7.6 units stay under everything after: a boost throw out of the first jump, the double jump, a float across and the
parasol land her on the block beside the start of Fox's course, whose edge is 100 units over that floor. Of 18,000 timings 68 did, and none of as many without the throw, nor any of 4,320 by jumps and parasol alone, whose best took her feet to 7 units
under the edge. A plan counts it so.

## Bomb-boost

A Bob-omb thrown down from 4 to 16 units above a floor hits Peach after 11 to 13 ticks for 25% and
lifts her 15 to 22 units above it, with no stick held. Walls and influence on the launch are not measured.

**Quicker** (*native*): a jump and a double jump into a landing, the bomb let go between them, and the pull on landing. The hit comes 21 ticks from the jump and she
goes with the next item in hand. At 0% that carries her less far than running would. From 25% on it is far quicker than she climbs: 58 units up and 49 across by tick 63, and
from 50% some 60 up by tick 48. So the first boost is a loss and the ones after it pay.

**With the next item in hand.** Let the bomb fall (Z) late out of a hop, fast fall, and pull again on landing: it goes off as she
pulls, and she flies with the new item. The item is in her hand from the tick of the press, so any press before the
hit will do. One timing, on her own course: pull; a hop of one tick's press; Z 21 ticks on (14 from leaving the
ground); down held; pull 15 ticks after the Z, and the hit 6 later.

What can take the item from her (*Dolphin* for the first, *native* for the rest):

- **The roll:** 25 in 60 a hit, taken out by the [holding rule](native-plan.md#steered-rng). Without it 90 of 240 seeds lost the item.
- **It is a turnip.** A hit during a turnip's pull destroys the turnip, by no roll: 0 of 240 kept. A Bob-omb, Mr. Saturn or Beam Sword stays.
- Nothing else met. The first bomb does not set off a second in her hand.

**From 100% a launch in the air may be a roll of its own** (the original's `ftCo_8008DCE0`, 3 in 10): she spins
instead. She keeps the item and flies the same path at the same speed. How she meets a surface differs: of two hits compared, one came
to the same tick and place and one parted by 15 units after touching the course. It is left to the seed.

## Catching and picking up

**Forty ticks.** A press of A or Z takes nothing out of the air unless the one before it was over 40 ticks ago, whatever that did (*code*, *Dolphin*): the soonest is 41 after. A throw or an attack by the
[C-stick](native-plan.md#optional-c-stick) is no such press. A strong throw any of four ways can be the C-stick's, a tilt cannot. A search tells apart fighters that are still barred, by eights of ticks, and a plan reckons with it.

Standing, A takes a thrown item that is within reach; in the air, A or Z. Turnips, Mr. Saturn and Beam Swords all come back so (*native*). An item is still the
one it was: its throws are counted on, and a turnip's time runs on.

**A search does it unprompted.** On Samus's course the loop's 611 (*Dolphin*, `beam-peach-samus-486-01`) pulls three items and throws five times. One sword breaks 1 from a throw up, is taken
from the floor by the start 123 ticks later, breaks 8, is caught in the air beside 0 as it comes off 8, and breaks 0 and 7. Two pulls of 30 ticks are saved.

**How a search comes to one.** Z and A are among its buttons, and an item once in hand counts for what it can be thrown at. Before that only a plan tells of it: `throw_plan.py`
follows each item it would throw and has the fighter meet it where it can, and a search held to the plan is led there while the item is out. Without a plan a fighter with nothing in
hand is priced a pull away from every throw, however near its sword is coming down.

**Something else in the meantime** (*Dolphin*). A sword thrown up from the start of Samus's course is some 90 ticks in coming down. The user's run (`user-order-peach-samus-394-01`) pulls a turnip meanwhile and boost throws it
at 6 on the way up, so that Peach meets the sword 14 units higher and throws it on 24 ticks sooner than the loop's 7.20, which threw its second item standing. A plan reckons such a throw by the climb it leaves her.

## IBG

Without the glitch a hit leaves her intangible for a while, and a second Bob-omb does nothing. With it bomb-boosts can follow one another (*code*). Items fly the same either way: 600 surveyed throws of four
items on Fox's course, on one seed, gave the same flights. The seed is another with the glitch, and with it what an unsteered pull gives: on Fox's course the first is a Beam Sword.

## Open

- Do throw angles follow the stick within a direction?
- A bomb-boost off a wall.
- Catching a Bob-omb.
