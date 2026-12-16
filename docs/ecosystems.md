# Sui and Soroban setup

## Install the Sui CLI

This action does not install the Sui CLI. If your workflow runs Sui commands, add a step
before the action that installs the CLI, for example:

```bash
curl -sSfL https://raw.githubusercontent.com/MystenLabs/suiup/main/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
suiup install -y sui@testnet
```

## Install the Soroban build tools

For the Soroban ecosystem, the action does not install the Rust toolchain that builds
Soroban WASM from source. If you compile Soroban contracts in your workflow, add steps
before the action that install these items:

1. Install `just` and the Rust toolchain. You can use these GitHub Actions:
   `actions-rust-lang/setup-rust-toolchain@v1` and `extractions/setup-just@v3`.
2. Add the WASM compilation target that Soroban needs:

   ```sh
   rustup target add wasm32-unknown-unknown
   ```

3. Make sure that a Cargo lock file exists. If you do not commit it in your repository,
   create it in the workflow, for example:

   ```sh
   cargo update -p cvlr-soroban
   ```
