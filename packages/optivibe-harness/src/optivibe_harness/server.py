"""server.py — the dispatch core (NO mcp import).

``Dispatcher`` is the backend-agnostic request router: it validates the tool name
+ required-parameter PRESENCE, serializes the call onto the session's single
``_lock`` (single-seat: one engine, requests must not race), wraps the
handler in the ``logger.record_call`` audit seam, and ALWAYS returns a uniform
envelope — it NEVER raises out to the caller.

Exception classification on a handler failure:
- a raised ``HarnessError`` (incl. ``SessionClosedError`` a handler hits on a
  closed engine) -> its ``error_family``;
- a raised .NET exception -> ``map_dotnet_exception`` (RemotingException ->
  ``session_closed``; other ``System.*`` -> ``session``);
- a Python builtin (``builtins.AttributeError`` / ``TypeError`` — we drove
  pythonnet wrong) -> ``error_family="internal"``.

``mcp`` is NOT imported here (it is not in the env). The MCP adapter lives
in ``server_mcp.py`` and imports ``mcp`` lazily.

Live ZOS-API integration: the dispatch path is exercised by the live test
(real ``get_system_info``); unit-tested here against a fake session/handler.
"""
import difflib
import importlib
import math
import sys
import threading
from dataclasses import dataclass, field
from typing import Callable, Dict, Tuple

from . import _io
from .errors import (
    PARTIAL_STATE_ATTR,
    HarnessError,
    SessionChannelDeadError,
    SessionToolsSlotWedgedError,
    ToolParamError,
    UnknownToolError,
    map_dotnet_exception,
)
from .session import (
    CHANNEL_DEAD,
    CHANNEL_DEAD_CANNOT_NAME_MESSAGE,
    TOOLS_SLOT_WEDGED_CANNOT_NAME_MESSAGE,
)


def _channel_dead_refusal_text(session):
    """Best-effort refusal prose. NEVER raises; ALWAYS returns a non-empty str.

    Building the message is the gate's SECOND fallible callable,
    and it runs AFTER the observation. It must therefore NOT be able to turn an
    observed DEAD into a served call. Any failure — a missing attribute, a
    throwing descriptor, a throwing call, or a non-str / blank return — falls back
    to the module-level ``CHANNEL_DEAD_CANNOT_NAME_MESSAGE`` constant, which
    names the same remedy and touches ``session`` not at all.

    That constant is the honest text for this path: its "(it was not set, or could
    not be read)" clause is exactly the situation — the folder could not be read.

    Reusing it also keeps ALL refusal prose at module scope in ``session.py``, read
    by exactly TWO named functions. ``ZemaxSession.channel_dead_message`` COMPOSES
    the served message out of those constants. ``_channel_dead_refusal_text`` — this
    function — SELECTS the constant fallback when that composition cannot be used.
    It assembles no prose of its own; it chooses between two finished texts. Those
    two names are the whole surface of the human wording review, which is what
    keeps that review a bounded read rather than a package-wide hunt.

    The check that holds that set at two is
    ``test_refusal_prose_has_exactly_one_builder``: it asserts over the AST that no
    refusal-prose LITERAL sits inside any function, and that the package-wide set of
    functions loading a refusal-prose constant BY ITS BARE NAME is exactly those two
    names. Its name predates the second reader and is now stale — the set the check
    enumerates is two, not one. That regression lives in the development suite and is
    not shipped with this package.

    That check is a tripwire, not a proof. It collects unqualified name loads, so a
    third reader reaching a constant through an attribute
    (``session.CHANNEL_DEAD_CANNOT_NAME_MESSAGE``) or through an aliased import does
    not redden it, and such a reader adds no marker-bearing literal for the other
    half to catch either. The pair is held at two by the review, not by the AST.
    """
    try:
        text = session.channel_dead_message()
        if isinstance(text, str) and text.strip():
            return text
    except BaseException as exc:  # noqa: BLE001 — a failed build must never serve
        # ... but an ABORT still keeps travelling. Widening this catch without
        # this re-raise silently cancelled the house convention: the abort was
        # absorbed here, before ``_channel_gate``'s own handler ever saw it
        # (two correct fixes from one round cancelling
        # each other).
        if not isinstance(exc, Exception):
            raise
    return CHANNEL_DEAD_CANNOT_NAME_MESSAGE


def _dead_recorded(session):
    """True iff a DEAD observation is ON RECORD for this session. NEVER raises.

    The arbiter for BOTH of the gate's exits. It must answer "is a DEAD
    observation on record?" — NOT "can I read the public property, and is it
    True?". Those become different questions the moment the property is
    unreadable, and the whole design rests on this one being the durable answer,
    so it consults the RECORDED FIELD as well as the property.

    ===================================================================
    ABSENT IS NOT THE SAME AS UNREADABLE. This is the principle; check
    future edits against it rather than against a list of cases:

        ABSENT      -> "not applicable"  -> False (PROCEED)
        UNREADABLE  -> "unknown"         -> True  (REFUSE)

    ===================================================================

    A bare session double has no channel surface at all: nothing was ever
    observed, so nothing is on record, and it must dispatch exactly as before —
    that is the 208-site guarantee and it is preserved by the ABSENT arm.

    A member that is PRESENT but whose read THREW is a different situation: we
    cannot rule out that an observation WAS recorded, and serving a call on a
    possibly-dead channel is the failure this whole gate exists to prevent. So
    that arm fails CLOSED. An earlier revision collapsed both into ``False``,
    which — as one review put it — "converts failure into permission to serve".
    """
    unreadable = False

    # Both catches below RE-RAISE a non-``Exception``: this function is on an
    # abort's TRAVEL PATH (it reads live session state), so it obeys the same rule
    # as the four other widened catches. Without it the "PROPAGATES —
    # UNCONDITIONALLY" rule three paragraphs down in ``_channel_gate`` was false:
    # a property raising ``KeyboardInterrupt`` on the arbiter re-read produced a
    # refusal instead. Contrast ``_safe_error_text``, which
    # renders a string for an ALREADY-caught exception and therefore must not.
    def _abort_or_unknown(exc):
        if not isinstance(exc, Exception):
            raise exc
        return True  # PRESENT but threw -> unknown

    # 1. The public property, if it is readable and affirmative.
    try:
        if session.channel_dead is True:
            return True
    except AttributeError:
        pass  # ABSENT -> not applicable; the field below decides
    except BaseException as exc:  # noqa: BLE001
        unreadable = _abort_or_unknown(exc)

    # 2. The RECORDED FIELD — durable even when the property was shadowed,
    #    deleted or made unreadable after the latch landed.
    try:
        if getattr(session, "_channel_dead", False) is True:
            return True
    except BaseException as exc:  # noqa: BLE001
        unreadable = _abort_or_unknown(exc)

    return unreadable


