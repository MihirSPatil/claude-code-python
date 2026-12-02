import argparse
import json
import os
import re
import subprocess
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Union
from openai import OpenAI
from app.lsp_client import LSPClient


@dataclass
class DiagnosticState:
    cursor: int = 0
    reported: Dict[str, set[tuple[int, int, str]]] = field(default_factory=dict)


@dataclass
class Config:
    api_key: str = os.getenv("OPENROUTER_API_KEY", "")
    base_url: str = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    model: str = os.getenv("MODEL_NAME", "anthropic/claude-haiku-4.5")
    workspace_dir: Path = Path.cwd().resolve()
    max_turns: int = 30
    bash_timeout: float = 30.0
    max_output_length: int = 10000


def safe_resolve_path(rel_path: str, workspace_dir: Path) -> Path:
    """Resolves path and enforces workspace sandboxing to prevent traversal attacks."""
    target = (workspace_dir / rel_path).resolve()
    if not target.is_relative_to(workspace_dir):
        raise PermissionError(f"Access denied: path '{rel_path}' escapes workspace directory.")
    return target


def uri_to_rel_path(uri: str, workspace_dir: Path) -> str:
    base_uri = workspace_dir.as_uri().rstrip("/") + "/"
    if uri.startswith(base_uri):
        return uri.removeprefix(base_uri)
    return Path(uri.removeprefix("file://")).name


def collect_new_diagnostics(context: Dict[str, Any], timeout_ms: int = 0) -> str:
    lsp_client: LSPClient = context.get("lsp_client")
    if lsp_client is None:
        return ""

    diag_state: DiagnosticState = context["diag_state"]
    open_docs: Dict[str, int] = context.get("open_docs", {})
    workspace_dir: Path = context["config"].workspace_dir

    res = lsp_client.notifications(after=diag_state.cursor, timeout_ms=timeout_ms)
    diag_state.cursor = res.get("cursor", diag_state.cursor)

    baseline_by_uri = {uri: set(issues) for uri, issues in diag_state.reported.items()}
    touched_uris: set[str] = set()

    for note in res.get("notifications", []):
        if note.get("method") != "textDocument/publishDiagnostics":
            continue

        params = note.get("params", {})
        uri = params.get("uri")
        if not uri:
            continue

        version = params.get("version")
        if uri in open_docs and version is not None and version != open_docs[uri]:
            continue

        current_issues: set[tuple[int, int, str]] = set()
        for diag in params.get("diagnostics", []):
            start = diag["range"]["start"]
            current_issues.add((start["line"] + 1, start["character"] + 1, diag["message"]))

        diag_state.reported[uri] = current_issues
        touched_uris.add(uri)

    sections: List[str] = []
    for uri in touched_uris:
        added = sorted(diag_state.reported.get(uri, set()) - baseline_by_uri.get(uri, set()))
        if not added:
            continue

        rel_path = uri_to_rel_path(uri, workspace_dir)
        lines = [f"  [Line {line}:{col}] {msg}" for line, col, msg in added]
        sections.append(f"{rel_path}:\n" + "\n".join(lines))

    if not sections:
        return ""

    return (
        "<new-diagnostics>The following new diagnostic issues were detected:\n\n"
        + "\n\n".join(sections)
        + "</new-diagnostics>"
    )


