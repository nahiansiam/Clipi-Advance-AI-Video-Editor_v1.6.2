"""Regression checks for the 12-theme gallery and theme-engine consistency."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")


def _literal_assignment(name: str) -> dict:
    tree = ast.parse(SOURCE)
    assignment = next(
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    )
    return ast.literal_eval(assignment.value)


def _professional_theme_literal() -> dict:
    return _literal_assignment("PROFESSIONAL_THEMES")


def _advanced_theme_literal() -> dict:
    return _literal_assignment("THEMES")


def test_professional_gallery_contains_only_the_four_requested_palettes():
    themes = _professional_theme_literal()
    assert list(themes) == [
        "Obsidian Orange", "Midnight Violet", "Platinum Light", "Dusk Dark Mood",
    ]
    required = {"bg", "sidebar", "panel", "panel2", "text", "muted", "accent",
                "accent_hover", "secondary", "border", "success", "warning"}
    assert all(required <= set(palette) for palette in themes.values())


def test_removed_professional_options_are_not_in_professional_gallery():
    themes = _professional_theme_literal()
    removed = {"Emerald Studio", "Deep Teal", "Black & Red", "Electric Blue", "Graphite Pro"}
    assert removed.isdisjoint(themes)


def test_advanced_eight_are_preserved_and_duplicate_names_are_not_overwritten():
    advanced = _advanced_theme_literal()
    assert list(advanced) == [
        "Black & Neon Orange", "Purple Glow", "Electric Blue", "Black & Red",
        "Emerald Green", "Midnight Cyan", "Sunset Gold", "Graphite Silver",
    ]
    assert 'if _professional_name not in THEMES:' in SOURCE
    assert 'THEMES.update(PROFESSIONAL_THEMES)' not in SOURCE
    assert 'add_theme_gallery("ADVANCED THEMES", list(THEMES.keys())[:8])' in SOURCE
    assert 'add_theme_gallery("PROFESSIONAL THEMES", list(PROFESSIONAL_THEMES.keys()))' in SOURCE
    assert 'Choose from 12 studio themes' in SOURCE


def test_deep_teal_saved_preference_migrates_to_dusk_dark_mood():
    aliases = _literal_assignment("THEME_ALIASES")
    assert aliases["Deep Teal"] == "Dusk Dark Mood"
    assert aliases["Emerald Studio"] == "Emerald Green"
    assert aliases["Graphite Pro"] == "Graphite Silver"


def test_theme_scrollbars_and_tooltips_follow_selected_palette():
    assert "background: {t['panel']}" in SOURCE
    assert "background: {t['bg']}" in SOURCE
    assert "color: {t['text']}" in SOURCE
    assert "QScrollBar:vertical {{ background: #F4F6FA" not in SOURCE


def test_sidebar_has_clear_category_spacing():
    assert 'nav_layout.addSpacing(13 if index else 7)' in SOURCE
    assert 'section_label.setContentsMargins(7, 3, 4, 5)' in SOURCE
    assert 'QLabel#navSection' in SOURCE


def test_about_page_matches_glowing_logo_and_developer_reference_without_extra_footer():
    start = SOURCE.index("    def make_about_page(self):")
    end = SOURCE.index("    def navigate(self, index: int, animate: bool = True):", start)
    about = SOURCE[start:end]
    for required in (
        'aboutFeatureHero', 'aboutLogoStage', 'aboutLogoPlatform', 'aboutCenterLine',
        'NAHIAN KABIR SIAM', 'aboutDeveloperPanel', 'aboutPrivacyStrip',
        'aboutCapabilities', 'TECHNOLOGY & CREDITS',
    ):
        assert required in about
    assert "Third-party libraries are used under their respective licenses" not in about
    assert 'logo_glow.setBlurRadius(34)' in about
    assert 'developer_glow.setBlurRadius(22)' in about
    assert 'class AboutFeatureHero(QFrame)' in SOURCE
    assert 'class AboutLogoPlatform(QWidget)' in SOURCE
