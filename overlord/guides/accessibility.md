# Accessibility

For everything that people see or operate: websites, apps, editors, games. Not for a library or a command without output for people. It is cheap while a screen is being designed and expensive afterwards, so it is a requirement from the start and tested with every module.

## 1. The requirement

Propose this quality requirement in section 3.2 of the specification, in the first release with an interface. It goes on counting in all later ones, also when it is finished:

```markdown
- **NFR-n**: Everybody can use the product, also with a keyboard alone, a screen reader, large text or weak sight: WCAG 2.2, level AA.
  - Check: The automatic test finds nothing on any screen. Every main flow also works by hand: with the keyboard alone, with a screen reader, with text at 200 %, without color, with high contrast, with less motion, and after wrong input.
```

A game, an engine or another program that draws its own screens has no automatic test like that. Its check is the manual one, with the [Xbox Accessibility Guidelines](https://learn.microsoft.com/gaming/accessibility/guidelines) beside WCAG. `save_design` looks for the name of the standard, or of this guide.

Only the user can leave it out, such as for a prototype that nobody else sees. Then its ID stands under 3.3 with the reason. `save_design` refuses a visual interface without such a requirement.

Ask in the interview: “Who will use it, and in which countries? Does a government or a school use or pay for it? Does it sell something to consumers?” This decides which law may apply. Write the answer into section 4:

| Where | What | Source |
|---|---|---|
| USA, businesses open to the public | The ADA applies to their websites. No technical standard is set in a regulation; the Department of Justice names WCAG as helpful guidance | [ada.gov](https://www.ada.gov/resources/web-guidance/) |
| USA, state and local governments, also through a contractor | WCAG 2.1 AA for web and mobile apps, from 26 April 2027, or 26 April 2028 for fewer than 50,000 people and special districts | [ada.gov](https://www.ada.gov/resources/2024-03-08-web-rule/) |
| USA, federal agencies and what they buy | Section 508 | [section508.gov](https://www.section508.gov/manage/laws-and-policies/) |
| European Union, products and services for consumers, such as shops, banking, e-books, tickets | European Accessibility Act, since 28 June 2025. There are exceptions, such as for very small service companies | [Directive 2019/882](https://eur-lex.europa.eu/eli/dir/2019/882/oj) |

This was checked in December 2026. Laws and dates change, and other countries have their own: look at the source again before you rely on a row. What meets WCAG 2.2 also meets 2.1 and 2.0, so 2.2 AA is the safe choice. **Never say that a product is “compliant” or cannot be sued.** Say what was tested, with what result, and that a lawyer answers whether a law applies.

## 2. Build it in

- **Use what the platform has:** real buttons, links, fields, lists, headings and dialogs. They bring keyboard, focus, name and role with them. ARIA (extra names and roles in HTML for screen readers) is only for controls that the platform does not have, and wrong ARIA is worse than none.
- **Keyboard:** everything works without a mouse, in the order in which one reads. The focus can always be seen and is not covered. A dialog takes the focus, keeps it, closes with Escape and gives it back.
- **Names:** every control has a name that says what it does, every field a label that stays, every picture an alternative text or an empty one when it only decorates. A title for each page, its language, one main heading, landmarks.
- **Seeing:** contrast 4.5 for text and 3 for large text, icons and the edges of controls. Nothing is told by color alone. Text can grow to 200 %, and a page works at a width of 320 px without scrolling to the side.
- **Operating:** targets of at least 24 by 24 px, another way for everything that needs dragging, enough time, no more than three flashes in a second, and less motion when the system asks for it.
- **Understanding:** an error says what is wrong and how to correct it, next to its field and to the screen reader. Nothing that was entered is asked for twice. Signing in needs no puzzle, and pasting a password works.
- **Sound and video:** captions, a transcript, and nothing that plays by itself.
- **Changes without a new page**, such as “saved” or new results, are announced (`role="status"`).
- **Games and drawn surfaces:** keys that can be changed, subtitles, text size, modes for color blindness, no fast reaction unless the game is about speed. What is drawn on a canvas needs the same content as real elements, or a list beside it.

Do not add a widget that promises to repair accessibility afterwards. Repair the page.

## 3. Test it

**With every check:** an automatic test of every screen in its main states, light and dark, in the project's own tests. For pages, also in Tauri or Electron: [axe-core](https://github.com/dequelabs/axe-core), such as through Playwright, with the tags `wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa` and `wcag22aa`. Windows programs: Accessibility Insights. Android and Apple: the accessibility checks of their test tools. An exception stands in the test with its reason.

**By hand, for each main flow:** tools cannot decide it alone ([W3C](https://www.w3.org/WAI/test-evaluate/tools/selecting/)). Run the program and note for each line what you saw:

1. The whole flow with the keyboard alone: order, visible focus, no trap, Escape.
2. Names, roles, states and messages as the screen reader gets them: read the accessibility tree of the running program, not the source. Only a person who uses a screen reader can say whether it is easy to follow. Ask the user to try it, or write that nobody did.
3. Text at 200 %, and a page at 320 px: nothing cut off or covered.
4. Without color (a gray picture), with high contrast, with less motion.
5. Each form with mistakes in it.

**Before a release (4.3):** all main flows again, the results in the validation results. For a public website or product write an accessibility statement from them: the standard that is aimed at, what is known not to work, how it was tested, and a contact for problems ([W3C](https://www.w3.org/WAI/planning/statements/)). Only what is true: a wrong statement is worse than none. The user approves it before it is published.
