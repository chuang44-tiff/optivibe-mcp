"""tools/optimize_run.py — dry_run (preflight) + optimize (THE CAPSTONE).

- ``dry_run``  — NON-MUTATING preflight (§d/§e): counts variables + checks
  the merit exists. Opens NO optimizer. Returns ``ready:True``, ``ready:False``
  (the negative-weight scan did not execute), or a
  ``no_variables`` / ``no_merit`` envelope.
- ``optimize`` — THE CAPSTONE closed loop (§a/§c). Embeds the dry_run gates
  (short-circuit BEFORE opening anything), opens ``Tools.OpenLocalOptimization()``
  ONCE, runs ``max_passes`` passes inside ONE run-time budget (``time_budget_s``; each
  pass is ``RunAndWaitWithTimeout(remaining)``, and a pass that runs out is ``Cancel()``-ed
  with the partial result kept -> ``budget_reached``),
  snapshots ``pass00_before`` (once, pre-open) + ``pass{NN}_after`` (per pass) via
  the run's ``ArtifactSink`` (never-raise, verdict-DECOUPLED), reads the merit,
  classifies the verdict, cross-checks the MFE recompute (the tripwire,
  non-fatal), and reaps the optimizer in ``finally`` (the single-seat reap).

The verdict dict carries ``ok=True`` even on ``stable`` / ``diverged`` — a
COMPLETED run that did not improve is a RESULT, not a dispatch error. Only an
engine-level run failure (the timed run reports neither ``Completed`` nor ``TimedOut``,
a cancelled run does not stop, or ``opt.Succeeded``->False) returns ``ok=False``
(``optimize_run_failed``).

Live ZOS-API integration: exercised by the live closed-loop acceptance test;
unit-tested against the fixture-seeded MUTATING fake optimizer.
"""
import glob
import math
import os
import tempfile
import time
import uuid
from dataclasses import asdict

from .._io import is_finite_number, safe_call, safe_exc, safe_float, safe_repr
from ..enums import _resolve_enum
from ..errors import OptimizeError, ToolParamError
from ..server import ToolSpec
from . import _config_common as _ccfg
from . import _fold_gaps as _fg
from . import _disclosure_tails as _dt, _hammer_timed as _ht  # _ht: timed Hammer run (cycle-safe: imports optimize_run only late); _dt: disclosures on failing tails (imports this module lazily)
from . import _grin_index_common as _gic  # GRIN — cycle-safe (never imports optimize_run)
from . import _optimize_common as _oc
from . import _run_budget as _rb  # cycle-safe (never imports optimize_run)
from . import _workspace_paths as _wsp  # S-1 — cycle-safe (never imports optimize_run)
from . import analysis_spot  # cycle-safe (analysis_spot never imports optimize_run)
from . import clearance  # cycle-safe (clearance never imports optimize_run)

# Audit floors — mirror clearance._DEFAULT_MIN_GLASS / _DEFAULT_MIN_AIR.
_DEFAULT_MIN_GLASS = 1.0
_DEFAULT_MIN_AIR = 0.5

# merit_reality_divergence_warning constants — the poly-vs-worst-per-wave
# chromatic-blindness audit thresholds (§2; FINAL values, NOT tool params).
_MRD_RATIO_THRESHOLD = 10.0   # poly/per-wave ratio at/above which a (config,field) point diverges.
_MRD_POLY_FLOOR_UM = 10.0     # um: absolute "reality is genuinely bad" gate (poly must clear this).
_MRD_DENOM_FLOOR_UM = 0.05    # um: per-wave denominator floor (diffraction-limited per-wave clamp).

# The default + cap for the bounded multi-pass loop.
_DEFAULT_MAX_PASSES = 1
_MAX_PASSES_CAP = 10
# The default cycle count (§6 — matches the probe baseline of 10 cycles).
_DEFAULT_CYCLES = 10
# The two algorithm tokens (§6 — the ONLY two members).
_ALGORITHM_TOKEN_TO_MEMBER = {
    "DLS": "DampedLeastSquares",
    "OD": "OrthogonalDescent",
}
# The Hammer (global-search) escape. Hammer is NOT an
# OptimizationAlgorithm member (it opens a different Tools resource), so it is validated
# as a token but resolves to member None (the HARD fork in _optimize_impl).
_ALGORITHM_TOKEN_HAMMER = "Hammer"
# The Hammer wall-time cap (minutes): default 1.0, hard cap 10.0 (single-seat protection).
_DEFAULT_RUN_TIME_M = 1.0
_RUN_TIME_M_CAP = 10.0
# The temp-checkpoint prefix (best-restore SaveAs/LoadFile, #73 forward-slash + #59 glob-reap).
_HAMMER_CKPT_PREFIX = "optivibe_hammer_"


def dry_run(session, params):
    """NON-MUTATING preflight: are variables + a merit present? Opens NO optimizer.

    Delegates to ``_optimize_common._preflight``. A pass returns
    ``{ok:True, variables, number_of_operands, merit, ready:True}``; ``ready:False``
    with a ``negative_weight_scan_fault`` record when the negative-weight scan could
    NOT execute (so a truthiness consumer fails closed while a schema and a
    direct-indexing consumer both keep working); a gate fail
    returns the ``no_variables`` / ``no_merit`` / ``stop_on_glass_vertex`` envelope
    (``ok=False``, no ``ready`` key). dry_run reports the stop-convention problem
    too (the caller learns the problem WITHOUT opening the optimizer);
    ``require_free_stop`` (default True) gates it.

    **THE FAULT KEY RIDES THE REFUSALS TOO (0.2.3 batch 2, lane C).** It was narrowed in round 5
    (P-2) to the ``ok:True`` tail because a LATER gate's refusal returned without it. That scope
    is closed: every ``dry_run`` refusal that follows the preflight -- stop vertex,
    ``merit_uncomputable``, ``no_variables`` / ``no_merit``, negative weight, per-config-thin,
    inert-DOF -- now goes through ``_disclosure_tails.ride``, which adds
    ``negative_weight_scan_fault`` / ``unestablished_weight_rows`` and the malformed-range lint
    (``malformed_ranges``) WITHOUT overwriting a key the refusal already carries. Cost: a
    refusal that precedes the negative-weight scan pays its scans there. Still outside it: a bad
    param (``require_free_stop`` non-bool) raises ``OptimizeError`` out of this handler BEFORE any
    scan runs, so there is nothing to disclose and nothing is.

    BREAKING CHANGE: ``dry_run`` REFUSES a stop on a glass vertex by
    DEFAULT (``require_free_stop=True``) — it returns the
    ``optimize_stop_on_glass_vertex`` envelope (``ok=False``, NO ``ready`` key)
    instead of ``ready:True``. To preflight a vertex-stop system anyway, pass
    ``require_free_stop=False`` (skips the guard), or run ``normalize_stop`` first to
    make the stop free-standing. (§6.3.)

    an UNCOMPUTABLE merit (a finite ``>= 1e9`` could-not-compute sentinel — a
    ray fails to trace at the current design) returns the
    ``optimize_merit_uncomputable`` envelope (``ok=False``, NO ``ready`` key) — the
    SAME agent-facing name ``optimize`` reports, mirroring the stop-vertex
    special-case.

    THE FAMILY PARTITION AT THIS DOOR, as shipped (the owner's decision): exactly TWO preflight families are
    served under the ``optimize_`` prefix on BOTH doors -- ``stop_on_glass_vertex`` ->
    ``optimize_stop_on_glass_vertex`` and ``merit_uncomputable`` ->
    ``optimize_merit_uncomputable``. The other three fall through BARE HERE while
    ``optimize`` prefixes every one of them: ``no_variables`` -> ``optimize_no_variables``,
    ``no_merit`` -> ``optimize_no_merit`` (the legacy pair, bare here since) and
    ``stop_indeterminate`` -> ``optimize_stop_indeterminate``. The bare
    ``stop_indeterminate`` is RETAINED ON PURPOSE: the token has been served from this door
    since the first public release, so renaming it is an agent-facing contract change
    needing a consumer sweep and a release declaration, and the condition it names is a
    transient Material-read fault whose remedy (``_gate_message``: retry, or
    ``require_free_stop=false``) is identical on both doors -- so the name difference costs
    an agent no action. Pinned by (T3-a, the two-door
    partition table; T3-c, this sentence).
    """
    system = session.system
    require_free_stop = _bool_param(params, "require_free_stop", True)
    (ok, family, variables, number_of_operands, merit,
     stop_idx, stop_material) = _oc._preflight(
        system, require_free_stop=require_free_stop
    )
    if not ok:
        if family == "stop_on_glass_vertex":
            return _dt.ride(_stop_vertex_envelope("dry_run", stop_idx, stop_material), system)
        if family == "merit_uncomputable":
            # Agent-facing consistency (§2a): dry_run reports the SAME full name as
            # optimize (`optimize_merit_uncomputable`), mirroring the stop-vertex
            # special-case. NON-MUTATING — no optimizer opened, no `ready` key.
            return _dt.ride(_oc.error_envelope(
                "dry_run",
                "optimize_merit_uncomputable",
                _gate_message("merit_uncomputable", variables, number_of_operands, merit),
                variables=variables,
                number_of_operands=number_of_operands,
                merit=safe_float(merit),
                # the suspect-ranked failing-row enumeration (CONFIRMED readable —
                # all rows read cleanly WHILE 9e9, optimizer NOT open). Spread as
                # ONE additive key (or {} on any fault -> today's payload; never collides).
                **_oc._uncomputable_row_diagnostics(system),
            ), system)
        return _dt.ride(_oc.error_envelope(
            "dry_run",
            family,
            _gate_message(family, variables, number_of_operands, merit),
            variables=variables,
            number_of_operands=number_of_operands,
            merit=safe_float(merit),
        ), system)
    # The negative-weight gate, FIRST of the post-preflight gates. dry_run's own thin
    # block does NOT mutate -- it only scans and refuses; the nudge exists solely in
    # optimize, and the ordering here mirrors it so the two doors refuse in the same
    # order rather than because this handler has something to protect. It reads merit
    # rows only -- no MCE walk, no LDE walk -- which is a statement about WHAT it
    # touches and NOT a claim that it is the cheapest of the three: on a merit with
    # thousands of rows it does thousands of reads while the others do materially
    # less. Ordering here is about the mutation boundary, never about cost.
    nw = _oc._scan_negative_weights(system)
    if nw["offenders"]:
        return _dt.ride(_negative_weight_envelope("dry_run", nw), system, nw)
    # the per-config THIC<=0 gate (DISJOINT family optimize_per_config_thin),
    # AFTER the _preflight ok-pass, via the ONE shared predicate. Runs even under
    # require_free_stop=False (independent of the stop gate). NON-MUTATING.
    thin_scan = _oc._scan_per_config_thin(system)
    thin = thin_scan["offenders"]
    if thin:
        return _dt.ride(_per_config_thin_envelope("dry_run", thin), system, nw)
    # the inert-DOF gate (DISJOINT family optimize_inert_dof), AFTER the
    # per-config-thin block via the ONE shared predicate. An air<->air radius/conic Variable
    # is a zero-merit-sensitivity DOF (the curved-stop silent-wrong) — refuse so the agent
    # learns the problem WITHOUT opening the optimizer. Runs even under require_free_stop=False.
    inert_scan = _oc._scan_inert_dofs(system)
    inert = inert_scan["offenders"]
    if inert:
        return _dt.ride(_inert_dof_envelope("dry_run", inert), system, nw)
    _note_gate_faults(nw, thin_scan, inert_scan)
    # MCE: disclose the merit's config span so the agent preflights it
    # BEFORE running (NEVER a refusal). A single-config merit over a multi-config
    # system gets the merit_single_config WARN.
    span = _config_span_disclosure(system)
    result = {
        "ok": True,
        "variables": variables,
        "number_of_operands": number_of_operands,
        "merit": safe_float(merit),
        # ``ready`` is PRESENT exactly when ``ok`` is True -- every ok:False exit above
        # returns an error envelope with no such key -- and that implication is
        # preserved, not broken by omitting the key on the new state.
        #
        # ``False`` is reachable when ANY of the three gating scans did not execute: the
        # negative-weight, per-config-thin or inert-DOF scan. It stays a
        # bool: the AND of every gate's ``scan_completed``. A fault DISCLOSES (a warning
        # naming the gate and the fault); it never refuses a run. A truthiness consumer
        # fails closed on it; one that indexes the key keeps working.
        "ready": all(s["scan_completed"] for s in (nw, thin_scan, inert_scan)),
        "merit_spans_configs": span["merit_spans_configs"],
        "n_configs": span["n_configs"],
        "configs_covered": span["configs_covered"],
        "merit_scalar_multi_config": span["merit_scalar_multi_config"],
    }
    if span["warning"] is not None:
        result["warning"] = span["warning"]
    # non-blocking ray-free-merit WARN — after the preflight
    # ok-pass (NumberOfOperands > 0), via the ONE shared predicate. Merged with any
    # config-span warning (either may be None).
    merged = _merge_warning(result.get("warning"), _oc._scan_rayfree_merit(system))
    # The malformed-range linter, on the same non-blocking channel.
    merged, _s3_keys = _malformed_range_finding(system, merged)
    result.update(_s3_keys)
    merged, _nw_keys = _negative_weight_disclosure(nw, merged)
    result.update(_nw_keys)
    if merged is not None:
        result["warning"] = merged
    return result


def _config_span_disclosure(system):
    """The MCE-config span disclosure for dry_run/optimize (§2.4). NEVER raises.

    Reads the config count (THROW-guarded -> 1) + the CONF-Cfg# coverage set (the §2.2
    factored scan) and computes ``merit_spans_configs`` (True on a 1-config system OR when
    the merit covers every config). A multi-config system whose merit covers only some
    configs gets the ``merit_single_config`` WARN (NEVER a refusal).
    Returns ``{merit_spans_configs, n_configs, configs_covered, warning}``.
    """
    n_configs = _ccfg.safe_number_of_configurations(system)
    covered = _oc._merit_configs_covered(system)
    merit_spans_configs = (
        (n_configs <= 1) or (set(covered) == set(range(1, n_configs + 1)))
    )
    warning = None
    if n_configs > 1 and not merit_spans_configs:
        warning = (
            f"the merit controls only configs {covered} of {n_configs}; optimize will "
            "improve only those — rebuild with build_merit(span_configs=true) to span all "
            "configs"
        )
    return {
        "merit_spans_configs": merit_spans_configs,
        "n_configs": n_configs,
        "configs_covered": covered,
        # ADDITIVE: on a MULTI-config system the SCALAR
        # merit is an RMS over every config, so it DILUTES one broken config across
        # all operands and a low merit can hide a bad position. True says exactly
        # that the scalar is a multi-config aggregate -- it is NOT a finding and NOT
        # a claim that any config is bad. Grade per-config with the config="all"
        # graders. False on a single-config system, where the scalar is the whole
        # story. The prose that used to carry this reached no agent (it was past the
        # client instruction cap); this key is the carrier.
        "merit_scalar_multi_config": n_configs > 1,
        "warning": warning,
    }


# The uncomputable-merit ESCAPE recipe + the sampling-density-flip
# caveat. Shared by BOTH the dry_run (_gate_message) and optimize (_merit_uncomputable_run_message)
# arms so the same guidance reaches the agent on either path. The escape is
# live-probe-confirmed (9e9 -> ~340-372 finite): a wide-field/fast GQ merit reads
# uncomputable when a corner lower-pupil ray fails to trace; vignetting launches the
# smaller (vignetted) pupil so it traces. "Rebuild" (not "recompute") is the
# always-correct guidance — mandatory if the FIELD SET changes, never harmful.
# The structural-anchor clause appended to the ONE shared escape
# constant (below) so it ships in BOTH the dry_run and optimize uncomputable messages
# A ray-FREE sparse merit (EFFL + boundaries only) with many free radii has NO
# ray-based restoring force and DLS collapses the geometry to near-zero radii.
_SPARSE_MERIT_ANCHOR = (
    " STRUCTURAL ANCHOR (critical): a sparse merit MUST keep a ray-based restoring "
    "force — either retain a few low-pupil on-axis ray operands (which DO trace), OR "
    "freeze the structural (radius/conic) variables and free only focus/scale during "
    "the sparse pass. A ray-FREE sparse merit (EFFL + boundaries only) with many free "
    "radii has NO ray restoring force and DLS collapses the geometry to near-zero radii "
    "— reload a candidate to recover."
)

_MERIT_UNCOMPUTABLE_ESCAPE = (
    "ESCAPE for a wide-field/fast merit: a corner lower-pupil ray that cannot trace at "
    "full pupil makes the whole Gaussian-Quadrature merit uncomputable. Apply realistic "
    "corner vignetting (set_vignetting mode=from_rays for the auto path, or mode=set with "
    "a vcy~0.45 taper on the wide field), REBUILD the merit (build_merit — its GQ operands "
    "re-evaluate against the new vignetting), and re-seed from a gentler (pre-convergence) "
    "form, then re-run. "
    "NOTE: a denser GQ ring/arm count can flip a near-vignetting design uncomputable (a "
    "finer pupil sample lands on a clipped corner ray) — the design may compute at fewer "
    "rings, but a corner ray IS failing; prefer fixing vignetting (above) over hiding it "
    "with coarse sampling."
    + _SPARSE_MERIT_ANCHOR
)


def _gate_message(family, variables, number_of_operands, merit):
    """Build the human-readable message for a failed preflight gate."""
    if family == "no_variables":
        # The count behind this gate covers the LDE (radius, thickness,
        # conic, asphere/GRIN cells) AND the Multi-Configuration Editor, so the text names both.
        return (
            "no optimization variable is set in either editor (no LDE radius, thickness, conic, "
            "asphere or GRIN cell and no Multi-Configuration Editor row is Variable); set one with "
            "set_variable, set_asphere_variable or set_grin_variable for the LDE, or set_config_variable for the MCE"
        )
    if family == "merit_uncomputable":
        return (
            "the merit function cannot be evaluated: CalculateMeritFunction() returns "
            f"the could-not-compute sentinel (merit={merit!r}, >= 1e9). A ray FAILS to "
            "trace at the current design (e.g. a lower-pupil ray at a wide field), so "
            "the optimizer would reject it as 'Input settings are invalid'. Reach a "
            "TRACEABLE basin and optimize a SPARSE merit first (e.g. EFFL + a few "
            "traceable constraints), then rebuild the full RMS merit; or fix the "
            "offending geometry. "
            + _MERIT_UNCOMPUTABLE_ESCAPE
        )
    if family == "stop_indeterminate":
        # A Material read failed -> the stop classification is indeterminate.
        # Refuse (never guess a vertex / never auto-mutate); retry once the engine
        # is responsive, or pass require_free_stop=false to skip the guard.
        return (
            "the aperture stop classification is indeterminate (a surface Material "
            "read failed); refusing rather than guessing a vertex stop. Retry when "
            "the engine is responsive, or pass require_free_stop=false to skip the "
            "dummy-stop guard."
        )
    return (
        "no usable merit function "
        f"(NumberOfOperands={number_of_operands}, merit={merit!r}); "
        "build_merit (or add_operand) first"
    )


# An UNREADABLE IsValid is neither valid nor
# invalid. The run proceeds (refusing a healthy run on an oracle fault is the mirror defect) but
# is DISCLOSED -- ``is_valid_read: "unknown"`` on the envelope plus this sentence in ``warning``.
_IS_VALID_UNKNOWN_MSG = (
    "the optimizer's IsValid could not be read before the run, so the merit was NOT certified as "
    "evaluable; if the run fails or the merit reads uncomputable, rebuild the merit per the "
    "ESCAPE recipe carried by optimize_merit_uncomputable (set_vignetting, REBUILD build_merit, "
    "re-seed)"
)


def _read_is_valid(handle):
    # ONE read for BOTH arms (DLS ``opt`` and Hammer ``ham``) so the pair cannot drift.
    # True = valid, False = invalid (the refusal), None = UNREADABLE (never keyed on a message).
    return safe_call(lambda: bool(handle.IsValid), None)


def _merit_uncomputable_run_message(err_msg):
    """The optimize opt.IsValid-False message (§4.2): the engine's own readiness verdict."""
    return (
        "the optimizer reports the merit function is not evaluable "
        f"(opt.IsValid is False; engine: {err_msg!r}). A ray FAILS to trace at the "
        "current design, so the run is refused (no cycles executed). Reach a traceable "
        "basin and optimize a sparse merit (e.g. EFFL + a few traceable constraints) "
        "first, then rebuild the full RMS merit; or fix the offending geometry. "
        + _MERIT_UNCOMPUTABLE_ESCAPE
    )


def _safe_error_message(opt, default):
    """Read ``opt.ErrorMessage`` defensively -> a NON-EMPTY str, never raising.

    A degraded engine can make the ``ErrorMessage`` PROPERTY throw on read OR return a
    proxy whose ``__bool__``/``__str__`` throws. Every failure mode -> the caller's
    ``default``. Shared by BOTH ErrorMessage read sites so the same acceptance
    rule governs the ``optimize_merit_uncomputable`` and ``optimize_run_failed`` families.

    The sibling this closes: the prior call sites applied ``err_msg or <default>``
    to the RAW proxy, so a ``__bool__``-raising ErrorMessage made the ``or`` throw and
    ESCAPED the branch into the opaque ``internal`` family. Here the truthiness test
    (``if not msg``) is INSIDE the try/except, so a raising ``__bool__`` is caught and
    degrades to ``default``; the falsy-fallback semantics (None / "" / 0 / False / empty
    container -> default) the tests pin are preserved, and the final
    ``str(msg) or default`` operates on a REAL str (never a raising proxy).
    """
    try:
        msg = getattr(opt, "ErrorMessage", None)
        if not msg:               # None / "" / 0 / False / empty -> default;
            return default        # a __bool__-raising proxy throws HERE -> caught below
        return str(msg) or default  # a __str__-raising proxy is caught; str() is safe to `or`
    except Exception:  # noqa: BLE001 — a degraded ErrorMessage read must never escape
        return default


def _bool_param(params, key, default):
    """Pull an optional bool param; reject a non-bool (a client miswrite).

    A bad value raises ``OptimizeError(family="optimize_param")`` (the
    param-class family).

    ROUND-7 -- MEMBERSHIP AND LOOKUP GO THROUGH THE UNBOUND ``dict`` SLOTS, the rule
    ``_optimize_common.range_headers_supplied`` already applies and documents and this
    module never did. On a ``dict`` SUBCLASS with a lying ``__contains__``,
    ``require_free_stop=False`` came back **True** and ``recover_thin=True`` came back
    **False**; two of the three params this door serves are SAFETY flags.

    REACHABILITY IS NIL TODAY AND THAT IS STATED, NOT ASSUMED: ``params`` arrives from
    JSON deserialization, so a ``dict`` subclass is structurally impossible on the
    shipped path. Fixed for the same reason round 2 fixed its own nil-reachability
    siblings -- one rule at every door beats a door-by-door reachability argument that
    goes stale the day a caller changes. The ``isinstance`` conjunct is what makes the
    unbound calls type-safe; a non-``dict`` mapping now reads as "not supplied" (no
    production or test caller passes one).
    """
    if not (isinstance(params, dict) and dict.__contains__(params, key)):
        return default
    value = dict.__getitem__(params, key)
    if not isinstance(value, bool):
        raise OptimizeError(
            f"{key!r} must be a bool, got {type(value).__name__} {value!r}",
            family="optimize_param",
        )
    return value


def _per_config_thin_envelope(tool, offenders, nudged=None, un_nudgeable=None):
    """Build the ``optimize_per_config_thin`` refusal envelope (§b; §2.3 amend).

    A per-config THIC <= 0 is mechanically unbuildable (a collapsed/negative air or glass
    gap in a NON-current config, so the LDE / current-config readout looks fine — the HIGH
    silent-wrong #2). Refuse BEFORE opening the optimizer, naming the offending
    (surface, config, value) rows and the OPT-IN recovery + its required PAIRING: author
    per-config floors + make the collapsed THIC an optimizer DOF, then re-run optimize with
    ``recover_thin=true``. ``nudged``/``un_nudgeable`` are additive — present only on
    the ``recover_thin`` refuse-after-nudge path (dry_run + the default optimize refuse pass
    neither).
    """
    parts = ", ".join(
        f"surface {o.get('surface')} config {o.get('config')} = "
        # 0.2.3: a negative integer too large for a float has no float to print (value None).
        f"{'a negative integer too large for a float' if o.get('value') is None else repr(o.get('value'))}"
        for o in offenders
    )
    extra = {}
    if nudged is not None:
        extra["per_config_thin_nudged"] = nudged
    if un_nudgeable is not None:
        extra["un_nudgeable"] = un_nudgeable
    return _oc.error_envelope(
        tool,
        "optimize_per_config_thin",
        (
            "a per-config thickness is <= 0 (mechanically unbuildable): "
            f"{parts}. A collapsed/negative air or glass gap in a NON-current config is a "
            "silent garbage basin (the current-config readout looks fine). Author per-config "
            "thickness floors (build_merit(span_configs=true, min_air=..., min_glass=...) "
            "spans floors per config), make the collapsed per-config THIC an optimizer DOF "
            "(set_config_variable), then re-run optimize with recover_thin=true to nudge the "
            "collapsed gap past this guard so DLS + the heavy floor walk it up."
        ),
        per_config_thin=offenders,
        **extra,
    )


def _apply_nudge_disclosure(result, nudge_disclosure):
    """Add the success-path disclosure to a SUCCESS ``result`` (§2.5). NEVER flips ok.

    ``nudge_disclosure`` is the ``(nudged, un_nudgeable)`` pair stashed when the opt-in nudge
    cleared the per-config-thin guard, or ``None``. When a nudge happened it adds
    ``per_config_thin_nudged`` (the nudged list) + merges a ``warning`` naming the required
    PAIRING (a heavy per-config floor via ``build_merit(span_configs=true)`` + the THIC as a
    ``set_config_variable`` DOF) and — when any nudged cell was Fixed — the knife-edge caveat.
    ABSENT (byte-identical to today's success path) when nothing was nudged.
    """
    if nudge_disclosure is None:
        return result
    nudged, _un_nudgeable = nudge_disclosure
    if not nudged:
        return result
    result["per_config_thin_nudged"] = nudged
    warn = (
        "recover_thin nudged a collapsed per-config THIC to 0.001 to open the optimizer; "
        "this ONLY yields a physical gap when paired with a heavy per-config floor "
        "(build_merit(span_configs=true)) AND the THIC as an optimizer DOF "
        "(set_config_variable)"
    )
    if any(n.get("fixed") for n in nudged):
        warn += (
            "; a nudged Fixed (non-DOF) cell stays a knife-edge 0.001 — make it a "
            "per-config variable to recover a real gap"
        )
    result["warning"] = _merge_warning(result.get("warning"), warn)
    return result


def _inert_dof_envelope(tool, offenders):
    """Build the ``optimize_inert_dof`` refusal envelope (§4).

    An air<->air surface's radius/conic Variable is a zero-merit-sensitivity DOF (a flat
    zero-power surface contributes nothing to the merit), so the optimizer drives it to
    garbage — the curved-stop silent-wrong (a dummy-stop radius made Variable). Refuse
    BEFORE opening the optimizer, naming each offending (surface, cell) and the recovery
    (clear_variable on it), and noting that a MIRROR/CB DOF is NEVER flagged. DISJOINT
    family. optimize opens NOTHING on this refusal.
    """
    parts = ", ".join(
        f"surface {o.get('surface')} ({o.get('cell')})" for o in offenders
    )
    return _oc.error_envelope(
        tool,
        "optimize_inert_dof",
        (
            "an inert optimizer variable: a radius/conic Variable on an air<->air surface "
            f"({parts}) has ZERO merit sensitivity (a flat zero-power surface contributes "
            "nothing to the merit), so the optimizer would drive it to garbage (the "
            "curved-stop silent-wrong). Clear it with clear_variable(surface=..., "
            "cell='radius'|'conic'), or give the surface real adjacent glass. (A MIRROR / "
            "coordinate-break DOF is NEVER flagged — a fold mirror's radius is a real DOF.)"
        ),
        inert_dofs=offenders,
    )