class BaseTool(ABC):
    name: str
    description: str
    parameters: Dict[str, Any]

    @abstractmethod
    def execute(self, args: Dict[str, Any], context: Dict[str, Any]) -> str:
        """Executes the tool with parsed JSON arguments and context dictionary."""
        pass

    def to_schema(self) -> Dict[str, Any]:
        """Generates OpenAI function-calling schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


class ReadFileTool(BaseTool):
    name = "ReadFile"
    description = "Reads the contents of a file."
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path, or a path relative to the agent's current working directory.",
            }
        },
        "required": ["file_path"],
    }

    def execute(self, args: Dict[str, Any], context: Dict[str, Any]) -> str:
        file_path = args.get("file_path")
        if not file_path:
            return "Error: file_path argument is required for ReadFile tool"
        try:
            target = safe_resolve_path(file_path, context["config"].workspace_dir)
            if not target.exists():
                return f"Error: File '{file_path}' not found."
            return target.read_text(encoding="utf-8")
        except PermissionError as e:
            return str(e)
        except Exception as e:
            return f"Error reading file: {str(e)}"


class WriteFileTool(BaseTool):
    name = "WriteFile"
    description = "Writes content to a file."
    parameters = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path, or a path relative to the agent's current working directory.",
            },
            "content": {
                "type": "string",
                "description": "The content to write to the file.",
            },
        },
        "required": ["file_path", "content"],
    }

    def execute(self, args: Dict[str, Any], context: Dict[str, Any]) -> str:
        file_path = args.get("file_path")
        content = args.get("content")
        if not file_path or content is None:
            return "Error: file_path and content arguments are required for WriteFile tool"
        try:
            target = safe_resolve_path(file_path, context["config"].workspace_dir)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            lsp_client: LSPClient = context.get("lsp_client")
            open_docs: Dict[str, int] = context.get("open_docs", {})
            uri_path = target.as_uri()
            if lsp_client is not None and target.suffix.lower() in lsp_client.extension_to_language:
                if uri_path in open_docs:
                    next_version = open_docs[uri_path] + 1
                    lsp_client.notify(
                        method="textDocument/didChange",
                        params={
                            "textDocument": {"uri": uri_path, "version": next_version},
                            "contentChanges": [{"text": content}],
                        },
                    )
                    open_docs[uri_path] = next_version
                else:
                    lsp_client.notify(
                        method="textDocument/didOpen",
                        params={
                            "textDocument": {
                                "uri": uri_path,
                                "languageId": lsp_client.extension_to_language[target.suffix.lower()],
                                "version": 1,
                                "text": content,
                            }
                        },
                    )
                    open_docs[uri_path] = 1
            return f"Wrote content to {file_path}"
        except PermissionError as e:
            return str(e)
        except Exception as e:
            return f"Error writing file: {str(e)}"


class BashTool(BaseTool):
    name = "Bash"
    description = "Executes a bash command."
    parameters = {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The bash command to execute.",
            }
        },
        "required": ["command"],
    }

    def execute(self, args: Dict[str, Any], context: Dict[str, Any]) -> str:
        command = args.get("command")
        if not command:
            return "Error: command argument is required for Bash tool"
        config: Config = context["config"]
        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=config.bash_timeout,
                cwd=config.workspace_dir,
            )
            output = result.stdout if result.stdout else result.stderr
            if not output:
                output = "Command executed successfully with no output."
            if len(output) > config.max_output_length:
                output = (
                    output[: config.max_output_length]
                    + f"\n... [Truncated: output exceeded {config.max_output_length} characters]"
                )
            return output
        except subprocess.TimeoutExpired:
            return f"Error: Command execution timed out after {config.bash_timeout} seconds."
        except Exception as e:
            return f"Error executing bash command: {str(e)}"


class SkillTool(BaseTool):
    name = "Skill"
    description = "Load a skill's instructions into the conversation"
    parameters = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "The name of the skill to use"},
            "args": {"type": "string", "description": "Optional arguments for the skill"},
        },
        "required": ["name"],
    }

    def execute(self, args: Dict[str, Any], context: Dict[str, Any]) -> str:
        skill_name = args.get("name")
        skills: Dict[str, Any] = context["skills"]

        if not skill_name or skill_name not in skills:
            return f"Error: Skill '{skill_name}' not found."

        skill_info = skills[skill_name]
        body = skill_info["body"]

        if "context" in skill_info:
            subagent_messages = [{"role": "user", "content": body}]
            runner: AgentRunner = context["runner"]
            return runner.run(subagent_messages, context)

        return body


class LSPTool(BaseTool):
    name = "LSP"
    description = (
        "Performs LSP symbol lookups (goToDefinition and findReferences) and returns the matching file, line, and character. "
        "If a file was edited and a symbol's line may have shifted, use goToDefinition from a call site to get its updated definition line before calling findReferences."
    )
    parameters = {
        "type": "object",
        "properties": {
            "operation": {
                "type": "string",
                "enum": ["goToDefinition", "findReferences"],
            },
            "filePath": {
                "type": "string",
                "description": "Absolute path, or a path relative to the agent's current working directory.",
            },
            "line": {
                "type": "integer",
                "minimum": 1,
                "description": "1-based line number of the symbol.",
            },
            "character": {
                "type": "integer",
                "minimum": 1,
                "description": "1-based character offset in UTF-16 code units (same as character count for ASCII).",
            },
        },
        "required": ["operation", "filePath", "line", "character"],
    }

    def execute(self, args: Dict[str, Any], context: Dict[str, Any]) -> str:
        lsp_client: LSPClient = context["lsp_client"]
        workspace_dir: Path = context["config"].workspace_dir
        abs_path = safe_resolve_path(args["filePath"], workspace_dir)
        uri_path = abs_path.as_uri()
        line = args.get("line")
        column = args.get("character")

        if uri_path not in context.get("open_docs", {}):
            file_content = abs_path.read_text(encoding="utf-8")
            language_id = lsp_client.extension_to_language.get(abs_path.suffix.lower(), "plaintext")
            notification_params = {
                "textDocument": {
                    "uri": uri_path,
                    "languageId": language_id,
                    "version": 1,
                    "text": file_content,
                }
            }
            try:
                lsp_client.notify(
                    method="textDocument/didOpen",
                    params=notification_params,
                )
            except Exception as e:
                return f"Error opening document: {e}"

            context["open_docs"][uri_path] = 1

        if args["operation"] == "goToDefinition":
            response = lsp_client.request(
                method="textDocument/definition",
                params={
                    "textDocument": {"uri": uri_path},
                    "position": {"line": line - 1, "character": column - 1},
                },
            )
            if not response:
                return "No definition found."
            location = response[0] if isinstance(response, list) else response
            rel_path = uri_to_rel_path(location["uri"], workspace_dir)
            start = location["range"]["start"]
            return f"Defined in {rel_path}:{start['line'] + 1}:{start['character'] + 1}"

        elif args["operation"] == "findReferences":
            response = lsp_client.request(
                method="textDocument/references",
                params={
                    "textDocument": {"uri": uri_path},
                    "position": {"line": line - 1, "character": column - 1},
                    "context": {"includeDeclaration": True},
                },
            )
            if not response:
                return "No references found."
            references = []
            for ref in response:
                rel_path = uri_to_rel_path(ref["uri"], workspace_dir)
                start = ref["range"]["start"]
                references.append(f"{rel_path}:{start['line'] + 1}:{start['character'] + 1}")
            return "\n".join(references)


class ToolRegistry:
    def __init__(self):
        self._tools: Dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        self._tools[tool.name] = tool

    def get_schemas(self) -> List[Dict[str, Any]]:
        return [tool.to_schema() for tool in self._tools.values()]

    def execute(self, name: str, args_json: str, context: Dict[str, Any]) -> str:
        if name not in self._tools:
            return f"Error: Tool '{name}' is not registered."
        try:
            args = json.loads(args_json) if args_json else {}
        except json.JSONDecodeError:
            return "Error: Invalid JSON arguments provided for tool call."
        return self._tools[name].execute(args, context)


# =====================================================================
# 3. Unified Agent Execution Engine
# =====================================================================
class AgentRunner:
    def __init__(self, client: OpenAI, config: Config, registry: ToolRegistry):
        self.client = client
        self.config = config
        self.registry = registry

    def run(self, messages: List[Dict[str, Any]], context: Dict[str, Any]) -> str:
        turns = 0
        tools_schema = self.registry.get_schemas()

        while turns < self.config.max_turns:
            turns += 1
            response = self.client.chat.completions.create(
                model=self.config.model,
                messages=messages,
                tools=tools_schema if tools_schema else None,
            )

            if not response.choices:
                raise RuntimeError("Empty response received from LLM API choices.")

            msg = response.choices[0].message
            messages.append(msg)

            if not msg.tool_calls:
                return msg.content or ""

            for tool_call in msg.tool_calls:
                result = self.registry.execute(
                    tool_call.function.name,
                    tool_call.function.arguments,
                    context,
                )
                messages.append(
                    {
                        "role": "tool",
                        "content": result,
                        "tool_call_id": tool_call.id,
                    }
                )

            edited_or_opened = any(
                tc.function.name in {"WriteFile", "LSP"} for tc in msg.tool_calls
            )
            diag_feedback = collect_new_diagnostics(
                context,
                timeout_ms=200 if edited_or_opened else 50,
            )
            if diag_feedback:
                messages[-1]["content"] += f"\n\n{diag_feedback}"

        raise RuntimeError(f"Exceeded maximum agent execution turns limit ({self.config.max_turns}).")


# =====================================================================
# 4. Skill Loading & Prompt Parsing
# =====================================================================
def parse_skills(skills_list: List[Path]) -> Dict[str, Dict[str, Any]]:
    skills = {}
    for skill_path in skills_list:
        frontmatter = {}
        skill_content = skill_path.read_text(encoding="utf-8")
        if skill_content.startswith("---"):
            parts = skill_content.split("---", 2)
            if len(parts) >= 3:
                frontmatter_content = parts[1].strip()
                body_content = (
                    f"located at {skill_path}\nPath in the instructions below are relative to that folder\n"
                    + parts[2].strip()
                )
                for line in frontmatter_content.splitlines():
                    if ":" in line:
                        key, value = line.split(":", 1)
                        frontmatter[key.strip()] = value.strip()
                name = frontmatter.get("name")
                if name:
                    skills[name] = {
                        "description": frontmatter.get("description", ""),
                        "body": body_content,
                        **({"context": frontmatter["context"]} if "context" in frontmatter else {}),
                    }
    return skills


def parse_prompt(
    prompt: str,
    skills: Dict[str, Dict[str, Any]],
    runner: AgentRunner,
    context: Dict[str, Any],
) -> Union[str, Dict[str, str]]:
    if not prompt.startswith("/"):
        return prompt

    split_prompt = prompt.split()
    skill_cmd, args = [], []
    prev_idx = 0

    for idx, token in enumerate(split_prompt, start=1):
        if token.startswith("/") and idx - prev_idx == 1:
            skill_cmd.append(token.strip("/"))
            prev_idx += 1
        else:
            args.append(token)

    valid_skills = [skill for skill in skill_cmd if skill in skills]
    valid_args = [skill for skill in skill_cmd if skill not in skills] + args

    if not valid_skills:
        return prompt

    bodies = {}
    for cmd in valid_skills:
        skill_info = skills[cmd]
        if "context" in skill_info:
            subagent_messages = [{"role": "user", "content": skill_info["body"]}]
            bodies[cmd] = runner.run(subagent_messages, context)
        else:
            skill_body = skill_info["body"]
            if "$ARGUMENTS" in skill_body:
                skill_body = skill_body.replace("$ARGUMENTS", " ".join(valid_args))

            for idx in range(len(valid_args) - 1, -1, -1):
                val = valid_args[idx]
                skill_body = re.sub(rf"\${idx}\b", val, skill_body)

            bodies[cmd] = skill_body

    return bodies


# =====================================================================
# 5. LSP Client Initialization
# =====================================================================
def init_lsp_client():
    if LSPClient is None:
        return None

    client = None
    if hasattr(LSPClient, "from_environment"):
        try:
            client = LSPClient.from_environment()
        except Exception:
            client = None

    if client is None and "CODECRAFTERS_LSP_URL" in os.environ:
        try:
            client = LSPClient()
        except Exception:
            client = None

    if client is not None:
        try:
            client.call("configuration", {})
        except Exception:
            pass

    return client


# =====================================================================
# 6. CLI Entrypoint
# =====================================================================
def main():
    parser = argparse.ArgumentParser(description="AI Agent CLI")
    parser.add_argument("-p", required=True, help="Prompt string or slash command")
    cli_args = parser.parse_args()

    config = Config()
    if not config.api_key:
        raise RuntimeError("OPENROUTER_API_KEY environment variable is not set")

    client = OpenAI(api_key=config.api_key, base_url=config.base_url)

    # Initialize LSP Client and send configuration handshake
    lsp_client = init_lsp_client()

    registry = ToolRegistry()
    registry.register(ReadFileTool())
    registry.register(WriteFileTool())
    registry.register(BashTool())
    registry.register(SkillTool())

    if lsp_client is not None:
        print("LSP client connected", file=sys.stderr)
        registry.register(LSPTool())

    runner = AgentRunner(client, config, registry)

    skills_list = list(Path(".claude/skills/").rglob("*.md"))
    skills = parse_skills(skills_list)

    context = {
        "config": config,
        "skills": skills,
        "runner": runner,
        "lsp_client": lsp_client,
        "open_docs": {},
        "diag_state": DiagnosticState(),
    }

    user_prompts = parse_prompt(cli_args.p, skills, runner, context)

    messages = []
    if skills:
        system_message = {
            "role": "system",
            "content": f"You have access to the following skills:\n\n"
            + "\n".join(
                f"- {skill_name}: {skill_info['description']}"
                for skill_name, skill_info in skills.items()
            ),
        }
        system_message["content"] += (
            "\n\nIf a skill matches the user's requet, call the Skill tool with its name and follow the instructions it returns."
        )
        messages.append(system_message)

    if isinstance(user_prompts, dict):
        for _, user_prompt in user_prompts.items():
            messages.append({"role": "user", "content": user_prompt})
    else:
        messages.append({"role": "user", "content": user_prompts})

    final_response = runner.run(messages, context)
    print(final_response)


if __name__ == "__main__":
    main()