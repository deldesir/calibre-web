"""Watch a video feature tests."""

import shutil
import subprocess
import time

import pytest
from pytest_bdd import (
    given,
    scenario,
    then,
    when,
)

from tests.functional.conftest import login_if_not_logged_in, visit_website

VIDEO = "document.getElementById('video')"


def wait_for(browser, script, seconds=20):
    """What a script gives once that is something, or the last nothing it gave"""
    end = time.monotonic() + seconds
    while not (result := browser.evaluate_script(script)) and time.monotonic() < end:
        time.sleep(0.2)
    return result


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
@scenario("watch_video.feature", "Turn on the subtitles of a video")
def test_turn_on_the_subtitles_of_a_video():
    """Turn on the subtitles of a video"""


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
@scenario("watch_video.feature", "Go on with a video where it was left")
def test_go_on_with_a_video_where_it_was_left():
    """Go on with a video where it was left"""


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
@scenario("watch_video.feature", "Go from one lesson of a shelf to the next")
def test_go_from_one_lesson_of_a_shelf_to_the_next():
    """Go from one lesson of a shelf to the next"""


@given("Calibre-Web is running and I am logged in as admin")
def _(browser, step_context):
    """Calibre-Web is running and I am logged in as admin"""
    visit_website(browser, step_context)
    login_if_not_logged_in(browser, "Admin", "changeme")


@when("I upload a video with subtitles and open it at its third second")
def _(browser, tmp_path, step_context):
    """I upload a video with subtitles and open it at its third second"""
    words = tmp_path / "words.srt"
    words.write_text("1\n00:00:00,000 --> 00:00:20,000\nBonjou tout moun\n", encoding="utf-8")
    video = tmp_path / "A lesson with subtitles.webm"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=20",
                    "-i", str(words), "-map", "0", "-map", "1", "-c:v", "libvpx", "-g", "10", "-c:s", "webvtt",
                    "-metadata:s:s:0", "language=hat", str(video)], check=True)
    browser.fill("btn-upload", str(video))
    assert browser.find_by_id("title").value == "A lesson with subtitles", "Expected to see the video's title"
    step_context["page"] = browser.url.replace("/admin/book/", "/book/")
    browser.visit(step_context["page"])
    browser.visit(browser.find_by_id("watchbtn").first["href"] + "#t=3")


@then("it plays from its third second")
def _(browser):
    """it plays from its third second"""
    assert wait_for(browser, f"{VIDEO}.currentTime >= 3"), "Expected the video to start at its third second"
    assert browser.evaluate_script(f"{VIDEO}.videoWidth") == 320, "Expected to see the picture"
    # yt-dlp needs the extension to know what the page plays
    assert browser.find_by_id("video").first["src"].endswith(".webm#t=3"), "Expected the address to name the video's format"
    assert not browser.find_by_id("unplayable").first.visible, "Expected no message about a video that can't be played"


@then("its subtitles show once I turn them on")
def _(browser):
    """its subtitles show once I turn them on"""
    assert wait_for(browser, f"{VIDEO}.textTracks.length") == 1, "Expected the player to offer the subtitles"
    track = f"{VIDEO}.textTracks[0]"
    assert browser.evaluate_script(f"[{track}.language, {track}.mode]") == ["ht", "disabled"], (
        "Expected the subtitles to wait until they are turned on"
    )
    browser.execute_script(f"{track}.mode = 'showing'")
    shown = f"{track}.activeCues && {track}.activeCues.length && {track}.activeCues[0].text"
    assert wait_for(browser, shown) == "Bonjou tout moun", "Expected to see the subtitles"


@then("the way back leads to the video in the library")
def _(browser, step_context):
    """the way back leads to the video in the library"""
    browser.find_by_id("back-button").first.click()
    assert browser.is_element_present_by_id("watchbtn", wait_time=10), "Expected to see the video's own page"
    assert browser.url == step_context["page"]


@when("I leave a video at its twentieth second")
def _(browser, tmp_path, step_context):
    """I leave a video at its twentieth second"""
    video = tmp_path / "A lesson of forty seconds.webm"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=40",
                    "-c:v", "libvpx", "-g", "10", str(video)], check=True)
    browser.fill("btn-upload", str(video))
    assert browser.find_by_id("title").value == "A lesson of forty seconds", "Expected to see the video's title"
    step_context["page"] = browser.url.replace("/admin/book/", "/book/")
    browser.visit(step_context["page"])
    step_context["video"] = browser.find_by_id("watchbtn").first["href"]
    browser.visit(step_context["video"] + "#t=20")
    play(browser)
    assert wait_for(browser, f"{VIDEO}.currentTime > 21"), "Expected the video to play"
    browser.visit(step_context["page"])


