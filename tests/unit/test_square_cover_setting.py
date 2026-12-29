import os
import re
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text
from sqlalchemy.orm import scoped_session, sessionmaker

import cps

cps.cli_param.gd_path = os.devnull

from cps import admin, config_sql, themes
from tests.unit.test_media_kind import item, rendered_cover


def pictures(page):
    """The attributes of each picture, those without a value under "rest" """
    value = r'([a-z]+)="([^"]*)"'
    return [dict(re.findall(value, picture), rest=re.sub(value, "", picture).split())
            for picture in re.findall(r"<img(.*?)/>", page, re.S)]


@pytest.mark.parametrize("formats", [("MP4",), ("OGG",), ("PNG",), ("EPUB",)])
def test_a_square_holds_the_cover_over_a_copy_of_itself(formats):
    book = item(*formats)
    book.title, book.id = "A title", 1

    copy, cover = pictures(rendered_cover(book, square_covers=True))

    # one address for both, so a browser asks for the picture once, and only when the tile comes near
    assert copy["src"] == cover["src"] == "/cover/1/og"
    assert copy["srcset"] == cover["srcset"] == "/cover/1/sm 1x"
    assert copy["loading"] == cover["loading"] == "lazy"
    # hidden until a style sheet shows it, so paper has each cover once
    assert ("hidden" in copy["rest"], "hidden" in cover["rest"]) == (True, False)
    # a screen reader names the item once
    assert (copy["alt"], cover["alt"]) == ("", "A title")
    # no picture has a kind, whose own shape would come before the square
    assert (copy["class"], cover["class"]) == ("square-cover-blur", "square-cover-image")


def test_without_the_switch_a_cover_is_one_picture_with_its_kind():
    book = item("MP4")
    book.title, book.id = "A title", 1

    page = rendered_cover(book)

    assert [picture["class"].split()[-1] for picture in pictures(page)] == ["kind-video"]
    assert "square-cover" not in page


@pytest.fixture
def settings(tmp_path, monkeypatch):
    """The settings of an older install, whose table has no such switch yet"""
    monkeypatch.setattr(cps.cli_param, "logpath", str(tmp_path / "calibre-web.log"))
    (tmp_path / "metadata.db").touch()
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}")
    config_sql._Base.metadata.create_all(engine)
    session = scoped_session(sessionmaker(bind=engine))
    session.add(config_sql._Settings(config_calibre_dir=str(tmp_path)))
    session.commit()
    session.execute(text("ALTER TABLE settings DROP COLUMN config_square_covers"))
    session.commit()

    config_sql._migrate_table(session, config_sql._Settings)

    config = config_sql.ConfigSQL()
    config._session, config._fernet, config.cli = session, Fernet(Fernet.generate_key()), SimpleNamespace()
    config.load()
    yield config
    session.remove()
    engine.dispose()


def test_an_older_install_starts_with_the_switch_off(settings):
    assert settings.config_square_covers is False


@pytest.fixture
def save_form(settings, monkeypatch):
    monkeypatch.setattr(admin, "config", settings)
    monkeypatch.setattr(admin, "view_configuration", lambda: None)
    monkeypatch.setattr(admin, "flash", lambda *_, **__: None)
    monkeypatch.setattr(admin, "_", str)

    def save(**form):
        with cps.app.test_request_context("/admin/viewconfig", method="POST", data=form):
            admin.update_view_configuration.__wrapped__.__wrapped__()
            # what the page that answers the form shows
            return admin.g.square_covers
    return save


def test_the_view_settings_turn_the_switch_on_and_off(settings, save_form):
    for form, on in (({"config_square_covers": "on"}, True), ({}, False)):
        assert save_form(**form) is on
        settings.load()
        assert settings.config_square_covers is on, "Expected the choice to be kept after a restart"


def test_a_form_that_cannot_be_saved_leaves_the_switch(settings, save_form):
    with pytest.raises(ValueError):
        save_form(config_square_covers="on", config_books_per_page="many")

    assert settings.config_square_covers is False


@pytest.mark.parametrize("theme", [theme["identifier"] for theme in themes.get_available_themes()])
def test_each_theme_has_the_switch_and_names_it_on_the_page(theme):
    folder = os.path.join(os.path.dirname(cps.__file__), "themes", theme, "templates")
    with open(os.path.join(folder, "config_view_edit.html")) as f:
        settings = f.read()
    with open(os.path.join(folder, "layout.html")) as f:
        body = re.search(r"<body class=\"(.*?)\"[ >]", f.read()).group(1)

    assert settings.count('type="checkbox" name="config_square_covers"') == 1
    for on in (True, False):
        names = cps.app.jinja_env.from_string(body).render(g=SimpleNamespace(square_covers=on), page="index")
        assert ("square-covers" in names.split()) is on
