# Appearance: themes and accents

Two independent choices, both stored **on the device** (`localStorage`), not on
the profile:

| Preference | Values |
| --- | --- |
| Theme | `light`, `dark`, `system` |
| Accent | `teal`, `indigo`, `plum`, `forest`, `clay`, `slate` |

Device-level for the same reason the sound toggle is: how bright a screen should
be is a property of the screen and the room. Two profiles on one laptop share a
monitor; the same profile opened on a phone should follow the phone.

## How it is wired

`ThemeProvider` writes `data-theme` and `data-accent` on `<html>`, and the
stylesheet keys off those two attributes. `index.html` runs a tiny inline script
that applies the stored values before the first paint; without it a dark-mode
learner sees a white page for the fraction of a second it takes React to mount,
which reads as a flash of the wrong theme on every navigation.

`system` follows `prefers-color-scheme` and keeps following it while the page is
open, so a laptop that switches to its night schedule does not need a reload.

## The rule that makes dark mode correct

**No surface may paint a literal colour.** A literal stays light and turns
unreadable on a dark background. Before this change the stylesheet had 69 literal
hex values (a hover border, an exam-trap text colour, a code block, the sticky
header's translucent cream…), so the palette was rebuilt as tokens and every one
of those literals was replaced. There are now zero literals outside the palette
block.

Two tokens exist specifically because one colour cannot serve two jobs:

- `--accent-dark` is an accent **fill** (button hover, gradient stop).
- `--accent-ink` is accent **as text** (links, the active nav item). It is darker
  than the accent in light mode and *lighter* in dark mode. Using the fill colour
  as text gave a contrast ratio of 2.53:1 on a dark surface — unreadable, and the
  kind of bug a screenshot does not obviously show.

The dark palette is not black: it is the same warm neutrals inverted, because a
pure black page with light text is harsh and makes borders disappear. Feedback
colours are lightened in dark mode, since a mid-tone red on a dark background
falls below the contrast a warning needs.

## Accents

An accent theme only re-declares the four accent tokens, so every accent keeps
the same contrast relationship with the surface around it. Each accent also has a
dark variant, because an accent tuned for white paper glows against a dark page.

## Verification

The audit used for this change compared computed `color` against the first
opaque ancestor background across five screens (`/`, `/lessons`, `/practice`,
`/statistics`, `/writing`) and reported anything below a 3.5:1 ratio. Two things
to know if you re-run it:

- Read the styles **after** a short delay: `.chip` and `.button` transition their
  background over 150 ms, and sampling mid-transition reports a false 1.09:1.
- The script cannot see gradient or translucent backgrounds, so text on the accent
  panel and on the sticky header shows up as false positives.

## Limitations

- No per-profile theme: two learners on one device share it.
- The lesson `code` examples and tables inherit the accent, but there is no
  syntax highlighting anywhere, so no colour work beyond the accent is needed.