def _negative_weight_envelope(tool, scan):
    """Build the ``optimize_negative_weight`` refusal envelope. Opens NOTHING.

    The OFFENDER LIST is derived from the scan, so the message can only name rows the
    scan actually measured. The narrative and the two remedies around it are fixed
    literals -- saying "the message is derived, never hardcoded" would claim more than
    that. It states what was measured -- a negative-weight row has
    been observed leaving the optimizer reporting success while moving nothing and
    abandoning its co-resident objective, while the same row in isolation exerts the
    same pressure as its positive twin -- and it does NOT claim THIS run would have
    stalled. Composition is what decides that, the guard does not model composition, and
    a refusal that overstated its own evidence would be the defect it exists to catch.
    """
    parts = ", ".join(
        "row {} ({}) weight = {}".format(o.get("number"), o.get("type"), o.get("weight"))
        for o in scan["offenders"]
    )
    residual = ""
    if scan["unestablished_rows"]:
        residual = (
            " Separately, {} row(s) had no finite weight ESTABLISHED, so the guard did "
            "not clear them; they are not offenders and were not counted as such."
        ).format(scan["unestablished_rows"])
    return _oc.error_envelope(
        tool,
        "optimize_negative_weight",
        (
            "a NEGATIVE merit weight: " + parts + ". A negative-weight row has been "
            "measured to leave the optimizer reporting run / Succeeded / IsValid all "
            "True while moving nothing and abandoning the objective beside it, and in "
            "isolation the same row exerts the same pressure as its positive twin — so "
            "the sign's effect depends on the rest of the merit, which this check does "
            "not evaluate. It reads the sign, not the magnitude, and not the operand "
            "type. Give the row the weight you meant with "
            "edit_operand(number=N, weight=<positive>), or drop it with "
            "remove_operand(number=N)." + residual
        ),
        negative_weight_rows=scan["offenders"],
        unestablished_weight_rows=scan["unestablished_rows"],
    )


def _note_gate_faults(nw, *scans):
    """Stash the per-config-thin / inert-DOF scan FAULT sentences on ``nw`` (the dict that
    already rides every tail), so ``_negative_weight_disclosure`` merges one warning per
    faulted gate. DISCLOSES, never refuses: the run proceeds."""
    sentences = [s["fault"][0] for s in scans if not s["scan_completed"]]
    if sentences:
        nw["other_gate_faults"] = sentences


def _negative_weight_disclosure(scan, warning):
    """``(merged_warning, additive_keys)`` for the NON-refusing halves of the gate.

    REACHED ON THE SUCCESS TAILS DIRECTLY AND ON THE FAILING TAILS THROUGH
    ``_disclosure_tails.ride`` (0.2.3 batch 2, lane C, owner decision row 3).

    History, kept because the first version of this paragraph was wrong twice. It argued the
    loss was bounded because *"on those paths a LATER gate refused, so nothing ran unmeasured --
    the optimizer is never opened"*; that was withdrawn in round 5 (P-1), measured on
    ``optimize`` with a transient MFE fault arriving AFTER the preflight's ``NumberOfOperands``
    read: the ``optimize_run_failed`` tail had ``open_count`` 1 / ``run_count`` 1 (the optimizer
    OPENED and cycles EXECUTED with the weight check unrun) and the envelope was silent, and the
    ``opt.IsValid``-False tail was silent with the optimizer opened. The behaviour is now fixed:

    - the two post-open failure tails (DLS and Hammer: ``optimize_run_failed`` and
      ``optimize_merit_uncomputable``) carry THIS scan's result, captured before the run, on the
      same key names as the success tails. They run NO fresh scan (post-open MFE readability is
      unproven);
    - the earlier refusals (preflight gates, stop vertex, negative weight, per-config-thin,
      inert-DOF) carry it too, plus the malformed-range lint.

    NOT covered: an ``OptimizeError`` raised after the scans (a bad ``cycles`` value) leaves
    through ``optimize()``'s outer catch, where the scan result is out of reach.

    Both keys are ABSENT when the scan completed with nothing to say, so a clean call's
    payload is byte-identical to today's. On a TOTAL scan fault the fault RECORD rides
    as its own machine-readable key rather than only as a sentence: a consumer that has
    to regex a warning string to learn that a gate did not run is a consumer that will
    not do it.
    """
    keys = {}
    # The other two gating scans' faults (``_note_gate_faults``) ride the same tails.
    warning = _merge_warning(warning, "; ".join(scan.get("other_gate_faults", ())) or None)
    if not scan["scan_completed"]:
        keys["negative_weight_scan_fault"] = scan["fault"][1]
        return _merge_warning(warning, scan["fault"][0]), keys
    if scan["unestablished_rows"]:
        keys["unestablished_weight_rows"] = scan["unestablished_rows"]
        return _merge_warning(
            warning,
            "{} merit row(s) had no finite weight ESTABLISHED, so the negative-weight "
            "check could not clear them; it makes no claim about those rows".format(
                scan["unestablished_rows"]
            ),
        ), keys
    return warning, keys


def _stop_vertex_envelope(tool, stop_idx, stop_material):
    """Build the exact §6.4 ``optimize_stop_on_glass_vertex`` refusal envelope."""
    return _oc.error_envelope(
        tool,
        "optimize_stop_on_glass_vertex",
        (
            f"the aperture stop is on a glass vertex (surface {stop_idx}, material "
            f"'{stop_material}'); a real aperture stop is a free-standing dummy AIR "
            "surface in an airspace, not coincident with a lens vertex (mechanically "
            "unbuildable + denies the optimizer the stop-position DOF). Run "
            "normalize_stop first, or pass auto_normalize=true."
        ),
        stop_surface=stop_idx,
        stop_material=stop_material,
        remedy="normalize_stop",
    )


def _merge_warning(first, second):
    """Combine two optional warning strings into one (either may be None)."""
    parts = [w for w in (first, second) if w]
    if not parts:
        return None
    return "; ".join(parts)


def _malformed_range_finding(system, warning):
    """``(merged_warning, additive_keys)`` for the malformed-range linter.

    ONE call shape for all three preflight/tail sites (no drifting copy). The
    tails reach it through ``_disclosure_tails.ride`` as well as the success tails. The
    human sentence merges into the existing ``warning`` channel; the structured finding
    gets its OWN key, because ``_merge_warning``'s ``"; "`` join is LOSSY and a finding
    carrying row numbers, surfaces and tiers does not survive an unsplittable string.

    GATES NOTHING — ``ok`` and ``verdict`` are never touched here
    (``SPEC-high-level.md:490``: analytic checks are flags, never verdicts).
    ``_scan_malformed_ranges`` has THREE return shapes and the keys track them exactly:

    * CLEAN **and fully read** -> ``(None, None)``, and BOTH keys are ABSENT. All three
      conjuncts are required: no flagged rows, ``unclassified == 0``, AND a domain that
      resolved to a real integer.
    * a CENSUS -> ``(sentence, record)`` carrying ``scan_completed: True``.
      ``malformed_ranges`` is PRESENT whenever a ROW could not be classified, even with
      zero flagged rows.
    * a SCAN FAULT -> ``(sentence, record)`` carrying ``scan_completed: False``, with
      ``rows`` / ``unclassified`` / ``by_operand`` / ``n_operands`` deliberately ABSENT
      rather than zero-filled. **So ``malformed_ranges`` is present on a fault TOO**, and
      a consumer that wants a census must branch on ``scan_completed`` instead of reading
      a missing key as a zero.

    The bare SENTENCE also rides its own key,
    ``malformed_range_warning`` -- the key ``build_merit`` has served since an earlier release -- on all
    three doors here, so the four doors agree on the KEY; the merge into ``warning`` is
    KEPT (the preflight doors, and 0.2.3's failing tails via ``ride``, share that channel). Present exactly when
    ``malformed_ranges`` is: the scanner's sentence is non-None iff its record is
    (measured at the sentence builder's three append sites and the fault shape).

    **THE PARAGRAPH BELOW IS HISTORY, AND THE TENSE IS THE WHOLE POINT OF KEEPING IT.**
    ``_scan_malformed_ranges`` USED TO return ``(None, None)`` -- the CLEAN signal -- on a
    TOTAL-scan throw (``system.MFE`` or ``int(mfe.NumberOfOperands)``, i.e. before the row
    loop), and the line below turned that into ``keys = {}``. An otherwise-COMPLETED
    optimization whose post-run operand-count read threw then carried neither
    ``malformed_ranges`` nor any fault disclosure, byte-identical to a clean scan. That is
    FIXED at the scanner: a total-scan throw now returns a fault RECORD naming the stage
    it failed at, plus a fault SENTENCE that states in terms that it is a statement about
    the CHECK and not about the merit. Both scanners were changed in one go, deliberately,
    because fixing one and leaving its twin is the pattern that bred the defect.

    **AND THIS DOCSTRING IS WHAT KEPT BEING LEFT BEHIND -- TWICE.** An earlier round
    narrowed the SCANNER's own version of this sentence and left this one, its CONSUMER,
    untouched: one of two sites. The behaviour fix then corrected the scanner AGAIN and
    STILL left this consumer describing the defect as live, so a reader of THIS function
    was told the fault went undisclosed after it had been disclosed. The transferable part
    is not about the scan: a docstring that describes a callee's behaviour is a SECOND
    SITE, and the callee's fix does not reach it.
    """
    sentence, ranges = _oc._scan_malformed_ranges(system)
    keys = {} if ranges is None else {"malformed_ranges": ranges,
                                      "malformed_range_warning": sentence}
    return _merge_warning(warning, sentence), keys


def _auto_normalize(session, params):
    """Run ``normalize_stop`` on the session as the auto_normalize first step (§6.3).

    Imported LAZILY to avoid an import cycle (optimize_run <- normalize would
    otherwise pull lens_normalize at module import). Forwards the dummy-stop
    convention params (``bound_kind`` / ``min_air`` / ``add_bounds`` / ``free_gaps``)
    so a caller can tune the refactor via the same ``optimize`` call. Returns the
    normalize_stop result dict (its ``{ok:...}`` envelope drives the §6.3 branch).
    """
    from . import lens_normalize

    # ROUND-7 (sibling, found by this cycle's OWN class sweep rather than by the
    # finding, which named three doors and there are six sites) -- unbound ``dict`` slots.
    normalize_params = {
        k: dict.__getitem__(params, k)
        for k in ("bound_kind", "min_air", "add_bounds", "free_gaps")
        if isinstance(params, dict) and dict.__contains__(params, k)
    }
    return lens_normalize.normalize_stop(session, normalize_params)


def _require_pos_int(params, key, default, *, cap=None):
    """Pull an optional positive-int param; reject bool / non-int / <= 0 / > cap.

    A bad value raises ``OptimizeError(family="optimize_param")`` (the
    param-class family). An integral float (a JSON round-trip can float an int) is
    accepted and coerced.

    ROUND-7 -- unbound ``dict`` slots, see ``_bool_param``. Measured on a lying
    ``__contains__``: ``max_passes=7`` came back **1**.
    """
    if not (isinstance(params, dict) and dict.__contains__(params, key)):
        return default
    value = dict.__getitem__(params, key)
    if isinstance(value, bool):
        raise OptimizeError(
            f"{key!r} must be an integer, not a bool ({value!r})",
            family="optimize_param",
        )
    if isinstance(value, float):
        # ROUND-13 H-2 -- THE FINITENESS TEST COMES FIRST. ``int(nan)`` raises
        # ``ValueError`` and ``int(+-inf)`` raises ``OverflowError``, so a non-finite
        # float walked out of this door as something that is NOT an ``OptimizeError``;
        # ``optimize`` catches only that family, so ``_classify`` binned it ``internal``
        # and the docstring's promise of ``optimize_param`` was false. Reachable from an
        # ordinary JSON payload: ``1e400`` deserializes to ``inf``. Affects ``cycles`` /
        # ``max_passes`` / ``cores``. The ``_resolve_trials`` sibling in ``tolerance_run``
        # already carries this exact guard. +0 statements.
        if is_finite_number(value) and value == int(value):
            value = int(value)
        else:
            raise OptimizeError(
                f"{key!r} must be an integer, got non-integral float {value!r}",
                family="optimize_param",
            )
    if not isinstance(value, int):
        raise OptimizeError(
            f"{key!r} must be an integer, got {type(value).__name__} {value!r}",
            family="optimize_param",
        )
    if value < 1:
        raise OptimizeError(
            f"{key!r} must be >= 1, got {value}", family="optimize_param"
        )
    if cap is not None and value > cap:
        raise OptimizeError(
            f"{key!r} must be <= {cap}, got {value}", family="optimize_param"
        )
    return value


def _require_pos_float(params, key, default, *, cap=None):
    """Pull an optional positive-float param; reject bool / non-number / nan / inf / <=0 / >cap.

    The float sibling of ``_require_pos_int`` (the Hammer ``run_time_m``
    wall-cap in minutes). A bad value raises ``OptimizeError(family="optimize_param")`` (the
    param-class family). An int is accepted and coerced to float; a bool / string /
    non-number is rejected; a non-finite (nan / +-inf) is rejected; ``<= 0`` is rejected; a
    value ``> cap`` (when a cap is given) is rejected.

    ROUND-7 -- unbound ``dict`` slots, see ``_bool_param``.
    """
    if not (isinstance(params, dict) and dict.__contains__(params, key)):
        return default
    value = dict.__getitem__(params, key)
    if isinstance(value, bool):
        raise OptimizeError(
            f"{key!r} must be a number, not a bool ({value!r})",
            family="optimize_param",
        )
    if not isinstance(value, (int, float)):
        raise OptimizeError(
            f"{key!r} must be a number, got {type(value).__name__} {value!r}",
            family="optimize_param",
        )
    # ROUND-13 H-2 -- THE FINITENESS GATE MOVED ABOVE ``float(value)``, AND ASKS THE
    # QUESTION WITHOUT CONVERTING. ``math.isfinite`` is not a total predicate: on an
    # ``int`` too large for a float it RAISES ``OverflowError``, and so does the
    # ``float(value)`` that used to run first -- so ``run_time_m=10**400`` left this door
    # as an ``OverflowError``, not the ``OptimizeError(family="optimize_param")`` the
    # docstring promises, and ``optimize``'s net let it out as ``internal``. Reachable
    # from an ordinary JSON payload (a bare 400-digit integer literal). The value is
    # rendered through ``safe_repr`` so a 400-digit int cannot make the message
    # unbounded. +0 statements (a move, not an addition).
    if not is_finite_number(value):
        raise OptimizeError(
            f"{key!r} must be a finite number, got {safe_repr(value)}",
            family="optimize_param",
        )
    value = float(value)
    if value <= 0:
        raise OptimizeError(
            f"{key!r} must be > 0, got {value}", family="optimize_param"
        )
    if cap is not None and value > cap:
        raise OptimizeError(
            f"{key!r} must be <= {cap}, got {value}", family="optimize_param"
        )
    return value


def _resolve_algorithm(system, params):
    """Resolve the ``algorithm`` token to a live ``OptimizationAlgorithm`` member.

    ``algorithm`` defaults to ``"DLS"`` (``DampedLeastSquares``); ``"OD"`` is
    ``OrthogonalDescent`` (the ONLY two members); ``"Hammer"`` is the
    global-search escape — validated as a token but NOT an ``OptimizationAlgorithm`` member
    (it opens a different ``Tools`` resource), so it returns ``("Hammer", None)`` and the
    caller HARD-forks on it. Anything else -> ``OptimizeError(family="optimize_param")``.
    Returns ``(token, member)``.
    """
    token = dict.get(params, "algorithm", "DLS")  # base slot (selects the FORK)
    if token == _ALGORITHM_TOKEN_HAMMER:
        # Hammer is NOT an OptimizationAlgorithm member — validate the token, do NOT resolve
        # it against the enum (§2.1). The caller forks to _optimize_hammer_impl on member None.
        return _ALGORITHM_TOKEN_HAMMER, None
    if token not in _ALGORITHM_TOKEN_TO_MEMBER:
        raise OptimizeError(
            "algorithm must be one of "
            f"{sorted(set(_ALGORITHM_TOKEN_TO_MEMBER) | {_ALGORITHM_TOKEN_HAMMER})}, "
            f"got {token!r}",
            family="optimize_param",
        )
    enum_type = _oc._optimization_algorithm_enum(system)
    try:
        member = _resolve_enum(enum_type, _ALGORITHM_TOKEN_TO_MEMBER[token])
    except ToolParamError as exc:
        # ROUND-13: guarded render. A bare ``str(exc)`` inside an ``except`` re-enters
        # the exception's own ``__str__``; if that throws, this door raises something that
        # is NOT an ``OptimizeError`` and ``optimize``'s net (which catches only that)
        # lets it out as ``internal``. +0 statements.
        raise OptimizeError(safe_exc(exc), family="optimize_param")
    return token, member


# --------------------------------------------------------------------------- #
# Best-restore checkpoint helpers. INLINE (a deliberate small
# duplication of the aperture_ramp / apply_lens_spec / tolerance SaveAs->LoadFile pattern —
# aperture_ramp imports optimize, so optimize_run must NOT import back from it (cycle);
# there is no shared library primitive, so this is NOT a duplication violation). All NEVER raise.
# --------------------------------------------------------------------------- #
def _forward_slash(path):
    """Normalize to a forward-slash path (#73: SaveAs/LoadFile want forward slashes)."""
    return str(path).replace(os.sep, "/").replace("\\", "/")


def _ckpt_reap(path):
    """Remove the temp checkpoint ``.zmx`` AND the engine's ``.ZDA`` companion (#59).

    The live engine's ``SaveAs`` writes a native ``.ZDA`` binary (same stem), so an unlink
    of the ``.zmx`` placeholder alone LEAKS it. Globs the unique mkstemp token stem in the
    temp dir (scoped to this token, so it can never delete a foreign file). NEVER raises —
    a reap failure must never mask the run outcome.
    """
    if not path:
        return
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:  # noqa: BLE001 — a reap failure must not mask the run outcome
        pass
    try:
        directory = os.path.dirname(path)
        base = os.path.basename(path)
        stem, _ext = os.path.splitext(base)
        for hit in glob.glob(os.path.join(directory, stem + "*")):
            try:
                if os.path.exists(hit):
                    os.remove(hit)
            except Exception:  # noqa: BLE001 — a per-file reap failure never masks the outcome
                pass
    except Exception:  # noqa: BLE001 — a reap glob failure never masks the outcome
        pass


def _resolve_sink(session, run_id):
    """Resolve the optimizer's artifact sink (persistence-workspace). NEVER raises.

    Prefer an explicitly-wired ``session.artifact_sink`` (back-compat); else FALL BACK
    to a PER-RUN FORENSIC sink under ``<root>/candidates/trail/<run_id>``. The trail
    no longer writes into the owner's ``candidates/zmx`` folder and no longer consumes
    a design's candidate index: a per-pass snapshot has no design identity, so none is
    invented. Counter from 0 per run, collision guard ACTIVE.

    The fallback BUILD touches makedirs only (NO engine — its save_as defers
    ``session.system`` to call time); only an unwritable root makes it raise -> we
    degrade to ``None`` (the caller emits the bug-3 warning ONLY in that case).

    Resolved ONCE and THREADED, never re-resolved per snapshot: three independent
    resolutions of one run's sink is three chances to disagree about where the trail
    lives, and with a per-run directory a second resolution would trip the collision
    guard on its own run's directory.
    """
    sink = getattr(session, "artifact_sink", None)
    if sink is not None:
        return sink
    try:
        return _wsp.trail_sink(session, run_id)
    except Exception:  # noqa: BLE001 — unwritable root -> no sink; caller warns
        return None


def _snapshot(session, label, meta, trail, sink):
    """Take one artifact snapshot, append its trail row; NEVER raises (decoupled).

    Reads the ``SnapshotResult`` via ``dataclasses.asdict`` so the source never
    forms the dotted ``result.<the snapshot-index field>`` literal the release guard
    guard flags as a legacy converter file-extension. Resolves the sink via
    ``_resolve_sink``, resolved ONCE per run by the caller and THREADED in; a
    sink that is STILL None (the workspace-root unwritable case) yields no row here
    (the caller emits the warning once, up front). Returns the row dict (or ``None``
    when no sink), so the caller can detect a failed snapshot.
    """
    if sink is None:
        return None
    # boundary guard: the spec mandates snapshot() NEVER aborts optimize. The
    # ArtifactSink honors its never-raise contract, but a non-conforming/custom sink
    # (or a future regression) that DOES raise must NOT propagate out of optimize and
    # leak the optimizer (the per-pass points are inside the reaping context). Degrade
    # any raise to an ok=False trail row instead.
    try:
        result = sink.snapshot(label, meta)
        fields = asdict(result)
        row = {
            "label": fields["label"],
            "ok": fields["ok"],
            "path": fields["path"],
            "bytes": fields["bytes"],
            "seq": fields["seq"],
            "error": fields["error"],
        }
    except Exception as exc:  # noqa: BLE001 — a snapshot raise never aborts optimize
        row = {
            "label": label,
            "ok": False,
            "path": None,
            "bytes": 0,
            "seq": None,
            "error": f"snapshot raised: {safe_exc(exc, repr_form=True)}",
        }
    trail.append(row)
    return row


# The OptimizeError families that are EXPECTED-failure classes the handler returns
# as an ``{ok:false}`` envelope — NOT raised past its boundary.
# ``optimize_run_failed`` is constructed directly as an envelope in the run loop;
# the families here are the param/unavailable gates that raise from helpers and are
# caught + converted to the same envelope shape at the handler boundary.
_ENVELOPE_FAMILIES = frozenset({
    "optimize_param",
    "optimize_unavailable",
    "optimize_stop_on_glass_vertex",
    "optimize_stop_unfixable",
    "optimize_merit_uncomputable",   # NEW — defensive; current paths build it directly
    "optimize_negative_weight",      # built directly at both gates; listed for the boundary
})


def optimize(session, params):
    """THE CAPSTONE closed loop: preflight -> open-once -> run -> verdict -> reap.

    Locked §a/§c flow:

    1. Embed the dry_run preflight (§d gate). ``no_variables`` / ``no_merit`` /
       ``merit_uncomputable`` (a finite ``>= 1e9`` could-not-compute sentinel)
       short-circuit to the ``optimize_*`` envelope WITHOUT opening (or reaping)
       anything (``merit_uncomputable`` -> ``optimize_merit_uncomputable``).
    2. Validate ``cycles`` / ``cores`` / ``max_passes`` / ``algorithm`` ->
       ``optimize_param`` on a bad value (before opening).
    3. Snapshot ``pass00_before`` (BEFORE the optimizer opens — the forensic
       starting ``.zmx`` predates any mutation).
    4. ``_optimizer_session`` opens ``OpenLocalOptimization()`` ONCE (``None`` ->
       ``optimize_unavailable``, no try/finally entered), configures Algorithm +
       cores, and ``Close()``s in ``finally`` (the reap). FIRST in the open body
       (§2b): a guarded ``opt.IsValid`` read — ``False`` short-circuits to
       ``optimize_merit_uncomputable`` (carrying ``opt.ErrorMessage``, ``passes=0``,
       no cycles run, still reaped by the finally); an UNREADABLE read is ``unknown``
       (``_read_is_valid``): the run proceeds but is DISCLOSED (``is_valid_read: "unknown"``
       plus one ``warning`` sentence), never certified as evaluable.
    5. Read ``merit_before`` from ``mfe.CalculateMeritFunction()``. Run
       ``max_passes`` passes, each ``RunAndWaitWithTimeout(<what is left of
       time_budget_s>)``; after each pass read ``opt.CurrentMeritFunction``, snapshot
       ``pass{NN}_after``, classify the pass verdict, EARLY-STOP on ``stable``. A pass
       that times out is ``Cancel()``-ed, snapshotted, and ends the loop with
       ``budget_reached=True`` (still ``ok=True``; the audits below run on the partial
       lens). An engine run failure (the timed run reports neither ``Completed`` nor
       ``TimedOut``, a cancelled run does not stop, or ``opt.Succeeded``->False) ->
       ``optimize_run_failed`` (``ok=False``).
    6. After Close, re-read ``mfe.CalculateMeritFunction()`` and cross-check it
       against the optimizer's ``CurrentMeritFunction`` (the tripwire;
       non-fatal — flags ``merit_readback_disagreement`` + a warning, never gates
       the verdict). ROUND-13: "non-fatal" is now TRUE. The read is guarded
       (``_io.safe_call``); a throw yields the string sentinel
       ``"<the post-Close MFE re-read threw>"``, which reads as a disagreement and is
       echoed verbatim in ``mfe_recalc`` — so the caller still gets its ``run_id``,
       ``artifact_trail`` and verdict. Until this round the read sat outside every
       ``try`` and a throw discarded all three.
    7. classify_verdict(merit_before, merit_after) and return the verdict dict
       (``ok=True`` even on stable/diverged).

    EXPECTED failures (``optimize_param`` bad-arg, ``optimize_unavailable`` second-
    open-None) are returned as the ``{ok:false}`` envelope (not
    raised past this boundary). An unexpected/internal raise (a true engine fault,
    or pythonnet driven wrong) propagates to dispatch's never-raise envelope.

    BREAKING CHANGE: ``optimize`` REFUSES a stop on a glass vertex by
    DEFAULT (``require_free_stop=True``) — it returns the
    ``optimize_stop_on_glass_vertex`` envelope (``ok=False``) and opens NOTHING (no
    optimizer, no reap) instead of running. A real aperture stop is a free-standing
    dummy AIR surface, not coincident with a lens vertex. For a vertex-stop system,
    either pass ``auto_normalize=True`` (refactor the stop free, then optimize) or
    ``require_free_stop=False`` (skip the guard and optimize the raw vertex-stop
    system) — or run ``normalize_stop`` first. Earlier callers that optimized a
    vertex-stop sample directly (e.g. the Cooke 40-degree triplet) must now opt out
    explicitly. (§6.3.)
    """
    try:
        return _optimize_impl(session, params)
    except OptimizeError as exc:
        family = getattr(exc, "family", "optimize")
        if family in _ENVELOPE_FAMILIES:
            return _oc.error_envelope("optimize", family, safe_exc(exc))
        raise


