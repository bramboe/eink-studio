# AGPL and private use

29 November 2026

This is a practical interpretation, not legal advice. In general, AGPL obligations are triggered when software is conveyed to others or offered to others as a network service. Private use at home does not by itself require publishing changes.

## Private use

Code may be reused, modified, and combined for private use without publishing it. The AGPL network-source requirement concerns users who interact with the modified service over a network; using the service at home for oneself or one's household is not the same as offering it to the public.

This means varanu5's work may be a practical starting point for a private build, including the panel driver, colour waveforms, and BLE maintenance mode.

## Publishing on GitHub

Publishing the project is distribution. The repository therefore uses AGPL-3.0 and should preserve the applicable upstream copyright and license notices:

- MIT and Apache-2.0 code can generally be incorporated into an AGPL project, subject to their notices and terms.
- MPL-2.0 code, including open-PicPak, can generally be combined in a larger AGPL project while retaining MPL obligations for covered files.
- Do not relicense a combined work under a more permissive license such as MIT if it contains AGPL-covered code.
- Credit varanu5, open-PicPak, and other upstream sources in the relevant files and documentation.

## Effect on the project plan

- varanu5's AGPL firmware can be a useful base rather than something to avoid, subject to compatibility and technical validation.
- The licensing task is to preserve notices and select AGPL-3.0 for the project when publishing.

## Correction

Earlier notes described Tesserae itself as MIT. That was incorrect: Tesserae is AGPL; its surrounding Home Assistant app is MIT.
