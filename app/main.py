import argparse
import os
import subprocess
import json
from pathlib import Path
from openai import OpenAI

API_KEY = os.getenv("OPENROUTER_API_KEY")
BASE_URL = os.getenv("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1")


def execute_tool(tool_object, skills, client, tools):
    if tool_object.function.name == "ReadFile":
        file_path = json.loads(tool_object.function.arguments).get("file_path")
        if not file_path:
            raise ValueError("file_path argument is required for ReadFile tool")
        with open(file_path, "r") as f:
            return f.read()

    elif tool_object.function.name == "WriteFile":
        args = json.loads(tool_object.function.arguments)
        file_path = args.get("file_path")
        content = args.get("content")
        if not file_path or not content:
            raise ValueError("file_path and content arguments are required for WriteFile tool")
        with open(file_path, "w") as f:
            f.write(content)
            return f"Wrote {content} to {file_path}"

    elif tool_object.function.name == "Bash":
        command = json.loads(tool_object.function.arguments).get("command")
        if not command:
            raise ValueError("command argument is required for Bash tool")
        result = subprocess.run(command, shell=True, capture_output=True, text=True)
        return result.stdout if result.stdout else result.stderr

    elif tool_object.function.name == "Skill":
        skill_id = json.loads(tool_object.function.arguments)
        if not "context" in skills[skill_id["name"]]:
            return skills[skill_id["name"]]["body"]
        else:
            subagent_messages = [{"role": "user", "content": skills[skill_id["name"]]["body"]}]
            # print(f"{subagent_messages=}")
            while True:
                subagent_chat = client.chat.completions.create(
                    model="anthropic/claude-haiku-4.5",
                    messages=subagent_messages,
                    tools=tools
                    )
                if not subagent_chat.choices or len(subagent_chat.choices) == 0:
                    raise RuntimeError("no choices in response")
                
                subagent_response = subagent_chat.choices[0].message
                subagent_messages.append(subagent_response)
                if not subagent_chat.choices[0].message.tool_calls or len(subagent_chat.choices[0].message.tool_calls) == 0:
                    body = subagent_response.content
                    break
                else:
                    for tool_call in subagent_chat.choices[0].message.tool_calls:
                        tool_response = execute_tool(tool_call, skills, client, tools)
                        subagent_messages.append({"role": "tool", "content": tool_response, "tool_call_id": tool_call.id})
            return body

def parse_skills(skills_list):
    skills = {}
    for skill_path in skills_list:
        frontmatter = {}
        skill_content = skill_path.read_text()
        if skill_content.startswith("---"):
                parts = skill_content.split("---", 2)
                if len(parts) >= 3:
                    frontmatter_content = parts[1].strip()
                    body_content = f"located at {skill_path}\nPath in the instructions below are relative to that folder\n" + parts[2].strip()
                    for line in frontmatter_content.splitlines():
                        if ":" in line:
                            key, value = line.split(":", 1)
                            frontmatter[key.strip()] = value.strip()
                    name = frontmatter.get("name")
                    if name:
                        skills[name] = {"description": frontmatter.get("description", ""), "body": body_content, **({"context": frontmatter["context"]} if "context" in frontmatter else {})}
    return skills

