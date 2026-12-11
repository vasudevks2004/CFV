# Signing and verifying a naadan.ai release

The Windows release consists of a signed update ZIP and a separate Setup executable. The Android companion uses Android APK signing. The phone-pairing certificate authenticates the laptop on the LAN and has no role in either release process.

## Signing authority and custody

| Identity | Where it lives | What it authorizes |
| --- | --- | --- |
| Windows release signing key | `data/desktop-signing/release-key.dpapi`, relative to the maintainer's build checkout | Ed25519 signatures over Windows release manifest bytes |
| Windows verification key | `scripts/desktop-release-public.key`, also bundled into the trusted app and Setup | Verification of those signatures |
| Android release key | `data/android-signing/naadan-ai.p12`, alias `naadan-ai`, with its password in `data/android-signing/password.dpapi` | Signing APK updates for the installed Android companion |

Only the release maintainer authorized to use the signing Windows account should sign an official build. GitHub write access, code-owner approval and permission to upload release assets do not confer access to either private key. Processes running as the signing account can use its current-user DPAPI credentials. Run reviewed release code in that account and keep its access restricted.

Both private identities are in Git-ignored directories on the signing workstation. Git ignore rules control commits, not Windows file permissions or cloud synchronization. Use a protected, unsynced signing workspace. Keep a recoverable, access-controlled backup of the encrypted signing files and the Windows account's DPAPI recovery material. Test recovery against the known public identity before relying on it. Copying the encrypted blob alone to a fresh Windows account generally does not make it usable. [Windows DPAPI documentation](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)

## Build and verify the desktop release

1. Use the reviewed release commit and record its ID and intended version. Run the project quality gates. Check the desktop version and build tool versions in `scripts/desktop-build.lock.json`. When bundling an Android update, verify the intended signed APK in `dist/naadan-ai-android.apk` first. The desktop builder includes that file if present.
2. On the authorized workstation, run the full builder from the repository root. Supply the actual release version as three numbers, for example `1.4.3`:

   ```powershell
   $version = '1.4.3'
   .\.venv\Scripts\python.exe scripts/build-desktop.py --version $version
   ```

3. The builder loads the DPAPI-wrapped key and compares its derived public key to the checked-in key. A missing private key with an existing public key, a mismatch or a decryption failure stops the build. Restore the authorized signing identity if needed. Do not delete or replace the public key.
4. The builder signs the exact UTF-8 bytes of `manifest.json` and writes the 64-byte Ed25519 signature to `manifest.sig` inside `dist/naadan-ai-desktop-<version>.zip`. The manifest binds the version, platform, entry point and each payload file's path, length and SHA-256. Before reporting success the builder verifies the signature and all payload files. `dist/DESKTOP-RELEASE.json` records the resulting ZIP hash and verification status.
5. Verify the final ZIP independently using an already trusted checkout and its pinned public key. This command performs verification without installing anything:

   ```powershell
   $package = Join-Path dist "naadan-ai-desktop-$version.zip"
   .\.venv\Scripts\python.exe -c "from pathlib import Path; import sys; from local_foundry.release_update import verify_release; print(verify_release(Path(sys.argv[1]))['version'])" $package
   ```

6. Distribute the verified ZIP and `naadan.ai Setup.exe` from the same reviewed build. Existing users can select the local ZIP in the installed app's verified-update control. On a first installation, obtain Setup from the project release and compare its hash with evidence from a trusted source before launching it. A valid ZIP cannot vouch for a replacement Setup that ignores verification. [Desktop build script](../scripts/build-desktop.py) · [Desktop verifier](../local_foundry/release_update.py)

The installer checks the signature against its bundled public key, validates the archive inventory and permitted paths, and streams each file through its signed size and SHA-256 checks in a staging directory. Activation follows verification. In-app updates retain the previous version and save a safety backup. Rollback rechecks the previous installation's signature and file contents before switching to it.

## Windows first launch

The project signature authenticates the update payload to naadan.ai. Windows sees a Setup executable without an Authenticode publisher. SmartScreen evaluates a downloaded executable's reputation and may show **“Windows protected your PC”** and an unknown publisher. The prompt depends on reputation and policy. Enterprise policy or Windows 11 Smart App Control may block execution. Leave device security controls in place and check the download source and checksums if the prompt is unexpected. [Microsoft SmartScreen reputation](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)

## Release checksums and software bill of materials