def _channel_gate(session):
    """Return a ``SessionChannelDeadError`` to RAISE, or ``None`` to proceed.

    Never raises an ordinary ``Exception``. A non-``Exception`` abort
    (``KeyboardInterrupt``, ``SystemExit``, ``GeneratorExit``, a bare
    ``BaseException``) PROPAGATES — UNCONDITIONALLY, exactly as the table below
    says, with no qualifier. An earlier revision of this sentence added "when
    nothing has been established", contradicting the table 45 lines down on the
    one cell three separate fixes had already got wrong; a reader who stopped at
    the summary got the opposite rule.

    Two reads, in order:

      1. ``session.channel_dead is True``                   -> refuse (free flag read)
      2. ``session.is_open`` and ``observe_channel()`` DEAD -> refuse

    Step 2 does NOT run when the session is not open: a never-opened session must
    reach the handler and raise ``SessionClosedError`` exactly as today, and must
    not pay a probe it cannot answer. Step 2 also does not run once step 1 is True
    — a latched session refuses on a free flag read, engine untouched.

    ===================================================================
    THE INVARIANT, AS A PROPERTY. Check every future edit against THIS
    sentence, not against the control flow that currently implements it:

        A CALL IS SERVED ONLY IF NO DEAD OBSERVATION HAS BEEN RECORDED AT
        ANY POINT DURING THIS GATE INVOCATION.

    ===================================================================

    This is written as a property because the same defect was introduced **FIVE
    times by five different well-intentioned fixes**, each one patching the branch
    the latest finding named:

      1. the first spec fold            -> a consistency review finding
      2. the second spec fold           -> the sibling check's amendment
      3. that amendment's own fix       -> an external review finding
      4. round 2's ``_dead_recorded``   -> a later external review (the EXCEPTION
                                           arm's ``except BaseException: return
                                           False`` fails OPEN)
      5. the same round's normal arm    -> the internal review (that arm
                                           was never routed through the arbiter at
                                           all)

    (Counted in review, which found the earlier "THREE times" in this
    docstring undercounted by 40%. A warning about a dangerous locus that
    understates the danger is the exact defect class this cycle exists to close,
    so the number is stated with its instances rather than asserted.)

    Every one of them reasoned about WHEN an exception happened. That reasoning
    cannot work: **deciding "before or after" from control flow is impossible
    precisely because a throw is what destroys control flow.** Worse, the gate was
    deciding from TWO facts — what ``observe_channel`` returned, and whether DEAD
    was recorded — that ONE call both produces and records; any throw between the
    latch and the return splits them, and no ``except`` clause can know which side
    of that split it is on. ``except Exception:  # PRE-observation`` is a claim
    about causality made by a construct that cannot observe causality.

    A ``ZemaxSession`` subclass can call ``super().observe_channel()``, latch DEAD,
    and then raise — and any scheme that infers phase from "did the call return
    normally" will label that post-observation event PRE-observation and serve the
    call. So can one that latches and then returns ``ALIVE`` (instance 5), which is
    why BOTH arms consult the arbiter and neither trusts the returned verdict alone.

    So the FLAG arbitrates, not the control flow. On the exception path we do not
    ask when the throw happened; we ask the durable question ``_dead_recorded()``:
    *is a DEAD observation on record?* If yes, refuse — whatever threw, and
    whenever. If no, nothing is established, so proceed (or, for a deliberate
    abort, propagate).

    THE TABLE, stated exhaustively so no cell is left to inference:

    | throw class          | DEAD recorded | outcome                            |
    |----------------------|---------------|------------------------------------|
    | ``Exception``        | no            | PROCEED  (the 208-site guarantee)  |
    | ``Exception``        | YES           | REFUSE   (closed)                  |
    | KI / ``SystemExit``  | EITHER        | PROPAGATE                          |

    **THIS GATE NEVER TURNS AN ABORT INTO A REFUSAL.** That is a project-wide
    convention, asserted in these same files ("``except Exception`` (not
    ``BaseException``) so KI/SystemExit propagate — a deliberate abort is never
    swallowed into a misroute"), and it wins over any local reasoning here. An
    earlier revision made the recorded-DEAD cell REFUSE, because the outcome would
    have been a refusal anyway and it kept the error family. That was overruled,
    and rightly: a table with ONE cell contradicting the house rule is precisely
    the subtlety a later reader gets wrong.

    WHAT HAPPENS TO THE ABORT AFTERWARDS, stated accurately because an earlier
    version of this paragraph overclaimed it. It said a
    Ctrl-C here "must get their abort honoured" — but at the only production
    consumer it is NOT: ``Dispatcher.dispatch``'s ``except BaseException`` (which
    is pre-existing and not introduced by this cycle) catches the propagated abort
    and returns an ``ok:false`` envelope, so the interrupt does not reach the
    caller. What this gate guarantees is narrower and is all it can guarantee:
    **the abort is not converted into a REFUSAL here**, and it keeps travelling
    for whatever is above to decide.

    THE COST at that boundary, stated because it is real and must not be silent:
    the ``engine_channel_dead`` family and its remedy text are FORFEITED for that
    one call — dispatch envelopes it as ``internal`` instead. The handler still
    never runs, the session stays latched, and the very next call reports the
    proper family on a free flag read.

    The other half of the invariant lives inside ``observe_channel``: a failed
    LATCH WRITE likewise does not change the verdict.
    """
    try:
        dead = bool(
            session.channel_dead is True
            or (session.is_open and session.observe_channel() == CHANNEL_DEAD)
        )
        # The truth test lives INSIDE the guard: a verdict whose ``__bool__``
        # raises is a PRE-observation fault that must PROCEED, and evaluating it
        # outside made the gate itself raise.
        #
        # BOTH EXITS CONSULT THE ARBITER. Deciding on the RETURNED VERDICT alone
        # was the fourth occurrence of this defect: an observation can complete,
        # RECORD the latch, and then return something that is not DEAD (a wrapper
        # that normalises or re-labels the verdict). The property says "at any
        # point during this gate invocation", so the durable question is asked
        # here too — not only on the throwing path.
        if not dead and not _dead_recorded(session):
            return None
    except BaseException as exc:  # noqa: BLE001 — the table above decides
        # ORDER IS LOAD-BEARING: the abort test comes FIRST, so a deliberate abort
        # propagates whether or not a DEAD observation is on record. Swapping these
        # two blocks converts a Ctrl-C into a return value on a latched session.
        if not isinstance(exc, Exception):
            raise
        if _dead_recorded(session):
            return SessionChannelDeadError(_channel_dead_refusal_text(session))
        return None
    # A DEAD observation completed and returned normally.
    return SessionChannelDeadError(_channel_dead_refusal_text(session))


# =========================================================================== #
# The TOOL-SLOT gate (GATE A2).
# =========================================================================== #
#: The 13 modules holding the 16 ``Tools.Open*`` / ``Tools.Layouts.Open*`` call sites (14 + 's two 3-D exporters)
#: (grep + AST; FROZEN -- a census test pins this
#: set by EQUALITY and the site count at 14, so a fifteenth opener reddens and a human
#: re-derives the refuse set below).
_TOOLS_SLOT_MODULES = frozenset({
    "analysis_raytrace",      # OpenBatchRayTrace
    "_beam_reach",            # OpenBatchRayTrace
    "_layout_rays",           # OpenBatchRayTrace
    "asphere_surface",        # OpenLocalOptimization (the opt.Variables proof)
    "cb_surface",             # OpenLocalOptimization
    "grin_surface",           # OpenLocalOptimization
    "mce_config",             # OpenLocalOptimization
    "variable_lifecycle",     # OpenLocalOptimization
    "_optimize_common",       # OpenLocalOptimization + OpenHammerOptimization
    "scale_lens",             # OpenScale
    "_tolerance_common",      # OpenTolerancing
    # OpenQuickFocus in ``_quickfocus_poly``: reached by NO shipped tool (every
    # ``with_best_focus`` caller passes poly=False and an integer wave) -- counted
    # because the site exists; see _TOOLS_SLOT_IMPORT_ONLY.
    "_measurement_common",
    "_layout_native",         # Layouts.OpenCrossSectionExport (via a local alias)
})

