"""server.py — the reference-layer dispatch core (NO mcp import).

Re-implemented (NOT imported) from the harness ``server.py`` so the reference
package has zero cross-package coupling. The differences from the harness core
are deliberate and locked (§5):

- ``ToolSpec`` carries a ``kind`` discriminator (default ``'operand'``) reserved
  so the future four-enum ``lookup_operand`` cannot silently overwrite this one
  in ``load_manifest``'s last-wins ``{name: spec}`` dict (§1 manifest collision).
- The ref ``Dispatcher`` is SESSION-FREE: it opens/holds the catalog DB
  connection and threads it as POSITIONAL arg-0 to ``spec.handler(conn, params)``
  — the FORWARD analog of the harness session-as-arg-0 (PIN 4). There is no
  engine, no lock, no .NET classification — a handler answers from the threaded
  DB connection, never a module-global.

``mcp`` is NOT imported here, and this package has no MCP adapter of its own: the
single OptiVibe MCP facade lives in the HARNESS (``optivibe_harness.server_mcp``),
which composes this ``Dispatcher`` in-process. The dispatch envelope NEVER raises
out to the caller.
"""
import difflib
import importlib
import json
import os
import sqlite3
import sys
from dataclasses import dataclass, field
from typing import Callable, Dict, Tuple

from . import _paths, catalog_build, glass_build, manual_build, tolerance_build
from ._envelope import error_envelope
from .errors import ReferenceLayerError, ToolParamError, UnknownToolError

# A baked catalog JSON that EXISTS but is truncated / corrupt / stale-schema / a
# valid-JSON WRONG-SHAPE must degrade to ``operand_catalog_unavailable`` (the verbatim-local build
# amendment-1 finding 10 + external F2), NOT crash ``Dispatcher.__init__``. This is
# the SCOPED corruption set — the same fail-loud spirit as the ``isfile``-else-``None``
# absence guard, but for a present file whose CONTENT cannot build a catalog.
# Deliberately still NARROW (NOT a bare ``Exception``, never ``BaseException``):
# OSError (I/O), sqlite3.Error (bad DB build), json.JSONDecodeError (non-JSON bytes),
# ValueError (malformed shape — ``_validate_catalog_shape`` raises this for the
# well-formed cases first). F2 BROADENS it with KeyError/TypeError/AttributeError as a
# BELT so ANY residual wrong-shape corruption (``{}`` -> KeyError, ``[]`` -> TypeError,
# ``{"rows":"str"}`` -> AttributeError) degrades rather than crashes. SCOPED to
# ``_safe_open_catalog`` (which wraps ONLY the ``opener``/``build_db`` call) — the
# handler-dispatch path is a SEPARATE ``except BaseException`` in ``dispatch`` that
# still classifies a real handler ``KeyError`` as ``internal`` (never swallowed here).
# ``open_manual_corpus`` and ``open_glass_catalog`` are now wrapped too:
# every non-injected OPEN in ``Dispatcher.__init__`` runs through the belt (an
# absent optional JSON short-circuits to ``None`` with no open at all), which
# degrades ONE plane to ``None`` when its opener raises one of the LISTED types below
# (corruption / unreadable file), and the WARN names that plane's own
# ``*_unavailable`` family. The belt is NOT a catch-all: an opener raising a type
# OUTSIDE this tuple still propagates out of ``__init__`` BY DESIGN. The one
# deliberate such raise is a CALLER-CONTRACT refusal, not corruption:
# ``glass_build.build_glass_db`` raises ``RuntimeError`` when an explicit
# persistent ``glass_db_path`` already holds a ``glass`` table (the build is
# one-shot). Production constructs ``Dispatcher()`` with no ``glass_db_path``, so it
# never reaches that raise. Do NOT add ``RuntimeError`` here: it would also swallow
# opener programming defects.
_CATALOG_OPEN_DEGRADE_ERRORS = (
    OSError, sqlite3.Error, json.JSONDecodeError, ValueError,
    KeyError, TypeError, AttributeError,
)


