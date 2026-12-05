"""session.py — ZemaxSession: single-handle ZOS-API engine lifecycle.

Probe-grounded, corrected in place in August 2026 (a claim that was true when
written and went false by measurement teaches the failure mode):

- CLAUSE 1, QUALIFIED. "The ZOS-API is SINGLE-SEAT (N=1)" is NOT a licence
  hard-block: cross-process coexistence has been measured on the licence this
  was developed against. N=1 is OptiVibe's own operational discipline, enforced BY US
  because nothing else enforces it. The rule does not change.
- CLAUSE 2, KEPT with the probe's qualifier. A 2nd ``CreateNewApplication()``
  binds the SAME engine and closing any one handle poisons the shared remoting
  channel — but only WHILE a live registered engine exists; after a poison the
  next create spawns a genuinely NEW pid (measured live). That poison is the
  flavour-A fault injection the live channel-dead gate depends on.

So ``ZemaxSession`` owns EXACTLY ONE application handle, opened once and closed
once.

- ``open()`` is idempotent: a 2nd call returns ``self`` WITHOUT a 2nd
  ``CreateNewApplication()``.
- ``close()`` is idempotent (2nd call is a no-op), runs UNDER ``_lock`` (atexit /
  SIGTERM paths use a non-blocking acquire + timeout so they never deadlock on an
  in-flight dispatch), swallows the ``RemotingException`` a double-close raises,
  flips ``_closed``, PID-polls for async teardown (the PID exits ~1.5 s
  after ``CloseApplication()`` returns), then force-reaps any straggler. ``close``
  NEVER raises.
- ``app`` / ``system`` guard ``_closed`` and raise ``SessionClosedError`` BEFORE
  touching the .NET proxy, so callers get a clean domain error, not a raw
  IPC traceback.
- An ``atexit`` handler closes unconditionally; a SIGTERM handler is installed
  ONLY when ``install_sigterm=True`` (default off).

Live ZOS-API integration: exercised end-to-end by the live test; unit-tested
here against a fake app double (no backend).
"""
import atexit
import math
import os
import queue
import sys
import threading
import time

from . import _bootstrap, process_reaper
from .errors import (
    SessionChannelDeadError,
    SessionClosedError,
    SessionConnectError,
    SessionConnectTimeoutError,
    SessionMisuseError,
)

# The three channel-observation verdicts. DEAD is the ONLY one that
# latches, and it latches only inside ``observe_channel``.
CHANNEL_ALIVE = "alive"
CHANNEL_DEAD = "dead"
CHANNEL_UNKNOWN = "unknown"

# The licence read is False AND the process environment has no WINDIR.
# The wrapped text ("ZOS-API connect failed after N attempts: " + this) must stay
# under the doctor's 240-character clip so the remedy is not cut off.
_WINDIR_ABSENT_MESSAGE = (
    "WINDIR is missing from this server's environment, so the licence reads as "
    "invalid; the environment, not the licence, is the likely cause. "
    "Launch the server with the full environment (MCP host env)."
)

# ------------------------------------------------------------------------- #
# The refusal prose. THREE module constants and TWO named readers, which
# together are the whole surface of the human wording review.
# ``ZemaxSession.channel_dead_message`` COMPOSES the served message out of these
# constants. ``server._channel_dead_refusal_text`` SELECTS the constant fallback
# ``CHANNEL_DEAD_CANNOT_NAME_MESSAGE`` when that composition cannot be used. It
# assembles no prose of its own; it chooses between two finished texts.
#
# WHAT THE STATIC AST CHECK ASSERTS, precisely — it cannot read prose for truth:
# (1) no refusal-prose LITERAL appears inside any function in this module or in
# ``server.py`` / ``lazy.py`` / ``errors.py``; every fragment lives at module
# scope here. (2) PACKAGE-WIDE, the set of functions that load a refusal-prose
# constant BY ITS BARE NAME is exactly those two names. The check is
# ``test_refusal_prose_has_exactly_one_builder``. Its name predates the second
# reader and is now stale — renaming it is not part of this fix, and the set the
# check enumerates is the two names above, not one. That regression lives in the
# development suite and is not shipped with this package.
#
# ITS BLIND SPOT, named so nobody reads (2) as stronger than it is: half (2)
# collects unqualified name loads only. A third reader that reaches a constant
# through an attribute (``session.CHANNEL_DEAD_CANNOT_NAME_MESSAGE``) or through
# an aliased import is invisible to it, and half (1) cannot see that reader either
# because concatenating existing constants introduces no marker-bearing literal.
# The check is a tripwire for the ordinary regression; the wording review is still
# the thing that holds the pair at two.
#
# WORDING IS LOAD-BEARING. Each sentence claims ONLY what the design
# establishes, and the two rejected overclaims are recorded so they are not
# reintroduced:
#   - NOT "the engine process is dead" — flavour A leaves it alive.
#   - NOT "is not reachable from this process" — in flavour A the design IS
#     reachable; we DECLINE to serve it.
#   - NOT "re-opening would fail" — for flavour A it would succeed.
#   - NOT "restarting will fix it" — it is the only remedy MEASURED to work.
#   - NOT "any designs this session saved are under it" — an explicitly wired
#     ``artifact_sink`` may have written elsewhere, which is disclosed.
# ------------------------------------------------------------------------- #
_CHANNEL_DEAD_PROSE_HEAD = (
    "The OpticStudio remoting channel for this MCP process is DEAD. OptiVibe has "
    "stopped serving engine calls on this session and does not re-open the engine: "
    "a dead channel can be a symptom of a wider fault (the engine was killed, the "
    "licence service, the machine or the network), and silently re-opening would "
    "hide that while re-grabbing the single seat.\n"
    "\n"
    "REMEDY: restart the MCP process — in Claude Code, restart the session or "
    "reconnect the `optivibe` MCP server.\n"
    "\n"
    "OptiVibe will no longer serve what was loaded through this session. The "
    "supported way back is a file on disk. "
)

# The two SAVE-FOLDER TAILS, shared by BOTH refusal families. Factored
# so the tool-slot message does not carry a second copy of these sentences;
# the two channel constants below are re-expressed as HEAD + TAIL and are
# BYTE-IDENTICAL to their pre-factoring text by construction -- pinned against a
# frozen copy taken at 3a6686d
# (test_channel_prose_bytes_unchanged_by_the_tail_factoring).
#
# The CANNOT-NAME tail: no part of a rejected ``workspace_root`` is ever
# is ever interpolated into it (a test asserts equality with this exact string).
# The reason clause covers all three ways this variant is reached — unset,
# unreadable, AND un-renderable. The third matters: ``_channel_dead_refusal_text``
# falls back to the constant when a custom message builder returns a non-str or a
# blank string, and in THAT case ``workspace_root`` may have been perfectly valid
# and readable. Saying only "not set, or could not be read"
# would have been false on exactly that path.
_SAVE_FOLDER_CANNOT_NAME_TAIL = (
    "OptiVibe cannot name a default save folder for this session (it was not set, "
    "could not be read, or could not be rendered), so look wherever your designs "
    "were written. If nothing was saved, the design has to be rebuilt."
)

_SAVE_FOLDER_NAMED_TAIL = (
    "OptiVibe's default save folder for this session is:\n"
    "  {root}\n"
    "Look there first. OptiVibe has not checked whether it contains anything, and "
    "a session configured with its own artifact sink may have written elsewhere."
)

CHANNEL_DEAD_CANNOT_NAME_MESSAGE = _CHANNEL_DEAD_PROSE_HEAD + _SAVE_FOLDER_CANNOT_NAME_TAIL

_CHANNEL_DEAD_NAMED_TEMPLATE = _CHANNEL_DEAD_PROSE_HEAD + _SAVE_FOLDER_NAMED_TAIL

# ------------------------------------------------------------------------- #
# The TOOL-SLOT refusal prose. Same discipline as
# the channel prose above: module-scope constants, read by exactly two named
# functions (``ZemaxSession.tools_slot_wedged_message`` composes,
# ``server._tools_slot_refusal_text`` selects the constant fallback).
#
# MEASURED vs POLICY, stated in the text itself. The measured facts
# [measured: captures/probe_wedged_save.json + probe_wedged_save_2.json, every wedged
# run re-measured run_raised=True, Close()->False, IsRunning->True]: on a wedged
# engine SaveAs / LoadFile / New BLOCK (>100 s) or kill the engine; reads, an LDE
# edit, MFE editing + SaveMeritFunction and CloseApplication return normally; a .zmx
# saved BEFORE the wedge is intact on disk. Set 3 (captures/probe_wedged_save_3.json):
# LoadMeritFunction, MaterialCatalogs.AddCatalog and CalculateMeritFunction
# return normally, 2/2 each. The served text names ONLY these measured operations;
# every other served tool is said to be "served but not measured". So "MEASURED on this class of fault"
# appears ONLY in the Arm-1 (raised) clause -- the probe wedged the slot that way.
# The Arm-2 clause says the signature was observed WITHOUT a raise and that the
# refusal is POLICY by analogy. No sentence promises a design save.
#
# WORDING REVIEW (V9 class): NOT "the engine is dead" (it is alive, reads are served);
# NOT "the export failed because of your design"; NOT "re-opening would fail".
# "restart ... then load_design" is the remedy MEASURED to work (R-6: a new session
# was the only recovering rung) plus the door that reloads a file.
#
# ``{observation}`` is filled from the RECORDED arm, never invented: an Arm-2 latch
# never says "RAISED". SIX prose names: the head, the
# two arm clauses, the ARM-KEYED cannot-name template and the named template (both
# filled by ``tools_slot_wedged_message``), and the ARM-NEUTRAL constant
# ``TOOLS_SLOT_WEDGED_CANNOT_NAME_MESSAGE`` -- served ONLY when no builder could say
# which arm latched (the server fallback, or an unrecorded arm).
# ------------------------------------------------------------------------- #
_TOOLS_SLOT_PROSE_HEAD = (
    "The OpticStudio engine's single tool slot is WEDGED for this MCP process. "
    "OptiVibe observed a native layout export {observation} This session therefore "
    "refuses save_snapshot, save_candidate, load_design, apply_lens_spec and every "
    "tool that opens a tool-slot member (the layout exporter, the optimizers, the "
    "batch ray trace, tolerancing, scale). Measured on a wedged engine and still "
    "served: get_mtf, get_operand, check_clearance, a system-file and aperture read, "
    "a lens-data (thickness) edit with read-back, "
    "merit-function add, evaluate, save and load (save_merit, load_merit), and loading "
    "a glass catalog. Other served tools are served but were not measured on a wedged "
    "engine. Edits made after your last saved design file cannot be saved from this "
    "session.\n"
    "\n"
    "REMEDY: the last design file saved BEFORE the wedge is intact on disk. So, restart "
    "the MCP process — in Claude Code, restart the session or reconnect the "
    "`optivibe` MCP server — then load_design that file, and re-apply any edits made "
    "after it was saved.\n"
    "\n"
    "OptiVibe will no longer serve slot, save or load calls through this session. "
    "The supported way back is a design file saved before the wedge. "
)
#: Arm 1 (``run_raised``) [measured: R-6, 6 of 6 raising runs wedged the slot; the
#: save/load probe: SaveAs/LoadFile/New blocked or killed every wedged engine].
_TOOLS_SLOT_OBS_RAISED = (
    "run that RAISED. MEASURED on this class of fault: the slot stays held until a "
    "new engine session, and saving, loading or starting a design (SaveAs, LoadFile, "
    "New) blocks the engine or kills it, while get_mtf, get_operand, check_clearance, "
    "a system-file and aperture read, a lens-data edit with read-back, merit-function add, evaluate, save and load, and loading a "
    "glass catalog return normally.")