#: REFUSED at dispatch while the session's tool-slot latch is set -- 26 names: the 22 (the earlier 19:
#: +``vary``, +``get_first_order``,
#: +``analyze_strehl``, +``analyze_wavefront``, -``clear_all_variables``) PLUS the
#: MEASURED delta of the second sink class -- ``apply_lens_spec``, ``load_design``,
#: ``save_candidate``, ``save_snapshot``: tools that reach an engine FILE call
#: (``SaveAs`` / ``LoadFile`` / ``New``), which on a wedged engine BLOCKS or kills it
#: (captures/probe_wedged_save*.json). Derived by the module-resolved TRANSITIVE reach
#: census (every hop opened at its line) and kept true by
#: a census test, which re-walks the call graph over BOTH sink
#: classes and asserts reach(manifest) == TOOLS_SLOT_TOOLS | _TOOLS_SLOT_DEGRADERS by
#: EQUALITY.
#: A NAME set, not a ToolSpec field (the IDENTITY_PRESERVING_TOOLS precedent). The gate
#: cannot see params, so ``set_zoom`` (slot only in array mode), ``set_vignetting`` (slot
#: only with ``config`` / taper) and ``fold_beam`` (slot only with restore_axis=False, the
#: default) are refused in EVERY mode while wedged -- owner-RULED accepted.
TOOLS_SLOT_TOOLS = frozenset({
    "analyze_strehl", "analyze_wavefront", "fold_beam", "get_first_order", "get_spot",
    "list_variables", "optimize", "place_element", "ramp_aperture", "render_mtf_vs_field",
    "render_ray_fan", "scale_lens", "set_asphere_variable", "set_cb_variable", "set_config_variable",
    "set_grin_variable", "set_vignetting", "set_zoom", "tolerance", "trace_rays", "vary",
    "verify_beam_path", "verify_collimation", "trial_glass_swaps", "thermal",
    # The file-hazard delta (reach SaveAs / LoadFile, none reaches an opener)
    "apply_lens_spec", "load_design", "save_candidate", "save_snapshot",
})

#: NOT refused: the slot use is AUXILIARY and the handler DISCLOSES instead.
#: ``render_layout`` skips the native export AND the ray read on a latched session
#: (geometry-only, flagged). It reaches no file-hazard sink (census C5).
#: ``check_clearance`` and
#: ``promote_best`` are ALSO degraders -- on a FOLD they open the batch ray trace; on a latched session
#: ``check_clearance`` opens nothing and reports every fold pair ``not_measured`` (``ray_trace_unavailable``,
#: or the pair's own earlier reason where it stopped before the trace, e.g. an unreadable bounding row),
#: so the keeper gate refuses (fail closed). Unfolded calls open nothing and are unchanged.
#: ``get_mtf`` is a degrader too: its collimated-output check traces rays, so on a latched session it skips
#: the check and flags that it was not run; the MTF answer itself is never refused.
_TOOLS_SLOT_DEGRADERS = frozenset({"render_layout", "check_clearance", "promote_best", "get_mtf"})

#: The THIRD partition set: tools whose handler module's import
#: closure reaches a slot module but whose handler reaches NO opener on any call path.
#: At HEAD every manifest tool's closure reaches a slot module (module granularity is an
#: over-approximation), so this is the census's 66 NO-REACH tools
#: less the three file-hazard tools it held (63), each with its one-line reason.
#: C3 fails CLOSED on a tool in none of the three sets; C5's static reach walker proves
#: none of these reaches an opener OR a file-hazard sink.
_TOOLS_SLOT_IMPORT_ONLY = {
    name: reason
    for reason, names in (
        ("analysis_measure: only get_first_order / analyze_strehl / analyze_wavefront call "
         "_is_collimated_output; this handler reaches no opener",
         ("analyze_aspheric_profile", "analyze_axial_color", "analyze_distortion",
          "analyze_grin_profile", "analyze_lateral_color",
          "analyze_relative_illumination")),
        ("a read / analysis handler with no call path to an opener",
         ("capture_graphic", "describe_configurations", "describe_surfaces",
          "explain_glass_swaps",
          "get_operand", "get_system_info", "list_catalogs",
          "list_glass_catalog", "read_lens_spec", "read_surface", "surface_count",
          "verify_zoom")),

        ("writes a finding row only; never touches session.system",
         ("record_findings",)),
        ("a pure read of the design through an already-open session: it reaches no "
         "Open* member and no file-hazard sink (census C5)",
         ("render_field_curvature_distortion",)),
        ("delegates to _optimize_common._clear_all_variables_core (inventory + "
         "MakeSolveFixed); no opener",
         ("clear_all_variables",)),
        ("opens NOTHING: _preflight is a read", ("dry_run",)),
        ("closes the session's own engine; it opens nothing and touches no tools slot",
         ("release_engine",)),
        ("optimize_variable imports _optimize_common for _count_variables only",
         ("clear_variable", "set_variable")),
        ("merit authoring touches the MFE only; _optimize_common._render (:3080) is a "
         "local string formatter, not analysis_mtf_field._render",
         ("add_math_constraint", "add_operand", "apply_merit_recipe", "build_merit",
          "clear_merit", "dump_merit_function", "edit_operand", "load_merit",
          "remove_operand", "save_merit", "serialize_merit")),
        ("an LDE / system-data mutator with no call path to an opener",
         ("clear_solve", "freeze_semidiameters", "insert_surface",
          "load_catalog", "normalize_stop", "remove_surface", "set_aperture",
          "set_field", "set_ray_aiming", "set_solve", "set_stop_surface",
          "set_surface", "set_surface_aperture", "set_wavelength", "substitute_glass")),
        ("a surface-type author; only its *_variable / fold_beam sibling opens a member",
         ("add_coordinate_break", "add_return_cb", "set_asphere",
          "set_diffraction_grating", "set_grin", "set_mirror")),
        ("MCE: only set_config_variable opens LocalOptimization",
         ("add_configuration", "remove_configuration", "reset_to_single_config",
          "set_config_operand", "set_config_value", "set_current_configuration")),
    )
    for name in names
}