def play(browser):
    # a browser may wait for a click before a video plays, but not for one without a sound
    browser.execute_script(f"{VIDEO}.muted = true; {VIDEO}.play()")


@then("it opens there again")
def _(browser, step_context):
    """it opens there again"""
    browser.visit(step_context["video"])
    assert wait_for(browser, f"{VIDEO}.currentTime >= 21"), "Expected the video to go on where it was left"
    assert browser.evaluate_script(f"{VIDEO}.currentTime") < 28


@then("one click starts it over")
def _(browser):
    """one click starts it over"""
    browser.find_by_id("start-over").first.click()
    assert wait_for(browser, f"{VIDEO}.currentTime < 5"), "Expected the video to start over"
    assert wait_for(browser, f"!{VIDEO}.paused"), "Expected the video to play"


@then("once I have seen its end it is marked as read")
def _(browser, step_context):
    """once I have seen its end it is marked as read"""
    browser.execute_script(f"{VIDEO}.currentTime = 38")
    play(browser)
    assert wait_for(browser, f"{VIDEO}.ended"), "Expected the video to end"
    browser.visit(step_context["page"])
    assert browser.find_by_id("have_read_cb").first.checked, "Expected the video to be marked as read"


@then("it opens at its start")
def _(browser, step_context):
    """it opens at its start"""
    browser.visit(step_context["video"])
    assert wait_for(browser, f"{VIDEO}.readyState > 0"), "Expected the video to load"
    assert browser.evaluate_script(f"{VIDEO}.currentTime") < 5
    assert not browser.find_by_id("start-over").first.visible, "Expected nothing to start over"


@when("I put two videos on a shelf and open the first one from there")
def _(browser, tmp_path, step_context):
    """I put two videos on a shelf and open the first one from there"""
    browser.find_by_css("#nav_createshelf a").first.click()
    # these tests may run twice on one machine
    course = f"A course {time.time():.0f}"
    browser.fill("title", course)
    browser.find_by_id("submit").first.click()
    shelf = browser.find_by_xpath(f"//a[contains(@href, '/shelf/') and contains(., '{course}')]").first["href"]
    for title in ("The first lesson", "The second lesson"):
        video = tmp_path / (title + ".webm")
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                        "testsrc2=size=320x180:rate=10:duration=4", "-c:v", "libvpx", str(video)], check=True)
        # the page of the lesson before shows a title too
        browser.visit(shelf)
        browser.fill("btn-upload", str(video))
        assert browser.find_by_id("title").value == title, "Expected to see the video's title"
        step_context["page"] = browser.url.replace("/admin/book/", "/book/")
        browser.visit(step_context["page"])
        browser.find_by_id("add-to-shelf").first.click()
        browser.find_by_xpath(f"//ul[@id='add-to-shelves']//a[contains(., '{course}')]").first.click()
        assert browser.is_element_present_by_css("#remove-from-shelves a", wait_time=10), "Expected the video on the shelf"
    browser.visit(shelf)
    lesson = "//a[contains(@href, '/book/') and .//*[contains(text(), 'The first lesson')]]"
    browser.visit(browser.find_by_xpath(lesson).first["href"])
    browser.visit(browser.find_by_id("watchbtn").first["href"])


@then("the second one is offered when the first one ends")
def _(browser):
    """the second one is offered when the first one ends"""
    assert not browser.is_element_present_by_id("previous-lesson"), "Expected nothing before the first lesson"
    assert browser.find_by_id("next-lesson").first.text.split("\n") == ["Next", "The second lesson"]
    play(browser)
    offered = "document.activeElement.id === 'next-lesson' && document.activeElement.className === 'offered'"
    assert wait_for(browser, offered), "Expected the next lesson to be ready for one key or tap"


@then("one click opens it")
def _(browser):
    """one click opens it"""
    browser.find_by_id("next-lesson").first.click()
    assert browser.is_element_present_by_id("previous-lesson", wait_time=10), "Expected to see the second lesson"
    assert browser.title.endswith("The second lesson")
    assert browser.find_by_id("previous-lesson").first.text.split("\n") == ["Previous", "The first lesson"]
    assert not browser.is_element_present_by_id("next-lesson"), "Expected nothing after the last lesson"


@then("it shows no other lesson when it is opened from the library")
def _(browser, step_context):
    """it shows no other lesson when it is opened from the library"""
    browser.visit(step_context["page"])
    browser.visit(browser.find_by_id("watchbtn").first["href"])
    assert browser.is_element_present_by_id("video", wait_time=10)
    assert not browser.is_element_present_by_id("lessons"), "Expected no lesson before or after it"