#: Arm 2 (Close() -> False AND IsRunning -> True, no raise) [measured: the R-6
#: post-raise signature; never observed on 12/12 healthy runs]. The refusal on
#: this arm is POLICY by analogy -- the save/load hazard was measured on Arm 1.
_TOOLS_SLOT_OBS_SIGNATURE = (
    "tool whose Close() returned False and still reported running, without a raise. "
    "That is the signature of the measured wedge, but this arm itself was not "
    "measured: by POLICY, by analogy with a raising export, OptiVibe treats the engine "
    "as wedged, where saving, loading or starting a design was measured to block the "
    "engine or kill it.")
#: Arm 3 (``open_check``): the slot check at engine open found the Tools slot
#: unavailable on two fresh engines in a row, before any design call. Only the
#: observation is stated; the save/load consequence class is the earlier measurement on a
#: wedged slot. The arm itself was seen once in a real run and its cause
#: was not reproduced live; that provenance stays here, out of the served text.
_TOOLS_SLOT_OBS_OPEN_CHECK = (
    "that a freshly opened engine's Tools slot was unavailable before any design call, "
    "on two engines in a row. By POLICY OptiVibe treats the engine as wedged: on a "
    "wedged slot, saving, loading or starting a design (SaveAs, LoadFile, New) was "
    "measured to block the engine or kill it, while get_mtf, get_operand, "
    "check_clearance, a system-file and aperture read, a lens-data edit with "
    "read-back, merit-function add, evaluate, save and load, and loading a glass "
    "catalog returned normally.")
_TOOLS_SLOT_CANNOT_NAME_TEMPLATE = _TOOLS_SLOT_PROSE_HEAD + _SAVE_FOLDER_CANNOT_NAME_TAIL

_TOOLS_SLOT_NAMED_TEMPLATE = _TOOLS_SLOT_PROSE_HEAD + _SAVE_FOLDER_NAMED_TAIL

#: The open_check arm observed no native export, so its head reads "OptiVibe observed
#: that ..." instead of "a native layout export ...". Same text otherwise.
_TOOLS_SLOT_OPEN_CHECK_HEAD = _TOOLS_SLOT_PROSE_HEAD.replace(
    "OptiVibe observed a native layout export {observation}",
    "OptiVibe observed {observation}")
_TOOLS_SLOT_OPEN_CHECK_CANNOT_NAME_TEMPLATE = (
    _TOOLS_SLOT_OPEN_CHECK_HEAD + _SAVE_FOLDER_CANNOT_NAME_TAIL)
_TOOLS_SLOT_OPEN_CHECK_NAMED_TEMPLATE = _TOOLS_SLOT_OPEN_CHECK_HEAD + _SAVE_FOLDER_NAMED_TAIL

#: Seconds the open-time slot check may take before it counts as "not healthy"
#: [measured: 3.1-5.9 ms to open, 6.5-6.7 ms to close, on 3 of 3 fresh engines].
_OPEN_SLOT_CHECK_TIMEOUT_S = 10.0

#: The ARM-NEUTRAL CONSTANT fallback: no workspace_root and no arm is interpolated
#: into it; its observation clause says only what every latch shares.
TOOLS_SLOT_WEDGED_CANNOT_NAME_MESSAGE = _TOOLS_SLOT_CANNOT_NAME_TEMPLATE.format(
    observation="tool that did not release the slot (which observation latched it "
                "could not be read). By POLICY OptiVibe treats the engine as wedged, "
                "where saving, loading or starting a design was measured to block the "
                "engine or kill it.")

# The three tool-slot observation verdicts. WEDGED is the ONLY one
# that latches, and it latches only inside ``observe_tools_slot``.
TOOLS_SLOT_WEDGED = "wedged"
TOOLS_SLOT_CLEAR = "clear"
TOOLS_SLOT_UNKNOWN = "unknown"


def _run_with_watchdog(fn, timeout_s):
    """Run ``fn()`` on a DAEMON thread; return ``("ok", value) | ("error", exc) |
    ("timeout", None)`` (the hang-watchdog §1.1).

    On timeout the worker LEAKS (daemon => process exit is never blocked). The
    worker is NEVER joined; ``box.get(timeout)`` is the only bounded wait. The
    worker takes NO lock (it is a bare closure over a local connection/app), so it
    can never deadlock the calling thread (which holds ``session._lock`` for at most
    ``timeout_s`` via the TIMED queue wait — not a lock acquire).

    L26 self-adversary — what this PERMITS / OWNS:
    - PERMITS a wedged .NET call to leak ONE daemon worker; the daemon flag GUARANTEES
      interpreter shutdown is never blocked by it, and the worker is never joined.
    - OWNS every failure path: ``_worker`` catches ``BaseException`` and routes it to
      the queue, so a late .NET raise lands in a queue the parent no longer reads
      (harmless, never re-raised into the parent). The function itself never raises.

    The timeout can arrive via
    the ``ZemaxSession(connect_timeout_s=...)`` kwarg, NOT only the clamped env var —
    so clamp it HERE too. A non-positive / non-finite ``timeout_s`` is REPLACED with
    a sane 30.0 s. This makes ``box.get(timeout=neg)`` raising ``ValueError`` (A1) and
    ``box.get(timeout=nan)`` degrading to a blocking wait (A2) UNREACHABLE at the
    primitive — the bounded wait is ALWAYS real, so the helper's "never raises / only
    a bounded wait" contract (§1.1) now holds for ANY caller. L26: this never rejects
    a valid value (any positive finite seconds passes through); only pathological
    inputs are floored to the default.
    """
    if not (
        isinstance(timeout_s, (int, float))
        and math.isfinite(timeout_s)
        and timeout_s > 0
    ):
        timeout_s = 30.0
    box = queue.Queue(maxsize=1)

    def _worker():
        try:
            box.put(("ok", fn()))
        except BaseException as exc:  # noqa: BLE001 — carry the .NET/license exc back
            box.put(("error", exc))

    t = threading.Thread(target=_worker, name="zos-connect", daemon=True)
    t.start()
    try:
        return box.get(timeout=timeout_s)
    except queue.Empty:
        return ("timeout", None)


def _engine_parent_pid(pid):
    """Parent PID of engine ``pid``, or ``None`` if it cannot be READ. NEVER raises.

    Attribution: the engine our ``CreateNewApplication()`` spawns has the
    spawning python as its parent (measured live on four engines). ``None`` means unattributable,
    which callers must treat as NOT ours (never kill an engine we cannot prove is ours).
    """
    try:
        import psutil as _psutil

        return int(_psutil.Process(int(pid)).ppid())
    except Exception:  # noqa: BLE001 -- NoSuchProcess / AccessDenied / anything: unknown
        return None


