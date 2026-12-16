# Changes and migration

## Changes in v2.11.0

v2.11.0 replaces the shell scripts of the action with one Python program. A workflow
that follows the [README](../README.md) does not need a change.

You can remove these lines, because the action does not use them anymore:

```diff
 permissions:
   contents: read
-  statuses: write
-  pull-requests: write
+  pull-requests: write   # Optional. Without it, the action posts no comment.
   id-token: write
 steps:
   - uses: Certora/certora-run-action@v2
     with:
       certora-key: ${{ secrets.CERTORAKEY }}   # Optional. Without it, the jobs use GitHub OIDC.
-    env:
-      GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

If a configuration or a later step of your job uses one of these items, change it:

- Solidity is in `$RUNNER_TEMP/certora-solc`, not in `/opt/solc-bin`. A configuration
  that names `/opt/solc-bin/...` must use the name on `PATH` (for example `solc0.8.1`).
- Solidity is not on `PATH` for the steps after the action.
- The logs are in `$RUNNER_TEMP/certora-logs`, not in `/tmp/certora-logs`.
  `CERTORA_LOG_DIR` gives the folder.
- The action does not write `COMMIT_SHA`, `SHORT_COMMIT_SHA`, `GROUP_ID`,
  `MESSAGE_SUFFIX`, `CERT_CLI_PACKAGE` and `TARGET_URL` to the job environment.
- The main work of the action runs in one step, "Certora Run". The log of that step has
  a group for each phase: prepare, compile, submit and report.

## Migration from v1 to v2

To migrate from v1 to v2, change `@v1` to `@v2` in your workflow file. Then make these
changes.

Add the `id-token: write` permission. The action uses the [GitHub OIDC] token to log in
to Certora. It also uses the token to make sure that the [Certora Run Application] is
installed on the repository:

```diff
permissions:
  contents: read
  statuses: write
  pull-requests: write
+  id-token: write
```

Replace the inputs `use-beta` and `use-alpha` with `cli-release`. The default value is
`stable`. To use the beta version, set it:

```diff
      - name: Submit verification jobs to Certora Prover
-       uses: Certora/certora-run-action@v1
+       uses: Certora/certora-run-action@v2
        with:
          configurations: |-
            tests/evm/conf-verified.conf
          solc-versions: 0.7.6 0.8.1
-         use-beta: true
+         cli-release: beta
```

[Certora Run Application]: https://github.com/apps/certora-run
[GitHub OIDC]: https://docs.github.com/en/actions/concepts/security/about-security-hardening-with-openid-connect#adding-permissions-settings
