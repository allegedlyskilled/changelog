# changesets

The entry is written as a fragment in `.changeset/`. The changelog file and the version are left alone.

`.changeset/quiet-foxes-sing.md`, added with the change:

```md
---
"slugkit": minor
---

Accented letters become their plain form in slugs, so `Café au lait` turns into `cafe-au-lait` instead of `caf-au-lait`.
```

`CHANGELOG.md` after `changeset version` at release time:

```md
# slugkit

## 1.3.0

### Minor Changes

- 7c41e2a: Accented letters become their plain form in slugs, so `Café au lait` turns into `cafe-au-lait` instead of `caf-au-lait`.

## 1.2.0

### Minor Changes

- 3d9b0f4: `slugify(text, { maxLength })` cuts a long slug at the last whole word that fits.

### Patch Changes

- a18c5e7: Slugs no longer end with a dash when the text ends with punctuation.
```
