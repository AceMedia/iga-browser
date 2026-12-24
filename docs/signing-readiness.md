# Signing readiness

Audit of 24 December 2026, at commit `a80e637`. Nothing is signed yet, no
account exists, and the licence has not been changed. Items marked
**Unverified** were not confirmed from a primary source or by running the build.

## 1. How the builds are made today

| Platform | Built by | Released as | Signed |
| --- | --- | --- | --- |
| Windows x64 | `build.yml` on `windows-2022`: wheel, then `packaging/windows/build.ps1` (embedded CPython from python.org, wheels from PyPI, a C launcher, Inno Setup) | `IGA-Setup-windows-x64.exe`, last attached to Preview 50 | No |
| macOS arm64 and x64 | `build.yml`: PyInstaller app, zipped. `notarize-macos.yml` signs and notarises when its secrets exist | No Mac file on Previews 50 or 51 | Ad hoc only |
| Linux x64 | `build.yml` on `ubuntu-22.04`: PyInstaller folder in a `tar.gz` | `IGA-linux-x64.tar.gz` on Preview 51 | No, `SHA256SUMS` only |

Release files are uploaded by hand by the `AceMedia` account. No workflow
publishes a release. The in-app Windows updater checks a SHA-256 digest of the
installer but not an Authenticode signature.

**Unverified:** whether the Preview 50 Windows installer was built by CI or on
the owner's PC, and whether it contains the patched Qt WebEngine described in
`packaging/qtwebengine/README.md`. The README's wording about extensions on
Windows suggests it does. This matters, see blocker 2.

## 2. What is in the Windows installer

Versions are those resolved into `packaging/windows/requirements-lock.txt`.

| Component | Licence | Source | Note |
| --- | --- | --- | --- |
| IGA source, launcher, installer script | MIT | this repository | `LICENSE` names "hackergadgets" as copyright holder, not Ace Media. See blocker 4 |
| CPython 3.13 embeddable runtime | PSF-2.0 | python.org | Unchanged upstream binary |
| PyQt6 6.11.0, PyQt6-WebEngine 6.11.0 | GPL-3.0-only, or a paid Riverbank licence | PyPI | Makes the distributed program a GPL-3.0 work |
| PyQt6-sip | BSD-2-Clause | PyPI | |
| Qt 6.11.2 | LGPL-3.0 (some modules GPL-3.0), or a paid Qt licence | PyPI `PyQt6-Qt6` | |
| Qt WebEngine 6.11.2 with Chromium 140 | LGPL-3.0 for Qt's part; Chromium is BSD-3-Clause plus many permissive and LGPL parts, including FFmpeg | PyPI `PyQt6-WebEngine-Qt6` | **Unverified:** whether this build has H.264 and AAC enabled. Those decoders are open source but patent-encumbered |
| Widevine or other DRM module | not present | | No reference to Widevine anywhere in the repository. Qt does not ship it. **Unverified** by unpacking the installer |
| cryptography 51.0.1 (bundles OpenSSL) | Apache-2.0 or BSD-3-Clause; OpenSSL Apache-2.0 | PyPI | |
| pysequoia 0.1.36 | Apache-2.0 (Sequoia itself LGPL-2.0-or-later) | PyPI | Verifies the Tor download |
| pyte 0.8.2 | LGPL-3.0 | PyPI | Missing from `THIRD_PARTY_NOTICES.md` before this branch |
| keyring, jaraco.*, more-itertools, pywinpty, wcwidth | MIT | PyPI | pywinpty bundles winpty (MIT) |
| cffi, pycparser, pywin32-ctypes | MIT-0, BSD-3-Clause | PyPI | |
| Bricolage Grotesque, Press Start 2P fonts | SIL OFL 1.1 | in repository, licence texts alongside | |
| Ace and IGA artwork, icons | no licence stated | in repository | See blocker 3 |
| Inno Setup stub and uninstaller | Inno Setup licence (permissive, not on the OSI list) | runner image | Build tool. **Unverified** whether SignPath counts it |

Not in the installer, fetched later on request:

- **Tor**: the Tor Project expert bundle (BSD-3-Clause, with OpenSSL, libevent, zlib),
  downloaded on first use and checked against the Tor Project's PGP-signed checksums.
- **Extensions**: uBlock Origin Lite (GPL-3.0) and NordVPN (proprietary), downloaded
  from the Chrome Web Store when the user picks one. NordVPN is not shipped, but
  the app offers it by name.

## 3. SignPath Foundation conditions, checked

Source: <https://signpath.org/terms>, read 24 December 2026. The page calls
itself a draft. The application form at <https://signpath.org/apply> loads by
script and could not be read, so its questions are **unverified**.