def _tools_slot_refusal_text(session):
    """``_channel_dead_refusal_text``'s clone. NEVER raises an ordinary ``Exception``;
    ALWAYS returns a non-empty str.

    Composition is ``ZemaxSession.tools_slot_wedged_message``'s job; this function
    SELECTS the module constant ``TOOLS_SLOT_WEDGED_CANNOT_NAME_MESSAGE`` when that
    composition cannot be used (absent method, a throw, a non-str / blank return). It
    assembles no prose of its own. An abort (a non-``Exception``) keeps travelling.
    """
    try:
        text = session.tools_slot_wedged_message()
        if isinstance(text, str) and text.strip():
            return text
    except BaseException as exc:  # noqa: BLE001 — a failed build must never serve
        if not isinstance(exc, Exception):
            raise
    return TOOLS_SLOT_WEDGED_CANNOT_NAME_MESSAGE


def _wedge_recorded(session):
    """True iff a WEDGED tool-slot observation is ON RECORD. ``_dead_recorded``'s twin.

        ABSENT      -> "not applicable" -> False (PROCEED -- the bare-double guarantee)
        UNREADABLE  -> "unknown"        -> True  (REFUSE)

    Consults the public property AND the recorded field; a non-``Exception`` raised by
    either read RE-RAISES (the abort-travel rule).
    """
    unreadable = False

    def _abort_or_unknown(exc):
        if not isinstance(exc, Exception):
            raise exc
        return True  # PRESENT but threw -> unknown

    try:
        if session.tools_slot_wedged is True:
            return True
    except AttributeError:
        pass  # ABSENT -> not applicable; the field below decides
    except BaseException as exc:  # noqa: BLE001
        unreadable = _abort_or_unknown(exc)

    try:
        if getattr(session, "_tools_slot_wedged", False) is True:
            return True
    except BaseException as exc:  # noqa: BLE001
        unreadable = _abort_or_unknown(exc)

    return unreadable


def _tools_slot_gate(session, tool_name):
    """Return a ``SessionToolsSlotWedgedError`` to RAISE, or ``None`` to proceed.

    Refuses iff ``tool_name`` is in ``TOOLS_SLOT_TOOLS`` AND a wedged observation is on
    record (``_wedge_recorded``). Never touches the engine. A name OUTSIDE the set is
    never refused, whatever the latch reads. An abort from the arbiter propagates.
    """
    try:
        if tool_name not in TOOLS_SLOT_TOOLS:
            return None
    except Exception:  # noqa: BLE001 — an unhashable name cannot be a slot tool
        return None
    if _wedge_recorded(session):
        return SessionToolsSlotWedgedError(_tools_slot_refusal_text(session))
    return None


def _safe_error_text(exc) -> str:
    """Build a ``"{Type}: {message}"`` error string that NEVER raises.

    The never-raise envelope formerly used an f-string that invoked ``str(exc)``;
    a handler exception whose ``__str__`` itself raises (a custom Python exception,
    or a bridged .NET type with a broken ``ToString()``) would make the envelope
    construction raise INSIDE the ``except`` and escape ``dispatch()``. Here the
    type name is read defensively and the message is extracted via a guarded
    ``str(exc)`` -> ``safe_repr`` -> bare-type-name fallback chain.

    THE GUARDS CATCH ``BaseException``, not ``Exception``.
    ``dispatch`` catches ``BaseException``, so widening its net was pointless while
    the FORMATTER it calls inside that net caught only ``Exception``: a custom
    ``BaseException`` whose ``__str__`` raises ``KeyboardInterrupt`` escaped
    ``dispatch`` entirely — measured, and it defeats the never-raise envelope that
    every consumer relies on. This function does no work anyone would want to
    interrupt; it renders a string for an exception that has ALREADY been caught.
    """
    try:
        type_name = type(exc).__name__
    except BaseException:  # noqa: BLE001 — even type(exc).__name__ must not escape
        type_name = "?"

    message = None
    try:
        message = str(exc)
    except BaseException:  # noqa: BLE001 — exc.__str__ raised; try a guarded repr
        try:
            message = _io.safe_repr(exc)
        except BaseException:  # noqa: BLE001 — give up on the message, keep the type
            message = None

    # GUARD THE CONSUMPTION, NOT ONLY THE PRODUCTION — the exact sibling of the
    # earlier fix above. The
    # reads were widened to BaseException, but the f-string that CONSUMES their
    # output was not: a ``type(exc).__name__`` supplied by a hostile metaclass
    # READS fine and then raises when FORMATTED, which escaped ``dispatch`` and
    # defeated the never-raise envelope every consumer depends on.
    try:
        if message is None:
            return f"{type_name}: <unprintable exception message>"
        return f"{type_name}: {message}"
    except BaseException:  # noqa: BLE001 — deliberately NOT re-raised; see below
        # This function is the LAST step of an envelope for an exception that has
        # ALREADY been caught by ``dispatch``. It is not on an abort's travel path
        # — the abort was absorbed by dispatch's own ``except BaseException``
        # before this ran — so re-raising here would defeat the never-raise
        # envelope without honouring anything. That is why this one catch does not
        # carry the re-raise the others do.
        return "?: <unprintable exception>"


@dataclass(frozen=True)
class ToolSpec:
    """A dispatchable tool: its name, handler, required params, and description."""

    name: str
    handler: Callable
    required_params: Tuple[str, ...] = field(default_factory=tuple)
    description: str = ""
    # Per-param JSON-Schema type map: EVERY param the handler reads
    # (required AND optional) -> its JSON type token (number/integer/string/
    # boolean/array/object). OPTIONAL by default (empty) so existing/reference
    # specs without it still load; the MCP adapter emits a typed inputSchema from
    # it (and falls back to the legacy all-string schema when it is empty).
    param_types: Dict[str, str] = field(default_factory=dict)