def _optimize_impl(session, params):
    """The optimize body (see ``optimize`` for the contract)."""
    system = session.system
    wall_start = time.time()

    # (0) the dummy-stop guard params. Bad value -> optimize_param.
    require_free_stop = _bool_param(params, "require_free_stop", True)
    auto_normalize = _bool_param(params, "auto_normalize", False)
    # the opt-in per-config-thin nudge. Read EARLY (before any gate) so a bad
    # value is rejected -> optimize_param even with NO offender (zero mutation, engine unopened).
    # Default False PRESERVES the fail-closed optimize_per_config_thin hard-refuse.
    recover_thin = _bool_param(params, "recover_thin", False)
    # GRIN : the opt-in no-floor spread-check envelope. Read EARLY (before the
    # preflight) so a bad value refuses opening NOTHING (the recover_thin precedent). None
    # when absent -> the floored path's box audit still runs (weight-/param-independent).
    grin_dn_max = _grin_dn_max_param(params)
    # The trail-directory name, refused EARLY (zero mutation) if it could escape the
    # trail folder -- see ``_workspace_paths.trail_run_id``. Generated when absent.
    run_id = _wsp.trail_run_id(params)
    guard_warning = None
    # The timed Hammer run: its params and refusals, BEFORE anything below mutates the lens.
    timed, refusal = _ht.preflight(system, params)
    if refusal is not None:
        return refusal

    # (1) embed the preflight gate — open NOTHING on a fail. The stop-convention
    # gate rides here (after no_variables/no_merit) when require_free_stop is True.
    (ok, family, variables, number_of_operands, merit_pre,
     stop_idx, stop_material) = _oc._preflight(
        system, require_free_stop=require_free_stop
    )
    if not ok and family == "stop_on_glass_vertex":
        # A vertex stop. With auto_normalize, refactor first then proceed;
        # else refuse, opening NOTHING (the §6.4 envelope; consistent with the
        # no_variables/no_merit short-circuit — ZERO optimizers opened, no reap).
        if not auto_normalize:
            return _dt.ride(_stop_vertex_envelope("optimize", stop_idx, stop_material), system)
        normalize_result = _auto_normalize(session, params)
        if not normalize_result.get("ok", False):
            # The refactor failed-closed (e.g. normalize_no_airspace) -> re-tag as
            # optimize_stop_unfixable, still opening NOTHING.
            return _dt.ride(_oc.error_envelope(
                "optimize",
                "optimize_stop_unfixable",
                "auto_normalize could not make the stop free-standing: "
                f"{normalize_result.get('error')}",
                stop_surface=stop_idx,
                stop_material=stop_material,
                normalize_error_family=normalize_result.get("error_family"),
            ), system)
        guard_warning = (
            f"auto_normalize refactored the stop ({normalize_result.get('action')}) "
            "before optimizing"
        )
        # Re-run the preflight on the NOW-free system (variables/merit unchanged by
        # the refactor, but normalize may have added bound operands + freed gaps).
        (ok, family, variables, number_of_operands, merit_pre,
         stop_idx, stop_material) = _oc._preflight(
            system, require_free_stop=require_free_stop
        )
    elif not require_free_stop:
        # §6.3: the guard was deliberately skipped — record the choice in the result.
        guard_warning = (
            "require_free_stop=False: the dummy-stop guard was skipped (a vertex "
            "stop, if any, was NOT refused)"
        )

    if not ok:
        # the failing-row enumeration rides ONLY the merit_uncomputable gate
        # (CONFIRMED readable — same offline pre-open state as dry_run). GATED on the family
        # so the diagnostic key is never stray on a no_variables/no_merit refusal. 0.2.3: ANY
        # refusal here can still gain the scan-disclosure keys through ``_dt.ride`` below
        # (a no_merit refusal over a malformed merit now carries ``malformed_ranges``).
        # {} on any fault -> today's payload.
        extra = (
            _oc._uncomputable_row_diagnostics(system)
            if family == "merit_uncomputable" else {}
        )
        return _dt.ride(_oc.error_envelope(
            "optimize",
            f"optimize_{family}",
            _gate_message(family, variables, number_of_operands, merit_pre),
            variables=variables,
            number_of_operands=number_of_operands,
            merit=safe_float(merit_pre),
            **extra,
        ), system)

    # (1b) the per-config THIC<=0 gate (DISJOINT optimize_per_config_thin),
    # AFTER the preflight ok-pass and BEFORE opening (or reaping) anything — the ONE
    # shared predicate, consistent with dry_run. Refuse a system carrying an
    # unbuildable per-config gap rather than optimize into / out of a garbage basin.
    # the OPT-IN nudge. Default (recover_thin=False) -> today's byte-identical
    # hard refuse (the fail-closed guard). recover_thin=True -> nudge the collapsed
    # cells to 0.001, RE-SCAN (fail-closed), and refuse if any residual survives (naming what
    # was nudged + what could not be); the disclosure is stashed for the success echo (§2.5).
    # (1a-neg) The negative-weight gate, BEFORE the thin block below -- which mutates
    # under recover_thin=true (it nudges collapsed MCE cells, rescans, and only then
    # decides). A refusal placed after that would return a design the refusing call had
    # already written to. Declared precedence: this family fires ahead of
    # optimize_per_config_thin and optimize_inert_dof. Zero measured callers author a
    # negative weight into a merit that reaches a preflight.
    #
    # WHAT THIS DOES *NOT* MAKE THE REFUSAL, and the scope is exact: non-mutating with
    # respect to the thin/nudge block. It is NOT non-mutating in general. Under
    # ``auto_normalize=True`` the stop refactor has already run ABOVE the preflight and
    # rewritten the design -- measured, surfaces 4 -> 5 and operands 105 -> 107 -- so a
    # call that refuses here can still return a changed system. That is auto_normalize's
    # own contract rather than a defect of this gate, and no placement available to this
    # gate would change it; it is written down because "provably non-mutating" without
    # the qualifier is false and a reader would rely on it.
    nw = _oc._scan_negative_weights(system)
    if nw["offenders"]:
        return _dt.ride(_negative_weight_envelope("optimize", nw), system, nw)
    nudge_disclosure = None
    thin_scan = _oc._scan_per_config_thin(system)
    thin = thin_scan["offenders"]
    if thin:
        if not recover_thin:
            return _dt.ride(_per_config_thin_envelope("optimize", thin), system, nw)
        nudged, un_nudgeable = _oc._nudge_per_config_thin(system, thin)
        thin_scan = _oc._scan_per_config_thin(system)
        thin2 = thin_scan["offenders"]
        if thin2:
            return _dt.ride(_per_config_thin_envelope(
                "optimize", thin2, nudged=nudged, un_nudgeable=un_nudgeable
            ), system, nw)
        nudge_disclosure = (nudged, un_nudgeable)

    # (1c) the inert-DOF gate (DISJOINT optimize_inert_dof), AFTER the
    # per-config-thin gate and BEFORE opening (or reaping) anything — the ONE shared
    # predicate, consistent with dry_run. Refuse a system carrying an air<->air radius/conic
    # Variable (a zero-merit-sensitivity DOF the optimizer would drift to garbage — the
    # curved-stop silent-wrong) rather than open and drift it. optimize opens NOTHING here.
    inert_scan = _oc._scan_inert_dofs(system)
    inert = inert_scan["offenders"]
    if inert:
        return _dt.ride(_inert_dof_envelope("optimize", inert), system, nw)
    _note_gate_faults(nw, thin_scan, inert_scan)

    # (2) validate the run params (before opening) — bad value -> optimize_param.
    cycles = _require_pos_int(params, "cycles", _DEFAULT_CYCLES)
    max_passes = _require_pos_int(
        params, "max_passes", _DEFAULT_MAX_PASSES, cap=_MAX_PASSES_CAP
    )
    cores = None
    if isinstance(params, dict) and dict.__contains__(params, "cores"):  # base slot
        cores = _require_pos_int(params, "cores", None)
    algorithm_token, algorithm_member = _resolve_algorithm(system, params)
    # The Hammer wall-time cap (minutes). Validated here (before opening)
    # for every algorithm — the default 1.0 is valid so DLS/OD callers are unaffected; a bad
    # value -> optimize_param with NO engine opened. USED only on the Hammer fork below.
    run_time_m = _require_pos_float(
        params, "run_time_m", _DEFAULT_RUN_TIME_M,
        cap=_ht.TIMED_RUN_CAP if timed is not None else _RUN_TIME_M_CAP
    )
    time_budget_s = _require_pos_float(
        params, "time_budget_s", _rb.DEFAULT_TIME_BUDGET_S, cap=_rb.TIME_BUDGET_S_CAP
    )


    mfe = system.MFE
    artifact_trail = []
    warning = None
    # (persistence-workspace): the optimizer trail now ALWAYS lands — _resolve_sink
    # falls back to the session-default workspace sink when no explicit one is wired.
    # The bug-3 warning fires ONLY when even that fallback build fails (an unwritable
    # workspace root), not merely because session.artifact_sink was unset.
    sink = _resolve_sink(session, run_id)
    if sink is None:
        warning = (
            "could not build an artifact sink (workspace root unwritable?); "
            ".zmx trail not captured"
        )

    # (3) snapshot pass00_before BEFORE the optimizer opens (predates any mutation).
    before_row = _snapshot(
        session,
        "pass00_before",
        {"run_id": run_id, "pass": 0, "cycles": cycles, "algorithm": algorithm_token},
        artifact_trail,
        sink,
    )
    if before_row is not None and not before_row["ok"]:
        # F-E (round 5) — MERGE, never overwrite. Every other merge site in this module
        # already routes through ``_merge_warning``; this one did not, and a bare
        # assignment here deletes whatever an earlier detection put in the channel.
        #
        # ROUND-7 — THE JUSTIFICATION THIS COMMENT USED TO CARRY WAS FALSE, AND ITS
        # OWN TEST SAID SO IN THE SAME COMMIT. It read "an unwritable workspace root sets
        # the sink warning 10 lines up AND makes this snapshot fail as a DIRECT
        # consequence", i.e. it named a scenario where BOTH halves are populated and the
        # bare assignment eats the more important one.
        # ``test_fe_the_pass00_site_cannot_clobber_the_sink_warning_TODAY`` MEASURES the
        # opposite and asserts ``"pass00_before snapshot failed" not in warning``: an
        # unwritable root makes ``_resolve_sink`` return ``None``, ``_snapshot`` then
        # returns ``None`` (no row at all), ``before_row is None``, and this branch never
        # runs. The test is right. The two halves are MUTUALLY EXCLUSIVE on that input,
        # not simultaneous.
        #
        # THE EARLIER ESCAPE HATCH IS NOW STRUCTURALLY CLOSED, AND THE VERDICT ON
        # THE ``:1201`` MERGE IS **DEAD**, not "unknown". This paragraph replaces an earlier one,
        # which is RETIRED rather than edited, because the fact it rested on is gone.
        #
        # That one kept the merge alive on a NON-DETERMINISM window: ``_resolve_sink`` was
        # called THREE times per ``optimize()`` (here, and once inside each
        # ``_snapshot``), so a first call could fail while a later one succeeded and both
        # halves would populate. Axis A3 resolved the sink ONCE and THREADED it: measured
        # on this revision, ``_resolve_sink`` has exactly ONE ``ast.Call`` site in this module
        # (line 1158) and ``_snapshot`` takes ``sink`` as a PARAMETER and never calls the
        # resolver. **There is no later call to disagree with the first.**
        #
        # So the two halves are mutually exclusive BY CONSTRUCTION, on one resolution:
        # ``sink is None`` sets the warning above and ``_snapshot`` returns ``None`` on
        # its first statement (``if sink is None: return None``), so ``before_row is
        # None`` and this branch cannot run; ``sink is not None`` leaves the warning
        # channel empty here. That is a stronger statement than the earlier "unreachable under
        # a deterministic resolver" — the resolver is no longer ASKED twice, so its
        # determinism is not a premise at all.
        #
        # **THE MERGE STAYS, and the reason is now the only reason left:** it costs
        # nothing and it is the correct shape if ``warning`` ever gains a SECOND source
        # before this line. That residual premise — "``warning`` has no other source at
        # this point" — is the one thing still unenforced, and it is what
        # ``test_fe_the_pass00_site_cannot_clobber_the_sink_warning_TODAY`` pins.
        warning = _merge_warning(
            warning, f"pass00_before snapshot failed: {before_row.get('error')}"
        )

    # (3b) The HARD Hammer fork. AFTER the shared preflight gates, the
    # param validation, the sink-warning, AND the pass00_before snapshot — Hammer opens a
    # DIFFERENT Tools resource + commits in place (best-restore), so it is a distinct impl,
    # NOT reached on the DLS path (the _resolve_cycles_member call + the _optimizer_session
    # block below are DLS-only). Same agent surface + envelope shape.
    if algorithm_token == _ALGORITHM_TOKEN_HAMMER:
        return _ht.route(timed, system, lambda: _optimize_hammer_impl(
            session, system, mfe,
            run_time_m=run_time_m,
            cores=cores,
            cycles=cycles,
            run_id=run_id,
            artifact_trail=artifact_trail,
            sink=sink,
            guard_warning=guard_warning,
            # Hammer is bounded by run_time_m and never reads time_budget_s (0 statements).
            warning=_merge_warning(warning, (
                f"Hammer does not use time_budget_s; run_time_m={run_time_m:g} minute(s) applied. "
                "Pass run_time_m to set the Hammer time."
            ) if (isinstance(params, dict) and dict.__contains__(params, "time_budget_s")
                  and not dict.__contains__(params, "run_time_m")) else None),
            variables=variables,
            wall_start=wall_start,
            nudge_disclosure=nudge_disclosure,
            grin_dn_max=grin_dn_max,
            negative_weight_scan=nw,
            timed=timed,
        ))

    # (4) open the optimizer ONCE; (5) run the bounded passes; (4-finally) reap.
    # The cycle COUNT is set on opt.Cycles (an OptimizationCycles enum member, snapped
    # to the nearest fixed rung) BEFORE the run — RunAndWaitForCompletion() takes NO
    # arguments on the live engine.
    try:
        cycles_member, cycles_member_name = _oc._resolve_cycles_member(system, cycles)
    except ToolParamError as exc:
        raise OptimizeError(safe_exc(exc), family="optimize_param")  # ROUND-13
    # §c step 3: capture merit_before from mfe.CalculateMeritFunction() AND
    # cross-check it against opt.InitialMeritFunction (equal). The MFE read is
    # taken here (the system pre-mutation snapshot); the optimizer's own
    # InitialMeritFunction is read after open, below.
    merit_before = mfe.CalculateMeritFunction()
    opt_current = merit_before
    passes_run = 0
    desync = False
    budget = _rb.Budget(time_budget_s)
    with _oc._optimizer_session(
        system, algorithm_member=algorithm_member, cores=cores,
        cycles_member=cycles_member,
    ) as (opt, cores_used):
        # (4b) Authoritative pre-run readiness (§2b). The preflight sentinel already
        # short-circuited the common 9e9 case before opening; THIS catches the rare
        # merit < ceiling yet engine-invalid borderline, 100% faithful (the engine's own
        # IsValid + ErrorMessage). GUARDED: an IsValid read-throw is ``unknown`` (not valid, not
        # invalid): the run proceeds but is DISCLOSED via ``iv_keys`` — never crash. The
        # optimizer is still reaped by _optimizer_session's finally (return-inside-with).
        is_valid = _read_is_valid(opt)
        iv_keys = {"is_valid_read": "unknown"} if is_valid is None else {}
        if is_valid is False:
            # §4.2: the IsValid:False detection is SELF-CONTAINED — it must always
            # produce optimize_merit_uncomputable. A degraded engine that throws a
            # NON-AttributeError (.NET remoting fault) on read, or returns a proxy whose
            # __bool__/__str__ throws, would otherwise escape the branch and degrade the
            # family to opaque `internal`. _safe_error_message owns EVERY failure mode ->
            # a non-empty str (no trailing `or` to re-expose a __bool__-raising proxy).
            err_msg = _safe_error_message(opt, "the merit function cannot be evaluated")
            return _dt.ride(_oc.error_envelope(
                "optimize",
                "optimize_merit_uncomputable",
                _merit_uncomputable_run_message(err_msg),
                run_id=run_id,
                passes=0,
                artifacts=artifact_trail,
                # BEST-EFFORT — post-open MFE readability is UNPROVEN (§4.1). The
                # never-raise helper attaches the key if the read succeeds, else {} and the
                # envelope ships without it. Non-mutating; the optimizer is still reaped by
                # _optimizer_session's finally (return-inside-with).
                **_oc._uncomputable_row_diagnostics(system),
            ), None, nw)

        # The optimizer's OWN starting merit — the consistent-source baseline for the
        # verdict. Cross-check it against the MFE before-read (equal). If they
        # disagree beyond the readback tol, the engine is desynced/pre-baked: flag it
        # and classify CONSERVATIVELY from the optimizer's own Initial-vs-Current pair
        # (never report "improved" on a desync — a stale MFE delta is not proof of a
        # real run).
        opt_initial = getattr(opt, "InitialMeritFunction", merit_before)
        if _oc._readback_disagreement(opt_initial, merit_before):
            desync = True

        # The early-stop baseline tracks the PREVIOUS pass's merit: a plateau
        # over the previous pass is "no further improvement" -> early-stop. Seed it
        # with the optimizer's own start.
        prev_merit = opt_initial
        for pass_index in range(max_passes):
            # One budget for the whole call: each pass gets what is left of it, and
            # only time inside a pass is charged.
            run_state, run_detail = budget.run_pass(opt)
            if run_state == "no_time_left":
                break
            passes_run += 1
            # Engine-level run failure (a COMPLETED-but-failed run, distinct from a
            # diverged result): the timed run reported neither Completed nor TimedOut, a
            # cancelled run did not stop, OR Succeeded->False.
            opt_succeeded = bool(getattr(opt, "Succeeded", True))
            if run_state == "failed" or not opt_succeeded:
                err_msg = (run_detail if run_state == "failed"
                           else _safe_error_message(opt, "run failed"))
                # The finally in _optimizer_session still Close()s the optimizer.
                return _dt.ride(_oc.error_envelope(
                    "optimize",
                    "optimize_run_failed",
                    str(err_msg),
                    run_id=run_id,
                    passes=passes_run,
                    artifacts=artifact_trail,
                    **(iv_keys and dict(iv_keys, warning=_IS_VALID_UNKNOWN_MSG)),
                    # A stop that could not be confirmed is said in a field, not only
                    # in the text. Absent on every other envelope: an absent key makes no claim.
                    **({"stop_confirmed": False, "stop_unconfirmed_reason": budget.stop_unconfirmed}
                       if budget.stop_unconfirmed else {}),
                ), None, nw)

            opt_current = opt.CurrentMeritFunction
            after_row = _snapshot(
                session,
                f"pass{pass_index:02d}_after",
                {
                    "run_id": run_id,
                    "pass": pass_index,
                    "merit_before": safe_float(merit_before),
                    "merit_after": safe_float(opt_current),
                    "cycles": cycles,
                    "algorithm": algorithm_token,
                },
                artifact_trail,
                sink,
            )
            if after_row is not None and not after_row["ok"]:
                # F-E class (round 5) — MERGE. This ran inside the pass loop, so the bare
                # assignment discarded the sink warning, the pass00_before failure AND
                # every earlier pass's failure: on an unwritable root the caller saw only
                # the LAST pass's snapshot error.
                warning = _merge_warning(
                    warning,
                    f"pass{pass_index:02d}_after snapshot failed: "
                    f"{after_row.get('error')}",
                )

            if budget.reached:
                # The pass was cut short, so its merit says nothing about convergence:
                # no pass-to-previous verdict, no early-stop reading.
                break

            # early-stop on a PASS-TO-PREVIOUS stable verdict (no further
            # improvement over the prior pass — the true convergence gate). Comparing
            # to the ORIGINAL merit_before would never early-stop a plateau.
            pass_verdict = _oc.classify_verdict(prev_merit, opt_current)
            if budget.note_pass(pass_verdict, _improvement_pct(prev_merit, opt_current)):
                break
            prev_merit = opt_current

        # Capture the canonical run result (the optimizer's own post-run value)
        # WHILE the handle is still live (before the finally Close()).
        merit_after = opt.CurrentMeritFunction
        # On a budget stop the status is the one read AT the stop (before Cancel).
        status = budget.status_text(opt)
        succeeded = bool(getattr(opt, "Succeeded", True))

    # (6) tripwire: re-read the MFE AFTER Close (it survives teardown)
    # and cross-check the optimizer's captured CurrentMeritFunction. Non-fatal.
    #
    # ROUND-13 H-3 -- AND IT IS NOW ACTUALLY NON-FATAL. This read sat OUTSIDE every
    # ``try`` while step 6 of the docstring called it "non-fatal". A throw here (the
    # engine channel dying between the optimizer's Close and this read is exactly the
    # window it happens in) stranded the caller with a MUTATED design, no ``run_id``, no
    # ``artifact_trail`` and no verdict -- everything this function had already earned,
    # discarded at the last step. The ``lambda`` is load-bearing: a bridged .NET handle
    # after teardown can fail on the ATTRIBUTE lookup, not only on the call, and
    # ``safe_call(mfe.CalculateMeritFunction)`` would resolve the attribute BEFORE the
    # guard. The sentinel is a string, so ``_readback_disagreement`` sees a non-number
    # (True, via ``_is_nonfinite``) and the disagreement warning fires naming it, while
    # ``safe_float`` passes it through to ``mfe_recalc`` in the envelope unchanged.
    # +0 statements.
    mfe_recalc = safe_call(lambda: mfe.CalculateMeritFunction(),
                           "<the post-Close MFE re-read threw>")
    disagreement = _oc._readback_disagreement(merit_after, mfe_recalc)
    if disagreement:
        # F-E class (round 5) — MERGE. The Hammer tail's twin of this block ALREADY merges
        # (``_merge_warning(warning, "merit read-back disagreement: ham...")``); the DLS
        # tail overwrote, so on this path a read-back disagreement erased the sink and
        # snapshot warnings. Sibling divergence, fixed toward the correct sibling.
        warning = _merge_warning(
            warning,
            "merit read-back disagreement: opt.CurrentMeritFunction="
            f"{merit_after!r} vs mfe.CalculateMeritFunction()={mfe_recalc!r}",
        )

    # (7) classify the verdict from the OPTIMIZER's OWN pair (Initial-vs-Current) —
    # a consistent source (§c step 3). On a desync (the optimizer's InitialMeritFunction
    # disagreed with the MFE before-read), classify conservatively: if the optimizer's
    # own Initial≈Current it is stable/no-op REGARDLESS of the MFE delta — a stale MFE
    # before-value must never be reported as "improved" on a true no-op. We compute the
    # verdict from (opt_initial, merit_after) and also cross-check it against the MFE
    # before-read; the optimizer's own pair is authoritative.
    verdict = _oc.classify_verdict(opt_initial, merit_after)
    warning = _merge_warning(warning, budget.warning(passes_run))
    if desync:
        # F-E class (round 5) — MERGE. ``disagreement`` (merit_after vs the post-Close MFE
        # recalc) and ``desync`` (opt_initial vs the pre-run MFE read) are INDEPENDENT
        # predicates that can both hold; the bare assignment here clobbered the
        # disagreement sentence six lines up, and the sink/snapshot warnings with it.
        warning = _merge_warning(
            warning,
            "optimizer InitialMeritFunction desync: opt.InitialMeritFunction="
            f"{opt_initial!r} vs mfe.CalculateMeritFunction()={merit_before!r}; "
            "verdict classified from the optimizer's own Initial-vs-Current pair",
        )
    # The reported delta uses the optimizer's own pre/post pair (the consistent source)
    # so improvement_abs/pct never mixes the MFE before with the optimizer after.
    improvement_abs = _improvement_abs(opt_initial, merit_after)
    improvement_pct = _improvement_pct(opt_initial, merit_after)

    # Surface the guard note (auto_normalize ran / require_free_stop skip)
    # alongside any run-time warning — neither should clobber the other (§6.3).
    warning = _merge_warning(
        guard_warning,
        _merge_warning(warning, _IS_VALID_UNKNOWN_MSG if iv_keys else None),
    )

    # MCE: the config-span disclosure + the single-config-over-multi-config
    # WARN (NEVER a refusal). Merge the span warning with the run-time warning.
    span = _config_span_disclosure(system)
    warning = _merge_warning(warning, span["warning"])

    # non-blocking ray-free-merit WARN — the merit exists here
    # (a run completed). Merged with the run-time + span warnings (all may be None).
    warning = _merge_warning(warning, _oc._scan_rayfree_merit(system))
    # The malformed-range linter (structured key applied to the result).
    warning, _s3_keys = _malformed_range_finding(system, warning)

    # Post-optimize edge / buried-center audit — ONCE on the RESULT,
    # after the pass loop + optimizer Close(). Reuses check_clearance (agreement by
    # construction: the edge number is check_clearance's edge geometry, NOT
    # MNEG.Value — the SEQ wizard floors at Surf1's larger aperture, ~40% divergent),
    # fully guarded, additive keys, never flips ok, never raises. Only the SUCCESS
    # return is hooked (a failed/refused/uncomputable run has no completed geometry).
    # Each resolver returns (floor_or_None, provenance). ``None`` means the
    # floor was NOT ESTABLISHED, and the audit must not silently substitute a default for
    # it -- ``_edge_audit_warnings`` audits that axis at 0.0 so a NEGATIVE edge still
    # fires, and emits ``thin_edge_net_withheld_warning`` naming the [0, floor)
    # thresholding it withheld.
    # THAT CLAUSE USED TO BE FALSE. It read "and discloses that the [0, floor)
    # thresholding did not run" while the whole emitted envelope was a single
    # ``geometry_audit`` key carrying no such statement anywhere -- so the comment
    # asserted a disclosure existed and nobody built it. The key named above makes it
    # true. The disclosure is GLASS-ONLY and that is MEASURED: nothing reads an AIR
    # gap's ``threshold``, so an unestablished AIR floor withholds no thresholding to
    # disclose.
    audit_floor, glass_basis = _resolve_audit_glass_floor(system)
    # dogfood F-2: the AIR floor resolves from the design's OWN authored bound too,
    # rather than the hardcoded default it used to be handed.
    #
    # THIS COMMENT USED TO END "so geometry_audit.basis reports the
    # floors ACTUALLY used on BOTH axes", which is FALSE and was the THIRD live copy of
    # a claim round 4 corrected in two other places in the same change. Measured with
    # both axes UNESTABLISHED: check_clearance WAS GIVEN {min_glass: 0.0, min_air: 0.0}
    # while basis PUBLISHES {min_glass: None, min_air: None}. ``basis`` reports WHAT THE
    # AUDIT WAS GIVEN as a RESOLVER RESULT -- each axis's own resolved floor and where it
    # came from -- and on an unestablished axis that is ``None``, never the 0.0 the call
    # really ran at. Read the (value, provenance) PAIR, never the number alone.
    air_floor, air_basis = _resolve_audit_air_floor(system)
    edge_audit = _edge_audit_warnings(
        session, audit_floor, air_floor, glass_basis, air_basis)

    result = {
        "ok": True,
        "verdict": verdict,
        "improved": verdict == "improved",
        "merit_before": safe_float(opt_initial),
        "merit_after": safe_float(merit_after),
        "improvement_abs": safe_float(improvement_abs),
        "improvement_pct": safe_float(improvement_pct),
        "algorithm": algorithm_token,
        "cycles": cycles,
        "cycles_member": cycles_member_name,
        "cores": cores_used,
        "succeeded": succeeded,
        "status": status,
        "wall_time_s": safe_float(round(time.time() - wall_start, 4)),
        # The optimizer's own run time, which is what ``time_budget_s`` bounds; the
        # audits after the run are inside ``wall_time_s`` and outside the budget.
        "run_time_s": safe_float(round(budget.spent, 4)),
        "time_budget_s": time_budget_s,
        "budget_reached": budget.reached,
        "variables_count": variables,
        "passes": passes_run,
        # What ended the pass loop, so a caller need not infer it from the two keys above:
        # a stable pass ON the last allowed pass reads passes == max_passes too.
        "max_passes": max_passes,
        "stop_reason": budget.stop_reason(),
        "last_pass_improvement_pct": safe_float(budget.last_pass_gain_pct),
        "run_id": run_id,
        # WHERE the forensic trail landed. It is a per-run directory under
        # candidates/trail/ and is NOT the owner's candidates/zmx folder: a
        # per-pass snapshot has no design identity, so it names no design and
        # consumes no design's candidate index.
        "artifacts_dir": getattr(sink, "run_dir", None),
        "workspace_root": _wsp.workspace_root(session),
        "merit_desync": bool(desync),
        "mfe_merit_before": safe_float(merit_before),
        "merit_readback_disagreement": bool(disagreement),
        "merit_spans_configs": span["merit_spans_configs"],
        "n_configs": span["n_configs"],
        "configs_covered": span["configs_covered"],
        "merit_scalar_multi_config": span["merit_scalar_multi_config"],
        **iv_keys,
        "readback": {
            "opt_current": safe_float(merit_after),
            "mfe_recalc": safe_float(mfe_recalc),
        },
        "artifacts": artifact_trail,
        "warning": warning,
    }
    result.update(_s3_keys)    # the structured malformed-range finding (additive)
    # The gate's own scan, disclosed on the success side. It is the result captured
    # BEFORE the run, deliberately: re-scanning here would answer a different question
    # and could disagree with the gate that let this run start.
    warning, _nw_keys = _negative_weight_disclosure(nw, warning)
    result.update(_nw_keys)
    # WRITE IT BACK. ``result`` was constructed above with the warning as it stood THEN,
    # so reassigning the local alone ships the machine-readable key with its human
    # sentence silently dropped — half a disclosure, which is worse than none because
    # the key's presence reads as "this was reported".
    result["warning"] = warning
    result.update(edge_audit)  # 0-6 additive geometry-audit keys; never overwrites a base key
    # GRIN §4.4: the post-optimize GRIN index audit — ONCE on the RESULT, after the
    # edge audit (the both-tails drift-pin). Additive keys, never flips ok,
    # never raises. The box audit runs regardless of grin_dn_max (weight-/param-independent).
    result.update(_grin_index_audit_warnings(session, grin_dn_max))
    # The post-optimize merit<->reality (chromatic-blindness) audit — ONCE on
    # the RESULT, additive keys, never flips ok, never raises. merit_scalar = the in-hand
    # merit_after (human context; NO extra CalculateMeritFunction call).
    result.update(_merit_reality_divergence_warning(session, safe_float(merit_after)))
    # (§2.5): the opt-in-nudge success disclosure (per_config_thin_nudged +
    # the pairing/knife-edge warning). Absent (byte-identical) when nothing was nudged.
    result = _with_advisories(_apply_nudge_disclosure(result, nudge_disclosure))
    # optimize-verdict-qualification : qualify the merit verdict against the CONFIRMED
    # geometry evidence, LAST (so the bounded headline folds into the finished `warning`).
    result = _qualify_verdict(result)
    return result


