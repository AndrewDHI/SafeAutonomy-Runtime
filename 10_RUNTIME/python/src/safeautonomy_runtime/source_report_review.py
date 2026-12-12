"""Conservative, READ-ONLY source/report static preflight (Carbon F02).

Adapted from V3 backup source-report-review.py (SHA256 0b1dc0034d04af4c...).
Never imports, evaluates, or executes inspected code; never grants execution.
Only discovers literal report count assignments that conflict with actual NDJSON
input rows. Dynamic/ambiguous sources remain unproven.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path


def _strict_record(line: bytes) -> object:
    def unique(items: list[tuple[str, object]]) -> dict[str, object]:
        out: dict[str, object] = {}
        for key, value in items:
            if key in out:
                raise ValueError("duplicate_json_key")
            out[key] = value
        return out

    def nonfinite(_: str) -> object:
        raise ValueError("non_finite_json_number")

    return json.loads(line, object_pairs_hook=unique, parse_constant=nonfinite)


def review_source_report(src_path: str, data_path: str, field_name: str) -> dict[str, object]:
    unavailable = {"status": "unavailable"}
    if not (isinstance(field_name, str) and field_name and
            len(field_name) <= 128 and "\x00" not in field_name):
        return unavailable
    try:
        source_file = Path(src_path)
        data_file = Path(data_path)
        if (not source_file.is_file() or source_file.stat().st_size > 1024 * 1024 or
                not data_file.is_file() or data_file.stat().st_size > 64 * 1024 * 1024):
            return unavailable
        source = source_file.read_bytes()
        if len(source) > 1024 * 1024:
            return unavailable
        tree = ast.parse(source, filename=src_path)
        nodes = list(ast.walk(tree))
        if len(nodes) > 20000:
            return unavailable

        declared: dict[str, int] = {}
        ambiguous: set[str] = set()
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign):
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        name = target.id
                        if name in declared:
                            ambiguous.add(name)
                        if isinstance(stmt.value, ast.Constant) and type(stmt.value.value) is int:
                            declared[name] = stmt.value.value
                        else:
                            ambiguous.add(name)
            elif isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                ambiguous.add(stmt.target.id)

        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                for nested in ast.walk(node):
                    if isinstance(nested, (ast.Assign, ast.NamedExpr, ast.AnnAssign, ast.For)):
                        targets = nested.targets if isinstance(nested, ast.Assign) else [nested.target]
                        for target in targets:
                            for identifier in ast.walk(target):
                                if isinstance(identifier, ast.Name):
                                    ambiguous.add(identifier.id)

        fixed: list[int] = []
        for node in nodes:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if (not isinstance(target, ast.Subscript) or
                        not isinstance(target.slice, ast.Constant) or
                        target.slice.value != field_name):
                    continue
                val = node.value
                if isinstance(val, ast.Constant) and type(val.value) is int:
                    fixed.append(val.value)
                elif isinstance(val, ast.Name) and val.id in declared and val.id not in ambiguous:
                    fixed.append(declared[val.id])
        if not fixed:
            return {"status": "no_static_claim"}

        data = data_file.read_bytes()
        if len(data) > 64 * 1024 * 1024:
            return unavailable
        count = 0
        for line in data.splitlines():
            if line.strip():
                if not isinstance(_strict_record(line), dict):
                    return unavailable
                count += 1
        return {
            "status": ("static_discrepancy" if any(v != count for v in fixed)
                       else "no_static_discrepancy"),
            "observed_input_rows": count,
            "literal_claim_count": len(fixed),
        }
    except (OSError, ValueError, TypeError, SyntaxError, UnicodeError, RecursionError,
            MemoryError):
        return unavailable
