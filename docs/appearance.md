# Appearance: themes and accents

Two independent choices, both stored **on the profile**:

| Preference | Values |
| --- | --- |
| `users.theme` | `light`, `dark`, `system` |
| `users.accent` | `teal`, `indigo`, `plum`, `forest`, `clay`, `slate` |

It is the learner's preference, not the machine's: two people sharing a laptop
can each keep their own theme, and the choice follows the profile to another
browser. A new profile starts on `system` and `teal`; it never inherits the
previous profile's colours.

The values are validated on the server (`THEMES` and `ACCENTS` in
`services/profiles.py`), so an unknown value is a `422` rather than an unstyled
page.

### Why `localStorage` is still there

`localStorage` holds a **cache**, not the source of truth. The pre-paint script in
`index.html` runs before the profile request has resolved, and without a cached
value it cannot know the theme — which is a white flash on every full page load
for anyone using dark mode. The cache is a guess; whenever the profile disagrees
it wins, and every change writes both.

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

- The sound toggle is still device-level while the theme is per-profile. That is
  deliberate (a silent device is a property of the device, a colour is not), but
  it does mean the two preferences are stored in different places.
- The lesson `code` examples and tables inherit the accent, but there is no
  syntax highlighting anywhere, so no colour work beyond the accent is needed.