class ZemaxSession:
    """A single-handle ZOS-API engine session (open/dispatch/close lifecycle).

    Optional persistence attributes (NOT set in ``__init__`` — a launch-path concern
    set externally; persistence-workspace D1/D2). The resolvers read them via
    ``getattr(session, <attr>, None)`` so an un-set session degrades gracefully:

    - ``workspace_root`` (str) — the FLAT design workspace root, pinned ONCE at MCP
      boot (``__main__.main()``: ``OPTIVIBE_WORKSPACE_ROOT`` env or ``os.getcwd()``).
      When set, ``save_candidate`` / ``promote_best`` / ``save_snapshot`` / the
      optimizer trail / merit files resolve FLAT under it (no ``projects/<name>/``).
    - ``projects_root`` (str) — the LEGACY ``projects/<design>/`` layout alias (back-
      compat; only consulted when ``workspace_root`` is unset).
    - ``artifact_sink`` — an explicitly-wired ``ArtifactSink`` (back-compat; when
      absent, ``save_snapshot`` / ``optimize`` fall back to the session-default
      workspace sink built lazily under ``workspace_root``).
    """

    # NEW-5: cap the surviving-orphan ledger. A genuine reap failure is an
    # abnormal event, but a re-openable session under repeated failed reaps could
    # grow ``reap_failures`` without bound. Keep only the most-recent N entries
    # (a bounded ring) — the latest failures are the actionable ones.
    _REAP_FAILURES_MAX = 100

    def __init__(
        self,
        *,
        connect_timeout_s: float = 30.0,
        max_connect_retries: int = 3,
        close_poll_timeout_s: float = 6.0,
        logger=None,
        install_sigterm: bool = False,
        slow_call_threshold_s: float = 60.0,
    ):
        self._connect_timeout_s = connect_timeout_s
        self._max_connect_retries = max_connect_retries
        self._close_poll_timeout_s = close_poll_timeout_s
        self._logger = logger
        # the hang-watchdog §4.3: ONE knob the Dispatcher AND open() share. Read by
        # open()'s slow-open breadcrumb (§4.2) and by Dispatcher via getattr.
        self.slow_call_threshold_s = slow_call_threshold_s

        self._app = None
        # The retained ``ZOSAPI_Connection`` (it used to be a local in
        # _open_locked, so the cheapest liveness signal was unreachable).
        self._connection = None
        # TERMINAL: a channel fault was OBSERVED. NEVER cleared — not by close(),
        # not by anything. Written at EXACTLY ONE site in this codebase: the
        # ``IsAlive is False`` branch of ``observe_channel`` (a static guard asserts it).
        self._channel_dead = False
        # The engine's single TOOL SLOT was observed wedged. Written True
        # at EXACTLY ONE site (``observe_tools_slot``); written False here and at the
        # ONE clear, the open COMMIT in ``_open_locked`` (a new engine is a new slot
        # [measured: R-6, "a NEW session" was the only recovering rung]). ``close()``
        # never clears it. T-LATCH-7 pins the write sites.
        self._tools_slot_wedged = False
        # Which arm latched ("raised" | "signature" | "open_check"); written at the same sites.
        self._tools_slot_arm = None
        # The last open-time slot check: {"attempt", "healthy", "outcome", "ms",
        # "reopened"}; None before any open. Reporting only, never read as a gate.
        self._open_slot_check = None
        self._open_slot_check_timeout_s = _OPEN_SLOT_CHECK_TIMEOUT_S
        self._closed = False
        # Set when the application close was already attempted (a restored survivor of
        # an unconfirmed reopen teardown): a later close does the PID teardown only.
        self._app_close_attempted = False
        self._tracked = {}  # {pid: create_time} — only PIDs WE spawned
        self._unresolved = {}  # {pid: create_time} — parent unreadable; NO kill authority
        # PIDs promoted from ``_unresolved``: each was admitted only by a diff against
        # ITS OWN capture-time baseline (so it was not in it), hence a LATER baseline
        # that merely contains the survivor must not make the reap guard refuse it.
        self._rebased = set()
        self._baseline = set()  # engine PIDs present before our spawn (never touch)
        # the hang-watchdog §1.2: the pre-create instant persisted at the TOP of
        # _open_locked so close() can re-diff against the SAME create-time gate even
        # when open() raised. None => no open ever attempted (close-sweep no-ops).
        self._connect_pre_create_time = None
        # A single REENTRANT lock (NEW-1). INVARIANT: cross-thread mutual
        # exclusion is preserved exactly as a plain Lock — a second THREAD still
        # blocks until the holder releases, so dispatch/close serialization
        # (single-seat engine) is unchanged. What RLock adds is SAME-thread
        # re-entry: the fix put open()'s critical section under this lock,
        # so a dispatched handler (which runs while dispatch holds the lock) that
        # re-enters ``session.open()`` — or ``close()`` — on the SAME thread no
        # longer self-deadlocks (NEW-1). A plain Lock dead-locked that edge; the
        # "handlers must not re-enter" policy was documented but unenforced
        # and could not cover the new open()-under-lock path. RLock closes it
        # structurally. (A handler must still not re-enter ``dispatch`` itself,
        # which would re-run the whole call under the same held lock — that is a
        # logic loop, not a lock issue.)
        self._lock = threading.RLock()
        # Surviving-orphan ledger: any reap that did NOT succeed
        # (access_denied / refused_pid_reuse / still-alive) is appended here AND
        # logged, so a leaked engine is never silent. Queryable by callers/tests.
        self.reap_failures = []

        # ------------------------------------------------------------------ #
        # Tier-1 (the oracle gap): the design-identity epoch + the declared budget.
        #
        # ``design_epoch`` is a MONOTONIC counter, incremented by
        # ``Dispatcher.dispatch`` at call ENTRY for every tool NOT in
        # ``server.IDENTITY_PRESERVING_TOOLS``. It is the POSITIVE act the owner
        # ruling required: nothing has to remember to invalidate, because
        # invalidation is the DEFAULT and preservation is the enumerated exception.
        # A bump BEFORE the handler is load-bearing -- ``load_design``'s ``LoadFile``
        # destroys the prior design the moment it is called, so an epoch bumped after
        # a handler would miss a load that threw halfway.
        #
        # ``declared_budget`` is the centre-thickness box ``build_merit`` declared for
        # THIS design (``clearance._applicable_record`` documents its four application
        # preconditions). ``None`` means no budget is armed, which is the ONLY state
        # that can be reached by silence -- every other transition is written on a
        # success path or is a positive deletion.
        # ------------------------------------------------------------------ #
        self.design_epoch = 0
        self.declared_budget = None

        # atexit close is UNCONDITIONAL (standing order L22: reap every spawn).
        atexit.register(self._atexit_close)

        # SIGTERM handler is opt-in (default off) so importing/using a session in
        # a non-main thread or a host that owns signals is not disturbed.
        if install_sigterm:
            self._install_sigterm_handler()

    # ------------------------------------------------------------------ #
    # State inspection.
    # ------------------------------------------------------------------ #
    @property
    def is_open(self) -> bool:
        """True if a handle is HELD and the session is not closed.

        WHAT THIS ESTABLISHES, precisely: ``_app`` is non-None and ``close()`` has
        not run. It does NOT establish that the engine's remoting CHANNEL is
        usable — after a channel fault this still reads ``True`` while every
        engine touch raises (live probe ``is_open_still_true_after_poison``).
        Liveness is ``observe_channel()``; the terminal verdict is
        ``channel_dead``.

        THE BODY IS DELIBERATELY UNCHANGED, and this is a structural ruling, not
        an oversight. Making this predicate "honest" would silently ship
        the recovery option the owner REJECTED: ``lazy.py`` reads
        ``if dispatchable and not self._session.is_open: self._session.open()``,
        so a truthful ``False`` on a dead channel would make the lazy dispatcher
        immediately open a NEW engine. A never-opened or cleanly-closed session
        must keep cold-opening exactly as it does today, and a session whose
        channel death was OBSERVED must REFUSE — which is enforced by the two
        gates that read ``channel_dead`` (Dispatcher.dispatch and
        ``_open_locked``), never by this boolean.

        The qualifier "OBSERVED" is load-bearing, not throat-clearing: on the
        blind path (``observe_channel``'s residual) nothing sets the
        flag, so ordinary open logic runs and a re-open can occur exactly as it
        does today. That degradation is accepted; the unqualified sentence would
        not be true.
        """
        return self._app is not None and not self._closed

    @property
    def channel_dead(self) -> bool:
        """True once a channel fault was OBSERVED. TERMINAL; never cleared.

        A free flag read — no engine touch, no I/O. Set ONLY by
        ``observe_channel()`` on a completed ``IsAlive is False`` observation.
        ``close()`` does NOT clear it: ``_close_locked`` nulls ``_app``,
        which makes ``is_open`` False, so a close-then-dispatch would otherwise
        route through the cold-open branch and re-open. Only a NEW ``ZemaxSession``
        clears it — for the MCP, a process restart, the remedy the message names.
        """
        return self._channel_dead

    def observe_channel(self) -> str:
        """Observe the channel and LATCH IT DEAD if the observation says so.

        Never raises an ordinary ``Exception``; returns
        ``CHANNEL_{ALIVE,DEAD,UNKNOWN}``. ``KeyboardInterrupt``/``SystemExit``
        PROPAGATE by design (a deliberate abort is never swallowed into a verdict) —
        the adversarial suite pins that, so an unqualified "NEVER raises" here would
        be an overclaim this repo's own tests disprove. Named ``observe_`` and not
        ``check_`` because it MUTATES: it is the SOLE writer of ``_channel_dead``.

        Called by ``Dispatcher.dispatch``, which already holds ``self._lock``
        (server.py), so this takes no lock of its own and every engine touch stays
        serialized.

          0. ``self._channel_dead``                                  -> DEAD (latched)
          1. ``_closed`` / ``_app is None`` / ``_connection is None`` -> UNKNOWN
          2. ``self._connection.IsAlive``
                 literal True                                        -> ALIVE
                 missing member / raises / non-bool                  -> UNKNOWN
                 literal False -> LATCH (guarded, below)             -> DEAD

        THE LATCH HAS ONE WRITE SITE. ``self._channel_dead = True`` exists at
        exactly ONE place in the codebase: the ``IsAlive is False`` branch below,
        three lines after the read that justifies it, and it stores the literal
        ``True``. There is no public setter.

        THE STATIC GUARD IS A TRIPWIRE, NOT A PROOF. It parses every module in this package
        and rejects EXACTLY these static, literal-named shapes outside
        ``observe_channel``, and it requires the in-branch store to be the literal
        ``True``:

          - assignment to ``self._channel_dead`` — plain, annotated, augmented,
            or via tuple/list/starred unpacking;
          - a ``for`` target and a ``with ... as`` target;
          - ``setattr`` / ``delattr`` as a BARE NAME, and ``__setattr__`` /
            ``__delattr__`` as an attribute, in both the bound 2-arg and unbound
            3-arg spellings;
          - ``<x>.__dict__["_channel_dead"]`` and ``vars(x)["_channel_dead"]``
            assignment, and ``del`` of either;
          - ``.update(_channel_dead=...)`` and ``.update({"_channel_dead": ...})``;
          - ``.pop("_channel_dead")``.

        NOTHING ELSE. Not ``update(**{...})`` or ``update([(k, v)])``, not
        ``__dict__ |= {...}``, not a whole-``__dict__`` replacement, not
        ``setdefault``, not a comprehension target, not ``builtins.setattr(...)``
        (a QUALIFIED name — only the bare one is matched), not a runtime-computed
        attribute name or mapping key, and nothing outside this package.

        The claim is deliberately no wider than the check. A static check cannot
        be exhaustive over Python's dynamic write surface; this guard was extended
        three times and each round found more forms, which is structural rather
        than a matter of effort — and each time the PROSE was the thing that
        outran it.

        What the FLAG's safety actually rests on is therefore not this check but
        the two gates, which read whatever the flag says at the moment they run.

        THE WRITE IS GUARDED, AND A FAILED WRITE DOES NOT CHANGE THE VERDICT: if
        the assignment or the breadcrumb throws — only possible on a hostile double
        or subclass with a raising ``__setattr__`` — this still returns DEAD. The
        OBSERVATION is what justifies refusing THIS call.

        THE FLAG IS NOT MERELY AN OPTIMISATION, and an earlier revision of this
        docstring said it was. After ``close()``
        nulls ``_app``, the flag is the ONLY fact GATE B2 can consult — an
        un-landed flag therefore permits a real ``CreateNewApplication()`` on the
        next open, which is the one thing this design exists to prevent. So the write
        is attempted TWICE: the ordinary assignment, then ``object.__setattr__``,
        which bypasses an overridden ``__setattr__`` rather than trusting it. No
        second flag and no new state — the same one flag, written through a path a
        hostile subclass does not sit on.

        WHAT IS ESTABLISHED, exactly:
        - For the real ``ZemaxSession`` the write ALWAYS lands, so "does not
          re-open" holds without qualification.
        - For a subclass that defeats the ordinary assignment, the fallback lands
          and it still holds.
        - For a subclass that defeats BOTH, THIS call is still refused (the verdict
          is the observation) but a later ``close()`` + ``open()`` CAN re-open.
          Such a subclass has defeated its own guarantee; nothing in the harness
          can prevent that, and it is pinned by a test rather than left implied.

        THE RESIDUAL, stated because it is the one hole: if ``IsAlive`` is absent,
        persistently throws, returns a non-bool, OR RETURNS A READABLE ``True`` FOR
        A GENUINELY DEAD CHANNEL, this never returns DEAD and NOTHING detects the
        fault — not once, not on the next call, not ever. Behaviour then degrades to
        exactly today's. The 5 measured states were all correct,
        but 5 states is not a proof, so a wrong ``True`` is NOT excluded. Do not
        describe this as unconditional detection, and do not say "when IsAlive is
        readable" — say "when IsAlive positively returns False".

        DEPENDENCE, stated not assumed: [I] ``IsAlive`` may be a process-global
        signal rather than per-handle (unmeasured — the standing
        order forbids creating the two-handle case). Under N=1 the two coincide, so
        this is sound HERE and its soundness DEPENDS on N=1. If it is process-global,
        the failure mode is a MISSED detection — the residual above — never a wrong
        action.
        """
        try:
            if self._channel_dead:
                return CHANNEL_DEAD
            if self._closed or self._app is None or self._connection is None:
                return CHANNEL_UNKNOWN
            alive = self._connection.IsAlive
            if alive is True:
                return CHANNEL_ALIVE
            if alive is not False:
                # Absent members raise AttributeError above; a non-bool (or a
                # truthy/falsy stand-in) is NOT an observation of deadness.
                return CHANNEL_UNKNOWN
        except Exception:  # noqa: BLE001 — an oracle fault must never brick a session
            return CHANNEL_UNKNOWN
        # ---- THE ONLY LATCH SITE IN THE CODEBASE (guarded; verdict is fixed) ----
        # Every widened catch below RE-RAISES a non-``Exception``: a deliberate
        # abort must keep travelling to ``_channel_gate``'s handler, and absorbing
        # it here silently cancelled that convention.
        try:
            self._channel_dead = True
        except BaseException as _exc:  # noqa: BLE001 — hostile __setattr__; bypass it
            if not isinstance(_exc, Exception):
                raise
            try:
                object.__setattr__(self, "_channel_dead", True)
            except BaseException as _exc2:  # noqa: BLE001 — see the docstring residual
                if not isinstance(_exc2, Exception):
                    raise
        try:
            # A diagnostic breadcrumb ONLY — deliberately carries no refusal
            # prose, so it does not join the two named readers that make up the
            # wording-review surface described at the top of this module.
            self._log(
                "ZemaxSession: CHANNEL DEAD observed (ZOSAPI_Connection.IsAlive is "
                "False) — this session is now TERMINAL; every engine call will be "
                "refused from here."
            )
        except BaseException as _exc3:  # noqa: BLE001 — a breadcrumb never decides
            # An ORDINARY breadcrumb failure never changes the verdict; a
            # deliberate abort still propagates (reproduced
            # exactly here: ``_log`` raising KeyboardInterrupt returned DEAD).
            if not isinstance(_exc3, Exception):
                raise
        return CHANNEL_DEAD

    def channel_dead_message(self) -> str:
        """The ONE refusal message. ISSUES NO FILESYSTEM CALL OF ITS OWN.

        Never raises an ordinary ``Exception``; ``KeyboardInterrupt``/``SystemExit``
        propagate by design, and ``_channel_dead_refusal_text`` DOES NOT absorb them
        — it re-raises any non-``Exception`` (server.py, the abort-travel-path rule),
        so a deliberate abort raised while building this string keeps travelling and
        is never converted into a refusal. (An earlier revision of this sentence said
        the caller "absorbs even those, because by then the refusal is already
        decided". That was FALSE against the shipped helper, and it is corrected in
        place rather than deleted: prose outrunning the code is the defect this cycle
        closed three times over.)

        THE WHOLE BODY is inside one ``try/except Exception`` returning the
        cannot-name variant: ``getattr(self, "workspace_root", None)`` does NOT
        swallow a throwing descriptor's ``TypeError``/``RuntimeError``, and
        ``root.strip()`` can itself raise on a hostile ``str`` SUBCLASS. (An earlier
        version of this note cited a raising ``__bool__``/``__len__``; the
        ``isinstance(root, str)`` test short-circuits first, so that path is
        unreachable and the claim was wrong.) The never-raise
        property is established by the wrapper, not asserted about the reads.

        Reads exactly one OPTIONAL attribute (``workspace_root`` is not set
        in ``__init__``) and requires it to be a NON-EMPTY str. Anything else —
        absent, None, "", whitespace-only, a non-str, a throwing descriptor —
        selects the cannot-name variant, which is a CONSTANT: no part of the
        rejected value is interpolated into it. A long but VALID non-empty str is
        not degenerate; it is rendered verbatim and there is no length cap.

        Names the workspace FOLDER, not a file. NO manifest read,
        NO path join, NO existence check — the returned string is a function of one
        attribute and nothing else.

        WHAT THE STRUCTURAL GUARD ESTABLISHES, precisely: a static test
        asserts over the AST that this body calls NOTHING outside {getattr,
        isinstance, str.strip, str.format} and imports nothing, so no filesystem
        call can be ADDED here without reddening it. That is a structural guard,
        NOT a proof that no I/O can occur: an allowed ``getattr`` could in
        principle trigger a property descriptor that itself performs I/O and
        returns a string. The honest claim is the narrow one — this builder issues
        no filesystem call of its own, and the allowlist prevents one being added.
        (It replaces an earlier ``builtins.open`` name-denylist that was hollow:
        ``pathlib.Path.read_text()`` goes through ``io.open``.)
        """
        try:
            root = getattr(self, "workspace_root", None)
            if isinstance(root, str) and root.strip():
                return _CHANNEL_DEAD_NAMED_TEMPLATE.format(root=root)
        except Exception:  # noqa: BLE001 — the builder must never raise
            return CHANNEL_DEAD_CANNOT_NAME_MESSAGE
        return CHANNEL_DEAD_CANNOT_NAME_MESSAGE

    # ------------------------------------------------------------------ #
    # The TOOL-SLOT latch (owner ruling option A, latch-and-refuse).
    # ------------------------------------------------------------------ #
    @property
    def tools_slot_wedged(self) -> bool:
        """True once a wedged tool slot was OBSERVED on this engine. A free flag read.

        Set ONLY by ``observe_tools_slot``. Cleared ONLY by the open COMMIT in
        ``_open_locked`` (a NEW engine), never by ``close()`` -- so the observable rule
        is "a new ENGINE clears it" (owner ruling). Under the shipped MCP nothing
        re-opens a live session mid-process, so the served remedy is a restart.
        """
        return self._tools_slot_wedged

    def observe_tools_slot(self, *, run_raised, close_returned,
                           is_running_after_close, open_check_failed=False) -> str:
        """Record ONE native-export slot observation; LATCH on positive evidence only.

        Returns ``TOOLS_SLOT_{WEDGED,CLEAR,UNKNOWN}``. The SOLE writer of
        ``self._tools_slot_wedged`` (the literal ``True``) and of ``_tools_slot_arm``.

          wedged  iff ``run_raised is True``                              (Arm 1)
                   or ``close_returned is False`` and
                      ``is_running_after_close is True``                   (Arm 2)
          unknown iff neither arm holds and ``close_returned is not True`` -- the
                  ABSENT/UNREADABLE band (Close() raised, returned a non-bool, or
                  returned False with IsRunning unreadable / not True): NO latch
          clear   otherwise.

        Arm 3 (``open_check_failed is True``, tested after arms 1 and 2): the open-time
        slot check found a fresh engine's slot unavailable on two engines in a row.
        ``_finish_open_with_slot_check`` (run by ``_open_locked``) is its only caller.

        Arm 1 [measured: 6 of 6 raising runs wedged the
        slot; 0 healthy runs raised]. Arm 2 [measured: the R-6 post-raise signature;
        12/12 healthy runs Close() -> True and reading IsRunning after Close()
        RAISES] exists so a raise a future path swallows still latches on the
        signature. Every test is on a LITERAL (``is True`` / ``is False``): a truthy
        stand-in is not an observation. A next-open ``None`` is CONFIRMATION, never a
        trigger (the ordinary busy slot must keep reading native_unavailable).

        THE VERDICT IS THE OBSERVATION, NEVER THE WRITE: a failed latch write (a
        hostile ``__setattr__``) does not change the returned verdict; the write is
        attempted twice, the second through ``object.__setattr__`` (the
        ``observe_channel`` guard). Never raises an ordinary ``Exception``;
        ``KeyboardInterrupt`` / ``SystemExit`` propagate. Takes no lock (the caller
        runs inside ``Dispatcher.dispatch``, which holds ``self._lock``).
        """
        try:
            if run_raised is True:
                arm = "raised"
            elif close_returned is False and is_running_after_close is True:
                arm = "signature"
            elif open_check_failed is True:
                arm = "open_check"
            elif close_returned is not True:
                return TOOLS_SLOT_UNKNOWN
            else:
                return TOOLS_SLOT_CLEAR
        except Exception:  # noqa: BLE001 — a hostile stand-in is not an observation
            return TOOLS_SLOT_UNKNOWN
        # ---- THE ONLY TOOL-SLOT LATCH SITE (guarded; the verdict is fixed) ----
        try:
            self._tools_slot_wedged = True
            self._tools_slot_arm = arm
        except BaseException as _exc:  # noqa: BLE001 — hostile __setattr__; bypass it
            if not isinstance(_exc, Exception):
                raise
            try:
                object.__setattr__(self, "_tools_slot_wedged", True)
                object.__setattr__(self, "_tools_slot_arm", arm)
            except BaseException as _exc2:  # noqa: BLE001 — the verdict still stands
                if not isinstance(_exc2, Exception):
                    raise
        return TOOLS_SLOT_WEDGED

    def tools_slot_wedged_message(self) -> str:
        """The ONE tool-slot refusal message. ISSUES NO FILESYSTEM CALL OF ITS OWN.

        ``channel_dead_message``'s clone (the T-U17a allowlist: ``getattr``,
        ``isinstance``, ``str.strip``, ``str.format``; no import). The observation
        clause is selected by the RECORDED arm (``_tools_slot_arm``) -- an arm that
        is neither recorded value returns the ARM-NEUTRAL constant, so an Arm-2 latch
        never says "RAISED". ``workspace_root`` must be a NON-EMPTY str to be named; anything
        else selects the cannot-name form, into which no part of the rejected value
        is interpolated. Never raises an ordinary ``Exception``.
        """
        try:
            arm = getattr(self, "_tools_slot_arm", None)
            if arm == "raised":
                observation = _TOOLS_SLOT_OBS_RAISED
            elif arm == "signature":
                observation = _TOOLS_SLOT_OBS_SIGNATURE
            elif arm == "open_check":
                observation = _TOOLS_SLOT_OBS_OPEN_CHECK
            else:
                return TOOLS_SLOT_WEDGED_CANNOT_NAME_MESSAGE
            if arm == "open_check":
                named = _TOOLS_SLOT_OPEN_CHECK_NAMED_TEMPLATE
                cannot = _TOOLS_SLOT_OPEN_CHECK_CANNOT_NAME_TEMPLATE
            else:
                named = _TOOLS_SLOT_NAMED_TEMPLATE
                cannot = _TOOLS_SLOT_CANNOT_NAME_TEMPLATE
            root = getattr(self, "workspace_root", None)
            if isinstance(root, str) and root.strip():
                return named.format(observation=observation, root=root)
            return cannot.format(observation=observation)
        except Exception:  # noqa: BLE001 — the builder must never raise
            return TOOLS_SLOT_WEDGED_CANNOT_NAME_MESSAGE

    @property
    def app(self):
        """The live ``IZOSAPI_Application`` handle.

        Guards ``_closed`` / ``_app is None`` and raises ``SessionClosedError``
        BEFORE any .NET access, so a use-after-close yields a clean domain error
        rather than a raw remoting IPC traceback.

        CONTRACT: this property only guards the *closed* state — it returns
        a LIVE proxy. A subsequent member access on that proxy can still raise a
        raw ``System.Runtime.Remoting.RemotingException`` if the channel was
        poisoned while ``_closed`` is still ``False``. Callers MUST therefore route
        every engine call through ``Dispatcher.dispatch`` (or otherwise wrap it in
        ``map_dotnet_exception``), which classifies that raw .NET exception into a
        typed ``SessionClosedError`` envelope. Touching ``session.app`` /
        ``session.system`` directly and dereferencing the proxy outside dispatch
        forgoes that classification.
        """
        if self._closed or self._app is None:
            raise SessionClosedError("session is closed; no live engine handle")
        return self._app

    @property
    def system(self):
        """The engine's ``PrimarySystem`` (``IOpticalSystem``); same closed guard.

        Same contract as ``app``: the closed guard is BEFORE the .NET call,
        but ``self._app.PrimarySystem`` itself is a live remoting access that can
        raise a raw ``RemotingException`` on a poisoned-but-not-yet-flagged channel.
        Route through ``Dispatcher.dispatch`` so that raw exception is classified.
        """
        if self._closed or self._app is None:
            raise SessionClosedError("session is closed; no live engine handle")
        return self._app.PrimarySystem

    # ------------------------------------------------------------------ #
    # Lifecycle.
    # ------------------------------------------------------------------ #
    def open(self):
        """Open the engine session (idempotent). Returns ``self``.

        The open/connect critical section runs UNDER ``_lock`` so two
        concurrent opens can never both call ``CreateNewApplication()`` and spawn
        N>1 engines of OUR OWN (the N=1 discipline is OptiVibe's). A 2nd create from
        a SEPARATE process returns its own engine with its own PID; within ONE
        process two sessions can share an engine. The ownership logic below relies
        on neither. ``is_open`` is
        re-checked INSIDE the lock (double-checked) so the 2nd caller returns
        ``self`` without a 2nd create.

        Per attempt: capture a pre-create wall-clock instant + the baseline PID
        set -> create the app -> diff to capture EXACTLY our newly-spawned PID
        (only a PID whose ``create_time`` is at/after the pre-create
        instant is "ours"; an unrelated concurrent ``OpticStudio.exe`` is
        excluded) -> assert ``IsValidLicenseForAPI`` (else reap + retry).
        Retries up to ``max_connect_retries`` with backoff ``0.5 * 2**attempt``.
        The spawned PID is captured BEFORE the license check (the only post-create
        step that can raise) so a half-open engine is always reapable.

        Reentry guard: if THIS thread already holds ``_lock`` (we are nested
        inside a dispatch handler that re-entered ``open()``) AND the session is
        already open, return ``self`` (a harmless no-op) — we must NOT spawn a 2nd
        engine under the in-flight call (single-seat: a 2nd create would bind+poison
        the engine). If we own the lock but the session is NOT open, there is no
        live engine proxy in flight to corrupt, so this is the NEW-1 reentrant-open
        edge: fall through to ``_open_locked`` (the RLock permits the re-entry) and
        open the engine normally.
        """
        # Same-thread reentry from within a dispatch handler with the engine
        # already open — never spawn a 2nd engine. Idempotent no-op (return self).
        if self._lock_owned_by_current_thread() and self.is_open:
            return self

        # Fast path without taking the lock; the authoritative re-check is inside.
        if self.is_open:
            return self

        with self._lock:
            # Double-checked: another thread may have opened while we waited.
            if self.is_open:
                return self
            return self._open_locked()

    def _open_locked(self, _retry=None):
        """The open body, assumed to run while ``_lock`` is held.

        OPEN-TIME SLOT CHECK (wedge-at-open): after the commit, ``_open_slot_probe``
        opens and closes ONE batch ray trace on the fresh engine. Unhealthy on the
        first engine: ``_close_locked`` reaps it and this body runs ONCE more (the
        private ``_retry`` carries the first pass's baseline and pre-create instant, so
        the / provenance invariants hold across both
        engines). Unhealthy again: the latch (``observe_tools_slot``, arm
        ``open_check``) and the open still SUCCEEDS. A connect failure on the second
        engine raises from ``open()`` like any connect failure.

        The baseline PID set + the pre-create instant are captured EXACTLY
        ONCE, before the FIRST connect attempt — NOT re-snapshotted per retry. A
        retry re-snapshot would fold a survivor that attempt N spawned-but-failed-
        to-reap into attempt N+1's baseline (immunizing it from future reaping and
        dropping it from ``_tracked`` — a permanent orphan). Instead, across
        retries we ACCUMULATE (union) every engine PID we spawned into
        ``tracked_acc``; a PID spawned by a failed attempt that did NOT get reaped
        stays tracked (reapable) and never migrates into ``_baseline``.

        GATE B2 is the FIRST statement, and it is the load-bearing gate:
        this function owns the sole production ``CreateNewApplication()``, so
        putting the refusal HERE means no future edit to ``lazy.py`` — and no new
        caller of ``_open_locked`` — can re-open after an OBSERVED channel fault
        without deleting a line whose mutation a test pins. GATE A in
        ``Dispatcher.dispatch`` is an ordering guarantee; this one is structural.

        SCOPE: this refuses a fault OBSERVED on an ESTABLISHED session. A remoting
        error raised DURING an open is a CONNECT failure — the retry loop below
        catches it and retries, unchanged — because a create-time remoting
        error is not known to be terminal (the probe measured a create succeeding
        after a flavour-A poison) and latching there would change the
        highest-traffic path in the system.
        """
        if self._channel_dead:
            raise SessionChannelDeadError(self.channel_dead_message())
        zosapi = _bootstrap.load_zosapi()

        # Captured ONCE: the pre-spawn engine baseline and the pre-create
        # instant. Everything created at/after this instant that was NOT in this
        # baseline is OURS — for the WHOLE retry loop, not per attempt. The
        # baseline snapshot iterates all processes and can take time, so capture
        # ``pre_create_time`` AFTER it (closer to the actual create call) to keep
        # the "ours" provenance window as tight as possible.
        if _retry is not None:
            baseline = _retry["baseline"]
            baseline_pids = set(baseline.keys())
            pre_create_time = _retry["pre_create_time"]
        else:
            baseline = process_reaper.snapshot_engine_pids()
            baseline_pids = set(baseline.keys())
            pre_create_time = time.time()
        # the hang-watchdog §1.2: persist baseline + pre_create_time on the session
        # NOW (at the loop top), BEFORE any attempt — not only on a successful
        # commit. So _close_locked's _abandoned_connect_sweep can always re-diff
        # against the SAME baseline + create-time gate even when open() raised /
        # timed out. The success-commit path re-sets self._baseline (redundant but
        # harmless). (The baseline is the ONE pre-spawn set.)
        self._baseline = set(baseline_pids)
        self._connect_pre_create_time = pre_create_time
        # the hang-watchdog §4.2: a slow-but-not-timed-out open still leaves a
        # durable breadcrumb naming engine_open + elapsed.
        open_start = time.perf_counter()
        # Accumulator (union across attempts): every engine PID WE spawned, mapped
        # to its create_time. A failed attempt's un-reaped spawn stays here so it
        # remains reapable and is never confused with the baseline.
        tracked_acc = {}
        # A2: candidates whose parent could not be READ (transient
        # AccessDenied etc.). Grants NO kill authority; attribution is re-attempted
        # at commit and at every reap/close path, promoting only proven-ours.
        unresolved_acc = {}

        last_exc = None
        committed = False
        for attempt in range(self._max_connect_retries):
            app = None
            try:
                connection = zosapi.ZOSAPI_Connection()
                # the hang-watchdog §1.3: WATCHDOG the un-interruptible .NET create.
                # A timeout returns control after connect_timeout_s (the worker
                # leaks as a daemon) instead of hanging the whole MCP forever.
                status, value = _run_with_watchdog(
                    lambda: connection.CreateNewApplication(),
                    self._connect_timeout_s,
                )
                if status == "timeout":
                    raise SessionConnectTimeoutError(
                        "CreateNewApplication() exceeded "
                        f"connect_timeout_s={self._connect_timeout_s}s"
                    )
                if status == "error":
                    raise value  # re-raise the worker's .NET exception on this thread
                app = value
                if app is None:
                    raise SessionConnectError(
                        "CreateNewApplication() returned None — no engine acquired."
                    )

                # Capture OUR spawned PID BEFORE the license check (the next step
                # that can raise). Diff against the ONE captured baseline; only a
                # PID created at/after pre_create_time is ours, with a
                # small tolerance (NEW-2) so a real spawn whose reported create_time
                # rounds/skews fractionally before pre_create_time is not dropped.
                # PID capture stays on the CALLING thread (unchanged ordering).
                after = process_reaper.snapshot_engine_pids()
                spawned = self._attributable(process_reaper.diff_spawned(
                    baseline, after, min_create_time=pre_create_time
                ), unresolved=unresolved_acc)
                for pid, info in spawned.items():
                    tracked_acc.setdefault(pid, info.create_time)

                # the hang-watchdog §1.3: WATCHDOG the license read too — the probe
                # notes the license remoting read can itself wedge.
                lic_status, lic_val = _run_with_watchdog(
                    lambda: bool(app.IsValidLicenseForAPI),
                    self._connect_timeout_s,
                )
                if lic_status == "timeout":
                    raise SessionConnectTimeoutError(
                        "IsValidLicenseForAPI read exceeded "
                        f"connect_timeout_s={self._connect_timeout_s}s"
                    )
                if lic_status == "error":
                    raise lic_val
                if not lic_val:
                    # [measured: probe-180]: a process environment without
                    # WINDIR makes the engine read the licence as invalid. Name the cause
                    # (read-only; the environment is never patched). Kept short: the
                    # doctor clips the wrapped text at 240 characters.
                    if "WINDIR" not in os.environ:
                        raise SessionConnectError(_WINDIR_ABSENT_MESSAGE)
                    raise SessionConnectError(
                        "License is NOT valid for the ZOS-API (entitlement gap)."
                    )

                # Commit state only after the license check passed. The baseline is
                # the ONE pre-spawn set; tracked is the accumulated union of every
                # PID we spawned this open (this attempt + any prior un-reaped one).
                self._app = app
                # THE ONE CLEAR of the tool-slot latch -- a NEW engine is a
                # new slot [measured: R-6, a new session was the only recovering rung].
                # AFTER the licence check, on the line the handle is retained, so a
                # failed open attempt never reaches it; ``close()`` never clears it.
                self._tools_slot_wedged = False
                self._tools_slot_arm = None
                # Retain the connection: it carries ``IsAlive``, the one
                # liveness signal, and used to be dropped as a local.
                self._connection = connection
                self._closed = False
                self._app_close_attempted = False
                self._baseline = set(baseline_pids)
                self._retry_attribution(unresolved_acc, tracked_acc)
                self._tracked = dict(tracked_acc)
                self._unresolved.update(unresolved_acc)  # keep earlier opens' entries
                # The open COMMITTED, so the attribution window is CLOSED.
                # Left open it would let close() reap any engine another session
                # started after our open (never kill an engine we did not start). Only an abandoned/failed connect
                # keeps the window for ``_abandoned_connect_sweep``.
                self._connect_pre_create_time = None
                # Persist for cross-restart orphan reclaim. Best-effort:
                # a failed write means at worst a future MISSED reap, never a failed
                # open. ``_tracked`` is exactly the create-time-provenance-gated set we
                # legitimately spawned; the parent identity is captured HERE (the actual
                # MCP parent). The hard-kill path never reaches the clean-close
                # unrecord, so this surviving record is what the next boot reclaims.
                try:
                    import psutil as _psutil

                    from . import engine_ledger
                    parent_pid = os.getpid()
                    parent_ct = _psutil.Process(parent_pid).create_time()
                    now = time.time()
                    for pid, ct in self._tracked.items():
                        engine_ledger.record(engine_ledger.EngineRecord(
                            engine_pid=int(pid), engine_create_time=float(ct),
                            parent_pid=parent_pid, parent_create_time=float(parent_ct),
                            recorded_at=now))
                except Exception:  # noqa: BLE001 — ledger is best-effort; open() must never fail on it
                    pass
                # the hang-watchdog §4.2: durable breadcrumb on a slow-but-healthy
                # open (e.g. 18 s under a 30 s timeout). NEVER raises (_log is guarded).
                self._log_slow_open(open_start)
                committed = True
                break
            except Exception as exc:  # noqa: BLE001 — reap half-open + retry/backoff
                last_exc = exc
                # Reap whatever THIS attempt spawned. Re-diff (same provenance
                # gate) in case the PID only became enumerable after the failing
                # step; union into the accumulator so a PID can never slip the net.
                # The create_time gate keeps an unrelated concurrent
                # engine out of the reap set.
                spawned_after = self._attributable(process_reaper.diff_spawned(
                    baseline,
                    process_reaper.snapshot_engine_pids(),
                    min_create_time=pre_create_time,
                ), unresolved=unresolved_acc)
                for pid, info in spawned_after.items():
                    tracked_acc.setdefault(pid, info.create_time)
                self._retry_attribution(unresolved_acc, tracked_acc)
                self._unresolved.update(unresolved_acc)
                # Reap the FULL accumulated set against the ONE baseline. A PID a
                # prior attempt failed to reap is retried here and, if it survives
                # again, remains in tracked_acc (reapable) — it never folds into
                # baseline.
                self._reap_app(app, baseline_pids, dict(tracked_acc))
                # the hang-watchdog §1.4: FAIL-FAST on a connect TIMEOUT. A timeout
                # is a SYSTEMIC wedge (healthy open ~5 s) — retrying re-issues the
                # same wedging call (up to N*timeout dead time + N leaked workers).
                # So we re-raise the SAME SessionConnectTimeoutError (preserving its
                # family) WITHOUT falling into the retry/backoff. A prompt failure
                # (None / invalid-license / transient raise) STILL retries below.
                if isinstance(exc, SessionConnectTimeoutError):
                    # Catch a late orphan visible by now, then breadcrumb + re-raise.
                    self._connect_terminal_sweep(
                        baseline, pre_create_time, tracked_acc, unresolved_acc
                    )
                    self._log_slow_open(open_start, timed_out=True)
                    raise
                if attempt < self._max_connect_retries - 1:
                    time.sleep(0.5 * (2 ** attempt))

        if committed:
            # OUTSIDE the try: a failure here must never reap-and-retry the connect loop.
            return self._finish_open_with_slot_check(
                baseline, pre_create_time, first_pass=_retry is None)

        # the hang-watchdog §4.2: breadcrumb on BOTH terminal paths.
        # This is the EXHAUSTED-prompt-retries terminal raise (NOT a timeout — a timeout
        # fails fast earlier with timed_out=True). It is NOT a timeout, so timed_out=False:
        # _log_slow_open fires ONLY if elapsed > slow_call_threshold_s, the correct §4.2
        # semantics for a slow-but-not-timed-out exhausted open. NEVER raises (guarded).
        # L26: a fast exhausted open (e.g. prompt None each attempt, sub-threshold total)
        # emits NOTHING — the breadcrumb is gated on elapsed > threshold, not on the raise.
        self._log_slow_open(open_start, timed_out=False)
        raise SessionConnectError(
            f"ZOS-API connect failed after {self._max_connect_retries} attempts: "
            f"{last_exc}"
        )

    def _open_slot_probe(self):
        """``(healthy, outcome)`` for a fresh engine's Tools slot: healthy iff
        ``OpenBatchRayTrace()`` returns a tool AND its ``Close()`` returns the literal
        ``True``. Runs under the watchdog; None / a raise / a non-True Close / a timeout
        is "not healthy". NEVER raises."""
        # Bind THIS engine's app before the worker starts. A leaked worker that
        # resumes after a reopen must reach only the engine it was started for.
        # Only the plain attribute read happens here; ``PrimarySystem.Tools`` is a live
        # remoting access that can hang, so it is resolved INSIDE the watchdog worker.
        app = self._app

        def _probe():
            if app is None:
                return "none"
            tools = app.PrimarySystem.Tools
            tool = tools.OpenBatchRayTrace()
            if tool is None:
                return "none"
            return "ok" if tool.Close() is True else "close_not_true"
        try:
            status, value = _run_with_watchdog(_probe, self._open_slot_check_timeout_s)
        except Exception as exc:  # noqa: BLE001 - the probe must never raise
            return False, f"error:{type(exc).__name__}"
        if status == "timeout":
            return False, "timeout"
        if status == "error":
            return False, f"error:{type(value).__name__}"
        return value == "ok", value

    def _finish_open_with_slot_check(self, baseline, pre_create_time, *, first_pass):
        """Run the open-time slot check on the engine just committed; reopen once on
        the first engine; latch (arm ``open_check``) if the second is also unhealthy.
        Returns ``self``. The check and its recording never raise."""
        t0 = time.perf_counter()
        try:
            healthy, outcome = self._open_slot_probe()
        except Exception as exc:  # noqa: BLE001
            healthy, outcome = False, f"error:{type(exc).__name__}"
        try:
            self._open_slot_check = {
                "attempt": 1 if first_pass else 2, "healthy": bool(healthy),
                "outcome": outcome,
                "ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "reopened": not first_pass}
        except Exception:  # noqa: BLE001
            pass
        if healthy:
            return self
        if first_pass:
            # Reap THIS engine, then open once more against the SAME baseline and
            # pre-create instant: a survivor of a failed reap is still visible to the
            # second pass's diff, so it stays tracked and never folds into the baseline.
            app1, conn1 = self._app, self._connection
            self._close_locked(watch_close_s=self._open_slot_check_timeout_s)
            # Open a second engine only once the first is CONFIRMED gone. A
            # survivor we cannot see in the next snapshot would otherwise be an
            # orphan beside engine 2. Refuse instead: keep it tracked, keep its
            # ledger record, keep the session on it, and latch.
            survivors = self._unconfirmed_teardown()
            if survivors:
                self._restore_after_unconfirmed_teardown(app1, conn1, survivors)
                self.observe_tools_slot(run_raised=False, close_returned=None,
                                        is_running_after_close=None,
                                        open_check_failed=True)
                return self
            # Teardown CONFIRMED: only now drop the replaced engine's ledger records.
            try:
                from . import engine_ledger
                engine_ledger.unrecord([int(p) for p in self._tracked.keys()])
            except Exception:  # noqa: BLE001 - best-effort hygiene
                pass
            return self._open_locked(_retry={
                "baseline": baseline, "pre_create_time": pre_create_time})
        self.observe_tools_slot(run_raised=False, close_returned=None,
                                is_running_after_close=None, open_check_failed=True)
        return self

    def _unconfirmed_teardown(self):
        """PIDs of the engine just closed that are still alive after the reap. A PID
        we track or hold unresolved counts; a failed poll counts as alive.
        NEVER raises."""
        try:
            pids = list(self._tracked.keys()) + list(self._unresolved.keys())
            if not pids:
                return []
            gone, _secs = process_reaper.poll_pids_gone(pids, timeout_s=0.5)
            return [] if gone else pids
        except Exception:  # noqa: BLE001
            return list(self._tracked.keys())

    def _restore_after_unconfirmed_teardown(self, app, connection, survivors):
        """The first engine could not be confirmed gone: undo the close bookkeeping so
        the session still owns it (``close()`` will reap it later) and its ledger
        record survives (it is never removed on this path). NEVER raises."""
        self._app = app
        self._connection = connection
        self._closed = False
        # Its application close was already attempted (bounded); close() must not
        # issue a second, unbounded one.
        self._app_close_attempted = True
        self._log(f"ZemaxSession: engine pid(s) {survivors} not confirmed gone after the "
                  "open-time reopen teardown; no second engine is started.",
                  intent="engine_open", call="open")

    def _attributable(self, spawned, *, log=True, unresolved=None):
        """: the SUBSET of ``spawned`` ({pid: ProcInfo}) this process can
        attribute to itself -- PARENT PID == ``os.getpid()``. The ONE predicate every
        provenance-window reap goes through, so the sites cannot drift. A foreign or
        unreadable parent is excluded (never kill an engine we cannot prove is ours) and, when ``log``,
        disclosed as UNATTRIBUTED. NEVER raises."""
        ours = {}
        try:
            me = os.getpid()
            for pid, info in spawned.items():
                parent = _engine_parent_pid(pid)
                if parent == me:
                    ours[pid] = info
                elif parent is None and unresolved is not None:
                    # Unreadable, not foreign: remember it (NO kill authority) so
                    # attribution can be retried instead of dropping our own engine.
                    unresolved[pid] = getattr(info, "create_time", 0.0)
                elif log:
                    self._log(
                        f"ZemaxSession: UNATTRIBUTED ENGINE pid={pid} "
                        f"create_time={getattr(info, 'create_time', '?')} -- NOT "
                        f"reaped (parent is not this process or unreadable; possibly "
                        f"a concurrent session's engine)."
                    )
        except Exception:  # noqa: BLE001 -- attribution must never break open/close
            pass
        return ours

    def _retry_attribution(self, unresolved, into, *, log=False):
        """Re-read the parent of each unresolved candidate: proven-ours moves into
        ``into`` ({pid: create_time}); a readable foreign parent is dropped; a still
        unreadable one stays in ``unresolved`` (logged UNATTRIBUTED when ``log``,
        never reaped). NEVER raises."""
        try:
            me = os.getpid()
            for pid, ct in list(unresolved.items()):
                parent = _engine_parent_pid(pid)
                if parent == me:
                    into.setdefault(pid, ct)
                    unresolved.pop(pid, None)
                elif parent is not None:
                    unresolved.pop(pid, None)
                elif log:
                    self._log(
                        f"ZemaxSession: UNATTRIBUTED ENGINE pid={pid} "
                        f"create_time={ct} -- parent still unreadable at close; "
                        f"NOT reaped."
                    )
        except Exception:  # noqa: BLE001 -- attribution retry must never break teardown
            pass

    def _resolve_unresolved(self):
        """Close-time retry: promote proven-ours unresolved engines into ``_tracked``
        (so they are reaped and un-recorded), drop foreign, log the rest."""
        promoted = {}
        self._retry_attribution(self._unresolved, promoted, log=True)
        self._tracked.update(promoted)
        self._rebased.update(promoted)
        return promoted

    def _reap_baseline(self):
        """Baseline for reaping ``_tracked``: the session baseline minus PIDs promoted
        from ``_unresolved`` (their own capture-time baseline already excluded them)."""
        return set(self._baseline) - self._rebased

    def _log_slow_open(self, open_start, *, timed_out=False):
        """Durable breadcrumb (§4.2): log ``engine_open`` + elapsed when the open
        took longer than ``slow_call_threshold_s`` (or ALWAYS on a timeout). Reuses
        the existing never-raise ``self._log`` seam. NEVER raises.

        L26: this only READS perf_counter + a session attr and writes via _log
        (guarded). It never touches _lock, the engine, or _app.
        """
        try:
            elapsed = time.perf_counter() - open_start
            threshold = getattr(self, "slow_call_threshold_s", 60.0) or 60.0
            if timed_out or elapsed > threshold:
                self._log(
                    f"ZemaxSession: engine_open {'TIMED OUT' if timed_out else 'SLOW'} "
                    f"after {elapsed:.1f}s (threshold {threshold:.1f}s).",
                    intent="engine_open", call="open",
                )
        except Exception:  # noqa: BLE001 — breadcrumb must never break open()
            pass

    def _connect_terminal_sweep(
        self, baseline, pre_create_time, tracked_acc, unresolved=None
    ):
        """One final provenance-gated re-diff + force-reap on the connect-timeout
        exit (the hang-watchdog §1.5, Layer 1). Catches a late orphan that became
        enumerable between the last per-attempt re-diff and the raise. NEVER raises.

        L26 — what it OWNS: every kill routes through ``_force_reap`` ->
        ``terminate_tracked`` (baseline + create_time gated), so a foreign/baseline
        or pre-create engine is NEVER touched (L22). The whole body is guarded so a
        sweep failure can never break the fail-fast raise.
        """
        try:
            spawned = self._attributable(process_reaper.diff_spawned(
                baseline,
                process_reaper.snapshot_engine_pids(),
                min_create_time=pre_create_time,
            ), unresolved=unresolved)
            for pid, info in spawned.items():
                tracked_acc.setdefault(pid, info.create_time)
            if unresolved is not None:
                self._retry_attribution(unresolved, tracked_acc)
                self._unresolved.update(unresolved)
            self._force_reap(dict(tracked_acc), set(baseline.keys()))
        except Exception:  # noqa: BLE001 — terminal sweep must never break the raise
            pass

    def _abandoned_connect_sweep(self):
        """Backstop (the hang-watchdog §1.5, Layer 2): re-diff live engine PIDs
        against the SESSION's persisted baseline + pre_create_time and force-reap
        any own-spawn a late worker leaked AFTER open() returned. The catch-all for
        a late orphan enumerable only at close time. NEVER raises.

        L26 — what it OWNS: ``self._connect_pre_create_time is None`` => no open was
        ever attempted => no-op (never sweeps a never-opened session). ALREADY-RESOLVED
        build-time point 1: ``diff_spawned`` keys on the ``before`` mapping's KEYS
        only and never dereferences its values (process_reaper.py:123), so we pass
        the persisted ``self._baseline`` SET directly as ``before``. Every kill
        routes through ``_force_reap`` -> ``terminate_tracked`` (baseline +
        create_time gated): a foreign/baseline or pre-create engine is NEVER touched
        (L22). PIDs already in ``self._tracked`` are excluded (the normal-close reap
        already handled them).

        — two more gates: (1) a COMMITTED open clears
        ``_connect_pre_create_time`` so this is a no-op for a session whose open
        succeeded (only a failed/timed-out connect keeps the window); (2) a candidate
        is reaped only if its PARENT PID is this process (``_engine_parent_pid``); an
        unreadable or foreign parent is NOT reaped and is disclosed below.
        """
        try:
            if self._connect_pre_create_time is None:
                return  # never attempted an open -> nothing to sweep
            # diff_spawned keys on `before` membership only (process_reaper.py:123) —
            # pass the persisted baseline SET directly (no {pid: None} dict needed).
            spawned = process_reaper.diff_spawned(
                self._baseline,
                process_reaper.snapshot_engine_pids(),
                min_create_time=self._connect_pre_create_time,
            )
            # Create-time + baseline prove a PID's identity, not its
            # OWNERSHIP. Reap only a candidate whose PARENT is this process (the
            # python that called CreateNewApplication spawned it); an unreadable
            # parent is NOT reaped (fail safe toward not killing) and falls into
            # the unattributed-disclosure loop below.
            late = {
                pid: info.create_time
                for pid, info in self._attributable(
                    {p: i for p, i in spawned.items() if p not in self._tracked},
                    log=False,  # the disclosure loop below names every survivor
                    unresolved=self._unresolved,  # retained, no kill authority
                ).items()
            }
            if late:
                self._force_reap(late, set(self._baseline))
            # RECORD-ONLY: disclose any engine PID that
            # IS in our create-time provenance window (the diff_spawned result: post-
            # pre_create_time, not in self._baseline) but SURVIVED this sweep — i.e. it
            # was NOT among the PIDs this sweep reaped (NOT in ``late``, e.g. because a
            # later non-latching reopen overwrote the per-session baseline so a prior
            # open's late orphan can no longer be reaped here). We do NOT KILL it:
            # L22 — an un-attributable engine might be the user's concurrent OpticStudio.
            # We RECORD a durable breadcrumb naming the PID + create_time so the leak is
            # never silent (the deferred in-process reap is a known follow-up). L26: this
            # branch owns NO kill path — it only reads the diff + writes one _log line
            # per surviving un-attributable PID; the only mutation is the durable log.
            # A committed open clears the window, so this loop runs only for an
            # open that never committed; a prior open's late orphan is then not logged here.
            for pid, info in spawned.items():
                if pid in late:
                    continue  # already targeted by this sweep's reap above
                self._log(
                    f"ZemaxSession: UNATTRIBUTED LATE ENGINE pid={pid} "
                    f"create_time={getattr(info, 'create_time', '?')} — NOT reaped "
                    f"(un-attributable; possibly a concurrent user engine)."
                )
        except Exception:  # noqa: BLE001 — close-time sweep must never break teardown
            pass

    def close(self):
        """Close the engine session (idempotent; NEVER raises in normal use).

        Acquires ``_lock`` (so a dispatch in flight finishes first), then:
        ``CloseApplication()`` in try/except (a double-close raises
        ``RemotingException`` — swallowed), flips ``_closed``,
        PID-polls for the async teardown, and force-reaps any straggler PID via
        the L22 guard.

        Reentry guard: if THIS thread already holds ``_lock`` (we are nested
        inside a dispatch handler that called ``session.close()`` mid-call), do NOT
        run the destructive ``_close_locked()`` — the RLock would otherwise let it
        flip ``_closed`` / call ``CloseApplication()`` / null ``_app`` WHILE the
        in-flight engine call is still using that proxy (the BUG-2 race on the
        synchronous path). A handler closing the engine it is being dispatched on,
        mid-call, is a programming error: raise ``SessionMisuseError`` so it
        surfaces loudly. Dispatch's never-raise envelope catches it (the server
        still returns a clean error envelope, it does NOT crash). The atexit /
        SIGTERM paths do NOT go through here — they use ``_close_nonblocking``,
        which already PID-only-reaps on same-thread ownership.
        """
        if self._lock_owned_by_current_thread():
            raise SessionMisuseError(
                "close() must not be called from within a tool handler "
                "(it would tear the engine down mid-dispatch); the session is "
                "closed by its owner, not by a dispatched call."
            )
        with self._lock:
            self._close_locked()

    def _close_locked(self, *, watch_close_s=None):
        """The close body, assumed to run while ``_lock`` is held.

        ``watch_close_s`` (the open-time reopen path only): run ``CloseApplication``
        under the watchdog for that many seconds and, on a timeout, carry on to the PID
        teardown below. Every other caller keeps the direct, unwatched call."""
        if self._closed:
            # Idempotent for the engine handle (no 2nd CloseApplication), but PID-only
            # recovery of retained unresolved identities must survive a first close.
            self._force_reap(self._resolve_unresolved(), self._reap_baseline())
            return
        app = self._app
        # Flip closed FIRST so any concurrent app/system access guards out cleanly
        # even though CloseApplication is async.
        self._closed = True
        if app is not None and not self._app_close_attempted:
            try:
                if watch_close_s is None:
                    app.CloseApplication()
                else:
                    # A leaked worker on a timeout is harmless: the PID reap below
                    # is what ends the engine.
                    _run_with_watchdog(app.CloseApplication, watch_close_s)
            except Exception:  # noqa: BLE001 — double-close / transport-loss is fine
                pass
        self._resolve_unresolved()
        self._reap_tracked()
        # the hang-watchdog §1.5 Layer 2: AFTER the normal tracked-reap, sweep for a
        # LATE orphan a leaked connect-worker may have spawned after open() returned
        # (the close-time backstop). NEVER raises; no-op if no open was attempted.
        self._abandoned_connect_sweep()
        # Drop our ledger records on clean close — a clean restart must
        # find nothing to reclaim. Best-effort; NEVER raises. (The boot gate would
        # already refuse a dead engine via engine_identity_ok, so this is hygiene, not
        # a correctness dependency.) The hard-kill path deliberately never reaches here
        # — that is the whole point; the record survives so the next boot
        # reclaims.
        # The open-time reopen path (watch_close_s) defers this until its teardown is
        # confirmed, so an unconfirmed survivor keeps its record.
        if watch_close_s is None:
            try:
                from . import engine_ledger
                engine_ledger.unrecord([int(p) for p in self._tracked.keys()])
            except Exception:  # noqa: BLE001 — unrecord is best-effort hygiene; never raise
                pass
        self._app_close_attempted = False
        self._app = None
        # Drop the retained connection alongside the handle. ``_channel_dead`` is
        # DELIBERATELY NOT cleared here: close() nulls ``_app``, which
        # makes ``is_open`` False, so clearing the latch would re-open the
        # close-then-dispatch back door into a new engine.
        self._connection = None

    def _record_reap_failure(self, result):
        """Record + log a non-successful reap so a survivor is never silent.

        ``result`` is a ``ReapResult`` whose ``ok`` is ``False`` (access_denied /
        refused_pid_reuse / refused_baseline / still-alive). It is appended to the
        ``reap_failures`` ledger AND emitted to the logger/stderr. NEVER raises.
        """
        try:
            self.reap_failures.append(result)
            # NEW-5: bound the ledger — drop the oldest beyond the cap so a
            # long-lived, repeatedly-failing session cannot grow it without limit.
            overflow = len(self.reap_failures) - self._REAP_FAILURES_MAX
            if overflow > 0:
                del self.reap_failures[:overflow]
        except Exception:  # noqa: BLE001 — ledger append must never break teardown
            pass
        msg = (
            f"ZemaxSession: reap of pid={getattr(result, 'pid', '?')} did NOT "
            f"succeed (action={getattr(result, 'action', '?')}): "
            f"{getattr(result, 'detail', '')} — possible surviving engine."
        )
        self._log(msg)

    def _log(self, msg, *, intent="reap_failure", call="terminate_tracked"):
        """Best-effort log to the session logger if present, else stderr. NEVER raises.

        Uses the ``InteractionLog.log`` audit seam (keyword-only) when a logger
        is wired so a surviving-orphan event lands in the durable corpus; falls
        back to stderr otherwise. The logger itself never raises (it drops + notes
        stderr), but the call is still guarded so teardown can never break.

        ``intent``/``call`` label the durable row. The defaults are the reap-failure
        labels every pre-existing caller relied on; ``_log_slow_open`` passes
        ``engine_open``/``open`` so its breadcrumb is no longer filed as a reap
        failure. The other breadcrumbs routed through here (channel
        dead, unattributed late engine, orderly close skipped) still carry the
        defaults -- a dated note on the ticket lists them.
        """
        try:
            logger = self._logger
            if logger is not None and hasattr(logger, "log"):
                logger.log(intent=intent, call=call, args=msg)
                return
        except Exception:  # noqa: BLE001 — fall through to stderr
            pass
        try:
            print(msg, file=sys.stderr)
        except Exception:  # noqa: BLE001 — logging must never break teardown
            pass

    def _force_reap(self, tracked, baseline):
        """Poll then force-reap a tracked PID set; record any failed reap.

        Returns nothing; surviving/refused PIDs are routed through
        ``_record_reap_failure`` (logged + appended to ``reap_failures``). NEVER
        raises. A PID that simply exited (already_gone/no_such_process) is success.
        """
        if not tracked:
            return
        gone, _secs = process_reaper.poll_pids_gone(
            list(tracked.keys()), timeout_s=self._close_poll_timeout_s
        )
        if gone:
            return
        # Async close did not finish in time -> force-reap each tracked PID,
        # guarded against baseline + PID-reuse. HONOR the ReapResult: a reap that
        # did NOT succeed means a PID may still be alive — never silently claim
        # success.
        for pid, create_time in tracked.items():
            result = process_reaper.terminate_tracked(
                pid, create_time, baseline_pids=baseline
            )
            if result is not None and not getattr(result, "ok", False):
                self._record_reap_failure(result)

    def _reap_tracked(self):
        """PID-poll the tracked spawn(s); force-reap any straggler (L22)."""
        self._force_reap(dict(self._tracked), self._reap_baseline())

    def _reap_app(self, app, baseline, tracked):
        """Reap a half-open engine during a failed ``open()`` attempt."""
        if app is not None:
            try:
                app.CloseApplication()
            except Exception:  # noqa: BLE001 — best-effort reap of a half-open engine
                pass
        self._force_reap(dict(tracked), baseline)

    # ------------------------------------------------------------------ #
    # Non-blocking close paths (atexit / SIGTERM): never deadlock on dispatch.
    # ------------------------------------------------------------------ #
    def _close_nonblocking(self, *, acquire_timeout_s: float = 2.0):
        """Close via a NON-blocking lock acquire (atexit / SIGTERM safe).

        If the lock IS acquired, run the full orderly ``_close_locked()`` (mutates
        ``_app`` / ``_closed`` + reaps) under the lock.

        If the lock CANNOT be acquired (a dispatch is in flight holding it), DO NOT
        run the mutating teardown unsynchronized (BUG-2): mutating ``_app`` /
        ``_closed`` + driving ``CloseApplication()`` would race the in-flight
        remoting call on the same engine. Instead do a best-effort reap-BY-PID ONLY
        — ``poll_pids_gone`` + ``terminate_tracked`` touch the OS process, NOT the
        shared .NET proxy / ``_app`` / ``_closed`` state — and log that the orderly
        close was skipped. NEVER raises.

        NEW-1 interaction: ``_lock`` is now an ``RLock``. A plain timeout-acquire
        would re-enter SUCCESSFULLY if THIS thread already holds the lock — i.e. a
        SIGTERM/atexit firing on the SAME thread that is mid-dispatch — and then
        run the destructive orderly close UNDER the in-flight call (the exact
        BUG-2 race). So we FIRST check ``_lock._is_owned()``: if this thread
        already holds it, treat it like the "held by a dispatch" case (PID-only
        reap), NOT a clean orderly close. Only when this thread does NOT hold the
        lock do we attempt the timeout-acquire; failing it (another thread holds
        it) also falls back to the PID-only reap.
        """
        already_owned = self._lock_owned_by_current_thread()
        acquired = False
        if not already_owned:
            acquired = self._lock.acquire(timeout=acquire_timeout_s)
        try:
            if acquired:
                self._close_locked()
            else:
                # Lock held by an in-flight dispatch (another thread), or re-entered
                # on this thread mid-dispatch (already_owned): NEVER mutate
                # _app/_closed or call CloseApplication() unsynchronized. Reap by
                # PID only.
                self._log(
                    "ZemaxSession: orderly close skipped (a dispatch holds the "
                    "lock); doing a best-effort PID-only reap without touching the "
                    "engine proxy or close state."
                )
                self._reap_tracked_pids_only()
        except Exception:  # noqa: BLE001 — shutdown path must never raise
            pass
        finally:
            if acquired:
                self._lock.release()

    def _lock_owned_by_current_thread(self) -> bool:
        """True if the CURRENT thread already holds ``_lock`` (RLock re-entry probe).

        ``threading.RLock`` exposes ``_is_owned()`` (used internally by
        ``Condition``); it is stable across CPython. Guarded with a ``getattr``
        fallback so a future lock type without it degrades to ``False`` (the
        timeout-acquire path then governs, which is the pre-RLock behaviour).
        """
        is_owned = getattr(self._lock, "_is_owned", None)
        if is_owned is None:
            return False
        try:
            return bool(is_owned())
        except Exception:  # noqa: BLE001 — probe must never break teardown
            return False

    def _reap_tracked_pids_only(self):
        """Best-effort reap of tracked PIDs WITHOUT touching shared proxy/close state.

        Used only on the unsynchronized shutdown path (BUG-2) when the lock could
        not be acquired. Reads a snapshot of ``_tracked`` / ``_baseline`` and
        force-reaps stragglers by PID; it does NOT read/write ``_app`` or
        ``_closed`` and does NOT call ``CloseApplication()``. NEVER raises.
        """
        try:
            self._resolve_unresolved()
            self._force_reap(dict(self._tracked), self._reap_baseline())
        except Exception:  # noqa: BLE001 — shutdown reap must never raise
            pass

    def _atexit_close(self):
        """Unconditional atexit reaper (standing order L22). NEVER raises."""
        try:
            self._close_nonblocking()
        except Exception:  # noqa: BLE001
            pass

    def _install_sigterm_handler(self):
        """Install a SIGTERM handler that closes the session (opt-in only)."""
        import signal

        prev = signal.getsignal(signal.SIGTERM)

        def _handler(signum, frame):
            self._close_nonblocking()
            # Chain to a previously installed callable handler, if any.
            if callable(prev) and prev not in (signal.SIG_DFL, signal.SIG_IGN):
                prev(signum, frame)

        signal.signal(signal.SIGTERM, _handler)

    # ------------------------------------------------------------------ #
    # Context manager.
    # ------------------------------------------------------------------ #
    def __enter__(self):
        return self.open()

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
