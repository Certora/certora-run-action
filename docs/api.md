# Certora API commands

The `api` action runs Certora API commands, for example a command that cancels the jobs
of a group. To use it, create a workflow like this one:

```yml
name: Certora API
on:
  workflow_dispatch:
    inputs:
      command:
        required: true
        description: |
          The Certora API command to execute. Options are:
          - `cancel <group_id>`: Cancel all jobs in the specified group.
      server:
        required: true
        type: choice
        description: |
          The Certora server to use. Either production, staging, or vaas-dev.
          Default is production.
        default: production
        options:
          - production
          - staging
          - vaas-dev

permissions:
  contents: read
  id-token: write

jobs:
  certora_api_command:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: Certora/certora-run-action/api@v2
        with:
          certora-command: ${{ github.event.inputs.command }}
          server: ${{ github.event.inputs.server }}
```

Start this workflow from the Actions tab of the repository. Give the command and the
server as inputs.