def _optimize_hammer_impl(session, system, mfe, *, run_time_m, cores, cycles, run_id,
                          artifact_trail, guard_warning, warning, variables, wall_start,
                          sink=None, nudge_disclosure=None, grin_dn_max=None,
                          negative_weight_scan=None, timed=None):
    """The Hammer (global-search) fork of ``optimize`` (§2.4/§2.5).

    Hammer opens ``Tools.OpenHammerOptimization()`` (NOT the local optimizer), sets
    ``AutomaticOptimization``+``TargetRunTimeM``, runs ONE bounded ``_rb.run_hammer_bounded`` call
    (``RunAndWaitWithTimeout(run_time_m * 60 + grace)``; on ``TimedOut`` ``Cancel()``, then
    ``WaitForCompletion()``) that COMMITS to the live LDE, and best-restores the pre-run design if the result came out
    WORSE (never return worse than entry). The result dict is a PARALLEL build that CALLS the
    same leaf helpers the DLS tail uses (no DLS refactor), so the
    ``negative_air_gap_warning`` (via ``_edge_audit_warnings``) rides a Hammer result too.

    ``timed`` (None for the run above) selects the TIMED path, planned by ``_hammer_timed``: the
    same checkpoint, never-worse restore and result build, but the run is manual
    (``AutomaticOptimization`` False, ``RunAndWaitWithTimeout`` for ``run_time_m`` minutes, then
    ``Cancel()`` and ``WaitForCompletion()``, where the result reaches the lens), the Substitute
    solves' ``Catalog`` field is written for the run and put back after the handle closes, and
    ``Succeeded`` is not a gate. ``_hammer_timed.route`` adds the timed result keys. The automatic
    result adds ``hammer_bound_s`` (its bound in seconds) and ``budget_reached``.

    All reaps run in the ``finally``: the checkpoint ``.zmx``/``.ZDA`` is glob-reaped (#59)
    and ``_hammer_session`` ``Close()``s the optimizer. Failure classes reuse the
    ``_ENVELOPE_FAMILIES`` (``optimize_unavailable`` / ``optimize_merit_uncomputable`` /
    ``optimize_run_failed``).
    """
    opt_initial = merit_before = mfe.CalculateMeritFunction()

    # Best-restore checkpoint BEFORE Hammer mutates in place (Hammer commits to the live LDE).
    # A SaveAs hiccup -> best-restore unavailable (checkpoint:false + a warning), NOT a refusal
    # (Hammer AUTO keeps the best found — a documented degrade). Precedent: the SaveAs
    # repoints system.SystemFile to the temp path (benign — save_candidate/promote_best do
    # their own SaveAs to the workspace).
    checkpoint_ok = False
    ckpt_fwd = None
    try:
        fd, raw = tempfile.mkstemp(suffix=".zmx", prefix=_HAMMER_CKPT_PREFIX)
        os.close(fd)
        ckpt_fwd = _forward_slash(raw)
        system.SaveAs(ckpt_fwd)                       # #73 forward slash
        checkpoint_ok = True
    except Exception:  # noqa: BLE001 — a SaveAs hiccup -> best-restore unavailable, proceed
        checkpoint_ok = False

    hammer_restored = False
    warning_restore = None
    merit_after = merit_before
    status = ""
    cores_used = None
    succeeded = True
    run_failed = False
    run_failed_msg = None
    try:
        with _ht.writes(timed, system), _oc._hammer_session(
            system, run_time_m=run_time_m, cores=cores, **_ht.session_kwargs(timed)
        ) as (ham, cores_used):
            # sibling: wrap the run + post-run reads in ONE try/except so ANY mid-run
            # throw (RAWFC faults, or the CurrentMeritFunction/Status read throws after the
            # run committed) routes to the SAME run_failed restore path — a failed run must
            # restore the checkpoint, whether it failed by bool, by Succeeded, OR by throw
            # (never an opaque `internal` leak, never a mutated design left behind). The
            # restore is DEFERRED to after the `with` exit (Hammer Closes first) — we NEVER
            # LoadFile while the handle is open. (An exception from _hammer_session.__enter__
            # — the OpenHammerOptimization None-raise / a config-set throw — is OUTSIDE this
            # try, so it still surfaces as optimize_unavailable / propagates, un-swallowed.)
            try:
                # Pre-run readiness (parity with the DLS opt.IsValid guard): ONE shared
                # three-valued read; a read-throw is ``unknown`` -> proceed, DISCLOSED.
                is_valid = _read_is_valid(ham)
                iv_keys = {"is_valid_read": "unknown"} if is_valid is None else {}
                if is_valid is False:
                    # Pre-run: RAWFC was NOT called, so the design is UNMUTATED — return
                    # without a restore (the outer finally still reaps the checkpoint once).
                    err_msg = _safe_error_message(
                        ham, "the merit function cannot be evaluated"
                    )
                    return _dt.ride(_oc.error_envelope(
                        "optimize", "optimize_merit_uncomputable",
                        _merit_uncomputable_run_message(err_msg),
                        run_id=run_id, passes=0, artifacts=artifact_trail,
                        # BEST-EFFORT (§4.1) — the design is UNMUTATED here (RAWFC not
                        # yet called). Attach the enumeration if readable, else {}; reaped by
                        # the outer finally either way.
                        **_oc._uncomputable_row_diagnostics(system),
                    ), None, negative_weight_scan)
                # The automatic run is BOUNDED (run_time_m + grace), measured live;
                # ``run_name`` is "TimedOut" when the bound fired and the partial result was kept.
                ok, run_name = (_rb.run_hammer_bounded(ham, run_time_m) if timed is None
                                else (timed.run(ham, run_time_m), None))
                # A timed run, or one stopped at the bound, reads Succeeded True after a Cancel: not a gate.
                succeeded = (timed is not None or run_name == "TimedOut"
                             or bool(getattr(ham, "Succeeded", True)))
                if not bool(ok) or not succeeded:
                    # a genuinely-failed run may have committed a PARTIAL/worse
                    # mutation. Capture the failure + EXIT the `with` (Hammer closes) so the
                    # checkpoint can be restored BEFORE returning.
                    run_failed = True
                    run_failed_msg = _safe_error_message(ham, "hammer run failed")
                else:
                    merit_after = ham.CurrentMeritFunction  # read WHILE the handle is live
                    status = str(getattr(ham, "Status", ""))
            except Exception as exc:  # noqa: BLE001 — a mid-run/read throw routes to restore
                run_failed = True
                run_failed_msg = f"hammer run raised: {safe_exc(exc, repr_form=True)}"
        # --- after Close (the Hammer handle is released) ---
        if run_failed:
            # restore the entry design (the failed run may have mutated it), guarded
            # + never-raise. A missing checkpoint (SaveAs failed) can only warn.
            restore_note = None
            if checkpoint_ok:
                try:
                    system.LoadFile(ckpt_fwd, False)
                    mfe_check = mfe.CalculateMeritFunction()
                    if not _oc._readback_disagreement(mfe_check, merit_before):
                        restore_note = "the design was restored to entry"
                    else:
                        restore_note = (
                            "the restore read-back did not match entry; the live design may "
                            "be mutated — reload your last saved .zmx"
                        )
                except Exception:  # noqa: BLE001 — a restore throw never raises past the handler
                    restore_note = (
                        "the restore LoadFile threw; the live design may be mutated — reload "
                        "your last saved .zmx"
                    )
            else:
                restore_note = (
                    "no checkpoint was available (SaveAs failed); the live design may be "
                    "mutated — reload your last saved .zmx"
                )
            msg = run_failed_msg or "hammer run failed"
            return _dt.ride(_oc.error_envelope(
                "optimize", "optimize_run_failed", f"{msg} ({restore_note})",
                run_id=run_id, passes=0, artifacts=artifact_trail,
                **(iv_keys and dict(iv_keys, warning=_IS_VALID_UNKNOWN_MSG)),
            ), None, negative_weight_scan)
        # NEVER return worse than entry. Restore on a WORSE result EVEN when
        # classify_verdict bins it "stable" (within tol), OR on a NON-FINITE result — NOT
        # merely verdict=="diverged" (which misses a marginally-worse-but-stable result).
        # An IMPROVED (merit_after < merit_before) or exactly-equal result never restores.
        # ROUND-10a P-1 -- THE NEVER-WORSE COMPARISON GOES THROUGH THE BASE SLOT.
        # ``>`` DISPATCHES ``__gt__`` to the object, so a ``float`` SUBCLASS decided
        # whether Hammer restores. MEASURED: a genuinely worse result whose ``__gt__``
        # lies False SUPPRESSES ``should_restore``, and the WORSE design is kept and
        # returned -- the one guarantee this branch exists to make. Each conversion is
        # reached only after the matching ``_finite`` conjunct has established a non-bool
        # ``int``/``float``, so the two-branch ``_finite_below`` shape is type-safe.
        # +0 statements.
        # ROUND-13 -- AN UNCOMPARABLE ENTRY MERIT NOW RESTORES INSTEAD OF COMMITTING.
        # ``or (_finite(merit_before) and ...)`` made ``should_restore`` False whenever
        # the ENTRY merit was non-finite or non-numeric -- including for a Hammer result
        # that is genuinely worse. The worse design was committed in place, returned
        # ``ok=True``, with no warning. This branch exists to make ONE guarantee ("Hammer
        # never returns worse than entry"); if entry is uncomparable the guarantee cannot
        # be established, so the conservative answer is to end where we started, not to
        # keep an unverifiable result. The restore block then emits ``warning_restore``
        # when its read-back cannot match a non-finite ``merit_before``, so the caller is
        # told rather than silently handed back the entry design. The two conversions
        # stay type-safe: the third disjunct is reached only when BOTH ``_finite``
        # conjuncts are True. +0 statements.
        should_restore = checkpoint_ok and (
            not _finite(merit_after)
            or not _finite(merit_before)
            or ((float.__float__(merit_after) if isinstance(merit_after, float)
                 else int.__index__(merit_after))
                > (float.__float__(merit_before) if isinstance(merit_before, float)
                   else int.__index__(merit_before)))
        )
        if should_restore:
            try:
                system.LoadFile(ckpt_fwd, False)      # restore the entry design
                mfe_check = mfe.CalculateMeritFunction()
                if not _oc._readback_disagreement(mfe_check, merit_before):
                    merit_after = merit_before
                    hammer_restored = True
                else:
                    warning_restore = (
                        "Hammer produced a worse result and the restore read-back did not "
                        "match entry; the live design may hold a worse result — reload your "
                        "last .zmx"
                    )
            except Exception:  # noqa: BLE001 — a restore throw never raises past the handler
                warning_restore = (
                    "Hammer produced a worse result and the restore LoadFile threw; reload "
                    "your last saved .zmx"
                )
    finally:
        if ckpt_fwd is not None:
            _ckpt_reap(ckpt_fwd)                      # #59 glob the stem incl. .ZDA

    # Post-run snapshot (trail parity with the DLS pass loop).
    # ROUND-13 -- AND WARNING PARITY. The return was discarded, so on an unwritable sink
    # the Hammer tail got the DLS tail's trail row and NOT its warning: the DLS twin
    # captures ``after_row`` and merges a ``passNN_after snapshot failed`` note. Captured
    # here and folded into the existing ``_merge_warning`` call below (+0 statements).
    after_row = _snapshot(
        session,
        "pass00_after",
        {
            "run_id": run_id,
            "pass": 0,
            "merit_before": safe_float(merit_before),
            "merit_after": safe_float(merit_after),
            "algorithm": _ALGORITHM_TOKEN_HAMMER,
            "run_time_m": safe_float(run_time_m),
        },
        artifact_trail,
        sink,
    )

    # (PARALLEL tail — CALL the same leaf helpers, NO DLS refactor.)
    verdict = _oc.classify_verdict(opt_initial, merit_after)
    if hammer_restored:
        verdict = "stable"                            # merit_after == merit_before
    # ROUND-13 H-3 -- guarded, see the DLS tail. WORSE HERE: the checkpoint has already
    # been reaped by the ``finally`` above, so a throw at this line also destroys the
    # only copy of the entry design AND loses ``warning_restore`` -- the sentence saying
    # whether the restore succeeded. +0 statements.
    mfe_recalc = safe_call(lambda: mfe.CalculateMeritFunction(),
                           "<the post-Close MFE re-read threw>")
    disagreement = _oc._readback_disagreement(merit_after, mfe_recalc)
    improvement_abs = _improvement_abs(opt_initial, merit_after)
    improvement_pct = _improvement_pct(opt_initial, merit_after)

    # Merge the guard note + run-time warning + the checkpoint/restore/disagreement notes.
    # The snapshot note is NESTED into this existing call rather than added as its own
    # statement -- this file is at its locked size budget (ROUND-13).
    warning = _merge_warning(
        _merge_warning(guard_warning, warning),
        None if after_row is None or after_row["ok"] else
        f"pass00_after snapshot failed: {after_row.get('error')}",
    )
    # An AUTOMATIC run that returns inside a tenth of its cap
    # with no gain (verdict stable, which a best-restore also forces) is not a run_time_m search. ``stopped_early``
    # is always on the result; the timed run is never flagged.
    warning = _merge_warning(
        _merge_warning(warning, warning_restore),
        _merge_warning(_merge_warning(_IS_VALID_UNKNOWN_MSG if iv_keys else None,
                                      _rb.hammer_stop_warning(run_name == "TimedOut", run_time_m)), (
            f"Hammer stopped after {wall_s:.1f} s of a {run_time_m * 60:g} s cap with no gain: this is not a "
            f"{run_time_m:g}-minute search. Pass hammer_mode='timed' to search the whole time."
        ) if (stopped_early := timed is None and run_name != "TimedOut" and verdict == "stable"
              and (wall_s := time.time() - wall_start) < 0.10 * run_time_m * 60) else None),
    )
    if not checkpoint_ok:
        warning = _merge_warning(
            warning,
            "could not checkpoint before the Hammer run (SaveAs failed); best-restore "
            "unavailable — Hammer AUTO keeps the best found",
        )
    if hammer_restored:
        warning = _merge_warning(
            warning,
            "Hammer produced a worse result; the pre-run design was restored (no change)",
        )
    if disagreement:
        warning = _merge_warning(
            warning,
            "merit read-back disagreement: ham.CurrentMeritFunction="
            f"{merit_after!r} vs mfe.CalculateMeritFunction()={mfe_recalc!r}",
        )
    span = _config_span_disclosure(system)
    warning = _merge_warning(warning, span["warning"])
    warning = _merge_warning(warning, _oc._scan_rayfree_merit(system))
    # The malformed-range linter (structured key applied to the result).
    warning, _s3_keys = _malformed_range_finding(system, warning)

    # The post-optimize edge / negative-air-gap audit rides a Hammer
    # result too (drift-pin — the same leaf helper as the DLS tail).
    # Each resolver returns (floor_or_None, provenance). ``None`` means the
    # floor was NOT ESTABLISHED, and the audit must not silently substitute a default for
    # it -- ``_edge_audit_warnings`` audits that axis at 0.0 so a NEGATIVE edge still
    # fires, and emits ``thin_edge_net_withheld_warning`` naming the [0, floor)
    # thresholding it withheld.
    # THAT CLAUSE USED TO BE FALSE. It read "and discloses that the [0, floor)
    # thresholding did not run" while the whole emitted envelope was a single
    # ``geometry_audit`` key carrying no such statement anywhere -- so the comment
    # asserted a disclosure existed and nobody built it. The key named above makes it
    # true. The disclosure is GLASS-ONLY and that is MEASURED: nothing reads an AIR
    # gap's ``threshold``, so an unestablished AIR floor withholds no thresholding to
    # disclose.
    audit_floor, glass_basis = _resolve_audit_glass_floor(system)
    # dogfood F-2: the AIR floor resolves from the design's OWN authored bound too,
    # rather than the hardcoded default it used to be handed.
    #
    # THIS COMMENT USED TO END "so geometry_audit.basis reports the
    # floors ACTUALLY used on BOTH axes", which is FALSE and was the THIRD live copy of
    # a claim round 4 corrected in two other places in the same change. Measured with
    # both axes UNESTABLISHED: check_clearance WAS GIVEN {min_glass: 0.0, min_air: 0.0}
    # while basis PUBLISHES {min_glass: None, min_air: None}. ``basis`` reports WHAT THE
    # AUDIT WAS GIVEN as a RESOLVER RESULT -- each axis's own resolved floor and where it
    # came from -- and on an unestablished axis that is ``None``, never the 0.0 the call
    # really ran at. Read the (value, provenance) PAIR, never the number alone.
    air_floor, air_basis = _resolve_audit_air_floor(system)
    edge_audit = _edge_audit_warnings(
        session, audit_floor, air_floor, glass_basis, air_basis)

    result = {
        "ok": True,
        "verdict": verdict,
        "improved": verdict == "improved",
        "merit_before": safe_float(opt_initial),
        "merit_after": safe_float(merit_after),
        "improvement_abs": safe_float(improvement_abs),
        "improvement_pct": safe_float(improvement_pct),
        "algorithm": _ALGORITHM_TOKEN_HAMMER,
        "run_time_m": safe_float(run_time_m),
        "cycles": cycles,
        "cycles_member": None,
        "cores": cores_used,
        "succeeded": succeeded,
        "status": status,
        "hammer_restored": hammer_restored,
        "checkpoint": checkpoint_ok,
        "stopped_early": stopped_early,
        "wall_time_s": safe_float(round(time.time() - wall_start, 4)),
        "variables_count": variables,
        "passes": 1,
        "run_id": run_id,
        # WHERE the forensic trail landed. It is a per-run directory under
        # candidates/trail/ and is NOT the owner's candidates/zmx folder: a
        # per-pass snapshot has no design identity, so it names no design and
        # consumes no design's candidate index.
        "artifacts_dir": getattr(sink, "run_dir", None),
        "workspace_root": _wsp.workspace_root(session),
        "merit_desync": False,
        "mfe_merit_before": safe_float(merit_before),
        "merit_readback_disagreement": bool(disagreement),
        "merit_spans_configs": span["merit_spans_configs"],
        "n_configs": span["n_configs"],
        "configs_covered": span["configs_covered"],
        "merit_scalar_multi_config": span["merit_scalar_multi_config"],
        **iv_keys,
        **({} if timed is not None else {
            "hammer_bound_s": _rb.hammer_bound_s(run_time_m), "budget_reached": run_name == "TimedOut"}),
        "note": (
            "Hammer is wall-time bounded (run_time_m); cycles/max_passes are not used."
        ),
        "readback": {
            "opt_current": safe_float(merit_after),
            "mfe_recalc": safe_float(mfe_recalc),
        },
        "artifacts": artifact_trail,
        "warning": warning,
    }
    result.update(_s3_keys)    # the structured malformed-range finding (additive)
    # The gate's scan, threaded in from the caller that ran it before the fork -- the
    # gate is upstream of both algorithms and is never re-run per fork.
    if negative_weight_scan is not None:
        warning, _nw_keys = _negative_weight_disclosure(negative_weight_scan, warning)
        result.update(_nw_keys)
        result["warning"] = warning      # see the DLS tail: the dict predates the merge
    # ROUND-13: 1..10 additive keys, not "0-6". ``geometry_audit`` is MANDATORY on every
    # exit of ``_edge_audit_warnings``, so the floor is 1, never 0; the ten
    # top-level names are geometry_audit, geometry_not_audited, grin_geometric_audit,
    # grin_not_audited, thin_edge_warning, thin_edge_warning_provisional,
    # thin_edge_net_withheld_warning, buried_center_warning, negative_air_gap_warning,
    # negative_bfl_warning. Ten is the ENUMERATED bound, not a claim that all ten can
    # co-occur.
    result.update(edge_audit)  # 1..10 additive geometry-audit keys; never overwrites a base key
    # GRIN §4.4: the post-optimize GRIN index audit rides a Hammer result too (the
    # both-tails drift-pin — the same leaf helper as the DLS tail).
    result.update(_grin_index_audit_warnings(session, grin_dn_max))
    # The post-optimize merit<->reality (chromatic-blindness) audit rides a
    # Hammer result too (the same leaf helper as the DLS tail). merit_after is in scope.
    result.update(_merit_reality_divergence_warning(session, safe_float(merit_after)))
    # (§2.5): the opt-in-nudge disclosure rides a Hammer result too (the nudge
    # ran BEFORE the algorithm fork), so a recover_thin nudge is never silently undisclosed.
    result = _with_advisories(_apply_nudge_disclosure(result, nudge_disclosure))
    # optimize-verdict-qualification : the SAME qualifier on the Hammer tail (the
    # both-tails drift-pin -- C1/C2). The Hammer `verdict = "stable"` forcing on the
    # `hammer_restored` branch rides it (ROUND-10a: the old `:1302` pin had drifted to
    # 1638; re-anchored on the symbol), so a
    # best-restored run over nonphysical ENTRY geometry reads `stable_unphysical` (R9).
    result = _qualify_verdict(result)
    return result


def _improvement_abs(before, after):
    """``before - after`` (positive when improved); non-finite-guarded."""
    try:
        if not _finite(before) or not _finite(after):
            return float("nan")
        return before - after
    except Exception:  # noqa: BLE001 — a non-numeric merit -> nan
        return float("nan")


def _improvement_pct(before, after):
    """``(before - after) / before * 100``; non-finite / zero-before guarded."""
    try:
        if not _finite(before) or not _finite(after) or before == 0:
            return float("nan")
        return (before - after) / before * 100.0
    except Exception:  # noqa: BLE001 — a non-numeric merit -> nan
        return float("nan")


def _finite(value):
    """True if ``value`` is a finite real number (not bool/non-number/non-finite).

    ROUND-10a P-1 -- the finiteness READ goes THROUGH THE BASE SLOT, for the reason
    ``_finite_below``'s docstring records: ``math.isfinite`` DISPATCHES ``__float__`` on an
    ``int`` SUBCLASS (measured; it does NOT on a ``float`` subclass), so a lying
    ``__float__`` returning inf would disqualify a real finite reading. The base-slot
    value is handed to ``is_finite_number``, which also degrades an ``int`` too large for
    a ``float`` (``10**400``) to ``False`` instead of raising. +0 statements.
    """
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and is_finite_number(float.__float__(value) if isinstance(value, float)
                             else int.__index__(value))
    )


def _finite_below(v, floor):
    """True iff ``v`` and ``floor`` are both finite real numbers and ``v < floor``.

    ROUND-7 -- THE COMPARISON AND THE FINITE TEST BOTH GO THROUGH THE BASE SLOT, and
    this is the VERBATIM shape ``_optimize_common._row_weight_state`` already records as
    measured and fixed. This one gates ALL FOUR manufacturability warnings
    (``thin_edge`` / ``buried_center`` / ``negative_air_gap`` / ``negative_bfl``) AND the
    ``nonphysical`` evidence list ``_qualify_verdict`` consumes, so a subclass deciding
    ``<`` here decides whether ``optimize`` certifies a destroyed lens.

    MEASURED end to end through ``_edge_audit_warnings``: a true -0.4 mm glass edge whose
    ``__lt__`` lies False yields ``geometry_audit.status == "no_findings"`` and
    ``_qualify_verdict`` leaves the verdict ``improved``; a real 0.5 mm sub-floor edge
    likewise ships with no ``thin_edge_warning``. ``math.isfinite`` is part of it: on an
    ``int`` SUBCLASS it DISPATCHES ``__float__``, so a lying ``__float__`` returning inf
    disqualified a real finite reading before any comparison ran -- which is why the
    walruses normalize INSIDE the ``isfinite`` calls rather than after them (the exact
    ordering bug round 4 bred and killed in the weight arm).

    The isinstance/bool conjuncts ahead of the walruses are what make the unbound slot
    calls type-safe; a huge ``int`` still raises ``OverflowError`` out of ``isfinite``
    exactly as before, into the caller's guard.
    """
    return (
        isinstance(v, (int, float))
        and not isinstance(v, bool)
        and isinstance(floor, (int, float))
        and not isinstance(floor, bool)
        and math.isfinite(v := float.__float__(v) if isinstance(v, float)
                          else int.__index__(v))
        and math.isfinite(floor := float.__float__(floor) if isinstance(floor, float)
                          else int.__index__(floor))
        and v < floor
    )



#: ``basis.min_glass_provenance`` / ``min_air_provenance``. The audit floor is no
#: longer a bare float, because a bare float cannot say WHY it is that number -- and the
#: field it feeds, ``geometry_audit.basis``, is documented as "the floors ACTUALLY used".
_FLOOR_BASIS_AUTHORED = "authored"                   #: the design's own positive bound
_FLOOR_BASIS_DEFAULT = "default_no_floor_authored"   #: ABSENT -> the policy
_FLOOR_BASIS_UNESTABLISHED = "unestablished"         #: rows exist, none established
#: An authored floor supplied the VALUE, but a HIGHER-PRIORITY token of the same pair
#: read UNESTABLISHED. The VALUE is a real
#: authored floor and nothing about it is partial -- what is partial is the EVIDENCE, so
#: the name says which thing is unestablished rather than qualifying the number.
_FLOOR_BASIS_PARTIAL = "authored_sibling_unestablished"

#: The provenances on which the ``[0, floor)`` sub-floor net ran AT A FLOOR THIS AUDIT CAN
#: VOUCH FOR. ``authored`` is the design's own bound; ``default_no_floor_authored`` is the
#: ABSENT domain, where the policy default IS the correct floor (the resolver's own
#: ruling: "Keep it, and say so") and the net therefore really did run. Everything else --
#: ``unestablished``, ``authored_sibling_unestablished``, and ANY token this constant does
#: not list -- is a floor whose EVIDENCE is degraded. Membership is the POSITIVE test on
#: purpose: an unrecognised token falls OUT and resolves toward disclosure, never toward a
#: clean bill (measured pre-fix: a fifth token thresholded at its value and emitted NO
#: withheld disclosure at all -- a fail-open on exactly the input names as its
#: own trigger).
_FLOOR_BASES_GOVERNING = (_FLOOR_BASIS_AUTHORED, _FLOOR_BASIS_DEFAULT)


def _effective_floor(value, basis):
    """``(threshold, governing)``. TOTAL: never returns ``None``/non-finite.

    ``_edge_audit_warnings`` used to decide BOTH of these from ONE expression::

        eff_glass = 0.0 if glass_floor is None else glass_floor

    which answers the EVIDENCE question (*"do we know what the design intended?"*) from
    the VALUE's nullability — re-deriving, one function later, exactly the state the
    ``(value, status)`` tri-state was introduced to stop anyone re-deriving. They are two
    questions and they get two answers, from the two different inputs:

    - **the threshold** comes from the VALUE, and is made TOTAL here. The guard is
      ``_finite``, not ``is not None``: the old expression passed ``nan`` / ``inf`` /
      ``True`` / a string straight through into ``check_clearance`` (measured pre-fix ---
      ``glass_floor=nan`` was handed to the audit verbatim). So this is fail-safe in the
      direction was worried about *and* in one more besides — it is strictly
      safer than the expression it replaces, not merely tidier.
    - **``governing``** comes from the PROVENANCE — positive membership of
      ``_FLOOR_BASES_GOVERNING`` — **AND** from the value being finite. The second
      conjunct sweeps this fix's own mechanism for siblings: a provenance claiming
      ``authored`` beside an unusable value must NOT read as established, or a
      provenance-keyed branch would restore the silent withdrawal one input over. Both
      conjuncts must hold; either failing resolves toward ALARM.

    So a DISAGREEMENT between the pair is now the alarm case
    rather than the silent one, and no branch can pass ``None`` into ``check_clearance``.

    **NEVER RAISES, and that is enforced rather than asserted.** ``_finite`` reaches
    ``math.isfinite``, which calls ``__float__`` — so an ``int``/``float`` SUBCLASS whose
    ``__float__`` raises passes the ``isinstance`` guard and throws (the shape
    ``_FloatRaises`` was written for one mechanism over), and ``basis in
    _FLOOR_BASES_GOVERNING`` reflects ``==`` onto ``basis``, which can throw too. Writing
    "never raises" over an unguarded body is an overclaim this module records being
    corrected in THREE named places already — ``_resolve_audit_glass_floor`` (three
    falsified clauses at once), ``_resolve_audit_air_floor`` and ``_basis``
    (where an ``isinstance`` guard was measured NOT to deliver the contract its
    docstring claimed) — so the body is guarded instead. A value that cannot even be
    TESTED is by
    definition unusable, so the except resolves to ``(0.0, False)`` — the ALARM side.
    (It matters that this is total: the sole caller sits inside its own outer never-raise
    net, so an escape here would not surface — it would relabel the WHOLE audit
    ``audit_failed`` / ``basis: None``, quieter than the disclosure it replaced.)
    """
    try:
        finite = _finite(value)
        return (float(value) if finite else 0.0,
                bool(finite and basis in _FLOOR_BASES_GOVERNING))
    except Exception:  # noqa: BLE001 — an untestable value is UNUSABLE; alarm, not clean
        return (0.0, False)


