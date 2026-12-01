# Locked

How a control looks when the account may not use it: still on screen, faded, marked with a padlock, with one line that says why. Today it marks what a shared demo account cannot change.

## Use

- For a control that exists but is refused for this account, such as notifications, fitness connections, API keys, the display name and pronouns in a demo account (decided 2026-12-01, `mockups/261201-per-user-settings-and-demo`, pick 5b-B). Showing it tells a visitor the feature exists.
- Put the lock line above or below the locked controls, once per group, not on every control.
- A locked tab or navigation link keeps working: it opens the page, where the lock line explains. Only the controls on that page are disabled.

## Anatomy

- **Padlock:** a 12px glyph (14px beside `body` text) in `ink-secondary`, after a tab's or link's label, or before the lock line's text. Decorative: the words carry the meaning, and a tab adds "(locked in the demo account)" for screen readers.
- **Lock line:** `caption` (or `body` above a whole page of controls) in `ink-secondary`, at full colour: "Locked in the demo account. In your own account you can change these." It names what is locked, then where it can be done.
- **Locked controls:** disabled, at 50% opacity, the system's rule for disabled. Text people must read (a file's contents, a list of keys) stays at full colour; a text box becomes read-only rather than disabled.

## What the consumer provides

`LockIcon.vue` (the padlock, `data-testid="lock-icon"`) and `LockLine.vue` (the line, `size` `sm` or `md`, the words in the slot). A whole panel of controls goes inside `<fieldset :disabled>` with `opacity-50`, which disables every control in it at once.

## Do and don't

- Do say where the reader can do the thing ("In your own account …").
- Don't fade the lock line, and don't hide a locked control: the 5b-A "hide it" option was not picked.
- Don't use the error colours. Locked is not a failure.

## Measured

`ink-secondary` on `panel` 7.6 / 8.4:1 and on `canvas` (gate pairs). Faded controls are disabled, so WCAG sets them no contrast minimum.
