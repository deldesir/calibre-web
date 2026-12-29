"""The video or audio file before and after another one on a shelf."""
import os
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import cps

cps.cli_param.gd_path = os.devnull

from cps import app, db, shelf, ub

ANN, BEN = 3, 4
ANNS, PUBLIC = 1, 2
HIDDEN = 5


@pytest.fixture
def beside(monkeypatch):
    """Two shelves hold these items in this order: one of Ann's own, and a public one. Item 5 is one nobody here may see."""
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {"calibre": None}})
    for tables in (db.Base, ub.Base):
        tables.metadata.create_all(engine)
    session = Session(engine)
    shelves = [ub.Shelf(id=ANNS, name="Ann's course", is_public=0, user_id=ANN),
               ub.Shelf(id=PUBLIC, name="A course", is_public=1, user_id=ANN)]
    session.add_all(shelves)
    order = {8: ["WEBM"], 2: ["MP4", "WEBM"], 6: ["PDF"], HIDDEN: ["MP4"], 1: ["MP3"], 7: ["EPUB", "MKV"], 4: []}
    for place, (number, formats) in enumerate(order.items()):
        book = db.Books("Lesson {}".format(number), "", "", None, None, "1", None, "", None, None, [])
        book.id = number
        session.add(book)
        session.add_all([db.Data(number, name, 1, "Lesson") for name in formats])
        session.add_all([ub.BookShelf(ub_shelf=holder, book_id=number, order=place) for holder in shelves])
    book = db.Books("On no shelf", "", "", None, None, "1", None, "", None, None, [])
    book.id = 9
    session.add_all([book, db.Data(9, "MP4", 1, "Lesson")])
    session.commit()
    monkeypatch.setattr(ub, "session", session)
    monkeypatch.setattr(shelf, "calibre_db", SimpleNamespace(session=session, common_filters=lambda: db.Books.id != HIDDEN))

    def ask(shelf_id, number, name="webm", user=ANN):
        monkeypatch.setattr(shelf, "current_user", SimpleNamespace(id=user, is_anonymous=user is None))
        with app.test_request_context():
            return [lesson and (lesson.id, lesson.title, lesson.format)
                    for lesson in shelf.lessons_beside(shelf_id, number, name)]
    ask.session = session
    yield ask
    session.close()
    engine.dispose()


@pytest.mark.parametrize("number, before, after", [
    (8, None, 2),       # the first
    (2, 8, 1),          # a PDF and an item this visitor may not see come next
    (1, 2, 7),
    (7, 1, None),       # the last but for an item without a file
])
def test_the_lessons_come_in_the_order_of_the_shelf(beside, number, before, after):
    assert [lesson and lesson[0] for lesson in beside(PUBLIC, number)] == [before, after]


@pytest.mark.parametrize("formats, playing, following", [
    (["MP4", "WEBM"], "webm", "WEBM"),          # the one that plays now
    (["MP3", "MKV", "MP4"], "webm", "MP4"),     # another film, in the format every browser plays
    (["MP3", "MKV"], "webm", "MKV"),
    (["MP4", "FLAC", "MP3"], "ogg", "MP3"),     # another sound
    (["PDF", "OGG"], "webm", "OGG"),            # no film at all
])
def test_an_item_with_several_formats_goes_on_in_the_one_that_fits(beside, formats, playing, following):
    beside.session.query(db.Data).filter(db.Data.book == 2).delete()
    beside.session.add_all([db.Data(2, name, 1, "Lesson") for name in formats])
    beside.session.commit()
    assert beside(PUBLIC, 8, playing)[1] == (2, "Lesson 2", following)


@pytest.mark.parametrize("user, shelf_id, seen", [
    (ANN, ANNS, True), (BEN, ANNS, False), (None, ANNS, False), (BEN, PUBLIC, True), (None, PUBLIC, True),
])
def test_a_private_shelf_tells_only_its_owner(beside, user, shelf_id, seen):
    assert beside(shelf_id, 2, user=user) == ([(8, "Lesson 8", "WEBM"), (1, "Lesson 1", "MP3")] if seen else [None, None])


@pytest.mark.parametrize("shelf_id, number", [
    (None, 2),          # opened from anywhere else
    (77, 2),            # a shelf that is gone
    (PUBLIC, 9),        # an item that has left the shelf
    (PUBLIC, HIDDEN),
])
def test_without_a_place_on_a_shelf_there_is_no_next_one(beside, shelf_id, number):
    assert beside(shelf_id, number) == [None, None]


def test_items_with_the_same_place_come_as_they_were_added(beside):
    beside.session.query(ub.BookShelf).update({"order": 0})
    beside.session.commit()

    assert [beside(PUBLIC, number)[1][0] for number in (8, 2, 1)] == [2, 1, 7]
