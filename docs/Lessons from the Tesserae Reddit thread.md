# Lessons from the Tesserae Reddit thread

29 November 2026

The Tesserae creator's Reddit thread in r/eink (“Self-hosted e-ink dashboards on the PicPak, via custom firmware”; 606 upvotes, 46 comments) supports PicPak Builder's direction and informs four design choices.

## What the thread suggests

- **There is interest:** the post and comments such as “Take my money” and “This is why I got 2!” indicate that some users own multiple frames.
- **Flashing is a major barrier:** a user with three frames found the instructions too brief, and a full backup took most of an evening. A guided flash workflow and a device-specific NVS backup address part of that friction. A full raw flash dump remains necessary as a recovery anchor before risky changes.
- **Sending a dithered image is already solved elsewhere:** OpenDisplay and Tesserae can do it. Builder's value is content, rules, and the end-to-end setup path.

## Design implications

1. **Battery is a core constraint.** With stock firmware, three refreshes per day reportedly used 53% of the battery in 2.5 weeks (roughly five weeks per charge). Refresh only when content changes, keep Wi-Fi sessions short, and show an estimated lifetime for a selected interval.
2. **Design for four colours.** Hard-coded colours can create dithering noise; yellow on white is difficult to read. Use hierarchy, borders, blocks, whitespace, and at most one accent colour per screen. Stay within the measured palette.
3. **Always provide recovery.** Define button-press timings for recovery; return to setup mode if Wi-Fi or the server remains unavailable; test server addresses in the wizard instead of asking users to type them.
4. **An AI/MCP integration may be useful.** The Tesserae creator describes building dashboards through Claude Code and Tesserae's MCP integration. An MCP interface in Builder could fit existing Home Assistant workflows.

## Follow-up

- [x] Add GitHub and Reddit findings to the project notes and build plan, including backup guidance, OTA design, battery figures, colour rules, and recovery requirements.

Source: [Reddit thread in r/eink](https://www.reddit.com/r/eink/comments/1ux4c0p/selfhosted_eink_dashboards_on_the_picpak_via/), reviewed from screenshots on 29 November 2026.
