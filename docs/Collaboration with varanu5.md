# Collaboration and upstream dependency

29 November 2026

Working with varanu5 need not create a hard dependency. Open source keeps the work reversible as long as the parts this project relies on remain under its control.

## Risks

- **Single maintainer:** varanu5 develops most of the firmware. If their time or interest changes, upstream firmware work may stop.
- **Different direction:** the firmware targets Tesserae, including cloud and relay modes; Home Assistant-specific requests may not be accepted.
- **Breaking changes:** issue #6 discusses a different partition layout that would require existing devices to be reflashed over USB once. That would affect Builder users too.

## Why the risk is manageable

- **AGPL provides a fallback:** the project can be forked and continued at any time.
- **Most Builder work is independent:** the core app, HA integration, renderer, templates, detection/flashing workflow, backup, and restore are project-owned. The stock BLE update protocol is publicly documented under MPL, so that route does not depend on varanu5.

## Approach

1. **Define the core-to-frame contract:** registration, status, image retrieval, and OTA. Tesserae's existing device API is a candidate; varanu5 firmware already supports it in Local REST mode. Confirm how complete its public specification is.
2. **Use firmware adapters:** for example, Tesserae client firmware, project firmware, and possibly stock BLE. This keeps the rest of the app independent of one firmware.
3. **Collaborate through small firmware contributions:** contribute the BLE update route and HA-friendly options upstream, while keeping local changes small enough to make a future fork straightforward.
4. **Pin tested versions:** the wizard should flash a tested version rather than automatically choosing the latest upstream release.
5. **Agree on fork criteria:** for example, a PR remains unanswered for months, upstream direction conflicts with HA needs, or development stops.

## Summary

Collaborate on firmware where it benefits both projects, while retaining control of the core, integration, flashing route, and protocol. This lets Builder benefit from upstream work and testing while remaining able to continue independently.
