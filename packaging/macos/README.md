# macOS distribution

The normal desktop workflow builds ad-hoc signed previews. A public Mac build
that opens through Gatekeeper needs a Developer ID Application certificate and
an accepted Apple notarisation ticket.

Configure these GitHub Actions secrets in the `macos-signing` environment:

| Secret | Value |
| --- | --- |
| `IGA_MAC_CERTIFICATE` | Base64 of the Developer ID Application certificate and private key exported as a password-protected `.p12` |
| `IGA_MAC_CERTIFICATE_PASSWORD` | Password used to export the `.p12` |
| `IGA_MAC_SIGNING_IDENTITY` | Full Developer ID Application identity from the certificate |
| `IGA_NOTARY_KEY` | Base64 of the App Store Connect team API key file |
| `IGA_NOTARY_KEY_ID` | App Store Connect key ID |
| `IGA_NOTARY_ISSUER` | App Store Connect issuer ID |

Run **Notarise macOS builds** from `main`. The workflow imports the certificate
into a temporary keychain, builds and smoke-tests both architectures, submits
each app to Apple and staples the ticket. It verifies the signature and asks
Gatekeeper to assess the app before archiving it. Install a downloaded archive on
a separate Mac to check the normal Gatekeeper launch before publishing.

[Apple’s Developer ID and notarisation guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution/)
