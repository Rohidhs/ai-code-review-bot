from app.diff import nearest_line, parse_patch

PATCH = """@@ -1,3 +1,6 @@
 import os
+import subprocess
 
+def run(cmd):
+    return subprocess.call(cmd, shell=True)
 print("x")
-old = 1
\\ No newline at end of file"""


def test_line_numbers_and_kinds():
    p = parse_patch(PATCH)
    assert set(p.added) == {2, 4, 5}
    assert set(p.context) == {1, 3, 6}
    assert p.added[5].strip() == "return subprocess.call(cmd, shell=True)"
    assert "    5 +     return subprocess.call" in p.annotated
    assert "      - old = 1" in p.annotated          # removed lines are shown but not commentable
    assert 7 not in p.commentable


def test_nearest_line():
    assert nearest_line({2, 4, 5}, 6) == 5
    assert nearest_line({2, 4, 5}, 99) is None
    assert nearest_line(set(), 1) is None
