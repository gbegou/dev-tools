# Reentry trajectory strategy

Working notes, updated as the discussion goes. Nothing here is implemented yet; the mapping
onto numbat and kord is still to be done (see [Open points](#open-points)).

## Goal

Compute the 6-DOF reentry trajectory of a hypersonic body, with its wall temperature history,
and disperse it by draws.

- Body: axisymmetric, spinning, no control surfaces, no ablation. Some probes are at given azimuths,
  so the roll angle of the wind matters for what they see.
- Entry conditions are given outside the atmosphere.
- Tools: numbat (Newtonian solver in progress, 1D heat equations), kord, a CFD solver, a
  flight mechanics solver.

## Flight regimes

| Regime | Aerodynamics | Wall |
|---|---|---|
| No aerodynamics | none | fixed temperature |
| Laminar | CFD, laminar | CFD and 1D heat equations |
| Turbulent | CFD, turbulent | CFD and 1D heat equations |

First step: two fixed altitudes separate the three regimes, $Z_{aero}$ (aerodynamic onset)
and $Z_{tr}$ (transition).

Later: transition by N factors. The critical $N$ becomes a drawn parameter, and the transition
front moves forward along the body instead of switching at one altitude. Two choices are made
now so that this costs nothing later:

- the laminar and turbulent databases overlap over a band around $Z_{tr}$, and are blended by
  a transition location $x_{tr}$ (in the first step, $x_{tr}$ jumps from the base to the nose
  at $Z_{tr}$);
- heat flux is stored by station, not as an integrated value.

## Aerodynamic model

### Inputs and outputs

Kriging inputs: Mach number, altitude $Z$, total incidence $\alpha_T$. The roll angle $\phi$
of the wind is not an input: it is removed by a rotation (next section), so that CFD runs on
half the geometry at $(\alpha_T, 0)$.

Outputs: $C_A$, $C_N'$, $C_m'$ in the incidence plane, and the surface fields the heat
equations need.

Laminar and turbulent results are two separate surrogates. One surrogate across $Z_{tr}$
would have to fit a jump.

### Conversion from $(\alpha_T, \phi)$

Body axes: $x$ forward, $y$ right, $z$ down. $(u, v, w)$ is the velocity relative to the air
(Earth rotation and wind included), in body axes.

$$\alpha_T = \operatorname{atan2}\left(\sqrt{v^2 + w^2},\, u\right), \qquad \phi = \operatorname{atan2}(v, w)$$

so that $\phi = 0$ is a pure positive incidence, and

$$\tan\alpha = \tan\alpha_T \cos\phi, \qquad \sin\beta = \sin\alpha_T \sin\phi$$

$\alpha_T$ is in $[0, \pi]$ and is never negative: the side is carried by $\phi$. The CFD
incidence is the trajectory's $\alpha_T$.

Forces and moments in body axes, from the incidence-plane coefficients:

$$C_Y = -C_N' \sin\phi, \qquad C_N = C_N' \cos\phi$$

$$C_m = C_m' \cos\phi, \qquad C_n = -C_m' \sin\phi, \qquad C_l = 0$$

Surface fields: a body-fixed point at azimuth $\theta$ (same origin and sense as $\phi$) is
on the CFD meridian

$$\theta' = \theta - \phi$$

measured from the windward meridian. The half geometry covers $[0, \pi]$; scalars ($p$, $q_w$,
$T$) are even in $\theta'$, the azimuthal shear component is odd.

Points to check when this is coded:

- signs against the flight mechanics solver's conventions, and the CFD axes (often $x$ aft,
  $z$ up): a wrong freestream direction mirrors the probe lookup;
- $\phi$ is undefined at $\alpha_T = 0$: use the unit vector $(v, w)/\sqrt{v^2 + w^2}$, and
  krige $C_N'/\sin\alpha_T$;
- verification: a full-geometry Newtonian run at $(\alpha, \beta)$ against the rotated
  $(\alpha_T, 0)$ result.

### Damping

Steady CFD gives no damping derivatives. First estimate from the Newtonian solver, with a
wide uncertainty factor. For an axisymmetric body $C_{m_q} = C_{n_r}$, applied in body axes
without conversion.

## Workflow

1. Initial design of experiments in (Mach, $\alpha_T$, $Z$), with the regime set by $Z_{tr}$
   and a fixed wall temperature.
2. Kriging of the coefficients, then a first nominal trajectory.
3. Infill around the trajectory (TAME, trajectory assisted metamodel enrichment), new
   trajectory, until the nominal trajectory is converged.
4. CFD points on the converged nominal trajectory, with weak thermal coupling: the 1D heat
   equations give the wall temperature history, the CFD is run again with it.
5. Dispersion by draws.

## Thermal model

- Before $Z_{aero}$: fixed wall temperature.
- After: 1D heat equations on body-fixed points. The flux at a point is looked up at
  $\theta - \phi(t)$, so a point alternates between windward and leeward when the body rolls
  or cones, and the wall temperature is not symmetric about the wind plane.
- Proposed, not decided: tabulate a heat transfer coefficient,

  $$q_w = C_H\,(h_{aw} - h_w)$$

  so that the heat equations are integrated along any drawn trajectory without new CFD.

## Wall temperature and quasi-steady flow

Proposals under discussion, not decided.

The wall temperature at a flight state depends on the trajectory that led to it, so the
coefficients are not a function of (Mach, $\alpha_T$, $Z$) alone. The flow itself stays
quasi-steady: it adjusts to the instantaneous wall temperature much faster than the wall heats.
The memory is in the wall, and it is carried by the heat equations, integrated with the
trajectory. Two ways to keep the kriging independent of the trajectory:

- wall temperature as a surrogate input: a reference wall temperature in the design, and a
  sensitivity of the coefficients to one representative wall temperature (a few points
  computed at two wall temperatures). The trajectory evaluates the surrogate with the
  temperature its own heat equations give;
- wall temperature of the nominal trajectory, $T_{w,nom}(Z)$, used for the whole design: the
  dispersed trajectories are assumed to heat the wall like the nominal one.

For the heat flux, $q_w = C_H\,(h_{aw} - h_w)$ carries the local wall temperature explicitly;
the effect of the upstream wall temperature on the boundary layer is neglected.

Decided: measure first the sensitivity of $C_A$ and of the centre of pressure to the wall
temperature, at a high-altitude point (viscous interaction) and near peak heating. If it is
below the CFD uncertainty factors, the fixed temperature stays.

Transition by N factors depends strongly on the wall temperature: this coupling comes back
with that step.

## Points on the nominal trajectory

Proposal under discussion. $\alpha_T$ oscillates many times along the trajectory, so
instantaneous points would sample the oscillation at random. Instead:

- stations in (Mach, $Z$) along the trajectory, denser around peak heating and $Z_{tr}$;
- at each station, a few $\alpha_T$ values spanning the local oscillation envelope
  (the flux is not linear in $\alpha_T$, so the mean incidence is not enough);
- the heat equations are integrated in time with the true $\alpha_T(t)$ and $\phi(t)$,
  interpolating in this tube.

## Spin

The body spins. Consequences, to be checked with numbers:

- $\phi$ sweeps all azimuths, so the wall temperature sent back to the half-geometry CFD is
  the roll average, an axisymmetric $T_w(x)$;
- if the spin period is short against the wall's thermal response time, every point of a
  station sees the roll-averaged flux, and the heat equations depend on $x$ only. The probes'
  azimuth then matters only through a ripple at the spin frequency. Both time scales are to be
  compared along the trajectory;
- failure case: roll resonance with lock-in (the spin rate meets the pitch frequency as the
  dynamic pressure rises) keeps one meridian windward. The incidence grows and the roll
  average no longer holds. The 6-DOF draws with mass asymmetries will show how often it
  happens;
- the CFD wall does not rotate (a rotating wall breaks the symmetry of the half geometry):
  Magnus terms are neglected, or added from another source with an uncertainty factor;
- the spin history needs a roll damping $C_{l_p}$ and the roll torque of the asymmetries,
  neither given by the steady CFD.

## Adaptive grids

The CFD uses adaptive mesh refinement: the wall grid is large and differs from one run to
the next. No wall field is exchanged on a CFD grid. Proposals under discussion:

- wall temperature given to the CFD: a uniform value, or a profile $T_w(s)$ along the
  curvilinear abscissa (the roll average is axisymmetric), evaluated by the solver on whatever
  grid it has. To check: the solver accepts a tabulated profile as a wall condition;
- wall temperature in the surrogate: one scalar (the uniform value, or the level of a profile
  of fixed shape), never a field;
- CFD wall results: interpolated after each run onto a fixed support in $(s, \theta')$, the
  same for every run, then roll-averaged to a profile in $s$ when the spin allows it. The field
  surrogate is built on this support;
- sensitivity to the wall temperature: the second temperature is run on the frozen adapted
  grid of the first, so that the difference is not grid noise;
- adaptation makes the coefficients slightly noisy from one run to the next: kriging with a
  nugget, not an exact interpolation.

## Dispersion

Drawn parameters, by kind:

- entry conditions and atmosphere;
- mass asymmetries (centre-of-gravity offset, products of inertia, trim incidence): for an
  axisymmetric body they are what makes the 6-DOF dispersion;
- surrogate error: one conditional realisation of the Gaussian process per trajectory, never
  independent draws at each time step;
- CFD model error: uncertainty factors on the coefficients, drawn once per trajectory; the
  centre of pressure is drawn rather than $C_m$ independently of $C_N$;
- later: transition N factors.

## Open points

- Criteria behind $Z_{aero}$ and $Z_{tr}$ (dynamic pressure or Knudsen number, a Reynolds
  criterion), and the width of the laminar and turbulent overlap.
- Rarefied regime between no aerodynamics and continuum laminar: Newtonian with a bridging
  function, or neglected.
- Value of the fixed wall temperature in the first design, and sensitivity of the forces to
  it.
- Wall temperature in the surrogate: input with a sensitivity, nominal history, or fixed
  (after the sensitivity is measured).
- Step 4: number of stations and of $\alpha_T$ values per station; convergence criterion of
  the coupling.
- TAME: convergence criterion of the nominal trajectory, and infill criterion once the
  trajectories are dispersed.
- Newtonian results as the kriging trend (co-kriging) or only for the first trajectory.
- Entry attitude fixed or dispersed.
- Spin: ratio of the spin period to the wall's thermal response time; source of $C_{l_p}$
  and of the Magnus terms; treatment of roll resonance.
- Output of interest (impact dispersion, wall temperature at the probes, thermal sizing).
- Mapping of each step onto numbat and kord, once they are attached to a session.