Attach the final binaries to a draft GitHub release, check their names and versions, then publish. For a desktop ZIP, use its signed version as the tag with an optional leading `v` (for example `v1.4.3`). The release-evidence workflow responds to the `release.published` event. It checks out the tagged commit, fetches uploaded assets by ID using read-only repository access, checks their sizes and GitHub SHA-256 digests, and generates the following files. [Workflow](../.github/workflows/release-evidence.yml) · [GitHub release event](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#release)

- `SHA256SUMS` contains a digest for each uploaded release asset. GitHub's automatically generated source archives are outside the uploaded asset list.
- `sbom.cdx.json` is a CycloneDX 1.6 software bill of materials for the supplied artifacts. It records desktop ZIP payloads, Python distributions and bundled npm assets it can identify, APK entries, and whole-file identities for Setup and other standalone assets. External model weights and optional tools installed separately are outside that release inventory.

For a release with no uploaded assets, CI creates `naadan-ai-source.zip` from the tagged Git tree and includes that exact ZIP with its checksum and file inventory. Use the ZIP from the evidence artifact when comparing this checksum. GitHub's automatic source downloads can have different archive bytes.

Open **Actions**, select the release-evidence run for the tag and commit, and download `release-evidence-<release-id>-<run-attempt>` from **Artifacts** on the run summary. Extract it and compare the complete matching line in `SHA256SUMS` with the downloaded asset. For example:

```powershell
Get-FileHash -LiteralPath '.\naadan.ai Setup.exe' -Algorithm SHA256
```

To reproduce the evidence for a known release, run the following in a reviewed checkout of its commit with the build dependencies installed. Substitute the actual tag and the complete set of release assets. Use a fresh output directory.

```powershell
.\.venv\Scripts\python.exe -m scripts.release_evidence --tag v1.4.3 --output .runtime/phase5-evidence -- 'dist/naadan.ai Setup.exe' 'dist/naadan-ai-desktop-1.4.3.zip' 'dist/naadan-ai-android.apk'
```

Pass `--commit <full-tagged-commit-sha>` to include the same source-commit metadata as CI. The SBOM marks its inventory incomplete because opaque binaries can contain additional unidentifiable components. The APK inventory hashes entries and does not attest the Android publisher.

The project signature covers the desktop manifest and its payload. Trust in the separate checksums and SBOM depends on the release repository, protected tag and workflow run. If the evidence job fails, investigate before distributing the download. The workflow requests 90 days of artifact retention. Archive the evidence before expiry. Changed assets require a new release and verification against the new bytes. [Repository security policy](../SECURITY.md)

## Proposed desktop signing-key rotation

**Current clients have a fixed public key.** They reject a ZIP signed only by a successor key. A rotation record placed beside a ZIP has no effect. The reference implementation lives in `scripts/`, has no signing CLI or filesystem writes, and is exercised with ephemeral test keys. The build, Setup and installed updater continue to use their existing key. [Reference verifier](../scripts/release_key_rotation.py) · [Protocol tests](../tests/test_release_key_rotation.py)

For a future planned rotation while the current key is healthy:

1. First ship a reviewed client that understands transitions, signed using the existing key. It must bootstrap generation 0 from the already trusted public key and retain the highest trusted generation across restarts, reinstalls and rollbacks. Before enabling migration, define authenticated, rollback-resistant storage and how to recover if a write is interrupted. An older app release must not silently restore an older signing generation.
2. Generate a fresh Ed25519 successor using the approved offline custody process. Record both public-key fingerprints through a separately authenticated maintainer channel. Build the exact authorization body below. The predecessor signs it to authorize the transfer. The successor independently signs the same body to demonstrate possession of its private key.

   | Field, in wire order | Encoding |
   | --- | --- |
   | Domain | ASCII `naadan.ai/desktop-release-key-rotation/v1` followed by one zero byte |
   | Next generation | Unsigned 64-bit big-endian integer, exactly current generation plus one |
   | Predecessor and successor | Two distinct raw Ed25519 public keys, 32 bytes each |
   | Authorization and proof | Two 64-byte Ed25519 signatures over all preceding **body** fields, predecessor first. Neither signature is part of the signed body. |

3. Deliver the public transition record with the rollout. A future client calls `verify_transition(current, record)` for each transition in order. It checks exact framing, domain, predecessor, next generation and both signatures. Only a successfully verified record yields a new immutable state. Persist it atomically before accepting releases under the successor. Keep the previous installed release available under a defined local rollback policy without granting its historical key authority to sign new updates.
4. Clients that missed an intermediate rotation need every transition back to their last trusted generation. Clients with today's updater must install the reviewed bridge release first, or obtain a separately authenticated installer. After migration, retire the previous signing authority and retain public transition history and recovery records.

A stolen predecessor key can authorize an attacker's successor. A lost predecessor cannot sign a transition at all. In either case, pause signing and distribution, investigate the affected releases, and authenticate replacement bootstrap instructions and the new key fingerprint through an independent, previously trusted channel. The prototype supplies neither compromise recovery nor a release-version rollback policy. Never accept a replacement public key supplied solely by an unverified ZIP or by the suspected compromised channel.

## Android APK

Use the existing Android signing identity when updating the companion. Check that both signing files listed above exist before running `scripts/build-mobile.ps1` for an official update. That helper can generate a new identity if the keystore is absent, which would produce a different signer. On an established project, recover the original signing files instead. The helper supplies the password through the Gradle process environment, builds the release APK, verifies it using `apksigner verify --print-certs` and computes SHA-256. Compare the displayed public certificate digest with a known-good previous release before distribution. The CI-only unsigned Android validation build is ineligible for distribution as an update. [Android quality guide](ANDROID-QUALITY.md) · [Android app signing](https://developer.android.com/studio/publish/app-signing)