def body_parser(skills, prompt, client, tools):
    body = {}
    skill_cmd, args = [], []
    if not prompt.startswith("/"):
        return prompt
    split_prompt = prompt.split()
    prev_idx = 0

    for idx, token in enumerate(split_prompt, start=1):
        if token.startswith("/") and idx - prev_idx == 1:
            skill_cmd.append(token.strip("/"))
            prev_idx += 1
        else:
            args.append(token)
    # Return verified existing skills and verified non-existing skills + the other arguments
    valid_skills, valid_args = [skill for skill in skill_cmd if skill in skills], [skill for skill in skill_cmd if skill not in skills] + args
    for cmd in valid_skills:
        if not "context" in skills[cmd]:
            skill_body = skills[cmd]["body"]
            
            if "$ARGUMENTS" in skill_body:
                skill_body = skill_body.replace("$ARGUMENTS", " ".join(valid_args))

            for idx, val in reversed(list(enumerate(valid_args))):
                skill_body = skill_body.replace(f"${idx}", val)

            body[cmd] = skill_body
        else:
            subagent_messages = [{"role": "user", "content": skills[cmd]["body"]}]
            while True:
                subagent_chat = client.chat.completions.create(
                    model="anthropic/claude-haiku-4.5",
                    messages=subagent_messages,
                    tools=tools
                    )
                if not subagent_chat.choices or len(subagent_chat.choices) == 0:
                    raise RuntimeError("no choices in response")
                
                subagent_response = subagent_chat.choices[0].message
                subagent_messages.append(subagent_response)
                if not subagent_chat.choices[0].message.tool_calls or len(subagent_chat.choices[0].message.tool_calls) == 0:
                    body = subagent_response.content
                    break
                else:
                    for tool_call in subagent_chat.choices[0].message.tool_calls:
                        tool_response = execute_tool(tool_call, skills, client, tools)
                        subagent_messages.append({"role": "tool", "content": tool_response, "tool_call_id": tool_call.id})
    return body

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", required=True)
    args = parser.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    tools = [
            { "type": "function",
            "function": {
                "name": "ReadFile",
                "description": "Reads the contents of a file.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Absolute path, or a path relative to the agent's current working directory."
                            }
                        },
                    "required": ["file_path"]
                    }
                }
            },
            { "type": "function",
            "function": {
                "name": "WriteFile",
                "description": "Writes content to a file.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Absolute path, or a path relative to the agent's current working directory."
                            },
                        "content": {
                            "type": "string",
                            "description": "The content to write to the file."
                            }
                        },
                    "required": ["file_path", "content"]
                    }
                }
            },
            { "type": "function",
            "function": {
                "name": "Bash",
                "description": "Executes a bash command.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "The bash command to execute."
                            }
                        },
                    "required": ["command"]
                    }
                }
            },
            {"type": "function",
                "function": {
                    "name": "Skill",
                    "description": "Load a skill's instructions into the conversation",
                    "parameters": {
                        "type": "object",
                        "required": ["name"],
                        "properties": {
                            "name": {"type": "string", "description": " The name of the skill to use"},
                            "args": {"type": "string", "description": "Optional arguments for the skill"}
                        }
                    }
                }
            }
        ]

    user_prompts = args.p
    skills_list = list(Path(".claude/skills/").rglob("*.md"))
    skills = parse_skills(skills_list)
    user_prompts = user_prompts if not user_prompts.startswith("/") else body_parser(skills, user_prompts, client, tools)

    messages = []
    if skills:
            system_message = {"role": "system", "content": f"You have access to the following skills:\n\n" + "\n".join(f"- {skill_name}: {skill_info['description']}" for skill_name, skill_info in skills.items())}
            system_message["content"] += "\n\nIf a skill matches the user's requet, call the Skill tool with its name and follow the instructions it returns."
            messages.append(system_message)
    if isinstance(user_prompts, dict):
        for _, user_prompt in user_prompts.items():
            user_message = {"role": "user", "content": user_prompt}
            messages.append(user_message)
    else: 
        user_message = {"role": "user", "content": user_prompts}
        messages.append(user_message)
    # print(f"{messages=}")
    
    while True:
        chat = client.chat.completions.create(
            model="anthropic/claude-haiku-4.5",
            messages=messages,
            tools=tools
        )

        if not chat.choices or len(chat.choices) == 0:
            raise RuntimeError("no choices in response")

        response = chat.choices[0].message
        messages.append(response)
        if not chat.choices[0].message.tool_calls or len(chat.choices[0].message.tool_calls) == 0:
            print(response.content)
            exit(0)
        else:
            for tool_call in chat.choices[0].message.tool_calls:
                tool_response = execute_tool(tool_call, skills, client, tools)
                messages.append({"role": "tool", "content": tool_response, "tool_call_id": tool_call.id})

if __name__ == "__main__":
    main()
import argparse
import json
import os
import subprocess
from pathlib import Path
from openai import OpenAI

API_KEY = os.getenv("OPENROUTER_API_KEY")
BASE_URL = os.getenv("OPENROUTER_BASE_URL", default="https://openrouter.ai/api/v1")

WORKSPACE_DIR = Path.cwd().resolve()


