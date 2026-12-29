Feature: Watch a video
    A video opens on a page with a player, which offers its subtitles

    Scenario: Turn on the subtitles of a video
        Given Calibre-Web is running and I am logged in as admin
        When I upload a video with subtitles and open it at its third second

        Then it plays from its third second
        And its subtitles show once I turn them on
        And the way back leads to the video in the library

    Scenario: Go on with a video where it was left
        Given Calibre-Web is running and I am logged in as admin
        When I leave a video at its twentieth second

        Then it opens there again
        And one click starts it over
        And once I have seen its end it is marked as read
        And it opens at its start

    Scenario: Go from one lesson of a shelf to the next
        Given Calibre-Web is running and I am logged in as admin
        When I put two videos on a shelf and open the first one from there

        Then the second one is offered when the first one ends
        And one click opens it
        And it shows no other lesson when it is opened from the library
