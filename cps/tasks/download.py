import json
import math
import os
import re
import select
import sqlite3
import subprocess
import sys
from datetime import datetime
from flask_babel import lazy_gettext as N_, gettext as _
from datetime import timezone
from flask import g
from markupsafe import escape, Markup
from sqlalchemy import func
from cps import app, ub

from cps.constants import XKLB_DB_FILE, EXTENSIONS_VIDEO, LB_WRAPPER
from cps.services.worker import STAT_FINISH_SUCCESS, STAT_FAIL, STAT_STARTED, STAT_WAITING
from cps.subproc_wrapper import process_open
from cps.tasks.process_task import ProcessTask
from .. import logger

log = logger.create()

SLOW_AFTER = 120  # seconds without a line from lb-wrapper
VIDEO_EXTENSIONS = tuple("." + ext for ext in EXTENSIONS_VIDEO)


def lb_wrapper_env():
    """In a virtual environment, put its bin folder first on PATH, so lb-wrapper
    uses the lb and yt-dlp installed with Calibre-Web from requirements.txt."""
    env = os.environ.copy()
    path = env.get("PATH") or os.defpath
    if sys.prefix != sys.base_prefix:
        path = os.pathsep.join([os.path.dirname(sys.executable), path])
    env["PATH"] = path
    return env


def find_downloaded_video(book_path):
    return next((os.path.join(book_path, name) for name in os.listdir(book_path)
                 if name.lower().endswith(VIDEO_EXTENSIONS)), None)