def _resolve_floor_pair(mfe, tokens, last_surface, default):
    """``(floor_or_None, provenance)`` for an (edge, centre) token pair.

    **The fallback is SCOPED, not deleted.** It has two domains and only one of them is a
    policy:

    - **ABSENT** (no rows of either token, or every row a deliberate ``target <= 0`` /
      weight-0 opt-out): the design authored no floor, and ``default`` is a DOCUMENTED
      Policy threshold measured against the micro-optic false positive.
      Deleting it here would remove the detect-side net from exactly the population most
      likely to have thin edges -- designs nobody ever floored. **Keep it, and say so.**
    - **UNESTABLISHED** (rows of the token EXIST that the reader declined or failed to
      establish): substituting ``default`` certifies "audited at the floor" when no floor
      was established. That is a spoofable oracle, and it is the fail-open that was
      measured -- an authored 2.0 silently audited at 1.0, missing every glass edge in
      [1.0, 2.0). **Refuse it.** Absence of evidence ships as absence of evidence.

    On UNESTABLISHED the AXIS IS NOT SUPPRESSED: the caller still audits at 0.0, so a
    NEGATIVE edge/centre -- a finding at ANY floor -- still fires. Only the ``[0, floor)``
    thresholding is withheld, which is the only part that ever needed the floor's value.

    **PRIORITY ORDER, AND EVALUATION STOPS AT THE FIRST ``FLOOR_FOUND``** -- a
    lower-priority token may never be READ AT ALL. So ``authored`` means *the
    highest-priority token that could be read supplied this value*; it says **nothing**
    about lower-priority tokens. ``authored_sibling_unestablished`` is emitted only in
    the direction where a GOVERNING floor was lost: a higher-priority token read
    UNESTABLISHED and a lower-priority one then supplied the value.

    **The asymmetry is deliberate, and it is measured, not assumed.** ``check_clearance``
    applies ONE ``min_glass`` to BOTH the edge and the centre of every glass gap
    (``clearance.py:280``), so there is no per-axis threshold to resolve into: a FOUND
    **edge** already governs both axes and an unread centre costs no detection. The
    reverse is not symmetric -- an unestablished **edge** with a FOUND centre silently
    thresholds the graded axis at the OTHER axis's number, which is the 2.0 -> 1.0 drop
    that was measured. Hence one token, one direction. (Considered and REJECTED:
    evaluating all tokens before returning, to make the token symmetric. It costs a full
    extra MFE walk per axis on the common healthy path and buys ZERO detection, for the
    reason above. Recorded so it is not re-proposed as a fix for the asymmetry.)
    """
    worst_unestablished = False
    for token in tokens:
        value, status = _oc._min_positive_target(mfe, token, last_surface=last_surface)
        if status == _oc.FLOOR_FOUND:
            # CARRY the state this resolver was HANDED. It used to return
            # ``authored`` here unconditionally, discarding ``worst_unestablished`` the
            # moment any token resolved: a design authoring MNEG 2.0 (edge, drifted
            # cells) + MNCG 1.0 (centre, intact) was audited at 1.0 and stamped
            # ``authored`` -- a positive assertion of a clean origin for a resolution
            # that lost the governing floor. The governing ruling line is "no consumer may
            # re-derive state"; this consumer did something adjacent and equally bad and
            # DISCARDED a state it was handed. ``worst_unestablished`` can only be True
            # from an EARLIER iteration, so this fires in one direction only, by
            # construction -- see the docstring.
            return (value, _FLOOR_BASIS_PARTIAL if worst_unestablished
                    else _FLOOR_BASIS_AUTHORED)
        if status == _oc.FLOOR_UNESTABLISHED:
            worst_unestablished = True
    if worst_unestablished:
        return (None, _FLOOR_BASIS_UNESTABLISHED)
    return (default, _FLOOR_BASIS_DEFAULT)

def _resolve_audit_glass_floor(system):
    """The (d) post-optimize audit's glass floor (§D-FLOOR OPTION-ii / MIN).

    The design's OWN authored positive floor — the MIN positive MNEG target (else the
    MIN positive MNCG target) read through the shared ``_min_positive_target`` reader —
    with the 1.0 mm fallback when none is authored. Reading the authored floor kills the
    micro-optic false-positive (a design built at min_glass=0.3 audited at a flat 1.0
    would false-warn). MIN is the loosest authored intent, so it never over-warns a
    legitimately-thin design.

    **THREE CLAUSES WERE FALSIFIED HERE AND ARE NOW CORRECTED.** An earlier
    change REWROTE this function and left its docstring stating the
    pre-rewrite contract in three places -- the second time that same sentence was
    falsified without being touched. What it used to say, and what
    is true:

    - *"NEVER raises -> ``_DEFAULT_MIN_GLASS`` on a throw."* It never raises, but a
      throw now returns ``(None, _FLOOR_BASIS_UNESTABLISHED)``: a resolver that threw
      established NOTHING, and substituting a policy floor for it certifies "audited at
      the floor" when no floor was read.
    - *"``_min_positive_target`` returns a STRICTLY-positive float or ``None``."* It
      returns a ``(value, status)`` TUPLE, and ``value`` is non-``None`` iff
      ``status == FLOOR_FOUND``.
    - *"...so the ``or``-chain is correct."* There is no ``or``-chain. It was deleted;
      the priority walk lives in ``_resolve_floor_pair``, which is also where the
      four-value provenance vocabulary is decided.

    Returns ``(floor_or_None, provenance)``. NEVER raises.
    """
    try:
        mfe = system.MFE
        # ONE domain read for this pass, threaded to BOTH reads so they
        # cannot classify the same row against different domains.
        last_surface = _oc._resolve_last_surface(system)
        return _resolve_floor_pair(
            mfe, ("MNEG", "MNCG"), last_surface, _DEFAULT_MIN_GLASS)
    except Exception:  # noqa: BLE001 — a resolver that threw established NOTHING
        return (None, _FLOOR_BASIS_UNESTABLISHED)


def _resolve_audit_air_floor(system):
    """The (d) post-optimize audit's AIR floor — the design's OWN authored floor.

    The exact sibling of `_resolve_audit_glass_floor` — **and it was CHECKED for that
    sibling's three falsified clauses and carries NONE of them.** No edit is
    needed here; it is recorded so a later reader following the cross-reference above,
    landing in the corrected text, does not "fix" this one into divergence with it.

    The MIN positive ``MNEA`` (edge) target, else the MIN positive ``MNCA`` (centre)
    target, with the 0.5 mm fallback when none is authored. ``build_merit(min_air=Δ)``
    authors those bounds
    (``AirMin``/``AirEdge`` -> positive ``MNCA``/``MNEA``), so an authored air floor has a
    live source to resolve from exactly as the glass floor does. NEVER raises.

    **Why this exists (dogfood F-2).** The air floor was passed as the hardcoded
    ``_DEFAULT_MIN_AIR`` while the glass floor was resolved, so a design authored at
    ``min_air=0.8`` was audited at ``0.5`` — and this cycle then PUBLISHED that number in
    ``geometry_audit.basis``, a field the spec describes as "the floors actually used".
    Shipping a floor the design did not author, in the field added to stop exactly that
    class of over-claim, is this cycle's own thesis violated in its own new field. Both
    axes now resolve the same way, so ``basis`` reports each axis's OWN resolved floor
    instead of a hardcoded constant for one of them.

    **The sentence above used to end "so ``basis`` reports what
    the audit really used", and that is FALSE.** It was the THIRD live copy of the claim
    corrected in two other places in the same change — and it sat 44 lines below
    this docstring's own "was CHECKED for that sibling's three falsified clauses and
    carries NONE of them", which reads as a clean bill of health while the docstring
    carried a DIFFERENT falsified clause. The check was scoped to the sibling's three
    clauses; this one was not among them. Measured with both axes UNESTABLISHED:
    ``check_clearance`` was GIVEN ``{min_glass: 0.0, min_air: 0.0}`` while ``basis``
    published ``{min_glass: None, min_air: None}``.

    Verdict-neutral by construction: nothing in `_edge_audit_warnings` reads an AIR gap's
    ``threshold`` (the legacy strings are glass-only and the nonphysical air arm keys on
    ``< 0``), so this changes the DISCLOSED floor and the ``violations`` the envelope
    carries, never a verdict.
    """
    try:
        mfe = system.MFE
        # ONE domain read for this pass (the glass sibling's rule).
        last_surface = _oc._resolve_last_surface(system)
        return _resolve_floor_pair(
            mfe, ("MNEA", "MNCA"), last_surface, _DEFAULT_MIN_AIR)
    except Exception:  # noqa: BLE001 — a resolver that threw established NOTHING
        return (None, _FLOOR_BASIS_UNESTABLISHED)


# =========================================================================== #
# optimize-verdict-qualification (final SPEC v3) — the ``geometry_audit`` envelope +
# the verdict qualifier. ``ok`` NEVER flips (a completed run that made a bad design is a
# RESULT, module docstring :14-:17); every uncertainty resolves toward DISCLOSURE, never
# toward "no findings".
# =========================================================================== #
# — the SINGLE definition of the qualified set. (v2 carried two non-equivalent
# forms — ``!= "diverged"`` vs ``in ("improved","stable")`` — that differed on ``None``
# and on unknown tokens. ONE constant, used everywhere.)
_QUALIFIED = ("improved", "stable")

# — the three ``geometry_audit.status`` values. ``no_findings`` (NOT ``clean``) is
# load-bearing: it means *the audit ran and returned no confirmed nonphysical
# finding* — NOT *the geometry is sound* (LIMITATIONS).
_STATUS_NO_FINDINGS = "no_findings"
_STATUS_NONPHYSICAL = "nonphysical"
_STATUS_NOT_AUDITED = "not_audited"

# step 5 — the STATIC per-``reason`` ``geometry_not_audited`` message (the 
# ``grin_not_audited`` precedent). Emitted IFF ``reason is not None``, INDEPENDENT of
# ``status`` (invariant 4): a confirmed finding never erases the disclosure that
# part of the geometry went unexamined.
_NOT_AUDITED_MSG = {
    "folded_system": (
        "the folded-gap audit did NOT run over this design (fold_audit missing or "
        "malformed). No absence of a gap finding is meaningful here — run check_clearance "
        "by hand."
    ),
    "folded_gap_not_measured": (
        "at least one adjacent gap of this folded system, in the current configuration, could "
        "not be measured; no absence of a finding for that gap is meaningful — read "
        "check_clearance's fold_audit.not_measured for each gap's reason token (this audit "
        "certifies the current configuration only)."
    ),
    "clearance_refused": (
        "the per-gap clearance audit did NOT run over this design: check_clearance "
        "refused or returned a degraded envelope. No absence of a gap finding is "
        "meaningful here — run check_clearance by hand."
    ),
    "audit_failed": (
        "the post-optimize geometry audit FAILED to run — no absence of a geometry "
        "finding from this run is meaningful; run check_clearance by hand."
    ),
    "no_gaps_audited": (
        "the per-gap clearance audit returned NO gaps for a system that has them, so it "
        "did not examine this geometry. No absence of a gap finding is meaningful here — "
        "run check_clearance by hand."
    ),
    "qualifier_failed": (
        "the post-optimize verdict qualifier FAILED — the geometry audit result could "
        "not be read, so no absence of a geometry finding is meaningful; run "
        "check_clearance by hand."
    ),
}
_NOT_AUDITED_FALLBACK = (
    "the post-optimize geometry audit did NOT run over this design; no absence of a "
    "geometry finding is meaningful — run check_clearance by hand."
)

# The SHORT obstruction clause used inside the bounded ``warning`` summary.
_OBSTRUCTION_CLAUSE = {
    "folded_system": "the fold audit did not run",
    "folded_gap_not_measured": "a folded gap could not be measured (current configuration)",
    "clearance_refused": "the clearance audit refused / returned a degraded envelope",
    "audit_failed": "the clearance audit threw",
    "no_gaps_audited": (
        "the clearance audit returned no gaps for a system that has them"
    ),
    "qualifier_failed": "the verdict qualifier itself failed",
}
_OBSTRUCTION_FALLBACK = "the geometry audit result is missing or unreadable"

# — the STATIC constants the final fail-closed ``except`` returns. Their
# construction cannot throw (no interpolation over the object that just threw), so the
# ``except`` path can ALWAYS complete (A14 / the _GRIN_AUDIT_FAILED_MSG precedent).
_QUALIFIER_FAILED_MSG = (
    "the optimized design's geometry was NOT audited (the verdict qualifier itself "
    "failed) — this is NOT a clean bill of health. Audit by hand: check_clearance."
)
_QUALIFIER_FAILED_NOT_AUDITED = _NOT_AUDITED_MSG["qualifier_failed"]

# The wholly-static `_unverified` token the fail-closed `except` falls back to when the
# verdict token itself cannot be read or rendered. It is a real token from the declared
# vocabulary, so a consumer keyed on the suffix still behaves correctly, and it can never
# be mistaken for `improved`.
_STATIC_UNVERIFIED = "improved_unverified"

# D4 — the summary bound. The appended clause NEVER carries a legacy warning body.
#
# TWO mechanisms with DIFFERENT jobs, each provable on its own:
#
#   SHAPING   `_SUMMARY_MAX_FINDINGS` caps the enumeration (with an explicit "+N more"
#             so a shortened list never reads as complete), and `_mm` renders every
#             measured value at a bounded width.
#   ENFORCING `_SUMMARY_MAX_CHARS` is a real terminal truncation with an explicit
#             `_SUMMARY_ELIDED` marker.
#
# History, because the shape of this is the point. v1 had a findings cap AND a defensive
# truncation and both were individually INERT — either alone kept the string short, so
# neither was load-bearing. Round 2 removed the truncation, leaving ONE mechanism that was
# genuinely testable but was SHAPING pretending to be ENFORCEMENT: the re-verify then
# produced a 637-char summary from a supported compound envelope (three findings + an
# obstruction clause + the legacy-key pointer) at ordinary `-1.0` magnitudes, where `{:.3g}`
# cannot help because the width comes from phrase COUNT, not value width.
#
# The answer is not one mechanism or two mutually-masking ones — it is one of EACH, proven
# SEPARATELY on an input that exceeds the cap: remove the count cap and D4 reddens (the
# enumeration runs long and the "+N more" disappears); remove the truncation and D4c
# reddens (the declared cap is exceeded). Neither masks the other, because the compound
# input overflows even WITH the count cap in place.
_SUMMARY_MAX_FINDINGS = 3
_SUMMARY_MAX_CHARS = 600
_SUMMARY_MORE = "+{n} more"
# Appended when the ENFORCED truncation fires, so a cut summary is never read as the whole
# story. Counted inside the cap, never bolted on outside it.
_SUMMARY_ELIDED = " …[truncated]"
# The separator between enumerated finding phrases — also the PREFERRED truncation
# boundary, so a cut summary ends on a WHOLE finding.
_PHRASE_SEP = "; "
# The terminal form when not even one whole phrase fits inside the budget. A fragment of a
# finding is worse than no finding, so we emit nothing measured at all.
_SUMMARY_UNAVAILABLE = (
    "the optimized design is physically impossible, but the findings could not be "
    "rendered within the disclosure limit — read geometry_audit.nonphysical directly and "
    "run check_clearance." + _SUMMARY_ELIDED
)

# The legacy ``*_warning`` key a nonphysical KIND points at for full text. Derived from
# the ``nonphysical`` entries (never from the legacy strings themselves) — R-4: a
# ``glass_negative`` may have NO legacy string (a negative centre on a non-cemented glass
# element), so it maps to nothing and the summary is its only carrier.
_KIND_LEGACY_KEY = {
    "air_gap_negative": "negative_air_gap_warning",
    "bfl_negative": "negative_bfl_warning",
}


# --------------------------------------------------------------------------- #
# THE WITHHELD-THRESHOLDING DISCLOSURE.
#
# The comment above BOTH production call sites used to assert that this function
# "discloses that the [0, floor) thresholding did not run". MEASURED, it did not: on an
# UNESTABLISHED glass floor the ENTIRE emitted envelope was `{"geometry_audit": ...}` —
# no `threshold`, no "did not run", no "withheld", no "sub-floor", not even the substring
# "thin". The only carrier of the fact was the nested enum string
# `geometry_audit.basis.min_glass_provenance`, and NOTHING in `src/` branches on it.
#
# That comment functioned as a LICENCE: it said the disclosure existed, so nobody built
# it. These two strings make the sentence TRUE, in the channel that actually lost the
# finding.
#
# WHY THE WARNING CHANNEL AND NOT `basis`, AND NOT `status`:
#   * `basis.min_glass_provenance` ALREADY carries the fact and is unread. A second
#     STRUCTURED field would be two texts for ONE claim — the two-texts-one-claim
#     defect. ONE new carrier, in the channel a reader consults for this question.
#   * `status` was PROPOSED and is REJECTED ON MEASUREMENT. `status` is not, and never
#     was, a function of the floor: a FIRING `thin_edge_warning` coexists with
#     `status: "no_findings"` on a fully healthy authored 2.0 floor, and sweeping the
#     glass floor None -> 0.0 -> 0.1 -> 0.5 -> 1.0 -> 2.0 -> 5.0 across all four
#     provenances yields the single status `no_findings` every time. `status` derives
#     from `nonphysical` + `reason`, and every `nonphysical` append site keys on a
#     literal `< 0.0`. So `no_findings` means exactly what its own constant says — the
#     audit RAN and returned no confirmed NONPHYSICAL finding — and that is TRUE here.
#     Moving it would (1) demote EVERY verdict on this population via `_qualify_verdict`,
#     (2) make `aperture_ramp` REJECT AND RESTORE every step (its accept gate is
#     `ga_status == "no_findings"`), and (3) serve `_NOT_AUDITED_MSG`'s "the per-gap
#     clearance audit did NOT run over this design" about a design where it FULLY ran.
#
# GLASS ONLY, and that asymmetry is MEASURED, not an oversight (a live probe). An
# UNESTABLISHED **AIR** floor costs this function NOTHING: the emitted string-key set and
# the status are byte-identical to the authored-air case, only `basis` differs (honestly),
# because NOTHING here consumes an air gap's `threshold` — the two threshold-reading
# clauses (`thin_edge_warning`, `buried_center_warning`) are glass-only and the
# nonphysical air arm keys on `< 0`. A symmetric air arm would manufacture a false alarm
# on a population with ZERO detection loss. Do not "fix" the asymmetry.
#
# BOTH ARMS, and that is the point. PARTIAL is not a milder UNESTABLISHED — it is the
# SAME channel losing a DIFFERENT band. Measured on a design whose true authored edge
# floor is 2.0, sweeping the real edge thickness (YES = reported, . = a real sub-floor
# edge that is NOT reported):
#
#     scenario                            -0.2   0.3   0.6   0.9   1.2   1.5   1.9
#     edge FOUND 2.0 (healthy)             YES   YES   YES   YES   YES   YES   YES
#     edge lost, centre 1.0 (PARTIAL)      YES   YES   YES   YES    .     .     .
#     both lost -> UNESTABLISHED           YES    .     .     .     .     .     .
#
# An UNESTABLISHED-only fix is the exact shape this change has bred at every round
# (four times, across three successive rounds).
#
# THE PARTIAL ARM MAY NOT NAME THE LOST FLOOR'S VALUE. `_resolve_floor_pair` STOPS at the
# first `FLOOR_FOUND`, so the unestablished token's own target was never read — naming a
# number there would be a fresh over-claim inside the fix for an over-claim. It names the
# TOKEN PAIR (glass resolves MNEG then MNCG, `_resolve_audit_glass_floor`) and says the
# number is unavailable BECAUSE it was never read.
#
# WHAT THIS DOES **NOT** DO: it does not restore the detection. The `[0, authored)` band
# stays unreported on UNESTABLISHED and `[sibling, lost)` on PARTIAL. This key converts a
# SILENT loss into a STATED one. Reversing the loss means re-adjudicating the "no
# substitution on UNESTABLISHED" rule, which the spoofable-oracle argument decided and
# which needs a live gate.
#
# The key NAME carries the substring `thin_edge` deliberately, so a reader scanning the
# envelope for the edge axis sees it next to `thin_edge_warning` rather than filed under
# an unrelated name.
#
# ⚠ IT DOES NOT RESCUE THE GREP, and audit measured that:
#     grep "thin_edge_warning"  vs  "thin_edge_net_withheld_warning"  ->  0 matches
# `optimize_merit`'s served ETGT note sends a reader to grep the FULL key
# ("the post-optimize thin_edge_warning on `optimize` is the AUTHORITY for edge safety"),
# and that grep still returns nothing here — which is the exact "reads as clean" failure
# this key exists to stop, one substring short. The mitigation as originally commented
# CLAIMED to close that and does not. Tracked rather than silently reworded, because the
# real fix is either a shared prefix both keys carry or a change to the served note, and
# both are consumer-visible surface that round 5 was not authorised to move.
# --------------------------------------------------------------------------- #
_EDGE_FLOOR_WITHHELD_MSG = {
    _FLOOR_BASIS_UNESTABLISHED: (
        "the GLASS floor was NOT ESTABLISHED, so the [0, floor) sub-floor net did NOT "
        "run: this audit thresholded the glass axis at 0.0, where only a NEGATIVE edge "
        "or centre can fire. No usable glass floor could be established, so its value "
        "is unavailable and cannot be named here. "
        "An ABSENT thin_edge_warning on this result is therefore NOT evidence of a "
        "manufacturable edge — it is an unchecked band. Grade the edge directly with "
        "check_clearance at an explicit min_glass; if the merit carries no readable "
        "glass floor, authoring one (build_merit glass=true, min_glass>0) and "
        "re-optimizing restores the net."
        # — without this clause the sentence above ("it is an unchecked band")
        # OVER-STATES the loss the moment a provisional grade runs, and two adjacent texts
        # would disagree about the same result. Digits are legitimate in THIS arm (0.0 is
        # the number the audit really ran at), unlike the PARTIAL arm below.
        " The band below the {hi:.3f} mm policy default IS now graded provisionally and "
        "reported under thin_edge_warning_provisional when it finds a sub-floor edge or "
        "cemented centre; that default is NOT this design's own floor, and the band above "
        "it stays ungraded."
        # ...and it is FORMATTED, not a literal. `_EDGE_FLOOR_WITHHELD_MSG` is served
        # verbatim, so an unformatted `{hi:.3f}` would ship the BRACES to a reader. The
        # number is interpolated from `_DEFAULT_MIN_GLASS` rather than typed, so the text
        # cannot drift from the constant the grade actually uses. The rest of this
        # arm contains no braces -- `[0, floor)` is square -- so one `.format` is safe.
    ).format(hi=_DEFAULT_MIN_GLASS),
    _FLOOR_BASIS_PARTIAL: (
        "the GLASS floor came from the SIBLING bound only: the higher-priority glass "
        "token (MNEG, the edge floor) read UNESTABLISHED, so this audit thresholded the "
        "glass axis at the OTHER token's number (MNCG, the centre floor). A sub-floor "
        "edge or centre ABOVE that number but below the unestablished token's own floor "
        "was NOT reported. That floor's value cannot be named here — resolution stops at "
        "the first floor it finds, so it was never read. An ABSENT thin_edge_warning on "
        "this result is therefore NOT evidence of a manufacturable edge at the design's "
        "own floor. Author a readable MNEG bound (build_merit glass=true) and "
        "re-optimize, or grade the edge directly with check_clearance at an explicit "
        "min_glass."
        # -- and this arm's sentence is DIGIT-FREE by contract (the shipped
        # `test_r5_the_PARTIAL_arm_names_no_NUMBER_for_the_floor_it_lost` row asserts no
        # digit appears anywhere in this message, because the lost floor's value was
        # never read and any number here would be invented). So it may not name the
        # policy default, and it may not cite a ticket id.
        " A PROVISIONAL grade against the policy default floor is reported under "
        "thin_edge_warning_provisional when it finds an edge or cemented centre below "
        "that default and at or above the sibling's number. Where the sibling's number "
        "already meets or exceeds the policy default there is no band left to grade and "
        "nothing is reported, so silence in that key is not evidence either."
    ),
}

#: An UNRECOGNISED provenance token. ``_EDGE_FLOOR_WITHHELD_MSG`` is keyed on the two
#: KNOWN degraded arms, so a fifth token would ``KeyError`` -- and because this whole
#: function sits inside its own outer never-raise net, that KeyError would be SWALLOWED
#: and relabel the entire audit ``audit_failed`` / ``basis: None``: quieter than the
#: honest disclosure it replaced (round 4's pinned row exists for exactly that swallow, one
#: mechanism over). So the lookup is a ``.get`` with this fallback, and a token nobody
#: recognises still ships a disclosure rather than a clean envelope or a faulted one.
_EDGE_FLOOR_WITHHELD_FALLBACK = (
    "the GLASS floor's provenance is not one this audit recognises, so it cannot vouch "
    "that the [0, floor) sub-floor net ran at a floor the design chose. An ABSENT "
    "thin_edge_warning on this result is therefore NOT evidence of a manufacturable "
    "edge. Grade the edge directly with check_clearance at an explicit min_glass."
)


# --------------------------------------------------------------------------- #
# THE PROVISIONAL SUB-FLOOR NET, and why the spoofable-oracle objection
# does not reach it.
#
# The withheld disclosure converted a SILENT loss into a STATED one and deliberately stopped there: on an
# UNESTABLISHED glass floor the `[0, floor)` net does not run at all, so a real 0.6 mm
# glass edge on a design whose true floor is 2.0 is reported NOWHERE, at any number, while
# the envelope reads `verdict: "improved"` / `status: "no_findings"`. Reproduced against
# the pre-fix tree, sweeping the real edge thickness (YES = the edge's own MEASURED NUMBER
# appears in some `*_warning` string; `.` = a real sub-floor edge that is NOT reported):
#
#     scenario                            -0.2   0.3   0.6   0.9   1.2   1.5   1.9
#     edge FOUND 2.0 (healthy)             YES   YES   YES   YES   YES   YES   YES
#     edge lost, centre 1.0 (PARTIAL)      YES   YES   YES   YES    .     .     .
#     both lost -> UNESTABLISHED           YES    .     .     .     .     .     .
#
# WHY THIS IS NOT THE SUBSTITUTION THE RESOLVER REFUSED.
#
# The resolver refused to substitute `_DEFAULT_MIN_GLASS` into `eff_glass`, and that refusal is
# UPHELD -- the primary audit call still runs at `eff_glass`, and every legacy key is
# byte-identical. The objection was that a substitution THERE certifies "audited at the
# floor" when no floor was read: the fabricated number flows into `g["threshold"]`, into
# the legacy `thin_edge_warning` / `buried_center_warning` texts a reader treats as the
# edge AUTHORITY, and into `basis`, the field documented as what the audit was given. An
# absent `thin_edge_warning` would then read as "graded, and clean, at the design's own
# floor". That is a certification, and it is spoofable.
#
# A spoofable oracle is one whose SILENCE is read as evidence. This channel has no
# silence to read:
#   * it is ADD-ONLY. It cannot suppress a legacy key, mute a finding, or convert an
#     unknown into a clean. It only ever ADDS a MEASURED number the withheld net could
#     not see.
#   * its own silence carries no weight, because `thin_edge_net_withheld_warning` is
#     emitted on the SAME population UNCONDITIONALLY, whether or not this key fires.
#     Absence of evidence still ships as absence of evidence -- which is precisely what
#     the resolver's rule required, and it is untouched.
#   * it does not certify the band it did not grade: the message NAMES the provisional
#     floor as the policy default and states that the band ABOVE it stays ungraded.
#   * it never reaches `nonphysical`, `status`, `reason` or the verdict. MEASURED across all
#     four provenances plus an unknown token: `status` stays `no_findings`, `nonphysical`
#     stays `[]`, `reason` stays None and `_qualify_verdict` leaves `improved` alone. The
#     `aperture_ramp` half is an INFERENCE, not a measurement taken here: its accept gate is
#     documented as `ga_status == "no_findings"`, and `status` is pinned unchanged above --
#     no row in this file drives `aperture_ramp` itself. Those were the two consequences
#     that made the `status` route unacceptable in round 5.
#
# So the act that rule forbade was moving a fabricated number into the CERTIFYING channel,
# in the direction of CLEAN. This moves it into an ALARM channel that certifies nothing.
# The uncertainty resolves toward alarm, which is the direction the rule requires.
#
# THE COST, STATED RATHER THAN OMITTED. On this population a design whose real floor is
# genuinely BELOW the policy default -- a micro-optic authored at min_glass=0.3 whose MNEG
# rows later became unreadable -- can draw a provisional finding it does not deserve. That
# is the micro-optic false positive, accepted HERE and still refused in the legacy
# channel, for one reason: this key is a non-blocking advisory on a population that ALREADY
# carries an evidence caveat, it says in its own text that a design built below the policy
# floor is not defective, and it moves neither `ok`, the verdict, nor any promote gate. On
# a design with GOVERNING evidence it is never emitted at all (the negative control).
#
# WHAT IT DOES NOT RESTORE, and this is a real residual, not a rounding:
#   * the band `[policy_default, real_floor)`. `real_floor` was never read -- that is what
#     UNESTABLISHED means -- so no honest number covers it.
#   * on PARTIAL whose sibling floor is AT OR ABOVE the policy default there is NO
#     extension and this key is correctly SILENT. Measured: a PARTIAL sibling of 1.0 is
#     exactly `_DEFAULT_MIN_GLASS`, so the band `[1.0, 1.0)` is empty and nothing is
#     emitted; the ticket's own 1.5 mm PARTIAL case is in that band and stays unreported.
# The MECHANISM covers both arms (acceptance item 1); the DETECTION GAIN on
#     PARTIAL is conditional on the sibling sitting below the policy default.
#
# AND THE CONVERSE FALSE-POSITIVE, which the mutation census had to force into view: on a
# GOVERNING floor BELOW the policy default -- a micro-optic authored at min_glass=0.3 -- a
# band DOES exist, so the `not glass_governing` gate is the ONLY thing keeping this key off
# a perfectly healthy design. The first negative control used floors of 2.0 and 1.0, both
# at or above the policy default, where the empty band masks the governance gate: a build
# that ignored governance entirely PASSED it. That is what
# `test_t3b_..._micro_optic...` exists for, and it is the row a future edit will trip.
# --------------------------------------------------------------------------- #
_PROVISIONAL_KEY = "thin_edge_warning_provisional"