# Tool modules exposing a single module-level ``TOOL_SPEC``.
_SINGLE_SPEC_MODULES = (
    "optivibe_harness.tools.get_system_info",
    "optivibe_harness.tools.save_snapshot",
    # The adaptive aperture ramp (ramp_aperture).
    "optivibe_harness.tools.aperture_ramp",
    # Geometric scale (scale_lens).
    "optivibe_harness.tools.scale_lens",
    # Glass matching: the per-element colour / Petzval table (explain_glass_swaps).
    "optivibe_harness.tools.glass_explain",
    # glass-matching A1: the swap-optimise-measure-restore trial (trial_glass_swaps).
    "optivibe_harness.tools.glass_trial",
    # Hand the single OpticStudio seat back (release_engine).
    "optivibe_harness.tools.engine_release",
    # TH1: the loaded lens over a temperature range, read on a copy (thermal).
    "optivibe_harness.tools.thermal",
)
# Tool modules exposing a ``TOOL_SPECS`` tuple of several ToolSpecs (lens tier
# + analysis tier).
_MULTI_SPEC_MODULES = (
    "optivibe_harness.tools.lens_surface",
    "optivibe_harness.tools.lens_system",
    # Vignetting-factor authoring (set_vignetting).
    "optivibe_harness.tools.lens_vignetting",
    # Ray-aiming mode authoring (set_ray_aiming).
    "optivibe_harness.tools.ray_aiming",
    "optivibe_harness.tools.lens_glass",
    "optivibe_harness.tools.lens_spec",
    # The structural normalizer (the dummy-stop convention).
    "optivibe_harness.tools.lens_normalize",
    # Coordinate-break primitive floor (add_coordinate_break /
    # set_cb_variable / add_return_cb).
    "optivibe_harness.tools.cb_surface",
    # Reflective core (set_mirror / fold_beam).
    "optivibe_harness.tools.reflective",
    # Surface-aperture / obstruction primitive (set_surface_aperture).
    "optivibe_harness.tools.aperture_surface",
    # Even-asphere authoring (set_asphere / set_asphere_variable).
    "optivibe_harness.tools.asphere_surface",
    # GRIN authoring primitives (set_grin / set_grin_variable).
    "optivibe_harness.tools.grin_surface",
    # Surface-solve authoring door (set_solve / clear_solve).
    "optivibe_harness.tools.surface_solve",
    # MCE multi-configuration primitive (add_configuration / set_config_operand
    # / set_config_value / set_config_variable / set_current_configuration /
    # describe_configurations).
    "optivibe_harness.tools.mce_config",
    # Multi-config reset (remove_configuration / reset_to_single_config).
    "optivibe_harness.tools.mce_reset",
    # Zoom/focus/conjugate/array composer (set_zoom).
    "optivibe_harness.tools.zoom_compose",
    # Zoom-ergonomics finalize helpers (freeze_semidiameters / verify_zoom).
    "optivibe_harness.tools.freeze_semi",
    # Geometry-readouts cycle: the manufacturability / detector-clearance audit.
    "optivibe_harness.tools.clearance",          # check_clearance
    # The rays-reach-the-optics falsifier.
    "optivibe_harness.tools.beam_verify",       # verify_beam_path
    # The perturb-and-return element composer.
    "optivibe_harness.tools.place_element",      # place_element
    # Afocal/collimation analysis: the collimation residual grader.
    "optivibe_harness.tools.collimation_verify",  # verify_collimation
    # Analysis (results-extraction) tier.
    "optivibe_harness.tools.analysis_mtf",
    "optivibe_harness.tools.analysis_spot",
    "optivibe_harness.tools.analysis_raytrace",
    "optivibe_harness.tools.analysis_operand",
    "optivibe_harness.tools.analysis_graphic",
    # First-class measurement/analysis tier (first-order / strehl /
    # wavefront / axial-color).
    "optivibe_harness.tools.analysis_measure",
    # Optimize (the capstone closed-loop) tier.
    "optivibe_harness.tools.optimize_variable",
    # Variable-lifecycle (list_variables / clear_all_variables).
    "optivibe_harness.tools.variable_lifecycle",
    "optivibe_harness.tools.optimize_merit",
    # Merit-builder SAVING layer: native save/load + clear/remove (+ recipe tools).
    "optivibe_harness.tools.optimize_merit_io",
    # Merit-builder MATH cycle: the intent->math composer (add_math_constraint).
    "optivibe_harness.tools.merit_math",
    "optivibe_harness.tools.optimize_run",
    # Tolerancing (sensitivity / monte_carlo).
    "optivibe_harness.tools.tolerance_run",
    # load_design (the empty-report recovery enabler).
    "optivibe_harness.tools.load_design",
    # Project-workspace + element-grounding cycle (describe / render / workspace).
    "optivibe_harness.tools.lens_describe",      # describe_surfaces
    "optivibe_harness.tools.layout_render",      # render_layout
    "optivibe_harness.tools.workspace",          # save_candidate, promote_best
    # Vision<->design contract Phase 2 the contract: the finding RECORDING door
    # (record_findings). A module of its own rather than a third handler in
    # workspace.py, which carries an open size size escalation; the IO half it drives
    # is workspace's, imported and not copied.
    "optivibe_harness.tools.finding_record",     # record_findings
    "optivibe_harness.tools.analysis_mtf_field",  # render_mtf_vs_field
    "optivibe_harness.tools.analysis_ray_fan",    # render_ray_fan
    "optivibe_harness.tools.analysis_field_curv",  # render_field_curvature_distortion
)


# Tools that validate their own keys (get_operand folds key case): the generic
# unknown-key check in Dispatcher.dispatch skips them.
_OWN_KEY_CHECK_TOOLS = frozenset({"get_operand"})


def load_manifest():
    """Build the default tool manifest via importlib (avoids an import cycle).

    Imports each tool module and collects its ``TOOL_SPEC`` (single) or
    ``TOOL_SPECS`` (tuple), returning ``{name: ToolSpec}``. importlib (not a
    top-level import) keeps the dispatch core free of tool-module import-time
    coupling. THE one substrate change this cycle is extending these module
    lists to register the lens tools.
    """
    manifest = {}
    for mod_name in _SINGLE_SPEC_MODULES:
        module = importlib.import_module(mod_name)
        spec = module.TOOL_SPEC
        manifest[spec.name] = spec
    for mod_name in _MULTI_SPEC_MODULES:
        module = importlib.import_module(mod_name)
        for spec in module.TOOL_SPECS:
            manifest[spec.name] = spec
    return manifest



# =========================================================================== #
# Tier-1 (the oracle gap): the design-identity ALLOW-LIST.
# =========================================================================== #
#: The tools a length budget SURVIVES.
#:
#: **THE CLASSIFICATION PRINCIPLE.** A tool is listed ONLY if a centre-thickness budget
#: declared BEFORE the call still means the same thing AFTER it: the call may move
#: VALUES within the design's lineage, but it may not replace the design, its topology,
#: its configuration structure, or its unit scale.
#:
#: **THE DIRECTION IS LOAD-BEARING, AND IT IS AN ALLOW-LIST ON PURPOSE.**
#: ``Dispatcher.dispatch`` bumps ``session.design_epoch`` for every tool name NOT in
#: here, which retires any declared budget. So:
#:
#:   * a tool ACCIDENTALLY OMITTED (including every tool a future cycle adds) causes a
#:     spurious bump -> the budget honestly evaporates -> ``NO_ORACLE`` and a visibly
#:     missing basis. An annoyance. Never a verdict.
#:   * only an AFFIRMATIVE MIS-LISTING -- somebody adding a design-replacing tool to
#:     this frozenset -- can fail open, and that is one reviewed constant with mutation
#:     coverage, not an open-ended sync obligation against the manifest.
#:
#: A deny-list would invert exactly that, which is why the earlier "enumerate the
#: design-identity-changing tools" design was rejected: its staleness failed OPEN.
#:
#: NOT LISTED, and each for a stated reason (recorded here so the omissions are
#: reviewable rather than merely absent):
#:   ``load_design`` (a different design), ``apply_lens_spec`` (rebuilds the
#:   prescription), ``insert_surface``/``remove_surface``/``place_element`` (topology),
#:   ``add_coordinate_break``/``add_return_cb``/``fold_beam``/``set_mirror`` (topology +
#:   a fold changes what a "length" along the axis even means),
#:   ``add_configuration``/``remove_configuration``/``reset_to_single_config``/
#:   ``set_zoom``/``set_config_operand`` (configuration STRUCTURE),
#:   ``scale_lens`` (the owner named it: a scaled design changes the meaning of every
#:   mm), ``normalize_stop``/``set_stop_surface`` (may relocate/insert a stop surface),
#:   ``ramp_aperture`` (perturbs across a SaveAs/LoadFile checkpoint; a failed restore
#:   is a different design), ``tolerance`` (perturbs through the Tolerance Data Editor),
#: and EVERY tool not present.
#: Cap on ``session.design_epoch_faults``. The list is DISCLOSURE, not a ledger:
#: the budget dies on the first fault, so the entries after that name which other
#: tools also could not bump -- useful, but never worth unbounded growth inside a
#: never-raise path on a persistently wedged session.
_MAX_EPOCH_FAULTS = 16