def format_duration(seconds):
    """Seconds as HH:MM:SS, with the hours counted past 24."""
    minutes, seconds = divmod(int(float(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


class VideoProgress:
    """How much of a video has come, from 0 to 1, read from lb-wrapper's lines. A picture and a sound that come apart are
    two files: yt-dlp gives the size of each before the first, then xklb says how much of each has come"""

    def __init__(self):
        self.done = 0
        self.shares = []  # what part of the video each file is
        self._expect_first_file()

    def _expect_first_file(self):
        self.file = -1
        self.whole = True  # the last line said 100 %
        self.bytes = math.inf  # what the last line said has come of its file

    def read(self, line):
        sizes = re.match(r"\[file sizes\] (\[.*\])$", line)
        if sizes:
            files = json.loads(sizes[1]) or [{}]  # none are listed when it is one file
            sizes = [file.get("filesize") for file in files]
            if not all(sizes):
                sizes = [file.get("tbr") or 128 for file in files]  # a sound often comes without its bitrate
            self.shares = [size / sum(sizes) for size in sizes]
            self._expect_first_file()
            return
        progress = re.match(r"downloading\s+([\d.]+)%.*\s(\d+|None) bytes$", line)
        if not progress or not self.shares:
            return
        part = float(progress[1]) / 100
        came = math.inf if progress[2] == "None" else int(progress[2])  # None: all of it was there already
        # Fewer bytes than before begin the next file once this one is whole. Until then its download began again
        if came == math.inf or self.whole and came < self.bytes:
            if self.file < 0:
                self.done = 0  # a new try counts again, from what is there already
            self.file = min(self.file + 1, len(self.shares) - 1)  # subtitles after the last file add nothing
        elif self.whole and part < 1:
            self.done = 0  # 100 % was a guess, of a file whose size the site does not give
        self.whole = part == 1
        self.bytes = came
        self.done = max(self.done, sum(self.shares[:self.file]) + self.shares[self.file] * part)


class TaskDownload(ProcessTask):
    def __init__(self, task_message, media_url, current_user_name, shelf_id, duration, live_status):
        super(TaskDownload, self).__init__(task_message)
        self.message = task_message
        self.media_url = media_url
        self.media_url_link = url_link(media_url)
        self.current_user_name = current_user_name
        self.shelf_id = shelf_id
        self.duration = format_duration(duration) if duration else "unknown"
        self.live_status = live_status
        self.start_time = self.end_time = datetime.now(timezone.utc)
        self.stat = STAT_WAITING
        self.progress = 0

    def _set_failure(self, message):
        self.error = message
        self.message = None

    def run(self, worker_thread):
        """Run the download task"""
        self.worker_thread = worker_thread
        self.end_time = datetime.now(timezone.utc)
        self.stat = STAT_STARTED
        self.progress = 0

        if self.media_url:
            subprocess_args = [LB_WRAPPER, "dl", self.media_url]
            log.info("Subprocess args: %s", subprocess_args)

            # Execute the download process using process_open
            try:
                # Nothing reads the script's error output here, and a pipe that fills up
                # would stop the script.
                p = process_open(subprocess_args, env=lb_wrapper_env(), serr=subprocess.DEVNULL, newlines=True, new_session=True)
                self.stop_on_cancel(p)

                downloading = Markup("Downloading {}...").format(self.media_url_link)
                if self.live_status == "was_live":
                    downloading += f" (formerly live video, length/duration {self.duration})"
                self.message = downloading
                progress = VideoProgress()
                rest = b""
                last_output = None  # lb-wrapper first updates yt-dlp, and says nothing meanwhile

                # lb-wrapper may try up to three times: read on until it ends
                while p.poll() is None:
                    self.end_time = datetime.now(timezone.utc)
                    if not select.select([p.stdout], [], [], 0.1)[0]:
                        if last_output and self.progress < 0.99 and (self.end_time - last_output).total_seconds() >= SLOW_AFTER:
                            self.message = Markup("{} is taking longer than expected. It could be a stuck download due to unavailable fragments (<a href='https://github.com/yt-dlp/yt-dlp/issues/2137' target='_blank'>yt-dlp/yt-dlp#2137</a>) and/or an error in xklb's media_check. Please wait as we keep trying. See <a href='https://github.com/iiab/calibre-web/pull/223' target='_blank'>#223</a> for more info.").format(self.media_url_link)
                        continue
                    # All there is, since readline() would keep the lines after the first from select()
                    output = os.read(p.stdout.fileno(), 65536)
                    if not output:
                        break
                    last_output = self.end_time
                    self.message = downloading
                    *lines, rest = (rest + output).split(b"\n")
                    for line in lines:
                        progress.read(line.decode(errors="replace"))
                    # 2024-01-10: 99% (a bit arbitrary) is explained here...
                    # https://github.com/iiab/calibre-web/pull/88#issuecomment-1885916421
                    self.progress = min(0.99, progress.done)
                    if not progress.done and 1e6 <= progress.bytes < math.inf:  # of an unknown size
                        self.message = downloading + f" {progress.bytes // 1000000} MB so far"
                p.wait()
                self.refuse_cancel()  # from here on the video goes into the library
                self.message = downloading
                if self.was_cancelled():
                    return

                # Database operations
                with sqlite3.connect(XKLB_DB_FILE) as conn:
                    try:
                        requested_file_row = conn.execute(
                            "SELECT path FROM media WHERE webpath = ? AND path NOT LIKE 'http%'",
                            (self.media_url,),
                        ).fetchone()
                        requested_file = requested_file_row[0] if requested_file_row else None

                        # Abort if there is not a path
                        if not requested_file or not os.path.isfile(requested_file):
                            log.info("No path found in the database")
                            error = conn.execute(
                                "SELECT error, webpath FROM media WHERE webpath = ?",
                                (self.media_url,),
                            ).fetchone()
                            if error and error[0]:
                                log.error("[xklb] An error occurred while trying to download %s: %s", error[1], error[0])
                                # yt-dlp's note about the sizes it wrote for VideoProgress says nothing about the error
                                reason = re.sub(r"\n?\[info\] Writing '\[file sizes\].*", "", error[0])
                                self._set_failure(f"{error[1]} failed to download: {reason}")
                            else:
                                log.error("%s failed to download: No path or error found in the database (likely the video failed due to unavailable fragments?)", self.media_url)
                                self._set_failure(Markup("{} failed to download: No downloaded file was recorded in the database.").format(self.media_url_link))
                            media_row = conn.execute(
                                "SELECT id FROM media WHERE webpath = ?",
                                (self.media_url,),
                            ).fetchone()
                            if media_row:
                                conn.execute("DELETE FROM media WHERE id = ?", (media_row[0],))
                                conn.execute("DELETE FROM captions WHERE media_id = ?", (media_row[0],))
                            return
                    except sqlite3.Error as db_error:
                        log.error("An error occurred while trying to connect to the database: %s", db_error)
                        self._set_failure(Markup("{} failed to download: {}").format(self.media_url_link, db_error))
                        return

                    self.message = self.message + "\n" + f"Almost done..."
                    book_id, book_title, new_video_path = self._add_to_library(requested_file)
                    # A link relative to the Tasks page, which sits at the top of Calibre-Web's address
                    file_downloaded = Markup('<a href="book/{}">{}</a>').format(book_id, book_title)
                    self.message = Markup("Successfully downloaded {} to <br><br>{}").format(self.media_url_link, file_downloaded)
                    new_video_path = find_downloaded_video(new_video_path)
                    if not new_video_path:
                        self._set_failure(Markup("{} failed to download: Calibre-Web did not receive a video file.").format(self.media_url_link))
                        return
                    # 2024-02-17: Dedup Design Evolving... https://github.com/iiab/calibre-web/pull/125
                    conn.execute("UPDATE media SET path = ? WHERE webpath = ?", (new_video_path, self.media_url))
                    conn.execute("UPDATE media SET webpath = ? WHERE path = ?", (f"{self.media_url}&timestamp={int(datetime.now().timestamp())}", new_video_path))
                    self.progress = 1.0

                conn.close()

            except Exception as e:
                log.error("An error occurred during the subprocess execution: %s", e)
                try:
                    error = self.read_error_from_database()
                except sqlite3.Error as db_error:
                    error = db_error
                self._set_failure(Markup("{} failed to download: {}").format(self.media_url_link, error or e))

            finally:
                self.end_time = datetime.now(timezone.utc)
                if self.progress == 1.0:
                    self.stat = STAT_FINISH_SUCCESS
                    log.info("Download task for %s completed successfully", self.media_url)
                else:
                    self.stat = STAT_FAIL

        else:
            log.info("No media URL provided - skipping download task")

    def _add_to_library(self, requested_file):
        """Add the downloaded file to the library, and to the playlist's shelf, as the user who asked for it"""
        from cps.editbooks import move_mediafile  # editbooks imports this module
        ub_session = ub.init_db_thread()
        try:
            user = task_user(ub_session, self.current_user_name)
            with app.test_request_context():
                g._login_user = user  # the upload code reads current_user
                g.media_task = True
                book_id, book_title, book_path = move_mediafile(requested_file)
            if self.shelf_id is not None:
                # The book is in the library by now: a shelf that is gone or busy does not undo the download
                try:
                    shelf = ub_session.query(ub.Shelf).filter(ub.Shelf.id == self.shelf_id).one()
                    max_order = ub_session.query(func.max(ub.BookShelf.order)).filter(ub.BookShelf.shelf == shelf.id).scalar()
                    shelf.books.append(ub.BookShelf(shelf=shelf.id, book_id=book_id, order=(max_order or 0) + 1))
                    shelf.last_modified = datetime.now(timezone.utc)
                    ub_session.commit()
                except Exception as e:
                    ub_session.rollback()
                    log.error("Book %s was not added to shelf %s: %s", book_id, self.shelf_id, e)
        finally:
            ub_session.close()
        return book_id, book_title, book_path

    def read_error_from_database(self):
        """Read the error from the database"""
        with sqlite3.connect(XKLB_DB_FILE) as conn:
            error_row = conn.execute(
                "SELECT error FROM media WHERE webpath = ?",
                (self.media_url,),
            ).fetchone()
        conn.close()
        return error_row[0] if error_row else None

    @property
    def name(self):
        return N_("Download")

    def __str__(self):
        return f"Download task for {self.media_url}"


def url_link(url):
    """The address as a link that opens in a new tab, or as text when it is not a web address"""
    if re.match(r"https?://", url, re.IGNORECASE):
        return Markup('<a href="{0}" target="_blank">{0}</a>').format(url)
    return escape(url)


def guest_user(ub_session):
    from cps.constants import ROLE_ANONYMOUS
    return ub_session.query(ub.User).filter(ub.User.role.op('&')(ROLE_ANONYMOUS) == ROLE_ANONYMOUS).first()


def task_user(ub_session, user_name):
    """The user who asked for the task, or Guest if that account was renamed or deleted since"""
    return ub_session.query(ub.User).filter(ub.User.name == user_name).first() or guest_user(ub_session)