#: The key NAME contains `thin_edge_warning` as a literal SUBSTRING, and that is chosen,
#: not incidental. `optimize_merit`'s served ETGT note tells a reader that "the
#: post-optimize thin_edge_warning on `optimize` is the AUTHORITY for edge safety", i.e.
#: it sends them to grep that exact string -- and it is MEASURED that
#: `thin_edge_net_withheld_warning` does NOT contain it, so the grep returned nothing on
#: precisely the population that had lost a finding. This key restores a HIT for the
#: FINDING half. It does not rescue the grep for the DISCLOSURE half: renaming the
#: withheld key is a consumer-visible envelope change and `optimize_merit.py` is outside this
#: change's scope -- see this cycle's report for that scope finding.
#:
#: IT DOES NOT END IN `_warning`, and that is a CHOICE with a measurement behind it. The
#: two competing names each buy one property: `provisional_thin_edge_warning` keeps the
#: family suffix, `thin_edge_warning_provisional` keeps SORTED ADJACENCY to
#: `thin_edge_warning` in a dumped envelope (the withheld key's own rationale for its name,
#: one key over). Adjacency won because a reader scanning the edge axis meets all three
#: `thin_edge_*` keys together. The suffix costs nothing MEASURED: nothing in `src/`
#: enumerates keys by a `_warning` suffix (`_qualify_verdict` reads
#: `geometry_audit.status` and nothing else; `_merge_warning` merges named strings), so
#: the suffix is a naming convention here and not a consumed contract. The only
#: suffix-enumerating code is six test
#: `assert not [k for k in out if k.endswith("_warning")]` rows, and they are unaffected
#: EITHER WAY -- every one of them passes a GOVERNING floor, on which this key cannot
#: fire. That is stated as a measured fact, not offered as the reason for the name.
_PROVISIONAL_HEAD = (
    "PROVISIONAL sub-floor grade — the design's own glass floor was NOT established on "
    "this result (see thin_edge_net_withheld_warning), so the sub-floor net above ran at "
    "{lo:.3f} mm and could not see these. Re-graded against the {hi:.3f} mm policy "
    "default: "
)
_PROVISIONAL_TAIL = (
    ". THIS IS NOT A VERDICT and NOT a finding at the design's own floor: {hi:.3f} mm is "
    "the policy default, NOT a floor this design chose, so a design legitimately built "
    "below it (a micro-optic) is not defective here. It is equally NOT a clean bill for "
    "the band ABOVE {hi:.3f} mm — that band stays ungraded, because the design's own "
    "floor could not be read. Grade the edge directly with check_clearance at an explicit "
    "min_glass, or author a readable glass floor (build_merit glass=true, min_glass>0) "
    "and re-optimize."
)


def _glass_band_findings(gaps, lo, hi):
    """Glass edges / cemented centres MEASURED in the half-open band ``[lo, hi)``.

    ``[lo, hi)`` is exactly what a net thresholded at ``lo`` could NOT see and a net
    thresholded at ``hi`` WOULD. Excluding ``v < lo`` is what keeps this channel from ever
    RESTATING a legacy finding: a negative edge already fires ``thin_edge_warning`` at
    ``lo == 0.0``, so the provisional key reports the findings the legacy net MISSED and
    nothing else. Both callers' thresholds come from ``_effective_floor``, so ``lo`` is
    finite by construction and ``hi`` is a module constant.

    The two predicates MIRROR the legacy clauses deliberately: an EDGE on any glass gap,
    and a CENTRE only on a glass gap immediately followed by another glass gap (a cemented
    interior) — the same pair ``thin_edge_warning`` and ``buried_center_warning`` use. This
    channel re-runs the SAME two nets at a different threshold; it may not invent a THIRD
    finding class, because a class the legacy net never had cannot be described as
    something the withheld thresholding lost.

    The clauses above are NOT refactored to share this body. They read each gap's OWN
    ``g["threshold"]`` off the envelope, which the docstring calls "that gap's own
    threshold" and which degrades independently when a malformed envelope omits it; this
    reads a threshold computed HERE. Sharing one body would have to erase that
    distinction, and the legacy keys' text and triggers are contract-frozen
    (BYTE-IDENTICAL, ``_edge_audit_warnings``' docstring). Six duplicated lines is the
    cheaper of the two risks. Pure; never raises on a well-formed list of dicts (and the
    caller's outer net covers the rest).
    """
    found = []
    total = len(gaps)
    for j in range(total):
        g = gaps[j]
        # ROUND-7 -- every ``kind`` compare in this module goes through the base slot.
        # ``check_clearance``'s gap dicts carry engine-derived strings, so a ``str``
        # SUBCLASS decides these ``==``/``!=`` itself: a real glass gap whose
        # ``kind.__eq__`` lies False makes a -0.4 mm edge read ``no_findings``, and an air
        # gap lying True gets graded against the GLASS floor.
        if not isinstance(g, dict) or _oc._base_token(g.get("kind")) != "glass":
            continue
        edge = g.get("edge_thickness")
        if _finite_below(edge, hi) and not _finite_below(edge, lo):
            found.append((g, "edge", edge))
        nxt = gaps[j + 1] if j + 1 < total else None
        if isinstance(nxt, dict) and _oc._base_token(nxt.get("kind")) == "glass":
            center = g.get("center_thickness")
            if _finite_below(center, hi) and not _finite_below(center, lo):
                found.append((g, "center", center))
    return found


def _edge_audit_warnings(session, glass_floor, air_floor,
                         # THESE TWO DEFAULTS ARE KEPT DELIBERATELY, AND THE REASON
                         # BELONGS HERE RATHER THAN IN A COMMIT MESSAGE, because
                         # ``_basis`` — one screen down in this same module — DELETED
                         # its equivalents on the stated grounds that "a default here
                         # was a CLAIM: absence of an argument shipped as presence of
                         # evidence". Read side by side and without this note, the two
                         # decisions simply contradict each other.
                         #
                         # They do not, for two measured reasons. ``_basis``' defaults
                         # were load-bearing on a LIVE path and cost ONE call site to
                         # delete; these are reached by NO production caller (both pass
                         # all five explicitly) and deleting them would churn dozens of
                         # test call sites to buy what the arity pin already binds. And
                         # a deleted default is a weaker forcing function here than it
                         # looks: this function's own never-raise net would SWALLOW the
                         # resulting TypeError and relabel it ``audit_failed``, so the
                         # loud failure the deletion is supposed to buy does not arrive.
                         #
                         # What the defaults are NOT is a safety net. A future caller
                         # that omits them stamps both axes ``authored`` and silently
                         # suppresses the withheld disclosure, so the arity pin is the
                         # real guard — and it reads THIS module only, by bare name. A
                         # call added from another module, or built dynamically, is
                         # outside what it can see.
                         glass_basis=_FLOOR_BASIS_AUTHORED,
                         air_basis=_FLOOR_BASIS_AUTHORED):
    """The post-optimize geometry audit from ONE ``check_clearance`` on the RESULT.

    0-4 additive legacy STRING keys (``thin_edge_warning`` / ``buried_center_warning`` /
    ``negative_air_gap_warning`` / ``negative_bfl_warning``, BYTE-IDENTICAL text and
    triggers, each present only when firing — untouched here; they still
    threshold at ``eff_glass``) PLUS — on EVERY exit — the ``geometry_audit``
    block and, iff ``reason is not None``, ``geometry_not_audited``.

    **A FIFTH string key** is added, ``thin_edge_net_withheld_warning``, on the
    SUCCESS exit only and only when the GLASS floor is NOT GOVERNING (its provenance is
    UNESTABLISHED / PARTIAL / unrecognised, or its value is unusable). It is
    not a legacy key and it is not a finding about the design: it states that the
    ``[0, floor)`` sub-floor net did not run at a floor this audit can vouch for, so an
    ABSENT ``thin_edge_warning`` cannot be read as evidence of a manufacturable edge. See
    ``_EDGE_FLOOR_WITHHELD_MSG`` for the measurement, the glass-only scope and why this
    is NOT in ``status``.

    **A SIXTH string key** is added, ``thin_edge_warning_provisional``, on the same
    SUCCESS-exit / non-governing population and ONLY when a glass edge or cemented centre
    is MEASURED inside the band ``[eff_glass, _DEFAULT_MIN_GLASS)`` that the withheld net
    could not see. It is ADD-ONLY and certifies nothing: it never suppresses a legacy key,
    never reaches ``nonphysical`` / ``status`` / the verdict, and its own silence carries no
    weight because the withheld disclosure rides the same population unconditionally. See
    the block above ``_PROVISIONAL_KEY`` for why that is not the refused substitution,
    for the accepted micro-optic false-positive cost, and for the bands it does NOT
    restore (``[policy default, the design's own floor)``, and PARTIAL whose sibling floor
    is already at or above the policy default).

    Numbers are READ from the returned envelope (agreement with an independent
    ``check_clearance`` by construction — NOT ``MNEG.Value``, which the SEQ wizard clamps
    at target and evaluates at Surf1's larger aperture, ~40% divergent from
    ``check_clearance``'s old convention; ``check_clearance`` now reads a glass gap at
    each surface's own semi and an air gap at ``min(semi)``).

    NEVER raises, NEVER flips ``ok``, runs ONCE. On every REACHED exit it discloses
    rather than falling silent: a refusal / vacuity / fold is reported as
    ``status: "not_audited"`` + a ``reason``, never as an absent key that a reader would
    take for clean.

    ROUND-10a — this paragraph used to read "It NO LONGER returns ``{}``" while the
    comment directly below it says "NEVER raises -> {} on any throw". BOTH describe the
    shipped code and they contradicted each other as written. The reconciliation: the
    ``{}`` return is the OUTER never-raise backstop ONLY — a throw out of the classifier
    or the message f-strings, where nothing about the geometry is known and the
    alternative is aborting a successful optimize. Every path that REACHES a verdict
    discloses. So ``{}`` still happens, and it means *the audit itself faulted*, never
    that the geometry was sound. ``_qualify_verdict`` reads that absence as
    ``not_audited``, which is why the backstop is safe.

    (The retired status token is deliberately NOT spelled here: ``test_b18b`` is a
    source-text guard forbidding that literal inside this function, it caught this
    paragraph's first draft, and the guard is right.)
    """
    # (§2.4 "NEVER raises -> {} on any throw / non-dict / missing field"): the
    # WHOLE body is guarded, not just the check_clearance CALL. A malformed-but-truthy
    # envelope (a firing glass gap missing surface/next_surface, or a truthy NON-DICT
    # global_bfd) would otherwise raise in the classifier / message f-strings / bfd.get()
    # and ABORT a successful optimize at the audit hook on the success tail (ROUND-10a:
    # the old "L869" pin had drifted to ~1390; re-anchored on the description). Any
    # failure -> {} (additive-nothing),
    # never propagates. (The inner .get() / isinstance guards are belt-and-suspenders; the
    # outer try is the load-bearing never-raise guarantee.)
    try:
        # An UNESTABLISHED floor audits at 0.0: a NEGATIVE edge/centre is a
        # finding at ANY floor, so a degraded floor read must not suppress the whole
        # axis; only the [0, floor) thresholding is withheld.
        #
        # THIS COMMENT USED TO END "and `basis` says so". IT
        # DOES NOT. `basis` publishes the RAW floor, i.e. `None`, never the 0.0 that was
        # actually passed to check_clearance — so the call is NOT reproducible from its
        # own advertised basis, and the field that carries the fact is the
        # *_provenance one, not the number. `_basis`' heading is narrowed to match in
        # the same change (two texts, ONE claim: fix both or the next reader re-derives
        # the contradiction). Publishing 0.0 here instead was CONSIDERED and REJECTED —
        # 0.0 is equally a number the design never authored, and it would ripple into
        # consumers to fix what is a documentation defect.
        #
        # RESOLVED. These two lines used to read
        #
        #     eff_glass = 0.0 if glass_floor is None else glass_floor
        #     eff_air   = 0.0 if air_floor   is None else air_floor
        #
        # which decided the EFFECTIVE floor from the VALUE's NULLABILITY while the
        # disclosure five lines down keyed on the PROVENANCE -- two adjacent predicates
        # answering DIFFERENT questions, one of them answering the EVIDENCE question from
        # the wrong input. `_effective_floor` splits them: the threshold comes from the
        # VALUE (and is TOTAL -- `_finite`, so `nan`/`inf`/`True` can no longer reach
        # `check_clearance`, which they measurably did), and `governing` comes from the
        # PROVENANCE, conjoined with the value being usable. A DISAGREEMENT is now the
        # ALARM case, not the silent one. The old note recorded the pair as a BIJECTION on
        # every reachable input and it was; two shapes of disagreement were nonetheless
        # reproducible by hand (`None` + `authored` -> a FULLY silent withdrawal, no
        # disclosure at all; `nan` + `authored` -> `nan` handed to the audit), which is
        # exactly the named trigger.
        eff_glass, glass_governing = _effective_floor(glass_floor, glass_basis)
        # The AIR flag is deliberately UNCONSUMED. The withheld disclosure is GLASS-ONLY
        # and that asymmetry is MEASURED, not an oversight: nothing here reads an AIR gap's
        # `threshold` (the two threshold-reading clauses are glass-only; the nonphysical
        # air arm keys on `< 0`), so an unestablished AIR floor withholds no thresholding
        # to disclose and an air arm would manufacture a false alarm on a population with
        # ZERO detection loss. It is unpacked and named so a reader sees the decision
        # instead of an absence -- do not wire it up. Air still gains the TOTALITY half.
        eff_air, _air_governing = _effective_floor(air_floor, air_basis)
        env = clearance.check_clearance(
            session, {"min_glass": eff_glass, "min_air": eff_air}
        )
        if not isinstance(env, dict) or not env.get("ok"):
            # step 1 — REPLACES the old `return {}`. A refused / malformed envelope
            # is an OBSTRUCTION, disclosed; it never reads as a clean bill of health.
            #
            # THE PROVENANCE ARGUMENTS ARE PASSED
            # HERE, and this line is the DEFECT, not the default that let it hide. It
            # used to call `_basis(env, glass_floor, air_floor)`, so on the REFUSED path
            # both provenance fields fell to `_basis`'s own `authored` default: an
            # envelope asserting the design authored both floors, on a path where the
            # resolver may have established neither. The defaults are now deleted (a
            # forgotten site is a loud TypeError), but note WHY that alone is not the
            # fix: this call sits INSIDE `_edge_audit_warnings`' outer never-raise net,
            # so a TypeError here is SWALLOWED and the refusal is relabelled
            # `audit_failed` with `basis: None` — quieter than the wrong provenance it
            # replaced. Measured. Pinned by a regression row (reason == "clearance_refused"
            # AND basis is not None).
            return _not_audited_keys(
                "clearance_refused",
                _basis(env, glass_floor, air_floor, glass_basis, air_basis),
            )

        out = {}
        gaps = env.get("gaps") or []  # [] on a folded system
        nonphysical = []

        # --- thin_edge_warning: any GLASS gap whose EDGE < that gap's own threshold ---
        thin = [
            g
            for g in gaps
            if isinstance(g, dict)
            and _oc._base_token(g.get("kind")) == "glass"  # base slot
            and _finite_below(g.get("edge_thickness"), g.get("threshold"))
        ]
        if thin:
            out["thin_edge_warning"] = (
                "thin/negative glass EDGE(s) in the optimized result: "
                + "; ".join(
                    f"S{g.get('surface')}->S{g.get('next_surface')} edge "
                    f"{g.get('edge_thickness'):.3f} mm (< {g.get('threshold')})"
                    for g in thin
                )
                + ". Author/raise an edge floor (build_merit glass=true) and re-optimize."
            )

        # --- buried_center_warning: a glass gap immediately followed by another glass gap
        #     (surface i AND i+1 both glass => a glass->glass cement interior) center < floor ---
        buried = []
        for j in range(len(gaps) - 1):
            g, gnext = gaps[j], gaps[j + 1]
            if (
                isinstance(g, dict)
                and isinstance(gnext, dict)
                and _oc._base_token(g.get("kind")) == "glass"  # base slot
                and _oc._base_token(gnext.get("kind")) == "glass"  # base slot
                and (not env.get("folded")                             # unfolded output unchanged
                     or g.get("next_surface") == gnext.get("surface"))  # ADV-4: contiguous, not list-adjacent
                and not g.get("ends_at_mirror")
                and _finite_below(g.get("center_thickness"), g.get("threshold"))
            ):
                buried.append(g)
        if buried:
            out["buried_center_warning"] = (
                "sub-floor cemented interior element CENTER(s): "
                + "; ".join(
                    f"S{g.get('surface')}->S{g.get('next_surface')} center "
                    f"{g.get('center_thickness'):.3f} mm (< {g.get('threshold')})"
                    for g in buried
                )
                + ". A buried cement center reads fine on a surface glance but is "
                "sub-manufacturable."
            )

        # --- the WITHHELD-THRESHOLDING disclosure, in the channel the
        #     two clauses above live in (see `_EDGE_FLOOR_WITHHELD_MSG` for the full
        #     measurement — glass only, BOTH arms, and why NOT `status`). Both clauses
        #     above read `g["threshold"]`, which is `eff_glass`; when the glass floor
        #     was not established `eff_glass` is 0.0 and neither clause can fire below
        #     the design's real floor. That loss is now STATED rather than silent.
        #
        #     NOT emitted on the clearance-REFUSED early return above: on that path the
        #     audit ran at NEITHER floor and `geometry_not_audited` already says so, so a
        #     second key there is noise about a narrower fact. Pinned by a test row.
        #
        # The GATE is now `not glass_governing`, not membership of the
        #     message dict. Those differ on exactly the inputs this fix was filed about -- an
        #     unrecognised provenance token, and a provenance claiming `authored` beside an
        #     unusable value, both of which used to emit NOTHING and now disclose. The
        #     MESSAGE is still keyed on the token, via `.get` + a fallback, so an
        #     unrecognised token cannot KeyError into the outer net and relabel the whole
        #     audit `audit_failed`.
        if not glass_governing:
            out["thin_edge_net_withheld_warning"] = _EDGE_FLOOR_WITHHELD_MSG.get(
                glass_basis, _EDGE_FLOOR_WITHHELD_FALLBACK)

            # --- the PROVISIONAL sub-floor net. See the block above
            #     `_PROVISIONAL_KEY` for why the spoofable-oracle objection does not
            #     reach an ADD-ONLY alarm channel, for the accepted micro-optic cost, and
            #     for the bands this still does NOT restore.
            #
            #     THERE IS NO SEPARATE `hi > lo` GATE, and its absence is MEASURED. An
            #     earlier cut of this fix had one, above a comment calling it "a REAL gate,
            #     not a micro-optimisation" -- and the mutation census FALSIFIED that
            #     claim: deleting the gate reddened NOTHING, because `[lo, hi)` is EMPTY BY
            #     CONSTRUCTION when `hi <= lo` (a value below `hi` is then also below `lo`,
            #     so the exclusion in `_glass_band_findings` drops it). The emptiness is
            #     what guarantees this channel never restates a legacy finding; a gate
            #     would restate the same fact less provably, and its comment would be an
            #     unbacked claim. Consequence, pinned by the PARTIAL rows: a sibling floor
            #     at or above the policy default yields no findings and therefore no key.
            band = _glass_band_findings(gaps, eff_glass, _DEFAULT_MIN_GLASS)
            if band:
                out[_PROVISIONAL_KEY] = (
                    _PROVISIONAL_HEAD.format(lo=eff_glass, hi=_DEFAULT_MIN_GLASS)
                    + "; ".join(
                        f"S{g.get('surface')}->S{g.get('next_surface')} {axis} "
                        f"{value:.3f} mm"
                        for g, axis, value in band
                    )
                    + _PROVISIONAL_TAIL.format(hi=_DEFAULT_MIN_GLASS)
                )

        # --- negative_air_gap_warning: an INTERIOR air gap whose CENTER is NEGATIVE
        #     (physical interpenetration — surfaces cross, nonphysical).
        #     This reads clean as a mid-loop `improved` verdict, so it is the ticket's named
        #     correctness hole (the -0.567 mm session bug). Guard (§1.3): kind=="air" AND NOT
        #     is_back_airgap (a negative back-airgap is owned by negative_bfl_warning — no
        #     double-warn) AND center < 0 via _finite_below. Keys on center<0 NEVER `violation`
        #     a dummy AIR stop reads center 0.0 / violation true and must not fire.
        #     Folded systems get it free (gaps==[] on a fold — we read `gaps`, never
        #     `folded_gaps`). ---
        neg_air = [
            g
            for g in gaps
            if isinstance(g, dict)
            and _oc._base_token(g.get("kind")) == "air"  # base slot
            and not g.get("is_back_airgap")
            and _finite_below(g.get("center_thickness"), 0.0)
        ]
        if neg_air:
            out["negative_air_gap_warning"] = (
                "interpenetrating (negative) interior AIR gap(s) in the optimized result: "
                + "; ".join(
                    f"S{g.get('surface')}->S{g.get('next_surface')} center "
                    f"{g.get('center_thickness'):.3f} mm"
                    for g in neg_air
                )
                + ". Surfaces cross (nonphysical) — reload a checkpoint and re-optimize with "
                "an air center floor (build_merit air=true, min_air>0). Note the wizard's MNCA "
                "floor authors at weight 1 and can lose to a heavy custom operand."
            )

        # --- step 2: the CONFIRMED-nonphysical collection, from the SAME `gaps`
        #     list the four legacy strings above were built from (so the structured
        #     evidence and the legacy text can never disagree about what was measured).
        #     Positive evidence of badness only: a measured value < 0. Per R-4 this is a
        #     deliberate SUPERSET of the legacy strings in EXACTLY ONE place — a negative
        #     CENTRE on a NON-cemented glass element fires no legacy string (buried_center
        #     covers cemented glass->glass pairs only), so `nonphysical` + the bounded
        #     `warning` summary are its only carriers. NO 1:1 correspondence test. ---
        for g in gaps:
            if not isinstance(g, dict):
                continue
            # ONE base-slot bind feeds BOTH compares below, so the two arms of this
            # if/elif cannot acquire the hole separately.
            gkind = _oc._base_token(g.get("kind"))
            if gkind == "air":
                # The is_back_airgap exclusion is preserved VERBATIM from the clause
                # above: a negative BACK air gap is owned by negative_bfl_warning, so it
                # is counted ONCE, as bfl_negative (B13).
                if g.get("is_back_airgap"):
                    continue
                # CENTRE ONLY — and the asymmetry with the glass arm below is DELIBERATE.
                #
                # A amendment added a negative-air-EDGE disqualifier here and was
                # REVERTED in round 3 after the external re-verify falsified it on current
                # code. A computed negative air edge is NOT soundly a destroyed design:
                #   * a ZERO-THICKNESS dummy stop — the kind `normalize_stop` itself
                #     authors (`lens_normalize.py:1086`, thickness 0.0 / radius inf) —
                #     ahead of a concave front lens computes
                #     `center 0.0, edge -2.683, edge_approximate False`;
                #   * a fixed curved all-air dummy computes `center 2.0, edge -0.683`;
                #   * a conic-fallback row computes `edge -2.05` with
                #     `edge_approximate True` — an explicitly APPROXIMATE number.
                # A zero-thickness dummy is a REFERENCE PLANE, not a material boundary:
                # there is nothing to interpenetrate. Distinguishing a real crossing from a
                # dummy-plane artifact needs to know whether BOTH bounding surfaces are
                # physical, and this layer has no sound way to ask. H-4 already ruled that
                # we do not ship a predicate we cannot soundly establish — a spoofable
                # oracle is worse than none because it certifies "we checked", and here it
                # additionally BREAKS `ramp_aperture` on every normalized-stop system (a
                # default-on path) by rejecting and restoring valid steps.
                #
                # The GLASS arm keeps edge AND centre because the objection does not apply
                # to it: a `kind == "glass"` gap is bounded by real material on both sides
                # BY CONSTRUCTION, so a negative edge there IS a confirmed interpenetration.
                #
                # The real gap is tracked separately; closing it needs a
                # physical-boundary predicate, likely blocked on the same
                # clearance-layer honesty work as the positive coverage oracle below.
                if _finite_below(g.get("center_thickness"), 0.0):
                    nonphysical.append({
                        "kind": "air_gap_negative",
                        "surface": g.get("surface"),
                        "next_surface": g.get("next_surface"),
                        "center_thickness": g.get("center_thickness"),
                    })
            elif gkind == "glass":
                measured = {}
                if _finite_below(g.get("edge_thickness"), 0.0):
                    measured["edge_thickness"] = g.get("edge_thickness")
                if _finite_below(g.get("center_thickness"), 0.0):
                    measured["center_thickness"] = g.get("center_thickness")
                if measured:
                    entry = {
                        "kind": "glass_negative",
                        "surface": g.get("surface"),
                        "next_surface": g.get("next_surface"),
                    }
                    entry.update(measured)
                    nonphysical.append(entry)

        # --- fold-only additive arms (a fold back airgap / a traced ray crossing). ---
        if env.get("folded"):
            for g in gaps:
                if isinstance(g, dict) and g.get("is_back_airgap") and _finite_below(
                        g.get("center_thickness"), 0.0):
                    nonphysical.append({
                        "kind": "bfl_negative", "basis": "fold_back_airgap",
                        "surface": g.get("surface"), "next_surface": g.get("next_surface"),
                        "center_thickness": g.get("center_thickness")})
        for g in gaps:
            if isinstance(g, dict) and _finite_below(g.get("min_ray_gap"), 0.0):
                nonphysical.append({
                    "kind": "ray_crossing", "surface": g.get("surface"),
                    "next_surface": g.get("next_surface"), "min_ray_gap": g.get("min_ray_gap")})

        # --- negative_bfl_warning: image plane in FRONT of the last optical surface ---
        bfd = env.get("global_bfd")
        if not isinstance(bfd, dict):
            bfd = {}
        blo = bfd.get("behind_last_optic")
        if (
            isinstance(blo, (int, float))
            and not isinstance(blo, bool)
            and math.isfinite(blo)
            and blo < 0.0
        ):
            out["negative_bfl_warning"] = (
                f"the back focal distance is NEGATIVE ({blo:.3f} mm): the image plane falls "
                "IN FRONT of the last optical surface (rear group / field-flattener may be "
                "misplaced)."
            )
            # ON AN UNFOLDED SYSTEM ONLY is this a CONFIRMED nonphysical measurement.
            #
            # `behind_last_optic` is a SIGNED GLOBAL-Z DIFFERENCE (image_global_z minus the
            # last optical surface's global z -- see clearance._global_bfd). On an unfolded
            # system, global +z IS the propagation direction, so a negative value means the
            # image really does sit in front of the last surface: impossible, and confirmed.
            # After a fold that turns the final leg back toward -z (a 180-degree fold, a
            # retro/cat's-eye leg, a periscope down-leg), the beam advances while the global
            # z coordinate DECREASES -- so the sign flips for a healthy design, and the
            # quantity stops measuring "is the image in front of the optic" at all.
            #
            # Left unguarded, a legitimate folded design read `improved_unphysical` and was
            # told to reload a checkpoint, and aperture_ramp rejected every step against it
            # as `design_not_certified`. That inverts this cycle's own rule: a value we
            # cannot soundly interpret must resolve to UNVERIFIED, never be promoted to a
            # confirmed defect. The fold already produces the `folded_system` reason, so the
            # verdict degrades to `*_unverified` -- which is the honest answer, and the
            # warning STRING is still emitted either way, so nothing is hidden from a reader.
            #
            # This reverses an earlier decision that a negative BFL on a fold was still a
            # confirmed finding. That decision rested on the reading being confirmable on a
            # folded system; it is not, for the reason above.
            if not env.get("folded"):
                nonphysical.append(
                    {"kind": "bfl_negative", "behind_last_optic": blo}
                )

        # --- step 3: REASON — the soundly-determinable obstructions ONLY. First
        #     match wins; the order is final. NOTHING ELSE: no contiguity test, no
        #     is_back_airgap test, no edge-finiteness test, no asphere_sag_approximate
        #     test, no BFD-readability test. All DELETED per H-4 (a spoofable coverage
        #     oracle is worse than no oracle, because it certifies "we checked") — a
        #     positive coverage oracle is tracked separately as a follow-up. ---
        raw_gaps = env.get("gaps")
        if env.get("folded"):
            complete, why = _fg.fold_coverage_complete(env)   # the SAME body workspace calls
            if complete:
                reason = None
            elif why == "not_run":
                reason = "folded_system"                      # narrowed: the audit did not run
            else:
                reason = "folded_gap_not_measured"
            # ZERO-GAP FOLD POLICY: the _too_small_for_gaps exemption is NOT extended to folds.
        elif not (isinstance(raw_gaps, list) and raw_gaps) and not _too_small_for_gaps(bfd):
            reason = "no_gaps_audited"                                     # (b), vacuity M-1
        else:
            reason = None                                                  # (c)

        # --- step 4: STATUS. A CONFIRMED finding beats unknown at ANY reason (the
        #     H-1 carve-out), and step 5 still discloses the obstruction. ---
        if nonphysical:
            status = _STATUS_NONPHYSICAL
        elif reason is not None:
            status = _STATUS_NOT_AUDITED
        else:
            status = _STATUS_NO_FINDINGS
        out["geometry_audit"] = {
            "status": status,
            "reason": reason,
            "nonphysical": nonphysical,
            "basis": _basis(env, glass_floor, air_floor, glass_basis, air_basis),
        }
        # --- step 5: geometry_not_audited IFF reason is not None — INDEPENDENT of
        #     status (invariant 4). ---
        if reason is not None:
            out["geometry_not_audited"] = _NOT_AUDITED_MSG.get(
                reason, _NOT_AUDITED_FALLBACK
            )

        # thread the positive audit-coverage + not-audited evidence
        # through the optimize result tail, so a CLEAN-passing GRIN is distinguishable from a
        # never-examined one (the exact ambiguity grin_geometric_audit closes). Additive
        # (non-string) keys; the whole body is already under the outer never-raise try, so a
        # malformed env degrades to no key.
        ga = env.get("grin_geometric_audit")
        if isinstance(ga, dict) and ga.get("audited"):
            out["grin_geometric_audit"] = ga
        gna = env.get("grin_not_audited")
        if isinstance(gna, list) and gna:
            out["grin_not_audited"] = gna
        return out
    except Exception:  # noqa: BLE001 — the audit NEVER raises past this boundary
        # step * — REPLACES the old `except: return {}`. Built ENTIRELY from STATIC
        # constants (nothing is interpolated over the object that just threw), so this
        # path can always complete. A faulted audit is DISCLOSED, never silent.
        return {
            "geometry_audit": {
                "status": _STATUS_NOT_AUDITED,
                "reason": "audit_failed",
                "nonphysical": [],
                "basis": None,
            },
            "geometry_not_audited": _NOT_AUDITED_MSG["audit_failed"],
        }


