# Banner

A one-line strip across the top of every page that states a standing fact about the account, such as "Demo account. Other visitors use it too, and it resets every night."

## Use

- Only for a fact that holds on every page and that the person must not miss. Today that is the demo account (decided 2026-12-01, `mockups/261201-per-user-settings-and-demo`, pick 5a-A).
- One banner at a time. It is not dismissible: it says something that stays true.
- Don't use it for an event (a job finished, a save failed). Events are a [Toast](../Toast/README.md) or an [Alert](../Alert/README.md).

## Anatomy

- Full width, above the sidebar and the header, outside the page's scroll.
- `accent-tint` fill, `accent-tint-ink` text, `body` size. The first words are bold and name the fact ("Demo account."); the rest says what it means for the reader.
- Padding `space-2` by `space-8`, centred text on a wide screen; `space-4` and left-aligned on a phone, where it may wrap to two lines.

## What the consumer provides

`src/components/layout/DemoBanner.vue`, rendered by `DefaultLayout.vue`. It shows itself when the signed-in user is a demo account.

## Do and don't

- Do keep it to one sentence after the bold words.
- Don't put a button in it. A banner informs; settings live on their own pages.

## Measured

`accent-tint-ink` on `accent-tint`: 4.8:1 light, 5.6:1 dark with the default violet (gate pair).
