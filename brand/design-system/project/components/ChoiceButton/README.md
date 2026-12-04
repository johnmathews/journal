# ChoiceButton

A full-width button that names one thing to open and says in a line what it is, used where a person picks one of a few, such as a demo diary on the sign-in page.

## Use

- For two to five choices that each act at once when pressed: "Samuel Pepys" opens his diary. Decided 2026-12-04, `mockups/261204-try-the-demo`, option B.
- Stack them, `space-2` apart, under whatever revealed them. They are buttons, not radios: there is nothing to confirm afterwards.
- Don't use one for a setting that is kept (use radios or a [Switch](../Switch/README.md)), or for a single action (use a [Button](../Button/README.md)).

## Anatomy

- `panel` fill, a 1px `control-border` edge, radius `md`, padding 12px by 14px; `tile` fill on hover; the solid 2px `focus` ring.
- **Name:** `body` size, semibold, `ink`. **Line:** 13px, `ink-secondary`, optional: a choice without one shows its name alone.
- Disabled (while the pick is being acted on) fades to 50%, the system's rule.

## What the consumer provides

`LoginView.vue` draws them inline (`data-testid="demo-choice-<corpus>"`) for the demo diaries that `GET /api/auth/config` lists, under the "Try the demo" button, with the note "Read only. Other visitors use it too, and it resets every night."

## Measured

Edge `control-border` on `panel` 4.8 / 3.0:1; line `ink-secondary` on `panel` 7.6 / 8.4:1 and on hover `tile` 7.2 / 5.9:1.