def _basis(env, glass_floor, air_floor, glass_basis, air_basis):
    """WHAT THE AUDIT WAS GIVEN as its floors, and WHERE EACH CAME FROM.

    ``config_evaluated`` is read off the ``check_clearance`` envelope (``None`` when the
    envelope is unreadable). Pure; never raises.

    **"never raises" WAS FALSE HERE, AND IS NOW TRUE.** The
    read was ``env.get(...) if isinstance(env, dict) else None``, and an ``isinstance``
    guard does not deliver a never-raise contract: a ``dict`` SUBCLASS whose ``.get``
    throws PASSES the check and escapes (measured -- ``_basis(GetRaises(), 2.0, 0.5,
    "authored", "authored")`` raised). It matters more than "unreachable in production"
    suggests: ``_basis`` is called from INSIDE ``_edge_audit_warnings``' outer
    never-raise net, so an escape there does not surface -- it converts the WHOLE audit
    to ``reason: "audit_failed"`` / ``basis: None``, which is the exact swallow round 4's
    own regression row exists to pin. Making ``_basis`` total DEFENDS round 4's fix.

    The read now goes through this module's existing ``_safe_get``, which was written for
    this class and whose docstring records that both audits converged on it -- a
    SUBSTITUTION onto the shared predicate, not a second guard beside it. Round 4
    REWROTE this docstring (narrowing the heading, adding the required-argument
    paragraph) and left the false clause standing, while it corrected three falsified
    clauses in a sibling docstring in the same change: the round applied its own rule to a
    sibling and not to the function it was editing.

    **THE HEADING IS NARROWED, because it used to read "the
    floors ACTUALLY used" and that is FALSE on one axis.** When a floor is not
    established this block publishes ``None`` while the audit ran ``check_clearance`` at
    ``0.0`` (``_edge_audit_warnings``' ``eff_glass``/``eff_air``), so the call cannot be
    reproduced from its own advertised basis. ``None`` is the deliberate choice —
    publishing ``0.0`` would be equally a number the design never authored — and the
    ``*_provenance`` field is what says which of the four it is. Read the pair, never
    the number alone.

    **The provenance fields.** A bare float cannot distinguish the design's own
    authored 2.0 from the policy default 1.0 that got substituted when the reader
    declined to establish it. An audit measured that exact substitution shipping here.

    ``glass_basis``/``air_basis`` are REQUIRED and have **no default**. A
    default here was a CLAIM: absence of an argument shipped as presence of evidence, on
    the two fields added precisely to stop an over-claim — and it was load-bearing, not
    theoretical (it produced the hollow ``test_b17`` and the ``:1751`` refusal-path
    defect). The one direct test caller already passes five.
    """
    config_evaluated = _safe_get(env, "config_evaluated")   # total, never raises
    return {
        "min_glass": glass_floor,
        "min_air": air_floor,
        "min_glass_provenance": glass_basis,
        "min_air_provenance": air_basis,
        "config_evaluated": config_evaluated,
    }


def _too_small_for_gaps(bfd):
    """The clause-(b) POSITIVE exemption: can we PROVE the system has no gaps?

    ``global_bfd["image_surface"]`` is ``n - 1`` assigned directly from ``n`` in
    ``clearance._global_bfd`` — it is never derived from a per-surface frame read, so it
    is the one envelope field a geometry read failure cannot degrade. An image surface
    below 2 means OBJECT + IMAGE only: there is genuinely no optical gap to audit, so an
    empty ``gaps`` list is expected, not an obstruction.

    FAIL-CLOSED: missing / non-dict / unreadable / non-integer (bool included) -> False,
    i.e. we do NOT take the exemption and the empty gap list reads as an obstruction.
    """
    if not isinstance(bfd, dict):
        return False
    image_surface = bfd.get("image_surface")
    if isinstance(image_surface, bool) or not isinstance(image_surface, int):
        return False
    return image_surface < 2


def _not_audited_keys(reason, basis):
    """The envelope for an obstruction detected with NO confirmed finding."""
    return {
        "geometry_audit": {
            "status": _STATUS_NOT_AUDITED,
            "reason": reason,
            "nonphysical": [],
            "basis": basis,
        },
        "geometry_not_audited": _NOT_AUDITED_MSG.get(reason, _NOT_AUDITED_FALLBACK),
    }


def _safe_get(mapping, key):
    """``mapping.get(key)`` that CANNOT raise — ``None`` on a non-dict or a wedged read.

    "Never raises" is a load-bearing contract in this codebase, and an ``isinstance(...,
    dict)`` guard does NOT deliver it: a ``dict`` SUBCLASS whose ``.get`` throws passes
    the isinstance check and escapes. Both audits converged on that gap, so every read of
    a caller-supplied mapping in the summary helpers goes through here. Fail-closed: an
    unreadable field reads as absent, never as a value.
    """
    if not isinstance(mapping, dict):
        return None
    try:
        return mapping.get(key)
    except Exception:  # noqa: BLE001 — a wedged mapping read is an ABSENT field
        return None


def _is_qualified(token):
    """``token in _QUALIFIED`` that can neither raise NOR HANG. Fail-CLOSED.

    ``type(token) is str``, not ``isinstance`` and not a bare ``in``. A guarded ``in`` is
    not enough: ``in`` invokes ``token.__eq__``, and a caller-supplied ``__eq__`` that
    returns a non-bool whose ``__bool__`` never returns makes this **HANG** — and no
    ``except`` can act on a call that does not terminate. Exact-type gating means no
    caller-controlled dunder ever runs, which removes the entire class (raise AND hang) in
    one line rather than defending each dunder. DELIBERATE — do not "improve" it back to
    ``isinstance``, which admits ``str`` subclasses and re-opens exactly this.

    A token that is not exactly ``str`` is NOT qualified, so it gets no constructed suffix
    and `improved` derives False — the same direction every other uncertainty resolves.
    """
    if type(token) is not str:
        return False
    return token in _QUALIFIED


# The `_unverified` token for each qualified verdict, resolved from a STATIC table.
_UNVERIFIED_TOKEN = {token: f"{token}_unverified" for token in _QUALIFIED}


def _unverified_token(token):
    """The `<verdict>_unverified` token, built WITHOUT interpolating ``token``.

    The "build `except`-path messages from static constants" rule, applied one level out:
    the TOKEN is also constructed inside the fail-closed `except`, so an
    f-string over a caller-supplied object re-raises straight out of the handler. Measured
    sibling: a verdict object that compares EQUAL to ``"improved"`` (so `_is_qualified`
    passes) but raises from ``__format__``.

    So the suffix is RESOLVED from a STATIC per-token map rather than interpolated —
    nothing derived from ``token`` ever reaches the output string.

    ``type(token) is str`` gates the lookup, for the same reason `_is_qualified` does: an
    earlier cut compared the token against the known literals, which invokes a
    caller-supplied ``__eq__`` and can **HANG** (a non-bool return whose ``__bool__``
    never terminates) where no ``except`` can help. Exact-type gating means the only
    objects that reach ``==`` or ``__hash__`` are real ``str``s. DELIBERATE — not
    ``isinstance``, which admits subclasses and re-opens the class.

    The terminal fallback exists only so this function is total; it is a DECLARED token
    from the 7-value vocabulary, so a consumer keyed on the `_unverified` suffix still
    behaves correctly and nothing can read as `improved`.
    """
    if type(token) is not str:
        return _STATIC_UNVERIFIED
    return _UNVERIFIED_TOKEN.get(token, _STATIC_UNVERIFIED)


def _summary_for(status, ga):
    """The BOUNDED one-sentence ``warning`` headline for a non-``no_findings`` status.

    Built from ``geometry_audit.nonphysical`` — NEVER from the legacy ``*_warning``
    strings, so the R-4 superset case (a negative centre on a non-cemented glass element,
    which fires no legacy string) is ALWAYS disclosed. The full legacy body is never
    inlined; the summary only POINTS at the key that carries it (D4), and the whole
    appended clause is capped at ``_SUMMARY_MAX_CHARS``.

    Per / D6, a CONFIRMED finding and an OBSTRUCTION are BOTH carried when both are
    present. Pure; NEVER raises — every read of the caller-supplied mapping goes through
    `_safe_get`, so a malformed entry (including a dict subclass whose `.get` throws)
    degrades to a generic phrase rather than escaping.
    """
    reason = _safe_get(ga, "reason")
    entries = _safe_get(ga, "nonphysical")
    if not isinstance(entries, list):
        entries = []

    if status == _STATUS_NONPHYSICAL and entries:
        parts = []
        for entry in entries[:_SUMMARY_MAX_FINDINGS]:
            parts.append(_finding_phrase(entry))
        if len(entries) > _SUMMARY_MAX_FINDINGS:
            parts.append(
                _SUMMARY_MORE.format(n=len(entries) - _SUMMARY_MAX_FINDINGS))
        summary = (
            "the optimized design is physically impossible: "
            + "; ".join(parts)
            + ". The optimizer's result is still LOADED — reload a checkpoint."
        )
        if reason is not None:
            summary += (
                " ALSO: the per-gap clearance audit did NOT run ("
                + _OBSTRUCTION_CLAUSE.get(reason, _OBSTRUCTION_FALLBACK)
                + "), so no absence of a gap finding is meaningful."
            )
        keys = []
        for entry in entries:
            key = _KIND_LEGACY_KEY.get(_safe_get(entry, "kind"))
            if _safe_get(entry, "basis") == "fold_back_airgap":
                key = None          # carries no behind_last_optic: negative_bfl_warning may be absent
            if key and key not in keys:
                keys.append(key)
        if keys:
            summary += " Full text in " + ", ".join(keys) + "."
        return _enforce_cap(summary)

    # not_audited / an unknown or missing status: the audit did NOT establish anything.
    return _enforce_cap(
        "the optimized design's geometry was NOT audited ("
        + _OBSTRUCTION_CLAUSE.get(reason, _OBSTRUCTION_FALLBACK)
        + ") — this is NOT a clean bill of health. Audit by hand: check_clearance."
    )


def _enforce_cap(summary):
    """The ENFORCING half of the D4 bound: a SAFE-BOUNDARY terminal truncation.

    `_SUMMARY_MAX_FINDINGS` and `_mm` SHAPE the summary; they do not enforce anything —
    measured, a supported compound envelope (three findings + an obstruction clause + the
    legacy-key pointer) reached 637 characters at ordinary magnitudes. This is the
    backstop that makes `_SUMMARY_MAX_CHARS` a guarantee rather than a hope.

    **It cuts at a BOUNDARY, never at an arbitrary character index.** The first cut did
    slice by index, and that was a silent-wrong introduced by a cosmetic fix: three
    findings whose last carried ``center_thickness = -1e308`` rendered

        ... -> (centre -1e+3 …[truncated]

    ``_mm`` produced ``-1e+308``; the slice cut it to ``-1e+3`` — **305 orders of
    magnitude** — and the marker, which only says "something was elided", said nothing
    about the NUMERIC TOKEN being incomplete. Inside a warning whose entire job is to
    report physically impossible MEASUREMENTS, a truncation that can change a magnitude
    (or sever a minus sign and flip an apparent sign) is worse than a long string.

    So the cut point is searched BACKWARDS from the budget:
      1. the last ``_PHRASE_SEP`` — the summary then ends on a WHOLE finding;
      2. failing that, the last WHITESPACE — a rendered number never contains a space, so
         this still cannot sever a numeric token;
      3. failing that, `_SUMMARY_UNAVAILABLE` — a fragment of a finding is worse than no
         finding, so nothing measured is emitted at all.

    A truncated summary is always MARKED (`_SUMMARY_ELIDED`), and the marker is counted
    INSIDE the cap rather than bolted on outside it.

    ``type(summary) is str``, not ``isinstance``: a ``str`` SUBCLASS can override
    ``__len__`` (raising straight out of this function), ``__getitem__`` or ``__add__``
    (silently discarding the marker — measured: a 700-char subclass returned an
    untruncated string with no marker). Exact-type gating removes the whole class in one
    line instead of defending each dunder. DELIBERATE — do not "improve" it back to
    ``isinstance``. Never raises.
    """
    if type(summary) is not str:
        return _SUMMARY_UNAVAILABLE
    if len(summary) <= _SUMMARY_MAX_CHARS:
        return summary
    budget = _SUMMARY_MAX_CHARS - len(_SUMMARY_ELIDED)
    window = summary[:budget]
    cut = window.rfind(_PHRASE_SEP)          # (1) end on a whole finding
    if cut <= 0:
        cut = window.rfind(" ")              # (2) never mid-token
    if cut <= 0:
        return _SUMMARY_UNAVAILABLE          # (3) nothing whole fits
    return summary[:cut] + _SUMMARY_ELIDED


def _mm(value):
    """A WIDTH-BOUNDED mm rendering — the per-phrase half of the D4 bound.

    A raw float repr can run to 20 characters (``-0.10900000000000001``), so a fixed
    ``{:.3f}`` render is what makes an ordinary phrase's length a constant.

    ``{:.3f}`` ALONE is not a bound, though: it is POSITIONAL, so a large-magnitude but
    perfectly FINITE value expands without limit — ``f"{-1e308:.3f}"`` is 313 characters,
    and `_finite_below` admits any finite negative, so three gaps plus a BFD at that
    magnitude produced a 1285-character warning against a 600-char declared cap. That is
    not hypothetical: `behind_last_optic` is derived from a global vertex Z, and the
    DOCUMENTED infinite-conjugate vertex sentinel is 1e10 (gotcha) — which already
    leaves only ~20 characters of headroom.

    So the render switches to EXPONENTIAL at ``|v| >= 1e6``, which caps the rendered
    width at ~10 characters for ANY finite magnitude while leaving every ordinary
    millimetre-scale value byte-identical to the ``{:.3f}`` form. ONE mechanism per axis:
    ``_SUMMARY_MAX_FINDINGS`` bounds the COUNT, this bounds the WIDTH. Never raises.
    """
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if abs(value) >= 1e6:
                return f"{value:.3g}"
            return f"{value:.3f}"
        except Exception:  # noqa: BLE001 — a pathological numeric -> a bounded fallback
            return "?"
    return "?"


def _finding_phrase(entry):
    """One bounded phrase for ONE ``nonphysical`` entry. NEVER raises.

    Every field read goes through `_safe_get`, so an entry whose `.get` itself throws (a
    dict subclass) degrades to the generic phrase instead of escaping the summary builder.
    """
    if not isinstance(entry, dict):
        return "an unreadable nonphysical finding"
    kind = _safe_get(entry, "kind")
    surface = _safe_get(entry, "surface")
    next_surface = _safe_get(entry, "next_surface")
    if kind == "air_gap_negative":
        return (
            f"interpenetrating interior AIR gap S{surface}->S{next_surface} "
            f"(centre {_mm(_safe_get(entry, 'center_thickness'))} mm)"
        )
    if kind == "glass_negative":
        measured = _safe_get(entry, "edge_thickness")
        label = "edge"
        if measured is None:
            measured = _safe_get(entry, "center_thickness")
            label = "centre"
        return (
            f"negative interior glass S{surface}->S{next_surface} "
            f"({label} {_mm(measured)} mm)"
        )
    if kind == "bfl_negative":
        if _safe_get(entry, "behind_last_optic") is None and _safe_get(entry, "basis") == "fold_back_airgap":
            return (
                f"negative back focal distance (fold back airgap S{surface}->S{next_surface} "
                f"centre {_mm(_safe_get(entry, 'center_thickness'))} mm)"
            )
        return (
            "negative back focal distance "
            f"({_mm(_safe_get(entry, 'behind_last_optic'))} mm)"
        )
    if kind == "ray_crossing":
        return (
            f"traced ray crossing S{surface}->S{next_surface} "
            f"(min ray gap {_mm(_safe_get(entry, 'min_ray_gap'))} mm)"
        )
    return f"a nonphysical finding ({kind})"


def _qualify_verdict(result):
    """ — qualify the merit verdict against the CONFIRMED geometry evidence.

    TWO DELIBERATELY INDEPENDENT rules:

    1. **the VERDICT token**, applied ONLY to ``_QUALIFIED`` (``improved`` / ``stable``).
       ``diverged`` already says reject, so it needs no suffix.
    2. **the WARNING**, applied to EVERY merit verdict (including ``diverged`` and
       unknown tokens). Disclosure is about whether the envelope is SILENT about loaded
       wreckage — and it never should be, on any verdict.

    ``ok`` NEVER flips. ``merit_verdict`` always carries the raw ``classify_verdict``
    answer, so no caller loses the old fact. ``improved`` stays the SAME derived
    expression as the DLS and Hammer tails build inline (search
    ``"improved": verdict == "improved"`` — two sites; ROUND-10a re-anchored these on
    the expression because the old ``:1087`` / ``:1340`` pins had drifted to 1396 / 1702,
    and a line pin is not an anchor). NEVER raises: the final fail-closed ``except``
    resolves toward ``_unverified`` + disclosure, never toward ``improved``.
    """
    if not isinstance(result, dict):
        return result

    # places this read OUTSIDE the fail-closed try DELIBERATELY: the `except` arm
    # needs `merit_verdict` to build its own token, so it cannot be swallowed by it. It
    # still must not ESCAPE (a dict subclass whose `.get` throws), so it gets its own
    # guard — fail-closed to None, which is not in _QUALIFIED, so the verdict is left
    # untouched and `improved` derives False. Semantics of preserved exactly.
    merit_verdict = _safe_get(result, "verdict")     # plain-dict read, OUTSIDE the try

    try:
        ga = result.get("geometry_audit")
        status = ga.get("status") if isinstance(ga, dict) else None

        # --- rule 1: the VERDICT token. Applies only to the qualified set. ---
        # `_is_qualified(...)`, not a bare `in`: `in` invokes the token's own `__eq__`,
        # and these three tests sit INSIDE the try — which catches a raise but cannot
        # catch a HANG (an `__eq__` returning a non-bool whose `__bool__` never returns).
        # The helper gates on exact type first, so no caller-controlled dunder runs at
        # all. Semantically identical for every real `str` token.
        if _is_qualified(merit_verdict) and status == _STATUS_NONPHYSICAL:
            verdict = f"{merit_verdict}_unphysical"
        elif _is_qualified(merit_verdict) and status == _STATUS_NO_FINDINGS:
            verdict = merit_verdict
        elif _is_qualified(merit_verdict):
            # not_audited, None, an unknown status, a non-dict geometry_audit: we cannot
            # assert the design is fine, so we do not.
            verdict = f"{merit_verdict}_unverified"
        else:
            verdict = merit_verdict           # diverged / None / unknown: UNTOUCHED

        # --- rule 2: the WARNING. Applies to EVERY merit verdict (Target-2 HIGH). ---
        summary = (
            None if status == _STATUS_NO_FINDINGS else _summary_for(status, ga)
        )
    except Exception:  # noqa: BLE001 — final FAIL-CLOSED (never toward "improved")
        # `_is_qualified`, not a bare `in`: a token whose `__eq__` throws (or HANGS)
        # would otherwise re-raise out of the except and defeat the never-raise contract.
        #
        # `_unverified_token`, not an f-string: this was fix for a token that
        # PASSED `_is_qualified` but raised from `__format__`. Round 4's exact-type gate
        # in `_is_qualified` SUBSUMES it — only an exact `str` now reaches here, and a
        # `str` always formats — so the no-interpolation property is DEFENSE IN DEPTH,
        # measured inert at this call site. It is kept because `_unverified_token`'s own
        # TOTAL contract is load-bearing and separately proven (it is called with junk in
        # its own tests, and removing its guards reddens them); dropping the helper to
        # re-inline an f-string would trade a proven total function for a bare one.
        # Fail-closed either way: never a constructed suffix that claims more than we read.
        verdict = (
            _unverified_token(merit_verdict)
            if _is_qualified(merit_verdict) else merit_verdict
        )
        summary = _QUALIFIER_FAILED_MSG                       # STATIC constant
        result["geometry_audit"] = {                          # STATIC literal
            "status": _STATUS_NOT_AUDITED,
            "reason": "qualifier_failed",
            "nonphysical": [],
            "basis": None,
        }
        result["geometry_not_audited"] = _QUALIFIER_FAILED_NOT_AUDITED

    result["merit_verdict"] = merit_verdict
    result["verdict"] = verdict
    # A token that is not exactly `str` cannot be trusted to answer `== "improved"`
    # HONESTLY — an object can simply RETURN True — so it never reaches the derivation.
    #
    # MEASURED, and the reason this gate exists: once `_is_qualified` became exact-type
    # gated, a verdict object whose `__eq__` returns `other == "improved"` was no longer
    # qualified, so the verdict was (correctly) left untouched — and then sailed through
    # the fail-closed `except` arm to produce `improved: True` on a `qualifier_failed`
    # envelope. Hardening one helper opened a hole one line down; both halves are needed.
    #
    # The envelope stays HONEST: `result["verdict"]` keeps the caller's object verbatim
    # ('s "unknown token untouched" rule). Only the DERIVATION is fail-closed. This
    # also supersedes the previous try/except here — after the gate, `verdict` is always
    # exactly `str`, so the comparison can no longer raise and a guard would be dead code.
    if type(verdict) is not str:
        verdict = _STATIC_UNVERIFIED
    result["improved"] = (verdict == "improved")   # the SAME expression as both tails
    if summary is not None:
        try:
            result["warning"] = _merge_warning(result.get("warning"), summary)
        except Exception:  # noqa: BLE001 — a MALFORMED pre-existing warning (a non-str,
            # or one whose `__bool__` throws) must never cost the DISCLOSURE. The summary
            # is the load-bearing half; the unusable prior value is dropped, not the
            # finding.
            result["warning"] = summary
    return result


def _with_advisories(result):
    # The ALWAYS-present
    # ``advisories`` channel. One {"key", "summary"} entry per populated advisory key (the
    # findings the verdict-qualification ``warning`` does NOT carry: negative_air_gap_warning is
    # left out because it is built from the same gaps as its geometry_audit entry, which the
    # ``warning`` headline always names); [] when none fires, so
    # absence is positively distinguishable from "not looked at". ``warning`` is untouched.
    result["advisories"] = [
        {"key": k, "summary": (s if not (s := str(result[k]).split(". ", 1)[0])[200:]
                               else s[:198].rsplit(" ", 1)[0] + " …")}
        for k in ("thin_edge_warning", "thin_edge_warning_provisional",
                  "thin_edge_net_withheld_warning", "buried_center_warning",
                  "negative_bfl_warning",
                  "grin_index_nonphysical_warning", "grin_index_box_violated_warning",
                  "grin_dn_exceeds_envelope_warning", "grin_index_unread_warning",
                  "grin_axial_monotonicity_not_audited", "grin_index_audit_failed",
                  "merit_reality_divergence_warning")
        if result.get(k)
    ]
    return result


def _mrd_classify_config(poly_env, pw_env, config):
    """Classify ONE config's (field) points into (hits, skipped, n_sampled) (§2.1).

    ``poly_env`` = a default (polychromatic) ``get_spot`` envelope; ``pw_env`` = the
    ``per_wave:true, kind:rms`` ``get_spot`` envelope for the SAME config. Pure: reads
    only the two dicts, never touches the engine. A point FIRES iff its poly RMS
    clears ``_MRD_POLY_FLOOR_UM`` AND ``poly / max(per_wave)`` clears
    ``_MRD_RATIO_THRESHOLD``. Every degenerate field is SKIPPED (recorded in ``skipped``
    with a reason), never read as a hit; ``n_sampled`` counts only the points that
    passed §2.1 steps 1-2 (valid poly AND >=1 valid per-wave) and were tested.
    """
    hits = []
    skipped = []
    # Guard h: a get_spot ok:false / non-dict envelope for a config -> that config skipped.
    if not (isinstance(poly_env, dict) and poly_env.get("ok")):
        return hits, skipped, 0
    if not (isinstance(pw_env, dict) and pw_env.get("ok")):
        # A dropped config (per-wave get_spot ok:false/throw) is DISCLOSED,
        # not silent — mirror the field-level skip disclosure at config granularity.
        skipped.append({"config": config, "reason": "per_wave_unavailable_config"})
        return hits, skipped, 0
    # Guard d (mono): read number_of_wavelengths off the POLY envelope; <=1 -> no-op
    # SILENT for the config (cross-wave divergence is undefined with a single wavelength).
    n_waves = poly_env.get("number_of_wavelengths")
    if not (isinstance(n_waves, int) and not isinstance(n_waves, bool) and n_waves > 1):
        return hits, skipped, 0
    poly_spots = poly_env.get("spots")
    pw_spots = pw_env.get("spots")
    if not isinstance(poly_spots, list) or not isinstance(pw_spots, list):
        return hits, skipped, 0

    n_sampled = 0
    for entry in poly_spots:
        if not isinstance(entry, dict):
            continue
        f = entry.get("field")
        # (step 1) poly term: accept ONLY a verified, finite, positive poly RMS. A
        # valid:false (ray-fail/vignetted, case c) OR valid:null (indeterminate/budget,
        # case e) field is SKIPPED — never read rms_raw, never fire on an unverified poly.
        p = entry.get("rms")
        if not (entry.get("valid") is True and _finite(p) and p > 0):
            skipped.append({
                "config": config, "field": f,
                "reason": entry.get("reason") or "poly_invalid_or_unverified",
            })
            continue
        # (step 2) per-wave term: the valid, finite, positive per-wave RMS for this field.
        W = [
            e.get("rms")
            for e in pw_spots
            if isinstance(e, dict)
            and e.get("field") == f
            and e.get("valid") is True
            and _finite(e.get("rms"))
            and e.get("rms") > 0
        ]
        if not W:
            # case f: no valid wave for the field -> the ratio cannot be formed -> SKIP.
            skipped.append({
                "config": config, "field": f, "reason": "per_wave_unavailable",
            })
            continue
        max_w = max(W)
        # (step 3) denominator = the WORST (blurriest) wave, guarded by the diffraction
        # floor so a sub-0.05 per-wave denom yields a sane, interpretable ratio (case b).
        denom = max(max_w, _MRD_DENOM_FLOOR_UM)
        ratio = p / denom
        n_sampled += 1
        # (step 5) FIRE iff poly clears the absolute floor AND the ratio clears threshold.
        if p >= _MRD_POLY_FLOOR_UM and ratio >= _MRD_RATIO_THRESHOLD:
            hits.append({
                "config": config, "field": f,
                # Emit the ACTUAL denominator used so ratio is self-consistent
                # (ratio == poly_rms_um / per_wave_denom_um ALWAYS). per_wave_rms_um keeps
                # the RAW worst-wave reading; denom_floored flags the diffraction clamp.
                "poly_rms_um": p, "per_wave_rms_um": max_w,
                "per_wave_denom_um": denom, "denom_floored": denom > max_w,
                "ratio": ratio,
            })
    return hits, skipped, n_sampled


