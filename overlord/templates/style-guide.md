# <name>: Style Guide

Level: <level>

<!-- overlord:standard-document -->

<!-- What all screens share. Screens themselves are planned with their module. Every project has the same numbers.
Exact values only: somebody who never saw the project must get the same result.
The notes in these marks say what belongs there. They disappear once the section is written. -->

## 1. Identity
<!-- level: prototype -->
<!-- prototype: What it should feel like, in three words, and what it must never look like. The name and the logo: files, smallest size, space around it, and where it is used. -->
<!-- standard: Other sizes and versions of the logo, the app icon at each size, and what must not be done with them. -->

## 2. Color
<!-- level: prototype -->
<!-- prototype: One row for each role, with one column for each theme. Without a light or dark theme leave its column out. The rows under "Readable pairs" name a text role and the role behind it; Overlord computes the contrast. Least is 4.5 for text, and 3 for text from 24 px or for lines, icons and the focus ring. -->

### Roles

| Role | Dark | Light | Used for |
|---|---|---|---|

### Readable pairs

| Text | Background | Least |
|---|---|---|

## 3. Type
<!-- level: prototype -->
<!-- prototype: Typefaces with their licence and where the files are, and what is used when one is missing. Then a table: role, typeface and weight, size / line in px, used for. Four to seven roles are enough. -->

## 4. Space and shape
<!-- level: prototype -->
<!-- prototype: The steps of the spacing scale and what each is for. Corners, line widths, shadows. Height of buttons and fields, smallest target. -->

## 5. Parts and states
<!-- level: prototype -->
<!-- prototype: For each shared part (button, field, list, dialog, message): the look in each state that it has, by roles and values from above: normal, pointed at, pressed, focused, selected, disabled, error. Which button is the main one, and how many there may be. -->
<!-- standard: Also empty and loading, and the parts that are special to this product. -->

## 6. Layout and navigation
<!-- level: standard -->
<!-- standard: The frame around every screen, the main areas and how one moves between them. Smallest and usual window or screen, and what changes in between. -->

## 7. Words
<!-- level: standard -->
<!-- standard: How the product speaks, with an example and a counterexample. Capital letters, verbs on buttons, dates and numbers. Success, hint, warning and error message: what each says. The question before something is lost. -->

## 8. Accessibility
<!-- level: standard -->
<!-- standard: The way with the keyboard, order and return of the focus, names for screen readers, larger text, states that are not told by color alone, less motion. Which standard is met, such as WCAG 2.2 AA. -->

## 9. Motion
<!-- level: standard -->
<!-- standard: What moves, how long in ms, and what it tells the user. What happens with less motion switched on. "Nothing moves" is a good answer. -->

## 10. Icons and pictures
<!-- level: standard -->
<!-- standard: The set with its licence, size and line width, when an icon stands without a word, and how photos, drawings and empty screens look. -->

## 11. Charts and data
<!-- level: technical -->
<!-- technical: Colors of the series in their fixed order for each theme, axes, labels, numbers in tables, and how series are told apart without color. "No charts" is a good answer. -->

## 12. Example
<!-- level: prototype -->
<!-- prototype: A picture of one page with the palette, the type and the shared parts in their states, and below it the main screen with real content: ![What it shows](style-guide.png). -->
<!-- standard: Also the narrow window, and the other theme if there is one. -->

## 13. History
<!-- level: prototype -->
<!-- prototype: A table: date, what changed, why. -->
