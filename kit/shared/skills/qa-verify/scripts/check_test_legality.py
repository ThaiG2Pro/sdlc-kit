#!/usr/bin/env python3
"""
AutoHarness Deterministic Test Legality Verifier (`check_test_legality.py`).

Scans Python / JS / TS / PHP test files for Hollow Test anti-patterns defined in SQLite `qa_hollow_tests`:
- H1_NO_ASSERT: Test function contains zero assertions (`assert`, `assertEqual`, `expect(`, `should`).
- H2_ALWAYS_TRUE: Tautological assertion (`assert True`, `assert 1 == 1`, `expect(true).toBe(true)`).
- H3_MOCK_EVERYTHING: Excessive mocking (>=5 mocks/patches in one test file with <=1 real assertion).
- H5_IGNORED_PROMISE: Async JS/TS test calling async helper without `await` or `return`.

ACI-compliant: non-interactive, supports `--help`, `--dry-run`, `--self-test`, deterministic JSON stdout.
"""

import ast
import json
import os
import re
import sys
import tempfile
from typing import Dict, List

_PY_ASSERT_CALLS = {
    "assertEqual", "assertNotEqual", "assertTrue", "assertFalse", "assertIn", "assertNotIn",
    "assertRaises", "assertIsNone", "assertIsNotNone", "assertGreater", "assertLess",
    "assertAlmostEqual", "assertDictEqual", "assertListEqual", "assertRegex",
}

_TAUTOLOGY_RX = re.compile(
    r"(?:\bassert\s+True\b|\bassert\s+1\s*==\s*1\b|expect\(\s*true\s*\)\.toBe\(\s*true\s*\)|"
    r"expect\(\s*1\s*\)\.toBe\(\s*1\s*\)|assertTrue\(\s*true\s*\))",
    re.IGNORECASE,
)


def scan_python_file(path: str, text: str) -> List[Dict[str, str]]:
    findings: List[Dict[str, str]] = []
    try:
        tree = ast.parse(text, filename=path)
    except SyntaxError as exc:
        return [{"file": path, "hollow_type": "H1_NO_ASSERT", "detail": f"SyntaxError prevents parsing: {exc}"}]

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            has_assert = False
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assert):
                    has_assert = True
                    if isinstance(sub.test, ast.Constant) and sub.test.value is True:
                        findings.append({
                            "file": path,
                            "hollow_type": "H2_ALWAYS_TRUE",
                            "detail": f"{node.name} (line {sub.lineno}): tautological `assert True`",
                        })
                elif isinstance(sub, ast.Call):
                    fn = sub.func
                    fname = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
                    if fname in _PY_ASSERT_CALLS or fname.startswith("assert"):
                        has_assert = True
            if not has_assert:
                findings.append({
                    "file": path,
                    "hollow_type": "H1_NO_ASSERT",
                    "detail": f"{node.name} (line {node.lineno}): test function has zero assertions",
                })

    mock_cnt = len(re.findall(r"\b(?:MagicMock|Mock|patch|monkeypatch\.setattr)\b", text))
    assert_cnt = len(re.findall(r"\b(?:assert\b|assert[A-Z]\w*\()", text))
    if mock_cnt >= 5 and assert_cnt <= 1:
        findings.append({
            "file": path,
            "hollow_type": "H3_MOCK_EVERYTHING",
            "detail": f"Found {mock_cnt} mocks/patches with only {assert_cnt} assertion(s)",
        })
    return findings


def scan_js_php_file(path: str, text: str) -> List[Dict[str, str]]:
    findings: List[Dict[str, str]] = []
    if _TAUTOLOGY_RX.search(text):
        findings.append({
            "file": path,
            "hollow_type": "H2_ALWAYS_TRUE",
            "detail": "Tautological assertion (e.g., expect(true).toBe(true) / assertTrue(true))",
        })
    test_blocks = re.findall(r"\b(?:it|test)\s*\(\s*['\"`]([^'\"`]+)['\"`]", text)
    assert_cnt = len(re.findall(r"\b(?:expect\s*\(|assert\w*\s*\(|should\b)", text))
    if test_blocks and assert_cnt == 0:
        findings.append({
            "file": path,
            "hollow_type": "H1_NO_ASSERT",
            "detail": f"Found {len(test_blocks)} test case(s) with 0 expect/assert calls",
        })
    if re.search(r"async\s*\([^)]*\)\s*=>\s*\{[^}]*\bexpect\(", text) and "await " not in text:
        findings.append({
            "file": path,
            "hollow_type": "H5_IGNORED_PROMISE",
            "detail": "Async test block contains no `await` statement",
        })
    return findings


def scan_paths(paths: List[str]) -> Dict[str, object]:
    all_findings: List[Dict[str, str]] = []
    scanned = 0
    for p in paths:
        if not os.path.isfile(p):
            continue
        scanned += 1
        with open(p, "r", encoding="utf-8", errors="replace") as fh:
            txt = fh.read()
        ext = os.path.splitext(p)[1].lower()
        if ext == ".py":
            all_findings.extend(scan_python_file(p, txt))
        elif ext in (".js", ".ts", ".tsx", ".jsx", ".mjs", ".php"):
            all_findings.extend(scan_js_php_file(p, txt))
    return {
        "files_scanned": scanned,
        "findings": all_findings,
        "is_legal": len(all_findings) == 0,
    }


def _self_test() -> int:
    fails = 0
    with tempfile.TemporaryDirectory() as tmp:
        good = os.path.join(tmp, "test_good.py")
        hollow_no_assert = os.path.join(tmp, "test_no_assert.py")
        hollow_true = os.path.join(tmp, "test_true.py")
        hollow_js = os.path.join(tmp, "app.spec.ts")

        open(good, "w").write("def test_ac_001_sum():\n    assert 2 + 2 == 4\n")
        open(hollow_no_assert, "w").write("def test_empty():\n    x = 1 + 1\n")
        open(hollow_true, "w").write("def test_always():\n    assert True\n")
        open(hollow_js, "w").write("it('fake', () => { expect(true).toBe(true); });\n")

        r1 = scan_paths([good])
        r2 = scan_paths([hollow_no_assert])
        r3 = scan_paths([hollow_true])
        r4 = scan_paths([hollow_js])

        cases = [
            ("good test passes legality", r1["is_legal"] is True),
            ("H1_NO_ASSERT caught", any(f["hollow_type"] == "H1_NO_ASSERT" for f in r2["findings"])),
            ("H2_ALWAYS_TRUE python caught", any(f["hollow_type"] == "H2_ALWAYS_TRUE" for f in r3["findings"])),
            ("H2_ALWAYS_TRUE ts caught", any(f["hollow_type"] == "H2_ALWAYS_TRUE" for f in r4["findings"])),
        ]
        for label, ok in cases:
            fails += not ok
            print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    print(f"\n  {4 - fails}/4 passed")
    return 1 if fails else 0


def main() -> int:
    args = sys.argv[1:]
    if not args or "-h" in args or "--help" in args:
        print("Usage: check_test_legality.py --paths <file1> [file2 ...] [--dry-run] [--self-test]")
        return 0 if ("-h" in args or "--help" in args) else 2
    if "--self-test" in args:
        return _self_test()

    dry_run = "--dry-run" in args
    paths = [a for a in args if not a.startswith("--")]
    if dry_run:
        print(json.dumps({"dry_run": True, "paths": paths}, sort_keys=True))
        return 0

    res = scan_paths(paths)
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0 if res["is_legal"] else 1


if __name__ == "__main__":
    sys.exit(main())