def _mrd_headline(worst, n_hits, n_sampled, merit_disp):
    """The §4.1 human headline for the worst-over-(config,field) divergence hit."""
    c = worst.get("config")
    c_disp = 1 if c is None else c
    return (
        "merit-vs-reality divergence (chromatic blindness): config "
        f"{c_disp} field {worst.get('field')} polychromatic RMS "
        f"{worst.get('poly_rms_um'):.1f} um is {worst.get('ratio'):.0f}x the worst "
        f"per-wavelength RMS {worst.get('per_wave_rms_um'):.3f} um (threshold "
        f"{_MRD_RATIO_THRESHOLD:.0f}x, poly floor {_MRD_POLY_FLOOR_UM:.0f} um; merit "
        f"reads {merit_disp:.3f}). Each wavelength is individually sharp but they land "
        "apart (lateral/axial color the spot merit cannot see). "
        f"{n_hits} of {n_sampled} sampled (config,field) points diverge. Author real-ray "
        "chromatic operands (REAY(w_F)-REAY(w_C) DIFF via add_math_constraint) or a "
        "common-centroid criterion, then re-optimize — a small wizard merit here does "
        "NOT mean a corrected image."
    )


def _merit_reality_divergence_warning(session, merit_scalar):
    """Post-optimize merit<->reality (poly-vs-worst-per-wave) chromatic-blindness audit.

    Additive keys ``merit_reality_divergence_warning`` (str) + ``merit_reality_divergence``
    (dict), present ONLY when >=1 (config,field) point diverges; the keys are ABSENT
    otherwise. Fires iff poly_RMS >= _MRD_POLY_FLOOR_UM AND poly_RMS/max(per_wave_RMS) >=
    _MRD_RATIO_THRESHOLD, per (config, field). NEVER raises -> returns {} on any throw /
    ok:false / non-dict / missing field / no valid point. Runs ONCE on the SUCCESS result.
    ``merit_scalar`` = the tail's already-computed ``merit_after`` (human context only; NO
    extra CalculateMeritFunction call).

    Cost = 2xN ``get_spot`` calls (POLY + per-wave RSCE per config), once post-run. The
    per-wave call is REQUIRED: StandardSpot ignores the ``wave`` arg for the poly RMS, so
    RSCE ``per_wave`` is the only single-wavelength path. ``config="all"`` is REFUSED by
    ``get_spot`` (heavy class) — iterate single-config indices; ``get_spot`` self-wraps
    ``with_configuration`` and always restores, so the helper never switches configs itself.
    """
    try:
        system = session.system
        n = _ccfg.safe_number_of_configurations(system)
        configs = [None] if n <= 1 else list(range(1, n + 1))

        all_hits = []
        all_skipped = []
        n_sampled = 0
        for k in configs:
            base = {} if k is None else {"config": k}
            poly_env = analysis_spot.get_spot(session, dict(base))
            pw_params = {"per_wave": True, "kind": "rms"}
            pw_params.update(base)
            pw_env = analysis_spot.get_spot(session, pw_params)
            hits, skipped, sampled = _mrd_classify_config(poly_env, pw_env, k)
            all_hits.extend(hits)
            all_skipped.extend(skipped)
            n_sampled += sampled

        if not all_hits:
            return {}  # no divergence -> additive-nothing (both keys ABSENT)

        # The worst hit = the largest ratio; tie-break on the largest poly RMS.
        worst = max(all_hits, key=lambda h: (h["ratio"], h["poly_rms_um"]))
        hits_sorted = sorted(all_hits, key=lambda h: h["ratio"], reverse=True)
        # A non-finite / string ("nan"/"inf") merit becomes None in the
        # payload (JSON-clean); only a finite float is carried verbatim. Headline stays graceful.
        merit_val = merit_scalar if _finite(merit_scalar) else None
        merit_disp = merit_scalar if _finite(merit_scalar) else float("nan")
        headline = _mrd_headline(worst, len(all_hits), n_sampled, merit_disp)
        payload = {
            "units": "um",
            "ratio_threshold": _MRD_RATIO_THRESHOLD,
            "poly_floor_um": _MRD_POLY_FLOOR_UM,
            "denom_floor_um": _MRD_DENOM_FLOOR_UM,
            "merit_scalar": merit_val,
            "worst": worst,
            "n_hits": len(all_hits),
            "n_sampled": n_sampled,
            "hits": hits_sorted[:12],   # capped at the 12 largest-ratio hits
            "skipped": all_skipped,
        }
        return {
            "merit_reality_divergence_warning": headline,
            "merit_reality_divergence": payload,
        }
    except Exception:  # noqa: BLE001 — §3.3: the advisory audit NEVER raises -> {} on any fault
        return {}


# =========================================================================== #
# GRIN — the post-run index audit (detect side). Additive STRING keys,
# never flips ``ok``, never overwrites a base key, runs ONCE per success on BOTH tails.
# =========================================================================== #
# §4.2 — the STATIC audit-failed constant (its construction cannot throw, so the outer
# except can always return it; NEVER {} — a detect-side failure is DISCLOSED).
_GRIN_AUDIT_FAILED_MSG = (
    "the post-optimize GRIN index audit FAILED to run — no GRIN warnings from this run "
    "are meaningful; verify the index profile manually."
)


def _grin_dn_max_param(params):
    """The §4.1 opt-in ``grin_dn_max`` param (the NO-FLOOR path's spread-check input).

    ``None`` if absent (the floored path needs NO param — the box audit discovers the
    authored box on the live MFE). Finite, non-bool, ``> 0`` -> ``float(v)``; else
    ``OptimizeError(family="optimize_param")`` — raised EARLY in ``_optimize_impl`` (before
    the preflight; a bad value opens NOTHING — the ``recover_thin`` precedent).
    """
    # ROUND-7 -- unbound ``dict`` slots, see ``_bool_param``. This door raises EARLY in
    # ``_optimize_impl``, so a lying ``__contains__`` here silently drops an authored GRIN
    # index envelope and the NO-FLOOR spread check never runs.
    if not (isinstance(params, dict)
            and dict.__contains__(params, "grin_dn_max")):
        return None
    value = dict.__getitem__(params, "grin_dn_max")
    if isinstance(value, bool):
        raise OptimizeError(
            f"'grin_dn_max' must be a number, not a bool ({value!r})",
            family="optimize_param",
        )
    if not isinstance(value, (int, float)):
        raise OptimizeError(
            f"'grin_dn_max' must be a number, got {type(value).__name__} {value!r}",
            family="optimize_param",
        )
    # ROUND-13 -- the ``_require_pos_float`` sibling, fixed with it (the same
    # defect at two sites is one defect). ``float(10**400)`` raises ``OverflowError``
    # past a door whose docstring promises ``optimize_param``; ask finiteness WITHOUT
    # converting. +0 statements (a move).
    if not is_finite_number(value):
        raise OptimizeError(
            f"'grin_dn_max' must be a finite number, got {safe_repr(value)}",
            family="optimize_param",
        )
    value = float(value)
    if value <= 0:
        raise OptimizeError(
            f"'grin_dn_max' must be > 0, got {value}", family="optimize_param"
        )
    return value


def _grin_axial_disclosure(surfaces):
    """The §4.3 ``grin_axial_monotonicity_not_audited`` LOUD disclosure — fires on
    EVERY axial-capable surface's existence (a DISCLOSURE, not
    a fired verdict), so a clean audit NEVER falsely certifies a monotonic OR fully-bounded
    axial profile."""
    names = ", ".join(f"S{s}" for s in surfaces)
    return (
        f"axial GRIN surface(s) {names}: axial n(z) monotonicity is NOT audited in this "
        "release, and n>=1 / index-range are verified at the 6 sampled points only — an "
        "interior-z extremum between samples is unaudited (both are sampled checks, "
        "not analytic ones); a "
        "clean audit does not certify a monotonic or fully-bounded axial profile."
    )


def _grin_box_violation_message(surf, violations):
    """Build the §4.3 ``grin_index_box_violated_warning`` message for one surface.

    ``violations`` = ``[(point, va, gt|None, lt|None)]`` — ALL in PHYSICAL INDEX. The I#VA
    readings report the physical index for every GRIN type and the floor authors its bounds
    in that same space, so NO conversion is applied here. Names each live index
    + its authored bound(s) — the floor was authored but the run finished outside it
    (slipped/drowned, weight-independent detection). A checkpoint-reload recovery pointer + the
    sampled-coverage note.
    """
    parts = []
    for (point, va, gt, lt) in violations:
        lo = "-inf" if gt is None else f"{float(gt):.4f}"
        hi = "+inf" if lt is None else f"{float(lt):.4f}"
        parts.append(f"point {point} index {float(va):.4f} outside [{lo}, {hi}]")
    return (
        f"GRIN index floor slipped/drowned on S{surf}: " + "; ".join(parts) + ". The floor "
        "was authored but the run finished outside it (weight-independent detection) — "
        "reload a checkpoint and re-optimize (raise the floor weight or reduce the "
        "competing operand)."
    )


def _grin_index_audit_warnings(session, grin_dn_max):
    """The §4.2/§4.3 post-run GRIN index audit -> ``dict[str, str]`` additive keys.

    NEVER flips ``ok``, NEVER overwrites a base key, NEVER aborts a successful optimize;
    runs ONCE per successful return.

    ROUND-13 corrects two counts in this paragraph. The normal path emits 0..5 keys — the
    four buckets (nonphysical / box_violated / dn_exceeds_envelope / unread) plus
    ``grin_axial_monotonicity_not_audited`` — and the total-body-throw path emits EXACTLY
    ONE, ``grin_index_audit_failed``. Six was never simultaneously reachable, because the
    sixth name is the one that REPLACES the other five.

    And "every fired key carries ``_GRIN_SAMPLED_COVERAGE_NOTE``" is false for exactly
    that key: ``grin_index_audit_failed`` is the STATIC ``_GRIN_AUDIT_FAILED_MSG`` with no
    note appended — deliberately, since a sampled-coverage caveat on a message that says
    "the audit did not run" would be describing coverage the audit never had. Every key
    the SUCCESS path emits does carry it (the audit never presents itself as a
    full-field verdict).

    STRUCTURE: a PER-SURFACE try — a per-surface throw / malformed summary routes THAT
    surface to ``grin_index_unread_warning`` and the loop CONTINUES (one bad surface never
    erases the others). The OUTER except (total-body throw) returns
    ``{"grin_index_audit_failed": _GRIN_AUDIT_FAILED_MSG}`` (a STATIC message) — NEVER ``{}``
    (a detect-side failure is DISCLOSED, never silently clean).
    """
    try:
        system = session.system
        entries, disc_faults = _gic.grin_surfaces(system)

        buckets = {
            "grin_index_nonphysical_warning": [],
            "grin_index_box_violated_warning": [],
            "grin_dn_exceeds_envelope_warning": [],
            "grin_index_unread_warning": [],
        }
        note = _gic._GRIN_SAMPLED_COVERAGE_NOTE
        tol = _gic._GRIN_BOX_AUDIT_TOL

        # a discovery fault reads as an UNREAD surface (never a clean optimize on a
        # skipped-at-discovery GRIN surface).
        for fault in disc_faults:
            s = fault.get("surface")
            reason = fault.get("reason")
            label = "an unknown surface" if s is None else f"S{s}"
            buckets["grin_index_unread_warning"].append(
                f"could not read/audit the GRIN index profile on {label} ({reason}) — the "
                "Δn / nonphysical audit did not cover it; verify manually."
            )

        # The axial disclosure fires on EVERY axial-capable surface's EXISTENCE (identity,
        # not a read — cannot throw), so a faulted / throwing per-surface audit still discloses.
        axial_surfaces = [s for (s, _info, is_axial) in entries if is_axial]

        for (surf, info, is_axial) in entries:
            try:
                summary = _gic.index_summary(system, surf, info, is_axial)
                if not isinstance(summary, dict):
                    raise ValueError("malformed index summary")

                if summary.get("fault"):
                    buckets["grin_index_unread_warning"].append(
                        f"could not read/audit the GRIN index vector on S{surf} — the Δn / "
                        "nonphysical audit did not cover it; verify manually."
                    )
                    continue

                # (a) n<1 nonphysical — UNCONDITIONAL (independent of grin_dn_max + the floor).
                # ``min_index`` is the PHYSICAL index (the I#VA reads verbatim),
                # so the n<1 grade is correct for every GRIN type with no conversion.
                mi = summary.get("min_index")
                if (isinstance(mi, (int, float)) and not isinstance(mi, bool)
                        and math.isfinite(mi) and mi < _gic._GRIN_NONPHYSICAL_FLOOR):
                    buckets["grin_index_nonphysical_warning"].append(
                        f"GRIN index nonphysical on S{surf}: min bulk index "
                        f"{mi:.4f} < 1.0 — a passive medium cannot have n<1."
                    )

                # (b) the box audit — weight- AND param-independent. Reads the
                # authored box off the live MFE and checks every live I#VA against the
                # authored bound. BOTH are PHYSICAL INDEX — the comparison is
                # space-consistent for every type with no conversion on either side.
                rvec = summary.get("index_vector")
                box_coverage = None     # §4.3 two-path detect: the (c) envelope defer gate.
                box_faulted = False
                if isinstance(rvec, list) and rvec:
                    box = _gic.read_authored_box(system.MFE, surf)
                    box_coverage = box.get("coverage")
                    box_faulted = bool(box.get("fault"))
                    if box_faulted:
                        # A box-scan / per-row read fault means the drowned-floor
                        # backstop could NOT run — DISCLOSE it, never a silent clean. Skip the
                        # box-violation check (the authored box is unreliable).
                        buckets["grin_index_unread_warning"].append(
                            f"could not read/audit the authored GRIN index floor box on "
                            f"S{surf} — the drowned-floor box audit did not run; verify "
                            "manually."
                        )
                    else:
                        audit_rows = box.get("audit_rows") or {}
                        violations = []
                        for point, bounds in audit_rows.items():
                            if not (1 <= point <= len(rvec)):
                                continue
                            gt, lt = bounds
                            va = rvec[point - 1]
                            low = None if gt is None else (gt - tol)
                            high = None if lt is None else (lt + tol)
                            if ((low is not None and va < low)
                                    or (high is not None and va > high)):
                                violations.append((point, va, gt, lt))
                        if violations:
                            buckets["grin_index_box_violated_warning"].append(
                                _grin_box_violation_message(surf, violations)
                            )

                # (c) the no-floor spread check — ONLY when grin_dn_max supplied, and
                # ONLY when a COMPLETE authored floor is NOT present for this surface (§4.3
                # two-path detect): a complete floor -> the box audit (leg b,
                # grin_index_box_violated_warning) governs — weight-independent, tolerance-banded
                # and it catches a drowned floor too — so the strict raw envelope-exceeds check
                # would only FALSE-FIRE at the DLS restoring-force equilibrium (raw Δn settling
                # just over the cap while HELD in the box). A box read fault already routed to
                # unread above (never a silent skip) -> defer there, skip the envelope.
                if (grin_dn_max is not None
                        and not box_faulted
                        and box_coverage != "complete"):
                    dn = summary.get("dn")
                    if (isinstance(dn, (int, float)) and not isinstance(dn, bool)
                            and math.isfinite(dn) and dn > grin_dn_max):
                        # The I#VA readings ARE the physical index for every
                        # GRIN type, so the Δn is a physical index swing with no conversion.
                        buckets["grin_dn_exceeds_envelope_warning"].append(
                            f"GRIN Δn exceeds the declared envelope on S{surf}: sampled Δn "
                            f"{dn:.4f} (source {summary.get('dn_source')}; I#VA is the "
                            "physical index; a sampled LOWER bound) > cap "
                            f"{grin_dn_max:.4f} — reload a checkpoint and re-optimize."
                        )

                # (d) the axial half unread — an axial surface whose DLTN faulted.
                if is_axial and summary.get("dltn_fault"):
                    buckets["grin_index_unread_warning"].append(
                        f"could not read the axial DLTN half of S{surf} — its axial Δn was "
                        "not audited; verify manually."
                    )
            except Exception:  # noqa: BLE001 — a per-surface throw -> unread, others survive
                buckets["grin_index_unread_warning"].append(
                    f"the GRIN index audit body threw on S{surf} — it was not audited; "
                    "verify manually."
                )
                continue

        out = {}
        for key, msgs in buckets.items():
            if msgs:
                out[key] = " ".join(msgs) + " " + note
        if axial_surfaces:
            out["grin_axial_monotonicity_not_audited"] = (
                _grin_axial_disclosure(axial_surfaces) + " " + note
            )
        return out
    except Exception:  # noqa: BLE001 — a TOTAL malfunction is DISCLOSED, never {} (clean)
        return {"grin_index_audit_failed": _GRIN_AUDIT_FAILED_MSG}


DRY_RUN_SPEC = ToolSpec(
    name="dry_run",
    handler=dry_run,
    required_params=(),
    param_types={"require_free_stop": "boolean"},
    description=(
        "Preflight an optimization without running it: confirm variables + a merit "
        "are set (ready:True) and the stop is optimizable, without opening the "
        "optimizer or mutating anything. ready:False (with a warning naming the "
        "gate and its fault) means the negative-weight, per-config-thin or inert-DOF "
        "check could NOT run, so the design was not cleared — it is not a pass, and "
        "it never refuses. "
        "Gotcha: require_free_stop defaults True, so "
        "this REFUSES a glass-vertex stop — run normalize_stop first (or pass "
        "auto_normalize). "
        "Also REFUSES (optimize_negative_weight) a merit carrying a NEGATIVE weight: "
        "the sign has been measured to leave a run reporting success while moving "
        "nothing — fix with edit_operand(number=N, weight=<positive>) or remove_operand(number=N). "
        "See optimize, normalize_stop, build_merit."
    ),
)

OPTIMIZE_SPEC = ToolSpec(
    name="optimize",
    handler=optimize,
    required_params=(),
    param_types={
        "require_free_stop": "boolean",
        "auto_normalize": "boolean",
        "cycles": "number",
        "max_passes": "number",
        "time_budget_s": "number",
        "cores": "number",
        "algorithm": "string",
        "run_time_m": "number",
        "hammer_mode": "string",
        "catalog": "string",
        "run_id": "string",
        "bound_kind": "string",
        "min_air": "number",
        "add_bounds": "boolean",
        "free_gaps": "boolean",
        "recover_thin": "boolean",
        "grin_dn_max": "number",
    },
    description=(
        "Run a bounded local optimization (the closed loop): preflight, run cycles, "
        "and classify the merit verdict (improved/stable/diverged) from the "
        "optimizer's own initial-vs-current pair, so a no-op never reads as improved. "
        "Each pass saves a file into a PER-RUN directory under "
        "candidates/trail/<run_id>/ (echoed as artifacts_dir) — NOT in "
        "candidates/zmx/, so it never consumes a design's candidate number and never "
        "appears among its keepers; the file count there is 1 + n_passes. " + _wsp.RUN_ID_RULE + " "
        "save_candidate is what names a design's keeper. "
        "verdict has 7 values: improved, stable, diverged, improved_unphysical, "
        "improved_unverified, stable_unphysical, stable_unverified. improved means the "
        "merit FELL; stable means it did NOT move outside tolerance (an exact no-op or a "
        "sub-tolerance drift) — and BOTH now additionally mean the geometry audit "
        "returned NO confirmed nonphysical finding. A *_unphysical suffix means a "
        "confirmed physically-impossible measurement — exactly four: a negative interior "
        "air-gap CENTRE, a negative glass edge or centre, a negative back focal "
        "distance, and — on a FOLDED system only — a traced ray whose next-surface hit "
        "lies behind its current hit (ray_crossing). A negative interior air-gap EDGE is deliberately NOT among them (it "
        "cannot be told from a zero-thickness dummy/reference plane at this "
        "layer), so a *_unphysical verdict is not a complete physicality "
        "check. A *_unverified "
        "suffix means the audit did not establish anything — either it provably did not "
        "run (fold audit did not run / an unmeasured folded gap / refused / threw / returned no gaps) or its result could not "
        "be READ (reason 'qualifier_failed'); read geometry_audit.reason to tell which. "
        "merit_verdict "
        "always carries the RAW merit answer, and geometry_audit carries the evidence "
        "(status no_findings|nonphysical|not_audited + reason + nonphysical + basis). "
        "LIMITATION: geometry_audit.status=='no_findings' means the audit RAN and "
        "returned no confirmed nonphysical finding — it does NOT mean the geometry is "
        "sound. optimize cannot currently establish that the clearance audit ran over "
        "readable inputs, so absence of a finding is not proof of clean geometry; for a "
        "design you are about to keep, still run check_clearance and inspect the layout. "
        "Merit values are only comparable across runs that used the SAME merit function "
        "— rebuild the merit and improvement_pct is not comparable to the prior run. "
        "A DLS or OD call runs for at most time_budget_s seconds of optimizer time "
        "(default 120, maximum 300; a larger value is refused). When the time runs out "
        "the run is stopped, the partial result STAYS in the lens, and the result says "
        "budget_reached: true with run_time_s and the engine's status text; such a lens "
        "is not converged whatever the verdict reads, so call optimize again to continue. "
        "The checks after the run are outside this budget. Hammer does not use it (its own bound is run_time_m, below). "
        "A DLS or OD result also says what ended its pass loop, in stop_reason: "
        "gain_below_threshold (the last pass changed the merit by less than 1 part in "
        "10000, so the loop stopped by itself, even when that was the last pass allowed), "
        "pass_limit (all max_passes passes ran and the last one still moved the merit: "
        "the run may be unfinished, so call optimize again or raise max_passes), or "
        "time_budget (the time ran out). max_passes is echoed (default 1, so a default "
        "call usually reads pass_limit), and last_pass_improvement_pct is the last "
        "pass's gain in percent of the merit before that pass (null when that pass was "
        "cut short or no pass ran). verdict describes the merit, not the stop: it "
        "can read improved in all three cases. A Hammer result has none of these three keys. "
        "algorithm defaults to DLS (damped least squares); OD is orthogonal descent; "
        "algorithm='Hammer' runs a wall-time-bounded global search (run_time_m minutes, "
        "default 1.0, cap 10.0; 60.0 with hammer_mode='timed') that escapes a shallow local minimum and best-restores if "
        "it comes out worse. run_time_m is a wall-time CAP, not a target: Hammer runs in "
        "AUTO mode and early-terminates when the global search converges, so a fast return "
        "(well under a second on a small or already-good system) with real merit improvement "
        "is the expected early-stop, NOT a dropped cap; but an automatic run that returns inside a tenth of its cap with no gain reads stopped_early: true (every Hammer result carries the key) and a warning, and hammer_mode='timed' is the way to search the whole time. Hammer never reads time_budget_s. The automatic Hammer run is stopped at about run_time_m minutes plus 30 s; when that bound fires the result says budget_reached: true (hammer_bound_s is the bound in seconds), the lens keeps the partial result and a warning says the search is not finished. The automatic Hammer run never substitutes a glass that carries a Substitute solve (set_solve, MaterialSubstitute). hammer_mode='timed' (Hammer only) runs it for the WHOLE run_time_m, up to 60 minutes, so the call blocks that long, and DOES substitute those glasses; glass_changes lists each change with catalog, kind and status, and a discontinued or non-lens pick is flagged, not filtered. catalog (timed only) limits the picks to ONE catalog already in use. A mixed catalog (GL, MISC, MISC1, MISC-CRB) is refused, as is a run whose Substitute solves could draw from one: pass catalog=. Gotcha: require_free_stop defaults True, so this REFUSES a "
        "glass-vertex stop with no optimizer opened — run normalize_stop first (or pass "
        "auto_normalize). Also REFUSES (optimize_negative_weight) a merit "
        "carrying a NEGATIVE weight, with nothing opened: the sign has been "
        "measured to leave a run reporting success while moving nothing — "
        "fix with edit_operand(number=N, weight=<positive>) or "
        "remove_operand(number=N). Persist the result with save_candidate. "
        "If a run is refused optimize_merit_uncomputable (merit 9e9 — a corner ray cannot "
        "trace at full pupil), the envelope's merit_row_diagnostics.suspects names the "
        "wide-field/high-pupil rows (config + Hx/Hy/Px/Py, corner-first). ESCAPE: edit the "
        "offending geometry, then set_vignetting(mode='from_rays') PER CONFIG, rebuild the "
        "merit (build_merit — GQ operands re-evaluate against the new vignetting), re-add "
        "any custom operand suite (serialize_merit -> apply_merit_recipe append), and re-run. "
        "recover_thin (default false): when a per-config THIC has collapsed to <=0, opt in to "
        "nudge it to 0.001 so the optimizer can open — ONLY effective when PAIRED with a heavy "
        "per-config floor (build_merit(span_configs=true)) + the THIC as an optimizer DOF "
        "(set_config_variable); otherwise the gap re-collapses. Default refuses (fail-closed, "
        "optimize_per_config_thin). "
        "grin_dn_max (optional, > 0): a GRIN (gradient-index) design's post-run index audit "
        "reports grin_dn_exceeds_envelope_warning when the sampled index Δn on a GRIN surface "
        "exceeds this cap. The floored path (build_merit(grin_dn_max=Δ)) needs NO param here — "
        "its per-point box is audited automatically (grin_index_box_violated_warning); pass "
        "grin_dn_max at optimize only for the no-floor spread check. n<1 is always flagged. "
        "WORKFLOW, the part no other door can tell you because you are already here. "
        "PREFLIGHT before you run: set variables (set_variable) plus a merit function, "
        "then dry_run to confirm readiness WITHOUT opening the optimizer. Before you "
        "optimize, save_snapshot (or save_candidate) the START form -- the per-pass "
        "files this tool captures are not that, so the start form is yours to keep. "
        "After each accepted optimize, save_candidate the result; once you have a "
        "keeper, promote_best it. "
        "merit_scalar_multi_config:true says the scalar merit is an RMS over MORE THAN "
        "ONE configuration, so it dilutes one broken config across all operands and a "
        "low merit can hide a bad position -- read PER-CONFIG performance with the "
        "config=\"all\" graders (get_first_order, analyze_strehl, analyze_wavefront, "
        "check_clearance) rather than accepting the scalar as proof. "
        "advisories is always present ([] when none): each advisory finding that fired (edge, GRIN and "
        "merit_reality_divergence keys) as {key, summary}; warning does not carry them. "
        "WALK IN a demanding spec (the optimize-loop skill, 'Walk in a hard target'): easier spec first, then "
        "move the hard spec in by re-weighting, with every stated field and every authored geometric bound kept "
        "at non-zero weight; per-field polychromatic RWCE rows drive (ring 6, wave 0) and STRH never drives and "
        "no STRH row is present during a walk-in optimize (Strehl is read from a weight-0 row removed before the "
        "run); each call bounded by cycles x max_passes sized from wall_time_s; a stage review at every stage; a "
        "stage that cannot be reached is the reported limit -- never a jump to the full target. "
        "See dry_run, normalize_stop, build_merit, save_candidate."
    ),
)

TOOL_SPECS = (DRY_RUN_SPEC, OPTIMIZE_SPEC)
