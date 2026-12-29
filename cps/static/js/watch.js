/* This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
 *
 *  This program is free software: you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation, either version 3 of the License, or
 *  (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License
 *  along with this program. If not, see <http://www.gnu.org/licenses/>.
 */

/* The page of a video. Its address may end with the moment to start at, such as #t=90 (seconds).
 * Without one, the video goes on from the place where this visitor left it. */
(function () {
    "use strict";

    var video = document.getElementById("video");
    var unplayable = document.getElementById("unplayable");
    var startOver = document.getElementById("start-over");
    // whether the file holds a picture, once the server has looked
    var hasPicture = false;
    // Calibre-Web keeps the place of a user, the browser that of a guest
    var bookmarkUrl = video.getAttribute("data-bookmark-url");
    var guestKey = "calibre.video.position." + location.pathname;
    // the place that was kept last, in seconds. 0 for none
    var place = parseFloat(bookmarkUrl ? video.getAttribute("data-bookmark") : guestPlace()) / 1000 || 0;
    // whether the video went on from there, or has a new place
    var settled = false;
    var played = false;
    var finished = false;
    // where a jump to the end landed, and whether Calibre-Web has what was sent last
    var landed = null;
    var saved = true;

    // the browser itself goes to the moment, as it does when a link opens the bare file
    function goToMoment() {
        if (/^#t=/.test(location.hash)) {
            video.src = video.src.split("#")[0] + location.hash;
        }
    }

    // a link has gone before the place that was kept, and a shorter file may have taken the place of the one that was left
    function goOn() {
        if (!settled && video.currentTime < 10 && place > 0 && place < video.duration && !/^#t=/.test(location.hash)) {
            settled = true;
            video.currentTime = place;
            startOver.hidden = false;
        }
    }

    // a browser may be told to keep nothing, and then says so with an error
    function guestPlace(value) {
        try {
            if (value) {
                localStorage.setItem(guestKey, value);
            } else if (value === "") {
                localStorage.removeItem(guestKey);
            }
            return localStorage.getItem(guestKey);
        } catch (e) {
            return "";
        }
    }

    // the last ten seconds, or the second half of a video that is shorter than twenty
    function nearEnd() {
        return video.duration - video.currentTime <= Math.min(10, video.duration / 2);
    }

    // While it loads, the length of some films in Firefox is only that of the part it has
    function atEnd() {
        return video.ended || (nearEnd() && video.networkState !== video.NETWORK_LOADING);
    }

    // The first ten seconds and the end have no place
    function currentPlace() {
        return video.currentTime < 10 || atEnd() ? 0 : video.currentTime;
    }

    // A jump to the end is only a look, until the video has played from there and stops.
    // A place after the end stays, since the video may still turn out to be longer
    function tooSoon() {
        return !played || video.seeking ||
            (landed !== null && nearEnd() && !(video.ended && video.duration - landed > 1)) ||
            (place >= video.duration && !video.ended);
    }

    // Keeps the place, unless it's the one kept last
    function keep(leaving) {
        var end = atEnd();
        var now = currentPlace();
        if (tooSoon() || (now === place && end === finished && saved)) {
            return;
        }
        settled = true;
        place = now;
        finished = end;
        saved = true;
        // in milliseconds, as the audio player has it
        now = now ? String(Math.round(now * 1000)) : "";
        if (!bookmarkUrl) {
            guestPlace(now);
            return;
        }
        var data = new FormData();
        data.append("csrf_token", video.getAttribute("data-token"));
        data.append("bookmark", now);
        if (end) {
            data.append("finished", "1");
        }
        // a page that closes takes its other requests with it
        if (!leaving || !navigator.sendBeacon || !navigator.sendBeacon(bookmarkUrl, data)) {
            var request = new XMLHttpRequest();
            request.open("POST", bookmarkUrl);
            // without an answer, or with the page to log in, the next pause sends it again
            request.onloadend = function () {
                saved = request.status === 201 || request.status === 204;
            };
            request.send(data);
        }
    }

    function check() {
        // a connection that was lost halfway says nothing of the video
        var failed = video.error && video.error.code !== video.error.MEDIA_ERR_NETWORK;
        // some browsers play the sound alone when they can't show the picture
        var blind = hasPicture && video.readyState > 0 && !video.videoWidth;
        unplayable.hidden = !failed && !blind;
    }

    // Subtitles take the server a while, and it turns a visitor away when enough others wait.
    // Gives a function that asks again three seconds later, for a minute in all
    function patient(ask) {
        var tries = 20;
        return function () {
            if (tries > 0) {
                tries -= 1;
                setTimeout(ask, 3000, tries);
            }
        };
    }

    function offer(subtitle) {
        var track = document.createElement("track");
        track.kind = "subtitles";
        track.label = subtitle.label;
        track.srclang = subtitle.srclang;
        track.src = subtitle.src;
        track.addEventListener("error", patient(function (tries) {
            // the same address again would change nothing
            track.src = subtitle.src + "?try=" + tries;
        }));
        video.appendChild(track);
    }

    function list() {
        var request = new XMLHttpRequest();
        request.open("GET", video.getAttribute("data-subtitles"));
        // which gives nothing when the page to log in comes instead
        request.responseType = "json";
        request.onload = function () {
            var answer = request.response;
            if (request.status === 503) {
                listAgain();
            } else if (request.status === 200 && answer) {
                hasPicture = answer.has_picture;
                answer.tracks.forEach(offer);
                check();
            }
        };
        request.send();
    }
    var listAgain = patient(list);

    video.addEventListener("error", check);
    video.addEventListener("loadedmetadata", check);
    video.addEventListener("timeupdate", function () {
        goOn();
        played = played || (!video.paused && !video.seeking);
        var now = currentPlace();
        // every 30 seconds, as the audio player does, and when a place begins or ends
        if (atEnd() !== finished || !now !== !place || Math.abs(now - place) >= 30) {
            keep();
        }
    });
    video.addEventListener("seeking", function () {
        landed = nearEnd() ? video.currentTime : null;
    });
    video.addEventListener("pause", function () {
        keep();
    });
    // a phone that closes a page later says nothing more
    document.addEventListener("visibilitychange", function () {
        if (document.hidden) {
            keep(true);
        }
    });
    window.addEventListener("pagehide", function () {
        keep(true);
    });
    startOver.addEventListener("click", function () {
        startOver.hidden = true;
        video.currentTime = 0;
        video.play();
    });
    window.addEventListener("hashchange", goToMoment);
    goToMoment();
    // The video may have been faster than this script. Firefox learns the length of some films while they load
    goOn();
    video.addEventListener("loadedmetadata", goOn);
    video.addEventListener("durationchange", goOn);
    check();
    list();
    // the space bar and the arrow keys work at once, as they do on the bare file
    video.focus();
}());
