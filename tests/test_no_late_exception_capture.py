"""Test that lambda functions don't capture exception handler variables.

Python 3 deletes the 'except ... as e' variable when the except block ends,
so capturing it in a lambda scheduled via Tk.after() causes NameError later.

This test scans all Python files in src/ and flags any lambda that captures
an exception handler variable name.
"""
import ast
from pathlib import Path


def test_no_lambda_captures_except_variable():
    """Ensure no lambda in any Tk callback captures an exception variable."""
    src_path = Path(__file__).resolve().parents[1] / "src"
    py_files = list(src_path.rglob("*.py"))
    assert py_files, f"No Python files found in {src_path}"

    offenders = []
    for py in py_files:
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for h in (n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler) and n.name):
            for lam in (n for n in ast.walk(h) if isinstance(n, ast.Lambda)):
                if any(isinstance(x, ast.Name) and x.id == h.name for x in ast.walk(lam.body)):
                    offenders.append(f"{py}:{lam.lineno}")
    assert offenders == [], f"Lambdas capturing exception variables found:\n" + "\n".join(offenders)