def safe_path(file_path: str) -> Path:
    """Ensures file paths cannot escape the working directory."""
    target = (WORKSPACE_DIR / file_path).resolve()
    if not target.is_relative_to(WORKSPACE_DIR):
        raise PermissionError(f"Access denied: path '{file_path}' escapes workspace directory.")
    return target


def execute_tool(tool_object, skills, client, tools):
    if tool_object.function.name == "ReadFile":
        file_path = json.loads(tool_object.function.arguments).get("file_path")
        if not file_path:
            raise ValueError("file_path argument is required for ReadFile tool")
        try:
            target = safe_path(file_path)
            if not target.exists():
                return f"Error: File '{file_path}' not found."
            with open(target, "r", encoding="utf-8") as f:
                return f.read()
        except PermissionError as e:
            return str(e)

    elif tool_object.function.name == "WriteFile":
        args = json.loads(tool_object.function.arguments)
        file_path = args.get("file_path")
        content = args.get("content")
        if not file_path or content is None:
            raise ValueError("file_path and content arguments are required for WriteFile tool")
        try:
            target = safe_path(file_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                f.write(content)
                return f"Wrote content to {file_path}"
        except PermissionError as e:
            return str(e)

    elif tool_object.function.name == "Bash":
        command = json.loads(tool_object.function.arguments).get("command")
        if not command:
            raise ValueError("command argument is required for Bash tool")
        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=30.0,
                cwd=WORKSPACE_DIR,
            )
            output = result.stdout if result.stdout else result.stderr
            if not output:
                output = "Command executed successfully with no output."
            max_len = 10000
            if len(output) > max_len:
                output = output[:max_len] + f"\n... [Truncated: output exceeded {max_len} characters]"
            return output
        except subprocess.TimeoutExpired:
            return "Error: Command execution timed out after 30 seconds."
        except Exception as e:
            return f"Error executing bash command: {str(e)}"

    elif tool_object.function.name == "Skill":
        skill_id = json.loads(tool_object.function.arguments)
        if not "context" in skills[skill_id["name"]]:
            return skills[skill_id["name"]]["body"]
        else:
            subagent_messages = [{"role": "user", "content": skills[skill_id["name"]]["body"]}]
            while True:
                subagent_chat = client.chat.completions.create(
                    model="anthropic/claude-haiku-4.5",
                    messages=subagent_messages,
                    tools=tools,
                )
                if not subagent_chat.choices or len(subagent_chat.choices) == 0:
                    raise RuntimeError("no choices in response")

                subagent_response = subagent_chat.choices[0].message
                subagent_messages.append(subagent_response)
                if (
                    not subagent_chat.choices[0].message.tool_calls
                    or len(subagent_chat.choices[0].message.tool_calls) == 0
                ):
                    body = subagent_response.content
                    break
                else:
                    for tool_call in subagent_chat.choices[0].message.tool_calls:
                        tool_response = execute_tool(tool_call, skills, client, tools)
                        subagent_messages.append(
                            {"role": "tool", "content": tool_response, "tool_call_id": tool_call.id}
                        )
            return body


def parse_skills(skills_list):
    skills = {}
    for skill_path in skills_list:
        frontmatter = {}
        skill_content = skill_path.read_text()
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


def body_parser(skills, prompt, client, tools):
    body = {}
    skill_cmd, args = [], []
    if not prompt.startswith("/"):
        return prompt
    split_prompt = prompt.split()
    prev_idx = 0

    for idx, token in enumerate(split_prompt, start=1):
        if token.startswith("/") and idx - prev_idx == 1:
            skill_cmd.append(token.strip("/"))
            prev_idx += 1
        else:
            args.append(token)

    valid_skills, valid_args = [skill for skill in skill_cmd if skill in skills], [
        skill for skill in skill_cmd if skill not in skills
    ] + args
    for cmd in valid_skills:
        if not "context" in skills[cmd]:
            skill_body = skills[cmd]["body"]

            if "$ARGUMENTS" in skill_body:
                skill_body = skill_body.replace("$ARGUMENTS", " ".join(valid_args))

            for idx, val in reversed(list(enumerate(valid_args))):
                skill_body = skill_body.replace(f"${idx}", val)

            body[cmd] = skill_body
        else:
            subagent_messages = [{"role": "user", "content": skills[cmd]["body"]}]
            while True:
                subagent_chat = client.chat.completions.create(
                    model="anthropic/claude-haiku-4.5", messages=subagent_messages, tools=tools
                )
                if not subagent_chat.choices or len(subagent_chat.choices) == 0:
                    raise RuntimeError("no choices in response")

                subagent_response = subagent_chat.choices[0].message
                subagent_messages.append(subagent_response)
                if (
                    not subagent_chat.choices[0].message.tool_calls
                    or len(subagent_chat.choices[0].message.tool_calls) == 0
                ):
                    body = subagent_response.content
                    break
                else:
                    for tool_call in subagent_chat.choices[0].message.tool_calls:
                        tool_response = execute_tool(tool_call, skills, client, tools)
                        subagent_messages.append(
                            {"role": "tool", "content": tool_response, "tool_call_id": tool_call.id}
                        )
    return body


