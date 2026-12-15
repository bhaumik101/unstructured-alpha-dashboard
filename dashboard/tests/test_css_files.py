"""Big <style> blocks are served as cached, content-hashed files, not re-sent every run."""
import pathlib
import re

from utils import css_files

ROOT = pathlib.Path(__file__).resolve().parents[1]
BLOCK = "<style>\n.uar{color:red}\n</style>"


def test_a_block_becomes_a_link_to_a_file_holding_exactly_its_css(tmp_path, monkeypatch):
    monkeypatch.setattr(css_files, "_static_dir", lambda: str(tmp_path))
    css_files._link_for.cache_clear()
    tag = css_files.css_link(BLOCK)
    m = re.fullmatch(r'<link rel="stylesheet" href="/ua-css/([0-9a-f]{16})\.css">', tag)
    assert m, tag
    assert (tmp_path / "ua-css" / f"{m.group(1)}.css").read_text() == "\n.uar{color:red}\n"


def test_changed_css_is_a_new_url():
    # A fixed name let returning visitors see a previous deploy's CSS (CLAUDE.md).
    assert css_files.href("a{}") != css_files.href("b{}")
    assert css_files.href("a{}") == css_files.href("a{}")


def test_falls_back_to_inline_when_the_file_cannot_be_written(monkeypatch):
    # Streamlit answers a missing static path with index.html: a link to an
    # unwritten file would leave the page unstyled.
    monkeypatch.setattr(css_files, "write", lambda body, static_dir=None: False)
    css_files._link_for.cache_clear()
    assert css_files.css_link(BLOCK) == BLOCK
    css_files._link_for.cache_clear()


def test_only_a_single_plain_style_block_is_converted(tmp_path, monkeypatch):
    monkeypatch.setattr(css_files, "_static_dir", lambda: str(tmp_path))
    css_files._link_for.cache_clear()
    for block in ("<div>x</div>", "<style>a{}</style><div>x</div>", "<style>a{}</style><style>b{}</style>"):
        assert css_files.css_link(block) == block
    css_files._link_for.cache_clear()


def test_rewrites_a_file_whose_content_is_wrong(tmp_path):
    body = "a{color:blue}"
    path = tmp_path / "ua-css" / css_files.filename(body)
    path.parent.mkdir()
    path.write_text("truncated")
    assert css_files.write(body, str(tmp_path)) and path.read_text() == body


def test_every_page_block_is_preloadable():
    from utils import app_theme, auth_ui, dashboard_ui, header, report_charts, report_ui
    blocks = css_files.preload_blocks()
    for b in (header.TOPNAV_CSS, app_theme.PRODUCT_CSS, report_ui.REPORT_CSS, report_charts.CHART_CSS,
              dashboard_ui.DASHBOARD_CSS, auth_ui._AUTH_CSS):
        assert b in blocks


def test_pages_emit_the_blocks_through_css_link():
    raw = re.compile(r"st\.markdown\((?:ui\.|charts\.|dash\.)?(?:REPORT_CSS|CHART_CSS|DASHBOARD_CSS|PRODUCT_CSS|_AUTH_CSS|_product_css),")
    for p in list((ROOT / "pages").glob("*.py")) + list((ROOT / "utils").glob("*.py")):
        assert not raw.search(p.read_text(encoding="utf-8")), p.name
    assert "css_link(REPORT_CSS)" in (ROOT / "utils/report_ui.py").read_text()
    assert "css_link(_product_css)" in (ROOT / "utils/header.py").read_text()
    assert "css_link(_AUTH_CSS)" in (ROOT / "utils/auth_ui.py").read_text()
    # The top nav's ~20KB: st.html strips <link>, so the nav emits it through
    # st.markdown immediately before itself, and its own st.html holds no <style>.
    nav = (ROOT / "utils/header.py").read_text().split("def _render_topnav", 1)[1].split("\nTOPNAV_CSS = ", 1)[0]
    assert "st.markdown(css_link(TOPNAV_CSS), unsafe_allow_html=True)\n    st.html((" in nav
    assert "<style>" not in nav.split("st.html((", 1)[1]


def test_build_writes_and_preloads_them(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("ibs", ROOT / "scripts/inject_boot_splash.py")
    ibs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ibs)
    hrefs = ibs.write_page_css(str(tmp_path))
    assert len(hrefs) == 6
    for h in hrefs:
        assert (tmp_path / h.lstrip("/")).is_file()
    html, _ = ibs._inject_global_css_link("<head></head>", "abc", hrefs)
    for h in hrefs:
        assert f'<link rel="preload" as="style" href="{h}">' in html
    # Rebuilt: the old block is replaced, not stacked.
    again, _ = ibs._inject_global_css_link(html, "abc", hrefs[:1])
    assert again.count('rel="preload" as="style"') == 1
