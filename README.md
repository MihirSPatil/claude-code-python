# My Claude Code implementation

A terminal-based AI coding agent built from scratch in Python. Inspired by Claude Code, it pairs an OpenAI-compatible multi-turn tool-calling loop with composable skills, subagent delegation, and stateful Language Server Protocol (LSP) integration for semantic navigation and automated diagnostic self-repair.

Built as part of the [CodeCrafters](https://codecrafters.io) **"Build your own Claude Code"** challenge.

---

## Features

- **Agentic Execution Loop (`AgentRunner`)**: Bounded multi-turn execution engine with dynamic JSON tool schema generation, structured tool call dispatch, and fault handling.
- **Stateful LSP Integration & Self-Repair**:
  - Supports `goToDefinition` and `findReferences` with 1-based coordinate translation and workspace-relative paths.
  - Synchronizes document state across `WriteFile` and `LSP` calls via `textDocument/didOpen` and version-tracked `textDocument/didChange` notifications.
  - Drains cursor-paginated `textDocument/publishDiagnostics` notifications between turns, filters out stale document versions, deduplicates reported issues per file, and injects `<new-diagnostics>` feedback into tool results so the model can automatically repair cross-file type errors.
- **Composable Skills & Subagent Delegation**:
  - Discovers Markdown skill definitions with YAML frontmatter under `.claude/skills/`.
  - Supports slash-command invocation (`/skill-name`), positional and wildcard argument interpolation (`$0`, `$1`, `$ARGUMENTS`), and isolated subagent execution contexts (`context: fork`).
- **Sandboxed File & Shell Tools**:
  - `ReadFile` and `WriteFile` enforce strict workspace path resolution to prevent directory traversal.
  - `Bash` executes shell commands within the workspace directory with configurable timeouts and output truncation.

---

## Project Structure

    .
    ├── app/
    │   ├── main.py          # CLI entrypoint, agent loop, tool registry, skill parser, and LSP diagnostic state
    │   └── lsp_client.py    # HTTP/JSON-RPC transport client for the language server
    ├── .claude/
    │   └── skills/          # Custom slash-command skill definitions (*.md)
    └── your_program.sh      # Entrypoint wrapper script

---

## Prerequisites & Usage

- **Python**: 3.11+
- **Dependencies**: `openai` (`pip install openai` or via `uv` / `poetry`)

### Environment Variables

| Variable | Required | Description |
| :--- | :---: | :--- |
| `OPENROUTER_API_KEY` | Yes | API key for OpenRouter or an OpenAI-compatible provider |
| `OPENROUTER_BASE_URL` | No | API base URL (defaults to `https://openrouter.ai/api/v1`) |
| `MODEL_NAME` | No | Model identifier (defaults to `anthropic/claude-haiku-4.5`) |
| `CODECRAFTERS_LSP_URL` | No | Endpoint URL for the LSP bridge when running with LSP tools enabled |

### Running the Agent

    export OPENROUTER_API_KEY="your-api-key"

    # Run with a standard prompt
    ./your_program.sh -p "Inspect the project structure and summarize what each module does."

    # Invoke a skill with arguments
    ./your_program.sh -p "/review app/main.py"

---

## Acknowledgments

This project was implemented by completing the [CodeCrafters](https://app.codecrafters.io/courses/claude-code/overview) *Build your own Claude Code* challenge, covering the core agent loop, file and shell tools, skills, subagents, and Language Server Protocol (LSP) diagnostic repair.
