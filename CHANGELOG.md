# Changelog

## 1.3.0

- Preserve invalid inventory entries in Store v1 and list them separately, with the reason, for
  administrator review.
- Reserve quarantined IDs and report duplicate destinations explicitly.
- Add confirmed, revision-checked deletion for archived and quarantined entries. A quarantined
  entry without a usable revision reports a null revision.
- Exclude the opposite coil valve family from heating-only and cooling-only AHUs.
- Report skipped simulation blocks and identify numeric parameters that require a value.
- Reload the catalog on entry setup and version the panel asset from the manifest.
- Keep native dashboard creation and saving validated simulation sheets as BAS Wire Sheet drafts,
  both after explicit confirmation and never overwriting existing items. Each can now also be
  downloaded as JSON for offline review.
