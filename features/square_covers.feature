Feature: Square covers
    Testing the switch that draws every cover in a square

    Scenario Outline: Draw the covers in squares
        Given Calibre-Web is running and I am logged in as admin
        And the first page shows a book
        When I choose the theme <theme> and turn on square covers

        Then each cover on the first page sits whole in a square, over a blurred copy of itself
        And on a phone the rest of the square is <rest>
        And each cover has its own shape again once I turn them off

        Examples:
            | theme                | rest    |
            | Standard Theme       | blurred |
            | caliBlur! Dark Theme | plain   |
