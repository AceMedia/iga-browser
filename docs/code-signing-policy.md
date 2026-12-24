# Code signing policy

> **Draft. Not in force.** No Ace IGA Browser release is signed yet. This page
> describes how signing will work once a signing service is set up. The lines
> marked TODO need the owner's decision before this page is published.

<!-- Keep the next line exactly as written if SignPath Foundation provides the
     certificate; their terms require this wording. Remove it for any other
     signing service. -->
Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

## What is signed

- `IGA.exe`, the Windows launcher, built from `packaging/windows/launcher.c`.
- `IGA-Setup-windows-x64.exe`, the Windows installer, built from `packaging/windows/IGA.iss`.

Both are built from a version tag in [AceMedia/iga-browser](https://github.com/AceMedia/iga-browser)
by the [Windows release build](../.github/workflows/release-windows.yml) workflow
on a GitHub-hosted runner. Nothing built on a maintainer's own computer is signed.

The installer also carries files from other open-source projects: the Python
runtime, PyQt, Qt and Qt WebEngine (Chromium), and the Python packages listed in
`packaging/windows/requirements-lock.txt`. They are downloaded from their
projects' official sources, checked against pinned SHA-256 hashes where the lock
covers them, and included unchanged. This project does not sign them. Their
licences are listed in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Team roles

| Role | Who | What they may do |
| --- | --- | --- |
| Committers and reviewers | TODO: link to the GitHub team or list of people | Change the source. Every change from anyone else is reviewed by a committer before it is merged. |
| Approvers | TODO: link to the repository owners | Approve each signing request by hand after checking the tag, the workflow run and the test results. |

Everyone in these roles uses multi-factor authentication for GitHub and for the
signing service.

## How a release is signed

1. A committer updates the version in the source and tags the commit `v…`.
2. A committer starts the Windows release build for that tag. The workflow
   refuses a tag that does not match the version in the source.
3. The workflow builds the launcher and the installer, and asks the signing
   service to sign them.
4. An approver checks the request against the tag and approves it. No release is
   signed without this step.
5. The workflow checks both signatures and their timestamps, installs the signed
   installer, browses with it and uninstalls it.
6. An approver attaches the installer and `SHA256SUMS` to the GitHub release.

## Privacy

TODO: publish a privacy policy at a stable address and link it here. It must
cover at least the connections IGA makes without being asked each time:

- IGA checks for updates. On Windows it reads `https://iga.acemedia.ninja/updates.json`;
  on other systems it reads the release list from `api.github.com`. Turn this off
  with **Help → Check for updates automatically**.
- IGA downloads the Tor Project's expert bundle from `dist.torproject.org` the
  first time a Tor tab is opened, and checks it against the Tor Project's signed
  checksums.
- IGA downloads an extension from the Chrome Web Store only when you choose one
  in **Manage extensions**. An extension you install follows its own publisher's
  privacy policy.

Websites you visit receive what any browser sends them.

## Uninstalling

Use **Settings → Apps → Installed apps → Ace IGA Browser → Uninstall** on
Windows. The installer does not need administrator rights and installs for the
current user only.

## Reporting a problem with a signed file

If you believe a signed file breaks this policy, open an issue at
<https://github.com/AceMedia/iga-browser/issues> or write to TODO: contact address.
For a certificate issued by SignPath Foundation you can also write to
<support@signpath.io>.
