# Security policy

## Report a vulnerability

Report suspected vulnerabilities privately to the maintainer. Include the
affected release or commit, platform, what happened, the expected behavior and
the potential impact. A small example using disposable data helps with triage.
Redact pairing codes, tokens, chat content and identifying paths. Keep signing
keys, certificate private keys and unredacted backups under your control.

Open **Security** on the project's GitHub repository and choose **Report a
vulnerability** when available. If the form is unavailable, open an issue
asking the [repository owner](.github/CODEOWNERS) for a private contact
channel. Share the details only after a private channel is established.
[GitHub’s private reporting guide](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).

The maintainer can acknowledge and triage the report in a draft advisory,
coordinate a fix and regression test privately, and publish affected versions,
mitigation and credit (with the reporter’s consent) when a fix is ready.
Suspected signing-key compromise warrants suspending release signing and
identifying affected artifacts before resuming distribution.
[Release signing and recovery](docs/RELEASING.md).

## Configure repository protections

Apply the following settings on the canonical repository. These controls require
a repository administrator. Committing this policy alone does not enable them.

1. Protect `main` with a ruleset or branch protection rule. Require pull requests,
   resolved review conversations and approval from a code owner. Dismiss stale
   approvals after changes. Block force pushes and branch deletion and apply the
   rule to administrators. GitHub requires an eligible reviewer other than the
   author. Before enforcing owner approval for the sole owner's PRs, add another
   trusted reviewer with write access to the relevant `CODEOWNERS` pattern.
2. Require the checks that run on pull requests. Select the Windows and Ubuntu
   `Python 3.12` jobs, both `Headless Python 3.12` jobs, `Android JVM tests and lint`,
   `Isolated Android UI and
   Keystore checks`, the locked dependency audit, and both CodeQL analyses from
   the checks reported by GitHub. Release-only evidence jobs run after publication
   and cannot serve as pull-request gates.
3. Protect release tags with a tag ruleset covering the project's release tag
   convention. Restrict tag creation to release maintainers and block updates
   and deletion. Tag a commit that passed review and required checks. Treat any
   change to a published asset as a new release requiring fresh evidence.
4. Enable private vulnerability reporting if the repository supports it. Keep
   the default Actions token read-only and review changes to workflow permissions,
   pinned actions, signing tools and verification keys with a code owner.

The catch-all ownership rule covers the updater, release evidence workflow,
dependency files and `CODEOWNERS` itself. Being a code owner grants review
responsibility. Signing requires separate access to the protected local identity.
[Code owners](.github/CODEOWNERS) · [GitHub branch protection](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) · [GitHub code owner requirements](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners).
