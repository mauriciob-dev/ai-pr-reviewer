from pathlib import Path

from reviewer.tools import make_tools

REPO = Path(__file__).parents[1] / "evals/cases/rb_idor/repo"


def _tools():
    return {t.name: t for t in make_tools(REPO)}


def test_read_file_with_line_numbers():
    out = _tools()["read_file"].invoke({"path": "app/models/order.rb", "end_line": 3})
    assert "   2   belongs_to :user" in out


def test_read_file_blocks_path_traversal():
    out = _tools()["read_file"].invoke({"path": "../../../../etc/passwd"})
    assert out.startswith("ERROR: Path outside repository")


def test_search_code_finds_usages():
    out = _tools()["search_code"].invoke({"pattern": "Order.find"})
    assert "orders_controller.rb:9" in out


def test_find_tests_none():
    assert (
        _tools()["find_tests"].invoke({"path": "app/models/order.rb"}) == "No related tests found"
    )
