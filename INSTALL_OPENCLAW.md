# Install SafeAutonomy Runtime on macOS

**Tested on macOS 27.2.1 (Apple Silicon)** with OpenClaw 2026.11.6, Node.js 26.13.0 and Python 3.14.7. **Windows, Linux and Intel Macs have not been tested** with this setup.

SafeAutonomy Runtime adds decision rules and read-only tools to an OpenClaw agent. It does **not** give the agent access to your shell or permission to change files or servers.

## 1. Install the requirements

You need **OpenClaw**, **Node.js/npm**, **Python**, and an AI model that supports tool calls.

1. Install OpenClaw using the [official instructions](https://docs.openclaw.ai/install). For a new CLI installation on Mac, the official installer is:

   ```sh
   curl -fsSL https://openclaw.ai/install.sh | bash -s -- --no-onboard
   ```

   This installer also provisions a supported Node.js version if necessary. You do not need the OpenClaw desktop app for this procedure. If `openclaw` is not found after installation, reopen Terminal.

2. Install [Homebrew](https://brew.sh) if you do not have it. Then install a suitable Python:

   ```sh
   brew install python@3.14
   export SA_PYTHON="$(brew --prefix python@3.14)/bin/python3.14"
   "$SA_PYTHON" --version
   openclaw --version
   node --version
   ```

   **Use this Python for the commands below.** macOS may also include an older Python 3.9 that cannot run SafeAutonomy Runtime.

## 2. Download and build SafeAutonomy

Download the SafeAutonomy Runtime ZIP from this repository and extract it. In **Terminal**, type `cd` followed by a space, drag the extracted **SafeAutonomy-Runtime** folder into Terminal, then press Return. You must now be inside the folder containing `AGENTS.md` and `10_RUNTIME`.

Run:

```sh
chmod +x 10_RUNTIME/python/bin/safeautonomy-runtime-v3
(cd 10_RUNTIME/typescript && npm ci --no-fund --no-audit --ignore-scripts && npm run build)
```

## 3. Connect your AI model

**Example: OpenAI (cloud).** Copy the following block into Terminal. It creates a small configuration file in your home folder, **not inside the public project**:

```sh
cat > "$HOME/sa-model.json" <<'JSON'
{
  "model": "openai/gpt-6.2-sol",
  "providerPlugins": ["openai"],
  "providers": {}
}
JSON

export SA_PROFILE=safeautonomy-runtime
export SA_PORT=23990
export SA_MODEL_CONFIG="$HOME/sa-model.json"
"$SA_PYTHON" 10_RUNTIME/create_review_profile.py
openclaw --profile "$SA_PROFILE" config validate
```

The OpenAI model ID is an example, not a guarantee of access with every account. Replace it if your OpenClaw account uses a different tool-capable model. The generator creates an **isolated local profile**; it will not overwrite an existing one. If the profile name or port is already in use, choose another.

Sign in to OpenAI for **this profile**:

```sh
openclaw --profile "$SA_PROFILE" models auth login --provider openai --method oauth
```

Follow the sign-in instructions shown in Terminal. Other providers need their own model configuration and sign-in method.

**Using local Ollama instead?** Install [Ollama](https://ollama.com), download a tool-capable model and check `ollama list`. In step 3 use the following *instead of* the OpenAI block and sign-in (set the actual model name):

```sh
unset SA_MODEL_CONFIG
export SA_PROFILE=safeautonomy-runtime
export SA_PORT=23990
export SA_MODEL='YOUR_INSTALLED_OLLAMA_MODEL'
"$SA_PYTHON" 10_RUNTIME/create_review_profile.py
```

## 4. Start and check

Start the SafeAutonomy Runtime OpenClaw Gateway:

```sh
openclaw --profile "$SA_PROFILE" gateway run
```

Wait until Terminal says **`gateway ready`**. Keep this window open. In a **second Terminal window**, run:

```sh
export SA_PROFILE=safeautonomy-runtime
openclaw --profile "$SA_PROFILE" dashboard
```

To verify that the model can really use SafeAutonomy tools, list the project files. Use this in the second Terminal window (for Ollama, replace the model ID with `local-review/YOUR_INSTALLED_OLLAMA_MODEL`):

```sh
export SA_MODEL_REF='openai/gpt-6.2-sol'
openclaw --profile "$SA_PROFILE" agent \
  --session-key agent:main:dashboard:installation-check-1 \
  --model "$SA_MODEL_REF" --timeout 600 --json \
  --message 'Use safeautonomy_files mode=list to list the workspace root. Confirm that README.md and AGENTS.md are present. Change nothing.'
```

**Success:** the answer identifies **README.md** and **AGENTS.md**, `safeautonomy_files` succeeds, and the reported model is the one you selected (no fallback). If the result reports `canonical context unavailable`, check that you used the Homebrew Python above. Use a new session key for another test.

The local dashboard uses a private access token; do not share its URL, your login details, or session logs. Stop this foreground Gateway with **Control+C** when finished.
