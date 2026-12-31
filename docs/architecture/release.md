# Release procedure

A release is a tag on `main`. The release workflow builds, installs and tests every package before it publishes anything.

## Once, before the first release

These steps change repository settings, so only the owner can do them.

| Setting | Effect |
| --- | --- |
| **Settings → Pages → Source: GitHub Actions**, then the variable `PUBLISH_DOCS=true` | Publishes this documentation after each change on `main` |
| A PyPI trusted publisher for `release.yml` and the environment `pypi`, then the variable `PUBLISH_PYPI=true` | Publishes the Python packages. Without it, they are only attached to the GitHub release |
| Signing certificates as secrets | Signs the Windows installers, and signs and notarizes the macOS app. Without them, both systems warn on the first start |
| Branch protection for `main` with the required check `ci-success` | Prevents changes that did not pass |

## For each release

1. Check that CI and the last seven nightly runs passed on `main`.
2. Start **Release bundle verification** by hand on `main` with **dry run** enabled, and wait until it passes.
3. Check the packages by hand. See the list below.
4. Run `python tools/bump.py X.Y.Z`. It sets the version and dates the changelog. Open a pull request with the title `chore(release): vX.Y.Z` and merge it.
5. Tag the merge commit and push the tag:

    ```console
    git tag -a vX.Y.Z -m "Disk Analyzer Free X.Y.Z"
    git push origin vX.Y.Z
    ```

6. Wait for the workflow. It publishes a GitHub release with every package and `SHA256SUMS.txt`, or nothing if a check fails.
7. Download one package for each system and compare its checksum.

Pushing the tag publishes the release. To correct a mistake afterwards, publish a new version instead of moving the tag.

The app looks for updates in `SHA256SUMS.txt` of the latest release, so every release needs this file and the setup programs under their current names.

## Checks by hand

- Install and start the app on a clean Windows, macOS and Linux computer. On Windows, install the MSI and the setup program side by side and remove one of them.
- Choose **Restart as administrator** on Windows and scan a whole drive.
- Use the app with NVDA on Windows, VoiceOver on macOS and Orca on Linux: start a scan, move through the Tree and the Treemap, and open the delete dialog.
- Open an exported HTML report in Chrome, Firefox, Safari and Edge.
- Type text with an input method, such as IBus, in the Linux app.
- Send a test alert to an HTTPS webhook from macOS.

Record the result in the release pull request.
