# Reentry trajectory strategy

Working notes, updated as the discussion goes. Nothing here is implemented yet; the mapping
onto numbat and kord is still to be done (see [Open points](#open-points)).

## Goal

Compute the 6-DOF reentry trajectory of a hypersonic body, with its wall temperature history,
and disperse it by draws.

- Body: axisymmetric, no control surfaces, no ablation. Some probes are at given azimuths,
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
- Step 4: choice of the points on a 6-DOF trajectory where $\alpha_T$ oscillates; convergence
  criterion of the coupling; whether the coupled forces send back to step 3.
- TAME: convergence criterion of the nominal trajectory, and infill criterion once the
  trajectories are dispersed.
- Newtonian results as the kriging trend (co-kriging) or only for the first trajectory.
- Spin of the body; entry attitude fixed or dispersed.
- Output of interest (impact dispersion, wall temperature at the probes, thermal sizing).
- Mapping of each step onto numbat and kord, once they are attached to a session.
