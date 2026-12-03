# Brute-Forcing Optimizations in SSBM Break the Targets (BTT)

> **Archived 2026-12-02.** A conceptual essay on brute-force search for Break the
> Targets, added 2026-10-12 alongside the first route trimming and never linked from
> the working documents. The approaches the project took, and their verdicts, are in
> [route search](../navigation-search.md).

## Executive Summary

This document outlines a conceptual framework and architectural strategy for applying stochastic search and brute-forcing techniques—inspired by the _Super Mario 64_ "scattershot" methodology—to _Super Smash Bros. Melee_ (SSBM) Break the Targets (BtT) tool-assisted speedruns (TAS).

Unlike point-A-to-point-B traversal problems, SSBM BtT is a **combinatorial graph-traversal problem embedded within a continuous physics space**. Achieving optimal completion times requires navigating a 10-target state graph ($10! = 3,628,800$ nominal orderings), managing projectile travel latency, exploiting engine-specific interactions, and evaluating sub-frame input timing.

---

## 1. Mathematical & State Representation

### 1.1 Core State Vector

To avoid tracking redundant or unpromising paths, game state must be compressed into a deterministic vector $S$:

$$S = \big(\mathbf{B}, \mathbf{p}_{\text{char}}, \mathbf{v}_{\text{char}}, \text{action\_state}, \text{subframe\_timer}, \{\mathbf{P}_{\text{proj}}\}\big)$$

Where:

- $\mathbf{B} \in \{0, 1\}^{10}$: Target bitmask representing unbroken ($0$) and broken ($1$) targets ($2^{10} = 1,024$ total bitmask states).
- $\mathbf{p}_{\text{char}}, \mathbf{v}_{\text{char}} \in \mathbb{R}^3$: Character position and velocity vectors.
- $\text{action\_state} \in \mathbb{Z}$: Active internal engine state (e.g., `SquatWait`, `AirDodge`, `AttackAirF`).
- $\text{subframe\_timer}$: Ground/air transition counters, L-cancel windows, hitlag counters.
- $\{\mathbf{P}_{\text{proj}}\}$: Array of active projectiles: $\mathbf{P}_i = (\mathbf{p}_i, \mathbf{v}_i, \text{type}, \text{lifetime}, \text{hitbox\_active})$.

### 1.2 Pareto Dominance Criteria

A state $S_1$ **dominates** $S_2$ under the exact same target bitmask $\mathbf{B}$ if:

1. $t(S_1) \le t(S_2)$ (Frame elapsed time is equal or less).
2. $\mathbf{v}_{\text{char}}(S_1) \cdot \hat{\mathbf{d}}_{\text{next}} \ge \mathbf{v}_{\text{char}}(S_2) \cdot \hat{\mathbf{d}}_{\text{next}}$ (Kinematic potential toward remaining target clusters is superior or equal).
3. Resource state (double jump available, active projectiles in flight) of $S_1$ is a superset of $S_2$.

Dominated states are pruned to limit exponential explosion.

---

## 2. Decoupled Two-Tier Architecture

Directly mutating 8-bit controller inputs ($X, Y$ analog axes, buttons) frame-by-frame across a multi-hundred-frame run creates a search space that is too large for pure random exploration. A two-tiered architecture resolves this limitation:

```
┌──────────────────────────────────────────────────────────────┐
│                  Tier 1: Macro Routing Engine                │
│  - Traverses 10-bit Target Bitmask Directed Acyclic Graph     │
│  - Models coarse target reachability & line-of-sight bounds   │
│  - Tracks deferred projectile hit claims                      │
└──────────────────────────────┬───────────────────────────────┘
                               │ Candidate Routes (Top-K)
                               ▼
┌──────────────────────────────────────────────────────────────┐
│               Tier 2: Micro Scattershot Engine               │
│  - Mutates Action Primitives (Wavelands, Shield Drops, etc.)  │
│  - Executes parallel simulation runs via Headless Melee Core │
│  - Applies sub-frame analog gradient adjustments             │
└──────────────────────────────────────────────────────────────┘
```

### 2.1 Tier 1: Macro-Planner (Target DAG & Routing)

- **Deferred Target Claims:** When a character fires a long-range projectile (e.g., Link/Young Link boomerang, Fox laser, Samus missile), the target $T_i$ is flagged with a expected future destruction frame $t_{\text{claim}}$. The macro-planner treats $T_i$ as **provisionally cleared**, allowing character movement vectors to redirect toward target $T_j$ without waiting for $T_i$ to break.
- **Coarse Kinematic Graph:** Edge weights between targets $T_a \to T_b$ are estimated using character-specific max air/ground speeds, aerial mobility, and projectile speeds.

### 2.2 Tier 2: Micro-Engine (Scattershot Input Mutation)

- **Action Abstractions:** Search space is sampled via high-level action primitives rather than raw controller inputs, e.g.:
    - Optimal Waveland at angle $\theta$
    - Shield Drop / Fast Fall / L-Cancel
    - Full-drift aerial / Pivot / Dash Dance turn
- **Stochastic Mutations:** Inputs are mutated by perturbing execution timing ($\pm 1 \text{ to } 3 \text{ frames}$), adjusting analog stick angles, or inserting alternative action primitives at decision nodes.

---

## 3. Physics & Engine Exploit Fitness Functions

To surface non-obvious optimizations, the fitness evaluator must reward engine quirks unique to _Melee_, for consideration:

1. **Hitlag Overlap:**
   Hitting multiple targets within the active window of a single hitbox processes hitlag frames **concurrently**. The engine deducts execution penalty frames when $T_i$ and $T_j$ share a hitlag phase.
2. **Environmental & Self-Damage Boosts:**
   Taking intentional knockback (e.g., from stage hazards like flippers or burners) with proper Directional Influence (DI) and Smash DI (SDI) can yield movement vectors exceeding standard character velocity limits.
3. **No-Impact Lands (NIL) & Autocancels:**
   Landing on a platform precisely as vertical velocity reaches $\le 0$ bypasses landing lag entirely. The evaluator assigns high weight to trajectories intersecting platform thresholds near zero vertical velocity.

---

## 4. Mitigating Local Minima

| Technique              | Description                                                                                  | Application in BtT                                                                                                     |
| :--------------------- | :------------------------------------------------------------------------------------------- | :--------------------------------------------------------------------------------------------------------------------- |
| **Novelty Search**     | Scores trajectories based on spatial and state diversity rather than pure time minimization. | Preserves "counter-intuitive" paths (e.g., firing a projectile in the opposite direction of the character's movement). |
| **Bitmask Geofencing** | Introduces temporary volumetric barriers or target exclusions.                               | Prevents early hyper-optimization of locally fast 3-target sequences that ruin global routing.                         |
| **Backward Chaining**  | Performs reverse reachability analysis from hard-to-reach or terminal targets.               | Generates backward target-destruction cones that intersect forward-generated trajectories from stage spawn.            |

---

## 5. Proposed Technical Stack & Implementation Roadmap

1. **Simulation Layer:** Custom headless binding around core gameplay Dolphin with state restoration / granular control over state
2. **Macro Search Layer:** A\* or Monte Carlo Tree Search (MCTS) operating on the $2^{10}$ target bitmask layer.
3. **Micro Search Layer:** Genetic Algorithm (GA) or Stochastic Hill Climbing mutating action sequences and analog angles.
4. **Validation Pipeline:**
    - Export candidate solutions to `.dtm` formats for verification on Dolphin.

---

_Document prepared for automated verification, cross-agent evaluation, and algorithm implementation._
