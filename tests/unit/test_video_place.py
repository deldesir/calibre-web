"""Where a video was left: kept for each user, gone at the end, which also marks the video as read."""
import inspect
import os
from types import SimpleNamespace

import pytest
from flask import session
from flask_wtf.csrf import generate_csrf, validate_csrf
from itsdangerous import TimestampSigner
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import cps

cps.cli_param.gd_path = os.devnull

from cps import app, helper, ub, web

ANN, BEN = 3, 4


@pytest.fixture
def keep(monkeypatch):
    """What a player sends, for a user, with a settings database of its own"""
    engine = create_engine("sqlite://")
    ub.Base.metadata.create_all(engine)
    settings = Session(engine)
    monkeypatch.setattr(ub, "session", settings)
    monkeypatch.setattr(helper, "config", SimpleNamespace(config_read_column=0))

    def send(user, book, book_format, **form):
        for module in (web, helper):
            monkeypatch.setattr(module, "current_user", SimpleNamespace(id=user))
        with app.test_request_context(method="POST", data=form):
            return inspect.unwrap(web.set_bookmark)(book, book_format)[1]
    send.places = lambda: sorted((row.user_id, row.book_id, row.format, row.bookmark_key)
                                 for row in settings.query(ub.Bookmark))
    send.read = lambda: [(row.user_id, row.book_id) for row in settings.query(ub.ReadBook)
                         if row.read_status == ub.ReadBook.STATUS_FINISHED]
    yield send
    settings.close()
    engine.dispose()


def test_each_user_and_each_format_has_a_place(keep):
    for asked in ((ANN, 1, "MP4", "31000"), (ANN, 1, "MP4", "62000"), (ANN, 1, "WEBM", "15000"), (BEN, 1, "MP4", "47000")):
        assert keep(*asked[:3], bookmark=asked[3]) == 201

    assert keep.places() == [(ANN, 1, "MP4", "62000"), (ANN, 1, "WEBM", "15000"), (BEN, 1, "MP4", "47000")]
    assert keep.read() == []


def test_the_end_takes_the_place_away_and_marks_the_video_as_read(keep):
    keep(ANN, 1, "MP4", bookmark="62000")
    keep(BEN, 1, "MP4", bookmark="47000")

    # a second time doesn't mark it as unread
    for _ in range(2):
        assert keep(ANN, 1, "MP4", bookmark="", finished="1") == 204
        assert keep.read() == [(ANN, 1)]
    assert keep.places() == [(BEN, 1, "MP4", "47000")]


def test_a_place_that_is_taken_away_before_the_end_marks_nothing(keep):
    keep(ANN, 1, "MP4", bookmark="62000")

    assert keep(ANN, 1, "MP4", bookmark="") == 204
    assert keep.places() == [] and keep.read() == []


def test_a_read_status_that_cannot_be_saved_is_told(keep, monkeypatch):
    monkeypatch.setattr(web, "edit_book_read_status", lambda book, status: "Custom Column No.7 does not exist")

    assert keep(ANN, 1, "MP4", bookmark="", finished="1") == 400


def test_a_page_can_still_save_after_a_long_film(monkeypatch):
    monkeypatch.setattr(app, "secret_key", "secret")
    with app.test_request_context():
        token = generate_csrf()
        now = TimestampSigner.get_timestamp
        monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda signer: now(signer) + 5 * 3600)
        validate_csrf(token)
        # the token of another session is still refused
        session["csrf_token"] = "of another session"
        with pytest.raises(Exception, match="do not match"):
            validate_csrf(token)
