# Before publishing to GitHub

- [ ] Replace `[insert github link]` in the README introduction with the actual
  repository's support-request issue link. Requests should cover unsupported
  storefronts/platforms such as Epic Games, Microsoft Store/Windows Store, and Mac.
- [ ] Confirm GitHub Issues is enabled and the link opens the intended ticket form.
- [ ] Copy the updated source README to `dist/README.md` when preparing the release.
- [x] Initial packaged 1.0.0 well test: fresh Steam/DDV startup, festival access
  applied, `well_ready` in the standalone log, and player confirmation that
  the well works independently of the previous process's diagnostic helper.
- [ ] Broaden packaged well testing: multiple fading cycles, enter/leave a
  building, and return to the Main Valley; confirm no effect on other wells.
- [ ] Recheck launcher close and DDV exit with the well workaround attached.

The link remains unresolved until the GitHub repository is chosen. The usual
destination is `https://github.com/OWNER/REPOSITORY/issues/new/choose`; use the
actual repository and ticket form when available.