| Condition | State |
| --- | --- |
| No malware or unwanted programs | Met |
| OSI licence "without commercial dual-licensing for all components" | **Unclear.** IGA is MIT. PyQt and Qt are sold under commercial licences as well as GPL/LGPL. Read literally this fails; other Qt projects are signed by SignPath Foundation, so it probably refers to the applicant's own code. Ask them |
| No proprietary component | Artwork has no licence (blocker 3). Nothing else proprietary found in the installer |
| Actively maintained | Met: 216 commits, 51 previews |
| Already released in the form to be signed | Met for the Windows installer (Preview 50) |
| Functionality described on the download page | Met by the README and iga.acemedia.ninja |
| "A certain verifiable reputation" for downloadable programs | **Risk.** The first commit is dated 1 December 2026. Acceptance is at their discretion |
| Sign only binaries built from your own source; upstream binaries may be included unsigned | Met by `release-windows.yml`, which signs only `IGA.exe` and the installer |
| A modified upstream may be signed only if upstream publishes signed builds and the fork is visible | **Fails for the patched Qt WebEngine** (blocker 2) |
| No features to exploit vulnerabilities or circumvent security measures | Probably met. Tor, a terminal and a VPN extension are privacy features. Their call |
| Privacy policy if data is sent to other systems | **Missing.** The update check is on by default (it can be turned off in the Help menu), so the standard "will not transfer any information" sentence does not fit |
| No system changes without warning; uninstaller provided | Met: per-user install, Inno Setup uninstaller |
| MFA for every team member on GitHub and SignPath | Owner to confirm and enforce on the organisation |
| Roles: committers, reviewers, approvers | Drafted in `docs/code-signing-policy.md`; names needed |
| "Code signing policy" on the home page and download pages | Drafted; README links it. The website still needs the link |
| Product name and version set on every signed file | Met on this branch: `launcher.rc` now carries them; the installer already did |
| Built from source in a verifiable way | `release-windows.yml`: hosted runner, tag only, dependencies pinned by hash |
| Manual approval of every release | SignPath approval, plus the `windows-signing` environment once reviewers are set |

The publisher shown on a SignPath Foundation signature is SignPath Foundation,
not Ace Media.

## 4. Blockers

1. **No signing account exists.** Only the owner can open one.
2. **The patched Qt WebEngine.** It is a modified Chromium build made outside CI.
   SignPath Foundation's fork rule rules it out. `release-windows.yml` therefore
   builds with the stock engine from PyPI, which loses the Windows extension
   support the patches add. Azure Artifact Signing has no such rule, but a signed
   installer would then contain an engine nobody else can rebuild from the workflow.
   Choose: ship the stock engine, or use Azure, or build the engine in CI on a
   larger runner.
3. **Artwork licence.** State a licence for the Ace and IGA artwork (for example
   CC BY 4.0), or SignPath may treat it as a proprietary part.
4. **Copyright line.** `LICENSE` says "Copyright (c) 2025 hackergadgets". The README says
   the source "keeps its original MIT licence and copyright notice", so this looks
   deliberate. Keep it, add Ace Media's own copyright line for the new work, and
   be ready to explain the origin to SignPath, whose terms say the signing team
   must own and maintain the project.
5. **Privacy policy** does not exist.
6. **Project age** may fail SignPath's reputation check.

## 5. Would GPL-3.0 instead of MIT help?

No, not for signing. SignPath Foundation accepts any OSI-approved licence and
MIT is one. Azure Artifact Signing, the Microsoft Store and Apple do not look at
the licence at all.

It is still worth knowing that **the installers are already GPL-3.0 works**.
PyQt6 is GPL-3.0-only unless a Riverbank licence is bought, and IGA imports it.
MIT source can be combined with GPL code, so nothing is wrong, but anyone
redistributing the installer must follow the GPL: offer the complete
corresponding source, including the Qt WebEngine patches for any build that
uses them.

For relicensing the source to GPL-3.0: the licence would match what the binaries
already are, and others could not take the IGA code into a closed product.
Against: it changes nothing a user sees, MIT is simpler for contributors and for
the uConsole and Ace OS projects that vendor this code, and switching to PySide6
(LGPL) later would let the whole program be permissive, which a GPL source
licence would give up. If Ace Media does not own all the code (blocker 4), the
earlier MIT notice has to stay either way. Recommendation: stay MIT and say
plainly in the README that the binaries are distributed under GPL-3.0.

## 6. SmartScreen, honestly

Microsoft, <https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation>:
"Even when signed, a newly created binary could still show a SmartScreen warning
until its hash or publisher certificate accumulates sufficient evidence of
positive reputation." The same page says it "can take several weeks and hundreds
of clean installs", that there is no way to submit a file for review, that EV
certificates no longer skip the wait, and that reputation carries between
versions only under the same publisher identity.

- **Azure Artifact Signing**: the warning continues at first and fades as
  reputation builds on Ace Media's identity. Microsoft's FAQ says the same.
  The publisher shows as the validated name.