def _safe_open_catalog(opener, *args, _what="catalog",
                       _family="operand_catalog_unavailable"):
    """Open a catalog via ``opener(*args)``; degrade a corrupt file to ``None``.

    Returns the connection, or ``None`` if ``opener`` raised one of the scoped
    corruption / unreadable-file types in ``_CATALOG_OPEN_DEGRADE_ERRORS`` (finding
    10 / F2). Any OTHER raised type propagates unchanged BY DESIGN — notably a
    caller-contract refusal such as ``glass_build``'s ``RuntimeError`` (a reused persistent
    ``glass_db_path``), which is not corruption. The degrade reason is written to stderr (never swallowed
    silently) so a present-but-corrupt catalog is diagnosable; the caller's ``None``
    conn then answers ``_family`` at dispatch time (``operand_catalog_unavailable``
    for the merit/tolerance catalogs, ``corpus_unavailable`` for the manual corpus,
    ``glass_catalog_unavailable`` for the glass catalog). The broadened tuple is safe
    ONLY because this wrapper wraps EXCLUSIVELY the open/build_db call, never handler
    dispatch (a real handler bug still surfaces via ``dispatch``).
    """
    try:
        return opener(*args)
    except _CATALOG_OPEN_DEGRADE_ERRORS as exc:  # scoped: corrupt/truncated/stale
        print(
            f"WARN: {_what} present but unreadable "
            f"({type(exc).__name__}: {exc}) — degrading to "
            f"{_family}",
            file=sys.stderr,
        )
        return None


def _safe_error_text(exc) -> str:
    """Build a ``"{Type}: {message}"`` error string that NEVER raises.

    Mirrors the harness guard: the never-raise envelope must not itself raise if
    a handler exception's ``__str__`` raises.
    """
    try:
        type_name = type(exc).__name__
    except Exception:  # noqa: BLE001 — even type(exc).__name__ must not escape
        type_name = "?"
    try:
        message = str(exc)
    except Exception:  # noqa: BLE001 — exc.__str__ raised
        try:
            message = repr(exc)
        except Exception:  # noqa: BLE001 — repr raised too
            message = None
    if message is None:
        return f"{type_name}: <unprintable exception message>"
    return f"{type_name}: {message}"


@dataclass(frozen=True)
class ToolSpec:
    """A dispatchable reference tool: name, handler, required params, kind.

    ``kind`` is the reserved discriminator (§1): the narrowed operand tool is
    ``kind='operand'``; the eventual four-enum tool would register a distinct
    kind so the manifest's last-wins dict does not silently overwrite it.
    """

    name: str
    handler: Callable
    required_params: Tuple[str, ...] = field(default_factory=tuple)
    description: str = ""
    kind: str = "operand"
    # Per-param JSON-Schema type map. EVERY param the handler reads
    # (required AND optional) -> its JSON type token (number/integer/string). OPTIONAL
    # by default (empty) so a spec without it still loads; the harness MCP adapter
    # emits a typed inputSchema from it and falls back to the legacy all-string schema
    # when it is empty (optivibe_harness.server_mcp._build_input_schema). Mirrors
    # harness ToolSpec:78.
    param_types: Dict[str, str] = field(default_factory=dict)


# Tool modules exposing a ``TOOL_SPECS`` tuple of ToolSpecs.
_MULTI_SPEC_MODULES = (
    "optivibe_reference.tools.lookup_operand",
    "optivibe_reference.tools.search_reference",
    "optivibe_reference.tools.lookup_glass",
    "optivibe_reference.tools.find_glasses",
    "optivibe_reference.tools.find_glass_pair",
)

