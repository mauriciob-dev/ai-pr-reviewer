from reviewer.diff_utils import build_file_change
from reviewer.models import Category
from reviewer.nodes.aggregate import dedupe, place_on_diff

from fakes import finding

PATCH = "@@ -1,3 +1,5 @@\n a\n+b\n+c\n d\n e"  # added: 2, 3 ; commentable: 1-5


def test_dedupe_keeps_most_confident():
    a = finding("x.py", 2, conf=0.5)
    b = finding("x.py", 2, conf=0.9)
    c = finding("x.py", 2, cat=Category.bug)
    result = dedupe([a, b, c])
    assert len(result) == 2
    assert b in result and c in result


def test_place_on_diff_inline_snap_and_general():
    files = [build_file_change("x.py", PATCH)]
    inline, general = place_on_diff(
        [finding("x.py", 4), finding("x.py", 6), finding("x.py", 40), finding("ghost.py", 1)],
        files,
    )
    assert sorted(f.line for f in inline) == [3, 4]  # 4 is context; 6 snaps to 3
    assert [f.line for f in general] == [40]  # far away -> summary; ghost.py dropped
