# Reentry trajectory strategy

Working notes, updated as the discussion goes. Nothing here is implemented yet; the mapping
onto numbat and kord is still to be done (see [Open points](#open-points)).

## Goal

Compute the 6-DOF reentry trajectory of a hypersonic body, with its wall temperature history,
and disperse it by draws.

- Body: axisymmetric with a cylinder-flare junction, spinning, no control surfaces, no ablation. Some probes are at given azimuths,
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

## Regime criteria

Decided: one upper limit $Z_{aero}$; $Z_{tr}$ is set outside these notes. The criteria below
are kept as checks. The threshold values quoted are orders of magnitude,
unchecked against a source.

### Upper limit

One altitude $Z_{aero}$: above it no aerodynamics and a fixed wall temperature, below it the
laminar CFD. Three thresholds are behind it, and one altitude has to satisfy them together:
low enough for the continuum, high enough that what is neglected above is small:

- moments: where the attitude starts to feel the air. The density grows exponentially (scale
  height $H$), so what was accumulated above an altitude is about what the last scale height
  gives. The pitch frequency times the time spent in one scale height is small:

  $$\frac{\bar q\, S L\, |C_{m_\alpha}|}{I} \left(\frac{H}{V \sin\gamma}\right)^2 = \varepsilon
  \quad\Longrightarrow\quad
  \rho(Z_{aero}) = \frac{2\, \varepsilon\, I \sin^2\gamma}{S L\, |C_{m_\alpha}|\, H^2}$$

  with $I$ the transverse inertia and $\gamma$ the flight path angle. The velocity cancels.
  The same argument on the drag gives $\rho\, S\, C_D\, H / (2 m \sin\gamma) = \varepsilon$, a
  lower altitude;
- continuum: where the CFD replaces the Newtonian solver with a bridging function, on a
  Knudsen number based on the body length (about $10^{-2}$);
- heating: where the fixed wall temperature ends. The free-molecular flux
  $\tfrac12 \rho V^3$ bounds the heat flux; over one scale height it raises the wall
  temperature by less than a tolerance.

Check on step 0, where the Newtonian aerodynamics start at the entry point: the attitude and
the wall temperature at $Z_{aero}$ against their values without aerodynamics. If they differ
by more than the tolerance, the moment or heating altitude is above the continuum one, and a
single limit loses something.

### Transition

$Z_{tr}$ is managed outside these notes. Remarks kept for the record:

- criterion: $Re_\theta / M_e$ at the end of the cylinder, from the laminar boundary layer on
  the nominal trajectory (a few hundred). With the flare, what matters first for the forces is
  the junction: a separated shear layer goes turbulent at a lower Reynolds number than an
  attached boundary layer, so the attached criterion gives a late (low) $Z_{tr}$;
- no single $Z_{tr}$ is conservative: an early transition is the severe case for the heat
  flux, a late one for the static margin (a laminar separation is longer and the flare less
  efficient). The first step flies both a high and a low $Z_{tr}$;
- these two altitudes are the limits of the laminar and turbulent overlap;
- $Z_{tr}$ depends on the trajectory: it is evaluated on the step 0 trajectory and once more
  on the converged nominal one.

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

Steady CFD gives no damping derivatives. For an axisymmetric body $C_{m_q} = C_{n_r}$, applied
in body axes without conversion. Proposals under discussion:

- sensitivity first: step 0 trajectories with the Newtonian $C_{m_q}$ multiplied by 0, 1 and
  3, and $C_{l_p}$ by 0 and 1. If the outputs of interest do not move, the Newtonian values
  with an uncertainty factor are enough and nothing below is paid for;
- $C_{m_q} + C_{m_{\dot\alpha}}$: the Newtonian solver gives the dependence on (Mach,
  $\alpha_T$, $Z$), without the lag of the flare separation. Decided: no forced pitch
  oscillation in CFD for now (budget). The Newtonian value carries a drawn uncertainty
  factor, wide enough to reach an undamped flare; its bounds are set from the sensitivity
  runs and from published data on cone-cylinder-flare bodies, to be found. Kept for later: a
  forced oscillation stays in the wind plane, so the half geometry would hold; points from
  peak dynamic pressure down, where a loss of damping shows;
- Newtonian $C_{m_q}$: a wall point at $\mathbf r$ from the centre of gravity sees the air at
  $\mathbf V - \boldsymbol\omega \times \mathbf r$, and $C_p = K\,(\mathbf V_{rel} \cdot \mathbf n)^2 / V^2$
  on the faces the air reaches. To first order in the pitch rate, with $\hat{\mathbf u}$ the
  direction of the air's velocity and $\mathbf n$ the outward normal,

  $$C_{m_q} = \frac{4K}{S L^2} \int_{windward} (\hat{\mathbf u} \cdot \mathbf n)\, \left[(\mathbf r \times \mathbf n)_y\right]^2 dS$$

  always negative, since $\hat{\mathbf u} \cdot \mathbf n < 0$ there. Derived here, to be
  checked against a closed form (sharp cone) and against a finite difference of the solver
  run with a pitch rate;
- $C_{l_p}$: for an axisymmetric body it is wall friction alone. Estimate from the steady
  CFD friction, the azimuthal shear being the axial one times $p\,r/u_e$; unchecked. With a
  slow spin it is expected to be small against the roll torque of the mass asymmetries
  (normal force and lateral centre-of-gravity offset), which the 6-DOF already carries.

## Workflow

0. Proposed: Newtonian trajectories with dispersed entry attitudes, for the incidence
   envelope (see [Entry attitude and first design](#entry-attitude-and-first-design)).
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

## Entry attitude and first design

The entry attitude is dispersed by a few degrees about a nominal. Outside the atmosphere no torque acts and the axis keeps its
direction in inertial space, so the incidence at aerodynamic onset is the angle between that axis and the
air-relative velocity: it is set by the attitude draw, then converges as the dynamic pressure
builds. Proposals under discussion:

- step 0, before any CFD: trajectories with the Newtonian aerodynamics alone and dispersed
  entry attitudes give the incidence envelope $\alpha_{T,max}(Z)$. The first design fills this
  funnel, wide at high altitude and narrow below, not a box in (Mach, $\alpha_T$, $Z$);
- the wide part of the funnel is at low dynamic pressure, where the Newtonian solver (with a
  bridging function) is the model. CFD at high incidence is needed only if the envelope is
  still wide at the first continuum altitudes: step 0 tells;
- infill uses a set of drawn trajectories, not the nominal one alone, since the attitude draw
  moves the incidence history more than anything else at high altitude;
- the incidence at onset is the nominal one (the angle between the nominal axis and the
  velocity when the atmosphere is reached, given by step 0) plus a few degrees. The Newtonian
  solver and the CFD do not have to cover $[0, \pi]$; if the nominal incidence at onset is
  small, the half geometry's exclusion of asymmetric leeward vortices costs nothing;
- $Z_{aero}$ is set on the moments, not on the drag: the incidence starts to converge at a
  dynamic pressure far below the one that bends the trajectory.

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

The body spins slowly. Consequences:

- decided: the rotation has no direct effect on the aerodynamics. The spin parameter
  $pD/2V$ is small, Magnus terms are neglected and the CFD wall does not rotate;
- decided: the spin period is taken short against the wall's thermal response time. The
  wall sees the roll-averaged flux, the heat equations depend on $s$ only and the wall
  temperature is axisymmetric. Checked at the end (see [Final checks](#final-checks));
- an asymmetric wall temperature acting on the flare separation (side force, yaw moment) is
  not computed: the CFD is on half the geometry with a uniform wall temperature;
- little gyroscopic stiffness: the incidence converges almost as for a body without spin, and
  the spin rate meets the pitch frequency early, at high altitude. Roll resonance with lock-in
  keeps one meridian windward; the 6-DOF draws with mass asymmetries will show how often it
  happens;
- the spin history needs a roll damping $C_{l_p}$ and the roll torque of the asymmetries,
  neither given by the steady CFD.

## Adaptive grids

The CFD uses adaptive mesh refinement: the wall grid is large and differs from one run to
the next. No wall field is exchanged on a CFD grid. Proposals under discussion:

- wall temperature given to the CFD: a uniform value only (the solver takes no profile as a
  wall condition). The coupled step therefore uses one representative temperature per run;
- wall temperature in the surrogate: one scalar, the uniform value;
- CFD wall results: interpolated after each run onto a fixed support in $(s, \theta')$, the
  same for every run, then roll-averaged to a profile in $s$ when the spin allows it. The field
  surrogate is built on this support;
- sensitivity to the wall temperature: the solver cannot restart on a frozen adapted grid, so
  the two temperatures are run on two grids. The grid noise is measured first (the same point
  adapted twice, or three temperatures to see a trend), and the sensitivity is only read above
  it;
- adaptation makes the coefficients slightly noisy from one run to the next: kriging with a
  nugget, not an exact interpolation.

## Flare separation

The cylinder-flare junction gives a three-dimensional separation at incidence. Consequences,
proposals under discussion:

- the separation's extent sets the flare's efficiency, so the centre of pressure and the
  static margin, not only friction and heat flux. Laminar and turbulent separations differ
  widely: the regime changes the forces;
- blending the laminar and turbulent databases by $x_{tr}$ does not hold around the junction.
  Transition upstream of the separation gives the turbulent result, transition downstream of
  the reattachment the laminar one; in between (transition in the shear layer) the flow is
  neither, and the reattachment heat flux can exceed both. Decided: a switch at the fixed
  $Z_{tr}$ for now; later, an uncertainty factor on the centre of pressure and on the
  reattachment flux over this band, not a blend;
- the switch makes the coefficients jump at $Z_{tr}$. The flight mechanics integrator stops
  on that altitude as an event, and the incidence oscillation the jump excites is partly an
  artefact of the instant switch: to keep in mind when reading the first trajectories;
- the separation depends on the wall temperature (a colder wall shortens a laminar
  separation), and through it the centre of pressure. The sensitivity measurement is made at a
  laminar point with separation, in addition to the two already listed. The neglect of the
  upstream wall temperature in $C_H$ is weakest here;
- the uniform wall temperature of a run is chosen from the wall upstream of and at the
  junction, since it is the separation that feels it;
- the coefficients are less smooth in $\alpha_T$ (onset of the separation, change of its
  topology): denser sampling there, which the infill should find by itself, and a nugget for
  runs that do not settle to a steady state;
- the reattachment peak moves with the flight state: a modal reduction of the heat flux on a
  fixed support smears a moving peak. Kriging by station, or a support that follows the peak,
  is to be compared;
- the Newtonian solver sees no separation and overestimates the flare: as a kriging trend it is
  good in the rarefied regime and poor in the laminar continuum;
- damping: the lag of a separated flow changes $C_{m_q}$, down to an undamped flare. The
  Newtonian estimate gets a wider uncertainty factor, or a few unsteady runs;
- half geometry forces a flow symmetric about the wind plane: asymmetric leeward vortices at
  high incidence are excluded.

## Final checks

Run on the converged nominal trajectory and on the draws, once everything else is in place.

- Spin and aerodynamics: $pD/2V$ along the trajectory stays small.
- Spin and wall: the temperature ripple a point sees at the spin frequency,

  $$\Delta T = \frac{\Delta q}{\sqrt{k \rho c}\, \sqrt{\omega}}$$

  for a wall thicker than the penetration depth $\sqrt{2a/\omega}$, and
  $\Delta T = \Delta q / (\rho c\, \delta\, \omega)$ for a skin of thickness $\delta$ thinner
  than it. $\Delta q$ is half the windward to leeward flux difference at the station and
  incidence, $\omega = |\dot\phi|$. The ripple is compared with the mean temperature rise
  and with the probes' accuracy.
- Lock-in: share of the draws where $\dot\phi$ stays near zero longer than the wall's
  response time. For these the roll average fails and the heat equations are integrated on
  body-fixed points in $(s, \theta)$.
- $Z_{aero}$: attitude and wall temperature there, against step 0.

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

- $Z_{aero}$: its value, and the step 0 check of the attitude and wall temperature there.
- Rarefied regime between no aerodynamics and continuum laminar: Newtonian with a bridging
  function, or neglected.
- Value of the fixed wall temperature in the first design, and sensitivity of the forces to
  it.
- Wall temperature in the surrogate: input with a sensitivity, nominal history, or fixed
  (after the sensitivity is measured).
- Flare separation: width of the transitional band and its uncertainty factors (later),
  reduction of a heat flux with a
  moving reattachment peak, source of the damping.
- Step 4: number of stations and of $\alpha_T$ values per station; convergence criterion of
  the coupling.
- TAME: convergence criterion of the nominal trajectory, and infill criterion once the
  trajectories are dispersed.
- Newtonian results as the kriging trend (co-kriging) or only for the first trajectory.
- Nominal incidence at aerodynamic onset (from step 0).
- Damping: result of the sensitivity runs; bounds of the uncertainty factor on $C_{m_q}$.
- Tolerances of the final checks.
- Output of interest (impact dispersion, wall temperature at the probes, thermal sizing).
- Mapping of each step onto numbat and kord, once they are attached to a session.

## Glossary

Conventions to check against the flight mechanics solver: the reference length of the moments
and of the reduced rates ($L$ or $D$), and $2V$ or $V$ in the reduced rates.

Reference quantities: $\bar q = \tfrac12 \rho V^2$ dynamic pressure, $S$ reference area, $L$
reference length, $D$ diameter. Body axes: $x$ forward, $y$ right, $z$ down.

### Forces and moments

| Symbol | Name | Definition |
|---|---|---|
| $C_A$ | axial force | $F_x = -\bar q S\, C_A$ |
| $C_Y$ | side force | $F_y = \bar q S\, C_Y$ |
| $C_N$ | normal force | $F_z = -\bar q S\, C_N$ |
| $C_D$ | drag | force along the air-relative velocity, opposed to it |
| $C_l$ | roll moment | $M_x = \bar q S L\, C_l$ |
| $C_m$ | pitch moment | $M_y = \bar q S L\, C_m$, about the centre of gravity |
| $C_n$ | yaw moment | $M_z = \bar q S L\, C_n$ |
| $C_N'$, $C_m'$ | normal force and pitch moment in the incidence plane | what the half-geometry CFD at $(\alpha_T, 0)$ gives, before the rotation by $\phi$ |
| centre of pressure | | point of the axis where the normal force applies: $x_{cp} - x_{cg} = -L\, C_m' / C_N'$, positive aft |

### Derivatives

| Symbol | Name | Definition |
|---|---|---|
| $C_{m_\alpha}$ | static pitch stiffness | $\partial C_m / \partial \alpha$; negative for a stable body; sets the frequency of the incidence oscillation |
| $C_{m_q}$ | pitch damping | $\partial C_m / \partial (qL/2V)$, with $q$ the pitch rate; normally negative |
| $C_{m_{\dot\alpha}}$ | lag of the pitch moment | $\partial C_m / \partial (\dot\alpha L/2V)$; carries the time lag of the flow; flies summed with $C_{m_q}$ |
| $C_{n_r}$ | yaw damping | $\partial C_n / \partial (rL/2V)$, with $r$ the yaw rate; equal to $C_{m_q}$ for an axisymmetric body |
| $C_{l_p}$ | roll damping | $\partial C_l / \partial (pD/2V)$, with $p$ the spin rate; wall friction alone for an axisymmetric body |

### Angles and rates

| Symbol | Name | Definition |
|---|---|---|
| $\alpha$, $\beta$ | incidence, sideslip | $\tan\alpha = w/u$, $\sin\beta = v/V$ |
| $\alpha_T$ | total incidence | angle between the body axis and the air-relative velocity, in $[0, \pi]$ |
| $\phi$ | roll angle of the wind | azimuth of the windward meridian in body axes, $\operatorname{atan2}(v, w)$ |
| $\theta$, $\theta'$ | azimuth of a wall point | in body axes; from the windward meridian, $\theta' = \theta - \phi$ |
| $\gamma$ | flight path angle | angle of the velocity below the local horizontal |
| $p$, $q$, $r$ | roll, pitch and yaw rates | body axes; $q$ alone is the pitch rate, $\bar q$ the dynamic pressure, $q_w$ the wall heat flux |
| $pD/2V$ | spin parameter | reduced spin rate; sizes the Magnus terms |

### Wall and boundary layer

| Symbol | Name | Definition |
|---|---|---|
| $q_w$ | wall heat flux | from the flow to the wall |
| $C_H$ | heat transfer coefficient | $q_w = C_H\,(h_{aw} - h_w)$, as a mass flux; $h_{aw}$ adiabatic wall enthalpy, $h_w$ gas enthalpy at the wall temperature |
| $T_w$ | wall temperature | |
| $s$ | curvilinear abscissa | along a meridian, from the nose |
| $x_{tr}$ | transition location | |
| $Re_\theta$, $M_e$ | momentum thickness Reynolds number, edge Mach number | at the boundary layer's edge |
| $N$ | N factor | logarithm of the amplification of an instability; transition where it reaches a critical value |
| $Z_{aero}$, $Z_{tr}$ | regime altitudes | aerodynamic onset, transition |
| $H$ | scale height | $\rho \propto e^{-Z/H}$ |
