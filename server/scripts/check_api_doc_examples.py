"""Check the JSON response examples in docs/api.md against the API contract.

Each fenced ```json block under a `### METHOD /path` heading in `server/docs/api.md` that is
introduced as a 2xx response is validated against that route's schema in
`contract/api.schema.json`. The route is found by its `@mcp.custom_route(...)` name.

Skipped (reported as counts, not validated):
  - request bodies, MCP tool return examples and blocks with no Request/Response marker
  - non-2xx examples are checked against the shared ErrorResponse but are informational only
  - fields elided as `"...": "..."` (missing-field errors inside that object are ignored)

Exit status is 1 when any 2xx example fails, cannot be parsed or maps to no schema.

Run from `server/`; jsonschema is deliberately not a project dependency:

    uv run --with jsonschema python scripts/check_api_doc_examples.py [REPO_ROOT] [--verbose]
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

ROUTE_RE = re.compile(
    r"custom_route\(\s*f?\"([^\"]+)\"\s*,\s*methods=\[([^\]]*)\]\s*,\s*name=\"([^\"]+)\"",
    re.S,
)
HEADING_RE = re.compile(r"^#{2,4}\s+`?(GET|POST|PATCH|PUT|DELETE)\s+(/\S+?)`?\s*$")
MCP_HEADING_RE = re.compile(r"^#{2,4}\s+`?(journal_\w+)")
STATUS_RE = re.compile(r"\*\*Response\s*\((\d{3})")

type Ignore = Callable[[ValidationError], bool]


def norm_path(p: str) -> str:
    p = p.split("?")[0].rstrip("/") or "/"
    return re.sub(r"\{[^}]*\}", "{}", p)


@dataclass
class Example:
    line: int
    lead: str
    body: str
    kind: str = "unclassified"  # request | response2xx | response_err | mcp_tool | unclassified
    status: str = ""
    method: str = ""
    path: str = ""
    route_name: str = ""
    result: str = ""  # pass | fail | unparseable | unmapped
    errors: list[str] = field(default_factory=list)
    lenient: bool = False
    elided_skipped: int = 0


def leaf_errors(errors: Iterable[ValidationError], ignore: Ignore) -> list[ValidationError]:
    """Flatten anyOf/oneOf errors to the leaf errors of the closest branch.

    A branch whose only complaint is a type mismatch at the parent path (e.g.
    "is not of type 'null'") is the wrong branch, so it ranks last.
    """
    out: list[ValidationError] = []
    for e in errors:
        if not e.context:
            out.append(e)
            continue
        branches: dict[Any, list[ValidationError]] = {}
        for c in e.context:
            branches.setdefault(c.schema_path[0], []).append(c)

        def rank(branch: list[ValidationError], parent: ValidationError = e) -> tuple[bool, int]:
            leaves = [x for x in leaf_errors(branch, ignore) if not ignore(x)]
            wrong_type = bool(leaves) and all(
                x.validator == "type" and list(x.absolute_path) == list(parent.absolute_path)
                for x in leaves
            )
            return (wrong_type, len(leaves))

        out.extend(leaf_errors(min(branches.values(), key=rank), ignore))
    return out


def load_routes(repo: Path) -> dict[tuple[str, str], str]:
    """Map (METHOD, normalised path) to the route name, read from the source."""
    routes: dict[tuple[str, str], str] = {}
    for py in (repo / "server/src/journal").rglob("*.py"):
        for m in ROUTE_RE.finditer(py.read_text()):
            path, methods, name = m.groups()
            for meth in re.findall(r"\"(\w+)\"", methods):
                routes[(meth.upper(), norm_path(path))] = name
    return routes


def classify(lines: list[str], i: int) -> tuple[str, str, str]:
    """Return (kind, status, lead) for the fence opening at line index i."""
    lead_lines: list[str] = []
    j = i - 1
    while j >= 0 and len(lead_lines) < 6:
        s = lines[j].strip()
        if s.startswith("```") or HEADING_RE.match(lines[j]) or s.startswith("#"):
            break
        if s:
            lead_lines.append(s)
        j -= 1
    lead = lead_lines[0] if lead_lines else ""
    for s in lead_lines:  # nearest bold marker wins
        if "**Request" in s:
            return "request", "", lead
        m = STATUS_RE.search(s)
        if m:
            st = m.group(1)
            return ("response2xx" if st.startswith("2") else "response_err"), st, lead
        if re.search(r"\*\*(Response|Returns|Response body)\b[^*]*:\*\*", s):
            return "response2xx", "2xx?", lead
    return "unclassified", "", lead


def collect_examples(lines: list[str]) -> list[Example]:
    examples: list[Example] = []
    cur_method = cur_path = ""
    i = 0
    while i < len(lines):
        h = HEADING_RE.match(lines[i])
        mh = MCP_HEADING_RE.match(lines[i])
        if h:
            cur_method, cur_path = h.group(1), h.group(2)
        elif mh:
            cur_method, cur_path = "MCP", mh.group(1)
        elif lines[i].startswith("#"):
            cur_method = cur_path = ""  # a non-route heading resets the route context
        if lines[i].startswith("```"):
            lang = lines[i][3:].strip()
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            if lang == "json":
                kind, status, lead = classify(lines, i)
                if cur_method == "MCP" and kind != "request":
                    kind = "mcp_tool"
                elif (
                    kind == "unclassified"
                    and examples
                    and examples[-1].path == cur_path
                    and cur_path
                    and examples[-1].kind in ("response2xx", "response_err")
                ):
                    # A follow-on example in the same route section inherits the kind.
                    kind, status = examples[-1].kind, examples[-1].status + "+cont"
                examples.append(
                    Example(
                        line=i + 1,
                        lead=lead,
                        body="\n".join(lines[i + 1 : j]),
                        kind=kind,
                        status=status,
                        method=cur_method,
                        path=cur_path,
                    )
                )
            i = j + 1
            continue
        i += 1
    return examples


def strip_elisions(node: Any, elided: set[tuple[Any, ...]], path: tuple[Any, ...] = ()) -> None:
    """Drop `"...": ...` keys in place and record the objects they were in."""
    if isinstance(node, dict):
        if "..." in node:
            node.pop("...")
            elided.add(path)
        for k, v in node.items():
            strip_elisions(v, elided, (*path, k))
    elif isinstance(node, list):
        for n, v in enumerate(node):
            strip_elisions(v, elided, (*path, n))


def parse_body(ex: Example) -> Any | None:
    """Parse an example body; tolerate /* comments */ and `[ ... ]`. None on failure."""
    try:
        return json.loads(ex.body, strict=False)  # api.md has literal control chars in a snippet
    except json.JSONDecodeError:
        pass
    body = re.sub(r"/\*.*?\*/", "", ex.body, flags=re.S)
    body = re.sub(r"\[\s*\.\.\.\s*\]", "[]", body)
    try:
        doc = json.loads(body, strict=False)
    except json.JSONDecodeError as e:
        ex.result = "unparseable"
        ex.errors = [f"JSON parse error: {e.msg} (line {e.lineno})"]
        return None
    ex.lenient = True
    return doc


def validate(
    ex: Example,
    defs: dict[str, Any],
    props: dict[str, Any],
    routes: dict[tuple[str, str], str],
) -> None:
    doc = parse_body(ex)
    if doc is None:
        return
    elided: set[tuple[Any, ...]] = set()
    strip_elisions(doc, elided)
    if ex.kind == "response_err":
        schema = {"$defs": defs, **defs["ErrorResponse"]}
        ex.route_name = "ErrorResponse"
    else:
        if not ex.method:
            ex.result = "unmapped"
            ex.errors = ["no route heading above"]
            return
        name = routes.get((ex.method, norm_path(ex.path)))
        if name is None or name not in props:
            ex.result = "unmapped"
            ex.errors = [f"no contract schema for {ex.method} {ex.path} (route name {name})"]
            return
        ex.route_name = name
        schema = {"$defs": defs, **props[name]}

    def is_elided(e: ValidationError) -> bool:
        return e.validator == "required" and tuple(e.absolute_path) in elided

    errs = sorted(
        leaf_errors(Draft202012Validator(schema).iter_errors(doc), is_elided),
        key=lambda e: [str(p) for p in e.absolute_path],
    )
    kept = [e for e in errs if not is_elided(e)]
    ex.elided_skipped = len(errs) - len(kept)
    if kept:
        ex.result = "fail"
        ex.errors = [
            f"{'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message[:160]}"
            for e in kept
        ]
    else:
        ex.result = "pass"


def report(examples: list[Example], verbose: bool) -> None:
    def count(pred: Callable[[Example], bool]) -> int:
        return sum(1 for e in examples if pred(e))

    resp = [e for e in examples if e.kind == "response2xx"]
    err = [e for e in examples if e.kind == "response_err"]
    print(f"json fences: {len(examples)}")
    print(f"  request bodies (out of scope): {count(lambda e: e.kind == 'request')}")
    print(f"  MCP tool return examples (out of scope): {count(lambda e: e.kind == 'mcp_tool')}")
    print(f"  unclassified (no marker): {count(lambda e: e.kind == 'unclassified')}")
    print(f"  2xx response examples: {len(resp)}")
    print(f"    mapped to a contract schema: {sum(1 for e in resp if e.route_name)}")
    print(f"    pass: {sum(1 for e in resp if e.result == 'pass')}")
    print(f"    FAIL: {sum(1 for e in resp if e.result == 'fail')}")
    print(f"    unparseable JSON: {sum(1 for e in resp if e.result == 'unparseable')}")
    print(f"    unmapped: {sum(1 for e in resp if e.result == 'unmapped')}")
    print(f"    parsed only after placeholder clean-up: {sum(1 for e in resp if e.lenient)}")
    print(f"    with '...' elisions: {sum(1 for e in resp if e.elided_skipped)}")
    print(
        f"  non-2xx examples (vs ErrorResponse, info only): {len(err)}; "
        f"fail {sum(1 for e in err if e.result == 'fail')}, "
        f"unparseable {sum(1 for e in err if e.result == 'unparseable')}"
    )

    sections: list[tuple[str, Callable[[Example], bool]]] = [
        ("2xx FAILURES", lambda e: e.kind == "response2xx" and e.result == "fail"),
        ("2xx UNPARSEABLE", lambda e: e.kind == "response2xx" and e.result == "unparseable"),
        ("2xx UNMAPPED", lambda e: e.kind == "response2xx" and e.result == "unmapped"),
        ("UNCLASSIFIED", lambda e: e.kind == "unclassified"),
        (
            "NON-2xx FAIL/UNPARSEABLE",
            lambda e: e.kind == "response_err" and e.result in ("fail", "unparseable"),
        ),
    ]
    for title, sel in sections:
        chosen = [e for e in examples if sel(e)]
        if not chosen:
            continue
        print(f"\n== {title} ({len(chosen)})")
        for e in chosen:
            print(
                f"- api.md:{e.line} {e.method} {e.path} [{e.status or '-'}] {e.route_name}"
                f"{' (lenient parse)' if e.lenient else ''} lead={e.lead[:60]!r}"
            )
            for msg in e.errors[: 99 if verbose else 4]:
                print(f"    {msg}")
            if len(e.errors) > 4 and not verbose:
                print(f"    ... +{len(e.errors) - 4} more")


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    verbose = "--verbose" in argv
    repo = Path(args[0]).resolve() if args else Path(__file__).resolve().parents[2]
    contract = json.loads((repo / "contract/api.schema.json").read_text())
    routes = load_routes(repo)
    lines = (repo / "server/docs/api.md").read_text().split("\n")
    examples = collect_examples(lines)
    for ex in examples:
        if ex.kind in ("response2xx", "response_err"):
            validate(ex, contract["$defs"], contract["properties"], routes)
    report(examples, verbose)
    bad = [e for e in examples if e.kind == "response2xx" and e.result != "pass"]
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