IDENTITY_PRESERVING_TOOLS = frozenset({
    # --- pure reads and analyses: they cannot change anything ---------------------
    "analyze_aspheric_profile", "analyze_axial_color", "analyze_distortion",
    "analyze_grin_profile", "analyze_lateral_color", "analyze_relative_illumination",
    "analyze_strehl", "analyze_wavefront", "capture_graphic", "check_clearance",
    "describe_configurations", "describe_surfaces", "dry_run", "dump_merit_function",
    "explain_glass_swaps",  # property reads + GetOperandValue + SELECTs on an in-memory DB
    "get_first_order", "get_mtf", "get_operand", "get_spot", "get_system_info",
    "list_catalogs", "list_glass_catalog", "list_variables", "read_lens_spec",
    "read_surface", "render_layout", "serialize_merit", "surface_count", "trace_rays",
    "verify_beam_path", "verify_collimation", "verify_zoom",
    # ``render_mtf_vs_field`` opens its OWN FFT MTF window and batch trace and writes
    # nothing to the design (design read-only) -- the get_mtf /
    # render_layout precedent.
    "render_mtf_vs_field",
    # ``render_ray_fan`` and ``render_field_curvature_distortion`` write nothing to the
    # design under the default (they only read; an explicit ``config`` evaluation is
    # restored afterwards and disclosed) -- the render_mtf_vs_field / get_mtf precedent.
    "render_ray_fan", "render_field_curvature_distortion",
    # --- workspace reads/saves: they publish the design, they do not change it ----
    "promote_best", "save_candidate", "save_merit", "save_snapshot",
    # ``record_findings`` appends a reviewer's finding row against an ALREADY-SAVED
    # candidate. Its own contract (``tools/finding_record.py``, the SEAT BEHAVIOUR
    # paragraph) is that it reads ``session.workspace_root`` / ``session.projects_root``
    # only and NEVER touches ``session.system`` -- it states it as "No read, no write,
    # no engine." So a centre-thickness budget declared before the call still means the
    # same thing after it, which is exactly the classification principle above, and
    # listing it is a true classification rather than the affirmative MIS-listing that
    # is this allow-list's only fail-open direction.
    #
    # It is LISTED rather than recorded as a stated omission because the omission is not
    # harmless here. The general argument above -- an omitted tool costs a spurious bump
    # and an honest ``NO_ORACLE`` -- holds only where nothing needs the budget at that
    # moment. This release's own review workflow records a finding and THEN asks the
    # ceiling to adjudicate it, so a bump would retire the ``build_merit``-declared
    # budget at precisely the call the headline feature depends on.
    "record_findings",
    # --- value / solve / variable mutators: same lineage, moved numbers -----------
    "clear_all_variables", "clear_solve", "clear_variable", "freeze_semidiameters",
    "load_catalog", "set_aperture", "set_asphere", "set_asphere_variable",
    "set_cb_variable", "set_config_value", "set_config_variable",
    "set_current_configuration", "set_diffraction_grating", "set_field", "set_grin",
    "set_grin_variable", "set_ray_aiming", "set_solve", "set_surface",
    "set_surface_aperture", "set_variable", "set_vignetting", "set_wavelength",
    "substitute_glass", "vary",
    # --- merit authoring: the MERIT is not the design -----------------------------
    # ``load_merit``/``clear_merit``/``apply_merit_recipe`` replace the ACTIVE merit,
    # which used to be an objection to carrying the budget. It is not one any more:
    # the claim was NARROWED to what the record actually is -- a budget DECLARED FOR
    # THIS DESIGN at ``build_merit`` -- so no artifact anywhere claims the active merit
    # carries it, and a merit swap cannot falsify a claim nobody makes.
    "add_math_constraint", "add_operand", "apply_merit_recipe", "build_merit",
    "clear_merit", "edit_operand", "load_merit", "optimize", "remove_operand",
})