def run_subagent(client, messages, tools, skills):
    while True:
        chat = client.chat.completions.create(
            model="anthropic/claude-haiku-4.5", messages=messages, tools=tools
        )

        if not chat.choices or len(chat.choices) == 0:
            raise RuntimeError("no choices in response")

        response = chat.choices[0].message
        messages.append(response)
        if not chat.choices[0].message.tool_calls or len(chat.choices[0].message.tool_calls) == 0:
            print(response.content)
            exit(0)
        else:
            for tool_call in chat.choices[0].message.tool_calls:
                tool_response = execute_tool(tool_call, skills, client, tools)
                messages.append(
                    {"role": "tool", "content": tool_response, "tool_call_id": tool_call.id}
                )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-p", required=True)
    args = parser.parse_args()

    if not API_KEY:
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL)
    tools = [
        {
            "type": "function",
            "function": {
                "name": "ReadFile",
                "description": "Reads the contents of a file.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "Absolute path, or a path relative to the agent's current working directory.",
                        }
                    },
                    "required": ["file_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "WriteFile",
                "description": "Writes content to a file.",
                "parameters": {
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
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "Bash",
                "description": "Executes a bash command.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "The bash command to execute.",
                        }
                    },
                    "required": ["command"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "Skill",
                "description": "Load a skill's instructions into the conversation",
                "parameters": {
                    "type": "object",
                    "required": ["name"],
                    "properties": {
                        "name": {
                            "type": "string",
                            "description": " The name of the skill to use",
                        },
                        "args": {
                            "type": "string",
                            "description": "Optional arguments for the skill",
                        },
                    },
                },
            },
        },
        {
        "type": "function",
        "function": {
            "name": "LSP",
            "description": "Returns the file, line, and character where a symbol is defined.",
            "parameters": {
                "type": "object",
                "properties": {
                    "operation": {
                        "type": "string",
                        "enum": ["goToDefinition"]
                        },
                    "filePath": {
                        "type": "string",
                        "description": "Absolute path, or a path relative to the agent's current working directory."
                        },
                    "line": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "1-based line number of the symbol."
                        },
                    "character": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "1-based character offset in UTF-16 code units (same as character count for ASCII)."
                        }
                    },
            "required": ["operation", "filePath", "line", "character"]
                }
            }
        }
    ]

    user_prompts = args.p
    skills_list = list(Path(".claude/skills/").rglob("*.md"))
    skills = parse_skills(skills_list)
    user_prompts = (
        user_prompts
        if not user_prompts.startswith("/")
        else body_parser(skills, user_prompts, client, tools)
    )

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
            user_message = {"role": "user", "content": user_prompt}
            messages.append(user_message)
    else:
        user_message = {"role": "user", "content": user_prompts}
        messages.append(user_message)

    while True:
        chat = client.chat.completions.create(
            model="anthropic/claude-haiku-4.5", messages=messages, tools=tools
        )

        if not chat.choices or len(chat.choices) == 0:
            raise RuntimeError("no choices in response")

        response = chat.choices[0].message
        messages.append(response)
        if not chat.choices[0].message.tool_calls or len(chat.choices[0].message.tool_calls) == 0:
            print(response.content)
            exit(0)
        else:
            for tool_call in chat.choices[0].message.tool_calls:
                tool_response = execute_tool(tool_call, skills, client, tools)
                messages.append(
                    {"role": "tool", "content": tool_response, "tool_call_id": tool_call.id}
                )


if __name__ == "__main__":
    main()