from pathlib import Path

from reviewer.diff_utils import annotate_patch, is_ignored, parse_patch_lines, parse_unified_diff

PATCH = """@@ -1,4 +1,5 @@
 line one
-old two
+new two
+new three
 line four
@@ -10,2 +11,3 @@ def foo():
 ctx
+added twelve
 ctx2
\\ No newline at end of file"""


def test_parse_patch_lines():
    added, commentable = parse_patch_lines(PATCH)
    assert added == [2, 3, 12]
    assert commentable == [1, 2, 3, 4, 11, 12, 13]


def test_annotate_patch_numbers_new_side():
    out = annotate_patch(PATCH)
    assert "   3 +new three" in out
    assert "  12 +added twelve" in out
    assert "     -old two" in out


def test_is_ignored():
    patterns = ("*.lock", "vendor/*")
    assert is_ignored("Gemfile.lock", patterns)
    assert is_ignored("vendor/gem/a.rb", patterns)
    assert not is_ignored("app/models/user.rb", patterns)


def test_parse_unified_diff_on_eval_case():
    diff = Path(__file__).parents[1] / "evals/cases/rb_idor/pr.diff"
    files = parse_unified_diff(diff.read_text())
    assert [f.path for f in files] == ["app/controllers/orders_controller.rb"]
    assert 9 in files[0].added_lines and 13 in files[0].added_lines