# The ``ToolSpec.kind`` that routes a handler to the gitignored manual-corpus
# connection (vs. the operand / glass catalog connections). Every other kind gets
# the catalog connection threaded as arg-0.
_MANUAL_RAG_KIND = "manual_rag"

# The ``ToolSpec.kind`` that routes a handler to the glass catalog connection (a
# DISTINCT keyed table, NOT the operand table). The glass conn is built from the
# USER-BUILT ``glass_catalog.json`` (scripts/build_glass_catalog.py, derived from
# the user's licensed install) — like the manual corpus it is OPTIONAL: absent on
# a fresh clone until the user runs the build, or present but unreadable, the conn
# degrades to None and glass requests answer a typed ``glass_catalog_unavailable``
# envelope.
_GLASS_KIND = "glass"

# The ``ToolSpec.kind`` for the operand tool. ``domain`` is an ORTHOGONAL runtime
# sub-selector WITHIN this kind (merit vs tolerance) — a different axis from
# ``kind`` (the static structural discriminator), never conflated.
_OPERAND_KIND = "operand"
# The default operand domain when a caller omits ``domain`` — the byte-identical
# merit path (every existing caller and all 30 regression cases pass no domain key).
_DEFAULT_DOMAIN = "merit"


def load_manifest():
    """Build the default tool manifest via importlib (avoids an import cycle).

    Imports each tool module and collects its ``TOOL_SPECS`` tuple, returning
    ``{name: ToolSpec}``. Last-wins on name collision — the ``kind`` field is the
    reserved guard against the future four-enum tool silently clobbering this one.
    """
    manifest = {}
    for mod_name in _MULTI_SPEC_MODULES:
        module = importlib.import_module(mod_name)
        for spec in module.TOOL_SPECS:
            manifest[spec.name] = spec
    return manifest