- **SignPath Foundation**: their home page says "No more installation warnings".
  Their certificate is shared by many projects and so has history, which should
  help. **Unverified**: no Microsoft source says a SignPath-signed file is
  accepted at once, and each new file hash still starts without history.
- **Microsoft Store**: the only route Microsoft documents as never showing a
  download warning.
- Windows 11 Smart App Control blocks unsigned apps outright where it is on, so
  signing matters even before reputation exists.

So: signing removes "Unknown publisher" at once. It does not promise the end of
the blue SmartScreen box on day one.

## 7. Azure Artifact Signing

About $9.99 a month for 5,000 signatures (Microsoft's figure on the page above;
the pricing page did not show a price when read). Needs a paid Azure
subscription, not a free or trial one. Billing starts when the signing account
is created. It does not issue EV certificates. **Unverified:** UK eligibility
(the FAQ points to a country list that was not read) and whether a company must
have a minimum trading history.

## 8. macOS

`notarize-macos.yml` and `packaging/macos/notarise.sh` are already complete. They
need the Apple Developer Programme ($99 a year), a Developer ID Application
certificate exported as `.p12`, an App Store Connect team API key, and the six
secrets listed in `packaging/macos/README.md` in a `macos-signing` environment.
The workflow has never run with real credentials, so the hardened-runtime
entitlements for Qt WebEngine are **unverified** against Apple's notary service.

## 9. Microsoft Store

Source: Store Policies 7.20, <https://learn.microsoft.com/en-us/windows/apps/publish/store-policies>.
The end of that page (part of 10.13, 10.14 and section 11) could not be read.

- Registration is free for individuals and companies.
- **10.2.1**: browsers must use Chromium or Gecko, and no older than two major
  versions behind. Qt 6.11 ships Chromium 140. **Likely blocker**: current
  Chrome is well past 142 (**unverified** exact number). Qt WebEngine always
  trails Chromium, so this would fail at every release.
- **As MSIX**: the Store signs it for free and SmartScreen does not warn. The
  two-slot runtime switch and the self-updater would have to be removed for that
  build, since the Store installs and updates the package.
- **As the existing installer (10.2.9)**: it must install silently (Inno Setup
  can), work offline (it does), sit at a versioned HTTPS address that never
  changes, and every program file inside must be signed with a trusted
  certificate. That includes the Qt and Python files, which SignPath Foundation
  will not sign. Azure can.
- **10.2.2 and 10.2.3**: downloading Tor after install is "secondary software not
  developed by you" and needs a clear consent step. Nothing found that names Tor
  or VPNs. A privacy policy is required (10.5.1).

The Store is not a quick route for this browser because of the engine-version rule.

## 10. What is on this branch

- `.github/workflows/release-windows.yml`: tag-only Windows build with two marked
  signing placeholders, a signature report, the installer test, `SHA256SUMS` and
  a build manifest. It publishes nothing. **Not yet run on GitHub.**
- `packaging/windows/build.ps1`: `-Stage Payload|Installer` so the launcher can be
  signed before it is packed, and `-Lock` for hash-pinned wheels. Parses; the new
  paths have **not been run end to end**.
- `packaging/windows/launcher.rc`: product name and version on `IGA.exe`.
  Compiled locally with `rc.exe`.
- `packaging/windows/requirements-lock.txt`: 18 wheels with SHA-256 hashes.
- `docs/code-signing-policy.md`: the policy page draft.

Not reproducible bit for bit: the embedded CPython patch version follows the
runner, Inno Setup's version follows the runner image, and Inno Setup stamps the
build time. The build manifest records each of these.

## 11. Steps for the owner

1. Decide blockers 2, 3 and 4.
2. Turn on two-factor authentication for the `AceMedia` GitHub account and
   require it for the organisation.
3. Write and publish a privacy policy; fill the TODOs in `docs/code-signing-policy.md`;
   link "Code signing policy" from iga.acemedia.ninja and its download page.
4. Merge this branch, tag a preview, and run **Windows release build** once
   unsigned to prove the workflow.
5. Either apply at <https://signpath.org/apply> with the repository, the policy
   page and the download page; when accepted, create the SignPath project
   `iga-browser` with artifact configurations `launcher` and `installer` and a
   signing policy `release-signing`, install the SignPath GitHub app, and add
   `SIGNPATH_API_TOKEN` and `SIGNPATH_ORGANIZATION_ID` to the `windows-signing`
   environment.
6. Or open a paid Azure subscription, create an Artifact Signing account,
   complete identity validation for Ace Media, create a public-trust certificate
   profile, register an app with the signing role, and add its tenant, client and
   secret plus the endpoint, account and profile names to the same environment.
7. In GitHub, add required reviewers to the `windows-signing` environment.
8. Uncomment the matching block in both placeholders and run the workflow.
9. For macOS, join the Apple Developer Programme and add the six secrets.
