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

/* At the end of a video or an audio file that was opened from a shelf, the next one there is offered (lessons.html). */
(function () {
    "use strict";

    var next = document.getElementById("next-lesson");
    var video = document.getElementById("video");

    // Some browsers wait for a click on the page before any sound. One that refuses leaves an empty player paused
    function mayPlay() {
        var trial = new Audio();
        var answer = trial.play();
        var allowed = !trial.paused;
        trial.pause();
        if (answer) {
            answer.catch(function () {});
        }
        return allowed;
    }

    function offer() {
        if (next) {
            next.className = "offered";
            next.focus();
        }
    }

    function playsAgain() {
        if (next) {
            next.className = "";
        }
    }

    if (video) {
        video.addEventListener("play", playsAgain);
        video.addEventListener("ended", function () {
            // a full screen would hide it, and keeps the keys until it has closed. An iPhone has one of its own
            if (next && document.fullscreenElement) {
                document.exitFullscreen().then(offer, offer);
                return;
            }
            if (next && video.webkitDisplayingFullscreen) {
                video.webkitExitFullscreen();
            }
            offer();
        });
        if (next) {
            next.addEventListener("keydown", function (event) {
                // these belong to the player
                if (/^( |Arrow.*)$/.test(event.key)) {
                    event.preventDefault();
                    video.focus();
                }
            });
        }
        return;
    }

    // so that the page can be moved out from under the player's bar
    document.body.style.paddingBottom = "60px";
    sm2BarPlayers.on = {play: playsAgain, end: offer};
    soundManager.onready(function () {
        if (location.hash === "#play" && mayPlay()) {
            sm2BarPlayers[0].actions.play();
        }
    });
}());