class Dispatcher:
    """Routes a reference tool request to its handler; ``dispatch()`` never raises.

    The never-raise contract covers REQUEST DISPATCH only. Construction
    (``__init__``) can raise by design on a caller-contract refusal (a reused
    persistent ``glass_db_path``); see below.

    SESSION-FREE: the dispatcher opens/holds FOUR DB connections and threads the
    correct one as POSITIONAL arg-0 to every handler (PIN 3) — by ``spec.kind``, and
    for the operand kind by its ``domain`` sub-selector. The handler answers from
    connection, never a module-global (§5).

    - merit operand catalog: built from the GITIGNORED, user-built
      ``operand_catalog.json``; OPTIONAL (absent -> ``None``);
    - tolerance operand catalog: built from the GITIGNORED, user-built
      ``tolerance_operand_catalog.json``; OPTIONAL (absent -> ``None``);
    - manual corpus: the GITIGNORED, locally-built ``.db``; OPTIONAL (its opener
      returns ``None`` when absent or incomplete);
    - glass catalog: built from the GITIGNORED, user-built ``glass_catalog.json``;
      OPTIONAL (absent -> ``None``).

    Every non-injected open runs through ``_safe_open_catalog``, so a present but
    unreadable file (one of the listed corruption/unreadable error types) degrades
    that ONE connection to ``None``; a caller-contract refusal outside that set
    still raises. A ``None`` connection never reaches a handler: dispatch
    answers ``operand_catalog_unavailable`` (domain-carried) / ``corpus_unavailable``
    / ``glass_catalog_unavailable`` BEFORE the handler is called, and a generic
    ``None`` branch covers any other kind.
    """

    def __init__(self, manifest=None, db_path=":memory:", conn=None,
                 manual_conn=None, manual_db_path=None,
                 glass_conn=None, glass_db_path=None,
                 tolerance_conn=None, tolerance_db_path=None):
        # The catalog connection is the FORWARD analog of the harness session: it
        # is arg-0 to the operand handlers. Built from the baked catalog JSON unless
        # an explicit connection is injected (tests inject an in-memory build). The
        # catalog JSON is now gitignored + user-built, so a fresh clone that never
        # ran the vendor-data build has no baked JSON: guard with isfile-else-None
        # (the copy's glass degrade pattern) so __init__ NEVER crashes with a
        # FileNotFoundError — dispatch answers operand_catalog_unavailable instead.
        # Each of the three user-built data files (merit catalog, manual corpus, tolerance
        # catalog) is read from the package folder, or from $OPTIVIBE_REFERENCE_DATA_DIR
        # when the package folder lacks it (``_paths.reference_data_path``).
        merit_json = _paths.reference_data_path(catalog_build.CATALOG_JSON_PATH)
        if conn is not None:
            self._conn = conn
        elif os.path.isfile(merit_json):
            # finding 10: a present-but-corrupt/truncated catalog degrades to None
            # (operand_catalog_unavailable), never crashes __init__.
            self._conn = _safe_open_catalog(
                catalog_build.open_catalog, db_path, merit_json, _what="merit catalog"
            )
        else:
            self._conn = None
        # The manual-corpus connection is OPTIONAL: use an injected one, else open
        # it from the gitignored ``.db`` path when given, else open the PACKAGED
        # default path. The no-argument default is the ONLY shape production uses
        # (``optivibe_harness/__main__.py`` builds ``ReferenceDispatcher()``), so a
        # ``None`` here made ``search_reference`` answer ``corpus_unavailable`` 100%
        # of the time even where the corpus was built and openable.
        # This constructor is where that
        # defect is closed.
        # Falling through to ``open_manual_corpus()`` under its OWN default
        # argument is safe because that opener is the single acceptance predicate:
        # it already returns None for a missing file, an incomplete build, or a
        # chunk-count mismatch — so an absent corpus still degrades to
        # ``corpus_unavailable``, never a false positive. Do NOT re-derive that
        # predicate with a local isfile() check.
        # The opener can still RAISE on a present-but-unreadable file (measured: a
        # locked db raises sqlite3.OperationalError at connect), so it runs inside
        # _safe_open_catalog: a raise degrades ONLY this plane to None ->
        # corpus_unavailable, never crashes __init__.
        if manual_conn is not None:
            self._manual_conn = manual_conn
        elif manual_db_path is not None:
            self._manual_conn = _safe_open_catalog(
                manual_build.open_manual_corpus, manual_db_path,
                _what="manual corpus", _family="corpus_unavailable",
            )
        else:
            # Only a copy in the configured data folder is passed in; otherwise the
            # opener runs under its own default, as it always has.
            folder_copy = _paths.reference_data_path(manual_build.MANUAL_DB_PATH)
            self._manual_conn = _safe_open_catalog(
                manual_build.open_manual_corpus,
                *(() if folder_copy == manual_build.MANUAL_DB_PATH else (folder_copy,)),
                _what="manual corpus", _family="corpus_unavailable",
            )
        # The glass connection is OPTIONAL (user-built-JSON model, like the
        # gitignored manual corpus): use an injected one, else build from the
        # given .db path, else build from the user-built glass_catalog.json when
        # it exists — else stay None (fresh clone, build_glass_catalog.py not run
        # yet). A present-but-unreadable file is caught by the belt, which degrades
        # ONLY this plane to None, so Dispatcher construction survives and the OTHER
        # reference tools stay alive; glass requests answer glass_catalog_unavailable.
        # Not covered BY DESIGN: an explicit persistent glass_db_path that already
        # holds a glass table raises RuntimeError (a caller-contract refusal;
        # production never passes glass_db_path).
        if glass_conn is not None:
            self._glass_conn = glass_conn
        elif glass_db_path is not None:
            self._glass_conn = _safe_open_catalog(
                glass_build.open_glass_catalog, glass_db_path,
                _what="glass catalog",
                _family="glass_catalog_unavailable",
            )
        elif os.path.isfile(glass_build.GLASS_CATALOG_JSON):
            self._glass_conn = _safe_open_catalog(
                glass_build.open_glass_catalog,
                _what="glass catalog",
                _family="glass_catalog_unavailable",
            )
        else:
            self._glass_conn = None
        # The tolerance connection is OPTIONAL: its catalog JSON is gitignored and
        # user-built, so the build may not exist on this machine. Use an
        # injected one, else build from the given .db path, else build from the baked
        # tolerance_operand_catalog.json when it exists. An absent file
        # -> None; a present but unreadable one -> the _safe_open_catalog belt -> None.
        # Both answer operand_catalog_unavailable with domain="tolerance" at dispatch.
        tolerance_json = _paths.reference_data_path(tolerance_build.TOLERANCE_CATALOG_JSON_PATH)
        if tolerance_conn is not None:
            self._tolerance_conn = tolerance_conn
        elif tolerance_db_path is not None:
            self._tolerance_conn = _safe_open_catalog(
                tolerance_build.open_tolerance_catalog, tolerance_db_path,
                _what="tolerance catalog",
            )
        elif os.path.isfile(tolerance_json):
            # finding 10: a present-but-corrupt tolerance catalog degrades to None.
            self._tolerance_conn = _safe_open_catalog(
                tolerance_build.open_tolerance_catalog, ":memory:", tolerance_json,
                _what="tolerance catalog"
            )
        else:
            # Same fresh-clone degrade as the merit conn (user-built-JSON model): a
            # missing baked tolerance catalog -> None, not a FileNotFoundError crash.
            self._tolerance_conn = None
        # The ONLY place a domain token maps to a catalog connection.
        # Adding a future operand domain (CB / GRIN / enum) is one entry here + one
        # build module — no new dispatch branch, no new validation site.
        self._operand_domains = {
            "merit": self._conn,
            "tolerance": self._tolerance_conn,
        }
        self._manifest = manifest if manifest is not None else load_manifest()

    @property
    def conn(self):
        return self._conn

    @property
    def manual_conn(self):
        return self._manual_conn

    @property
    def glass_conn(self):
        return self._glass_conn

    @property
    def tolerance_conn(self):
        return self._tolerance_conn

    def _resolve_operand_domain(self, params):
        """Map ``params['domain']`` to ``(conn, domain)``.

        The SINGLE typed-validation point for the operand-domain sub-selector.
        Returns the ``(sqlite3.Connection, str)`` pair: the conn the handler answers
        from AND the AUTHORITATIVE domain label (the ``_operand_domains`` registry key
        that selected the conn). ONE resolution produces both, so the label can never
        disagree with the conn.

        - absent ``domain`` -> the ``merit`` default conn (byte-identical to today);
        - a non-str ``domain`` -> ``ToolParamError``;
        - a domain NOT registered in ``_operand_domains`` -> ``ToolParamError``
          naming the bad value AND the allowed set;
        - a REGISTERED domain whose conn is ``None`` (the baked catalog was never
          built on this machine) -> ``(None, domain)``. This is NOT "unknown" — it
          is an *unavailable* catalog; ``dispatch`` converts it to a structured
          ``operand_catalog_unavailable`` envelope BEFORE the handler. Membership
          is tested with ``in`` (NOT ``.get() is None``, which conflated an
          unregistered domain with a registered-but-degraded one).

        NEVER a silent merit fallback - a silent fallback would re-introduce the
        exact mis-route this ticket closes, disguised as a successful merit answer.
        """
        domain = params.get("domain", _DEFAULT_DOMAIN)
        if not isinstance(domain, str):
            raise ToolParamError(
                f"'domain' must be a string; got {type(domain).__name__}"
            )
        if domain not in self._operand_domains:
            allowed = sorted(self._operand_domains)
            raise ToolParamError(
                f"unknown operand domain {domain!r}; allowed: {allowed}"
            )
        # A registered domain whose conn is None is a DEGRADED (unbuilt) catalog,
        # not an unknown domain: return (None, domain) so dispatch can answer
        # operand_catalog_unavailable — never a ToolParamError disguising an
        # unbuilt catalog as a typo.
        conn = self._operand_domains[domain]
        return conn, domain

    def _conn_for(self, kind):
        """Select the handler arg-0 connection by ``spec.kind`` (PIN 3).

        Glass is a DISTINCT keyed table built from ``glass_catalog.json`` — NOT the
        operand conn. Without this explicit branch the fallthrough would silently
        route glass queries at the operand table (§0).
        """
        if kind == _MANUAL_RAG_KIND:
            return self._manual_conn
        if kind == _GLASS_KIND:
            return self._glass_conn
        return self._conn

    def list_tools(self):
        """Return ``[{name, description, required_params, param_types}]`` per tool."""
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

        Validates the tool exists and that every required param is PRESENT
        (presence-only), and refuses a key outside a non-empty ``param_types``.
        On a raised exception, maps it to a typed family and
        returns the never-raise envelope ``{ok, tool, result|error, error_family}``.
        """
        params = params or {}
        try:
            # A non-dict ``params`` (e.g. the bare string ``"name"``) would slip
            # past the presence check: ``"name" in "name"`` is a SUBSTRING test that
            # passes, then the handler raises a TypeError that misclassifies as
            # "internal". Reject a non-dict early as a typed tool_param error. Shared
            # across all reference tools (intended).
            if not isinstance(params, dict):
                raise ToolParamError(
                    f"params for {tool_name!r} must be a dict; got "
                    f"{type(params).__name__}"
                )
            spec = self._manifest.get(tool_name)
            if spec is None:
                raise UnknownToolError(f"unknown tool: {tool_name!r}")

            missing = [p for p in spec.required_params if p not in params]
            if missing:
                raise ToolParamError(
                    f"missing required param(s) for {tool_name!r}: {missing}"
                )

            # Refuse a key outside a NON-EMPTY param_types (no type check).
            if spec.param_types:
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

            # Operand kind: the domain sub-selector picks the catalog conn at the
            # single validation point (merit default / tolerance), and returns the
            # AUTHORITATIVE label. Every other kind routes by spec.kind unchanged.
            operand_domain = None
            if spec.kind == _OPERAND_KIND:
                conn, operand_domain = self._resolve_operand_domain(params)
            else:
                conn = self._conn_for(spec.kind)
            if spec.kind == _OPERAND_KIND and conn is None:
                # The baked operand catalog for this domain was never built on this
                # machine (a fresh clone that never ran the vendor-data build), OR it
                # is present but unreadable and __init__'s belt degraded it to None
                # (with a stderr WARN) —
                # answer a structured operand_catalog_unavailable envelope WITHOUT
                # calling the handler (it must never see a None connection). Shape
                # parity with corpus_unavailable / glass_catalog_unavailable:
                # dispatch ok=True, result.ok=False, result.error_family set, and
                # the domain carried so the caller knows WHICH catalog is missing.
                result = error_envelope(
                    tool_name, "operand_catalog_unavailable",
                    f"{operand_domain} operand catalog absent or unreadable on "
                    "this machine (see stderr WARN); build it with "
                    "`optivibe-build-data` (from a clone: "
                    "scripts/build_vendor_data.py; see PROVENANCE.md), or set "
                    "OPTIVIBE_REFERENCE_DATA_DIR to a folder that holds a built copy",
                    domain=operand_domain,
                )
            elif spec.kind == _MANUAL_RAG_KIND and conn is None:
                # The gitignored manual corpus is absent, incomplete, or unreadable
                # on this machine (an unreadable one also printed a stderr WARN) —
                # answer a structured corpus_unavailable envelope WITHOUT calling
                # the handler (it must never see a None connection). Shape parity
                # with a handler-returned expected-failure envelope: ok=True at the
                # dispatch layer, result.ok=False.
                result = error_envelope(
                    tool_name, "corpus_unavailable",
                    "manual corpus absent, incomplete, unreadable, or built by "
                    "another builder version on this machine (a stale build also "
                    "printed a stderr WARN naming both versions); rebuild with "
                    "`optivibe-build-data` (from a clone: "
                    "scripts/build_manual_corpus.py), or set "
                    "OPTIVIBE_REFERENCE_DATA_DIR to a folder that holds a built copy",
                )
            elif spec.kind == _GLASS_KIND and conn is None:
                # The user-built glass catalog was never built on this machine —
                # same degrade contract as the manual corpus: a structured
                # envelope WITHOUT calling the handler (it must never see a None
                # connection).
                result = error_envelope(
                    tool_name, "glass_catalog_unavailable",
                    "glass catalog not built or unreadable on this machine (see stderr "
                    "WARN) - run `optivibe-build-data` (from a clone: "
                    "packages/optivibe-reference/scripts/build_glass_catalog.py; it "
                    "reads your licensed install's Glasscat .agf files; see "
                    "PROVENANCE.md)",
                )
            elif conn is None:
                # Defense-in-depth invariant: NO kind may reach the handler with a
                # None conn. The three branches above name the SHIPPED kinds; a
                # non-standard manifest kind (a custom/future ToolSpec.kind) routes
                # via _conn_for to the merit conn, which — since the local-build change — can be
                # None in the degraded (unbuilt operand catalog) state. Before 2b the
                # merit conn opened eagerly and was never None, so this fallthrough
                # was unreachable; the degrade change legalized it (L26). A general
                # guard answers operand_catalog_unavailable rather than calling the
                # handler with None. Both auditors cross-flagged this path.
                result = error_envelope(
                    tool_name, "operand_catalog_unavailable",
                    "reference catalog not built; run `optivibe-build-data` (from a "
                    "clone: scripts/build_vendor_data.py; see PROVENANCE.md)",
                )
            else:
                result = spec.handler(conn, params)
            # The Dispatcher is the SOLE author of the operand `domain` label. Stamp it
            # ONLY on a SUCCESS-shaped operand result: error envelopes (ok=False,
            # error_family present) stay byte-identical and domain-free, matching the
            # glass/manual error envelopes (cross-tool uniformity). The handler authors
            # no `domain`, so this is the only writer - no overwrite, no desync.
            if (
                spec.kind == _OPERAND_KIND
                and operand_domain is not None
                and isinstance(result, dict)
                and result.get("ok") is True
                and "error_family" not in result
            ):
                result["domain"] = operand_domain
            return {
                "ok": True,
                "tool": tool_name,
                "result": result,
                "error": None,
                "error_family": None,
            }
        except BaseException as exc:  # noqa: BLE001 — dispatch must NEVER raise
            try:
                error_family = self._classify(exc)
            except Exception:  # noqa: BLE001 — classification must not escape
                error_family = "internal"
            env = {
                "ok": False,
                "tool": tool_name,
                "result": None,
                "error": _safe_error_text(exc),
                "error_family": error_family,
            }
            try:  #: a domain error's extra fields, never overwriting the five above
                extra = getattr(exc, "envelope_extra", None) if isinstance(exc, ReferenceLayerError) else None
                if isinstance(extra, dict):
                    for key, value in extra.items():
                        if isinstance(key, str) and key not in env:
                            env[key] = value
            except Exception:  # noqa: BLE001 — the merge must not escape dispatch
                pass
            return env

    @staticmethod
    def _classify(exc):
        """Classify a raised exception into an ``error_family`` string.

        A ``ReferenceLayerError`` -> its own ``error_family``; anything else (a
        Python builtin — we drove the DB/handler wrong) -> ``"internal"``.
        """
        if isinstance(exc, ReferenceLayerError):
            return exc.error_family
        return "internal"
