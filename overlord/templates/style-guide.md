# <name>: Style Guide

Level: <level>

<!-- overlord:standard-document -->

<!-- What all screens share: the character of the product, and exact values. This is text. It shows no page and arranges none: each page is designed with its module, from its content.
Say what the design is before what it is not. What is not named here is allowed. Every project has the same numbers.
The tables that begin with "Token" become docs/style-guide.tokens.json.
Token names are lower case with hyphens and say what a value is for, not how it looks: text-muted, not gray-2.
Colors, type, sizes and states are exact values: somebody who never saw the project must get the same ones.
The notes in these marks say what belongs there. They disappear once the section is written. The line above stays: by it Overlord knows its document. -->

## 1. Character and brand
<!-- level: prototype -->
<!-- prototype: First what the design is: its character in three to five words, how it should feel at first sight, and the idea that carries it, in one sentence that a stranger would remember. How the idea shows in large things and in small ones, and from the top of a page to its end. In a tool for daily work the idea is mostly how the work feels: how calm, how dense, how fast. Then three principles that decide between two good designs. Last “### Too much would be”: where this idea would be overdone. The base: for the site of a company, a product, an event or a person it is its own brand, so “none” is usual. For an application with many controls it is the public design system whose rules hold where this guide says nothing, such as Fluent 2 on Windows, the Human Interface Guidelines on Apple's systems, Material 3 on Android or Carbon on the web. The name and the logo: files, smallest size, space around it, and where it is used. -->
<!-- standard: Other sizes and versions of the logo, the app icon at each size, and what keeps them recognizable. -->

## 2. Color
<!-- level: prototype -->
<!-- prototype: One row for each token, with one column for each theme. Without a light or dark theme leave its column out. Needed at least: the background, the surface on it, text, muted text, the main action and the text on it, the border, the focus ring, and success, warning and error. The rows under "Contrast pairs" name two tokens that meet; Overlord computes the contrast. A color that lets light through has eight digits, such as #12AB3480. Least is 4.5 for text (WCAG 1.4.3), and 3 for text from 24 px, or from 18.66 px in bold, and for icons, the borders of fields and the focus ring (1.4.11). -->

### Tokens

| Token | Dark | Light | Used for |
|---|---|---|---|

### Contrast pairs

| Foreground | Background | Least |
|---|---|---|

## 3. Typography
<!-- level: prototype -->
<!-- prototype: One row for each text style; four to eight are enough. Usual names: heading-l, heading-m, heading-s, body, body-small, code. The typeface is followed by what is used when it is missing. The line height is in px or a factor such as 1.4. A column “Letter spacing” may be added. The typeface of names and headings is chosen for the idea and is a file of the project, under a licence that allows it, such as the SIL Open Font License, so that it looks the same everywhere. System fonts are for running text, and for tools that should look like their system. Without a network, say here that it is missing and get it later, or draw the few large words as SVG. Below the table: the licence of each typeface and where its files are. -->

| Token | Typeface | Weight | Size | Line height | Used for |
|---|---|---|---|---|---|

## 4. Spacing, shape and elevation
<!-- level: prototype -->
<!-- prototype: One row for each value in px: the steps of the spacing scale (space-1, space-2), corners (radius-control, radius-panel), borders, the height of controls, and the smallest target, which is at least 24 by 24 px (WCAG 2.5.8) and 44 px for fingers. Below the table: how something shows that it lies above the rest, by shadow, border or color. -->

| Token | Value | Used for |
|---|---|---|

## 5. Components
<!-- level: prototype -->
<!-- prototype: A ### heading for each shared component (button, field, list, dialog, message). For each: when to use it and when not, its variants, and its look in every state that it has, by tokens: normal, pointed at, pressed, focused, selected, disabled, error. -->
<!-- standard: For each also its parts, its words, the keys it answers to and the name and role that a screen reader gets. Also empty and loading, and the components that are special to this product. -->

## 6. Frame and navigation
<!-- level: standard -->
<!-- standard: The frame around every screen, the grid, the main areas and how one moves between them. Smallest and usual window or screen, and what changes in between. A web page still works at a width of 320 px (WCAG 1.4.10). The patterns that come back, such as a list with its details, a form, or a question before something is lost. How the content of a page is arranged is not said here. -->

## 7. Content
<!-- level: standard -->
<!-- standard: Voice and tone, with an example and a counterexample. Capital letters, verbs on buttons, dates and numbers. Success, hint, warning and error message: what each says. -->

## 8. Accessibility
<!-- level: standard -->
<!-- standard: The standard that is met, WCAG 2.2 AA unless the specification asks for another, and how it is tested. The way with the keyboard, a focus that can be seen and is never hidden, names for screen readers, text at 200 %, states that are not told by color alone, the system's settings for contrast and less motion. Name what is not met, and why. -->

## 9. Motion
<!-- level: standard -->
<!-- standard: What changes on the screen over time, and why: what it tells the user, such as where something went, or what it gives the idea, such as one large movement that people remember. A drawing that looks as if it moved does not answer this. When each begins, how often, and when it ends. A scene on a page that scrolls begins when most of it is in the window, not with its first line. In a tool that is used all day movement is short and answers what the user did. One row for each duration, such as motion-fast with 120 ms. With less motion switched on in the system the result is there at once. -->

| Token | Value | Used for |
|---|---|---|

## 10. Iconography and images
<!-- level: standard -->
<!-- standard: The set with its licence, size and line width, when an icon stands without a word, and the manner of photos and drawings. What the project draws itself where the user has no pictures, such as SVG drawings, patterns or large type. How an empty screen looks. -->

## 11. Data visualization
<!-- level: technical -->
<!-- technical: Colors of the series in their fixed order for each theme, axes, labels, numbers in tables, and how series are told apart without color. "No charts" is a good answer. -->

## 12. The guide in use
<!-- level: prototype -->
<!-- prototype: Which of the two directions was chosen, in words, and why; or by what the look was given. A picture of the colors, the type and the shared parts in their states may stand here, ![Colors and parts](style-guide.png), with the line “For checking contrast and states. No model for a page.” No page stands here. -->

## 13. History
<!-- level: prototype -->
<!-- prototype: A table: date, what changed, why. -->