class Dispatcher:
    """Routes a tool request to its handler under the session lock; never raises."""

    def __init__(self, session, manifest=None, call_warn_threshold_s=60.0):
        self._session = session
        self._manifest = manifest if manifest is not None else load_manifest()
        # Share the session's single lock so dispatch serializes against close()
        # and against other dispatches (single-seat engine).
        self._lock = session._lock
        self._logger = getattr(session, "_logger", None)
        # the hang-watchdog §4.1/§4.3: a slow-call WARN threshold (a breadcrumb, not
        # an alarm). Prefer the explicit kwarg; fall back to the session's shared
        # ``slow_call_threshold_s`` (set at boot) so open() and dispatch share ONE knob.
        if call_warn_threshold_s is None:
            call_warn_threshold_s = getattr(session, "slow_call_threshold_s", 60.0)
        # Clamp a pathological threshold so the
        # one-shot ``threading.Timer`` interval is ALWAYS numeric+finite+positive. A
        # direct ``Dispatcher(call_warn_threshold_s="bad")`` (or nan/inf/<=0) otherwise
        # crashes the Timer thread (TypeError in stdlib ``Timer.run``) — unreachable via
        # the env path (``_env_float``-clamped) but reachable via direct construction.
        # Mirrors the ``_run_with_watchdog`` clamp. L26: NEVER rejects a valid positive
        # finite threshold (e.g. 0.05 passes through verbatim); only pathological inputs
        # are floored to the 60.0 s default.
        if not (
            isinstance(call_warn_threshold_s, (int, float))
            and not isinstance(call_warn_threshold_s, bool)
            and math.isfinite(call_warn_threshold_s)
            and call_warn_threshold_s > 0
        ):
            call_warn_threshold_s = 60.0
        self._call_warn_threshold_s = call_warn_threshold_s

    def list_tools(self):
        """Return ``[{name, description, required_params}]`` for every tool."""
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "required_params": list(spec.required_params),
                "param_types": dict(spec.param_types),
            }
            for spec in self._manifest.values()
        ]

    def dispatch(self, tool_name, params):
        """Dispatch ``tool_name`` with ``params``; ALWAYS returns an envelope.

        Envelope (success AND failure):
        ``{ok, tool, result|None, error|None, error_family|None}``.

        Serializes on the session lock. Validates the tool exists and that every
        required param is PRESENT (presence-only, no type validation) and that no key
        falls outside a non-empty ``param_types``. Wraps the
        handler in ``logger.record_call`` when a logger is present. Maps any raised
        exception to a typed family. NEVER raises.
        """
        if not isinstance(params, dict):  # dispatch backstop: coerce any non-dict (L26)
            params = {}
        with self._lock:
            # Tier-1: THE EPOCH BUMP, at call ENTRY, BEFORE the handler and before the
            # unknown-tool / missing-param / dead-channel gates below. Placement is the
            # whole guarantee: ``load_design``'s ``LoadFile`` destroys the prior design
            # the moment it is called, so a bump conditioned on the handler RETURNING
            # would leave a budget armed after a load that threw halfway through. An
            # unknown tool name is also not in the allow-list and so bumps too -- which
            # is the fail-closed direction, and costs only a spurious NO_ORACLE.
            self._bump_design_epoch(tool_name)
            try:
                spec = self._manifest.get(tool_name)
                if spec is None:
                    raise UnknownToolError(f"unknown tool: {tool_name!r}")

                missing = [p for p in spec.required_params if p not in params]
                if missing:
                    raise ToolParamError(
                        f"missing required param(s) for {tool_name!r}: {missing}"
                    )

                # Refuse a key outside a NON-EMPTY param_types (no type check).
                if spec.param_types and tool_name not in _OWN_KEY_CHECK_TOOLS:
                    unknown = sorted((k for k in params if k not in spec.param_types), key=str)
                    if unknown:
                        accepted = sorted(spec.param_types)
                        named = []
                        for k in unknown:
                            near = difflib.get_close_matches(str(k), accepted, n=1)
                            named.append(repr(k) + (f" (did you mean {near[0]!r}?)" if near else ""))
                        raise ToolParamError(
                            f"unknown param(s) for {tool_name!r}: [{', '.join(named)}]; "
                            f"accepted: {accepted}"
                        )

                # GATE A: refuse an OBSERVED-dead channel BEFORE any
                # handler runs. Placed AFTER the unknown-tool / missing-param
                # raises so their behaviour is untouched, and inside the lock
                # dispatch already holds. The returned typed error is raised into
                # the existing ``except`` arm, which envelopes it with the right
                # family and message — zero envelope-building code here.
                gate = _channel_gate(self._session)
                if gate is not None:
                    raise gate

                # GATE A2: refuse a tool-slot tool on a session whose
                # slot was OBSERVED wedged -- AFTER GATE A (a dead channel is the wider
                # fault and wins) and BEFORE any handler, because 12 tools are
                # ``@_never_raise`` swallowers that would turn an in-handler refusal
                # into an inner family under an outer ``ok:true``.
                gate = _tools_slot_gate(self._session, tool_name)
                if gate is not None:
                    raise gate

                result = self._invoke(spec, params)
                return {
                    "ok": True,
                    "tool": tool_name,
                    "result": result,
                    "error": None,
                    "error_family": None,
                }
            except BaseException as exc:  # noqa: BLE001 — dispatch must NEVER raise
                # Classification + error-text construction are BOTH guarded so the
                # never-raise envelope cannot itself raise: a broken
                # __str__/ToString() or a pathological type must still envelope.
                try:
                    error_family = self._classify(exc)
                except BaseException:  # noqa: BLE001 — see below; NOT re-raised
                    # ``BaseException``, and deliberately WITHOUT the re-raise the
                    # travel-path catches carry (P-2). ``exc`` has
                    # ALREADY been caught by the enclosing handler; this is
                    # envelope construction, not work on an abort's travel path,
                    # so re-raising here would defeat the never-raise envelope
                    # without honouring anything. Narrow, this falsified
                    # ``dispatch``'s own "NEVER raises": a classification whose
                    # ``__str__`` raised ``KeyboardInterrupt`` escaped.
                    error_family = "internal"
                return {
                    "ok": False,
                    "tool": tool_name,
                    "result": None,
                    "error": _safe_error_text(exc),
                    "error_family": error_family,
                }

    def _bump_design_epoch(self, tool_name):
        """Retire any declared budget unless ``tool_name`` is identity-PRESERVING.

        Fully guarded: a session that has no ``design_epoch``, or whose attribute write
        raises, must never break a dispatch.

        **AND A FAILED BUMP FAILS CLOSED.** An earlier cut swallowed the write fault and
        left the budget armed "for one more call", leaning on the shape stamp as a
        backstop. a review rejected that and it was right: the shape stamp
        cannot see a SAME-COUNT replacement, so the swallow inverted the one property
        layer 1 exists to have -- that its failure direction is a spurious NO_ORACLE and
        never a stale verdict. Losing a budget costs an unadjudicated finding; keeping one
        that no longer describes the design costs a CONFIDENT WRONG one, and this whole
        cycle exists because of the second thing.

        So on a failed increment ``_poison_design_identity`` latches the session unusable,
        clears the record, and records the fault for disclosure. It still never raises.

        What it PERMITS that the old code forbade: dispatch now WRITES to the
        session on every call, where it previously only read, and on a write FAULT it
        writes again (the latch). What it OWNS on every failure path: every write is
        individually guarded, it touches only session attributes -- no engine call, no
        lock (it runs under the one dispatch already holds), no envelope -- and the
        worst reachable outcome is a session with no usable budget, which is the
        no-oracle path.
        """
        if tool_name in IDENTITY_PRESERVING_TOOLS:
            return
        session = self._session
        try:
            current = getattr(session, "design_epoch", 0)
            if isinstance(current, bool) or not isinstance(current, int):
                current = 0
            session.design_epoch = current + 1
            return
        except Exception:  # noqa: BLE001 — never break a dispatch; fail CLOSED instead
            pass
        self._poison_design_identity(session, tool_name)

    def _poison_design_identity(self, session, tool_name):
        """The epoch could not be incremented => the declared budget becomes UNUSABLE.

        Three writes, each independently guarded so one failing does not skip the others,
        and they are deliberately REDUNDANT:

        1. ``design_epoch_unusable`` -- a LATCH the consuming side checks FIRST
           (``clearance._applicable_record``). This is the one that holds even if the
           record itself cannot be cleared.
        2. ``declared_budget = None`` -- the record is retired at the source.
        3. ``design_epoch_faults`` -- a BOUNDED list of the tool names whose bump failed,
           so the failure is DISCLOSED in the clearance envelope rather than only logged.
           A silent invalidation failure is indistinguishable from a session that never
           declared a budget, and those two have opposite remedies.

        **THE BREADCRUMB FIRES ONCE, ON THE TRANSITION.** It used to print on EVERY
        dispatch after the latch, which contradicted this function's own "worst reachable
        outcome" accounting: the budget dies on the FIRST fault, so every later line is
        noise on a decision already taken. The latch is read BEFORE it is written, and
        the warning is emitted only when this call is the one that set it. The one case
        that still warns repeatedly is a session on which the LATCH WRITE ITSELF fails --
        and that is correct, because nothing then records that the warning was given.

        Never raises. If every write fails the session is one no attribute assignment
        works on at all -- in which case ``declared_budget`` could never have been armed
        either, so there is nothing left to adjudicate wrongly.
        """
        already_latched = bool(getattr(session, "design_epoch_unusable", False))
        try:
            session.design_epoch_unusable = True
        except Exception:  # noqa: BLE001 — the record clear below is the second line
            pass
        try:
            session.declared_budget = None
        except Exception:  # noqa: BLE001 — the latch above is the first line
            pass
        try:
            faults = getattr(session, "design_epoch_faults", None)
            if not isinstance(faults, list):
                faults = []
            if len(faults) < _MAX_EPOCH_FAULTS:   # BOUNDED: a wedged session must not
                faults.append(tool_name)          # grow a list forever inside a
            session.design_epoch_faults = faults  # never-raise path
        except Exception:  # noqa: BLE001 — disclosure is best-effort, the latch is not
            pass
        if not already_latched:
            self._warn_epoch_fault(tool_name)

    def _warn_epoch_fault(self, tool_name):
        """Log-or-stderr breadcrumb for a failed epoch bump. NEVER raises.

        Mirrors ``_warn_slow_call``: try the logger, else stderr, swallow everything. It
        takes no lock and touches nothing shared beyond that seam.
        """
        msg = ("optivibe: DESIGN-IDENTITY EPOCH could not be incremented; any declared "
               "clearance budget has been retired (fail-closed).")
        try:
            msg = (
                f"optivibe: DESIGN-IDENTITY EPOCH could not be incremented for "
                f"tool={tool_name!r}; any declared clearance budget has been retired "
                f"(fail-closed) — no session-stated limit will be applied again."
            )
            logger = self._logger
            if logger is not None and hasattr(logger, "log"):
                logger.log(intent="design_epoch_fault", call="dispatch", args=msg)
                return
        except Exception:  # noqa: BLE001 — fall through to stderr
            pass
        try:
            print(msg, file=sys.stderr)
        except Exception:  # noqa: BLE001 — a breadcrumb must never break a dispatch
            pass

    def _invoke(self, spec, params):
        """Run the handler, wrapped in ``logger.record_call`` when available.

        the hang-watchdog §4.1: a NON-KILLING one-shot daemon ``threading.Timer``
        names the slow tool after ``call_warn_threshold_s``. The Timer ONLY logs —
        it never touches the handler thread, the engine, the session, or ``_lock``
        (dispatch holds ``session._lock`` for the whole handler call; the Timer
        fires on a SEPARATE daemon thread and MUST NOT acquire ``_lock`` or it would
        block forever). It is daemon (never blocks process exit) and is cancelled in
        ``finally`` (a fast call cancels before it fires; cancel on an already-fired
        timer is a safe no-op). Fires AT MOST ONCE.
        """
        timer = threading.Timer(
            self._call_warn_threshold_s,
            lambda: self._warn_slow_call(spec.name, self._call_warn_threshold_s),
        )
        timer.daemon = True
        timer.start()
        try:
            if self._logger is None:
                return spec.handler(self._session, params)

            with self._logger.record_call(
                intent=f"dispatch {spec.name}",
                call=f"{spec.name}(session, params)",
                args=params,
            ) as holder:
                result = spec.handler(self._session, params)
                holder["result"] = result
            return result
        finally:
            try:
                timer.cancel()  # sub-threshold call: no warning fires
            except Exception:  # noqa: BLE001 — cancel must never break dispatch
                pass

    def _warn_slow_call(self, tool_name, threshold):
        """Emit a WARNING NAMING the slow tool + threshold (the hang-watchdog §4.1).

        Log-or-stderr fallback mirroring ``session._log``: try the logger, else
        stderr. NEVER raises; NEVER touches ``session._lock`` (load-bearing — it
        fires on a daemon Timer thread WHILE dispatch holds ``_lock``; acquiring it
        would deadlock). It reads only the captured ``tool_name`` string.

        L26 — what it OWNS: it touches NOTHING shared except the logger/stderr seam;
        every step is guarded so the breadcrumb can never break a dispatch.

        The ``msg`` f-string is built INSIDE the first ``try`` so a
        pathological ``threshold`` (e.g. a str that has no ``__format__`` for ``:.1f``)
        can never raise on the daemon Timer thread — making never-raise TOTAL (a bad
        threshold reaches here only via a direct ``Dispatcher(call_warn_threshold_s=...)``
        mis-construction; the env surface is float-guarded).
        """
        # Pre-bind a threshold-free fallback so the stderr path still surfaces a
        # breadcrumb even if the {threshold:.1f} format below raises (a pathological
        # non-numeric threshold) — then `msg` is never unbound on the print path.
        msg = "optivibe: SLOW CALL — a tool is still running (duration watchdog)."
        try:
            msg = (
                f"optivibe: SLOW CALL — tool={tool_name!r} still running after "
                f"{threshold:.1f}s (duration watchdog; the call is NOT killed)."
            )
            logger = self._logger
            if logger is not None and hasattr(logger, "log"):
                logger.log(intent="slow_call", call="duration_watchdog", args=msg)
                return
        except Exception:  # noqa: BLE001 — fall through to stderr
            pass
        try:
            print(msg, file=sys.stderr)
        except Exception:  # noqa: BLE001 — warning must never break dispatch
            pass

    @staticmethod
    def _classify(exc):
        """Classify a raised exception into an ``error_family`` string.

        ``HarnessError`` -> its own ``error_family``; a .NET exception ->
        ``map_dotnet_exception`` result's family; anything else (Python builtins
        such as ``AttributeError`` / ``TypeError`` — pythonnet driven wrong) ->
        ``"internal"``.

        THE ATTACHED-FINDING ARM IS FOR THE ABORT PATH ONLY, and it is narrow on
        purpose. A handler that is interrupted
        mid-rollback must let the abort travel UNCHANGED — converting a
        ``KeyboardInterrupt`` into a return value is forbidden — so the only channel
        left for its machine-readable finding is what the handler attaches
        before re-raising. Without this arm that signal died here: ``dispatch``
        caught the abort, classified the abort alone, and served
        ``error_family: "internal"`` — so the population the rule was written for,
        MCP callers, could not see the partial-state signal AT ALL, while a direct
        Python caller reading ``__context__`` could.

        **THE CHANNEL IS NOW EXPLICIT, AND THE OLD ONE COULD LIE.** It once
        read ``__context__``. Python assigns ``__context__`` IMPLICITLY to whatever
        exception is being handled when another is raised, so an abort raised
        anywhere inside a ``HarnessError`` handler — nothing to do with a solve,
        nothing to do with a rollback — acquired one for free and was RENAMED with
        that family. A review reproduced exactly that: a ``ToolParamError``
        being handled, an independent ``KeyboardInterrupt`` raised, ``_classify``
        answering ``"tool_param"``. The arm now reads ``PARTIAL_STATE_ATTR``, which
        only ``surface_solve.attach_partial_state`` ever writes, so a finding cannot
        be acquired by accident. The three narrowing conditions are unchanged and
        each still removes a way this could lie: it fires only when the outer
        exception is NOT an ``Exception`` (a real abort), reads exactly ONE attached
        object (no walking a chain for something quotable), and answers only for a
        ``HarnessError`` (an attached ``AttributeError`` still reads ``internal``).
        It does not make the abort terminal through this door — ``dispatch``'s
        never-raise envelope owns that, and it is unchanged. It makes the family
        TRUE instead of opaque.
        """
        if isinstance(exc, HarnessError):
            return exc.error_family
        if not isinstance(exc, Exception):
            attached = getattr(exc, PARTIAL_STATE_ATTR, None)
            if isinstance(attached, HarnessError):
                return attached.error_family
        mapped = map_dotnet_exception(exc)
        if mapped is not None:
            return mapped.error_family
        return "internal"
